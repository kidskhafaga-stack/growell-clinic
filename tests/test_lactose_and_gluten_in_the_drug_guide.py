"""Lactose and gluten in the drug guide, and the digestive panel's alert that
reads them — the owner's decision of 2 Dec 2026 (SPECIALTY_REVIEW_PLAN).

* empty is «not known / not reviewed» — never «free»;
* free (maker's data), in an inactive ingredient, or the active substance;
* any of those three only with the source it was read from;
* the alert: the latest prescription has a product marked as containing
  gluten for a child with coeliac disease on file, or lactose for a child
  with lactose intolerance or cow's milk protein allergy on file.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401


def _prescribe(c, gluten=None, lactose=None, condition=None, source="نشرة ٢٠٢٥"):
    from app.models import Drug, Patient, Visit, VisitMedication
    from app.utils.clock import local_today

    with c["app"].app_context():
        db = c["db"]
        d = Drug(trade_name="Tabletta", form="tablet", gluten=gluten, lactose=lactose,
                 excipient_source=source if (gluten or lactose) else None)
        db.session.add(d)
        db.session.flush()
        if condition:
            db.session.get(Patient, c["ids"]["child"]).chronic_diseases = condition
        v = Visit(patient_id=c["ids"]["child"], doctor_id=c["ids"]["doctor"],
                  visit_date=local_today() - timedelta(days=2), status="completed")
        db.session.add(v)
        db.session.flush()
        db.session.add(VisitMedication(visit_id=v.id, patient_id=v.patient_id, drug_id=d.id, name="Tabletta 10"))
        db.session.commit()
        return d.id


def test_gluten_for_a_child_with_coeliac(specialty):
    _prescribe(specialty, gluten="excipient", condition="حساسية القمح (سيلياك)")
    assert "gluten_rx" in _fired(specialty, ["gastroenterology"])
    assert "gluten_rx" not in _fired(specialty, ["gastroenterology"], patient_id=specialty["ids"]["other_child"])


def test_lactose_for_a_child_with_cmpa(specialty):
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient", condition="حساسية بروتين اللبن")
    assert "gluten_rx" in _fired(specialty, ["gastroenterology"])
    with specialty["app"].app_context():
        hit = excipients.lines(specialty["ids"]["child"])["hits"][0]
    assert hit["kind"] == "lactose" and hit["where"] == "excipient" and hit["source"] == "نشرة ٢٠٢٥"


@pytest.mark.parametrize("gluten", [None, "free"])
def test_not_known_or_free_is_silent(specialty, gluten):
    _prescribe(specialty, gluten=gluten, condition="سيلياك")
    assert "gluten_rx" not in _fired(specialty, ["gastroenterology"]), "empty is not known — never guessed"


def test_not_without_the_condition_on_file(specialty):
    _prescribe(specialty, gluten="active", lactose="active")
    assert "gluten_rx" not in _fired(specialty, ["gastroenterology"])


def test_lactose_is_not_gluten(specialty):
    _prescribe(specialty, lactose="excipient", condition="سيلياك")
    assert "gluten_rx" not in _fired(specialty, ["gastroenterology"]), "a coeliac child, a lactose tablet"


def test_the_problem_list_and_icd_count(specialty):
    from app.models import PatientProblem

    _prescribe(specialty, gluten="excipient")
    with specialty["app"].app_context():
        specialty["db"].session.add(PatientProblem(patient_id=specialty["ids"]["child"], title="Coeliac",
                                                   icd_code="K90.0", status="active"))
        specialty["db"].session.commit()
    assert "gluten_rx" in _fired(specialty, ["gastroenterology"])


# ------------------------------------------------------- the drug guide ----
def test_the_guide_needs_a_source(specialty):
    from app.models import Drug

    with specialty["app"].app_context():
        d = Drug(trade_name="Syrupa", form="syrup")
        specialty["db"].session.add(d)
        specialty["db"].session.commit()
        did = d.id
    boss = specialty["sign_in"]("boss")
    page = boss.get("/prescriptions/drugs?q=Syrupa").get_data(as_text=True)
    assert f'data-excipients="{did}"' in page
    assert "#gc-results:has(details[open]) { overflow: visible !important; }" in page, \
        "an open edit box is not cut off by the card"
    boss.post(f"/prescriptions/drugs/{did}/edit", data={"trade_name": "Syrupa", "lactose": "excipient",
                                                        "is_active": "1"})
    with specialty["app"].app_context():
        assert specialty["db"].session.get(Drug, did).lactose is None, "no source, nothing written"
    boss.post(f"/prescriptions/drugs/{did}/edit", data={"trade_name": "Syrupa", "lactose": "excipient",
                                                        "gluten": "free", "excipient_source": "SmPC 2024",
                                                        "is_active": "1"})
    with specialty["app"].app_context():
        d = specialty["db"].session.get(Drug, did)
        assert (d.lactose, d.gluten, d.excipient_source) == ("excipient", "free", "SmPC 2024")
    page = boss.get("/prescriptions/drugs?q=Syrupa").get_data(as_text=True)
    assert 'data-exc="lactose:excipient"' in page and 'data-exc="gluten:free"' in page
    boss.post(f"/prescriptions/drugs/{did}/edit", data={"trade_name": "Syrupa", "is_active": "1"})
    with specialty["app"].app_context():
        d = specialty["db"].session.get(Drug, did)
        assert (d.lactose, d.gluten, d.excipient_source) == (None, None, None), "back to not known"
