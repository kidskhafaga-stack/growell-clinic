"""The website's booking offers only what is still free (WEBSITE_PLAN.md م-١٧).

The owner, 27 Dec 2026: «انا عايزه يطلع بس المواعيد المتاحه على البرنامج لو فى
مواعيد محجوزه ميطلعاش حسب حجز العيادة بالرقم او بالتوقيت», and: «ممكن عيادة
تعمل الحجز بالدور وتحدد العدد وممكن تحدد العدد اون لاين وفى العيادة محتاجه
تعديل» — with unused online places opening to the clinic on the day itself
(«تتفتح للعيادة يوم الكشف»).

What is held here:

* a window can keep part of its cap for online (never more than the cap);
* until the day, the desk books only the clinic's part and an online request
  only the online part; on the day, the desk may take what online left;
  with no online number, nothing changes for the desk;
* what the site offers follows the clinic's «ترتيب الكشف»: by time, the free
  times less those families already asked for online; by turn, the places
  left; a doctor's day off is not offered;
* it is off until the clinic turns it on, and goes out with the site only then;
* the site's requests come in with the time the family picked, and the
  heartbeat brings them in and sends what is free again.
"""
import os
import sys
from datetime import time, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


@pytest.fixture()
def boss(clinic):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("mod_enabled:website", "1")
        clinic["db"].session.commit()
    return clinic["sign_in"]("boss")


def _day(n=3):
    from app.utils.clock import local_today

    return local_today() + timedelta(days=n)


def _window(clinic, day, start=(15, 0), end=(16, 0), cap=None, online=None):
    from app.models import DoctorSchedule

    with clinic["app"].app_context():
        clinic["db"].session.add(DoctorSchedule(
            doctor_id=clinic["ids"]["doctor"], weekday=day.weekday(),
            start_time=time(*start), end_time=time(*end), slot_minutes=15,
            max_patients=cap, online_patients=online))
        clinic["db"].session.commit()


def _book(clinic, day, at, online=False, status="scheduled"):
    from app.models import Appointment, BookingRequest

    with clinic["app"].app_context():
        db = clinic["db"]
        appt = Appointment(patient_id=clinic["ids"]["child"], doctor_id=clinic["ids"]["doctor"],
                           appt_date=day, appt_time=time(*at), status=status)
        db.session.add(appt)
        db.session.flush()
        if online:
            db.session.add(BookingRequest(contact_name="أم كريم", contact_phone="01001234567",
                                          source="website", status="booked",
                                          appointment_id=appt.id, wanted_date=day))
        db.session.commit()


def _ask(clinic, day, at=None):
    """A family's online request the clinic has not booked yet."""
    from app.models import BookingRequest

    with clinic["app"].app_context():
        clinic["db"].session.add(BookingRequest(
            contact_name="أم ليلى", contact_phone="01001234568", source="website",
            status="pending", wanted_date=day, wanted_time=at))
        clinic["db"].session.commit()


def _set(clinic, **values):
    from app.models import Setting

    with clinic["app"].app_context():
        for k, v in values.items():
            Setting.set(k, v)
        clinic["db"].session.commit()


# ------------------------------------------------------- the clinic's side
def test_the_desk_and_online_each_book_their_part_until_the_day(clinic):
    from app.utils import appointments as ap

    day = _day()
    _window(clinic, day, cap=4, online=2)
    _book(clinic, day, (15, 0))
    _book(clinic, day, (15, 15))
    with clinic["app"].app_context():
        assert ap.available_slots(clinic["ids"]["doctor"], day) == []          # the desk's two are used
        assert ap.available_slots(clinic["ids"]["doctor"], day, online=True) == ["15:30", "15:45"]
    _book(clinic, day, (15, 30), online=True)
    _book(clinic, day, (15, 45), online=True)
    with clinic["app"].app_context():
        assert ap.available_slots(clinic["ids"]["doctor"], day, online=True) == []


def test_on_the_day_what_online_left_opens_to_the_clinic(clinic):
    from app.utils import appointments as ap
    from app.utils.clock import local_today

    today, later = local_today(), _day()
    for d in (today, later):
        _window(clinic, d, start=(0, 0), end=(23, 59), cap=3, online=2)
        _book(clinic, d, (0, 0))
    with clinic["app"].app_context():
        doc = clinic["ids"]["doctor"]
        assert ap.day_is_full(doc, later, ap.schedules_for(doc, later)) is True
        assert ap.day_is_full(doc, today, ap.schedules_for(doc, today)) is False


