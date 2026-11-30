"""لوح الصدر والحساسية بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٣٠ نوفمبر ٢٠٢٦).

He ticked everything on the list. This file starts with the two alerts that
had been waiting on «cross_check» and now count what the record holds:

* courses of oral corticosteroid — a systemic glucocorticoid (ATC H02AB)
  written by mouth; a cream, an inhaler or an injection is not one, and two
  lines on one day are one course;
* emergency visits for the chest — a diagnosis in ICD-10 chapter J;
* how many is too many, and over how many months, are the clinic's two
  numbers: with one missing, nothing fires.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401


def _arm(specialty, code, count, months):
    return specialty["sign_in"]("boss").post("/panels/alerts/set", data={
        "panel_key": "pulmonology", "alert_code": code, "threshold": str(count),
        "within_days": str(months), "is_active": "1"}, follow_redirects=True)


def _visit(c, days_ago, patient_id=None):
    from app.models import Visit
    from app.utils.clock import local_today

    v = Visit(patient_id=patient_id or c["ids"]["child"], doctor_id=c["ids"]["doctor"],
              visit_date=local_today() - timedelta(days=days_ago), status="completed")
    c["db"].session.add(v)
    c["db"].session.flush()
    return v


def _steroids(c):
    """Prednisolone by mouth (route filled), as syrup (only the form filled),
    as an injection, and a steroid cream — with the reference's ATC codes."""
    from app.models import Drug, GenericDrug

    db = c["db"]
    pred = GenericDrug(name_ar="بريدنيزولون", name_en="Prednisolone", atc_code="H02AB06", routes="oral")
    dexa = GenericDrug(name_ar="ديكساميثازون", name_en="Dexamethasone", atc_code="H02AB02",
                       routes="oral, IM, IV")
    mometasone = GenericDrug(name_ar="موميتازون", name_en="Mometasone", atc_code="D07AC13", routes="topical")
    db.session.add_all([pred, dexa, mometasone])
    db.session.flush()
    rows = {"tablets": Drug(trade_name="Hostacortin", generic_id=pred.id, route="oral", form="tablet"),
            "syrup": Drug(trade_name="Solupred", generic_id=dexa.id, form="syrup"),
            "ampoule": Drug(trade_name="Fortecortin", generic_id=dexa.id, route="injection"),
            "cream": Drug(trade_name="Elocon", generic_id=mometasone.id, route="topical", form="cream")}
    db.session.add_all(rows.values())
    db.session.flush()
    return {k: v.id for k, v in rows.items()}


def _write(c, visit, drug_id, name):
    from app.models import VisitMedication

    c["db"].session.add(VisitMedication(visit_id=visit.id, patient_id=visit.patient_id,
                                        drug_id=drug_id, name=name))


# ------------------------------------------------------ cortisone by mouth --
def test_courses_by_mouth_are_counted_and_nothing_else(specialty):
    from app.utils import record_counts

    with specialty["app"].app_context():
        d = _steroids(specialty)
        first = _visit(specialty, 200)
        _write(specialty, first, d["tablets"], "Hostacortin")
        _write(specialty, first, d["syrup"], "Solupred")      # same day: one course
        _write(specialty, _visit(specialty, 90), d["syrup"], "Solupred")
        _write(specialty, _visit(specialty, 60), d["ampoule"], "Fortecortin")
        _write(specialty, _visit(specialty, 30), d["cream"], "Elocon")
        _write(specialty, _visit(specialty, 500), d["tablets"], "Hostacortin")  # long ago
        specialty["db"].session.commit()
        got = record_counts.oral_steroid_courses(specialty["ids"]["child"], 12)
        assert [name for _, name in got] == ["Hostacortin", "Solupred"]
        assert record_counts.oral_steroid_courses(specialty["ids"]["other_child"], 12) == []


def test_the_alert_needs_both_of_the_clinics_numbers(specialty):
    with specialty["app"].app_context():
        d = _steroids(specialty)
        for days in (300, 150, 20):
            _write(specialty, _visit(specialty, days), d["tablets"], "Hostacortin")
        specialty["db"].session.commit()
    assert "systemic_steroids" not in _fired(specialty, ["pulmonology"]), "nothing set: nothing fires"
    specialty["sign_in"]("boss").post("/panels/alerts/set", data={
        "panel_key": "pulmonology", "alert_code": "systemic_steroids", "threshold": "2", "is_active": "1"})
    assert "systemic_steroids" not in _fired(specialty, ["pulmonology"]), "a count without months is half a rule"
    _arm(specialty, "systemic_steroids", 2, 12)
    assert "systemic_steroids" in _fired(specialty, ["pulmonology"])
    _arm(specialty, "systemic_steroids", 2, 6)
    assert "systemic_steroids" not in _fired(specialty, ["pulmonology"]), "two in six months is not more than two"
    _arm(specialty, "systemic_steroids", 3, 12)
    assert "systemic_steroids" not in _fired(specialty, ["pulmonology"])


def test_the_settings_screen_asks_for_months(specialty):
    page = specialty["sign_in"]("boss").get("/panels/alerts").get_data(as_text=True)
    at = page.index('data-alert="systemic_steroids"')
    block = page[at:page.index("</form>", at)]
    assert "data-within-days" in block and "في آخر كام شهر" in block


