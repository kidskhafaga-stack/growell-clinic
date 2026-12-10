"""لوح الأورام بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٩ ديسمبر
٢٠٢٦): «Mosteller، والتنبيه بأرقام العيادة».

* **BSA by Mosteller** (N Engl J Med 1987) on the oncology panel, from the
  nurse's weight and height today — the same function the heart panel uses,
  shown and never stored, the source beside it; nothing without both.
* **«حمى مع نقص العدلات»** with three numbers, all the clinic's: the
  temperature from, the neutrophils below, and how many days back both may
  be. An old count with a new fever is not this alert; nothing fires without
  every number.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_the_number_nobody_could_write_down import _fired, _lab_result, specialty  # noqa: E402,F401


def _vitals(c, days_ago=0, **v):
    from app.models import Visit, VitalSigns
    from app.utils.clock import local_today

    with c["app"].app_context():
        visit = Visit(patient_id=c["ids"]["child"], doctor_id=c["ids"]["doctor"],
                      visit_date=local_today() - timedelta(days=days_ago))
        c["db"].session.add(visit)
        c["db"].session.flush()
        c["db"].session.add(VitalSigns(visit_id=visit.id, **v))
        c["db"].session.commit()


def _arm(c, fever_at, anc_below, days):
    return c["sign_in"]("boss").post("/panels/alerts/set", data={
        "panel_key": "oncology", "alert_code": "fever_neutropenia",
        "threshold": "" if fever_at is None else str(fever_at),
        "threshold_high": "" if anc_below is None else str(anc_below),
        "within_days": "" if days is None else str(days), "is_active": "1"}, follow_redirects=True)


# ------------------------------------------------------------------ BSA --
def test_mosteller_as_published():
    from app.utils import cardio

    got = cardio.bsa(20, 110, "Mosteller")
    assert len(got) == 1 and got[0]["formula"] == "Mosteller"
    assert got[0]["m2"] == round((110 * 20 / 3600) ** 0.5, 2) == 0.78
    assert cardio.bsa(20, None, "Mosteller") == []


def test_the_oncology_panel_shows_it(specialty):
    from app.extensions import db
    from app.models import User, Visit, VitalSigns

    with specialty["app"].app_context():
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "oncology"
        db.session.add(VitalSigns(visit_id=specialty["ids"]["visit"], weight_kg=20, height_cm=110))
        db.session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-panel-bsa="oncology"' in page and "0.78 m²" in page and "Mosteller, N Engl J Med 1987" in page


def test_no_height_no_bsa(specialty):
    from app.extensions import db
    from app.models import User, VitalSigns

    with specialty["app"].app_context():
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "oncology"
        db.session.add(VitalSigns(visit_id=specialty["ids"]["visit"], weight_kg=20))
        db.session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-panel-bsa=' not in page


# ------------------------------------------------- fever + neutropenia --
def test_silent_until_the_clinic_writes_all_three(specialty):
    _vitals(specialty, temperature_c=38.6)
    _lab_result(specialty, "anc", 0.3)
    assert "fever_neutropenia" not in _fired(specialty, ["oncology"])
    _arm(specialty, 38.3, 0.5, None)
    assert "fever_neutropenia" not in _fired(specialty, ["oncology"]), "no window: not armed"
    _arm(specialty, 38.3, None, 2)
    assert "fever_neutropenia" not in _fired(specialty, ["oncology"]), "no neutrophil number"
    _arm(specialty, 38.3, 0.5, 2)
    assert "fever_neutropenia" in _fired(specialty, ["oncology"])


def test_both_sides_must_hold(specialty):
    _arm(specialty, 38.3, 0.5, 2)
    _vitals(specialty, temperature_c=37.9)
    _lab_result(specialty, "anc", 0.3)
    assert "fever_neutropenia" not in _fired(specialty, ["oncology"]), "no fever"
    _vitals(specialty, temperature_c=38.3)
    assert "fever_neutropenia" in _fired(specialty, ["oncology"]), "at the number counts"
    _lab_result(specialty, "anc", 0.5)
    assert "fever_neutropenia" not in _fired(specialty, ["oncology"]), "0.5 is not below 0.5"


def test_an_old_count_is_not_this_alert(specialty):
    _arm(specialty, 38.3, 0.5, 2)
    _lab_result(specialty, "anc", 0.2, days_ago=10)
    _vitals(specialty, temperature_c=39)
    assert "fever_neutropenia" not in _fired(specialty, ["oncology"])


def test_the_screen_says_both_readings(specialty):
    from app.extensions import db
    from app.models import User

    with specialty["app"].app_context():
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "oncology"
        db.session.commit()
    _arm(specialty, 38.3, 0.5, 2)
    _vitals(specialty, temperature_c=38.8)
    _lab_result(specialty, "anc", 0.3)
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert "data-fever-low" in page and "38.8" in page and "0.3" in page


def test_the_settings_screen_names_the_two_numbers(specialty):
    page = specialty["sign_in"]("boss").get("/panels/alerts").get_data(as_text=True)
    assert "الحرارة من (°م) فأكتر" in page and "عدد العدلات المطلق (ANC) أقل من (بوحدة المعمل)" in page
    assert "الاتنين في آخر كام يوم" in page


def test_the_days_are_the_clinics_own(specialty):
    """The vitals are stored at the clinic's midnight, which in UTC is the
    evening before: a fever taken today is today's, and a window of 0 days
    still sees it."""
    from app.models import Setting
    from app.utils import panel_alerts
    from app.utils.clock import local_today

    with specialty["app"].app_context():
        Setting.set("clinic_timezone", "Africa/Cairo")
        specialty["db"].session.commit()
    _arm(specialty, 38.3, 0.5, 0)
    _vitals(specialty, temperature_c=38.8)
    _lab_result(specialty, "anc", 0.3)
    with specialty["app"].app_context():
        got = [a for a in panel_alerts.evaluate(specialty["ids"]["child"], ["oncology"])
               if a["code"] == "fever_neutropenia"]
        assert got and got[0]["detail"]["temp_on"] == local_today()
