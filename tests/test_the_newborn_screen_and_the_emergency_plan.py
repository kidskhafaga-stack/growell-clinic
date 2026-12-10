"""الوراثة والأيض — the genetics and metabolic review, 10 Dec 2026
(SPECIALTY_REVIEW_PLAN.md, «الوراثة والأيض»).

The owner's decisions:

* **One newborn-screen record, shown in two panels** — in full by genetics,
  as a summary with a door by the newborn panel.
* **Seven states**, and «unknown» is never «not done». Each state its own
  alert; «declined» raises none; no record at all reads as «unknown».
* **The emergency plan is a file plus its facts**, and the program never
  writes one from the diagnosis's name. «No plan» fires only for a child the
  file says is metabolic.
"""
import io
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import (  # noqa: E402,F401
    _fired, _reading, specialty)

GEN, NEO = "genetics", "neonatology"
SCREEN_CODES = {"newborn_screen_missing", "newborn_screen_unknown", "newborn_screen_pending",
                "newborn_screen_abnormal", "newborn_screen_repeat"}


def _today():
    from app.utils.clock import local_today

    return local_today()


def _screen(specialty, status, **extra):
    data = {"what": "screen", "status": status}
    data.update({k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in extra.items()})
    return specialty["sign_in"]("doc").post(
        f"/patients/{specialty['ids']['child']}/metabolic", data=data, follow_redirects=True)


def _problem(specialty, title, icd=None):
    from app.models import PatientProblem

    with specialty["app"].app_context():
        specialty["db"].session.add(PatientProblem(
            patient_id=specialty["ids"]["child"], title=title, icd_code=icd,
            noted_date=_today()))
        specialty["db"].session.commit()


# ------------------------------------------------------- the seven states ----
def test_no_record_reads_as_unknown_not_as_not_done(specialty):
    fired = _fired(specialty, [GEN])
    assert "newborn_screen_unknown" in fired
    assert "newborn_screen_missing" not in fired


@pytest.mark.parametrize("status,code", [
    ("not_done", "newborn_screen_missing"),
    ("unknown", "newborn_screen_unknown"),
    ("abnormal", "newborn_screen_abnormal"),
    ("repeat", "newborn_screen_repeat"),
])
def test_each_state_has_its_own_alert_and_only_that_one(specialty, status, code):
    extra = {}
    if status == "abnormal":
        extra = {"sample_date": _today() - timedelta(days=10),
                 "result_date": _today() - timedelta(days=3), "findings": "TSH عالي"}
    _screen(specialty, status, **extra)
    assert _fired(specialty, [GEN]) & SCREEN_CODES == {code}


def test_pending_follows_the_result_and_does_not_say_not_done(specialty):
    _screen(specialty, "pending", sample_date=_today() - timedelta(days=5))
    fired = _fired(specialty, [GEN])
    assert "newborn_screen_pending" in fired
    assert "newborn_screen_missing" not in fired and "newborn_screen_unknown" not in fired


@pytest.mark.parametrize("status", ["normal", "declined"])
def test_normal_and_declined_raise_nothing(specialty, status):
    extra = {"result_date": _today() - timedelta(days=2)} if status == "normal" else {}
    _screen(specialty, status, **extra)
    assert not (_fired(specialty, [GEN]) & SCREEN_CODES)


def test_one_record_answers_both_panels(specialty):
    _screen(specialty, "not_done")
    assert "newborn_screen_missing" in _fired(specialty, [NEO])
    assert "newborn_screen_missing" in _fired(specialty, [GEN])
    # Open together, it is said once.
    from app.utils import panel_alerts

    with specialty["app"].app_context():
        codes = [a["code"] for a in panel_alerts.evaluate(specialty["ids"]["child"], [GEN, NEO])]
    assert codes.count("newborn_screen_missing") == 1


