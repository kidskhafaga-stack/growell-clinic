"""After the repair — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٦.

A repaired defect follows its own rows. Three things a rule set's row may
now ask, and nothing typed twice:

* how it was closed — read from the «حالة العيب» the doctor already writes;
* months since the repair — from the panel's «تاريخ التدخل اللي اتعمل»
  (PR #588), read only once the defect is marked closed;
* counting the months from the repair instead of from the last review.

A row asking for the repair's date when the file has none stops the engine
and says so, like any missing fact. The program ships no row.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _next, _put, heart  # noqa: E402,F401
from tests.test_the_heart_rules_with_versions import _approve, _draft, _sets  # noqa: E402


def _rules(c, rows):
    _draft(c, rows)
    _approve(c, _sets(c)[-1][0])


def _repaired(c, how="اتصلح جراحة", months_ago=2, review_days_ago=10):
    _put(c, "defect_kind", text="VSD", days_ago=review_days_ago)
    _put(c, "defect_state", text=how, days_ago=review_days_ago)
    if months_ago is not None:
        on = date.today() - timedelta(days=int(months_ago * 30.4375))
        _put(c, "intervention_done_on", text=on.isoformat(), days_ago=review_days_ago)
        return on
    return None


def _add_months(d, m):
    from app.utils.cardio_followup import _add_months as add
    return add(d, m)


def test_the_facts_read_how_and_since_from_what_is_on_the_panel(heart):
    from app.utils import cardio_followup

    on = _repaired(heart, months_ago=3)
    with heart["app"].app_context():
        f = cardio_followup.facts(heart["ids"]["child"])
    assert f["state"] == "repaired" and f["how"] == "surgery"
    assert f["repaired_on"] == on
    assert 2.9 <= f["since"] <= 3.1


def test_the_intervention_date_is_not_a_repair_while_the_defect_is_open(heart):
    """The same box dates an ablation or a device: an unrepaired defect has
    no repair date, whatever that box says."""
    from app.utils import cardio_followup

    _repaired(heart, how="مش مُصلح", months_ago=3)
    with heart["app"].app_context():
        f = cardio_followup.facts(heart["ids"]["child"])
    assert f["state"] == "unrepaired"
    assert f["repaired_on"] is None and f["since"] is None and f["how"] is None


def test_surgery_and_catheter_follow_their_own_rows(heart):
    _rules(heart, [{"defects": ["VSD"], "state": "repaired", "how": "catheter", "months": 6},
                   {"defects": ["VSD"], "state": "repaired", "how": "surgery", "months": 12}])
    _repaired(heart, how="اتصلح جراحة")
    got = _next(heart)
    assert got["by"] == "rules" and got["row"] == 2 and got["months"] == 12


def test_a_residual_defect_does_not_match_a_row_about_how(heart):
    _rules(heart, [{"defects": ["VSD"], "how": "surgery", "months": 12},
                   {"defects": ["VSD"], "state": "residual", "months": 3}])
    _repaired(heart, how="فيه عيب متبقي")
    got = _next(heart)
    assert got["row"] == 2 and got["months"] == 3


def test_months_since_the_repair_pick_the_phase(heart):
    rows = [{"defects": ["VSD"], "state": "repaired", "since_upto": 6, "months": 1},
            {"defects": ["VSD"], "state": "repaired", "since_above": 6, "since_upto": 24, "months": 6},
            {"defects": ["VSD"], "state": "repaired", "since_above": 24, "months": 24}]
    _rules(heart, rows)
    _repaired(heart, months_ago=10)
    got = _next(heart)
    assert got["row"] == 2 and got["months"] == 6
    assert got["due"] == _add_months(got["last"], 6)     # from the review, as before
    assert got["anchor"] == "review"


def test_from_the_repair_counts_from_its_date(heart):
    _rules(heart, [{"defects": ["VSD"], "state": "repaired", "since_upto": 1.5,
                    "anchor": "repair", "months": 1}])
    on = _repaired(heart, months_ago=0.5, review_days_ago=3)
    got = _next(heart)
    assert got["anchor"] == "repair"
    assert got["due"] == _add_months(on, 1)
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next-from-repair" in page
    assert on.isoformat() in page


def test_no_repair_date_stops_and_says_so(heart):
    _rules(heart, [{"defects": ["VSD"], "state": "repaired", "since_upto": 6, "months": 1},
                   {"defects": ["VSD"], "months": 12}])
    _repaired(heart, months_ago=None)
    got = _next(heart)
    assert got["due"] is None and got["missing"] == ["repair_date"]
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next-missing" in page and "تاريخ التدخل" in page


def test_an_unrepaired_child_passes_over_the_repair_rows(heart):
    _rules(heart, [{"defects": ["VSD"], "since_upto": 6, "anchor": "repair", "months": 1},
                   {"defects": ["VSD"], "months": 12}])
    _repaired(heart, how="مش مُصلح", months_ago=None)
    got = _next(heart)
    assert got["row"] == 2 and got["months"] == 12 and not got["missing"]


def test_a_repair_row_with_no_state_on_file_asks_for_the_state(heart):
    _rules(heart, [{"defects": ["VSD"], "since_upto": 6, "months": 1}])
    _put(heart, "defect_kind", text="VSD", days_ago=5)
    got = _next(heart)
    assert got["due"] is None and got["missing"] == ["state"]


def test_the_screen_saves_the_new_fields_and_an_older_row_reads_as_it_was(heart):
    from app.models import CardioRuleSet
    from tests.test_the_heart_follow_up_table import _form

    form = _form([{"defects": ["ASD"], "months": 12},
                  {"defects": ["VSD"], "state": "repaired", "how": "catheter",
                   "since_above": 6, "since_upto": 24, "anchor": "repair", "months": 6}],
                 source="ACC 2026")
    heart["sign_in"]("boss").post("/panels/cardio-followup", data=form)
    with heart["app"].app_context():
        rs = CardioRuleSet.query.one()
        assert rs.rows[0] == {"defects": ["ASD"], "symptoms": "any", "months": 12}
        assert rs.rows[1]["how"] == "catheter" and rs.rows[1]["anchor"] == "repair"
        assert (rs.rows[1]["since_above"], rs.rows[1]["since_upto"]) == (6, 24)
    page = heart["sign_in"]("boss").get("/panels/cardio-followup").get_data(as_text=True)
    assert 'data-cardio-fu-after="1"' in page and 'name="how_1"' in page


def test_the_decision_keeps_the_repair_facts(heart):
    """ق-٥ keeps what the suggestion stood on — the repair's date with it."""
    import json

    from app.models import CardioFollowupDecision

    _rules(heart, [{"defects": ["VSD"], "state": "repaired", "anchor": "repair", "months": 6}])
    on = _repaired(heart, months_ago=1, review_days_ago=1)
    doc = heart["sign_in"]("doc")
    doc.post(f"/visits/{heart['ids']['visit']}/cardio-followup", data={"action": "accept"})
    with heart["app"].app_context():
        d = CardioFollowupDecision.query.one()
        assert json.loads(d.facts_json)["repaired_on"] == on.isoformat()
        assert d.final_due == _add_months(on, 6)
