"""«كورتيزون موضعي قوي لفترة طويلة» — the dermatology review, 9 Dec 2026
(SPECIALTY_REVIEW_PLAN): «اعمله، والعيادة تختار الأدوية والمدة».

* which products count is the clinic's mark in the drug guide — nothing
  shipped decides a steroid's potency;
* the period is the clinic's number in weeks; without it, silent;
* read from the prescriptions: the child's prescribing visits, newest first,
  as long as each wrote a marked product. A visit that wrote other medicines
  and none of these ends the run. The free «duration» text is not read.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _number, specialty  # noqa: E402,F401


def _drug(c, name, marked):
    from app.models import Drug

    with c["app"].app_context():
        d = Drug(trade_name=name, potent_topical_steroid=marked, is_active=True)
        c["db"].session.add(d)
        c["db"].session.commit()
        return d.id


def _rx(c, days_ago, *drug_ids):
    from app.models import Drug, Visit, VisitMedication

    with c["app"].app_context():
        db = c["db"]
        v = Visit(patient_id=c["ids"]["child"], doctor_id=c["ids"]["doctor"],
                  visit_date=date.today() - timedelta(days=days_ago), status="completed")
        db.session.add(v)
        db.session.flush()
        for did in drug_ids:
            db.session.add(VisitMedication(visit_id=v.id, patient_id=c["ids"]["child"], drug_id=did,
                                           name=db.session.get(Drug, did).trade_name))
        db.session.commit()


def test_written_visit_after_visit_past_the_clinics_weeks(specialty):
    cream = _drug(specialty, "Cream A", True)
    _rx(specialty, 70, cream)
    _rx(specialty, 35, cream)
    _rx(specialty, 1, cream)
    assert "steroid_long" not in _fired(specialty, ["dermatology"]), "no number: silent"
    _number(specialty, "dermatology", "steroid_long", 8)
    assert "steroid_long" in _fired(specialty, ["dermatology"]), "69 days ≥ 8 weeks"
    _number(specialty, "dermatology", "steroid_long", 12)
    assert "steroid_long" not in _fired(specialty, ["dermatology"]), "69 days < 12 weeks"


def test_only_the_products_the_clinic_marked(specialty):
    other = _drug(specialty, "Cream B", False)
    _number(specialty, "dermatology", "steroid_long", 4)
    _rx(specialty, 70, other)
    _rx(specialty, 1, other)
    assert "steroid_long" not in _fired(specialty, ["dermatology"])


def test_a_visit_without_it_ends_the_run(specialty):
    cream, syrup = _drug(specialty, "Cream A", True), _drug(specialty, "Syrup", False)
    _number(specialty, "dermatology", "steroid_long", 5)
    _rx(specialty, 90, cream)
    _rx(specialty, 60, syrup)
    _rx(specialty, 30, cream)
    _rx(specialty, 1, cream)
    assert "steroid_long" not in _fired(specialty, ["dermatology"]), "29 days since the break, not 89"
    _rx(specialty, 0, syrup)
    from app.utils import marked_rx
    with specialty["app"].app_context():
        assert marked_rx.run(specialty["ids"]["child"]) is None, "stopped on the newest visit"


def test_one_prescription_is_not_a_run(specialty):
    cream = _drug(specialty, "Cream A", True)
    _number(specialty, "dermatology", "steroid_long", 0.1)
    _rx(specialty, 1, cream)
    assert "steroid_long" not in _fired(specialty, ["dermatology"])


def test_the_clinic_marks_a_product_in_the_drug_guide(specialty):
    from app.extensions import db
    from app.models import Drug

    did = _drug(specialty, "Cream A", False)
    boss = specialty["sign_in"]("boss")
    page = boss.get("/prescriptions/drugs?q=Cream").get_data(as_text=True)
    assert f'data-potent-mark="{did}"' in page
    boss.post(f"/prescriptions/drugs/{did}/edit", data={"trade_name": "Cream A", "is_active": "1",
                                                         "potent_topical_steroid": "1"})
    with specialty["app"].app_context():
        assert db.session.get(Drug, did).potent_topical_steroid is True
    assert f'data-potent="{did}"' in boss.get("/prescriptions/drugs?q=Cream").get_data(as_text=True)


def test_the_visit_says_which_and_since_when(specialty):
    from app.extensions import db
    from app.models import Setting, User

    cream = _drug(specialty, "Cream A", True)
    _number(specialty, "dermatology", "steroid_long", 4)
    _rx(specialty, 60, cream)
    _rx(specialty, 2, cream)
    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "dermatology"
        db.session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-kept-on="2"' in page and "Cream A" in page