# ----------------------------------------------------- what is refused ----
def test_an_abnormal_result_needs_its_findings_and_date(specialty):
    from app.models import NewbornScreen

    page = _screen(specialty, "abnormal", sample_date=_today() - timedelta(days=4)).get_data(as_text=True)
    assert "اكتب تاريخ ظهورها" in page
    page = _screen(specialty, "abnormal", sample_date=_today() - timedelta(days=4),
                   result_date=_today()).get_data(as_text=True)
    assert "اكتب النتائج غير الطبيعية" in page
    with specialty["app"].app_context():
        assert NewbornScreen.query.count() == 0


def test_dates_in_the_future_or_backwards_are_refused(specialty):
    page = _screen(specialty, "pending", sample_date=_today() + timedelta(days=1)).get_data(as_text=True)
    assert "التاريخ في المستقبل" in page
    page = _screen(specialty, "normal", sample_date=_today(),
                   result_date=_today() - timedelta(days=3)).get_data(as_text=True)
    assert "قبل الأول" in page


def test_a_change_is_logged_from_and_to(specialty):
    from app.models import ActivityLog

    _screen(specialty, "pending", sample_date=_today() - timedelta(days=5))
    _screen(specialty, "normal", sample_date=_today() - timedelta(days=5), result_date=_today())
    with specialty["app"].app_context():
        rows = [r.detail for r in ActivityLog.query.filter_by(action="newborn_screen").order_by(ActivityLog.id)]
    assert rows == ["— → pending", "pending → normal"]


def test_the_desk_cannot_open_it(specialty):
    resp = specialty["sign_in"]("desk").get(f"/patients/{specialty['ids']['child']}/metabolic")
    assert resp.status_code in (302, 403)


# ------------------------------------------------------- the emergency plan ----
def test_no_plan_alert_needs_a_metabolic_child(specialty):
    assert "emergency_plan_missing" not in _fired(specialty, [GEN])


@pytest.mark.parametrize("how", ["chip", "icd", "diet", "crisis"])
def test_what_makes_a_child_metabolic(specialty, how):
    if how == "chip":
        _problem(specialty, "الفينيل كيتون يوريا")
    elif how == "icd":
        _problem(specialty, "MCADD", icd="E71.310")
    elif how == "diet":
        _reading(specialty, "diet_restriction", text="ملتزم")
    else:
        _reading(specialty, "metabolic_crises", num=2)
    assert "emergency_plan_missing" in _fired(specialty, [GEN])


def test_no_diet_and_a_resolved_problem_do_not_count(specialty):
    from app.models import PatientProblem

    _reading(specialty, "diet_restriction", text="لا توجد حمية")
    _problem(specialty, "MSUD", icd="E71.0")
    with specialty["app"].app_context():
        p = PatientProblem.query.filter_by(title="MSUD").one()
        p.status = "resolved"
        specialty["db"].session.commit()
    assert "emergency_plan_missing" not in _fired(specialty, [GEN])


def _plan(specialty, file=True, **fields):
    data = {"what": "plan", "condition": "MCADD", "severity": "high",
            "centre": "مركز الأمراض الأيضية", "contact": "0100", "issued_on": _today().isoformat()}
    data.update(fields)
    if file:
        data["file"] = (io.BytesIO(b"%PDF-1.4 plan"), "plan.pdf")
    return specialty["sign_in"]("doc").post(
        f"/patients/{specialty['ids']['child']}/metabolic", data=data,
        content_type="multipart/form-data", follow_redirects=True)


def test_a_plan_with_its_file_silences_the_alert_and_is_logged(specialty):
    from app.models import ActivityLog, EmergencyPlan, PatientAttachment

    _problem(specialty, "MCADD", icd="E71.310")
    page = _plan(specialty).get_data(as_text=True)
    assert "data-plan-stands" in page
    assert "emergency_plan_missing" not in _fired(specialty, [GEN])
    with specialty["app"].app_context():
        plan = EmergencyPlan.query.one()
        att = specialty["db"].session.get(PatientAttachment, plan.attachment_id)
        assert att.kind == "emergency_plan" and att.patient_id == specialty["ids"]["child"]
        assert ActivityLog.query.filter_by(action="emergency_plan").count() == 1