def test_no_online_number_changes_nothing_for_the_desk(clinic):
    from app.utils import appointments as ap

    day = _day()
    _window(clinic, day, cap=2)
    _book(clinic, day, (15, 0))
    with clinic["app"].app_context():
        assert ap.available_slots(clinic["ids"]["doctor"], day) == ["15:15", "15:30", "15:45"]
    _book(clinic, day, (15, 15))
    with clinic["app"].app_context():
        assert ap.available_slots(clinic["ids"]["doctor"], day) == []


def test_the_schedule_screen_keeps_the_online_number_within_the_cap(clinic):
    from app.models import DoctorSchedule

    desk = clinic["sign_in"]("boss")
    page = desk.get("/appointments/schedules").get_data(as_text=True)
    assert "data-online-patients" in page
    desk.post("/appointments/schedules", data={
        "doctor_id": clinic["ids"]["doctor"], "weekday": 5, "start_time": "15:00",
        "end_time": "18:00", "slot_minutes": 15, "max_patients": 10, "online_patients": 25})
    with clinic["app"].app_context():
        row = DoctorSchedule.query.filter_by(weekday=5).one()
        assert (row.max_patients, row.online_patients) == (10, 10)
    assert "data-online-share" in desk.get("/appointments/schedules").get_data(as_text=True)


def test_an_online_request_books_into_the_online_places(clinic):
    from app.models import BookingRequest

    day = _day()
    _window(clinic, day, cap=2, online=1)
    _book(clinic, day, (15, 0))
    with clinic["app"].app_context():
        row = BookingRequest(contact_name="أم آدم", contact_phone="01001234569",
                             source="website", status="pending", wanted_date=day)
        clinic["db"].session.add(row)
        clinic["db"].session.commit()
        rid = row.id
    desk = clinic["sign_in"]("boss")
    q = f"/appointments/slots?doctor_id={clinic['ids']['doctor']}&date={day.isoformat()}"
    assert desk.get(q).get_json()["slots"] == []
    assert desk.get(q + f"&from_request={rid}").get_json()["slots"] == ["15:15", "15:30", "15:45"]


# ------------------------------------------------------ what the site gets
def test_by_time_the_site_gets_the_free_times_less_those_asked_for(clinic):
    from app.utils import site_outside

    day = _day()
    _set(clinic, queue_mode="time", site_free_days="7")
    _window(clinic, day)
    _book(clinic, day, (15, 0))
    _ask(clinic, day, "15:30")
    with clinic["app"].app_context():
        got = site_outside.availability()
    assert got["mode"] == "time"
    mine = [x for x in got["days"] if x["d"] == day.isoformat()]
    assert mine == [{"d": day.isoformat(), "slots": ["15:15", "15:45"]}]
    # Days the doctor does not work are not offered.
    assert len(got["days"]) == 1


def test_by_turn_the_site_gets_the_places_left_with_the_online_share(clinic):
    from app.utils import site_outside

    day, other = _day(), _day(4)
    _set(clinic, queue_mode="number", site_free_days="7")
    _window(clinic, day, cap=10, online=3)
    _window(clinic, other)                                   # no cap: just open
    _book(clinic, day, (15, 0), online=True)
    _ask(clinic, day)
    with clinic["app"].app_context():
        got = {x["d"]: x for x in site_outside.availability()["days"]}
    assert got[day.isoformat()] == {"d": day.isoformat(), "left": 1}
    assert got[other.isoformat()] == {"d": other.isoformat(), "open": True}


def test_a_day_off_is_not_offered(clinic):
    from app.models import ScheduleException
    from app.utils import site_outside

    day = _day()
    _set(clinic, queue_mode="time", site_free_days="7")
    _window(clinic, day)
    with clinic["app"].app_context():
        clinic["db"].session.add(ScheduleException(doctor_id=clinic["ids"]["doctor"],
                                                   exc_date=day, is_full_day=True))
        clinic["db"].session.commit()
        assert site_outside.availability()["days"] == []


