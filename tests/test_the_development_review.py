"""لوح التطور والسلوك والنفسية بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٣٠ نوفمبر ٢٠٢٦).

What he asked for: sleep problems; the medicine's response and side effects;
the early warnings, a lost skill above all — and, importantly, that a
screening tool is told apart from a diagnosis: an M-CHAT or Vanderbilt result
never becomes a diagnosis by itself.

* sleep: the kind of problem, night wakings, a screen before bed and a
  routine; snoring or stopped breathing asks for an assessment;
* the medicine: the response each visit, side effects as chips, and the pulse
  and pressure read from the vitals; the weight alert only for a child on a
  stimulant, and only for a fall after the first prescription of one;
* «تراجع» in any milestone rings «lost a skill» by itself;
* a questionnaire's score fills the panel's box, marked «screening, not a
  diagnosis», and adds no diagnosis and no problem.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _reading, specialty  # noqa: E402,F401
from tests.test_an_assessment_the_specialist_writes import neuro  # noqa: E402,F401


def _field(code):
    from app.utils import panels

    return next(f for f in panels.panel("developmental")["fields"] if f["code"] == code)


def test_the_new_boxes():
    from app.utils import panels

    assert _field("sleep_problem")["options"][3] == "شخير أو توقف تنفس"
    assert _field("sleep_wakings")["type"] == "number"
    assert _field("screen_before_bed")["options"] == ["أه", "لأ"] and _field("sleep_routine")["options"] == ["أه", "لأ"]
    assert _field("med_response")["options"] == ["تحسن واضح", "تحسن جزئي", "مفيش تحسن", "لسه بادئ"]
    assert not panels.carries(_field("med_response")), "decided each visit"
    assert [f["code"] for f in panels.panel("developmental")["fields"] if f.get("group") == "side_effects"] == [
        "se_appetite", "se_insomnia", "se_pain", "se_mood", "se_tics"]
    for code in ("mchat", "vanderbilt_inattentive", "vanderbilt_hyperactive"):
        assert _field(code).get("screening") is True, code
    assert "vanderbilt" not in [f["code"] for f in panels.panel("developmental")["fields"]], "retired"
    assert {"pulse_bpm", "blood_pressure"} <= set(panels.panel("developmental")["reads"])


# --------------------------------------------------- the early warnings ----
def test_a_regressed_milestone_rings_lost_skill_in_both_panels(specialty):
    assert "lost_skill" not in _fired(specialty, ["developmental"])
    _reading(specialty, "language", text="متأخرة")
    assert "lost_skill" not in _fired(specialty, ["developmental"]), "late is not lost"
    _reading(specialty, "language", text="تراجع")
    assert "lost_skill" in _fired(specialty, ["developmental"])
    assert "lost_skill" in _fired(specialty, ["neurology"])
    assert "lost_skill" not in _fired(specialty, ["developmental"], patient_id=specialty["ids"]["other_child"])


def test_snoring_asks_for_an_assessment(specialty):
    _reading(specialty, "sleep_problem", text="صحيان بالليل")
    assert "sleep_breathing" not in _fired(specialty, ["developmental"])
    _reading(specialty, "sleep_problem", text="شخير أو توقف تنفس")
    assert "sleep_breathing" in _fired(specialty, ["developmental"])


def test_the_visit_page_says_which_milestone(specialty):
    from app.extensions import db
    from app.models import Setting, User

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "developmental"
        db.session.commit()
    _reading(specialty, "fine_motor", text="تراجع")
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-answer-of="fine_motor"' in page and "الحركة الدقيقة: تراجع" in page
    assert 'data-screening="mchat"' in page and "فحص أولي مش تشخيص" in page
    assert 'name="m_se_tics"' in page


# ------------------------------------------------- the weight, for real ----
def _weights_and_stimulant(c, stimulant_days_ago=None):
    from app.models import Drug, GenericDrug, GrowthRecord, Visit, VisitMedication
    from app.utils.clock import local_today

    db = c["db"]
    kid = c["ids"]["child"]
    for days, kg in ((200, 22.0), (10, 19.0)):
        db.session.add(GrowthRecord(patient_id=kid, record_date=local_today() - timedelta(days=days), weight_kg=kg))
    if stimulant_days_ago is not None:
        g = GenericDrug(name_ar="ميثيلفينيدات", name_en="Methylphenidate", atc_code="N06BA04", routes="oral")
        db.session.add(g)
        db.session.flush()
        d = Drug(trade_name="Ritalin", generic_id=g.id, form="tablet")
        db.session.add(d)
        db.session.flush()
        v = Visit(patient_id=kid, doctor_id=c["ids"]["doctor"],
                  visit_date=local_today() - timedelta(days=stimulant_days_ago), status="completed")
        db.session.add(v)
        db.session.flush()
        db.session.add(VisitMedication(visit_id=v.id, patient_id=kid, drug_id=d.id, name="Ritalin"))
    db.session.commit()


def _arm_wt(c):
    c["sign_in"]("boss").post("/panels/alerts/set", data={
        "panel_key": "developmental", "alert_code": "wt_drop", "threshold": "0.1", "is_active": "1"})


@pytest.mark.parametrize("stimulant_days_ago, fires", [(None, False), (100, True), (5, False)])
def test_the_weight_alert_only_after_a_stimulant(specialty, stimulant_days_ago, fires):
    from app.models import Patient

    with specialty["app"].app_context():
        child = specialty["db"].session.get(Patient, specialty["ids"]["child"])
        child.date_of_birth = datetime.utcnow().date() - timedelta(days=8 * 365)
        specialty["db"].session.commit()
        _weights_and_stimulant(specialty, stimulant_days_ago)
    _arm_wt(specialty)
    assert ("wt_drop" in _fired(specialty, ["developmental"])) is fires


# ------------------------------------------- a screening, not a diagnosis --
def test_the_questionnaire_fills_the_box_and_diagnoses_nothing():
    """The questionnaire's score is written to the panel box its shape names,
    with who filled it — and nothing else: no diagnosis, no problem."""
    import json

    shapes = json.load(open(os.path.join(os.path.dirname(__file__), "..", "app", "data",
                                         "questionnaires.json"), encoding="utf-8"))["questionnaires"]
    assert shapes["mchat_rf"]["panel"] == {"total": "mchat"}
    for key, who in (("vanderbilt_parent", "الأهل"), ("vanderbilt_teacher", "المدرس")):
        assert shapes[key]["panel"] == {"inattentive": "vanderbilt_inattentive",
                                        "hyperactive": "vanderbilt_hyperactive"}
        assert shapes[key]["panel_also"] == {"vanderbilt_informant": who}


def test_used_scores_reach_the_panel_box(neuro):
    from app.models import Diagnosis, Measurement, PatientProblem
    from tests.test_a_questionnaire_the_family_fills import _last_request, _open, _req
    from tests.test_an_assessment_the_specialist_writes import _start

    _open(neuro, "vanderbilt_parent")
    aid = _start(neuro, kind="adhd")
    psy = neuro["sign_in"]("psy")
    psy.post(f"/assessments/{aid}/questionnaire", data={"key": "vanderbilt_parent", "mode": "tablet",
                                                         "informant": "parent"})
    rid = _last_request(neuro)
    answers = {f"i_{n}": "0" for n in range(1, 48)}
    answers.update({f"i_{n}": "3" for n in range(1, 8)})
    answers.update({f"i_{n}": "2" for n in range(10, 17)})
    answers.update({f"i_{n}": "5" for n in range(48, 56)})
    neuro["app"].test_client().post(f"/assessments/q/{_req(neuro, rid)['token']}", data=answers)
    with neuro["app"].app_context():
        before = (Diagnosis.query.count(), PatientProblem.query.count())
    psy.post(f"/assessments/questionnaire/{rid}/use")
    with neuro["app"].app_context():
        rows = {m.code: m for m in Measurement.query.all()}
        assert rows["vanderbilt_inattentive"].value_num == 7
        assert rows["vanderbilt_hyperactive"].value_num == 7
        assert rows["vanderbilt_informant"].value_text == "الأهل"
        assert rows["vanderbilt_inattentive"].panel == "developmental"
        assert (Diagnosis.query.count(), PatientProblem.query.count()) == before, \
            "a screening score adds no diagnosis and no problem"
