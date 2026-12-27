"""The survey by service (WEBSITE_PLAN م-٢٢).

Asked as: *«اعمل استبيان حسب الخدمة يعنى لو واخد تطعيم لو كشف المتابعة
سهولة الوصول نظافة العيادة الطبيب … ولازم يتفتح من بره ويسمع فى العيادة فى
شاشة تحليل او خدمة العملاء»* (the clinic's owner, 27 Dec 2026).

What is held here:

* a question tied to «تطعيم» is asked after a visit whose bill had a vaccine,
  and not after a plain check-up; one with no services is asked after every
  visit, as before;
* a visit not billed yet is a check-up, or a follow-up when booked as one;
* a vaccine recorded in the clinic the same day counts, one given outside
  does not;
* a stay has no services; the builder's preview asks everything;
* the page outside the program gets the same questions (it reads the same
  steps);
* the ready-made questions are added with one press, once;
* the board narrows to one service and shows the figures per service.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401


def _types(clinic):
    from app.models import Service
    from app.utils import service_types
    with clinic["app"].app_context():
        service_types.ensure_seeded()
        clinic["db"].session.get(Service, clinic["ids"]["exam"]).service_type = "consultation"
        clinic["db"].session.get(Service, clinic["ids"]["nebul"]).service_type = "procedure"
        clinic["db"].session.commit()


def _bill(clinic, *service_ids, vaccine=False, visit_id=None):
    from app.models import Invoice, InvoiceItem
    with clinic["app"].app_context():
        inv = Invoice(invoice_number=f"INV-{visit_id or clinic['ids']['visit']}-{len(service_ids)}-{int(vaccine)}",
                      patient_id=clinic["ids"]["child"],
                      visit_id=visit_id or clinic["ids"]["visit"], status="paid")
        clinic["db"].session.add(inv)
        clinic["db"].session.flush()
        for sid in service_ids:
            clinic["db"].session.add(InvoiceItem(invoice_id=inv.id, service_id=sid,
                                                 description="x", quantity=1, unit_price=100))
        if vaccine:
            clinic["db"].session.add(InvoiceItem(invoice_id=inv.id, description="Prevenar",
                                                 vaccine_brand_id=clinic["ids"]["brand"],
                                                 quantity=1, unit_price=900))
        clinic["db"].session.commit()


def _survey(clinic, token, visit_id=None, stay=False):
    from app.models import Feedback
    with clinic["app"].app_context():
        fb = Feedback(patient_id=clinic["ids"]["child"], token=token, status="sent",
                      visit_id=None if stay else (visit_id or clinic["ids"]["visit"]))
        clinic["db"].session.add(fb)
        clinic["db"].session.commit()
        return fb.id


def _question(clinic, text, services=()):
    boss = clinic["sign_in"]("boss")
    boss.post("/messages/survey/questions/new", data={
        "text_ar": text, "kind": "yesno", "services": list(services)})
    from app.models import SurveyQuestion
    with clinic["app"].app_context():
        row = SurveyQuestion.query.filter_by(text_ar=text).one()
        return row.id, row.key, row.service_keys


def _asked(clinic, token):
    from app.models import Feedback
    from app.utils import survey_flow
    with clinic["app"].test_request_context("/"):
        fb = Feedback.query.filter_by(token=token).one()
        return [s["key"] for s in survey_flow.steps(fb)]


# ------------------------------------------------------------ the rules ---
def test_a_vaccine_question_is_asked_after_a_vaccine_only(clinic):
    _types(clinic)
    _, vax, kept = _question(clinic, "اتشرح لك بعد التطعيم؟", ["vaccination"])
    _, every, _ = _question(clinic, "العيادة نضيفة؟")
    assert kept == "vaccination"
    _bill(clinic, clinic["ids"]["exam"])
    _survey(clinic, "plain")
    asked = _asked(clinic, "plain")
    assert every in asked and vax not in asked and "doctor" in asked
    _bill(clinic, vaccine=True)
    assert vax in _asked(clinic, "plain")


def test_the_page_families_open_asks_the_same(clinic):
    _types(clinic)
    _, vax, _ = _question(clinic, "اتشرح لك بعد التطعيم؟", ["vaccination"])
    _bill(clinic, clinic["ids"]["exam"])
    _survey(clinic, "pg")
    page = clinic["app"].test_client().get("/f/pg").get_data(as_text=True)
    assert f'data-step="{vax}"' not in page
    _bill(clinic, vaccine=True)
    page = clinic["app"].test_client().get("/f/pg").get_data(as_text=True)
    assert f'data-step="{vax}"' in page


def test_an_unbilled_visit_is_a_check_up_or_a_follow_up(clinic):
    from app.models import Visit
    from app.utils import survey_services
    _types(clinic)
    with clinic["app"].app_context():
        first = clinic["db"].session.get(Visit, clinic["ids"]["visit"])
        assert survey_services.of_visit(first) == {"consultation"}
        again = Visit(patient_id=first.patient_id, doctor_id=first.doctor_id,
                      visit_date=first.visit_date, based_on_id=first.id)
        clinic["db"].session.add(again)
        clinic["db"].session.commit()
        assert survey_services.of_visit(again) == {"followup"}


def test_a_dose_given_here_counts_and_one_given_outside_does_not(clinic):
    from app.models import PatientVaccine, Visit
    from app.utils import survey_services
    _types(clinic)
    with clinic["app"].app_context():
        visit = clinic["db"].session.get(Visit, clinic["ids"]["visit"])
        outside = PatientVaccine(patient_id=visit.patient_id, vaccine_id=clinic["ids"]["pcv"],
                                 brand_id=clinic["ids"]["brand"], dose_number=1,
                                 given_date=visit.visit_date, given_outside=True)
        clinic["db"].session.add(outside)
        clinic["db"].session.commit()
        assert "vaccination" not in survey_services.of_visit(visit)
        clinic["db"].session.add(PatientVaccine(
            patient_id=visit.patient_id, vaccine_id=clinic["ids"]["pcv"],
            brand_id=clinic["ids"]["brand"], dose_number=2,
            given_date=visit.visit_date))
        clinic["db"].session.commit()
        assert "vaccination" in survey_services.of_visit(visit)


def test_a_stay_is_not_asked_a_service_question_and_the_preview_is(clinic):
    from app.models import Feedback
    from app.utils import survey_flow
    _types(clinic)
    _, vax, _ = _question(clinic, "اتشرح لك بعد التطعيم؟", ["vaccination"])
    _, every, _ = _question(clinic, "العيادة نضيفة؟")
    _survey(clinic, "stay", stay=True)
    asked = _asked(clinic, "stay")
    assert every in asked and vax not in asked
    with clinic["app"].test_request_context("/"):
        preview = [s["key"] for s in survey_flow.steps(Feedback(token="preview"))]
    assert vax in preview


def test_an_unknown_service_is_not_kept_and_editing_keeps_it(clinic):
    _types(clinic)
    qid, key, kept = _question(clinic, "سؤال", ["vaccination", "made-up"])
    assert kept == "vaccination"
    clinic["sign_in"]("boss").post(f"/messages/survey/questions/{qid}", data={
        "text_ar": "سؤال", "kind": "yesno", "is_active": "1",
        "services": ["consultation", "followup"]})
    from app.models import SurveyQuestion
    with clinic["app"].app_context():
        assert clinic["db"].session.get(SurveyQuestion, qid).services() == ["consultation", "followup"]


# ---------------------------------------------------------- ready-made ---
def test_a_ready_made_question_is_added_once_with_its_service(clinic):
    _types(clinic)
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/survey/questions").get_data(as_text=True)
    assert 'data-preset="vax_told"' in page and "data-services-select" in page
    boss.post("/messages/survey/questions/preset", data={"preset": "vax_told"})
    boss.post("/messages/survey/questions/preset", data={"preset": "vax_told"})
    from app.models import SurveyQuestion
    from app.utils.survey_services import PRESETS
    text = dict((p[0], p[2]) for p in PRESETS)["vax_told"]
    with clinic["app"].app_context():
        rows = SurveyQuestion.query.filter_by(text_ar=text).all()
        assert len(rows) == 1 and rows[0].services() == ["vaccination"]
        assert rows[0].text_en
    page = boss.get("/messages/survey/questions").get_data(as_text=True)
    assert 'data-preset="vax_told"' not in page
    assert 'data-service-badge="vaccination"' in page
    # The free-text "anything else?" stays last.
    with clinic["app"].app_context():
        from app.utils import survey_flow
        assert survey_flow.rows()[-1].key == "comment"
    assert clinic["sign_in"]("desk").post("/messages/survey/questions/preset",
                                          data={"preset": "clean"}).status_code == 403


# ------------------------------------------------------------- the board ---
def test_the_board_by_service(clinic):
    _types(clinic)
    _, key, _ = _question(clinic, "العيادة نضيفة؟")
    _bill(clinic, clinic["ids"]["exam"], vaccine=True)
    _survey(clinic, "b1")
    clinic["app"].test_client().post("/f/b1", data={"doctor": "5", "service": "4",
                                                    "nps": "10", f"a_{key}": "yes"})
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/satisfaction?tab=units").get_data(as_text=True)
    assert 'data-service-row="vaccination"' in page
    assert 'data-service-row="consultation"' in page
    assert f'data-own="{key}"' in page and "data-service-filter" in page
    only = boss.get("/messages/satisfaction?service=procedure").get_data(as_text=True)
    assert 'value="procedure" selected' in only
    with clinic["app"].test_request_context("/"):
        from app.utils import cs_board
        start, end = cs_board.period(None, None)
        assert cs_board.overview(start, end)["answered"] == 1
    answers = boss.get("/messages/satisfaction/answers?service=procedure").get_data(as_text=True)
    assert answers is not None
    csv_all = boss.get("/messages/satisfaction/answers?format=csv").get_data(as_text=True)
    csv_none = boss.get("/messages/satisfaction/answers?format=csv&service=procedure").get_data(as_text=True)
    assert len(csv_none.splitlines()) < len(csv_all.splitlines())


def test_the_guide_explains_it():
    import inspect

    from app.utils import handbook
    src = inspect.getsource(handbook)
    assert "الاستبيان حسب الخدمة" in src and "The survey by service" in src
