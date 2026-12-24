"""«من… لحد…» — PARENTS_ONLINE_PLAN.md أ-١٢, with ق-٤ب.

The heart rules give the review as a range (ACC 2026: «every 6–12 months»).
When the doctor answers «موافق», the answer keeps the range: the visit
screen, the late alert, the follow-up list and the parents' page all read
the same window — late only once it ends. A day the doctor picks is a day.

Before this, «موافق» kept only the window's first day, so a child turned
«late» the day the window opened, and the family saw one date.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_card_on_the_parents_page import _on, _sections  # noqa: E402
from tests.test_the_heart_follow_up_table import heart  # noqa: E402,F401
from tests.test_the_heart_rules_from_acc_pathways import AGE_BANDS, _born, _rules, _vsd  # noqa: E402



def _local_today():
    from app.utils.clock import local_today
    return local_today()

def _decide(c, **data):
    return c["sign_in"]("doc").post(f"/visits/{c['ids']['visit']}/cardio-followup", data=data)


def test_accepting_a_range_keeps_the_range_everywhere(heart):
    from app.models import CardioFollowupDecision
    from app.utils import cardio_followup

    # Six-to-twelve months; the last review eight months ago: inside the window.
    review = _born(heart, 30, 245)
    _vsd(heart, days_ago=245)
    _rules(heart, AGE_BANDS)
    _decide(heart, action="accept")
    start, end = cardio_followup._add_months(review, 6), cardio_followup._add_months(review, 12)
    with heart["app"].app_context():
        (d,) = CardioFollowupDecision.query.all()
        assert d.status == "accepted" and d.final_due == start and d.final_due_to == end
        got = cardio_followup.next_for(heart["ids"]["child"])
        assert got["by"] == "decision" and (got["due"], got["due_to"]) == (start, end)
        # Inside the window: not late, on the alert nor on the list.
        assert cardio_followup.late(heart["ids"]["child"]) is None
        assert cardio_followup.children()[0]["late"] is None
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next-window" in page and "data-cardio-next-late" not in page
    assert f"من {start.isoformat()} لحد {end.isoformat()}" in page          # the history line

    # The family's page says the same window.
    _on(heart)
    (sec,) = [s for s in _sections(heart) if "القلب" in s["title"]]
    assert ["ميعاد مراجعة القلب الجاية", f"أي يوم من {start.isoformat()} لحد {end.isoformat()}"] in sec["rows"]
    assert ["Next heart review", f"Any day from {start.isoformat()} to {end.isoformat()}"] in sec["rows_en"]


def test_late_once_the_accepted_range_ends(heart):
    from app.utils import cardio_followup

    review = _born(heart, 30, 400)
    _vsd(heart, days_ago=400)
    _rules(heart, AGE_BANDS)
    _decide(heart, action="accept")
    end = cardio_followup._add_months(review, 12)
    with heart["app"].app_context():
        got = cardio_followup.late(heart["ids"]["child"])
    assert got["date"] == end and got["days"] == (_local_today() - end).days


def test_a_day_the_doctor_picks_is_one_day(heart):
    from app.models import CardioFollowupDecision
    from app.utils import cardio_followup

    review = _born(heart, 30, 5)
    _vsd(heart)
    _rules(heart, AGE_BANDS)
    day = review + timedelta(days=270)
    _decide(heart, action="change", due=day.isoformat())
    with heart["app"].app_context():
        (d,) = CardioFollowupDecision.query.all()
        assert d.status == "changed" and d.final_due_to is None
        assert cardio_followup.next_for(heart["ids"]["child"])["due_to"] is None
    _on(heart)
    (sec,) = [s for s in _sections(heart) if "القلب" in s["title"]]
    assert ["ميعاد مراجعة القلب الجاية", day.isoformat()] in sec["rows"]


def test_the_appointment_request_asks_inside_the_window(heart):
    from app.models import Patient, Setting
    from app.utils import cardio_followup
    from app.utils import parents_requests as preq
    from app.utils.clock import local_today

    review = _born(heart, 30, 245)
    _vsd(heart, days_ago=245)
    _rules(heart, AGE_BANDS)
    _decide(heart, action="accept")
    _on(heart)
    start, end = cardio_followup._add_months(review, 6), cardio_followup._add_months(review, 12)
    with heart["app"].app_context():
        Setting.set("parents_requests_kinds", "appt")
        heart["db"].session.commit()
        req = preq._booking_for(heart["db"].session.get(Patient, heart["ids"]["child"]))
        heart["db"].session.commit()
        today = local_today()
        assert start <= today <= end
        assert req.wanted_date == today                      # the window is open: not a past day
        assert f"من {start.isoformat()} لحد {end.isoformat()}" in req.message
