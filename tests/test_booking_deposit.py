"""عربون الحجز (PARENTS_ONLINE_PLAN.md ي-٤).

Asked as «وكمان هيتعمل في الحجز اون لاين … يبقي عندنا الواتس اب وعندنا
الموقع الثنين متاحين». Held here:

* the deposit is set beside «طلب ميعاد»: the consultation's price, or a
  smaller amount typed there (never more than the price); none until chosen;
* from the parents' page, the booking request offers «ادفع أونلاين» like a
  paid paper, «دفعت» is pulled onto it, and «وصل» puts the money in the
  family's account — tied to the booking, never a bill of its own;
* from WhatsApp, the phone or the website, «طلبات المواعيد» has the ready
  WhatsApp message with how to pay, and «سجّل العربون» for whoever takes
  money; a request with no child's file is refused;
* a declined booking takes no deposit, and one already paid says «رجّعه»
  with a link to the family's account.
"""
from tests.test_parents_ask_the_clinic import _offer, _service_id
from tests.test_parents_pay_online import _pay_on


def _deposit_on(clinic, deposit=100):
    _offer(clinic, appt={"pay": "paid", "service_id": _service_id(clinic)})
    from app.extensions import db
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        cfg = pr.config("appt")
        pr.save_config("appt", True, "paid", cfg["service_id"], "later", deposit)
        db.session.commit()
    _pay_on(clinic)


def _booking(clinic, source="whatsapp", patient=True):
    from app.extensions import db
    from app.utils import booking_requests
    with clinic["app"].app_context():
        if patient:
            row = booking_requests.take(None, patient_id=clinic["ids"]["child"], source=source)
        else:
            row = booking_requests.take(None, contact_name="أم سارة", contact_phone="01022223333",
                                        source=source)
        db.session.commit()
        return row.id


def test_the_deposit_is_set_beside_the_booking(clinic):
    from app.utils import booking_deposit, parents_requests as pr
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-appt-deposit-amount" in page and "data-appt-deposit-pay" in page
    with clinic["app"].app_context():
        assert pr.deposit_amount() == 0 and not booking_deposit.on()      # none until chosen
    sid = _service_id(clinic)
    boss.post("/settings/parents-online", data={"action": "requests", "req_appt_on": "1",
                                                 "req_appt_pay": "paid", "req_appt_service": sid,
                                                 "req_appt_deposit": "100"})
    with clinic["app"].app_context():
        assert pr.config("appt")["deposit"] == 100 and pr.deposit_amount() == 100
    boss.post("/settings/parents-online", data={"action": "requests", "req_appt_on": "1",
                                                 "req_appt_pay": "paid", "req_appt_service": sid,
                                                 "req_appt_deposit": ""})
    with clinic["app"].app_context():
        from app.models import Service
        from app.extensions import db
        price = db.session.get(Service, sid).price
        assert pr.deposit_amount() == price                                  # empty: the whole visit
    boss.post("/settings/parents-online", data={"action": "requests", "req_appt_on": "1",
                                                 "req_appt_pay": "paid", "req_appt_service": sid,
                                                 "req_appt_deposit": str(price * 10)})
    with clinic["app"].app_context():
        assert pr.deposit_amount() == price                                  # never more than the visit


