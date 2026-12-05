"""Coronary artery Z scores by the Korean multicenter model — the paper the
owner sent on 1 Dec 2026 (Jin et al., J Korean Med Sci 2024;39:e144).

Z = (ln(M) − a − β1·ln(BSA)) / √MSE, sex-specific, BSA by DuBois (Table 4).
The expected values are the paper's own Table 5 — its 16 patients with a
BSA, each diameter and Z score as printed — not numbers worked out here.
One row (patient 16) prints 11.12 where the equation gives 11.09; it is kept
at its printed value with the tolerance said, rather than hidden.
"""
import math
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

# Table 5: (number, BSA m², artery, diameter mm, printed Z). All male.
TABLE_5 = [
    (1, 0.949, "rca", 9.0, 8.49), (2, 0.416, "rca", 8.5, 10.47), (3, 0.651, "lad", 5.0, 6.31),
    (4, 0.725, "lad", 5.3, 6.39), (5, 0.820, "rca", 8.8, 8.76), (6, 1.001, "lad", 7.6, 7.84),
    (8, 0.678, "rca", 7.4, 8.22), (9, 0.834, "rca", 14.0, 11.60), (10, 0.709, "rca", 7.3, 8.01),
    (11, 1.124, "rca", 8.0, 7.27), (12, 0.685, "rca", 15.0, 12.58), (13, 0.716, "rca", 9.0, 9.28),
    (14, 0.588, "rca", 12.5, 11.88), (16, 0.711, "rca", 12.0, 11.12), (17, 0.606, "rca", 17.0, 13.71),
    (18, 0.440, "lad", 8.9, 11.10),
]


@pytest.mark.parametrize("n, bsa, artery, mm, printed", TABLE_5)
def test_the_papers_own_patients(n, bsa, artery, mm, printed):
    from app.utils import cardio

    tolerance = 0.04 if n == 16 else 0.01
    assert abs(cardio.coronary_z(mm, bsa, "male", artery) - printed) <= tolerance, n


def test_table_4_as_printed():
    from app.utils import cardio

    c = cardio._coronary_models()["korean_2024"]["coefficients"]
    assert c["male"]["lmca"] == {"a": 1.0372, "b1": 0.4169, "mse": 0.0227}
    assert c["female"]["lcx"] == {"a": 0.6495, "b1": 0.4420, "mse": 0.0436}
    assert c["female"]["rca"] == {"a": 0.8179, "b1": 0.4664, "mse": 0.0258}
    assert c["male"]["lad"] == {"a": 0.8134, "b1": 0.4226, "mse": 0.0240}


def test_sex_matters_and_nothing_is_guessed():
    from app.utils import cardio

    assert cardio.coronary_z(3.0, 0.8, "male", "lad") != cardio.coronary_z(3.0, 0.8, "female", "lad")
    assert cardio.coronary_z(3.0, 0.8, None, "lad") is None
    assert cardio.coronary_z(3.0, 0.8, "male", "aorta") is None
    assert cardio.coronary_z(None, 0.8, "male", "lad") is None
    # DuBois, Arch Intern Med 1916: 0.007184 × W^0.425 × H^0.725.
    assert cardio.DUBOIS[1](20, 115) == pytest.approx(0.007184 * 20 ** 0.425 * 115 ** 0.725)
    got = cardio.coronaries(20, 115, "female", {"lad": 2.4, "rca": None})
    assert [r["artery"] for r in got["rows"]] == ["lad"]
    s = got["bsa"]
    assert got["rows"][0]["z"] == pytest.approx((math.log(2.4) - 0.7868 - 0.4567 * math.log(s)) / math.sqrt(0.0302))
    assert cardio.coronaries(20, None, "female", {"lad": 2.4}) is None


def test_the_heart_panel_shows_them(clinic):
    from datetime import datetime

    from app.extensions import db
    from app.models import Measurement, Patient, Setting, User, Visit, VitalSigns

    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "cardiology"
        db.session.get(Patient, clinic["ids"]["child"]).gender = "male"
        visit = db.session.get(Visit, clinic["ids"]["visit"])
        db.session.add(VitalSigns(visit_id=visit.id, weight_kg=20, height_cm=115))
        db.session.add(Measurement(patient_id=visit.patient_id, visit_id=visit.id, code="rca_mm",
                                   value_num=4.5, panel="cardiology", recorded_at=datetime.utcnow()))
        db.session.commit()
    page = clinic["sign_in"]("doc").get(f"/visits/{clinic['ids']['visit']}/record").get_data(as_text=True)
    assert "data-coronary-z" in page and 'data-coronary="rca"' in page
    assert "J Korean Med Sci 2024" in page and "DuBois" in page
    assert 'data-coronary-class="' in page and "PMC9441617" in page
    assert 'name="m_lmca_mm"' in page


# ------------------------------------------- the AHA 2017 classification --
# The paper's own Table 5 classes (Medium / Giant), printed beside each child.
PRINTED_CLASS = {1: "giant", 2: "giant", 3: "medium", 4: "medium", 5: "giant", 6: "medium",
                 8: "medium", 9: "giant", 10: "medium", 11: "giant", 12: "giant", 13: "giant",
                 14: "giant", 16: "giant", 17: "giant", 18: "giant"}


@pytest.mark.parametrize("n, bsa, artery, mm, printed", TABLE_5)
def test_the_papers_own_classes(n, bsa, artery, mm, printed):
    """The Korean paper classified its 16 children by the AHA 2017 statement
    with its own model; the program's class from the printed Z and diameter
    agrees with every one."""
    from app.utils import cardio

    assert cardio.aneurysm_class(printed, mm) == PRINTED_CLASS[n], n


def test_the_thresholds_as_transcribed():
    """AHA 2017 as Kim 2022 (Clin Exp Pediatr, PMC9441617) Table 1 prints
    it: < 2 none, 2 to < 2.5 dilation, 2.5 to < 5 small, 5 to < 10 and
    < 8 mm medium, ≥ 10 or ≥ 8 mm large/giant."""
    from app.utils import cardio

    assert [cardio.aneurysm_class(z, 3) for z in (1.99, 2, 2.49, 2.5, 4.99, 5, 9.99, 10)] == [
        "none", "dilation", "dilation", "small", "small", "medium", "medium", "giant"]
    assert cardio.aneurysm_class(3, 8.0) == "giant", "8 mm is large/giant whatever the Z"
    assert cardio.aneurysm_class(None, 7.9) is None


@pytest.mark.parametrize("n, sex, artery, mm", [(7, "male", "rca", 12.5), (15, "female", "lad", 10.0)])
def test_the_two_children_with_no_bsa(n, sex, artery, mm):
    """Table 5's patients 7 and 15 have no BSA («?») and so no Z; the paper
    still classes both Giant, by the diameter alone (≥ 8 mm)."""
    from app.utils import cardio

    assert cardio.aneurysm_class(None, mm) == "giant", n
    got = cardio.coronaries(None, None, sex, {artery: mm})
    assert got["bsa"] is None and got["rows"][0]["z"] is None and got["rows"][0]["class"] == "giant"
    assert cardio.coronaries(None, None, sex, {artery: 7.5}) is None, "under 8 mm: nothing without a Z"
    assert cardio.coronaries(None, None, sex, {artery: mm}, "dallaire_2011") is None, "no AHA class on Dallaire"
