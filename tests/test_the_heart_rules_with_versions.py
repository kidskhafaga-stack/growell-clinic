"""The heart follow-up rules with versions — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٤.

The owner, 19 Dec 2026: «موافق، المحرك يقترح من قواعد العيادة المعتمدة».

What is held:

* the screen saves a *draft* version, and only with its source; a draft
  suggests nothing, and the old table keeps working until a set is approved;
* only a doctor who works the heart panel approves, having ticked that the
  rows were checked against the source — an administrator alone does not;
* approving retires the set before it; versions only go up and an approved
  set is never rewritten; retiring the last one leaves no table, not the old
  one back;
* a row asking about something the file does not hold stops the engine and
  the card says what is missing — under a rule set only;
* a row may ask whether the defect is unrepaired, repaired or residual;
* the card says which version and source a date came from.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _form, _next, _put, _table, heart  # noqa: E402,F401


def _draft(c, rows, source="ACC 2026 — جدول ٤", who="boss", **extra):
    return c["sign_in"](who).post("/panels/cardio-followup",
                                  data=_form(rows, source=source, **extra))


def _sets(c):
    from app.models import CardioRuleSet

    with c["app"].app_context():
        return [(s.id, s.version, s.status) for s in
                CardioRuleSet.query.order_by(CardioRuleSet.version).all()]


def _approve(c, set_id, who="doc", checked=True):
    data = {"checked": "1"} if checked else {}
    return c["sign_in"](who).post(f"/panels/cardio-followup/{set_id}/approve", data=data)


def test_a_draft_needs_its_source_and_suggests_nothing(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=200)
    _table(heart, [{"defects": ["VSD"], "months": 3}])          # the old table
    resp = heart["sign_in"]("boss").post("/panels/cardio-followup",
                                         data=_form([{"defects": ["VSD"], "months": 12}], source="  "),
                                         follow_redirects=True)
    assert _sets(heart) == []
    assert "المصدر" in resp.get_data(as_text=True)
    _draft(heart, [{"defects": ["VSD"], "months": 12}])
    assert [s[1:] for s in _sets(heart)] == [(1, "draft")]
    got = _next(heart)
    assert got["by"] == "table" and got["months"] == 3          # the draft is not read
    page = heart["sign_in"]("boss").get("/panels/cardio-followup").get_data(as_text=True)
    assert "data-cardio-rules-legacy" in page and 'data-status="draft"' in page
    assert "data-cardio-rules-waits" in page                    # the admin cannot approve


def test_only_a_heart_doctor_approves_and_with_the_tick(heart):
    from app.models import ActivityLog

    _draft(heart, [{"defects": ["VSD"], "months": 12}])
    set_id = _sets(heart)[0][0]
    assert _approve(heart, set_id, who="boss").status_code == 403
    _approve(heart, set_id, checked=False)
    assert _sets(heart)[0][2] == "draft"
    assert heart["sign_in"]("desk").post(f"/panels/cardio-followup/{set_id}/approve",
                                         data={"checked": "1"}).status_code in (302, 403, 404)
    _approve(heart, set_id)
    assert _sets(heart)[0][2] == "approved"
    with heart["app"].app_context():
        assert ActivityLog.query.filter_by(action="cardio_rules_approved").count() == 1
    page = heart["sign_in"]("doc").get("/panels/cardio-followup").get_data(as_text=True)
    assert 'data-cardio-rules-active="1"' in page and "ACC 2026" in page


def test_the_approved_set_replaces_the_old_table_and_says_its_version(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=100)
    _table(heart, [{"defects": ["VSD"], "months": 1}])
    _draft(heart, [{"defects": ["VSD"], "months": 6}])
    _approve(heart, _sets(heart)[0][0])
    got = _next(heart)
    assert (got["by"], got["version"], got["months"]) == ("rules", 1, 6)
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"])    # 100 days < 6 months
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-cardio-next="rules"' in page and "data-cardio-next-version" in page
    assert "v1" in page and "ACC 2026" in page


def test_a_new_approval_retires_the_old_and_versions_only_go_up(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=40)
    _draft(heart, [{"defects": ["ASD"], "months": 12}])
    _approve(heart, _sets(heart)[0][0])
    _draft(heart, [{"defects": ["ASD"], "months": 1}], source="ACC 2026 — بعد مراجعة")
    assert [s[1:] for s in _sets(heart)] == [(1, "approved"), (2, "draft")]
    assert _next(heart)["months"] == 12                          # v2 not approved yet
    _approve(heart, _sets(heart)[1][0])
    assert [s[1:] for s in _sets(heart)] == [(1, "retired"), (2, "approved")]
    got = _next(heart)
    assert got["version"] == 2 and got["months"] == 1
    assert "cardio_fu_late" in _fired(heart, ["cardiology"])
    # A retired set cannot be approved again.
    assert _approve(heart, _sets(heart)[0][0]).status_code == 400


def test_retiring_the_last_leaves_no_table_not_the_old_one(heart):
    _put(heart, "defect_kind", text="PDA", days_ago=400)
    _table(heart, [{"months": 3}])
    _draft(heart, [{"months": 12}])
    sid = _sets(heart)[0][0]
    _approve(heart, sid)
    heart["sign_in"]("boss").post(f"/panels/cardio-followup/{sid}/retire")
    assert _sets(heart)[0][2] == "retired"
    assert _next(heart) is None
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"])
    page = heart["sign_in"]("boss").get("/panels/cardio-followup").get_data(as_text=True)
    assert "data-cardio-rules-none" in page


def test_a_missing_fact_stops_the_engine_under_a_rule_set(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=200)
    rows = [{"defects": ["ASD"], "size_upto": 5, "months": 24},
            {"defects": ["ASD"], "months": 6}]
    _table(heart, rows)
    assert _next(heart)["row"] == 2              # the old table passes the row over
    _draft(heart, rows)
    _approve(heart, _sets(heart)[0][0])
    got = _next(heart)
    assert got["due"] is None and got["missing"] == ["size"] and got["row"] == 1
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"])
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next-missing" in page and "حجم الفتحة" in page
    # Written, the engine answers; a size outside the row passes it over.
    _put(heart, "defect_size_mm", num=8, days_ago=200)
    got = _next(heart)
    assert got["row"] == 2 and got["missing"] == []


def test_a_row_ruled_out_by_what_is_on_file_needs_nothing_more(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=30)
    _draft(heart, [{"defects": ["ASD"], "size_upto": 5, "months": 24},
                   {"defects": ["VSD"], "subtypes": ["Muscular"], "symptoms": "none", "months": 18},
                   {"defects": ["VSD"], "months": 6}])
    _approve(heart, _sets(heart)[0][0])
    got = _next(heart)
    assert got["missing"] == ["symptoms", "subtype"] and got["row"] == 2
    _put(heart, "vsd_subtype", text="Perimembranous", days_ago=30)
    got = _next(heart)
    assert got["row"] == 3 and got["months"] == 6


def test_a_row_may_ask_about_the_defects_state(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=30)
    _draft(heart, [{"defects": ["ASD"], "state": "repaired", "months": 24},
                   {"defects": ["ASD"], "state": "unrepaired", "months": 6}])
    _approve(heart, _sets(heart)[0][0])
    assert _next(heart)["missing"] == ["state"]
    _put(heart, "defect_state", text="اتقفل بالقسطرة", days_ago=30)
    assert _next(heart)["months"] == 24
    _put(heart, "defect_state", text="مش مُصلح", days_ago=10)
    assert _next(heart)["months"] == 6
    _put(heart, "defect_state", text="فيه عيب متبقي", days_ago=5)
    assert _next(heart) is None                  # neither row is about a residual defect


def test_the_complex_child_and_the_doctors_date_under_a_rule_set(heart):
    from app.utils.clock import local_today

    _put(heart, "defect_kind", text="AVSD", days_ago=30)
    _put(heart, "lesion_scope", text="مركبة (جزء من عيب أكبر)", days_ago=30)
    _draft(heart, [{"defects": ["AVSD"], "size_upto": 3, "months": 12}])
    _approve(heart, _sets(heart)[0][0])
    assert _next(heart) is None                  # excluded: nothing missing, nothing suggested
    with heart["app"].app_context():
        own = (local_today() + timedelta(days=45)).isoformat()
    _put(heart, "next_cardio_review", text=own, days_ago=0)
    assert _next(heart)["by"] == "doctor"


def test_an_approved_set_is_never_rewritten(heart):
    from app.models import CardioRuleSet

    _draft(heart, [{"defects": ["VSD"], "months": 12}])
    _approve(heart, _sets(heart)[0][0])
    _draft(heart, [{"defects": ["VSD"], "months": 2}])
    with heart["app"].app_context():
        v1 = CardioRuleSet.query.filter_by(version=1).one()
        assert v1.rows == [{"defects": ["VSD"], "symptoms": "any", "months": 12.0}]
    # The editor starts from the newest version.
    page = heart["sign_in"]("doc").get("/panels/cardio-followup").get_data(as_text=True)
    assert 'value="2"' in page and "v3" in page