# --------------------------------------------------- the emergency, chest --
def _er(c, days_ago, code, patient_id=None):
    from app.models import Diagnosis, EmergencyVisit

    v = _visit(c, days_ago, patient_id)
    if code:
        c["db"].session.add(Diagnosis(visit_id=v.id, code=code, title="تشخيص"))
    c["db"].session.add(EmergencyVisit(patient_id=v.patient_id, visit_id=v.id,
                                       arrived_at=datetime.utcnow() - timedelta(days=days_ago)))


def test_only_a_respiratory_diagnosis_counts(specialty):
    from app.utils import record_counts

    with specialty["app"].app_context():
        _er(specialty, 20, "J45.901")
        _er(specialty, 40, "S52.5")     # a broken arm
        _er(specialty, 50, None)        # nobody wrote why
        _er(specialty, 200, "J21.9")
        specialty["db"].session.commit()
        got = record_counts.chest_emergencies(specialty["ids"]["child"], 3)
        assert [code for _, code in got] == ["J45.901"]
        assert len(record_counts.chest_emergencies(specialty["ids"]["child"], 12)) == 2


def test_the_emergency_alert_and_the_visit_page(specialty):
    from app.extensions import db
    from app.models import User

    with specialty["app"].app_context():
        _er(specialty, 20, "J45.901")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "pulmonology"
        db.session.commit()
    _arm(specialty, "er", 0, 3)
    assert "er" in _fired(specialty, ["pulmonology"])
    assert "er" not in _fired(specialty, ["pulmonology"], patient_id=specialty["ids"]["other_child"])
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-counted="1"' in page and "J45.901" in page and "1 مرة في آخر 3 شهر" in page


# ------------------------------------------------------- PEF of the best --
def test_pef_as_a_share_of_the_childs_own_best(specialty):
    from app.extensions import db
    from app.models import Measurement, User, Visit
    from app.utils import peak_flow

    assert peak_flow.percent_of_best(220, 260) == 85
    assert peak_flow.percent_of_best(220, None) is None and peak_flow.percent_of_best(0, 260) is None
    with specialty["app"].app_context():
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "pulmonology"
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        earlier = _visit(specialty, 60)
        db.session.add(Measurement(patient_id=visit.patient_id, visit_id=earlier.id, code="pef_best",
                                   value_num=260, panel="pulmonology"))
        db.session.add(Measurement(patient_id=visit.patient_id, visit_id=earlier.id, code="pef",
                                   value_num=250, panel="pulmonology"))
        db.session.commit()
        assert peak_flow.read(visit) is None, "last month's PEF is not today's"
        db.session.add(Measurement(patient_id=visit.patient_id, visit_id=visit.id, code="pef",
                                   value_num=220, panel="pulmonology"))
        db.session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-pef-percent="85"' in page and 'data-field="pef_best"' in page


# --------------------------------------------- the control score, once --
def _licence(specialty, key, n_items, n_options):
    form = {"tool": key, "holder": "صاحب الترخيص", "ref": "LIC-1"}
    for i in range(n_items):
        form[f"q_{i}_ar"] = f"سؤال {i + 1}"
        for k in range(n_options[i]):
            form[f"o_{i}_{k}_ar"] = f"إجابة {k}"
    specialty["sign_in"]("boss").post("/visits/scores/licensed", data=form)


def test_the_act_total_fills_the_control_score(specialty):
    from app.extensions import db
    from app.models import Measurement, User

    with specialty["app"].app_context():
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "pulmonology"
        db.session.commit()
    _licence(specialty, "act", 5, [5] * 5)
    url = f"/visits/{specialty['ids']['visit']}/record"
    # Every answer the fourth option (4 points each) = 20.
    specialty["sign_in"]("doc").post(url, data={
        "chief_complaint": "متابعة ربو", "specialty_panel": "pulmonology", "m_act_score": "",
        **{f"sc_act_q{i}": "3" for i in range(1, 6)}})
    with specialty["app"].app_context():
        rows = {m.code: m for m in Measurement.query.filter_by(visit_id=specialty["ids"]["visit"])}
        assert rows["score_act"].value_num == 20
        assert rows["act_score"].value_num == 20 and rows["act_score"].panel == "pulmonology"
        assert rows["act_tool"].value_text == "ACT"


# --------------------------------------------------------- GINA, licensed --
def test_gina_has_its_shape_and_waits_for_the_wording(specialty):
    from app.extensions import db
    from app.models import User
    from app.utils import visit_scores

    gina = next(t for t in visit_scores.catalogue_tools() if t["key"] == "gina")
    assert gina["licensed"] and len(gina["items"]) == 4
    assert all(set(o) == {"points"} for it in gina["items"] for o in it["options"])
    assert [visit_scores.band(gina, n)["en"] for n in (0, 1, 2, 3, 4)] == [
        "Well controlled", "Partly controlled", "Partly controlled", "Uncontrolled", "Uncontrolled"]
    with specialty["app"].app_context():
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "pulmonology"
        db.session.commit()
        assert "gina" not in {t["key"] for t in visit_scores.tools_for(["pulmonology"])}
    _licence(specialty, "gina", 4, [2] * 4)
    with specialty["app"].app_context():
        assert "gina" in {t["key"] for t in visit_scores.tools_for(["pulmonology"])}
        assert "gina" not in {t["key"] for t in visit_scores.tools_for(["cardiology"])}
