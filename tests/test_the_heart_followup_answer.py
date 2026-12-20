"""The suggestion and the doctor's answer — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٥.

What is held:

* «موافق» keeps the suggestion as it stands now, worked out again on the
  server — not a date from the form;
* another date needs a reason that is not empty, and is not before the last
  heart review; the suggested date typed again is an «موافق»;
* when the engine stopped on a missing fact the doctor may set the date with
  a reason, and the answer remembers what was missing;
* each answer keeps the version, source, row and facts it answered, and is
  never edited — answering again is a second row;
* the answer is tied to the review it was given on: a newer review asks
  again; the doctor's own date on the panel still wins over it;
* the overdue alert follows the answer's date.
"""
import json
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _next, _put, _table, heart  # noqa: E402,F401
from tests.test_the_heart_rules_with_versions import _approve, _draft, _sets  # noqa: E402


def _answer(c, **data):
    return c["sign_in"]("doc").post(f"/visits/{c['ids']['visit']}/cardio-followup",
                                    data=data, follow_redirects=True)


def _rows(c):
    from app.models import CardioFollowupDecision

    with c["app"].app_context():
        return [{"status": d.status, "final": d.final_due, "suggested": d.suggested_due,
                 "reason": d.reason, "version": d.rule_version, "row": d.row,
                 "basis": d.basis, "missing": d.missing, "facts": json.loads(d.facts_json),
                 "source": d.rule_source}
                for d in CardioFollowupDecision.query.order_by(CardioFollowupDecision.id)]


def _today(c):
    from app.utils.clock import local_today

    with c["app"].app_context():
        return local_today()


def _rules(c, rows):
    _draft(c, rows)
    _approve(c, _sets(c)[-1][0])


def test_accept_keeps_the_suggestion_worked_out_again(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=20)
    _put(heart, "defect_size_mm", num=3, days_ago=20)
    _rules(heart, [{"defects": ["VSD"], "size_upto": 4, "months": 6}])
    sug = _next(heart)
    assert sug["by"] == "rules"
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-accept" in page and "data-cardio-change" in page
    # A date smuggled in with «موافق» is not what is kept.
    _answer(heart, action="accept", due="2030-01-01")
    (d,) = _rows(heart)
    assert d["status"] == "accepted" and d["final"] == sug["due"] == d["suggested"]
    assert (d["version"], d["row"], d["basis"]) == (1, 1, "rules") and "ACC 2026" in d["source"]
    assert d["facts"]["kind"] == "VSD" and d["facts"]["size"] == 3
    got = _next(heart)
    assert got["by"] == "decision" and got["due"] == sug["due"]
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-cardio-decision="accepted"' in page and "data-cardio-accept" not in page
    assert 'data-cardio-decisions="1"' in page


def test_another_date_needs_a_reason_and_not_before_the_review(heart):
    from app.models import ActivityLog

    _put(heart, "defect_kind", text="ASD", days_ago=30)
    _table(heart, [{"defects": ["ASD"], "months": 12}])
    later = (_today(heart) + timedelta(days=40)).isoformat()
    page = _answer(heart, action="change", due=later, reason="  ").get_data(as_text=True)
    assert _rows(heart) == [] and "سبب" in page
    _answer(heart, action="change", due=(_today(heart) - timedelta(days=60)).isoformat(),
            reason="الأهل مسافرين")
    assert _rows(heart) == []
    _answer(heart, action="change", due="not a date", reason="الأهل مسافرين")
    assert _rows(heart) == []
    _answer(heart, action="change", due=later, reason="الحجم زاد في الإيكو")
    (d,) = _rows(heart)
    assert d["status"] == "changed" and d["final"].isoformat() == later
    assert d["reason"] == "الحجم زاد في الإيكو" and d["basis"] == "table" and d["version"] is None
    got = _next(heart)
    assert got["by"] == "decision" and got["due"].isoformat() == later
    with heart["app"].app_context():
        log = ActivityLog.query.filter_by(action="cardio_followup_decided").one()
        assert "الحجم زاد" in log.detail and "changed" in log.detail
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-cardio-decision="changed"' in page and "الحجم زاد في الإيكو" in page


