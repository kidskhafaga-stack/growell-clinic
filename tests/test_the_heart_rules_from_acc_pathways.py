"""What ACC 2026's pathways ask — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٤ب.

The guideline's figures give ranges by age and by findings, not one number
per defect. A rule set's row may now say:

* the child's age at the last review, above / up to, in months;
* the interval as a range in weeks, months or years — the date suggested is
  the range's start; a day the doctor picks inside the range needs no reason;
  the visit is late only once the range ends;
* findings the doctor writes on the panel; a row asking one the file does
  not hold stops the engine and names it;
* a step instead of a date — discharge, consider intervention, evaluate;
* the tests, a note and where in the source the row comes from.

The old table and the rows written before keep reading as they did.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _next, _put, heart  # noqa: E402,F401
from tests.test_the_heart_rules_with_versions import _sets  # noqa: E402


def _rules(c, rows):
    """A rule set saved and approved through the engine, as the screen does."""
    from app.extensions import db
    from app.models import User
    from app.utils import cardio_followup

    with c["app"].app_context():
        doc = db.session.get(User, c["ids"]["doctor"])
        rs = cardio_followup.save_draft(rows, doc, "ACC 2026", "10.1016/j.jacc.2025.11.020")
        cardio_followup.approve(rs, doc)
        db.session.commit()
        return rs.rows


def _born(c, months_before_review, review_days_ago):
    """The child's birthday, so that at the review it is this many months old."""
    from app.extensions import db
    from app.models import Patient

    from datetime import datetime

    from app.utils.clock import local_date

    with c["app"].app_context():
        # The review's day as the program reads it: the clinic's own day of
        # the moment ``_put`` stamps (UTC, ``review_days_ago`` back). The
        # server's date is a day behind the clinic's late in the evening, and
        # the test was off by one every night after ten o'clock UTC.
        review = local_date(datetime.utcnow() - timedelta(days=review_days_ago))
        dob = review - timedelta(days=round(months_before_review * 30.4375))
        db.session.get(Patient, c["ids"]["child"]).date_of_birth = dob
        db.session.commit()
    return review


def _vsd(c, days_ago=5, **finds):
    _put(c, "defect_kind", text="VSD", days_ago=days_ago)
    _put(c, "defect_state", text="مش مُصلح", days_ago=days_ago)
    for code, text in finds.items():
        _put(c, code, text=text, days_ago=days_ago)


AGE_BANDS = [
    {"defects": ["VSD"], "age_upto": 3, "unit": "week", "every": 2, "every_to": 4,
     "tests": {"TTE": "maybe", "ECG": "maybe"}, "ref": "Fig 6"},
    {"defects": ["VSD"], "age_above": 3, "age_upto": 12, "unit": "month", "every": 3, "every_to": 6,
     "ref": "Fig 6"},
    {"defects": ["VSD"], "age_above": 12, "unit": "month", "every": 6, "every_to": 12, "ref": "Fig 6"},
]


def test_a_range_in_weeks_starts_the_date_and_keeps_its_end(heart):
    review = _born(heart, 1, 5)
    _vsd(heart)
    kept = _rules(heart, AGE_BANDS)
    assert kept[0]["unit"] == "week" and kept[0]["every"] == 2 and kept[0]["every_to"] == 4
    got = _next(heart)
    assert got["by"] == "rules" and got["row"] == 1
    assert got["due"] == review + timedelta(days=14)
    assert got["due_to"] == review + timedelta(days=28)
    assert got["rule"]["tests"] == {"TTE": "maybe", "ECG": "maybe"}


@pytest.mark.parametrize("age, row", [(1, 1), (6, 2), (30, 3)])
def test_the_age_at_the_last_review_picks_the_band(heart, age, row):
    _born(heart, age, 5)
    _vsd(heart)
    _rules(heart, AGE_BANDS)
    got = _next(heart)
    assert got["row"] == row
    assert got["facts"]["age"] == pytest.approx(age, abs=0.1)


def test_a_row_asking_a_finding_not_written_stops_and_names_it(heart):
    _vsd(heart)
    _rules(heart, [
        {"defects": ["VSD"], "conds": {"pvd_concern": ["نعم"]}, "action": "evaluate"},
        {"defects": ["VSD"], "conds": {"hemo_significant": ["لأ"]}, "unit": "year",
         "every": 1, "every_to": 2},
    ])
    got = _next(heart)
    assert got["due"] is None and got["row"] == 1 and got["missing"] == ["cond_pvd_concern"]


