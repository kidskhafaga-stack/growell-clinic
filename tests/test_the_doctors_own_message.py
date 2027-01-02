"""«رسائل الأطباء»: a doctor writes to the clinic's WhatsApp that they will not
be there, the program reads the days, and a person saves them as time off.

«الدكتور بعت تليفون العيادة انا معتذر يوم كذا ويوم كذا … فهو يستوعب
الرسايل ويشوف الرقم الدكتور ده متسجل مع فلان فلان، فيبعت … معتذر» (the
owner, 28 Dec 2026). The AI suggests and a person confirms: nothing reaches the
schedule, and no family is told, until someone presses save.
"""
from datetime import date, datetime, time, timedelta

import pytest

WED = date(2027, 1, 6)          # a Wednesday


@pytest.fixture
def doc(clinic):
    """The fixture's doctor with their own number, working 17:00–21:00 every
    day, and the reading switched on."""
    from app.extensions import db
    from app.models import DoctorSchedule, Setting, User

    with clinic["app"].app_context():
        u = db.session.get(User, clinic["ids"]["doctor"])
        u.phone = "01012345678"
        for wd in range(7):
            db.session.add(DoctorSchedule(doctor_id=u.id, weekday=wd, start_time=time(17, 0),
                                          end_time=time(21, 0), slot_minutes=30, is_active=True))
        Setting.set("doctor_note_mode", "on")
        db.session.commit()
        return u.id


def _read(clinic, doc, text, today=WED):
    from app.utils import doctor_note
    with clinic["app"].app_context():
        return [(p["first"], p["last"], p["start"], p["end"])
                for p in doctor_note.read(text, doc, today=today)]


@pytest.mark.parametrize("text, expected", [
    ("معتذر بكرة", [("2027-01-07", "2027-01-07", None, None)]),
    ("انا معتذر النهارده", [("2027-01-06", "2027-01-06", None, None)]),
    ("مش هقدر اجي بعد بكره", [("2027-01-08", "2027-01-08", None, None)]),
    ("معتذر يوم السبت ويوم الاتنين", [("2027-01-09", "2027-01-09", None, None),
                                      ("2027-01-11", "2027-01-11", None, None)]),
    ("معتذر من السبت لحد الاتنين", [("2027-01-09", "2027-01-11", None, None)]),
    ("مش هقدر اجي ١٥/١", [("2027-01-15", "2027-01-15", None, None)]),
    ("اجازة من 20 لـ 22 يناير", [("2027-01-20", "2027-01-22", None, None)]),
    ("مسافر 20 يناير", [("2027-01-20", "2027-01-20", None, None)]),
    ("معتذر يوم 9", [("2027-01-09", "2027-01-09", None, None)]),
    ("Sorry, I can't come tomorrow", [("2027-01-07", "2027-01-07", None, None)]),
])
def test_the_days_are_read_as_people_write_them(clinic, doc, text, expected):
    assert _read(clinic, doc, text) == expected


def test_todays_weekday_is_next_weeks_unless_they_say_this_one(clinic, doc):
    """Written on a Wednesday: «الأربع» is next week's — somebody away today
    says «النهارده» — and «الأربع ده» is today."""
    assert _read(clinic, doc, "معتذر الاربع")[0][0] == "2027-01-13"
    assert _read(clinic, doc, "معتذر الاربع الجاي")[0][0] == "2027-01-13"
    assert _read(clinic, doc, "معتذر الاربع ده")[0][0] == "2027-01-06"
    assert _read(clinic, doc, "معتذر السبت الجاي")[0][0] == "2027-01-09"


def test_weekdays_written_together_are_read_in_order(clinic, doc):
    """«معتذر السبت والاتنين» sent on a Saturday: next Saturday and the
    Monday after it — not this Monday, two days before the Saturday (the
    screenshot, 2 Jan 2027). «ده» still means this week's."""
    sat = date(2027, 1, 2)
    got = _read(clinic, doc, "معتذر يوم السبت والاتنين", today=sat)
    assert [g[0] for g in got] == ["2027-01-09", "2027-01-11"]
    got = _read(clinic, doc, "معتذر الخميس والاتنين والاربع", today=WED)
    assert [g[0] for g in got] == ["2027-01-07", "2027-01-11", "2027-01-13"]
    got = _read(clinic, doc, "معتذر الاتنين ده والسبت", today=date(2027, 1, 4))
    assert [g[0] for g in got] == ["2027-01-04", "2027-01-09"]
    # «من الخميس لحد الأحد» written on a Friday is one stretch.
    got = _read(clinic, doc, "اجازة من الخميس لحد الحد", today=date(2027, 1, 8))
    assert got[0][:2] == ("2027-01-14", "2027-01-17")


@pytest.mark.parametrize("text, expected", [
    ("معتذر يوم السبت والاتنين", [("2027-01-09", "2027-01-09", None, None),
                                   ("2027-01-11", "2027-01-11", None, None)]),
    ("وبكرة هتأخر لحد الساعة 7 معلش", [("2027-01-07", "2027-01-07", "17:00", "19:00")]),
    ("معتذر النهارده وبكرة", [("2027-01-06", "2027-01-06", None, None),
                              ("2027-01-07", "2027-01-07", None, None)]),
])
def test_and_stuck_to_a_day_is_still_the_day(clinic, doc, text, expected):
    assert _read(clinic, doc, text) == expected


