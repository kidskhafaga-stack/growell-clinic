"""لوح الكلى والمسالك بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (١ ديسمبر ٢٠٢٦).

He ticked all four:

* eGFR from the laboratory on the panel — already there: eGFR is one of the
  tests the panel follows, with the newest result and the curve (the lab
  works out the bedside Schwartz when it is set to — utils/lab_calc);
* «eGFR يهبط عبر الزيارات» on the lab's last two eGFRs, past the clinic's
  number;
* urine ml/kg/h worked out from the amount, the hours and today's weight;
* the blood-pressure alert by the AAP 2017 tables, the endocrinology rules.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401
from tests.test_the_number_nobody_could_write_down import _lab_result  # noqa: E402


def test_egfr_is_on_the_panel_already():
    from app.utils import panels

    assert "egfr" in panels.panel("nephrology")["charts"]


def test_egfr_falling_past_the_clinics_number(specialty):
    _lab_result(specialty, "egfr", "95", days_ago=120)
    _lab_result(specialty, "egfr", "78", days_ago=5)
    assert "egfr_drop" not in _fired(specialty, ["nephrology"]), "no number: silent"
    boss = specialty["sign_in"]("boss")
    boss.post("/panels/alerts/set", data={"panel_key": "nephrology", "alert_code": "egfr_drop",
                                          "threshold": "10", "is_active": "1"})
    assert "egfr_drop" in _fired(specialty, ["nephrology"])
    boss.post("/panels/alerts/set", data={"panel_key": "nephrology", "alert_code": "egfr_drop",
                                          "threshold": "20", "is_active": "1"})
    assert "egfr_drop" not in _fired(specialty, ["nephrology"]), "17 is not more than 20"


def test_the_pressure_by_the_aap_tables(specialty):
    from app.extensions import db
    from app.models import Patient, Visit, VitalSigns

    with specialty["app"].app_context():
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        child = db.session.get(Patient, specialty["ids"]["child"])
        child.gender = "male"
        child.date_of_birth = visit.visit_date.replace(year=visit.visit_date.year - 7) - timedelta(days=10)
        db.session.add(VitalSigns(visit_id=visit.id, height_cm=125, bp_systolic=113, bp_diastolic=65))
        db.session.commit()
    assert "bp_high" in _fired(specialty, ["nephrology"]), "stage 1 for a 7-year-old boy of 125 cm"


# ------------------------------------------------------------ urine rate --
def test_the_arithmetic():
    from app.utils import per_kg_hour

    assert per_kg_hour.work_out(600, 24, 25) == 1.0
    assert per_kg_hour.work_out(300, 12, 20) == 1.25
    assert per_kg_hour.work_out(300, 0, 20) is None and per_kg_hour.work_out(300, 12, None) is None


@pytest.fixture()
def renal(specialty):
    from app.extensions import db
    from app.models import Setting, User, Visit, VitalSigns

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "nephrology"
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        db.session.add(VitalSigns(visit_id=visit.id, weight_kg=20))
        db.session.commit()
    return specialty


def _rows(c):
    from app.models import Measurement

    with c["app"].app_context():
        return {m.code: m.value_num for m in Measurement.query.filter_by(visit_id=c["ids"]["visit"])}


def test_the_visit_works_out_ml_per_kg_per_hour(renal):
    url = f"/visits/{renal['ids']['visit']}/record"
    doc = renal["sign_in"]("doc")
    page = doc.get(url).get_data(as_text=True)
    assert 'data-per-kg-hour="urine_volume_ml,urine_hours"' in page
    doc.post(url, data={"chief_complaint": "متابعة", "specialty_panel": "nephrology", "weight_kg": "20",
                        "m_urine_volume_ml": "300", "m_urine_hours": "12", "m_urine_output": "9"})
    rows = _rows(renal)
    assert rows["urine_output"] == 1.25, "what the page sent is not what is kept"
    assert (rows["urine_volume_ml"], rows["urine_hours"]) == (300, 12)


def test_typed_by_hand_without_the_parts_stays(renal):
    url = f"/visits/{renal['ids']['visit']}/record"
    renal["sign_in"]("doc").post(url, data={"chief_complaint": "متابعة", "specialty_panel": "nephrology",
                                            "weight_kg": "20", "m_urine_output": "0.8"})
    assert _rows(renal)["urine_output"] == 0.8
