"""The doctor apologises: the booked families get the nearest time after it,
kept for them, and first place on the list if nobody answers.

«اعتذار يتبعت للحالات الحجزه … ولهم الاولوية فى اقرب وقت … بعد تاريخ
الاعتذار» (the owner, 28 Dec 2026), the way chosen: «ميعاد مقترح محجوز ليهم».
"""
from datetime import date, datetime, time, timedelta

import pytest


@pytest.fixture
def day(clinic):
    """A doctor who works every day 09:00–11:00 in half hours, three children
    booked on a day next week, one of them with a phone."""
    from app.extensions import db
    from app.models import Appointment, DoctorSchedule, Patient, Setting
    from app.utils.clock import local_today

    with clinic["app"].app_context():
        doc = clinic["ids"]["doctor"]
        for wd in range(7):
            db.session.add(DoctorSchedule(doctor_id=doc, weekday=wd, start_time=time(9, 0),
                                          end_time=time(11, 0), slot_minutes=30, is_active=True))
        off = local_today() + timedelta(days=7)
        kids = []
        for i, (name, phone) in enumerate((("ليلى سالم", "01011112222"), ("عمر نبيل", None),
                                           ("سارة حسن", "01033334444"))):
            p = Patient(patient_number=f"AP{i}", full_name=name, gender="female",
                        date_of_birth=date(2022, 1, 1), is_active=True, own_phone=phone)
            db.session.add(p)
            db.session.flush()
            a = Appointment(patient_id=p.id, doctor_id=doc, appt_date=off,
                            appt_time=time(9 + i // 2, 30 * (i % 2)), status="scheduled",
                            created_at=datetime.utcnow() + timedelta(seconds=i))
            db.session.add(a)
            kids.append(a)
        Setting.set("clinic_name", "GROWELL Clinic")
        Setting.set("apology_mode", "ask")
        db.session.commit()
        return {"doc": doc, "off": off, "ids": [a.id for a in kids]}


def _off(boss, day, **extra):
    data = {"doctor_id": day["doc"], "exc_date": day["off"].isoformat(), "is_full_day": "1",
            "reason": "مؤتمر"}
    data.update(extra)
    return boss.post("/appointments/schedules/exception", data=data)


def test_time_off_over_bookings_opens_the_apology(clinic, day):
    boss = clinic["sign_in"]("boss")
    r = _off(boss, day)
    assert r.status_code == 302 and "/appointments/apology" in r.headers["Location"]
    page = boss.get(r.headers["Location"]).get_data(as_text=True)
    assert page.count("data-apology-row=") == 3
    assert "data-apology-send" in page and "data-no-phone" in page


def test_proposals_keep_the_booking_order_after_the_time_off(clinic, day):
    from app.models import Appointment
    from app.utils import apology
    with clinic["app"].app_context():
        _ = clinic
        appts = Appointment.query.filter(Appointment.id.in_(day["ids"])).order_by(Appointment.created_at).all()
        rows = apology.proposals(day["doc"], appts, day["off"])
        nxt = day["off"] + timedelta(days=1)
        assert [(r[1], r[2]) for r in rows] == [(nxt, "09:00"), (nxt, "09:30"), (nxt, "10:00")]


def test_the_press_moves_keeps_and_tells(clinic, day):
    boss = clinic["sign_in"]("boss")
    _off(boss, day)
    r = boss.post("/appointments/apology", data={
        "doctor_id": day["doc"], "first": day["off"].isoformat(), "last": day["off"].isoformat(),
        "appt": [str(i) for i in day["ids"]], "reason": "مؤتمر"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/appointments/rebook")
    from app.models import Appointment, AppointmentHold, MessageLog
    with clinic["app"].app_context():
        holds = AppointmentHold.query.order_by(AppointmentHold.id).all()
        assert [h.state for h in holds] == ["waiting"] * 3
        first = db_get(Appointment, holds[0].appointment_id)
        assert first.appt_date == day["off"] + timedelta(days=1) and first.status == "scheduled"
        assert first.rescheduled_from.startswith(day["off"].isoformat())
        sent = MessageLog.query.filter_by(template_type="doctor_apology").all()
        assert len(sent) == 2, "the child with no number gets no message"
        assert "نعتذر" in sent[0].body and "أكّد" in sent[0].body
    page = boss.get("/appointments/rebook").get_data(as_text=True)
    assert page.count("data-hold=") == 3 and "data-hold-confirm" in page


def db_get(model, pk):
    from app.extensions import db
    return db.session.get(model, pk)


def test_a_reply_of_confirm_keeps_the_time(clinic, day):
    from app.models import AppointmentHold, MessageLog
    from app.utils import apology
    with clinic["app"].app_context():
        apology.apply(day["doc"], day["ids"])
        log = MessageLog(direction="in", to_phone="201011112222", body="أكّد 🙏", provider="cloud",
                         status="received")
        assert apology.on_reply(log) is not None
        states = [h.state for h in AppointmentHold.query.order_by(AppointmentHold.id).all()]
        assert states == ["confirmed", "waiting", "waiting"]
        other = MessageLog(direction="in", to_phone="201011112222", body="ممكن ميعاد بدري؟",
                           provider="cloud", status="received")
        assert apology.on_reply(other) is None, "a question is for a person"


def test_no_answer_in_time_gives_the_time_back_and_keeps_the_family_first(clinic, day):
    from app.models import Appointment, AppointmentHold
    from app.utils import apology
    with clinic["app"].app_context():
        apology.apply(day["doc"], day["ids"])
        assert apology.expire(datetime.utcnow() + timedelta(hours=apology.hold_hours() + 1)) == 3
        h = AppointmentHold.query.first()
        assert h.state == "released"
        assert db_get(Appointment, h.appointment_id).status == "cancelled"
        assert [x.state for x in apology.open_holds()] == ["released"] * 3
    boss = clinic["sign_in"]("boss")
    from app.utils import notifications
    with clinic["app"].app_context():
        notifications.invalidate()
    html = boss.get("/appointments/rebook").get_data(as_text=True)
    assert html.count('data-hold-state="released"') == 3


def test_the_desk_settles_each_one(clinic, day):
    from app.models import Appointment, AppointmentHold
    from app.utils import apology
    with clinic["app"].app_context():
        holds = apology.apply(day["doc"], day["ids"])
        ids = [h.id for h in holds]
    desk = clinic["sign_in"]("desk")
    assert desk.post("/appointments/rebook", data={"hold": ids[0], "action": "confirm"}).status_code == 302
    desk.post("/appointments/rebook", data={"hold": ids[1], "action": "cancel"})
    desk.post("/appointments/rebook", data={"hold": ids[2], "action": "settled"})
    with clinic["app"].app_context():
        got = {h.id: h.state for h in AppointmentHold.query.all()}
        assert got == {ids[0]: "confirmed", ids[1]: "cancelled", ids[2]: "moved"}
        cancelled = db_get(Appointment, AppointmentHold.query.get(ids[1]).appointment_id)
        assert cancelled.status == "cancelled"


def test_the_schedules_screen_keeps_saying_until_somebody_acts(clinic, day):
    boss = clinic["sign_in"]("boss")
    _off(boss, day)
    html = boss.get(f"/appointments/schedules?doctor_id={day['doc']}").get_data(as_text=True)
    assert "data-apology-untold" in html and "data-to-rebook" in html
    from app.utils import apology
    with clinic["app"].app_context():
        apology.apply(day["doc"], day["ids"])
    html = boss.get(f"/appointments/schedules?doctor_id={day['doc']}").get_data(as_text=True)
    assert "data-apology-untold" not in html


def test_a_few_hours_off_moves_only_the_bookings_inside(clinic, day):
    from app.utils import apology
    with clinic["app"].app_context():
        hit = apology.affected(day["doc"], day["off"], day["off"], time(9, 0), time(9, 45))
        assert len(hit) == 2


def test_the_board_and_the_bell_open_the_list(clinic, day):
    from app.utils import apology, notifications
    with clinic["app"].app_context():
        apology.apply(day["doc"], day["ids"])
        apology.expire(datetime.utcnow() + timedelta(days=3))
        notifications.invalidate()
    boss = clinic["sign_in"]("boss")
    board = boss.get(f"/appointments/?date={day['off'].isoformat()}").get_data(as_text=True)
    assert "data-rebook-link" in board
    with clinic["app"].app_context():
        from flask_login import login_user
        from app.extensions import db
        from app.models import User
        with clinic["app"].test_request_context():
            login_user(db.session.get(User, clinic["ids"]["admin"]))
            keys = [i["key"] for i in notifications._compute()]
        assert "apology_rebook" in keys


def test_off_by_default_nothing_changes(clinic, day):
    """«تبقى فيتشر مفتوحة ونقدر نتحكم فيها»: a clinic that never turned it on
    saves its time off exactly as before."""
    from app.models import AppointmentHold, Setting
    with clinic["app"].app_context():
        Setting.set("apology_mode", "")
        from app.extensions import db
        db.session.commit()
    boss = clinic["sign_in"]("boss")
    r = _off(boss, day)
    assert "/appointments/schedules" in r.headers["Location"]
    html = boss.get(r.headers["Location"]).get_data(as_text=True)
    assert "data-apology-untold" not in html and "#settings" in html
    with clinic["app"].app_context():
        assert AppointmentHold.query.count() == 0


def test_auto_sends_as_soon_as_the_time_off_is_saved(clinic, day):
    from app.models import AppointmentHold, Setting
    with clinic["app"].app_context():
        Setting.set("apology_mode", "auto")
        from app.extensions import db
        db.session.commit()
    boss = clinic["sign_in"]("boss")
    r = _off(boss, day)
    assert r.headers["Location"].endswith("/appointments/rebook")
    with clinic["app"].app_context():
        assert [h.state for h in AppointmentHold.query.all()] == ["waiting"] * 3


def test_ask_them_to_book_again_lets_the_time_go_and_puts_them_first(clinic, day):
    from app.models import Appointment, AppointmentHold, MessageLog
    boss = clinic["sign_in"]("boss")
    boss.post("/appointments/apology", data={
        "doctor_id": day["doc"], "first": day["off"].isoformat(), "last": day["off"].isoformat(),
        "appt": [str(i) for i in day["ids"]], "how": "rebook"})
    with clinic["app"].app_context():
        holds = AppointmentHold.query.all()
        assert [h.state for h in holds] == ["released"] * 3
        assert all(db_get(Appointment, h.appointment_id).status == "cancelled" for h in holds)
        sent = MessageLog.query.filter_by(template_type="doctor_apology_rebook").all()
        assert len(sent) == 2 and "الأولوية" in sent[0].body


def test_the_settings_are_the_administrators(clinic, day):
    desk = clinic["sign_in"]("desk")
    assert desk.post("/appointments/apology/settings", data={"apology_mode": "auto"}).status_code in (302, 403)
    from app.models import Setting
    with clinic["app"].app_context():
        assert Setting.get("apology_mode") == "ask"
    boss = clinic["sign_in"]("boss")
    boss.post("/appointments/apology/settings", data={"apology_mode": "auto", "apology_style": "rebook",
                                                      "apology_hours": "500"})
    with clinic["app"].app_context():
        assert (Setting.get("apology_mode"), Setting.get("apology_style"), Setting.get("apology_hold_hours")) == ("auto", "rebook", "96")
    html = boss.get("/appointments/rebook").get_data(as_text=True)
    assert 'data-apology-mode="auto"' in html


def test_nobody_ticked_comes_back_to_the_same_screen(clinic, day):
    boss = clinic["sign_in"]("boss")
    r = boss.post("/appointments/apology", data={
        "doctor_id": day["doc"], "first": day["off"].isoformat(), "last": day["off"].isoformat()})
    loc = r.headers["Location"]
    # Built from the checked values with url_for, not from the request's URL.
    assert r.status_code == 302 and loc.startswith("/appointments/apology?")
    assert f"doctor_id={day['doc']}" in loc and f"first={day['off'].isoformat()}" in loc
