"""المناعة ونقص المناعة — the immunology review, 9 Dec 2026
(SPECIALTY_REVIEW_PLAN.md, «المناعة ونقص المناعة»).

The owner's answers: the IVIG alert reads **the child's own interval**, and
the clinic's months only for a child with none; the live-vaccine warning is
**CDC/ACIP table 8-1**, read as printed; and it shows **before a dose is
recorded** (both vaccine screens) and **on the immunology panel**.
"""

import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import (  # noqa: E402,F401
    _fired, _number, _reading, specialty)


def _clinic_today():
    # The clinic's day, not the machine's: a row written at 00:50 in Cairo
    # is the 10th while the server's date.today() still says the 9th — the
    # screen writes a dose on the clinic's day, so the test does too.
    from app.utils.clock import local_today

    return local_today()


def _date_reading(specialty, code, when):
    _reading(specialty, code, text=when.isoformat())


def _row(specialty, label):
    _reading(specialty, "immune_cdc_row", text=label)


def _problem(specialty, title, noted=None):
    from app.models import PatientProblem

    with specialty["app"].app_context():
        specialty["db"].session.add(PatientProblem(
            patient_id=specialty["ids"]["child"], title=title,
            noted_date=noted or _clinic_today()))
        specialty["db"].session.commit()


def _label(key):
    from app.utils import immune_vaccines

    return immune_vaccines.row(key)["label_ar"]


# ------------------------------------------------------------------ IVIG ----
def test_the_childs_interval_fires_with_no_clinic_number(specialty):
    from app.utils.clock import local_today

    _date_reading(specialty, "ivig_last", local_today() - timedelta(days=30))
    _reading(specialty, "ivig_every_days", num=28)

    assert "ivig_overdue" in _fired(specialty, ["immunology"])


def test_not_yet_due_by_the_childs_interval_is_quiet(specialty):
    """The clinic's number says late; the child's own 28 days do not."""
    from app.utils.clock import local_today

    _date_reading(specialty, "ivig_last", local_today() - timedelta(days=20))
    _reading(specialty, "ivig_every_days", num=28)
    _number(specialty, "immunology", "ivig_overdue", 0.5)

    assert "ivig_overdue" not in _fired(specialty, ["immunology"])


def test_with_no_interval_the_clinics_months_still_decide(specialty):
    from app.utils.clock import local_today

    _date_reading(specialty, "ivig_last", local_today() - timedelta(days=200))
    assert "ivig_overdue" not in _fired(specialty, ["immunology"])
    _number(specialty, "immunology", "ivig_overdue", 2)
    assert "ivig_overdue" in _fired(specialty, ["immunology"])


def test_the_panel_says_the_next_dose_day(specialty):
    from app.utils import immune_vaccines
    from app.utils.clock import local_today

    last = local_today() - timedelta(days=10)
    _date_reading(specialty, "ivig_last", last)
    _reading(specialty, "ivig_every_days", num=21)
    with specialty["app"].app_context():
        got = immune_vaccines.for_visit(specialty["ids"]["child"], ["immunology"])
    assert got["next"]["date"] == last + timedelta(days=21)
    assert got["next"]["every"] == 21


# ------------------------------------------------------- the CDC table ------
def test_the_table_is_the_cdc_table_as_printed():
    """Fourteen rows; the panel's choice is exactly the rows' Arabic names;
    every vaccine name a row uses has a code; and each panel chip is a row
    whose own English names it."""
    import json

    from app.utils import immune_vaccines, panels

    data = immune_vaccines.table()
    assert len(data["rows"]) == 14
    assert "cdc.gov" in data["source"]["url"]
    names = set(data["codes"])
    for r in data["rows"]:
        assert set(r["contra"]) | set(r["review"]) <= names, r["key"]
    with open("app/data/specialty_panels.json", encoding="utf-8") as fh:
        cat = json.load(fh)
    field = next(f for f in cat["panels"]["immunology"]["fields"]
                 if f["code"] == "immune_cdc_row")
    assert field["options"] == [r["label_ar"] for r in data["rows"]]
    chips = {c["code"] for c in cat["panels"]["immunology"]["conditions"]}
    named = {c: r for r in data["rows"] for c in r["chips"]}
    assert set(named) == chips
    assert "common variable immunodeficiency" in named["cvid"]["types_en"]
    assert "IgA deficiency" in named["iga_def"]["types_en"]
    assert "SCID" in named["scid"]["types_en"]
    assert named["cgd"]["types_en"] == "Chronic granulomatous disease"
    assert named["complement_def"]["cell_en"] == "None"


class _V:
    def __init__(self, code, vtype=None):
        self.code, self.vaccine_type = code, vtype


def _levels(key, code, vtype=None):
    from app.utils import immune_vaccines

    rows = [{"row": immune_vaccines.row(key), "since": None, "how": "panel"}]
    return [f["level"] for f in immune_vaccines.verdicts(rows, _V(code, vtype))]


def test_not_every_immunodeficiency_forbids_every_live_vaccine(clinic):
    with clinic["app"].app_context():
        # IgA deficiency: OPV and BCG yes, MMR and varicella no.
        assert _levels("b_mild", "OPV", "live") == ["contra"]
        assert _levels("b_mild", "MMR", "live") == []
        assert _levels("b_mild", "VARICELLA", "live") == []
        # Complement deficiency: none.
        assert _levels("complement", "MMR", "live") == []
        # SCID: every live vaccine, a clinic's own included.
        assert _levels("t_complete", "ROTA", "live") == ["contra"]
        assert _levels("t_complete", "SOMETHING_LIVE", "live") == ["contra"]
        assert _levels("t_complete", "IPV", "inactivated") == []
        # CGD: live bacterial only.
        assert _levels("cgd", "BCG", "live") == ["contra"]
        assert _levels("cgd", "MMR", "live") == []
        # HIV: MMRV firm, MMR a review.
        assert _levels("hiv", "MMRV", "live") == ["contra"]
        assert _levels("hiv", "MMR", "live") == ["review"]
        # Malignancy / transplant: depends on immune status.
        assert _levels("malignancy_tx", "VARICELLA", "live") == ["review"]


