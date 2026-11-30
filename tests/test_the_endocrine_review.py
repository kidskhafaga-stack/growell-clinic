"""لوح الغدد والسكر بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٢٩ نوفمبر ٢٠٢٦).

He ticked all four. Three are here; the blood pressure over the 95th
centile waits for the AAP 2017 tables themselves, entered from the official
source with worked examples rather than from memory.

* growth velocity from the last two heights, in cm a year, with the months
  between them said beside it;
* the target height from the parents' heights by Tanner's formula, its
  source named, the parents' heights read from the newest entry;
* insulin per kilogram from the day's total units over today's weight.
"""
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


def test_the_three_numbers():
    from app.utils import endo

    th = endo.target_height(175, 160, "male")
    assert (th["cm"], th["low"], th["high"]) == (174.0, 165.5, 182.5)
    assert endo.target_height(175, 160, "female")["cm"] == 161.0
    assert endo.target_height(175, None, "male") is None
    assert endo.insulin_per_kg(24, 30) == 0.8
    assert endo.insulin_per_kg(24, None) is None


def test_growth_velocity_from_the_last_two_heights(clinic):
    from app.models import GrowthRecord
    from app.utils import endo

    with clinic["app"].app_context():
        kid = clinic["ids"]["child"]
        for on, cm in ((date(2025, 6, 1), 100.0), (date(2026, 1, 1), 103.0), (date(2026, 7, 1), 106.0)):
            clinic["db"].session.add(GrowthRecord(patient_id=kid, record_date=on, height_cm=cm))
        clinic["db"].session.add(GrowthRecord(patient_id=kid, record_date=date(2026, 7, 1), weight_kg=17))
        clinic["db"].session.commit()
        v = endo.velocity(kid)
        assert (v["from"], v["to"], v["months"]) == (date(2026, 1, 1), date(2026, 7, 1), 5.9)
        assert v["cm_per_year"] == round(3 * 365.25 / 181, 1)
        assert endo.velocity(kid, upto=date(2025, 12, 1)) is None, "one height is not a speed"


def test_the_panel_shows_them(clinic):
    from app.extensions import db
    from app.models import Measurement, Patient, Setting, User, Visit, VitalSigns

    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "endocrinology"
        child = db.session.get(Patient, clinic["ids"]["child"])
        child.gender = "female"
        visit = db.session.get(Visit, clinic["ids"]["visit"])
        db.session.add(VitalSigns(visit_id=visit.id, weight_kg=30))
        earlier = Visit(patient_id=child.id, doctor_id=clinic["ids"]["doctor"],
                        visit_date=visit.visit_date - timedelta(days=90), status="completed")
        db.session.add(earlier)
        db.session.flush()
        for code, num, on in (("father_height_cm", 175, earlier.id), ("mother_height_cm", 160, earlier.id),
                              ("insulin_units_day", 24, visit.id)):
            db.session.add(Measurement(patient_id=child.id, visit_id=on, code=code, value_num=num,
                                       panel="endocrinology", recorded_at=datetime.utcnow()))
        db.session.commit()
    page = clinic["sign_in"]("doc").get(f"/visits/{clinic['ids']['visit']}/record").get_data(as_text=True)
    assert "data-target-height" in page and "161.0 cm" in page and "Tanner" in page
    assert "data-insulin-per-kg" in page and "0.8 U/kg" in page


def test_yesterdays_insulin_is_not_todays(clinic):
    """The day's total is today's figure only."""
    from app.extensions import db
    from app.models import Measurement, Visit, VitalSigns
    from app.utils import endo

    with clinic["app"].app_context():
        visit = db.session.get(Visit, clinic["ids"]["visit"])
        db.session.add(VitalSigns(visit_id=visit.id, weight_kg=30))
        earlier = Visit(patient_id=visit.patient_id, doctor_id=clinic["ids"]["doctor"],
                        visit_date=visit.visit_date - timedelta(days=30), status="completed")
        db.session.add(earlier)
        db.session.flush()
        db.session.add(Measurement(patient_id=visit.patient_id, visit_id=earlier.id,
                                   code="insulin_units_day", value_num=24, recorded_at=datetime.utcnow()))
        db.session.commit()
        got = endo.read(visit)
        assert got is None or got["insulin"] is None
