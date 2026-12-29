"""«ادفع أونلاين» — إنستاباي ومحفظة للطلبات المدفوعة من صفحة الأهل
(PARENTS_ONLINE_PLAN.md §3-ي).

Held here:

* off until the clinic turns it on and writes an InstaPay address or a
  wallet number, and never without the finance part; off, the page carries
  nothing and the Worker refuses «دفعت»;
* on, a paid request still open carries its price, its code and a token
  (never the row's number); the page carries where to pay;
* «دفعت» reaches the Worker as the method, the transaction number and the
  token only, is checked like every other action, and the newest number
  wins; the program pulls it onto the request as ``claimed`` — nothing is
  recorded on any bill;
* only whoever takes money says «وصل» (the bill is made and the payment
  recorded with the method and the number, so a «before» request can be
  issued) or «ماوصلش» (the page offers the payment again).
"""
from tests.test_parents_ask_the_clinic import _ask, _check, _child_page, _offer, _secret, _service_id
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_family_page_outside import _open
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture


def _pay_on(clinic, insta="growell@instapay", wallet="01011112222", name="عيادة جرويل"):
    from app.extensions import db
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        pr.save_pay_config(True, insta, wallet, name)
        db.session.commit()


def _pay(po, kind, page_id, check, rq, ref="IP123456", m="instapay", k=""):
    return po._call("POST", f"/api/{kind}/{page_id}/pay",
                    {"check": check, "rq": rq, "m": m, "ref": ref, "k": k}, auth=False)


def _claimed(clinic, method="instapay", ref="IP77", state="claimed"):
    """A paid request already pulled, with «دفعت» on it."""
    from app.extensions import db
    from app.models import ParentRequest
    _offer(clinic, cert={"pay": "paid", "service_id": _service_id(clinic), "when": "before"})
    _pay_on(clinic)
    with clinic["app"].app_context():
        req = ParentRequest(patient_id=clinic["ids"]["child"], kind="cert", page_kind="p",
                            pay_state=state, pay_method=method, pay_ref=ref, pay_amount=200)
        db.session.add(req)
        db.session.commit()
        return req.id


def test_off_until_turned_on_with_somewhere_to_pay(clinic):
    from app.utils import parents_requests as pr
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-pay-settings" in page
    with clinic["app"].app_context():
        assert pr.pay_config()["on"] is False and pr.pay_info() is None
    # turned on with nowhere to pay: still off, and the screen says why
    boss.post("/settings/parents-online", data={"action": "requests", "pay_on": "1",
                                                 "pay_instapay": " ", "pay_wallet": ""})
    with clinic["app"].app_context():
        c = pr.pay_config()
        assert c["wanted"] and not c["on"]
    assert "data-parents-pay-off" in boss.get("/settings/parents-online").get_data(as_text=True)
    boss.post("/settings/parents-online", data={"action": "requests", "pay_on": "1",
                                                 "pay_instapay": "growell@instapay <b>",
                                                 "pay_wallet": "010 1111 2222", "pay_name": "عيادة"})
    with clinic["app"].app_context():
        assert pr.pay_info() == {"instapay": "growell@instapay b", "wallet": "010 1111 2222",
                                 "name": "عيادة", "methods": ["instapay", "wallet"]}
        from app.models import ActivityLog
        assert "parents_pay_instapay" in " ".join(
            a.detail for a in ActivityLog.query.filter_by(action="parents_online.requests"))


