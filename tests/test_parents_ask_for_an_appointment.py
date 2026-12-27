"""«اطلب ميعاد» from the family's page — PARENTS_ONLINE_PLAN.md أ-١٢.

The owner: «طبيب القلب محتاج التنبيهات دي تبقى مع الاهل ويتواصل معاهم».

Held here:

* off until the clinic turns it on, with no price (booked at the desk);
* what the family presses reaches «طلبات المواعيد» as a **request** —
  source «صفحة الأهل», the child on file, nobody's slot taken — and never
  the papers' screen or its count;
* the page says «مستني», then «اتحجز ✅» with the day and time once the desk
  books it, or «كلّموا العيادة» when the desk declines (the reason stays in
  the clinic) or the appointment is cancelled;
* a child whose heart review a doctor dated asks for that day, and the
  heart section points to the button.
"""
from datetime import datetime, time, timedelta

from tests.test_parents_ask_the_clinic import MOTHER, _ask, _check, _child_page, _offer, _secret  # noqa: F401
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_family_page_outside import _open
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture


def _asked(clinic, po):
    """Publish, open, press «اطلب ميعاد», pull. Returns (page_id, key, secret)."""
    _family(clinic)
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    check = _check(po, "p", page_id, key, secret)
    assert _ask(po, "p", page_id, check, "appt") == (200, {"ok": True})
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert pr.pull() == {"new": 1, "dropped": 0}
    return page_id, key, secret


def _booking(clinic):
    from app.models import BookingRequest
    with clinic["app"].app_context():
        b = BookingRequest.query.one()
        return {"id": b.id, "source": b.source, "status": b.status, "patient": b.patient_id,
                "wanted": b.wanted_date, "message": b.message, "appointment": b.appointment_id}


def _reqs(clinic):
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        return pp.payload(db.session.get(Patient, clinic["ids"]["child"]))["reqs"]


def test_off_until_turned_on_and_free(clinic):
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert "appt" not in pr.offered()
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert 'data-req-kind="appt"' in page and "data-req-appt-hint" in page
    # ي-٤ «وكمان هيتعمل في الحجز اون لاين»: a booking may ask for a deposit
    # now — but none until the clinic chooses one.
    assert 'value="free" selected' in page.split('name="req_appt_pay"')[1][:300]
    boss.post("/settings/parents-online", data={"action": "requests", "req_appt_on": "1"})
    with clinic["app"].app_context():
        assert pr.config("appt") == {"on": True, "pay": "free", "service_id": None, "when": "later",
                                     "deposit": 0}
        assert pr.deposit_amount() == 0
        (a,) = pr.asks()
        assert a["t"] == "appt" and "الاستقبال هيكلمكم" in a["note"] and "عربون" not in a["note"]


def test_the_request_goes_into_the_appointment_requests(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _offer(clinic, appt={})
    _asked(clinic, po)
    b = _booking(clinic)
    assert (b["source"], b["status"], b["patient"]) == ("parents", "pending", clinic["ids"]["child"])
    assert b["wanted"] is None and b["message"] == "طلب ميعاد من صفحة الأهل."
    from app.models import Appointment, ParentRequest
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        req = ParentRequest.query.one()
        assert req.kind == "appt" and req.booking_request_id == b["id"]
        assert Appointment.query.count() == 0       # a request holds no slot
        assert pr.waiting_count() == 0               # not a paper
    client = clinic["sign_in"]("doc")
    queue = client.get("/appointments/requests").get_data(as_text=True)
    assert 'data-source="parents"' in queue and "صفحة الأهل" in queue
    papers = client.get("/patients/parents-requests?show=all").get_data(as_text=True)
    assert f'data-req="{req.id}"' not in papers
    assert [(r["t"], r["state"]) for r in _reqs(clinic)] == [("appt", "new")]


def test_booked_shows_the_day_and_declined_says_call(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _offer(clinic, appt={})
    page_id, key, secret = _asked(clinic, po)
    from app.extensions import db
    from app.models import Appointment, BookingRequest
    day = (datetime.utcnow() + timedelta(days=9)).date()
    with clinic["app"].app_context():
        b = BookingRequest.query.one()
        a = Appointment(patient_id=b.patient_id, doctor_id=clinic["ids"]["doctor"],
                        appt_date=day, appt_time=time(10, 30), status="scheduled")
        db.session.add(a)
        db.session.flush()
        b.status, b.appointment_id, b.decided_at = "booked", a.id, datetime.utcnow()
        db.session.commit()
        aid = a.id
    (r,) = _reqs(clinic)
    assert r["state"] == "booked" and r["note_en"] == f"{day.isoformat()} · 10:30"
    assert r["note"] == f"\u2066{day.isoformat()} · 10:30\u2069"
    # The appointment cancelled: «call the clinic».
    with clinic["app"].app_context():
        db.session.get(Appointment, aid).status = "cancelled"
        db.session.commit()
    assert _reqs(clinic)[0]["state"] == "call"
    # Declined, with a reason the family does not see.
    with clinic["app"].app_context():
        b = BookingRequest.query.one()
        b.status, b.appointment_id, b.decline_reason = "declined", None, "سبب داخلي"
        db.session.commit()
    (r,) = _reqs(clinic)
    assert r["state"] == "call" and "سبب داخلي" not in str(r)


def test_a_heart_child_asks_for_the_doctors_day(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    from app.extensions import db
    from app.models import Measurement, Setting, User
    due = (datetime.utcnow() + timedelta(days=60)).date()
    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        Setting.set("parents_card_on_cardiology", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "cardiology"
        for code, text in (("defect_kind", "VSD"), ("next_cardio_review", due.isoformat())):
            db.session.add(Measurement(patient_id=clinic["ids"]["child"], code=code, panel="cardiology",
                                       value_text=text, recorded_at=datetime.utcnow()))
        db.session.commit()
    _offer(clinic, appt={})
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        body = pp.payload(db.session.get(Patient, clinic["ids"]["child"]))
        heart = next(s for s in body["sections"] if s["title"] == "❤️ متابعة القلب")
        assert "«طلب ميعاد»" in heart["note"] and "Ask for an appointment" in heart["note_en"]
    _asked(clinic, po)
    b = _booking(clinic)
    assert b["wanted"] == due and "مراجعة القلب" in b["message"]


def test_the_worker_takes_the_new_type(local_worker):  # noqa: F811
    import os
    src = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert "const REQ_TYPES = ['cert', 'vrep', 'med', 'appt', 'vax']" in src
    assert "ask_sent_appt" in src and "st_booked" in src and "st_call" in src
