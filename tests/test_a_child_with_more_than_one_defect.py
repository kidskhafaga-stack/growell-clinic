"""More than one defect for a child — CARDIOLOGY_FOLLOWUP_PLAN.md ق-١.

The heart panel wrote one defect for a child. A child with an ASD and a PDA
had one of them, and the follow-up followed that one only. The owner chose
(2 Jan 2027) «كل فتحة بسطرها»:

* «عدد الفتحات» on the panel opens a second and a third defect, each with
  its own type, subtype, size, state and repair date;
* the rules suggest for each defect, and the card follows the nearest — or
  the defect whose row lacks a fact, which stops the suggestion, as it does
  for one defect;
* the card and «قايمة أطفال الفتحات» show each defect on its own line and
  say which one the date comes from;
* a child left at one defect (or never asked) reads exactly as before.
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _next, _put, heart  # noqa: E402,F401
from tests.test_the_heart_rules_from_acc_pathways import _rules  # noqa: E402

TWO, THREE, ONE = "فتحتين", "تلات فتحات", "فتحة واحدة"

RULES = [
    {"defects": ["VSD"], "size_upto": 3, "months": 12},
    {"defects": ["ASD"], "months": 24},
    {"defects": ["PDA"], "months": 6},
]


def _asd_and_pda(c, days_ago=5, count=TWO):
    _put(c, "defect_count", text=count, days_ago=days_ago)
    _put(c, "defect_kind", text="ASD", days_ago=days_ago)
    _put(c, "asd_subtype", text="Secundum", days_ago=days_ago)
    _put(c, "defect_state", text="مش مُصلح", days_ago=days_ago)
    _put(c, "defect_kind_2", text="PDA", days_ago=days_ago)
    _put(c, "defect_state_2", text="مش مُصلح", days_ago=days_ago)
    _put(c, "defect_size_mm_2", num=2.5, days_ago=days_ago)


def _facts(c):
    from app.utils import cardio_followup

    with c["app"].app_context():
        return cardio_followup.all_facts(c["ids"]["child"])


# ------------------------------------------------------------------ the panel
def test_the_panel_asks_how_many_and_opens_the_second_and_third():
    from app.utils import cardio_followup, panels

    fields = {f["code"]: f for f in panels.panel("cardiology")["fields"]}
    assert fields["defect_count"]["options"] == list(cardio_followup.COUNT_OPTIONS)
    for n in (2, 3):
        codes = cardio_followup.slot_codes(n)
        for key in ("kind", "size", "state", "done"):
            assert codes[key] in fields, codes[key]
        for kind, code in codes["subtypes"].items():
            assert fields[code]["show_if"] == {"code": codes["kind"], "in": [kind]}
        # The second defect only from «فتحتين», the third only from «تلات».
        want = list(cardio_followup.COUNT_OPTIONS[n - 1:])
        assert fields[codes["kind"]]["show_if"] == {"code": "defect_count", "in": want}
    # The first defect is the panel's fields as they always were.
    assert cardio_followup.slot_codes(1)["kind"] == "defect_kind"


def test_a_finding_of_a_pda_shows_when_the_pda_is_the_second_defect():
    from app.utils import panels

    fields = {f["code"]: f for f in panels.panel("cardiology")["fields"]}
    pda = fields["pda_character"]
    assert not panels.shown(pda, {"defect_kind": "ASD"})
    assert panels.shown(pda, {"defect_kind": "ASD", "defect_kind_2": "PDA"})
    assert panels.shown(pda, {"defect_kind": "VSD", "defect_kind_3": "PDA"})
    assert panels.shown(fields["residual_grade"], {"defect_state_2": "فيه عيب متبقي"})


# ------------------------------------------------------------------ the engine
def test_one_defect_reads_as_before(heart):
    _rules(heart, RULES)
    _put(heart, "defect_kind", text="ASD", days_ago=5)
    # A second defect written, but the doctor never said «فتحتين»: not read.
    _put(heart, "defect_kind_2", text="PDA", days_ago=5)
    got = _next(heart)
    assert got["months"] == 24 and not got.get("each")
    assert [f["kind"] for f in _facts(heart)] == ["ASD"]


def test_the_nearest_of_the_two_is_the_card_s_date(heart):
    _rules(heart, RULES)
    _asd_and_pda(heart)
    every = _facts(heart)
    assert [(f["kind"], f.get("slot", 1)) for f in every] == [("ASD", 1), ("PDA", 2)]
    assert every[0]["subtype"] == "Secundum" and every[1]["subtype"] is None
    assert every[1]["size"] == 2.5 and every[0]["size"] is None
    got = _next(heart)
    assert got["months"] == 6 and got["facts"]["kind"] == "PDA"
    assert [e["sug"]["months"] for e in got["each"]] == [24, 6]
    # Each defect keeps its own state; the child's symptoms and review are one.
    assert every[0]["last"] == every[1]["last"]


def test_a_defect_missing_a_fact_stops_the_suggestion_and_is_named(heart):
    _rules(heart, RULES)
    _put(heart, "defect_count", text=TWO, days_ago=5)
    _put(heart, "defect_kind", text="ASD", days_ago=5)
    _put(heart, "defect_kind_2", text="VSD", days_ago=5)   # no size
    got = _next(heart)
    assert got["due"] is None and got["missing"] == ["size"]
    assert got["facts"]["kind"] == "VSD"


def test_the_third_defect_only_when_the_doctor_says_three(heart):
    _rules(heart, RULES)
    _asd_and_pda(heart, count=TWO)
    _put(heart, "defect_kind_3", text="VSD", days_ago=5)
    _put(heart, "defect_size_mm_3", num=2, days_ago=5)
    assert [f["kind"] for f in _facts(heart)] == ["ASD", "PDA"]
    _put(heart, "defect_count", text=THREE, days_ago=1)
    assert [f["kind"] for f in _facts(heart)] == ["ASD", "PDA", "VSD"]
    _put(heart, "defect_count", text=ONE, days_ago=0)
    assert [f["kind"] for f in _facts(heart)] == ["ASD"]


def test_each_defect_has_its_own_repair_date(heart):
    from app.utils import cardio_followup

    _asd_and_pda(heart)
    _put(heart, "defect_state_2", text="اتقفل بالقسطرة", days_ago=1)
    _put(heart, "defect_repaired_on_2", text="2026-06-01", days_ago=1)
    _put(heart, "intervention_done_on", text="2025-01-01", days_ago=1)
    every = _facts(heart)
    assert every[0]["state"] == "unrepaired" and every[0]["repaired_on"] is None
    assert every[1]["state"] == "repaired" and every[1]["how"] == "catheter"
    assert every[1]["repaired_on"].isoformat() == "2026-06-01"
    with heart["app"].app_context():
        assert cardio_followup.facts(heart["ids"]["child"])["kind"] == "ASD"


def test_the_answer_keeps_every_defect(heart):
    from app.extensions import db
    from app.models import User
    from app.utils import cardio_followup

    _rules(heart, RULES)
    _asd_and_pda(heart)
    with heart["app"].app_context():
        doc = db.session.get(User, heart["ids"]["doctor"])
        row = cardio_followup.decide(heart["ids"]["child"], doc, "accept")
        db.session.commit()
        kept = json.loads(row.facts_json)
        assert row.months == 6 and kept["kind"] == "PDA"
        assert [d["kind"] for d in kept["defects"]] == ["ASD", "PDA"]
    got = _next(heart)
    assert got["by"] == "decision" and [e["facts"]["kind"] for e in got["each"]] == ["ASD", "PDA"]


def test_a_tap_on_the_pda_finding_keeps_the_second_defect_on_the_visit(heart):
    from app.extensions import db
    from app.models import Measurement, Visit
    from app.utils import cardio_followup

    _asd_and_pda(heart, days_ago=30)
    with heart["app"].app_context():
        visit = db.session.get(Visit, heart["ids"]["visit"])
        opts = cardio_followup.cond_options()["pda_character"]
        got = cardio_followup.record_answer(visit, "pda_character:" + opts[0])
        db.session.commit()
        assert got == ("pda_character", opts[0])
        today = {m.code: m.value_text for m in Measurement.query.filter_by(visit_id=visit.id)}
        assert today["defect_kind_2"] == "PDA" and today["defect_count"] == TWO
        assert "defect_kind" not in today     # the ASD is not the PDA's parent


# ------------------------------------------------------------------ the screens
def test_the_card_names_each_defect_and_marks_the_one_followed(heart):
    _rules(heart, RULES)
    _asd_and_pda(heart)
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-cardio-each="2"' in page
    assert 'data-cardio-each-row="ASD"' in page and 'data-cardio-each-row="PDA"' in page
    pda = page.split('data-cardio-each-row="PDA"')[0].rsplit("<li", 1)[1]
    assert "is-pick" in pda
    asd = page.split('data-cardio-each-row="ASD"')[0].rsplit("<li", 1)[1]
    assert "is-pick" not in asd


def test_the_card_of_one_defect_has_no_lines(heart):
    _rules(heart, RULES)
    _put(heart, "defect_kind", text="ASD", days_ago=5)
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next" in page and "data-cardio-each=" not in page


def test_the_list_has_the_child_under_each_defect(heart):
    _rules(heart, RULES)
    _asd_and_pda(heart)
    doc = heart["sign_in"]("doc")
    for kind in ("ASD", "PDA"):
        page = doc.get(f"/panels/cardio-followup/children?defect={kind}").get_data(as_text=True)
        assert f'data-cardio-kid="{heart["ids"]["child"]}"' in page, kind
    page = doc.get("/panels/cardio-followup/children?defect=VSD").get_data(as_text=True)
    assert f'data-cardio-kid="{heart["ids"]["child"]}"' not in page
    page = doc.get("/panels/cardio-followup/children").get_data(as_text=True)
    assert page.count("data-cardio-kid-defect=") == 2
    assert 'data-cardio-kid-defect="PDA"' in page


def test_the_handbook_tells_it():
    from app.utils import handbook

    text = repr(handbook.__dict__)
    assert "عدد الفتحات" in text and "How many defects" in text
