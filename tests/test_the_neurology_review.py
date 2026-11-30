"""لوح المخ والأعصاب بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٣٠ نوفمبر ٢٠٢٦).

He ticked all four:

* «تاريخ آخر نوبة», with the seizure-free days worked out from the visit's
  day; «أطول فترة بلا نوبة» retired, its readings keeping their name;
* the seizure's type and length asked only when the month had seizures;
* «الجرعة لكل كجم قلّت بزيادة الوزن»: the same mg over more kg, the number
  said and no dose suggested, past the clinic's percentage;
* the milestones written once: the neurologist writes the developmental
  panel's four boxes, and a doctor working both is asked once.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401


def _doctor_works(c, panels):
    from app.extensions import db
    from app.models import Setting, User

    with c["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, c["ids"]["doctor"]).specialty_panels = panels
        db.session.commit()


def _page(c):
    return c["sign_in"]("doc").get(f"/visits/{c['ids']['visit']}/record").get_data(as_text=True)


# ------------------------------------------------- only with seizures ------
def test_type_and_length_only_when_the_month_had_seizures(specialty):
    from app.models import Measurement
    from app.utils import panels

    with specialty["app"].app_context():
        f = panels.field_map("neurology")["seizure_type"]
        assert not panels.shown(f, {"seizures_per_month": "0"})
        assert not panels.shown(f, {"seizures_per_month": ""})
        assert panels.shown(f, {"seizures_per_month": "2"})
    _doctor_works(specialty, "neurology")
    assert 'data-show-if="seizures_per_month" data-show-above="0"' in _page(specialty)
    url = f"/visits/{specialty['ids']['visit']}/record"
    doc = specialty["sign_in"]("doc")
    doc.post(url, data={"chief_complaint": "متابعة", "specialty_panel": "neurology",
                        "m_seizures_per_month": "0", "m_seizure_type": "بؤرية", "m_seizure_duration_min": "3"})
    with specialty["app"].app_context():
        codes = {m.code for m in Measurement.query.filter_by(visit_id=specialty["ids"]["visit"])}
        assert "seizure_type" not in codes and "seizure_duration_min" not in codes
    doc.post(url, data={"chief_complaint": "متابعة", "specialty_panel": "neurology",
                        "m_seizures_per_month": "3", "m_seizure_type": "بؤرية", "m_seizure_duration_min": "3"})
    with specialty["app"].app_context():
        codes = {m.code for m in Measurement.query.filter_by(visit_id=specialty["ids"]["visit"])}
        assert {"seizure_type", "seizure_duration_min"} <= codes


# --------------------------------------------- the last seizure's date -----
def test_the_last_seizure_and_the_days_since(specialty):
    from app.extensions import db
    from app.models import Measurement, Visit
    from app.utils import panels

    with specialty["app"].app_context():
        codes = [f["code"] for f in panels.panel("neurology")["fields"]]
        assert "last_seizure_date" in codes
        assert "seizure_free_days" not in codes and "milestones" not in codes, "retired"
        assert panels.field_labels()["seizure_free_days"]["label_ar"] == "أطول فترة بلا نوبة", \
            "a reading already on the file keeps its name"
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        db.session.add(Measurement(patient_id=visit.patient_id, visit_id=visit.id, code="last_seizure_date",
                                   value_text=(visit.visit_date - timedelta(days=40)).isoformat(),
                                   panel="neurology"))
        db.session.commit()
        assert panels.days_since("2026-01-01", None) is None and panels.days_since("x", visit.visit_date) is None
    _doctor_works(specialty, "neurology")
    page = _page(specialty)
    assert 'data-days-since="last_seizure_date"' in page and "من غير نوبات من 40 يوم" in page


# ---------------------------------------------------- one milestone box ----
def test_the_neurologist_writes_the_developmental_boxes(specialty):
    from app.models import Measurement
    from app.utils import panels

    with specialty["app"].app_context():
        f = panels.field_map("neurology")["gross_motor"]
        assert f["borrowed_from"] == "developmental"
    _doctor_works(specialty, "neurology")
    assert _page(specialty).count('name="m_gross_motor"') == 3, "three chips, one box"
    specialty["sign_in"]("doc").post(f"/visits/{specialty['ids']['visit']}/record", data={
        "chief_complaint": "متابعة", "specialty_panel": "neurology", "m_gross_motor": "متأخرة"})
    with specialty["app"].app_context():
        row = Measurement.query.filter_by(visit_id=specialty["ids"]["visit"], code="gross_motor").one()
        assert (row.value_text, row.panel) == ("متأخرة", "developmental")


def test_a_doctor_working_both_is_asked_once(specialty):
    _doctor_works(specialty, "neurology,developmental")
    page = _page(specialty)
    assert page.count('name="m_gross_motor"') == 3
    assert 'data-borrowed-from="developmental"' not in page


# --------------------------------------------------- the dose per kg -------
def _regimen(c, then_kg, now_kg, days_ago=120):
    from app.models import Drug, GenericDrug, GrowthRecord, Visit, VisitMedication, VitalSigns
    from app.utils.clock import local_today

    db = c["db"]
    valproate = GenericDrug(name_ar="فالبروات", name_en="Valproate", atc_code="N03AG01", routes="oral")
    para = GenericDrug(name_ar="باراسيتامول", name_en="Paracetamol", atc_code="N02BE01", routes="oral")
    db.session.add_all([valproate, para])
    db.session.flush()
    depakine = Drug(trade_name="Depakine", generic_id=valproate.id, form="syrup", conc_mg_per_ml=40)
    panadol = Drug(trade_name="Panadol", generic_id=para.id, form="syrup", conc_mg_per_ml=24)
    db.session.add_all([depakine, panadol])
    db.session.flush()
    v = Visit(patient_id=c["ids"]["child"], doctor_id=c["ids"]["doctor"],
              visit_date=local_today() - timedelta(days=days_ago), status="completed")
    db.session.add(v)
    db.session.flush()
    db.session.add(VitalSigns(visit_id=v.id, weight_kg=then_kg))
    db.session.add(VisitMedication(visit_id=v.id, patient_id=v.patient_id, drug_id=depakine.id,
                                   name="Depakine", dose="5 ml", frequency="كل 12 ساعة"))
    # A later visit that wrote only a fever medicine is not a new regimen.
    later = Visit(patient_id=v.patient_id, doctor_id=v.doctor_id,
                  visit_date=local_today() - timedelta(days=10), status="completed")
    db.session.add(later)
    db.session.flush()
    db.session.add(VisitMedication(visit_id=later.id, patient_id=v.patient_id, drug_id=panadol.id,
                                   name="Panadol", dose="5 ml", frequency="كل 6 ساعات"))
    db.session.add(GrowthRecord(patient_id=v.patient_id, record_date=local_today() - timedelta(days=5),
                                weight_kg=now_kg))
    db.session.commit()


def test_the_same_milligrams_over_more_kilograms(specialty):
    from app.utils import dose_per_kg

    with specialty["app"].app_context():
        _regimen(specialty, 20, 25)
        got = dose_per_kg.fall(specialty["ids"]["child"], "N03A")
        assert (got["pct"], got["then_kg"], got["now_kg"]) == (20.0, 20.0, 25.0)
        assert got["drugs"] == [{"name": "Depakine", "mg_day": 400.0, "then": 20.0, "now": 16.0}]
        assert dose_per_kg.fall(specialty["ids"]["other_child"], "N03A") is None


def test_the_alert_says_the_number_past_the_clinics_percentage(specialty):
    with specialty["app"].app_context():
        _regimen(specialty, 20, 25)
    assert "dose_low" not in _fired(specialty, ["neurology"]), "no number from the clinic: silent"
    boss = specialty["sign_in"]("boss")
    boss.post("/panels/alerts/set", data={"panel_key": "neurology", "alert_code": "dose_low",
                                          "threshold": "10", "is_active": "1"})
    assert "dose_low" in _fired(specialty, ["neurology"])
    _doctor_works(specialty, "neurology")
    page = _page(specialty)
    assert 'data-dose-fall="20.0"' in page and "Depakine: 20.0 → 16.0 mg/kg" in page
    boss.post("/panels/alerts/set", data={"panel_key": "neurology", "alert_code": "dose_low",
                                          "threshold": "25", "is_active": "1"})
    assert "dose_low" not in _fired(specialty, ["neurology"])


def test_lighter_now_is_no_fall(specialty):
    from app.utils import dose_per_kg

    with specialty["app"].app_context():
        _regimen(specialty, 25, 24)
        assert dose_per_kg.fall(specialty["ids"]["child"], "N03A") is None