def test_findings_choose_the_row_and_a_step_replaces_the_date(heart):
    rows = [
        {"defects": ["VSD"], "conds": {"pvd_concern": ["نعم"]}, "action": "evaluate"},
        {"defects": ["VSD"], "conds": {"hemo_significant": ["لأ"]}, "unit": "year",
         "every": 1, "every_to": 2, "note": "Spontaneous closure: discharge"},
    ]
    _vsd(heart, pvd_concern="لأ", hemo_significant="لأ")
    _rules(heart, rows)
    got = _next(heart)
    assert got["row"] == 2 and got["rule"]["note"] == "Spontaneous closure: discharge"
    _put(heart, "pvd_concern", text="نعم", days_ago=1)
    got = _next(heart)
    assert got["row"] == 1 and got["action"] == "evaluate" and got["due"] is None


def test_a_finding_written_long_ago_still_counts_until_changed(heart):
    """Like the subtype, a finding stays what the doctor last wrote."""
    _vsd(heart, days_ago=5)
    _put(heart, "lv_dilation", text="نعم", days_ago=300)
    _rules(heart, [{"defects": ["VSD"], "conds": {"lv_dilation": ["نعم"]}, "action": "refer"}])
    assert _next(heart)["action"] == "refer"


def test_the_doctor_picks_inside_the_range_without_a_reason(heart):
    from app.models import CardioFollowupDecision

    review = _born(heart, 30, 5)
    _vsd(heart)
    _rules(heart, AGE_BANDS)
    inside = review + timedelta(days=270)
    outside = review + timedelta(days=500)
    doc = heart["sign_in"]("doc")
    url = f"/visits/{heart['ids']['visit']}/cardio-followup"
    page = doc.post(url, data={"action": "change", "due": outside.isoformat()},
                    follow_redirects=True).get_data(as_text=True)
    with heart["app"].app_context():
        assert CardioFollowupDecision.query.count() == 0
    doc.post(url, data={"action": "change", "due": inside.isoformat()})
    with heart["app"].app_context():
        (d,) = CardioFollowupDecision.query.all()
        assert d.final_due == inside and d.status == "changed" and not d.reason
    assert page


def test_late_only_once_the_range_ends(heart):
    from app.utils import cardio_followup

    # Six-to-twelve months, last review eight months ago: inside the window.
    _born(heart, 30, 245)
    _vsd(heart, days_ago=245)
    _rules(heart, AGE_BANDS)
    with heart["app"].app_context():
        assert cardio_followup.late(heart["ids"]["child"]) is None
        kid = cardio_followup.children()[0]
        assert kid["late"] is None
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next-window" in page and "data-cardio-next-late" not in page


def test_late_after_the_range_counts_from_its_end(heart):
    from app.utils import cardio_followup

    review = _born(heart, 30, 400)
    _vsd(heart, days_ago=400)
    _rules(heart, AGE_BANDS)
    with heart["app"].app_context():
        got = cardio_followup.late(heart["ids"]["child"])
        end = cardio_followup.next_for(heart["ids"]["child"])["due_to"]
    assert end == cardio_followup._add_months(review, 12)
    with heart["app"].app_context():
        from app.utils.clock import local_today
        today = local_today()
    assert got["date"] == end and got["days"] == (today - end).days


def test_the_card_shows_the_range_the_tests_and_the_source(heart):
    _born(heart, 1, 5)
    _vsd(heart)
    _rules(heart, AGE_BANDS)
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next-range" in page and "كل 2–4 أسابيع" in page
    assert "data-cardio-next-tests" in page and "إيكو (TTE)" in page
    assert "data-cardio-next-ref" in page and "Fig 6" in page
    assert "data-cardio-inside-range" in page


def test_a_step_shows_on_the_card_and_on_the_list(heart):
    _vsd(heart, rv_dilation="نعم")
    _rules(heart, [{"defects": ["VSD"], "conds": {"rv_dilation": ["نعم"]}, "action": "refer",
                    "ref": "Fig 3"}])
    doc = heart["sign_in"]("doc")
    page = doc.get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-cardio-next-action="refer"' in page and "يُنظر في التدخل" in page
    kids = doc.get("/panels/cardio-followup/children").get_data(as_text=True)
    assert 'data-cardio-kid-action="refer"' in kids


