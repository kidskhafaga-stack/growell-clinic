"""لوح الجلدية بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٢ ديسمبر ٢٠٢٦):
EASI هو المقياس الأساسي.

The formula, the multipliers and the severity words are Hanifin et al.'s
practical guide (Dermatitis 2022, PMC9154300), Figure 1: region score =
(E + I + Ex + L) × area score × multiplier, summed over four regions; under
8 years 0.2/0.3/0.2/0.3 (head/trunk/upper/lower), from 8 on 0.1/0.3/0.2/0.4.
The guide prints no worked patient, so the cases below are the figure's
sheet filled in by hand, each step written out.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401

# head: signs 2+1+1+0 = 4, 30 % → area 3; trunk: 1+1+0+0 = 2, 10 % → 2;
# upper: 2+2+1+1 = 6, 50 % → 4; lower: none.
SHEET = {
    "head": {"area": 30, "erythema": 2, "oedema": 1, "excoriation": 1, "lichenification": 0},
    "trunk": {"area": 10, "erythema": 1, "oedema": 1, "excoriation": 0, "lichenification": 0},
    "upper": {"area": 50, "erythema": 2, "oedema": 2, "excoriation": 1, "lichenification": 1},
    "lower": {"area": 0, "erythema": 0, "oedema": 0, "excoriation": 0, "lichenification": 0},
}


def test_the_sheet_for_a_child_under_8():
    from app.utils import easi

    # 4×3×0.2 + 2×2×0.3 + 6×4×0.2 + 0 = 2.4 + 1.2 + 4.8 = 8.4
    assert easi.compute(SHEET, "child") == 8.4 and easi.band(8.4) == "moderate"


def test_the_same_sheet_from_8_on():
    from app.utils import easi

    # 4×3×0.1 + 2×2×0.3 + 6×4×0.2 + 0 = 1.2 + 1.2 + 4.8 = 7.2
    assert easi.compute(SHEET, "adult") == 7.2


def test_the_area_score_table():
    from app.utils import easi

    got = [easi.area_score(p) for p in (0, 1, 9, 9.5, 10, 29, 30, 49, 50, 69, 70, 89, 90, 100)]
    assert got == [0, 1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6]
    assert easi.area_score(101) is None and easi.area_score("") is None


def test_the_published_range_and_bands():
    from app.utils import easi

    worst = {r: {"area": 100, **{s: 3 for s in easi.SIGNS}} for r in easi.REGIONS}
    assert easi.compute(worst, "child") == 72 and easi.compute(worst, "adult") == 72, "0–72"
    assert [easi.band(v) for v in (0, 0.1, 1.0, 1.1, 7.0, 7.1, 21.0, 21.1, 50.0, 50.1)] == [
        "clear", "almost_clear", "almost_clear", "mild", "mild", "moderate", "moderate",
        "severe", "severe", "very_severe"]


def test_half_points_only_between_1_and_3_and_nothing_guessed():
    from app.utils import easi

    half = {r: dict(v) for r, v in SHEET.items()}
    half["head"]["erythema"] = 2.5
    assert easi.compute(half, "child") == pytest.approx(8.4 + 0.5 * 3 * 0.2)
    half["head"]["erythema"] = 0.5
    assert easi.compute(half, "child") is None, "0.5 is not a grade"
    missing = {r: dict(v) for r, v in SHEET.items()}
    del missing["trunk"]["oedema"]
    assert easi.compute(missing, "child") is None
    assert easi.compute(SHEET, None) is None, "no age, no multipliers"
    assert easi.group_for(7.99) == "child" and easi.group_for(8) == "adult"


# --------------------------------------------------------- on the visit ----
@pytest.fixture()
def derm(specialty):
    from app.extensions import db
    from app.models import Patient, Setting, User, Visit

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "dermatology"
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        db.session.get(Patient, specialty["ids"]["child"]).date_of_birth = visit.visit_date - timedelta(days=5 * 365)
        db.session.commit()
    return specialty


def _form():
    data = {"chief_complaint": "أكزيما", "specialty_panel": "dermatology", "m_easi": "99"}
    for r, part in SHEET.items():
        for k, v in part.items():
            data[f"easi__{r}_{k}"] = str(v)
    return data


def test_the_visit_works_out_easi(derm):
    from app.models import Measurement

    url = f"/visits/{derm['ids']['visit']}/record"
    doc = derm["sign_in"]("doc")
    page = doc.get(url).get_data(as_text=True)
    assert 'data-easi-calc="easi"' in page and 'data-easi-group="child"' in page and "PMC9154300" in page
    doc.post(url, data=_form())
    with derm["app"].app_context():
        rows = {m.code: m for m in Measurement.query.filter_by(visit_id=derm["ids"]["visit"])}
    assert rows["easi"].value_num == 8.4, "the server's own sum, not what the page sent"
    assert rows["easi_parts"].value_text
    page = doc.get(url).get_data(as_text=True)
    assert 'data-easi-result="8.4"' in page


def test_half_a_sheet_is_not_a_score(derm):
    from app.models import Measurement

    form = _form()
    form["easi__lower_area"] = ""
    form["m_easi"] = "5"
    derm["sign_in"]("doc").post(f"/visits/{derm['ids']['visit']}/record", data=form)
    with derm["app"].app_context():
        rows = {m.code: m.value_num for m in Measurement.query.filter_by(visit_id=derm["ids"]["visit"])}
    assert rows["easi"] == 5, "the box keeps what the doctor typed"
