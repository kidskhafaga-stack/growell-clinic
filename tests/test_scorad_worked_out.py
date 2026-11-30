"""SCORAD worked out from its parts — the owner's choice of 30 Nov 2026
(«أداة بتحسب المعادلة»).

SCORAD = A/5 + 7B/2 + C (European Task Force on Atopic Dermatitis, 1993):
extent 0–100, six signs 0–3, itch and sleeplessness 0–10. The worked example
below is done by hand: A 30 → 6; B 2+2+1+1+0+2 = 8 → 28; C 5+3 = 8; total 42.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

SIGNS = ("erythema", "oedema", "oozing", "excoriation", "lichenification", "dryness")


def test_the_formula_and_its_bounds():
    from app.utils import scorad

    assert scorad.SIGNS == SIGNS
    assert scorad.compute(30, [2, 2, 1, 1, 0, 2], 5, 3) == 42.0
    assert scorad.compute(100, [3] * 6, 10, 10) == 103.0, "the published maximum"
    assert scorad.compute(0, [0] * 6, 0, 0) == 0.0
    assert scorad.compute(101, [0] * 6, 0, 0) is None
    assert scorad.compute(10, [4, 0, 0, 0, 0, 0], 0, 0) is None
    assert scorad.compute(10, [0] * 5, 0, 0) is None
    assert scorad.compute(10, [0] * 6, 11, 0) is None
    assert scorad.compute("", [0] * 6, 0, 0) is None
    assert [scorad.band(v) for v in (24.9, 25, 50, 50.1)] == ["mild", "moderate", "moderate", "severe"]


@pytest.fixture()
def chest(clinic):
    from app.extensions import db
    from app.models import Setting, User

    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "pulmonology"
        db.session.commit()
    return clinic


def _form(**over):
    data = {"chief_complaint": "أكزيما", "specialty_panel": "pulmonology", "m_scorad": "",
            "scorad__a": "30", "scorad__itch": "5", "scorad__sleep": "3"}
    data.update({f"scorad__{s}": str(v) for s, v in zip(SIGNS, (2, 2, 1, 1, 0, 2))})
    data.update(over)
    return data


def test_the_visit_saves_the_worked_out_number_and_its_parts(chest):
    from app.models import Measurement

    url = f"/visits/{chest['ids']['visit']}/record"
    doc = chest["sign_in"]("doc")
    page = doc.get(url).get_data(as_text=True)
    assert 'data-scorad-calc="scorad"' in page and "Dermatology 1993" in page
    doc.post(url, data=_form(m_scorad="99"))     # what the page sent is not what is kept
    with chest["app"].app_context():
        rows = {m.code: m for m in Measurement.query.filter_by(visit_id=chest["ids"]["visit"])}
        assert rows["scorad"].value_num == 42.0 and rows["scorad"].panel == "pulmonology"
        assert rows["scorad_parts"].value_text == "30|2,2,1,1,0,2|5|3"
    page = doc.get(url).get_data(as_text=True)
    assert 'data-scorad-result="42.0"' in page and "متوسط" in page


def test_half_a_calculation_is_not_a_score(chest):
    from app.models import Measurement

    url = f"/visits/{chest['ids']['visit']}/record"
    chest["sign_in"]("doc").post(url, data=_form(scorad__dryness="", m_scorad="20"))
    with chest["app"].app_context():
        rows = {m.code: m for m in Measurement.query.filter_by(visit_id=chest["ids"]["visit"])}
        assert rows["scorad"].value_num == 20, "the doctor's own number stays"
        assert "scorad_parts" not in rows


def test_no_panel_no_calculator(clinic):
    page = clinic["sign_in"]("doc").get(f"/visits/{clinic['ids']['visit']}/record").get_data(as_text=True)
    assert "data-scorad-calc" not in page