def test_the_whole_road_from_the_page_to_the_bill(clinic, local_worker):  # noqa: F811
    from app.extensions import db
    from app.models import ParentRequest, Payment
    from app.utils import parents_requests as pr

    po, _ = local_worker
    _family(clinic)
    _offer(clinic, cert={"pay": "paid", "service_id": _service_id(clinic), "when": "before"})
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    check = _check(po, "p", page_id, key, secret)
    # off: the Worker takes no «دفعت»
    assert _pay(po, "p", page_id, check, "a" * 12)[1]["error"] == "not offered"

    _pay_on(clinic)
    assert _ask(po, "p", page_id, check, "cert")[0] == 200
    with clinic["app"].app_context():
        assert pr.pull() == {"new": 1, "dropped": 0}
        req = ParentRequest.query.one()
        rid, rq = req.id, pr.req_token(req.id)
    # the pull sealed the page again: the request offers the payment
    opened = _open(po, "p", page_id, key, secret)
    assert opened["pay"] == {"instapay": "growell@instapay", "wallet": "01011112222",
                             "name": "عيادة جرويل", "methods": ["instapay", "wallet"]}
    (row,) = opened["reqs"]
    assert (row["pay"], row["price"], row["rq"], row["code"]) == ("", 200, rq, f"R{rid}")
    import re
    assert re.fullmatch(r"[0-9a-f]{12}", row["rq"]) and row["rq"] != f"{rid:012x}"

    check = _check(po, "p", page_id, key, secret)
    assert _pay(po, "p", page_id, "0" * 64, rq)[0] == 401                    # the wrong secret
    assert _pay(po, "p", page_id, check, rq, ref="<x>")[1]["error"] == "bad ref"
    assert _pay(po, "p", page_id, check, rq, m="cash")[1]["error"] == "bad pay"
    assert _pay(po, "p", page_id, check, rq, ref="IP-1")[0] == 200
    assert _pay(po, "p", page_id, check, rq, ref="IP-2")[0] == 200            # the newest wins
    status, data = po._call("GET", "/api/reqs")
    (item,) = data["reqs"]
    assert set(item) == {"key", "kind", "id", "t", "k", "rq", "m", "ref", "at"}
    assert (item["t"], item["ref"]) == ("pay", "IP-2")

    with clinic["app"].app_context():
        assert pr.pull() == {"new": 0, "dropped": 0, "pay": 1}
        req = db.session.get(ParentRequest, rid)
        assert (req.pay_state, req.pay_method, req.pay_ref, req.pay_amount) == ("claimed", "instapay", "IP-2", 200)
        assert req.invoice is None and Payment.query.count() == 0             # nothing recorded
    assert _open(po, "p", page_id, key, secret)["reqs"][0]["pay"] == "wait"

    screen = clinic["sign_in"]("doc").get("/patients/parents-requests").get_data(as_text=True)
    assert f'data-pay-claim="{rid}"' in screen and "IP-2" in screen
    assert "data-pay-ok" not in screen                                       # the doctor takes no money
    assert clinic["sign_in"]("doc").post("/patients/parents-requests",
                                         data={"action": "pay_ok", "req_id": rid}).status_code == 403
    desk = clinic["sign_in"]("desk")
    assert "data-pay-ok" in desk.get("/patients/parents-requests").get_data(as_text=True)
    desk.post("/patients/parents-requests", data={"action": "pay_ok", "req_id": rid})
    with clinic["app"].app_context():
        req = db.session.get(ParentRequest, rid)
        assert req.pay_state == "ok" and req.pay_by == clinic["ids"]["desk"]
        inv = req.invoice
        assert inv.status == "paid" and inv.total == 200
        (p,) = inv.payments
        assert (p.method, p.reference, p.amount) == ("instapay", "IP-2", 200)
        from app.models import ActivityLog
        assert ActivityLog.query.filter_by(action="parents_request.pay_ok").count() == 1
    assert _open(po, "p", page_id, key, secret)["reqs"][0]["pay"] == "ok"
    # paid: the «before» paper can now be issued
    resp = desk.post("/patients/parents-requests", data={"action": "issue", "req_id": rid})
    assert resp.status_code == 302 and "/certificate" in resp.headers["Location"]
    # a second «وصل» is refused, not a second payment
    desk.post("/patients/parents-requests", data={"action": "pay_ok", "req_id": rid})
    with clinic["app"].app_context():
        assert Payment.query.count() == 1


def test_not_arrived_offers_the_payment_again(clinic):
    from app.extensions import db
    from app.models import ParentRequest, Payment
    from app.utils import parents_requests as pr

    rid = _claimed(clinic)
    desk = clinic["sign_in"]("desk")
    desk.post("/patients/parents-requests", data={"action": "pay_no", "req_id": rid})
    with clinic["app"].app_context():
        req = db.session.get(ParentRequest, rid)
        assert req.pay_state == "no" and Payment.query.count() == 0 and req.invoice is None
        (row,) = pr.for_page(req.patient)
        assert row["pay"] == "no" and row["rq"] == pr.req_token(rid)


def test_a_claim_for_another_page_or_a_paid_request_is_dropped(clinic):
    from app.extensions import db
    from app.models import ParentPage, ParentRequest
    from app.utils import parents_requests as pr

    rid = _claimed(clinic, state=None)
    with clinic["app"].app_context():
        db.session.add(ParentPage(kind="p", page_id="pg1", link_key="k" * 32,
                                  patient_id=clinic["ids"]["child"]))
        db.session.commit()
        good = {"kind": "p", "id": "pg1", "rq": pr.req_token(rid), "m": "wallet", "ref": "W-555", "at": 1}
        assert pr._take_claim({**good, "id": "nobody"}) is None
        assert pr._take_claim({**good, "rq": "b" * 12}) is None
        assert pr._take_claim({**good, "m": "card"}) is None               # not a method on offer
        assert pr._take_claim({**good, "ref": "ab"}) is None                # too short
        got = pr._take_claim(good)
        assert got is not None and got.id == rid and got.pay_state == "claimed"
        assert pr._take_claim(good) is None                                 # already waiting
        db.session.commit()
        assert db.session.get(ParentRequest, rid).pay_ref == "W-555"


def test_the_guide_and_the_version():
    import os
    from app.utils import handbook, parents_outside as po
    text = str(handbook.__dict__)
    assert "الدفع أونلاين للطلبات" in open(handbook.__file__, encoding="utf-8").read() and text
    assert po.WORKER_VERSION in ("pp-17", "pp-18", "pp-19", "pp-20")   # pp-17 or a later one
    src = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert f"export const VERSION = '{po.WORKER_VERSION}'" in src and "function payBox(k, r)" in src
    assert "if (!rec.pay) return json({ error: 'not offered' }, 400)" in src
