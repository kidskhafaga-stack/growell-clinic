"""Lactose and gluten in the drug guide, and the digestive panel's alert that
reads them — the owner's decision of 2 Dec 2026 (SPECIALTY_REVIEW_PLAN).

* empty is «not known / not reviewed» — never «free»;
* free (maker's data), in an inactive ingredient, or the active substance;
* any of those three only with the source it was read from;
* the alert: the latest prescription has a product marked as containing
  gluten for a child with coeliac disease on file, or lactose for a child
  with lactose intolerance on file;
* «فصل التنبيهين» (9 Dec): cow's milk protein allergy only on a product
  marked as containing milk protein — never merely for lactose; congenital
  lactase deficiency its own severe line.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401


def _prescribe(c, gluten=None, lactose=None, condition=None, source="نشرة ٢٠٢٥", milk_protein=None,
               lactose_source=None, maker_verified=None):
    from app.models import Drug, Patient, Visit, VisitMedication
    from app.utils.clock import local_today

    with c["app"].app_context():
        db = c["db"]
        d = Drug(trade_name="Tabletta", form="tablet", gluten=gluten, lactose=lactose,
                 milk_protein=milk_protein, lactose_source=lactose_source, maker_verified=maker_verified,
                 excipient_source=source if (gluten or lactose or milk_protein) else None)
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


def test_lactose_for_a_child_with_lactose_intolerance(specialty):
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient", condition="عدم تحمل اللاكتوز",
               lactose_source="bovine", maker_verified="yes")
    assert "gluten_rx" in _fired(specialty, ["gastroenterology"])
    with specialty["app"].app_context():
        hit = excipients.lines(specialty["ids"]["child"])["hits"][0]
    assert (hit["kind"], hit["where"], hit["condition"], hit["severe"]) == \
        ("lactose", "excipient", "lactose_intolerance", False)
    assert (hit["source"], hit["lactose_source"], hit["maker_verified"]) == ("نشرة ٢٠٢٥", "bovine", "yes")


# ----------------------------------------- «فصل التنبيهين» (9 Dec 2026) ----
@pytest.mark.parametrize("lactose_source", [None, "bovine", "unknown"])
def test_lactose_alone_is_not_a_cmpa_warning(specialty, lactose_source):
    # «ولا نُظهر تحذير CMPA لمجرد وجود اللاكتوز» — no red CMPA line; since
    # 10 Dec the yellow «milk protein not reviewed» line instead.
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient", condition="حساسية بروتين اللبن", lactose_source=lactose_source)
    with specialty["app"].app_context():
        hits = excipients.lines(specialty["ids"]["child"])["hits"]
    assert [h["condition"] for h in hits] == ["cmpa_unreviewed"]
    assert hits[0]["review"] is True and hits[0]["severe"] is False
    assert not any(h["kind"] == "milk_protein" for h in hits)


def test_documented_milk_protein_for_a_child_with_cmpa(specialty):
    from app.utils import excipients

    _prescribe(specialty, milk_protein="excipient", condition="حساسية بروتين اللبن")
    assert "gluten_rx" in _fired(specialty, ["gastroenterology"])
    with specialty["app"].app_context():
        hit = excipients.lines(specialty["ids"]["child"])["hits"][0]
    assert (hit["kind"], hit["condition"], hit["severe"]) == ("milk_protein", "cmpa", False)
    assert hit["lactose_source"] is None


def test_milk_protein_is_not_lactose_intolerance(specialty):
    _prescribe(specialty, milk_protein="excipient", condition="عدم تحمل اللاكتوز")
    assert "gluten_rx" not in _fired(specialty, ["gastroenterology"])


def test_cmpa_by_its_icd_code(specialty):
    from app.models import PatientProblem

    _prescribe(specialty, milk_protein="active")
    with specialty["app"].app_context():
        specialty["db"].session.add(PatientProblem(patient_id=specialty["ids"]["child"], title="Milk allergy",
                                                   icd_code="Z91.011", status="active"))
        specialty["db"].session.commit()
    assert "gluten_rx" in _fired(specialty, ["gastroenterology"])


def test_congenital_lactase_deficiency_is_its_own_severe_line(specialty):
    from app.models import PatientProblem
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient")
    with specialty["app"].app_context():
        specialty["db"].session.add(PatientProblem(patient_id=specialty["ids"]["child"],
                                                   title="Congenital lactase deficiency",
                                                   icd_code="E73.0", status="active"))
        specialty["db"].session.commit()
        out = excipients.lines(specialty["ids"]["child"])
    assert out["severe"] is True and len(out["hits"]) == 1, "E73.0 is not also read as lactose intolerance"
    assert (out["hits"][0]["condition"], out["hits"][0]["severe"]) == ("congenital_lactase", True)
    with specialty["app"].app_context():
        from app.models import User

        specialty["db"].session.get(User, specialty["ids"]["doctor"]).specialty_panels = "gastroenterology"
        specialty["db"].session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-exc-severe="congenital_lactase"' in page


def test_e73_alone_is_lactose_intolerance(specialty):
    from app.models import PatientProblem
    from app.utils import excipients

    _prescribe(specialty, lactose="active")
    with specialty["app"].app_context():
        specialty["db"].session.add(PatientProblem(patient_id=specialty["ids"]["child"], title="x",
                                                   icd_code="E73.9", status="active"))
        specialty["db"].session.commit()
        hit = excipients.lines(specialty["ids"]["child"])["hits"][0]
    assert (hit["condition"], hit["severe"]) == ("lactose_intolerance", False)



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


def test_the_guide_writes_milk_protein_source_and_maker(specialty):
    from app.models import Drug

    with specialty["app"].app_context():
        d = Drug(trade_name="Pilla", form="tablet")
        specialty["db"].session.add(d)
        specialty["db"].session.commit()
        did = d.id
    boss = specialty["sign_in"]("boss")
    page = boss.get("/prescriptions/drugs?q=Pilla").get_data(as_text=True)
    assert 'name="milk_protein"' in page and 'name="lactose_source"' in page and 'name="maker_verified"' in page
    boss.post(f"/prescriptions/drugs/{did}/edit", data={"trade_name": "Pilla", "milk_protein": "excipient",
                                                        "is_active": "1"})
    with specialty["app"].app_context():
        assert specialty["db"].session.get(Drug, did).milk_protein is None, "no source, nothing written"
    boss.post(f"/prescriptions/drugs/{did}/edit", data={"trade_name": "Pilla", "lactose": "excipient",
                                                        "milk_protein": "free", "lactose_source": "non_bovine",
                                                        "maker_verified": "yes", "excipient_source": "SmPC 2025",
                                                        "is_active": "1"})
    with specialty["app"].app_context():
        d = specialty["db"].session.get(Drug, did)
        assert (d.lactose, d.milk_protein, d.lactose_source, d.maker_verified) == \
            ("excipient", "free", "non_bovine", "yes")
    page = boss.get("/prescriptions/drugs?q=Pilla").get_data(as_text=True)
    assert 'data-exc="milk_protein:free"' in page and 'data-lactose-source="non_bovine"' in page
    assert 'data-maker-verified="yes"' in page


# ------------------------------- severe CMPA: review the lactose source ----
def _severity(c, value):
    from datetime import datetime

    from app.models import Measurement

    with c["app"].app_context():
        c["db"].session.add(Measurement(patient_id=c["ids"]["child"], code="cmpa_severity", value_text=value,
                                        recorded_at=datetime.utcnow()))
        c["db"].session.commit()


@pytest.mark.parametrize("lactose_source, fires", [(None, True), ("bovine", True), ("unknown", True),
                                                   ("non_bovine", False)])
def test_severe_cmpa_reviews_the_lactose_source(specialty, lactose_source, fires):
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient", condition="حساسية بروتين اللبن", lactose_source=lactose_source)
    _severity(specialty, "شديدة")
    assert ("gluten_rx" in _fired(specialty, ["gastroenterology"])) is fires
    if fires:
        with specialty["app"].app_context():
            hit = excipients.lines(specialty["ids"]["child"])["hits"][0]
        assert (hit["condition"], hit["review"], hit["severe"]) == ("cmpa_severe", True, False)
        assert hit["lactose_source"] == (lactose_source or "unknown")


def test_mild_cmpa_gets_only_the_yellow_line_for_lactose(specialty):
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient", condition="حساسية بروتين اللبن")
    _severity(specialty, "متوسطة")
    with specialty["app"].app_context():
        hits = excipients.lines(specialty["ids"]["child"])["hits"]
    assert [h["condition"] for h in hits] == ["cmpa_unreviewed"], "no severe review line for a mild allergy"



# --------------------- the yellow line and the review list (10 Dec 2026) ----
# The owner: «اعمل السطر الأصفر وقايمة المراجعة». A busy clinic will not go
# back through the guide, so an empty milk protein mark on a lactose product
# for a CMPA child must not stay silent — and a short list says which
# products somebody should read once.
@pytest.mark.parametrize("milk_protein, lactose_source, yellow", [
    (None, None, True), (None, "bovine", True), (None, "non_bovine", False),
    ("free", None, False)])
def test_the_yellow_line_until_milk_protein_is_reviewed(specialty, milk_protein, lactose_source, yellow):
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient", milk_protein=milk_protein, lactose_source=lactose_source,
               condition="حساسية بروتين اللبن")
    assert ("gluten_rx" in _fired(specialty, ["gastroenterology"])) is yellow
    if yellow:
        with specialty["app"].app_context():
            hit = excipients.lines(specialty["ids"]["child"])["hits"][0]
        assert (hit["condition"], hit["review"]) == ("cmpa_unreviewed", True)


def test_marked_milk_protein_turns_into_the_cmpa_warning(specialty):
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient", milk_protein="excipient", condition="حساسية بروتين اللبن")
    with specialty["app"].app_context():
        hits = excipients.lines(specialty["ids"]["child"])["hits"]
    assert [h["condition"] for h in hits] == ["cmpa"], "the red line replaces the yellow one"


def test_no_yellow_line_without_lactose_or_without_cmpa(specialty):
    from app.utils import excipients

    _prescribe(specialty, condition="حساسية بروتين اللبن")  # lactose not known
    with specialty["app"].app_context():
        assert excipients.lines(specialty["ids"]["child"]) is None
    _prescribe(specialty, lactose="excipient", condition="عدم تحمل اللاكتوز")
    with specialty["app"].app_context():
        hits = excipients.lines(specialty["ids"]["child"])["hits"]
    assert all(h["condition"] != "cmpa_unreviewed" for h in hits)


def test_severe_cmpa_is_not_also_yellow(specialty):
    from app.utils import excipients

    _prescribe(specialty, lactose="excipient", condition="حساسية بروتين اللبن")
    _severity(specialty, "شديدة")
    with specialty["app"].app_context():
        hits = excipients.lines(specialty["ids"]["child"])["hits"]
    assert [h["condition"] for h in hits] == ["cmpa_severe"]


def test_the_yellow_line_on_the_visit(specialty):
    from app.models import User

    _prescribe(specialty, lactose="excipient", condition="حساسية بروتين اللبن")
    with specialty["app"].app_context():
        specialty["db"].session.get(User, specialty["ids"]["doctor"]).specialty_panels = "gastroenterology"
        specialty["db"].session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-exc-review="cmpa_unreviewed"' in page
    assert "فيه لاكتوز، وبروتين اللبن ما اتراجعش" in page


def _drug_for(c, name, patient_id, lactose=None, milk_protein=None):
    from app.models import Drug, Visit, VisitMedication
    from app.utils.clock import local_today

    with c["app"].app_context():
        db = c["db"]
        d = Drug(trade_name=name, form="syrup", lactose=lactose, milk_protein=milk_protein,
                 excipient_source="نشرة" if (lactose or milk_protein) else None)
        db.session.add(d)
        db.session.flush()
        v = Visit(patient_id=patient_id, doctor_id=c["ids"]["doctor"],
                  visit_date=local_today() - timedelta(days=1), status="completed")
        db.session.add(v)
        db.session.flush()
        db.session.add(VisitMedication(visit_id=v.id, patient_id=patient_id, drug_id=d.id, name=name))
        db.session.commit()
        return d.id


def test_the_review_list_has_only_what_needs_reading(specialty):
    from app.models import Patient
    from app.utils import excipients

    child, other = specialty["ids"]["child"], specialty["ids"]["other_child"]
    with specialty["app"].app_context():
        specialty["db"].session.get(Patient, child).chronic_diseases = "حساسية بروتين اللبن"
        specialty["db"].session.commit()
    plain = _drug_for(specialty, "Plainol", child)
    lact = _drug_for(specialty, "Lactabs", child, lactose="excipient")
    _drug_for(specialty, "Marked", child, lactose="excipient", milk_protein="free")
    _drug_for(specialty, "OtherChild", other, lactose="excipient")
    with specialty["app"].app_context():
        rows = excipients.review_list()
        got = [(r["drug"].id, r["children"], r["lactose"]) for r in rows]
    assert got == [(lact, 1, "excipient"), (plain, 1, None)], \
        "lactose first; a marked product and one given only to a child without CMPA are left out"


def test_the_review_list_reads_a_resolved_problem_as_gone(specialty):
    from app.models import PatientProblem
    from app.utils import excipients

    with specialty["app"].app_context():
        specialty["db"].session.add(PatientProblem(patient_id=specialty["ids"]["child"], title="CMPA",
                                                   icd_code="Z91.011", status="resolved"))
        specialty["db"].session.commit()
    _drug_for(specialty, "Lactabs", specialty["ids"]["child"], lactose="excipient")
    with specialty["app"].app_context():
        assert excipients.review_list() == []


def test_the_review_screen_and_its_door(specialty):
    from app.models import PatientProblem

    with specialty["app"].app_context():
        specialty["db"].session.add(PatientProblem(patient_id=specialty["ids"]["child"], title="Milk allergy",
                                                   icd_code="Z91.011", status="active"))
        specialty["db"].session.commit()
    drug_id = _drug_for(specialty, "Lactabs", specialty["ids"]["child"], lactose="excipient")
    boss = specialty["sign_in"]("boss")
    guide = boss.get("/prescriptions/drugs").get_data(as_text=True)
    assert "data-to-milk-review" in guide and "/prescriptions/drugs/milk-protein-review" in guide
    page = boss.get("/prescriptions/drugs/milk-protein-review").get_data(as_text=True)
    assert f'data-review-drug="{drug_id}"' in page and "Lactabs" in page
    assert "q=Lactabs" in page, "the row opens the product in the guide to mark it"


def test_the_review_screen_when_nothing_is_left(specialty):
    page = specialty["sign_in"]("boss").get("/prescriptions/drugs/milk-protein-review").get_data(as_text=True)
    assert "data-no-milk-review" in page


def test_the_review_screen_is_the_managers(specialty):
    resp = specialty["sign_in"]("desk").get("/prescriptions/drugs/milk-protein-review")
    assert resp.status_code in (302, 403)
