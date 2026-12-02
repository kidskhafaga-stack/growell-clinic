"""Coronary Z by Boston (McCrindle 2007) and Dallaire & Dahdah 2011 — chosen
by the doctor beside the Korean model, the owner's decision of 2 Dec 2026.

The coefficients came from the owner (HeartCalc / Z Score Project). The
expected values are not worked out here: they are Kim 2022's Table 5
(Clin Exp Pediatr, PMC9441617), computed there with an independent
calculator for two children, both models side by side. All twelve agree to
the printed 0.01.

The owner's rules: each model on its own and never averaged; unrounded
inside; the model named with every result; the AHA 2017 class with Boston
and not replaced by a Dallaire Z.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

# Kim 2022 Table 5: (age, weight kg, height cm, LAD mm, Boston Z, Dallaire Z).
TABLE_5 = [
    ("2 y", 13, 90, 2.5, 2.57, 2.71), ("2 y", 13, 90, 4, 8.31, 7.06), ("2 y", 13, 90, 8, 23.64, 18.67),
    ("5 y", 19, 110, 3, 3.11, 3.16), ("5 y", 19, 110, 4, 6.46, 5.85), ("5 y", 19, 110, 8, 19.86, 16.63),
]


@pytest.mark.parametrize("age, kg, cm, mm, boston, dallaire", TABLE_5)
def test_kim_2022_table_5(age, kg, cm, mm, boston, dallaire):
    from app.utils import cardio

    for model, printed in (("boston_2007", boston), ("dallaire_2011", dallaire)):
        got = cardio.coronaries(kg, cm, None, {"lad": mm}, model)
        assert got["bsa_source"].startswith("Haycock")
        assert round(got["rows"][0]["z"], 2) == printed, (age, mm, model)


def test_haycock_as_kim_prints_it():
    from app.utils import cardio

    assert round(cardio.coronaries(13, 90, None, {"lad": 3}, "boston_2007")["bsa"], 4) == 0.5737
    assert round(cardio.coronaries(19, 110, None, {"lad": 3}, "dallaire_2011")["bsa"], 4) == 0.7619


def test_unrounded_and_never_averaged():
    from app.utils import cardio

    b = cardio.coronaries(13, 90, None, {"lad": 2.5}, "boston_2007")
    d = cardio.coronaries(13, 90, None, {"lad": 2.5}, "dallaire_2011")
    assert b["rows"][0]["z"] != round(b["rows"][0]["z"], 2), "kept unrounded inside"
    assert b["model"] != d["model"] and "Boston" in b["model"] and "Dallaire" in d["model"]
    assert set(cardio._coronary_models()) == {"korean_2024", "boston_2007", "dallaire_2011"}


def test_the_aha_class_goes_with_boston_not_dallaire():
    from app.utils import cardio

    b = cardio.coronaries(13, 90, None, {"lad": 4}, "boston_2007")
    d = cardio.coronaries(13, 90, None, {"lad": 4}, "dallaire_2011")
    assert b["aha_class"] and b["rows"][0]["class"] == "medium"
    assert not d["aha_class"] and d["rows"][0]["class"] is None and d["no_class"]["ar"]


def test_boston_has_no_lcx_and_says_so():
    from app.utils import cardio

    got = cardio.coronaries(19, 110, None, {"lcx": 2.5, "lad": 3}, "boston_2007")
    lcx = next(r for r in got["rows"] if r["artery"] == "lcx")
    assert lcx["z"] is None and lcx["missing"]["ar"]
    assert cardio.coronaries(19, 110, None, {"lcx": 2.5}, "dallaire_2011")["rows"][0]["z"] is not None


def test_sex_is_needed_only_by_the_korean_model():
    from app.utils import cardio

    assert cardio.coronaries(19, 110, None, {"lad": 3}, "korean_2024") is None
    assert cardio.coronaries(19, 110, None, {"lad": 3}, "boston_2007") is not None


# ------------------------------------------------- chosen, and kept --------
def _diameter(c, visit_id, code, value, text=None, days_ago=0):
    from app.models import Measurement

    c["db"].session.add(Measurement(patient_id=c["ids"]["child"], visit_id=visit_id, code=code,
                                    value_num=value, value_text=text, panel="cardiology",
                                    recorded_at=datetime.utcnow() - timedelta(days=days_ago)))


def _page(c):
    return c["sign_in"]("doc").get(f"/visits/{c['ids']['visit']}/record").get_data(as_text=True)


def _setup(c):
    from app.extensions import db
    from app.models import Patient, Setting, User, Visit, VitalSigns

    Setting.set("mod_enabled:panels", "1")
    db.session.get(User, c["ids"]["doctor"]).specialty_panels = "cardiology"
    db.session.get(Patient, c["ids"]["child"]).gender = "male"
    visit = db.session.get(Visit, c["ids"]["visit"])
    db.session.add(VitalSigns(visit_id=visit.id, weight_kg=13, height_cm=90))
    _diameter(c, visit.id, "lad_mm", 4)
    return visit


def test_the_doctor_chooses_boston(clinic):
    with clinic["app"].app_context():
        visit = _setup(clinic)
        _diameter(clinic, visit.id, "cz_model", None, "Boston 2007")
        clinic["db"].session.commit()
    page = _page(clinic)
    assert 'data-coronary-model="boston_2007"' in page and "McCrindle" in page
    assert "Z = 8.31" in page and 'data-coronary-class="medium"' in page
    assert "data-coronary-carried" not in page
    assert 'name="m_cz_model"' in page


def test_the_childs_model_is_kept_for_follow_up(clinic):
    from app.models import Visit
    from app.utils.clock import local_today

    with clinic["app"].app_context():
        db = clinic["db"]
        visit = _setup(clinic)
        before = Visit(patient_id=visit.patient_id, doctor_id=visit.doctor_id,
                       visit_date=local_today() - timedelta(days=60), status="completed")
        db.session.add(before)
        db.session.flush()
        _diameter(clinic, before.id, "cz_model", None, "Dallaire 2011", days_ago=60)
        db.session.commit()
    page = _page(clinic)
    assert 'data-coronary-model="dallaire_2011"' in page and "data-coronary-carried" in page
    assert "Z = 7.06" in page and "data-coronary-no-class" in page
    assert 'data-coronary-class=""' in page


def test_without_a_choice_the_korean_model_as_before(clinic):
    with clinic["app"].app_context():
        _setup(clinic)
        clinic["db"].session.commit()
    page = _page(clinic)
    assert 'data-coronary-model="korean_2024"' in page and "J Korean Med Sci 2024" in page


def test_no_weight_yet_but_8_mm_is_giant_on_the_screen(clinic):
    from app.extensions import db
    from app.models import Setting, User, Visit

    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "cardiology"
        visit = db.session.get(Visit, clinic["ids"]["visit"])
        _diameter(clinic, visit.id, "rca_mm", 12.5)
        db.session.commit()
    page = _page(clinic)
    assert 'data-coronary-class="giant"' in page and "data-coronary-no-z" in page and "Z = —" in page
