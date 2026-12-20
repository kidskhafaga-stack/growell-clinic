"""«اطلب من العيادة» — PARENTS_ONLINE_PLAN.md أ-٥ (§3-د).

A family asks for a vaccination certificate, a vaccination report or a
medical report from its page outside; the request reaches the Worker as its
type only, the program pulls it, the reception issues the paper (the doctor
writes the medical report) and the page says «جاهز ✅». Nothing is offered
until the clinic turns it on, a paid one opens an unpaid bill, and the
program never decides a payment was made.
"""
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_family_page_outside import _open, _set, _sibling
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture

MOTHER = "01012345678"


def _offer(clinic, **kinds):
    """``cert={"on": True, ...}`` — what the clinic offers."""
    from app.extensions import db
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        for k, cfg in kinds.items():
            pr.save_config(k, cfg.get("on", True), cfg.get("pay", "free"),
                           cfg.get("service_id"), cfg.get("when", "later"))
        db.session.commit()


def _service_id(clinic, name="كشف"):
    from app.models import Service
    with clinic["app"].app_context():
        return Service.query.filter_by(name=name).first().id


def _child_page(clinic, po):
    """The child's page put up by a person; returns (page_id, link_key)."""
    client = clinic["sign_in"]("doc")
    client.post(f"/vaccinations/{clinic['ids']['child']}/parents-page", data={"action": "publish"})
    from app.models import ParentPage
    with clinic["app"].app_context():
        page = ParentPage.query.filter_by(kind="p", stopped_at=None).one()
        return page.page_id, page.link_key


def _check(po, kind, page_id, key, secret):
    from app.utils import parents_crypto as pc
    status, meta = po._call("GET", f"/api/{kind}/{page_id}/meta", auth=False)
    assert status == 200
    return pc.check_for(meta, page_id, key, secret)


def _ask(po, kind, page_id, check, t, k=""):
    return po._call("POST", f"/api/{kind}/{page_id}/req", {"check": check, "t": t, "k": k}, auth=False)


def _secret(clinic):
    from app.utils import parents_crypto as pc
    return pc.secret_for("2025-01-01", MOTHER)


# ---------------------------------------------------------------- off
def test_nothing_is_offered_until_the_clinic_turns_it_on(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        body = pp.payload(db.session.get(Patient, clinic["ids"]["child"]))
        assert "asks" not in body and "reqs" not in body
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, _secret(clinic))
    status, data = _ask(po, "p", page_id, check, "cert")
    assert status == 400 and data["error"] == "not offered"
    client = clinic["sign_in"]("doc")
    assert "data-parents-requests-door" not in client.get("/patients/").get_data(as_text=True)
    assert "data-none-offered" in client.get("/patients/parents-requests").get_data(as_text=True)


def test_the_manager_turns_kinds_on_with_their_price(clinic):
    sid = _service_id(clinic)
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-requests-settings" in page and 'data-req-kind="med"' in page
    boss.post("/settings/parents-online", data={
        "action": "requests", "req_cert_on": "1", "req_cert_pay": "paid",
        "req_cert_service": str(sid), "req_cert_when": "before",
        "req_med_on": "1", "req_med_pay": "free"})
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert pr.config("cert") == {"on": True, "pay": "paid", "service_id": sid, "when": "before"}
        assert pr.config("vrep")["on"] is False
        assert pr.offered() == ["cert", "med"]
        notes = {a["t"]: a["note"] for a in pr.asks()}
        assert "200" in notes["cert"] and "قبل الاستلام" in notes["cert"] and notes["med"] == ""
        from app.models import ActivityLog
        assert ActivityLog.query.filter_by(action="parents_online.requests").count() == 1
    assert "data-parents-requests-door" in clinic["sign_in"]("doc").get("/patients/").get_data(as_text=True)


def test_paid_without_a_service_is_free(clinic):
    _offer(clinic, cert={"pay": "paid"})
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert pr.config("cert")["pay"] == "free"


