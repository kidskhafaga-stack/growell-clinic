"""MenQuadfi: an ACWY conjugate whose course depends on the age at the first
ACWY dose, whichever trade name that was.

From the clinic's own table (1 Jan 2027). Four rows by the age at the first
dose — six weeks to under six months is four doses, six to eleven months two,
twelve to twenty-three months two, ninety days apart, and from two years one
— then a dose at eleven years if the last one came before ten, and a booster
at sixteen.

Three things this file holds the program to:

* the rules arrive **off**, and a MenQuadfi child follows the one dose from
  two years until the manager turns them on after the doctors approve;
* the dates in the table's own worked examples come out to the day;
* a Menactra or Nimenrix dose before MenQuadfi counts, and decides the row.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from app.utils.clock import local_today  # noqa: E402

DOB = date(2026, 1, 10)


@pytest.fixture()
def seeded(clinic):
    from app.extensions import db
    from app.utils.vaccines import seed_vaccine_schedules, seed_vaccines

    with clinic["app"].app_context():
        seed_vaccines()
        seed_vaccine_schedules()
        db.session.commit()
    return clinic


def _ids(seeded):
    from app.models import Vaccine, VaccineBrand

    with seeded["app"].app_context():
        vac = Vaccine.query.filter_by(code="MENACWY").first()
        mq = VaccineBrand.query.filter_by(vaccine_id=vac.id, name="MenQuadfi").first()
        return vac.id, mq.id


def _turn_on(seeded):
    vac_id, mq_id = _ids(seeded)
    r = seeded["sign_in"]("boss").post(
        f"/vaccinations/manage/vaccine/{vac_id}/brand/{mq_id}/rules", data={"on": "1"})
    assert r.status_code == 302


def _child(seeded, tag, dob=DOB, doses=()):
    """``doses`` = [(number, brand name, given date)]."""
    from app.extensions import db
    from app.models import Patient, PatientVaccine, Vaccine, VaccineBrand

    with seeded["app"].app_context():
        vac = Vaccine.query.filter_by(code="MENACWY").first()
        kid = Patient(patient_number=f"MQ{tag}", full_name="طفل", gender="female",
                      date_of_birth=dob, is_active=True)
        db.session.add(kid)
        db.session.flush()
        for number, brand, when in doses:
            row = VaccineBrand.query.filter_by(vaccine_id=vac.id, name=brand).first()
            db.session.add(PatientVaccine(
                patient_id=kid.id, vaccine_id=vac.id, brand_id=row.id,
                dose_number=number, event_type="given", given_date=when))
        db.session.commit()
        return kid.id


def _course(seeded, patient_id, default="MenQuadfi"):
    from app.extensions import db
    from app.models import Patient, Vaccine
    from app.utils.vaccines import patient_plan

    with seeded["app"].app_context():
        vac = Vaccine.query.filter_by(code="MENACWY").first()
        for row in vac.brands:
            row.is_default = (row.name == default)
        db.session.commit()
        plan = patient_plan(db.session.get(Patient, patient_id))
        return next(v for v in plan if v["vaccine"].code == "MENACWY")


def _dates(course):
    return [d["given_date"] or d["due_date"] for d in course["doses"]]


def _months_old(months):
    return local_today() - timedelta(days=int(months * 30.44))


# ------------------------------------------------------------ arrives off

def test_the_brand_is_in_the_catalogue_and_its_rules_arrive_off(seeded):
    from app.models import Vaccine, VaccineScheduleTemplate

    with seeded["app"].app_context():
        vac = Vaccine.query.filter_by(code="MENACWY").first()
        mq = next(b for b in vac.brands if b.name == "MenQuadfi")
        rows = VaccineScheduleTemplate.query.filter_by(brand_id=mq.id).all()
        assert len(rows) == 6
        assert not any(r.is_active for r in rows)
        assert {r.match_age_on for r in rows} == {"family"}


def test_while_off_a_menquadfi_child_keeps_the_single_dose(seeded):
    kid = _child(seeded, "off", dob=_months_old(3))
    course = _course(seeded, kid)
    assert [d["age_months"] for d in course["doses"]] == [24]


def test_seeding_again_does_not_turn_the_manager_s_choice_back(seeded):
    from app.extensions import db
    from app.models import VaccineScheduleTemplate
    from app.utils.vaccines import seed_vaccine_schedules

    _turn_on(seeded)
    with seeded["app"].app_context():
        seed_vaccine_schedules()
        db.session.commit()
        _vac, mq = _ids(seeded)
        rows = VaccineScheduleTemplate.query.filter_by(brand_id=mq).all()
        assert all(r.is_active for r in rows)


# ------------------------------------------------- the table's own examples

def test_first_dose_at_two_months(seeded):
    _turn_on(seeded)
    kid = _child(seeded, "ex1", doses=[(1, "MenQuadfi", date(2026, 3, 10))])
    assert _dates(_course(seeded, kid)) == [
        "2026-03-10", "2026-05-05", "2026-06-30", "2027-01-10",
        "2037-01-10", "2042-01-10"]


def test_first_dose_at_seven_months(seeded):
    _turn_on(seeded)
    kid = _child(seeded, "ex2", doses=[(1, "MenQuadfi", date(2026, 8, 10))])
    assert _dates(_course(seeded, kid)) == [
        "2026-08-10", "2027-01-10", "2037-01-10", "2042-01-10"]


def test_first_dose_at_twelve_months(seeded):
    _turn_on(seeded)
    kid = _child(seeded, "ex3", doses=[(1, "MenQuadfi", date(2027, 1, 10))])
    assert _dates(_course(seeded, kid))[:2] == ["2027-01-10", "2027-04-10"]


# ------------------------------------------- how many doses, by age today

@pytest.mark.parametrize("months,count", [
    (2, 6), (5, 6),            # four infant doses, then 11 and 16 years
    (7, 4), (11, 4),           # two doses, then 11 and 16
    (12, 4), (20, 4),          # two doses 90 days apart, then 11 and 16
    (24, 3),                   # one dose, then 11 and 16
    (12 * 12, 2),              # one dose, then the booster at 16
    (17 * 12, 1),              # one dose, done
])
def test_the_course_by_age_before_the_first_dose(seeded, months, count):
    _turn_on(seeded)
    kid = _child(seeded, f"age{months}", dob=_months_old(months))
    assert len(_course(seeded, kid)["doses"]) == count


# ------------------------------------------------------- the family rule

def test_an_earlier_acwy_dose_decides_the_row(seeded):
    """Nimenrix at five months, then MenQuadfi at seven. The child started
    ACWY at five months, so MenQuadfi's infant row applies — four doses, not
    the two that its own first dose at seven months would have chosen."""
    _turn_on(seeded)
    kid = _child(seeded, "fam", doses=[(1, "Nimenrix", date(2026, 6, 10)),
                                       (2, "MenQuadfi", date(2026, 8, 10))])
    course = _course(seeded, kid)
    dates = _dates(course)
    assert len(dates) == 6, dates
    assert dates[2] == "2026-10-05"           # eight weeks after the second
    assert dates[3] == "2027-01-10"           # twelve months


def test_menactra_then_menquadfi_keeps_the_second_dose_after_twelve_months(seeded):
    """The table's own family example: Menactra at ten months counts as the
    first dose, and MenQuadfi's six-to-eleven-month row follows."""
    _turn_on(seeded)
    kid = _child(seeded, "men", doses=[(1, "Menactra", date(2026, 11, 10)),
                                       (2, "MenQuadfi", date(2027, 1, 10))])
    dates = _dates(_course(seeded, kid))
    assert dates == ["2026-11-10", "2027-01-10", "2037-01-10", "2042-01-10"]


