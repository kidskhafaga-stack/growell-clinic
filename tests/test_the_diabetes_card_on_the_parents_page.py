"""«🩸 متابعة السكر» on the family's page — PARENTS_ONLINE_PLAN.md أ-١٢
(«وبعد القلب، السكر والغدد»).

Held here:

* off after an update; only a doctor who works the endocrinology panel turns
  it on — not the heart doctor, not the administrator (who can turn it off);
* only a child with «السكر النوع الأول» or «النوع الثاني» on the problem list,
  active, under the title the panel's chip writes; a resolved one, a thyroid
  problem, or the panels part off shows nothing;
* the latest HbA1c from the catalogue test, resulted, with its unit and day;
  an order still waiting is not a result;
* the warning signs: the draft (every line with its CDC page) reaches no
  family until the endocrinology doctor approves a version;
* the card's door: a doctor of the panel or the administrator; others 403;
  the link sits beside the panel on the visit screen and in the settings.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401

URL = "/panels/parents-card/diabetes"


@pytest.fixture()
def endo(specialty):  # noqa: F811
    from app.extensions import db
    from app.models import User

    with specialty["app"].app_context():
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "endocrinology"
        db.session.commit()
    return specialty


def _problem(c, title, status="active", child="child"):
    from app.models import PatientProblem
    with c["app"].app_context():
        c["db"].session.add(PatientProblem(patient_id=c["ids"][child], title=title, status=status))
        c["db"].session.commit()


def _hba1c(c, value, days_ago=0, status="resulted", unit="%"):
    from app.models import Investigation, Visit, VisitInvestigation
    with c["app"].app_context():
        test = Investigation.query.filter_by(code="hba1c").first()
        visit = Visit.query.filter_by(patient_id=c["ids"]["child"]).first()
        c["db"].session.add(VisitInvestigation(
            visit_id=visit.id, patient_id=c["ids"]["child"], kind="lab", name=test.name_ar,
            investigation_id=test.id, status=status,
            result_value=value if status == "resulted" else None, result_unit=unit,
            resulted_at=datetime.utcnow() - timedelta(days=days_ago) if status == "resulted" else None))
        c["db"].session.commit()


def _sections(c, child="child"):
    from app.models import Patient
    from app.utils import parents_pages as pp
    with c["app"].app_context():
        body = pp.payload(c["db"].session.get(Patient, c["ids"][child]))
        return [s for s in body["sections"] if "السكر" in s["title"] or "الطوارئ" in s["title"]]


def _on(c, who="doc"):
    return c["sign_in"](who).post(URL, data={"action": "on"})


# ------------------------------------------------------------ the switch
def test_off_after_an_update_and_only_the_endocrinology_doctor_turns_it_on(endo):
    _problem(endo, "السكر النوع الأول")
    assert _sections(endo) == []
    boss = endo["sign_in"]("boss")
    page = boss.get(URL).get_data(as_text=True)
    assert "data-parents-card-switch" in page and "data-parents-card-on" in page
    # The heart's home check is not this card's; its own ask is the glucose
    # device's report (أ-١٦, tests/test_the_sugar_report_from_home.py).
    assert 'data-read-kind="sx"' not in page and 'data-read-kind="sp"' not in page
    assert "data-to-cardio-followup" not in page
    assert "data-card-condition=\"t1d\"" in page and "data-card-condition=\"t2d\"" in page
    assert boss.post(URL, data={"action": "on"}).status_code == 403
    assert endo["sign_in"]("desk").get(URL).status_code in (302, 403)
    _on(endo)
    got = _sections(endo)
    assert [s["title"] for s in got] == ["🩸 متابعة السكر"]
    assert got[0]["rows"][0] == ["الحالة", "السكر النوع الأول"]
    assert boss.post(URL, data={"action": "off"}).status_code == 302
    assert _sections(endo) == []


def test_the_heart_doctor_is_not_the_diabetes_doctor(endo):
    from app.models import User
    with endo["app"].app_context():
        endo["db"].session.get(User, endo["ids"]["doctor"]).specialty_panels = "cardiology"
        endo["db"].session.commit()
    assert endo["sign_in"]("doc").get(URL).status_code == 403
    assert endo["sign_in"]("doc").get("/panels/parents-card/cardiology").status_code == 200


# ------------------------------------------------------------ who gets it
def test_only_a_child_with_diabetes_on_the_problem_list(endo):
    _on(endo)
    _problem(endo, "قصور الغدة الدرقية")
    assert _sections(endo) == []
    _problem(endo, "السكر النوع الثاني", status="resolved")
    assert _sections(endo) == []
    _problem(endo, "السكر النوع الثاني")
    assert _sections(endo)[0]["rows"][0] == ["الحالة", "السكر النوع الثاني"]
    assert _sections(endo, child="other_child") == []


def test_nothing_with_the_panels_part_off(endo):
    from app.models import Setting
    _on(endo)
    _problem(endo, "السكر النوع الأول")
    assert _sections(endo)
    with endo["app"].app_context():
        Setting.set("mod_enabled:panels", "")
        endo["db"].session.commit()
    assert _sections(endo) == []
    assert endo["sign_in"]("boss").get(URL).status_code == 404


# ------------------------------------------------------------ the HbA1c
def test_the_latest_resulted_hba1c_with_its_day(endo):
    _on(endo)
    _problem(endo, "السكر النوع الأول")
    assert len(_sections(endo)[0]["rows"]) == 1
    _hba1c(endo, 8.4, days_ago=100)
    _hba1c(endo, 7.2, days_ago=5)
    _hba1c(endo, None, status="requested")
    row = _sections(endo)[0]["rows"][1]
    assert row[0] == "آخر HbA1c" and row[1].startswith("\u20667.2 %\u2069")
    day = (datetime.utcnow() - timedelta(days=5)).date().isoformat()
    assert day in row[1]


# ------------------------------------------------------------ the warning signs
def test_the_draft_reaches_no_family_until_the_doctor_approves(endo):
    from app.models import ParentCardText
    from app.utils import parents_cards as pc
    _on(endo)
    _problem(endo, "السكر النوع الأول")
    with endo["app"].app_context():
        draft = pc.working_lines("diabetes")
        assert draft and all(ln["url"].startswith("https://www.cdc.gov/diabetes/") for ln in draft)
        assert not any(ch.isdigit() for ln in draft for ch in ln["ar"] + ln["en"])
    assert len(_sections(endo)) == 1
    form = {"action": "draft", "n": "1", "ar_0": "ترجيع مستمر", "en_0": "Vomiting that goes on",
            "source_0": "CDC — Diabetic Ketoacidosis",
            "url_0": "https://www.cdc.gov/diabetes/about/diabetic-ketoacidosis.html"}
    doc = endo["sign_in"]("doc")
    assert doc.post(URL, data=form).status_code == 302
    assert len(_sections(endo)) == 1
    with endo["app"].app_context():
        row = ParentCardText.query.filter_by(card="diabetes").one()
    assert endo["sign_in"]("boss").post(URL, data={"action": "approve", "id": row.id,
                                                   "checked": "1"}).status_code == 403
    assert doc.post(URL, data={"action": "approve", "id": row.id, "checked": "1"}).status_code == 302
    warn = _sections(endo)[1]
    assert warn["rows"] == [["ترجيع مستمر"]] and "الطوارئ" in warn["title"]
    assert warn["note"].startswith("اعتمدها")


# ------------------------------------------------------------ the doors
def test_the_doors_beside_the_panel_and_in_the_settings(endo):
    from app.models import Visit
    with endo["app"].app_context():
        visit = Visit.query.filter_by(patient_id=endo["ids"]["child"]).first().id
    page = endo["sign_in"]("doc").get(f"/visits/{visit}/record").get_data(as_text=True)
    assert 'data-to-parents-card="diabetes"' in page
    admin = endo["sign_in"]("boss").get("/settings/parents-online").get_data(as_text=True)
    assert 'data-parents-cards-door="diabetes"' in admin
