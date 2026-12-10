"""Measles, mumps, rubella and varicella counted one component at a time.

The owner, 10 Dec 2026: «لا تجعل النظام يساوي بين اسم اللقاحين، بل اجعله
يعتمد على مكونات اللقاح … جرعة M تغطي مكون Measles فقط». A card beside the
schedule, by CDC's rules for comparison; the Egyptian schedule stays the
reference and no date on it moves.

What is held:

* the rules are CDC's, pinned to the page they were copied from;
* a measles-only dose counts for measles and nothing else — M + MMR leaves
  mumps and rubella one short, and the card names MMR as carrying them;
* MR counts for measles and rubella; MMRV for all four;
* a dose before 12 months is shown and not counted (Egypt's 9-month
  measles), one up to 4 days early is counted;
* a dose less than 28 days after the last is not counted;
* the next varicella dose is 3 months on under 13 years;
* two MMRV doses under 3 months apart are flagged, not struck out;
* a clinic vaccine under another code is read from the catalogue's own field,
  which is saved from the medical-information form;
* the page shows the card and the schedule's dates do not move.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from app.utils.clock import local_today  # noqa: E402


def test_the_rules_are_cdcs():
    from app.utils import vaccine_components as vc

    d = vc.data()
    assert d["source"]["url"] == ("https://www.cdc.gov/vaccines/hcp/"
                                  "imz-schedules/child-adolescent-notes.html")
    q = d["quotes"]
    assert "minimum age: 12 months for routine vaccination" in q["mmr"]
    assert "2-dose series at least 4 weeks apart" in q["mmr"]
    assert "minimum interval between MMRV doses is 3 months" in q["mmr"]
    assert "as early as 3 months after dose 1" in q["varicella"]
    assert "4 weeks = 28 days" in q["general"]
    assert "≤4 days before the minimum age or interval" in q["general"]
    assert d["rules"] == {"min_age_months": 12, "doses": 2,
                          "min_gap_days": 28, "grace_days": 4,
                          "varicella_next_months_under_13": 3,
                          "varicella_adult_age_years": 13,
                          "mmrv_gap_months": 3}
    assert d["by_code"]["MEASLES"] == ["measles"]
    assert d["by_code"]["MR"] == ["measles", "rubella"]
    assert d["by_code"]["MMR"] == ["measles", "mumps", "rubella"]
    assert d["by_code"]["MMRV"] == ["measles", "mumps", "rubella",
                                    "varicella"]


@pytest.fixture()
def seeded(clinic):
    from app.extensions import db
    from app.utils.vaccines import seed_vaccine_schedules, seed_vaccines

    with clinic["app"].app_context():
        seed_vaccines()
        seed_vaccine_schedules()
        db.session.commit()
    return clinic


def _child(c, days_old, tag=""):
    from app.extensions import db
    from app.models import Patient

    with c["app"].app_context():
        row = Patient(patient_number=f"VC{days_old}{tag}", full_name="طفل",
                      gender="female", is_active=True,
                      date_of_birth=local_today() - timedelta(days=days_old))
        db.session.add(row)
        db.session.commit()
        return row.id


def _vaccine(c, code, **extra):
    """The catalogue vaccine ``code``, made when the seed has none (MR)."""
    from app.extensions import db
    from app.models import Vaccine, VaccineBrand

    with c["app"].app_context():
        v = Vaccine.query.filter_by(code=code).first()
        if v is None:
            v = Vaccine(code=code, name_ar=code, name_en=code,
                        is_mandatory=False, vaccine_type="live", **extra)
            db.session.add(v)
            db.session.flush()
            db.session.add(VaccineBrand(vaccine_id=v.id, name=code))
        db.session.commit()
        return v.id


def _give(c, patient_id, code, on_day, number=1):
    from app.extensions import db
    from app.models import Patient, PatientVaccine, Vaccine

    with c["app"].app_context():
        kid = db.session.get(Patient, patient_id)
        v = Vaccine.query.filter_by(code=code).first()
        db.session.add(PatientVaccine(
            patient_id=kid.id, vaccine_id=v.id,
            brand_id=v.brands[0].id if v.brands else None,
            dose_number=number, event_type="given",
            given_date=kid.date_of_birth + timedelta(days=on_day)))
        db.session.commit()


def _status(c, patient_id):
    from app.extensions import db
    from app.models import Patient
    from app.utils import vaccine_components

    with c["app"].app_context():
        got = vaccine_components.status(db.session.get(Patient, patient_id))
        return {
            "count": {r["component"]: len(r["counted"]) for r in got["rows"]},
            "skipped": {r["component"]: [n["why"] for n in r["not_counted"]]
                        for r in got["rows"] if r["not_counted"]},
            "flags": {r["component"]: [f["why"] for f in r["flags"]]
                      for r in got["rows"] if r["flags"]},
            "next": {r["component"]: r["next"] for r in got["rows"]},
            "missing": got["missing"], "complete": got["complete"],
            "covering": [v.code for v in got["covering"]],
        }


def _dob(c, patient_id):
    from app.extensions import db
    from app.models import Patient

    with c["app"].app_context():
        return db.session.get(Patient, patient_id).date_of_birth


def test_measles_only_counts_for_measles_and_nothing_else(seeded):
    kid = _child(seeded, 3 * 365)
    _give(seeded, kid, "MEASLES", 400)        # after the first birthday
    _give(seeded, kid, "MMR", 560)
    got = _status(seeded, kid)
    assert got["count"] == {"measles": 2, "mumps": 1, "rubella": 1,
                            "varicella": 0}
    assert got["missing"] == ["mumps", "rubella", "varicella"]
    assert got["complete"] is False
    # MMRV carries everything missing; MMR does not carry varicella.
    assert got["covering"] == ["MMRV"]


def test_the_covering_vaccine_without_varicella_missing_is_mmr(seeded):
    kid = _child(seeded, 3 * 365)
    _give(seeded, kid, "MEASLES", 400)
    _give(seeded, kid, "MMR", 560)
    _give(seeded, kid, "VARICELLA", 400)
    _give(seeded, kid, "VARICELLA", 500, 2)
    got = _status(seeded, kid)
    assert got["missing"] == ["mumps", "rubella"]
    # MMR first (nothing extra), then MMRV (varicella extra).
    assert got["covering"][:2] == ["MMR", "MMRV"]


def test_the_egyptian_9_month_measles_is_shown_and_not_counted(seeded):
    kid = _child(seeded, 3 * 365)
    _give(seeded, kid, "MEASLES", 274)        # nine months
    _give(seeded, kid, "MMR", 366)            # twelve months
    _give(seeded, kid, "MMR", 548, 2)         # eighteen months
    got = _status(seeded, kid)
    assert got["count"]["measles"] == 2
    assert got["count"]["mumps"] == 2 and got["count"]["rubella"] == 2
    assert got["skipped"] == {"measles": ["too_young"]}


def test_up_to_four_days_early_still_counts(seeded):
    from app.utils.vaccines import add_months

    kid = _child(seeded, 3 * 365)
    dob = _dob(seeded, kid)
    first_birthday = (add_months(dob, 12) - dob).days
    _give(seeded, kid, "MMR", first_birthday - 4)
    _give(seeded, kid, "MMR", first_birthday - 4 + 24, 2)   # 28 - 4
    _give(seeded, kid, "MEASLES", first_birthday - 5)
    got = _status(seeded, kid)
    assert got["count"]["mumps"] == 2
    assert got["skipped"]["measles"] == ["too_young"]


def test_a_dose_too_soon_is_not_counted(seeded):
    kid = _child(seeded, 3 * 365)
    _give(seeded, kid, "MMR", 400)
    _give(seeded, kid, "MMR", 420, 2)         # twenty days later
    got = _status(seeded, kid)
    assert got["count"]["rubella"] == 1
    assert got["skipped"]["rubella"] == ["too_soon"]
    assert got["next"]["rubella"] == local_today()


def test_mr_counts_for_measles_and_rubella(seeded):
    _vaccine(seeded, "MR")
    kid = _child(seeded, 3 * 365)
    _give(seeded, kid, "MR", 400)
    got = _status(seeded, kid)
    assert got["count"] == {"measles": 1, "mumps": 0, "rubella": 1,
                            "varicella": 0}


def test_mmrv_counts_for_all_four_and_a_short_gap_is_flagged(seeded):
    kid = _child(seeded, 3 * 365)
    _give(seeded, kid, "MMRV", 400)
    _give(seeded, kid, "MMRV", 450, 2)        # fifty days, under 3 months
    got = _status(seeded, kid)
    assert got["count"] == {"measles": 2, "mumps": 2, "rubella": 2,
                            "varicella": 2}
    assert got["complete"] is True and got["covering"] == []
    assert got["flags"]["varicella"] == ["mmrv_gap"]


def test_the_next_varicella_dose_is_three_months_on(seeded):
    from app.utils.vaccines import add_months

    kid = _child(seeded, 400)
    _give(seeded, kid, "VARICELLA", 380)
    _give(seeded, kid, "MMR", 380)
    got = _status(seeded, kid)
    given = _dob(seeded, kid) + timedelta(days=380)
    assert got["next"]["varicella"] == add_months(given, 3)
    assert got["next"]["measles"] == given + timedelta(days=28)


def test_a_baby_is_told_from_the_first_birthday(seeded):
    from app.utils.vaccines import add_months

    kid = _child(seeded, 200)
    got = _status(seeded, kid)
    assert got["next"]["measles"] == add_months(_dob(seeded, kid), 12)
    assert got["missing"] == ["measles", "mumps", "rubella", "varicella"]


def test_a_clinic_code_is_read_from_the_catalogue_field(seeded):
    from app.extensions import db
    from app.models import Vaccine
    from app.utils import vaccine_components as vc

    vid = _vaccine(seeded, "PRIORIX_MR_LOCAL")
    with seeded["app"].app_context():
        v = db.session.get(Vaccine, vid)
        assert vc.components_of(v) == []
    page = seeded["sign_in"]("boss")
    resp = page.post(f"/vaccinations/manage/vaccine/{vid}/medical",
                     data={"components": ["rubella", "measles", "junk"]})
    assert resp.status_code in (302, 303)
    with seeded["app"].app_context():
        v = db.session.get(Vaccine, vid)
        assert v.components == "measles,rubella"
        assert vc.components_of(v) == ["measles", "rubella"]
        # And the CDC table 8-1 reads it as a live measles vaccine.
        from app.utils.immune_vaccines import _names_for

        assert _names_for(v) == {"MMR"}
    form = page.get(f"/vaccinations/manage/vaccine/{vid}/schedules") \
        .get_data(as_text=True)
    assert "data-components-field" in form
    assert 'value="measles" checked data-component-box="measles"' in form
    assert 'value="mumps"  data-component-box="mumps"' in form


def test_the_known_codes_keep_their_table_names(seeded):
    from app.models import Vaccine
    from app.utils.immune_vaccines import _names_for

    with seeded["app"].app_context():
        names = {v.code: _names_for(v) for v in Vaccine.query.all()
                 if v.code in ("MEASLES", "MMR", "MMRV", "VARICELLA")}
    assert names == {"MEASLES": {"MMR"}, "MMR": {"MMR"},
                     "MMRV": {"MMRV"}, "VARICELLA": {"VARICELLA"}}


def test_the_page_shows_the_card_and_the_schedule_does_not_move(seeded):
    from app.extensions import db
    from app.models import Patient
    from app.utils.vaccines import patient_plan

    kid = _child(seeded, 3 * 365)
    _give(seeded, kid, "MEASLES", 400)

    def dates():
        with seeded["app"].app_context():
            plan = patient_plan(db.session.get(Patient, kid))
            return [(i["vaccine"].code, d["dose_number"], d["due_date"],
                     d["status"])
                    for i in plan for d in i["doses"]
                    if i["vaccine"].code in ("MEASLES", "MMR", "MMRV")]

    before = dates()
    page = seeded["sign_in"]("boss").get(f"/vaccinations/{kid}") \
        .get_data(as_text=True)
    assert 'data-components-card="open"' in page
    assert 'data-component-row="measles" data-component-count="1"' in page
    assert 'data-component-row="mumps" data-component-count="0"' in page
    assert 'data-covering="MMR' in page
    assert "child-adolescent-notes.html" in page
    assert dates() == before