# ------------------------------------------------------- the switch itself

def test_the_schedules_screen_shows_the_rules_off_with_their_sources(seeded):
    vac_id, _mq = _ids(seeded)
    html = seeded["sign_in"]("boss").get(
        f"/vaccinations/manage/vaccine/{vac_id}/schedules").get_data(as_text=True)
    assert 'data-brand-rule="MenQuadfi" data-rule-state="off"' in html
    assert "https://www.fda.gov/media/137306/download" in html
    assert "mm7501a2" in html
    assert "data-rules-turn-on" in html


def test_reception_cannot_turn_the_rules_on(seeded):
    from app.models import VaccineScheduleTemplate

    vac_id, mq_id = _ids(seeded)
    seeded["sign_in"]("desk").post(
        f"/vaccinations/manage/vaccine/{vac_id}/brand/{mq_id}/rules", data={"on": "1"})
    with seeded["app"].app_context():
        assert not any(r.is_active for r in
                       VaccineScheduleTemplate.query.filter_by(brand_id=mq_id))


def test_turning_off_again(seeded):
    from app.models import VaccineScheduleTemplate

    _turn_on(seeded)
    vac_id, mq_id = _ids(seeded)
    seeded["sign_in"]("doc").post(
        f"/vaccinations/manage/vaccine/{vac_id}/brand/{mq_id}/rules", data={"on": "0"})
    with seeded["app"].app_context():
        assert not any(r.is_active for r in
                       VaccineScheduleTemplate.query.filter_by(brand_id=mq_id))


# -------------------------------------------------------------- the names

@pytest.mark.parametrize("name", ["MenQuadfi", "Men Quadfi", "مينكوادفي",
                                  "منكوادفي", "MenQuadfi - الحمى الشوكية ACWY"])
def test_old_programs_spellings_find_menquadfi(seeded, name):
    from app.utils.vaccine_match import suggest

    _vac, mq_id = _ids(seeded)
    with seeded["app"].app_context():
        got = suggest(name)
        assert got and got[0]["brand_id"] == mq_id, (name, got[:2])
