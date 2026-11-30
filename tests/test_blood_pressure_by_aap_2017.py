"""ضغط الدم بجداول AAP 2017 — قواعد صاحب العيادة (٢٩ نوفمبر ٢٠٢٦).

The expected numbers below are typed from the article's own pages (Flynn et
al., Pediatrics 2017;140(3):e20171904), not read back from our JSON — a test
that compared the file with itself would pass on any typo.

* under one year: outside the tables;
* 1 to under 13: systolic and diastolic each against the 95th centile for
  age, sex and height, each cut the lower of the centile and Table 3's fixed
  value; stage 2 from the 95th + 12 or 140/90, whichever is lower;
* 13 and over: Table 3's fixed values;
* one reading is not a diagnosis, and the screen says so.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

ON = date(2026, 11, 29)


def _born(years, days=10):
    return date(ON.year - years, ON.month, ON.day) - timedelta(days=days)


# Typed from the PDF. Table 4, p. 9, boys age 7, height 125.1 cm (50%):
# 90th 109/70, 95th 112/73, 95th+12 124/85.
# Table 4, p. 10, boys age 12, 95% height 165.5 cm: 95th 128 (SBP),
# 95th+12 140. Table 5, p. 14, girls age 17 — not used (≥13 is fixed).
# Table 5, p. 12, girls age 3, height 97.6 cm (50%): 90th SBP 104, 95th DBP 66.
def test_the_file_holds_what_the_article_prints():
    from app.utils import bp_aap

    t = bp_aap.tables()
    b7 = t["boys"]["7"]
    assert b7["height_cm"]["50"] == 125.1
    assert (b7["sbp"]["p90"]["50"], b7["sbp"]["p95"]["50"], b7["sbp"]["p95_plus12"]["50"]) == (109, 112, 124)
    assert (b7["dbp"]["p90"]["50"], b7["dbp"]["p95"]["50"], b7["dbp"]["p95_plus12"]["50"]) == (70, 73, 85)
    b12 = t["boys"]["12"]
    assert (b12["height_cm"]["95"], b12["sbp"]["p95"]["95"], b12["sbp"]["p95_plus12"]["95"]) == (165.5, 128, 140)
    g3 = t["girls"]["3"]
    assert (g3["height_cm"]["50"], g3["sbp"]["p90"]["50"], g3["dbp"]["p95"]["50"]) == (97.6, 104, 66)
    g17 = t["girls"]["17"]
    assert (g17["sbp"]["p95_plus12"]["95"], g17["dbp"]["p95"]["5"]) == (140, 80)
    assert sorted(map(int, t["boys"])) == sorted(map(int, t["girls"])) == list(range(1, 18))


def test_a_child_by_the_tables():
    from app.utils import bp_aap

    boy7 = _born(7)
    got = bp_aap.classify("male", boy7, ON, 105, 65, 125.0)
    assert (got["stage"], got["column"], got["rule"]) == ("normal", "50", "percentile")
    assert bp_aap.classify("male", boy7, ON, 110, 65, 125.0)["stage"] == "elevated"
    got = bp_aap.classify("male", boy7, ON, 113, 65, 125.0)
    assert (got["stage"], got["sbp_stage"], got["dbp_stage"]) == ("stage1", "stage1", "normal")
    assert bp_aap.classify("male", boy7, ON, 100, 74, 125.0)["stage"] == "stage1", \
        "the diastolic alone is enough"
    assert bp_aap.classify("male", boy7, ON, 124, 60, 125.0)["stage"] == "stage2"


def test_the_lower_of_the_centile_and_the_fixed_value():
    """A tall twelve-year-old: 95th + 12 is 140, the fixed 140 — and the 95th
    (128) is lower than the fixed 130, so 128 starts stage 1."""
    from app.utils import bp_aap

    boy12 = _born(12)
    got = bp_aap.classify("male", boy12, ON, 128, 60, 166.0)
    assert (got["column"], got["stage"]) == ("95", "stage1")
    assert got["cuts"]["sbp"]["stage2"] == 140
    assert got["cuts"]["sbp"]["elevated"] == 120, "the 90th is 122 here; 120/80 is lower"


def test_thirteen_and_over_are_the_fixed_values():
    from app.utils import bp_aap

    teen = _born(13)
    assert bp_aap.classify("female", teen, ON, 118, 78)["stage"] == "normal"
    assert bp_aap.classify("female", teen, ON, 125, 78)["stage"] == "elevated"
    assert bp_aap.classify("female", teen, ON, 118, 82)["stage"] == "stage1"
    assert bp_aap.classify("female", teen, ON, 141, 70)["stage"] == "stage2"
    assert bp_aap.classify("female", teen, ON, 118, 82)["rule"] == "fixed", "no height needed"


def test_where_the_tables_do_not_reach():
    from app.utils import bp_aap

    assert bp_aap.classify("male", ON - timedelta(days=200), ON, 100, 60, 70)["why"] == "under_one"
    assert bp_aap.classify("male", _born(5), ON, 100, 60, None)["why"] == "no_height"


@pytest.fixture()
def endo(clinic):
    from app.extensions import db
    from app.models import Patient, Setting, User, Visit, VitalSigns

    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "endocrinology"
        visit = db.session.get(Visit, clinic["ids"]["visit"])
        child = db.session.get(Patient, clinic["ids"]["child"])
        child.gender = "male"
        child.date_of_birth = visit.visit_date.replace(year=visit.visit_date.year - 7) - timedelta(days=10)
        db.session.add(VitalSigns(visit_id=visit.id, height_cm=125, bp_systolic=113, bp_diastolic=65))
        db.session.commit()
    return clinic


def test_the_endocrinology_alert_fires_and_says_one_reading_is_not_a_diagnosis(endo):
    from app.utils import panel_alerts

    with endo["app"].app_context():
        fired = {a["code"]: a for a in panel_alerts.evaluate(endo["ids"]["child"], ["endocrinology"])}
        assert fired["bp_high"]["detail"]["stage"] == "stage1"
    page = endo["sign_in"]("doc").get(f"/visits/{endo['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-bp-stage="stage1"' in page and "قياس واحد مش تشخيص" in page


def test_a_normal_reading_says_nothing(endo):
    from app.extensions import db
    from app.models import VitalSigns
    from app.utils import panel_alerts

    with endo["app"].app_context():
        v = VitalSigns.query.filter_by(visit_id=endo["ids"]["visit"]).one()
        v.bp_systolic, v.bp_diastolic = 100, 60
        db.session.commit()
        assert "bp_high" not in {a["code"] for a in panel_alerts.evaluate(endo["ids"]["child"], ["endocrinology"])}