def test_a_diagnosis_alone_is_not_a_plan(specialty):
    """The owner's safety rule: the plan comes from the centre. A form with
    only the condition written in — no file, no issuer — is refused rather
    than silencing the alert with nothing behind it."""
    from app.models import EmergencyPlan

    _problem(specialty, "MCADD", icd="E71.310")
    page = _plan(specialty, file=False).get_data(as_text=True)
    assert "لازم يبقى ليها ملف أو اسم اللي أصدرها" in page
    with specialty["app"].app_context():
        assert EmergencyPlan.query.count() == 0
    assert "emergency_plan_missing" in _fired(specialty, [GEN])


def test_a_named_issuer_counts_without_a_file(specialty):
    _problem(specialty, "MCADD", icd="E71.310")
    _plan(specialty, file=False, issued_by="د. منى — مركز الأيض")
    assert "emergency_plan_missing" not in _fired(specialty, [GEN])


def test_the_plan_is_on_the_file_and_prints(specialty):
    _plan(specialty)
    doc = specialty["sign_in"]("doc")
    child = specialty["ids"]["child"]
    page = doc.get(f"/patients/{child}").get_data(as_text=True)
    assert "data-plan-banner" in page and "MCADD" in page
    assert "data-to-metabolic-file" in page
    sheet = doc.get(f"/patients/{child}/emergency-plan/print").get_data(as_text=True)
    assert "data-plan-sheet" in sheet and "مركز الأمراض الأيضية" in sheet
    assert "اتبعها هي" in sheet


def test_no_plan_no_sheet(specialty):
    resp = specialty["sign_in"]("doc").get(f"/patients/{specialty['ids']['child']}/emergency-plan/print")
    assert resp.status_code == 404


# ------------------------------------------------------------ the visit ----
@pytest.fixture()
def two_panels(specialty):
    from app.models import User

    with specialty["app"].app_context():
        specialty["db"].session.get(User, specialty["ids"]["doctor"]).specialty_panels = "genetics,neonatology"
        specialty["db"].session.commit()
    return specialty


def test_the_visit_shows_full_and_summary_with_doors(two_panels):
    _screen(two_panels, "abnormal", sample_date=_today() - timedelta(days=6),
            result_date=_today() - timedelta(days=1), findings="TSH عالي", conditions="PKU, CH")
    visit = two_panels["ids"]["visit"]
    page = two_panels["sign_in"]("doc").get(f"/visits/{visit}/record").get_data(as_text=True)
    assert 'data-nbs-full="abnormal"' in page
    assert 'data-nbs-summary="abnormal"' in page
    assert "data-nbs-findings-shown" in page and "TSH عالي" in page
    assert "data-to-metabolic-summary" in page
    assert 'data-nbs-alert="abnormal"' in page
    assert f"next=/visits/{visit}/record" in page.replace("%2F", "/")


def test_the_door_comes_back_to_the_visit(two_panels):
    visit = two_panels["ids"]["visit"]
    page = two_panels["sign_in"]("doc").get(
        f"/patients/{two_panels['ids']['child']}/metabolic?next=/visits/{visit}/record").get_data(as_text=True)
    assert "data-metabolic-back" in page
    resp = two_panels["sign_in"]("doc").get(
        f"/patients/{two_panels['ids']['child']}/metabolic?next=//evil.example")
    assert "data-metabolic-back" not in resp.get_data(as_text=True)


def test_the_visit_says_why_a_plan_is_wanted(two_panels):
    _reading(two_panels, "metabolic_crises", num=3)
    page = two_panels["sign_in"]("doc").get(
        f"/visits/{two_panels['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-plan-visit="no"' in page
    assert 'data-plan-alert="crises"' in page


def test_the_handbook_names_it(specialty):
    from app.utils import handbook

    text = str(handbook.SECTIONS if hasattr(handbook, "SECTIONS") else vars(handbook))
    assert "مسح حديثي الولادة وخطة الطوارئ" in text