@pytest.mark.parametrize("text, window", [
    ("معتذر بكرة من الساعة 5 لـ 7", ("17:00", "19:00")),
    ("مش هقدر بكرة من 6 م لـ 8 م", ("18:00", "20:00")),
    ("هتأخر بكرة لحد الساعة 7", ("17:00", "19:00")),
    ("معتذر بكرة بعد الساعة 8", ("20:00", "21:00")),
])
def test_an_hour_without_am_or_pm_is_read_inside_the_doctors_hours(clinic, doc, text, window):
    """«5» to a doctor who works 17:00–21:00 is five in the evening."""
    (first, last, start, end), = _read(clinic, doc, text)
    assert first == last == "2027-01-07"
    assert (start, end) == window


def test_a_range_of_days_in_january_is_days_not_hours(clinic, doc):
    assert _read(clinic, doc, "معتذر من 5 لـ 8 فبراير")[0][2:] == (None, None)


def test_a_day_long_gone_or_far_away_is_not_read(clinic, doc):
    # 5 January has gone by; next year's is too far ahead to be what was meant.
    assert _read(clinic, doc, "معتذر 5 يناير") == []


def test_words_that_do_not_say_away_are_not_time_off(clinic, doc):
    from app.utils import doctor_note
    assert not doctor_note.looks_away("صباح الخير، الطفل اللي كشف امبارح عامل ايه؟")
    assert not doctor_note.looks_away("ابعتولي جدول بكرة")
    assert doctor_note.looks_away("معتذرين عن بكرة")
    assert doctor_note.looks_away("انا في اجازة لحد الخميس")


# ------------------------------------------------------------- the message

def _in(clinic, phone, text, msg="m1"):
    from app.extensions import db
    from app.utils import inbound
    with clinic["app"].app_context():
        out = inbound.handle_inbound({"from_phone": phone, "text": text, "msg_id": msg}, "cloud_api")
        db.session.commit()
        return out


def _notes(clinic):
    from app.models import DoctorNote
    with clinic["app"].app_context():
        return [(n.doctor_id, n.read_by, n.state, n.periods) for n in DoctorNote.query.all()]


def test_the_doctors_message_becomes_a_suggestion_and_nothing_more(clinic, doc):
    from app.models import ScheduleException
    out = _in(clinic, "201012345678", "صباح الخير، معتذر بكرة")
    assert out["doctor_note"] is True
    assert out["away"] is False, "the doctor never gets «the clinic is closed»"
    (who, how, state, _periods), = _notes(clinic)
    assert (who, how, state) == (doc, "rules", "new")
    with clinic["app"].app_context():
        assert ScheduleException.query.count() == 0, "nothing reaches the schedule by itself"


def test_a_message_from_anyone_else_is_not_read(clinic, doc):
    _in(clinic, "201099999999", "معتذر بكرة")
    assert _notes(clinic) == []


def test_off_means_off(clinic, doc):
    from app.extensions import db
    from app.models import Setting
    with clinic["app"].app_context():
        Setting.set("doctor_note_mode", "off")
        db.session.commit()
    _in(clinic, "201012345678", "معتذر بكرة")
    assert _notes(clinic) == []


def test_the_doctor_chatting_is_not_time_off(clinic, doc):
    _in(clinic, "201012345678", "الحالة بتاعة الصبح محتاجة تحليل صورة دم")
    assert _notes(clinic) == []


def test_the_ai_is_asked_only_when_the_rules_found_no_day(clinic, doc, monkeypatch):
    from app.utils import ai
    from app.utils.clock import local_today
    asked = []
    day = (local_today() + timedelta(days=3)).isoformat()

    def chat(messages, system=None, feature=None, **_):
        asked.append((messages[0]["content"], feature))
        return {"ok": True, "text": '{"periods": [{"first": "%s", "last": "%s", "start": null, "end": null}]}'
                % (day, day)}
    monkeypatch.setattr(ai, "is_ready", lambda: True)
    monkeypatch.setattr(ai, "chat", chat)

    _in(clinic, "201012345678", "معتذر بكرة", msg="a")
    assert asked == [], "the rules read «بكرة» — no AI"
    _in(clinic, "201012345678", "معتذر أول الأسبوع ده إن شاء الله", msg="b")
    assert asked and asked[0][1] == "doctor_note"
    hows = sorted(n[1] for n in _notes(clinic))
    assert hows == ["ai", "rules"]


def test_a_day_the_ai_made_up_in_the_past_is_thrown_away(clinic, doc, monkeypatch):
    from app.utils import ai
    monkeypatch.setattr(ai, "is_ready", lambda: True)
    monkeypatch.setattr(ai, "chat", lambda *a, **k: {
        "ok": True, "text": '{"periods": [{"first": "2020-01-01", "last": "2020-01-01"}]}'})
    _in(clinic, "201012345678", "معتذر أول الأسبوع ده")
    (_, how, state, periods), = _notes(clinic)
    assert (how, state, periods) == ("none", "new", "[]")