def test_the_screen_saves_every_new_part_of_a_row(heart):
    form = {"n": "1", "defects_0": ["VSD"], "action_0": "follow", "every_0": "3", "every_to_0": "6",
            "unit_0": "month", "age_above_0": "3", "age_upto_0": "12",
            "cond_hemo_significant_0": ["نعم"], "cond_lv_dilation_0": ["نعم", "لأ"],
            "cond_pda_character_0": ["not an option"],
            "test_TTE_0": "maybe", "test_ECG_0": "maybe", "test_CXR_0": "",
            "note_0": "  Medical therapy if symptomatic ", "ref_0": "Fig 6, p. 3195",
            "source": "ACC 2026", "source_ref": "10.1016/j.jacc.2025.11.020"}
    page = heart["sign_in"]("boss").post("/panels/cardio-followup", data=form, follow_redirects=True)
    assert page.status_code == 200
    from app.models import CardioRuleSet

    with heart["app"].app_context():
        (row,) = CardioRuleSet.query.one().rows
    assert row["unit"] == "month" and row["every"] == 3 and row["every_to"] == 6
    assert row["months"] == 3 and row["months_to"] == 6
    assert row["age_above"] == 3 and row["age_upto"] == 12
    assert row["conds"] == {"hemo_significant": ["نعم"], "lv_dilation": ["نعم", "لأ"]}
    assert row["tests"] == {"TTE": "maybe", "ECG": "maybe"}
    assert row["note"] == "Medical therapy if symptomatic" and row["ref"] == "Fig 6, p. 3195"
    again = heart["sign_in"]("boss").get("/panels/cardio-followup").get_data(as_text=True)
    assert 'data-cardio-fu-acc="0"' in again and 'value="Fig 6, p. 3195"' in again


def test_a_step_needs_no_interval_but_a_date_does(heart):
    from app.utils import cardio_followup

    with heart["app"].app_context():
        assert cardio_followup.clean({"defects": ["PDA"], "action": "discharge"}) \
            == {"defects": ["PDA"], "symptoms": "any", "action": "discharge"}
        assert cardio_followup.clean({"defects": ["PDA"], "unit": "year"}) is None
        assert cardio_followup.clean({"unit": "year", "every": 30}) is None     # past 240 months
        got = cardio_followup.clean({"unit": "year", "every": 3, "every_to": 2})
        assert got["months"] == 36 and "every_to" not in got and "months_to" not in got


def test_an_old_row_reads_as_it_did(heart):
    """A row from before (months alone) keeps its number and asks nothing new."""
    _vsd(heart)
    _rules(heart, [{"defects": ["VSD"], "months": 6}])
    got = _next(heart)
    assert got["months"] == 6 and got["due_to"] is None and got["missing"] == []
    assert [s[2] for s in _sets(heart)] == ["approved"]


def test_the_panel_has_the_findings_and_shows_the_specific_ones_only_when_they_apply(heart):
    from app.utils import cardio_followup, panels

    with heart["app"].app_context():
        fields = {f["code"]: f for f in panels.panel("cardiology")["fields"]}
        opts = cardio_followup.cond_options()
    for code in cardio_followup.COND_FIELDS:
        assert code in fields and opts[code], code
    # ق-١ (2 Jan 2027): also when the PDA / AVSD is the second or third defect.
    also = ["defect_kind_2", "defect_kind_3"]
    assert fields["pda_character"]["show_if"] == {"code": "defect_kind", "in": ["PDA"], "also": also}
    assert fields["av_regurg"]["show_if"] == {"code": "defect_kind", "in": ["AVSD"], "also": also}
    assert fields["residual_grade"]["show_if"]["code"] == "defect_state"


def test_the_handbook_tells_it():
    from app.utils import handbook

    text = repr(handbook.__dict__)
    assert "مسارات ACC 2026" in text and "ACC 2026 pathways" in text


def test_a_visit_at_an_age_counts_from_birth(heart):
    """«Follow up at 1 y of age» (Fig 2): the date is the birthday, not the
    last review plus a year."""
    from app.extensions import db
    from app.models import Patient

    _born(heart, 4, 5)
    _vsd(heart)
    _rules(heart, [{"defects": ["VSD"], "age_upto": 6, "anchor": "birth", "unit": "year", "every": 1}])
    with heart["app"].app_context():
        dob = db.session.get(Patient, heart["ids"]["child"]).date_of_birth
    got = _next(heart)
    from app.utils.cardio_followup import _add_months

    assert got["anchor"] == "birth" and got["due"] == _add_months(dob, 12)
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next-from-birth" in page