def test_it_is_off_until_the_clinic_turns_it_on(clinic, boss):
    from app.utils import site_outside

    _window(clinic, _day())
    with clinic["app"].app_context():
        assert site_outside.free_on() is False
        assert "availability" not in site_outside.bundle()
    page = boss.get("/website/?tab=hours").get_data(as_text=True)
    assert "data-site-free" in page and "data-free-preview" not in page
    boss.post("/website/", data={"action": "free", "tab": "hours", "free_on": "1", "free_days": "500"})
    with clinic["app"].app_context():
        assert site_outside.free_on() is True
        assert site_outside.free_days() == site_outside.FREE_DAYS_MAX
        assert site_outside.bundle()["availability"]["days"]
    assert "data-free-preview" in boss.get("/website/?tab=hours").get_data(as_text=True)


def test_the_sites_requests_come_in_with_the_time_and_free_places_go_out(clinic, monkeypatch):
    from app.models import BookingRequest
    from app.utils import site_outside

    day = _day()
    _set(clinic, site_free_slots="1", queue_mode="time")
    _window(clinic, day)
    calls = []

    def fake(method, path, payload=None):
        calls.append((method, path, payload))
        if path == "/api/bookings":
            return {"bookings": [{"id": "a" * 24, "name": "أم يوسف", "phone": "01001234560",
                                  "wanted_date": day.isoformat(), "wanted_time": "15:15"}]}
        return {"ok": True}

    monkeypatch.setattr(site_outside, "_call", fake)
    monkeypatch.setattr(site_outside, "configured", lambda: True)
    with clinic["app"].app_context():
        assert site_outside.maybe_sync() == 1
        row = BookingRequest.query.filter_by(source="website").one()
        assert (row.wanted_date, row.wanted_time) == (day, "15:15")
        sent = [p for m, path, p in calls if path == "/api/availability"][0]
        assert "15:15" not in sent["days"][0]["slots"]           # asked for: not offered again
        assert site_outside.maybe_sync() is None                  # not again within minutes


# ------------------------------------- «الأونلاين يبدأ من» (the doctor's choice)
def _window_from(clinic, day, online_from, cap=None):
    from app.models import DoctorSchedule

    with clinic["app"].app_context():
        clinic["db"].session.add(DoctorSchedule(
            doctor_id=clinic["ids"]["doctor"], weekday=day.weekday(),
            start_time=time(15, 0), end_time=time(16, 0), slot_minutes=15,
            max_patients=cap, online_from=online_from))
        clinic["db"].session.commit()


def test_online_books_from_the_time_the_doctor_chose(clinic):
    """«الطبيب يقدر يتحكم احجز من رقم كذا اون لاين او من تقيت كذا»."""
    from app.utils import appointments as ap

    day = _day()
    _window_from(clinic, day, "15:30")
    with clinic["app"].app_context():
        doc = clinic["ids"]["doctor"]
        assert ap.available_slots(doc, day, online=True) == ["15:30", "15:45"]
        assert ap.available_slots(doc, day) == ["15:00", "15:15", "15:30", "15:45"]


def test_online_books_from_the_turn_number_the_doctor_chose(clinic):
    from app.utils import appointments as ap
    from app.utils import site_outside

    day = _day()
    _set(clinic, queue_mode="number", site_free_days="7")
    _window_from(clinic, day, "3", cap=4)                 # turns 3 and 4 are online's
    with clinic["app"].app_context():
        assert ap.available_slots(clinic["ids"]["doctor"], day, online=True) == ["15:30", "15:45"]
        got = {x["d"]: x for x in site_outside.availability()["days"]}
    assert got[day.isoformat()]["left"] == 2


def test_the_schedule_screen_keeps_where_online_starts(clinic):
    from app.models import DoctorSchedule

    desk = clinic["sign_in"]("boss")
    _set(clinic, queue_mode="time")
    assert 'type="time" id="online_from"' in desk.get("/appointments/schedules").get_data(as_text=True)
    for weekday, raw, kept in ((5, "17:00", "17:00"), (6, "11", "11"), (0, "rubbish", None)):
        desk.post("/appointments/schedules", data={
            "doctor_id": clinic["ids"]["doctor"], "weekday": weekday, "start_time": "15:00",
            "end_time": "18:00", "slot_minutes": 15, "online_from": raw})
        with clinic["app"].app_context():
            assert DoctorSchedule.query.filter_by(weekday=weekday).one().online_from == kept
    page = desk.get("/appointments/schedules").get_data(as_text=True)
    assert "data-online-from" in page
    _set(clinic, queue_mode="number")
    assert 'type="number" id="online_from"' in desk.get("/appointments/schedules").get_data(as_text=True)