# ------------------------------------------------------------- the person

@pytest.fixture
def waiting(clinic, doc):
    """A child booked tomorrow, and the doctor's «معتذر بكرة» waiting."""
    from app.extensions import db
    from app.models import Appointment, DoctorNote, Patient
    from app.utils.clock import local_today
    with clinic["app"].app_context():
        p = Patient(patient_number="DN1", full_name="ليلى سالم", gender="female",
                    date_of_birth=date(2022, 1, 1), is_active=True, own_phone="01011112222")
        db.session.add(p)
        db.session.flush()
        db.session.add(Appointment(patient_id=p.id, doctor_id=doc, status="scheduled",
                                   appt_date=local_today() + timedelta(days=1), appt_time=time(18, 0)))
        db.session.commit()
    _in(clinic, "201012345678", "معتذر بكرة")
    with clinic["app"].app_context():
        return DoctorNote.query.one().id


def test_the_page_shows_the_message_the_days_and_who_is_booked(clinic, waiting):
    boss = clinic["sign_in"]("boss")
    page = boss.get("/appointments/doctor-notes").get_data(as_text=True)
    assert f'data-dnote="{waiting}"' in page
    assert "معتذر بكرة" in page
    assert 'data-dnote-booked="1"' in page
    assert "data-dnote-save" in page and "data-dnote-dismiss" in page


def test_the_bell_says_a_doctor_wrote(clinic, waiting):
    from app.utils import notifications
    with clinic["app"].test_request_context("/"):
        keys = {i["key"]: i["count"] for i in notifications._compute()}
    assert keys.get("doctor_notes") == 1


def test_saving_the_day_is_the_time_off_form_and_closes_the_note(clinic, waiting):
    from app.models import DoctorNote, ScheduleException
    from app.utils.clock import local_today
    boss = clinic["sign_in"]("boss")
    tomorrow = (local_today() + timedelta(days=1)).isoformat()
    with clinic["app"].app_context():
        doctor_id = DoctorNote.query.one().doctor_id
    r = boss.post("/appointments/schedules/exception", data={
        "doctor_id": doctor_id, "exc_date": tomorrow, "is_full_day": "1", "reason": "اعتذار",
        "note_id": waiting, "note_period": 0})
    assert r.status_code == 302
    assert r.headers["Location"].endswith("/appointments/doctor-notes"), \
        "with the apology off, back to the list"
    with clinic["app"].app_context():
        assert ScheduleException.query.count() == 1
        assert DoctorNote.query.one().state == "applied"


def test_with_the_apology_on_saving_opens_the_apology(clinic, waiting):
    from app.extensions import db
    from app.models import DoctorNote, Setting
    from app.utils.clock import local_today
    with clinic["app"].app_context():
        Setting.set("apology_mode", "ask")
        db.session.commit()
        doctor_id = DoctorNote.query.one().doctor_id
    boss = clinic["sign_in"]("boss")
    r = boss.post("/appointments/schedules/exception", data={
        "doctor_id": doctor_id, "exc_date": (local_today() + timedelta(days=1)).isoformat(),
        "is_full_day": "1", "note_id": waiting, "note_period": 0})
    assert "/appointments/apology" in r.headers["Location"]


def test_not_time_off_saves_nothing(clinic, waiting):
    from app.models import DoctorNote, ScheduleException
    boss = clinic["sign_in"]("boss")
    boss.post("/appointments/doctor-notes", data={"note": waiting})
    with clinic["app"].app_context():
        assert DoctorNote.query.one().state == "dismissed"
        assert ScheduleException.query.count() == 0
    page = boss.get("/appointments/doctor-notes").get_data(as_text=True)
    assert "data-dnote-empty" in page and 'data-dnote-closed="dismissed"' in page


def test_the_manager_switches_it_and_the_page_says_when_it_is_off(clinic):
    from app.models import Setting
    boss = clinic["sign_in"]("boss")
    assert "data-dnote-off" in boss.get("/appointments/doctor-notes").get_data(as_text=True)
    assert "data-dnote-toggle" in boss.get("/appointments/rebook").get_data(as_text=True)
    boss.post("/appointments/apology/settings", data={"apology_mode": "off", "doctor_note_mode": "on"})
    with clinic["app"].app_context():
        assert Setting.get("doctor_note_mode") == "on"
    assert "data-dnote-off" not in boss.get("/appointments/doctor-notes").get_data(as_text=True)


def test_the_doors(clinic):
    boss = clinic["sign_in"]("boss")
    assert "/appointments/doctor-notes" in boss.get("/appointments/schedules").get_data(as_text=True)
    assert "/appointments/doctor-notes" in boss.get("/appointments/rebook").get_data(as_text=True)


def test_the_guide_says_it(clinic):
    from app.utils import handbook
    text = open(handbook.__file__, encoding="utf-8").read()
    assert "رسائل الأطباء" in text and "Doctors' messages" in text
