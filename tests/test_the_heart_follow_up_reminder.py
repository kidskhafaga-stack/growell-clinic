"""The heart follow-up reminder — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٧.

The request: alerts and reminders from what exists, and *«النتايج تتراجع مع
استشاري القلب قبل ما التنبيهات تشتغل على مرضى فعليين»*.

What is held:

* the reminder is **off** after an update: no tab, no row on the day's list,
  nothing sent — and the visit alert «متابعة القلب فات ميعادها» is not tied
  to the switch (it stays as it was, PR #630);
* only a doctor who works the heart panel switches it on, after ticking that
  the dates were reviewed; the administrator can switch it off but not on;
  who switched it on and when is kept, and the switch is logged;
* once on, the day's list has the child whose date is within the clinic's
  days or gone by, with nothing booked — not the one whose date is far, not
  the one with a booking, not the one who asked not to be written to;
* sending asks every question again: twice in a row sends once, and the
  family is not reminded again inside the guard;
* a reminder still in the queue is dropped once the family books;
* «قايمة أطفال الفتحات» says booked / reminded / send under the date.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _put, _table, heart  # noqa: E402,F401


@pytest.fixture()
def due_soon(heart):
    """An ASD reviewed 80 days ago on a 3-month table: due in about ten days.
    The child has a phone, and the messages part is on."""
    from app.models import Patient, Setting

    with heart["app"].app_context():
        Setting.set("mod_enabled:messages", "1")
        heart["db"].session.get(Patient, heart["ids"]["child"]).own_phone = "01000000001"
        heart["db"].session.commit()
    _put(heart, "defect_kind", text="ASD", days_ago=80)
    _table(heart, [{"defects": ["ASD"], "months": 3}])
    return heart


def _turn_on(c, who="doc", days=14, checked=True):
    data = {"on": "1", "days": str(days)}
    if checked:
        data["checked"] = "1"
    return c["sign_in"](who).post("/panels/cardio-followup/reminders", data=data)


def _worklist(c):
    from app.utils import worklist

    with c["app"].app_context():
        # The heart rows only: the fixture's child may have a birthday near.
        return [(r["kind"], r["patient"].id) for r in worklist.today_list()
                if r["kind"] == "cardio"]


def _logs(c):
    from app.models import MessageLog

    with c["app"].app_context():
        return [(m.template_type, m.status, m.patient_id) for m in
                MessageLog.query.filter_by(template_type="cardio_followup_due").all()]


def _book(c, days_ahead=5, status="scheduled"):
    from datetime import time

    from app.models import Appointment
    from app.utils.clock import local_today

    with c["app"].app_context():
        c["db"].session.add(Appointment(
            patient_id=c["ids"]["child"], doctor_id=c["ids"]["doctor"],
            appt_date=local_today() + timedelta(days=days_ahead), appt_time=time(10, 0),
            status=status))
        c["db"].session.commit()


def test_off_after_an_update_and_the_visit_alert_is_not_its(due_soon):
    from app.utils import cardio_followup as sched

    with due_soon["app"].app_context():
        assert sched.reminders_on() is False
    assert _worklist(due_soon) == []
    desk = due_soon["sign_in"]("desk")
    assert "data-worklist-cardio" not in desk.get("/messages/today").get_data(as_text=True)
    assert "kind=cardio" not in desk.get("/messages/today").get_data(as_text=True)
    # Pressing the link anyway sends nothing.
    desk.get(f"/messages/cardio-followup/{due_soon['ids']['child']}")
    assert _logs(due_soon) == []
    page = due_soon["sign_in"]("boss").get("/panels/cardio-followup").get_data(as_text=True)
    assert 'data-cardio-remind="off"' in page and "data-cardio-remind-waits" in page


def test_the_visit_alert_fires_with_the_reminder_off(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=120)
    _table(heart, [{"defects": ["ASD"], "months": 3}])
    assert "cardio_fu_late" in _fired(heart, ["cardiology"])


def test_only_the_heart_doctor_switches_it_on_after_ticking(due_soon):
    from app.models import ActivityLog
    from app.utils import cardio_followup as sched

    assert _turn_on(due_soon, who="boss").status_code == 403
    _turn_on(due_soon, checked=False)
    with due_soon["app"].app_context():
        assert sched.reminders_on() is False
    assert _turn_on(due_soon, who="desk").status_code in (403, 404)
    _turn_on(due_soon, days=10)
    with due_soon["app"].app_context():
        st = sched.reminders_state()
        assert st["on"] and st["days"] == 10 and st["by"].id == due_soon["ids"]["doctor"]
        assert st["at"]
        assert ActivityLog.query.filter_by(action="cardio_reminders_on").count() == 1
    page = due_soon["sign_in"]("boss").get("/panels/cardio-followup").get_data(as_text=True)
    assert 'data-cardio-remind="on"' in page and "د. أحمد" in page
    # The administrator switches it off.
    due_soon["sign_in"]("boss").post("/panels/cardio-followup/reminders", data={"off": "1"})
    with due_soon["app"].app_context():
        assert sched.reminders_on() is False
        assert ActivityLog.query.filter_by(action="cardio_reminders_off").count() == 1


def test_days_are_kept_within_bounds(due_soon):
    from app.utils import cardio_followup as sched

    _turn_on(due_soon, days=500)
    with due_soon["app"].app_context():
        assert sched.remind_days() == sched.REMIND_MAX_DAYS


def test_on_the_day_list_only_when_near_and_nothing_booked(due_soon):
    child = due_soon["ids"]["child"]
    _turn_on(due_soon, days=5)
    assert ("cardio", child) not in _worklist(due_soon), "ten days away, five-day window"
    _turn_on(due_soon, days=14)
    assert ("cardio", child) in _worklist(due_soon)
    page = due_soon["sign_in"]("desk").get("/messages/today?kind=cardio").get_data(as_text=True)
    assert "data-worklist-cardio" in page and f"/messages/cardio-followup/{child}" in page
    _book(due_soon)
    assert ("cardio", child) not in _worklist(due_soon), "booked: nothing to remind"


def test_a_late_child_with_nothing_booked_is_on_it(heart):
    from app.models import Patient, Setting

    with heart["app"].app_context():
        Setting.set("mod_enabled:messages", "1")
        heart["db"].session.get(Patient, heart["ids"]["child"]).own_phone = "01000000001"
        heart["db"].session.commit()
    _put(heart, "defect_kind", text="VSD", days_ago=200)
    _table(heart, [{"defects": ["VSD"], "months": 3}])
    _turn_on(heart)
    assert ("cardio", heart["ids"]["child"]) in _worklist(heart)
    _book(heart, status="cancelled")
    assert ("cardio", heart["ids"]["child"]) in _worklist(heart), "a cancelled booking is not one"


def test_the_opt_out_is_kept(due_soon):
    from app.models import Patient

    _turn_on(due_soon)
    with due_soon["app"].app_context():
        due_soon["db"].session.get(Patient, due_soon["ids"]["child"]).wa_opt_out = True
        due_soon["db"].session.commit()
    assert _worklist(due_soon) == []
    due_soon["sign_in"]("desk").get(f"/messages/cardio-followup/{due_soon['ids']['child']}")
    assert _logs(due_soon) == []


def test_sending_twice_sends_once_and_the_guard_holds(due_soon):
    child = due_soon["ids"]["child"]
    _turn_on(due_soon)
    desk = due_soon["sign_in"]("desk")
    desk.get(f"/messages/cardio-followup/{child}")
    desk.get(f"/messages/cardio-followup/{child}")
    (log,) = _logs(due_soon)
    assert log[2] == child
    assert ("cardio", child) not in _worklist(due_soon)
    from app.models import MessageLog
    with due_soon["app"].app_context():
        m = MessageLog.query.filter_by(template_type="cardio_followup_due").one()
        assert "متابعة القلب" in m.body
        m.created_at = m.created_at - timedelta(days=20)
        due_soon["db"].session.commit()
    assert ("cardio", child) in _worklist(due_soon), "past the guard: on the list again"


def test_a_queued_reminder_is_dropped_once_the_family_books(due_soon):
    from app.models import MessageLog
    from app.utils import cardio_followup as sched

    _turn_on(due_soon)
    with due_soon["app"].app_context():
        log = MessageLog(patient_id=due_soon["ids"]["child"], body="x", status="scheduled",
                         template_type="cardio_followup_due")
        due_soon["db"].session.add(log)
        due_soon["db"].session.commit()
        assert sched.still_wanted(log) is True
    _book(due_soon)
    with due_soon["app"].app_context():
        log = MessageLog.query.filter_by(template_type="cardio_followup_due").one()
        assert sched.still_wanted(log) is False


def test_the_children_list_says_what_the_reminder_did(due_soon):
    child = due_soon["ids"]["child"]
    doc = due_soon["sign_in"]("doc")
    page = doc.get("/panels/cardio-followup/children").get_data(as_text=True)
    assert "data-cardio-kid-remind" not in page, "off: nothing new on the list"
    _turn_on(due_soon)
    page = doc.get("/panels/cardio-followup/children").get_data(as_text=True)
    assert 'data-cardio-kid-remind="ready"' in page
    assert f"/messages/cardio-followup/{child}" in page
    due_soon["sign_in"]("desk").get(f"/messages/cardio-followup/{child}")
    page = doc.get("/panels/cardio-followup/children").get_data(as_text=True)
    assert 'data-cardio-kid-remind="sent"' in page
    _book(due_soon)
    page = doc.get("/panels/cardio-followup/children").get_data(as_text=True)
    assert 'data-cardio-kid-remind="booked"' in page


def test_the_template_type_is_registered():
    from app.models.message import (SYSTEM_TEMPLATE_TYPES, TEMPLATE_DEFAULTS,
                                    TEMPLATE_VARIABLES)

    assert "cardio_followup_due" in SYSTEM_TEMPLATE_TYPES
    assert "{date}" in TEMPLATE_DEFAULTS["cardio_followup_due"]
    assert TEMPLATE_VARIABLES["cardio_followup_due"] == ["patient", "first_name", "date", "clinic"]


def test_the_handbook_says_it():
    from app.utils import handbook

    text = repr(handbook.__dict__)
    assert "التذكير بمتابعة القلب" in text and "Heart follow-up reminder" in text
