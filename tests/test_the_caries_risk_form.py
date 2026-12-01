"""تقييم خطر التسوّس بنموذج AAPD — نموذج صاحب العيادة (١ ديسمبر ٢٠٢٦).

The two tables are checked against the PDF the owner sent (The Reference
Manual of Pediatric Dentistry 2026:349-355): every factor, its group and its
column, typed here from the printed page — not read back from our JSON.

The form gives no formula: the doctor ticks, the program counts the «Yes»
in each column, and the level is the doctor's choice.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

# (group, column) per factor, in the printed order — Table 1 then Table 2.
TABLE_1 = [("social", "high")] * 4 + [("social", "moderate")] * 2 + [("clinical", "high")] * 2 \
    + [("protective", "low")] * 4 + [("disease", "high")] * 3
TABLE_2 = [("social", "high")] * 2 + [("social", "moderate")] * 3 + [("clinical", "high")] * 3 \
    + [("clinical", "moderate")] * 2 + [("protective", "low")] * 4 + [("disease", "high")] * 4


def test_the_two_tables_as_printed():
    from app.utils import caries_risk

    forms = caries_risk.catalogue()["forms"]
    assert [(i["group"], i["column"]) for i in forms["0-5"]["items"]] == TABLE_1
    assert [(i["group"], i["column"]) for i in forms["6+"]["items"]] == TABLE_2
    assert forms["0-5"]["items"][0]["en"] == "Mother/primary caregiver has active dental caries"
    assert forms["6+"]["items"][8]["en"] == "Patient wears an intraoral appliance"
    assert forms["6+"]["items"][-1]["en"].endswith("in the last 12 months (patient of record)")
    assert "2026:349-355" in caries_risk.catalogue()["source"]
    assert "preponderance of factors" in caries_risk.catalogue()["instructions"]["en"]


def test_which_form_by_age_and_the_count():
    from types import SimpleNamespace

    from app.utils import caries_risk

    on = date(2026, 12, 1)
    assert caries_risk.form_key(SimpleNamespace(date_of_birth=date(2021, 12, 2)), on) == "0-5"
    assert caries_risk.form_key(SimpleNamespace(date_of_birth=date(2020, 12, 1)), on) == "6+"
    assert caries_risk.form_key(SimpleNamespace(date_of_birth=None), on) is None
    assert caries_risk.tally("6+", ["b1", "b9", "b10", "b12", "zz"]) == {"high": 1, "moderate": 2, "low": 1}


@pytest.fixture()
def dental(clinic):
    from app.extensions import db
    from app.models import Patient, Setting, User, Visit

    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "dentistry"
        visit = db.session.get(Visit, clinic["ids"]["visit"])
        db.session.get(Patient, clinic["ids"]["child"]).date_of_birth = visit.visit_date - timedelta(days=3 * 365)
        db.session.commit()
    return clinic


def test_the_form_on_the_visit_and_the_doctors_level(dental):
    from app.models import Measurement

    url = f"/visits/{dental['ids']['visit']}/record"
    doc = dental["sign_in"]("doc")
    page = doc.get(url).get_data(as_text=True)
    assert 'data-cra="0-5"' in page and 'data-cra-item="a15"' in page and 'data-cra-item="b1"' not in page
    assert "California Dental Association" in page
    doc.post(url, data={"chief_complaint": "كشف", "specialty_panel": "dentistry", "cra_shown": "1",
                        "cra_a3": "1", "cra_a7": "1", "cra_a10": "1", "cra_b1": "1", "m_caries_risk": "عالي"})
    with dental["app"].app_context():
        rows = {m.code: m for m in Measurement.query.filter_by(visit_id=dental["ids"]["visit"])}
        assert rows["caries_risk_factors"].value_text == "a3,a7,a10", "another age's factor is not taken"
        assert rows["caries_risk"].value_text == "عالي", "the level is the doctor's"
    page = doc.get(url).get_data(as_text=True)
    at = page.index("data-cra-tally")
    assert ">2</strong>" in page[at:at + 600] and ">1</strong>" in page[at:at + 600]
    doc.post(url, data={"chief_complaint": "كشف", "specialty_panel": "dentistry", "cra_shown": "1"})
    with dental["app"].app_context():
        assert Measurement.query.filter_by(visit_id=dental["ids"]["visit"], code="caries_risk_factors").first() is None


def test_the_program_never_picks_the_level(dental):
    """Every high-risk factor ticked and no level chosen: none is written."""
    from app.models import Measurement

    url = f"/visits/{dental['ids']['visit']}/record"
    data = {"chief_complaint": "كشف", "specialty_panel": "dentistry", "cra_shown": "1"}
    data.update({f"cra_a{n}": "1" for n in (1, 2, 3, 4, 7, 8, 13, 14, 15)})
    dental["sign_in"]("doc").post(url, data=data)
    with dental["app"].app_context():
        assert Measurement.query.filter_by(visit_id=dental["ids"]["visit"], code="caries_risk").first() is None