def test_free_text_on_the_problem_list_is_not_matched(specialty):
    """«نقص مناعة» typed by hand puts the child in no row."""
    from app.utils import immune_vaccines

    _problem(specialty, "نقص مناعة")
    with specialty["app"].app_context():
        assert immune_vaccines.rows_for(specialty["ids"]["child"]) == []


def test_the_panel_chip_on_the_problem_list_is_its_row(specialty):
    from app.utils import immune_vaccines

    _problem(specialty, "نقص المناعة المشترك الشديد")
    with specialty["app"].app_context():
        got = immune_vaccines.rows_for(specialty["ids"]["child"])
    assert [g["row"]["key"] for g in got] == ["t_complete"]


# ------------------------------------------------------------ the alert -----
def test_a_live_vaccine_given_after_the_row_fires(specialty):
    from app.models import PatientVaccine

    _row(specialty, _label("b_mild"))
    with specialty["app"].app_context():
        specialty["db"].session.add(PatientVaccine(
            patient_id=specialty["ids"]["child"], vaccine_id=specialty["ids"]["opv"],
            brand_id=specialty["ids"]["gov_brand"], dose_number=1,
            event_type="given", given_date=_clinic_today()))
        specialty["db"].session.commit()

    assert "live_vaccine_risk" in _fired(specialty, ["immunology"])


def test_a_dose_from_before_the_row_was_written_is_history(specialty):
    from app.models import PatientVaccine

    _problem(specialty, "نقص IgA", noted=_clinic_today())
    with specialty["app"].app_context():
        specialty["db"].session.add(PatientVaccine(
            patient_id=specialty["ids"]["child"], vaccine_id=specialty["ids"]["opv"],
            brand_id=specialty["ids"]["gov_brand"], dose_number=1,
            event_type="given", given_date=_clinic_today() - timedelta(days=400)))
        specialty["db"].session.commit()
    with specialty["app"].app_context():
        from app.utils import immune_vaccines
        got = immune_vaccines.alert(specialty["ids"]["child"])
    assert not (got or {}).get("given")


def test_no_row_no_alert(specialty):
    assert "live_vaccine_risk" not in _fired(specialty, ["immunology"])


# ------------------------------------------------- before the dose ----------
def test_the_visit_refuses_an_unanswered_dose_and_logs_an_answered_one(specialty):
    from app.models import ActivityLog, PatientVaccine

    _row(specialty, _label("t_complete"))
    doc = specialty["sign_in"]("doc")
    visit = specialty["ids"]["visit"]
    with specialty["app"].app_context():
        from app.models import Vaccine
        specialty["db"].session.get(Vaccine, specialty["ids"]["opv"]).vaccine_type = "live"
        specialty["db"].session.commit()

    page = doc.post(f"/visits/{visit}/give-vaccine", data={
        "vaccine_id": specialty["ids"]["opv"], "dose_number": 1},
        follow_redirects=True).get_data(as_text=True)
    assert "ممنوع حسب الجدول" in page
    with specialty["app"].app_context():
        assert PatientVaccine.query.filter_by(
            patient_id=specialty["ids"]["child"], event_type="given").count() == 0

    doc.post(f"/visits/{visit}/give-vaccine", data={
        "vaccine_id": specialty["ids"]["opv"], "dose_number": 1,
        "immune_confirmed": "1"}, follow_redirects=True)
    with specialty["app"].app_context():
        assert PatientVaccine.query.filter_by(
            patient_id=specialty["ids"]["child"], event_type="given").count() == 1
        assert ActivityLog.query.filter_by(action="vaccine.immune_confirmed").count() == 1


def test_the_buttons_ask_first_on_both_screens(specialty):
    _row(specialty, _label("b_mild"))
    doc = specialty["sign_in"]("doc")
    child, visit = specialty["ids"]["child"], specialty["ids"]["visit"]
    for url in (f"/vaccinations/{child}", f"/visits/{visit}/record"):
        page = doc.get(url).get_data(as_text=True)
        assert 'id="immuneHold"' in page, url
        assert 'data-immune-row="b_mild"' in page, url


def test_a_child_with_no_row_is_not_asked(specialty):
    doc = specialty["sign_in"]("doc")
    page = doc.get(f"/vaccinations/{specialty['ids']['child']}").get_data(as_text=True)
    assert 'id="immuneHold"' not in page


def test_a_named_live_vaccine_due_on_the_schedule_fires(specialty):
    """A national-schedule dose whose day has come counts as due: OPV at two
    months for a child the table says must not have it."""
    from app.models import Patient
    from app.utils import immune_vaccines
    from app.utils.clock import local_today

    with specialty["app"].app_context():
        child = specialty["db"].session.get(Patient, specialty["ids"]["child"])
        child.date_of_birth = local_today() - timedelta(days=75)
        specialty["db"].session.commit()
    _problem(specialty, "نقص IgA")
    with specialty["app"].app_context():
        got = immune_vaccines.alert(specialty["ids"]["child"])
    assert got and any("OPV" in x["vaccine"] or "شلل" in x["vaccine"] for x in got["due"])