def test_the_suggested_date_typed_again_is_an_accept(heart):
    _put(heart, "defect_kind", text="PDA", days_ago=10)
    _table(heart, [{"defects": ["PDA"], "months": 3}])
    due = _next(heart)["due"].isoformat()
    _answer(heart, action="change", due=due, reason="كده تمام")
    assert _rows(heart)[0]["status"] == "accepted"


def test_with_a_missing_fact_the_doctor_sets_the_date_with_a_reason(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=50)
    _rules(heart, [{"defects": ["ASD"], "size_upto": 5, "months": 24},
                   {"defects": ["ASD"], "months": 6}])
    assert _next(heart)["missing"] == ["size"]
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-accept" not in page and "data-cardio-change" in page
    _answer(heart, action="accept")
    assert _rows(heart) == []                     # nothing suggested to accept
    due = (_today(heart) + timedelta(days=90)).isoformat()
    _answer(heart, action="change", due=due, reason="الإيكو برّه ومستنيين التقرير")
    (d,) = _rows(heart)
    assert d["status"] == "changed" and d["suggested"] is None and d["missing"] == ["size"]
    assert d["version"] == 1 and d["row"] == 1
    assert _next(heart)["by"] == "decision"
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "مفيش اقتراح" in page and "كان ناقص" in page


def test_answering_again_is_a_second_row_and_the_newest_wins(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=10)
    _table(heart, [{"defects": ["VSD"], "months": 6}])
    _answer(heart, action="accept")
    second = (_today(heart) + timedelta(days=20)).isoformat()
    _answer(heart, action="change", due=second, reason="غيّرت رأيي بعد الإيكو")
    rows = _rows(heart)
    assert [r["status"] for r in rows] == ["accepted", "changed"]
    assert _next(heart)["due"].isoformat() == second


def test_a_newer_review_asks_again_and_the_panel_date_still_wins(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=100)
    _table(heart, [{"defects": ["VSD"], "months": 6}])
    _answer(heart, action="change", due=(_today(heart) + timedelta(days=5)).isoformat(),
            reason="قريب علشان الأعراض")
    assert _next(heart)["by"] == "decision"
    _put(heart, "murmur_grade", text="2/6", days_ago=2)        # a newer review
    got = _next(heart)
    assert got["by"] == "table"
    _answer(heart, action="accept")
    assert _next(heart)["by"] == "decision"
    own = (_today(heart) + timedelta(days=200)).isoformat()
    _put(heart, "next_cardio_review", text=own, days_ago=0)
    got = _next(heart)
    assert got["by"] == "doctor" and got["due"].isoformat() == own


def test_the_overdue_alert_follows_the_answer(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=120)
    _table(heart, [{"defects": ["ASD"], "months": 12}])
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"])
    # The doctor wanted the child back after a month: that month has gone.
    from app.models import CardioFollowupDecision, User
    with heart["app"].app_context():
        from app.utils import cardio_followup
        doc = heart["db"].session.get(User, heart["ids"]["doctor"])
        row = cardio_followup.decide(heart["ids"]["child"], doc, "change",
                                     (_today(heart) - timedelta(days=90)).isoformat(),
                                     "الأعراض زادت")
        heart["db"].session.commit()
        assert CardioFollowupDecision.query.count() == 1 and row.status == "changed"
    assert "cardio_fu_late" in _fired(heart, ["cardiology"])
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-cardio-fu-by="decision"' in page


def test_no_defect_nothing_to_answer(heart):
    _put(heart, "murmur_grade", text="2/6", days_ago=10)
    _answer(heart, action="change", due=(_today(heart) + timedelta(days=10)).isoformat(),
            reason="أي حاجة")
    assert _rows(heart) == []