def test_from_the_parents_page_into_the_familys_account(clinic):
    from app.extensions import db
    from app.models import ParentPage, ParentRequest, PatientCredit, Invoice
    from app.utils import parents_requests as pr, patient_credit

    _deposit_on(clinic)
    with clinic["app"].app_context():
        from app.models import Patient
        kid = db.session.get(Patient, clinic["ids"]["child"])
        req = ParentRequest(patient_id=kid.id, kind="appt", page_kind="p")
        req.booking_request = pr._booking_for(kid)
        db.session.add(req)
        db.session.add(ParentPage(kind="p", page_id="pgd", link_key="k" * 32, patient_id=kid.id))
        db.session.commit()
        rid, bid = req.id, req.booking_request_id
        (row,) = pr.for_page(kid)
        assert (row["t"], row["state"], row["pay"], row["price"], row["code"]) == ("appt", "new", "", 100, f"R{rid}")
        assert "عربون 100 ج.م" in [a for a in pr.asks() if a["t"] == "appt"][0]["note"]
        got = pr._take_claim({"kind": "p", "id": "pgd", "rq": pr.req_token(rid), "m": "wallet",
                              "ref": "W-9001", "at": 1})
        assert got is not None and got.pay_amount == 100
        db.session.commit()

    screen = clinic["sign_in"]("desk").get("/patients/parents-requests").get_data(as_text=True)
    assert f'data-pay-claim="{rid}"' in screen and "W-9001" in screen and "data-to-booking" in screen
    booking = clinic["sign_in"]("desk").get("/appointments/requests").get_data(as_text=True)
    assert "data-deposit-claimed" in booking and f'data-deposit="{bid}"' not in booking   # not recorded twice
    clinic["sign_in"]("desk").post("/patients/parents-requests", data={"action": "pay_ok", "req_id": rid})
    with clinic["app"].app_context():
        req = db.session.get(ParentRequest, rid)
        assert req.pay_state == "ok" and req.invoice is None and Invoice.query.count() == 0
        (credit,) = PatientCredit.query.all()
        assert (credit.kind, credit.amount, credit.method, credit.booking_request_id) == ("in", 100, "wallet", bid)
        assert "W-9001" in credit.note and f"B{bid}" in credit.note
        assert patient_credit.balance(clinic["ids"]["child"]) == 100
        assert pr.for_page(req.patient)[0]["pay"] == "ok"
    shown = clinic["sign_in"]("desk").get("/patients/parents-requests?show=all").get_data(as_text=True)
    assert "data-deposit-ok" in shown


def test_from_whatsapp_or_the_phone_on_the_booking_requests_screen(clinic):
    from app.extensions import db
    from app.models import PatientCredit
    from app.utils import patient_credit

    _deposit_on(clinic)
    bid = _booking(clinic)
    nofile = _booking(clinic, source="phone", patient=False)
    desk = clinic["sign_in"]("desk")
    page = desk.get("/appointments/requests").get_data(as_text=True)
    assert f'data-deposit="{bid}"' in page and "data-deposit-form" in page
    assert "data-deposit-wa" in page and f"B{nofile}" in page                # the message carries the code
    assert "data-deposit-needs-file" in page
    # a request with no child's file is refused
    desk.post(f"/appointments/requests/{nofile}/deposit", data={"amount": "100", "method": "instapay", "ref": "IP1"})
    # the doctor takes no money
    assert clinic["sign_in"]("doc").post(f"/appointments/requests/{bid}/deposit",
                                         data={"amount": "100", "method": "instapay"}).status_code in (302, 403)
    with clinic["app"].app_context():
        assert PatientCredit.query.count() == 0
    desk.post(f"/appointments/requests/{bid}/deposit", data={"amount": "80", "method": "instapay", "ref": "IP-555"})
    with clinic["app"].app_context():
        (credit,) = PatientCredit.query.all()
        assert (credit.amount, credit.method, credit.booking_request_id) == (80, "instapay", bid)
        assert patient_credit.balance(clinic["ids"]["child"]) == 80
        from app.models import ActivityLog
        assert ActivityLog.query.filter_by(action="booking_request.deposit").count() == 1
    page = desk.get("/appointments/requests").get_data(as_text=True)
    assert 'data-deposit-paid="80' in page

    # declined: it says «رجّعه», and no second deposit is taken
    desk.post(f"/appointments/requests/{bid}/decline", data={"reason": "مفيش مواعيد"})
    page = desk.get("/appointments/requests").get_data(as_text=True)
    assert 'data-deposit-give-back="80' in page
    desk.post(f"/appointments/requests/{bid}/deposit", data={"amount": "20", "method": "cash"})
    with clinic["app"].app_context():
        assert PatientCredit.query.count() == 1
        db.session.rollback()


def test_off_nothing_shows(clinic):
    _booking(clinic)
    page = clinic["sign_in"]("desk").get("/appointments/requests").get_data(as_text=True)
    assert "data-deposit=" not in page and "data-deposit-wa" not in page


def test_the_guide():
    from app.utils import handbook
    src = open(handbook.__file__, encoding="utf-8").read()
    assert "عربون الحجز (٢٧ ديسمبر)" in src and "Booking deposit (27 Dec)" in src