# ------------------------------------------------------- the whole road
def test_asked_on_the_page_pulled_issued_and_ready(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _offer(clinic, cert={}, vrep={})
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    opened = _open(po, "p", page_id, key, secret)
    assert [a["t"] for a in opened["asks"]] == ["cert", "vrep"] and opened["reqs"] == []
    check = _check(po, "p", page_id, key, secret)

    assert _ask(po, "p", page_id, check, "cert") == (200, {"ok": True})
    assert _ask(po, "p", page_id, check, "cert")[1].get("dup") == 1          # asked twice: kept once
    assert _ask(po, "p", page_id, check, "med")[0] == 400                    # not offered
    assert _ask(po, "p", page_id, "0" * 64, "vrep")[0] == 401                # the wrong secret
    # Only the type reached the Worker — no name, no number.
    status, data = po._call("GET", "/api/reqs")
    assert status == 200 and len(data["reqs"]) == 1
    assert set(data["reqs"][0]) == {"key", "kind", "id", "t", "k", "at"}

    from app.models import ParentRequest
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert pr.pull() == {"new": 1, "dropped": 0}
        assert pr.pull() == {"new": 0, "dropped": 0}                        # taken off the Worker
        req = ParentRequest.query.one()
        assert (req.kind, req.status, req.patient_id) == ("cert", "new", clinic["ids"]["child"])
        rid = req.id

    client = clinic["sign_in"]("doc")
    screen = client.get("/patients/parents-requests").get_data(as_text=True)
    assert f'data-req="{rid}"' in screen and "data-issue" in screen
    resp = client.post("/patients/parents-requests", data={"action": "issue", "req_id": rid})
    assert resp.status_code == 302 and resp.headers["Location"].endswith(
        f"/vaccinations/{clinic['ids']['child']}/certificate")
    with clinic["app"].app_context():
        req = ParentRequest.query.one()
        assert req.status == "done" and req.done_by is not None
    # The page was sealed again and now says it is ready.
    again = _open(po, "p", page_id, key, secret)
    assert [(r["t"], r["state"]) for r in again["reqs"]] == [("cert", "done")]
    done = client.get("/patients/parents-requests?show=all").get_data(as_text=True)
    assert "data-tell" in done and "wa.me" in done
    # Issued once: a second press is refused, not a second paper.
    client.post("/patients/parents-requests", data={"action": "issue", "req_id": rid})
    with clinic["app"].app_context():
        assert ParentRequest.query.filter_by(status="done").count() == 1


def test_six_waiting_is_the_most(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic, (("mother", MOTHER),))
    _, fid = _sibling(clinic)
    _set(clinic, parents_family_mode="days")
    _offer(clinic, cert={})
    clinic["sign_in"]("doc").post(f"/vaccinations/family/{fid}/parents-page", data={"action": "publish"})
    from app.models import ParentPage
    from app.utils import parents_crypto as pc
    with clinic["app"].app_context():
        page = ParentPage.query.filter_by(kind="f", stopped_at=None).one()
        page_id, key = page.page_id, page.link_key
    check = _check(po, "f", page_id, key, pc.secret_for("2022-06-06", MOTHER))
    for i in range(6):
        assert _ask(po, "f", page_id, check, "cert", f"{i:016x}")[0] == 200
    status, data = _ask(po, "f", page_id, check, "cert", "a" * 16)
    assert status == 429 and data["error"] == "too_many"


def test_the_family_page_names_the_child_by_a_token(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic, (("mother", MOTHER),))
    sid, fid = _sibling(clinic)
    _set(clinic, parents_family_mode="days")
    _offer(clinic, cert={})
    client = clinic["sign_in"]("doc")
    client.post(f"/vaccinations/family/{fid}/parents-page", data={"action": "publish"})
    from app.models import ParentPage, ParentRequest
    from app.utils import parents_crypto as pc
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        page = ParentPage.query.filter_by(kind="f", stopped_at=None).one()
        page_id, key = page.page_id, page.link_key
        token = pr.kid_token(sid)
    secret = pc.secret_for("2022-06-06", MOTHER)
    opened = _open(po, "f", page_id, key, secret)
    assert opened["asks"][0]["t"] == "cert"
    assert token in [k["k"] for k in opened["kids"]]
    import re
    assert all(re.fullmatch(r"[0-9a-f]{16}", k["k"]) for k in opened["kids"])
    check = _check(po, "f", page_id, key, secret)
    assert _ask(po, "f", page_id, check, "cert")[0] == 400                 # which child?
    assert _ask(po, "f", page_id, check, "cert", token)[0] == 200
    assert _ask(po, "f", page_id, check, "cert", "f" * 16)[0] == 200        # a token for nobody
    with clinic["app"].app_context():
        assert pr.pull() == {"new": 1, "dropped": 1}
        req = ParentRequest.query.one()
        assert (req.patient_id, req.family_id, req.page_kind) == (sid, fid, "f")


# ---------------------------------------------------------------- money
def test_paid_before_waits_for_the_cashier(clinic):
    from app.extensions import db
    from app.models import Invoice, ParentRequest, Payment
    _offer(clinic, cert={"pay": "paid", "service_id": _service_id(clinic), "when": "before"})
    with clinic["app"].app_context():
        db.session.add(ParentRequest(patient_id=clinic["ids"]["child"], kind="cert", page_kind="p"))
        db.session.commit()
        rid = ParentRequest.query.one().id
    client = clinic["sign_in"]("doc")
    resp = client.post("/patients/parents-requests", data={"action": "issue", "req_id": rid},
                       follow_redirects=True)
    assert "لسه ما اتدفعتش" in resp.get_data(as_text=True)
    with clinic["app"].app_context():
        req = db.session.get(ParentRequest, rid)
        assert req.status == "new" and req.invoice is not None
        inv = req.invoice
        assert inv.status != "paid" and inv.total == 200                     # never assumed paid
        db.session.add(Payment(invoice_id=inv.id, amount=200, kind="payment"))
        db.session.flush()
        inv.recalc_status()
        db.session.commit()
        assert Invoice.query.count() == 1
    resp = client.post("/patients/parents-requests", data={"action": "issue", "req_id": rid})
    assert resp.status_code == 302 and "/certificate" in resp.headers["Location"]
    with clinic["app"].app_context():
        assert db.session.get(ParentRequest, rid).status == "done"
        assert Invoice.query.count() == 1                                    # the same bill


def test_paid_later_bills_and_issues(clinic):
    from app.extensions import db
    from app.models import ParentRequest
    _offer(clinic, vrep={"pay": "paid", "service_id": _service_id(clinic), "when": "later"})
    with clinic["app"].app_context():
        db.session.add(ParentRequest(patient_id=clinic["ids"]["child"], kind="vrep", page_kind="p"))
        db.session.commit()
        rid = ParentRequest.query.one().id
    client = clinic["sign_in"]("doc")
    resp = client.post("/patients/parents-requests", data={"action": "issue", "req_id": rid})
    assert resp.headers["Location"].endswith("/certificate?schedule=1")
    with clinic["app"].app_context():
        req = db.session.get(ParentRequest, rid)
        assert req.status == "done" and req.invoice.status != "paid"


# ------------------------------------------------------ the doctor's report
def test_the_medical_report_is_the_doctors_and_closes_when_issued(clinic):
    from app.extensions import db
    from app.models import MedicalCertificate, ParentRequest
    _offer(clinic, med={})
    with clinic["app"].app_context():
        db.session.add(ParentRequest(patient_id=clinic["ids"]["child"], kind="med", page_kind="p"))
        db.session.commit()
        rid = ParentRequest.query.one().id
    client = clinic["sign_in"]("doc")
    resp = client.post("/patients/parents-requests", data={"action": "issue", "req_id": rid})
    visit_id = clinic["ids"]["visit"]
    assert f"/visits/{visit_id}/certificate?kind=visit_report" in resp.headers["Location"]
    with clinic["app"].app_context():
        assert db.session.get(ParentRequest, rid).status == "new"           # opening the form is not issuing
    client.post(f"/visits/{visit_id}/certificate?kind=visit_report", data={"kind": "visit_report"})
    with clinic["app"].app_context():
        cert = MedicalCertificate.query.one()
        req = db.session.get(ParentRequest, rid)
        assert req.status == "done" and req.certificate_id == cert.id


def test_a_sick_leave_does_not_answer_a_medical_report(clinic):
    from app.extensions import db
    from app.models import ParentRequest
    _offer(clinic, med={})
    with clinic["app"].app_context():
        db.session.add(ParentRequest(patient_id=clinic["ids"]["child"], kind="med", page_kind="p"))
        db.session.commit()
    client = clinic["sign_in"]("doc")
    client.post(f"/visits/{clinic['ids']['visit']}/certificate?kind=sick_leave",
                data={"kind": "sick_leave", "days": "2"})
    with clinic["app"].app_context():
        assert ParentRequest.query.one().status == "new"


def test_cancelled_with_a_reason(clinic):
    from app.extensions import db
    from app.models import ParentRequest
    with clinic["app"].app_context():
        db.session.add(ParentRequest(patient_id=clinic["ids"]["child"], kind="cert", page_kind="p"))
        db.session.commit()
        rid = ParentRequest.query.one().id
    clinic["sign_in"]("doc").post("/patients/parents-requests",
                                  data={"action": "cancel", "req_id": rid, "reason": "اتطلب مرتين"})
    with clinic["app"].app_context():
        req = db.session.get(ParentRequest, rid)
        assert (req.status, req.cancel_reason) == ("cancelled", "اتطلب مرتين")


# ---------------------------------------------------------------- doors
def test_the_bell_and_the_doors(clinic):
    from app.extensions import db
    from app.models import ParentRequest
    from app.utils import notifications
    with clinic["app"].app_context():
        db.session.add(ParentRequest(patient_id=clinic["ids"]["child"], kind="cert", page_kind="p"))
        db.session.commit()
        # Nothing offered: the bell does not even count (no query for a
        # clinic that never turned the requests on — tests/test_performance).
        notifications.invalidate()
        assert "parents_requests" not in [n["key"] for n in notifications._compute()]
    _offer(clinic, cert={})
    with clinic["app"].app_context():
        notifications.invalidate()
        keys = [n["key"] for n in notifications._compute()]
        assert "parents_requests" in keys
    client = clinic["sign_in"]("doc")
    assert "data-parents-requests-door" in client.get("/patients/").get_data(as_text=True)
    page = client.get(f"/vaccinations/{clinic['ids']['child']}/parents-page").get_data(as_text=True)
    assert "data-requests-door" in page


def test_the_guide_says_how():
    from app.utils import handbook
    src = open(handbook.__file__, encoding="utf-8").read()
    assert "<b>طلبات الأهل</b>" in src and "<b>Parents' requests</b>" in src


def test_the_heartbeat_is_quiet_without_a_page(clinic, no_outside):  # noqa: F811
    _offer(clinic, cert={})
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert pr.maybe_pull() is None
