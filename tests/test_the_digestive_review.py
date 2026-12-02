"""لوح الجهاز الهضمي بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (١ ديسمبر ٢٠٢٦).

* mid-upper arm circumference on the WHO arm circumference-for-age curve,
  3 to 60 months, from WHO's own published LMS — checked against WHO's own
  published −2/0/+2 SD values, not against numbers worked out here;
* «TTG ما نزلش رغم الحمية»: the lab's last two coeliac antibody results,
  fallen by no more than the clinic's number, only for a child last written
  down as keeping to the diet.
"""
import json
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _reading, specialty  # noqa: E402,F401
from tests.test_the_number_nobody_could_write_down import _lab_result  # noqa: E402

ACFA = json.load(open(os.path.join(os.path.dirname(__file__), "..", "app", "data", "growth", "who_acfa.json"),
                      encoding="utf-8"))


def _born(months):
    """A birth date this many months back by the engine's own 30.4375-day
    month — a day further at 3 so the age is not 2.99 and off the table."""
    on = date(2026, 12, 1)
    return on - timedelta(days=round(months * 30.4375) + (1 if months == 3 else 0)), on


@pytest.mark.parametrize("sex", ["boys", "girls"])
@pytest.mark.parametrize("month", ["3", "24", "60"])
def test_whos_own_sd_lines_come_back(sex, month):
    """WHO's published −2, 0 and +2 SD values (rounded to 0.1 cm by WHO) give
    back −2, 0 and +2 within what that rounding allows."""
    from app.utils import growth

    dob, on = _born(int(month))
    gender = "male" if sex == "boys" else "female"
    for col, want in (("SD2neg", -2), ("SD0", 0), ("SD2", 2)):
        got = growth.acfa(gender, dob, on, ACFA["sd_check"][sex][month][col])
        assert abs(got["z"] - want) < 0.07, (sex, month, col, got)


def test_where_the_curve_does_not_reach():
    from app.utils import growth

    dob, on = _born(2)
    assert growth.acfa("male", dob, on, 12)["why"] == "outside_ages"
    dob, on = _born(70)
    assert growth.acfa("male", dob, on, 16)["why"] == "outside_ages"
    dob, on = _born(24)
    assert growth.acfa(None, dob, on, 16)["why"] == "no_sex"
    assert growth.acfa("female", dob, on, 9)["beyond"] == "<-3", "the far tail is said as beyond"


def test_the_panel_shows_it(specialty):
    from datetime import datetime

    from app.extensions import db
    from app.models import Measurement, Patient, Setting, User, Visit

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "gastroenterology"
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        child = db.session.get(Patient, specialty["ids"]["child"])
        child.gender = "male"
        child.date_of_birth = visit.visit_date - timedelta(days=round(24 * 30.4375))
        db.session.add(Measurement(patient_id=child.id, visit_id=visit.id, code="muac", value_num=15.2,
                                   panel="gastroenterology", recorded_at=datetime.utcnow()))
        db.session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-acfa="' in page and "معايير نمو الأطفال من منظمة الصحة العالمية" in page


# ------------------------------------------------------------- TTG --------
def _arm(c, fall):
    c["sign_in"]("boss").post("/panels/alerts/set", data={
        "panel_key": "gastroenterology", "alert_code": "ttg_high", "threshold": str(fall), "is_active": "1"})


def test_ttg_not_falling_on_a_child_keeping_the_diet(specialty):
    _lab_result(specialty, "celiac_abs", "80", days_ago=120)
    _lab_result(specialty, "celiac_abs", "75", days_ago=5)
    _reading(specialty, "diet_adherence", text="ملتزم")
    assert "ttg_high" not in _fired(specialty, ["gastroenterology"]), "no number: silent"
    _arm(specialty, 10)
    assert "ttg_high" in _fired(specialty, ["gastroenterology"]), "fell 5, the clinic expects more than 10"
    _arm(specialty, 0)
    assert "ttg_high" not in _fired(specialty, ["gastroenterology"]), "it did fall"


def test_not_for_a_child_off_the_diet(specialty):
    _lab_result(specialty, "celiac_abs", "80", days_ago=120)
    _lab_result(specialty, "celiac_abs", "90", days_ago=5)
    _arm(specialty, 0)
    _reading(specialty, "diet_adherence", text="غير ملتزم")
    assert "ttg_high" not in _fired(specialty, ["gastroenterology"]), "not «despite the diet»"
    _reading(specialty, "diet_adherence", text="ملتزم")
    assert "ttg_high" in _fired(specialty, ["gastroenterology"])
