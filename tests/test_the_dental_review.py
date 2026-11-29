"""لوح أسنان الأطفال بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٢٩ نوفمبر ٢٠٢٦).

He ticked the last fluoride application, dmft from the tooth chart and the
caries-risk assessment. The penicillin allergy was already checked on every
prescription (``utils/allergy.py``) and the prophylaxis before an extraction
came with the cardiology review. The caries-risk assessment waits for the
AAPD form itself — its items and how each is weighed are the form's, not ours.

* «آخر تطبيق فلورايد» is a date, and «ميعاد الفلورايد فات» runs from it after
  the months the clinic writes; with no date written it says nothing;
* dmft / DMFT are **counted from the chart**, tooth by tooth — decayed, then
  extracted, then filled — never typed beside it, with how they went.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _number, _reading, specialty  # noqa: E402,F401


def test_the_fluoride_alert_runs_from_the_date(specialty):
    from app.utils.clock import local_today

    _number(specialty, "dentistry", "fluoride_due", 6)
    assert "fluoride_due" not in _fired(specialty, ["dentistry"]), "no date written: nothing to count from"
    _reading(specialty, "last_fluoride_application", text=(local_today() - timedelta(days=250)).isoformat())
    assert "fluoride_due" in _fired(specialty, ["dentistry"])
    _reading(specialty, "last_fluoride_application", text=(local_today() - timedelta(days=30)).isoformat())
    assert "fluoride_due" not in _fired(specialty, ["dentistry"])


def _find(c, tooth, condition, on, surface="whole"):
    from app.models.dental import ToothFinding

    c["db"].session.add(ToothFinding(patient_id=c["ids"]["child"], tooth=tooth, surface=surface,
                                     condition=condition, found_on=on))


def test_dmft_is_counted_from_the_chart(clinic):
    from app.models.dental import chart_for, dmft, dmft_history

    with clinic["app"].app_context():
        first = date(2026, 3, 1)
        _find(clinic, 54, "caries", first, "O")
        _find(clinic, 55, "caries", first, "O")
        _find(clinic, 55, "caries", first, "M")      # one tooth, counted once
        _find(clinic, 64, "extracted", first)
        _find(clinic, 75, "filled", first, "O")
        _find(clinic, 85, "sealant", first, "O")     # not a filling
        _find(clinic, 36, "caries", first, "O")
        clinic["db"].session.commit()
        got = dmft(chart_for(clinic["ids"]["child"]))
        assert got["primary"] == {"d": 2, "m": 1, "f": 1, "total": 4}
        assert got["permanent"] == {"d": 1, "m": 0, "f": 0, "total": 1}

        later = date(2026, 9, 1)
        _find(clinic, 54, "filled", later, "O")       # decayed, then filled
        clinic["db"].session.commit()
        steps = dmft_history(clinic["ids"]["child"])
        assert [(s["on"], s["primary"]["total"], s["primary"]["d"], s["primary"]["f"]) for s in steps] == \
            [(first, 4, 2, 1), (later, 4, 1, 2)]
        assert dmft_history(clinic["ids"]["child"], upto=date(2026, 5, 1))[-1]["on"] == first


def test_the_visit_page_shows_it(clinic):
    from app.models import Setting
    from app.utils.clock import local_today

    with clinic["app"].app_context():
        Setting.set("mod_enabled:dentistry", "1")
        _find(clinic, 54, "caries", local_today() - timedelta(days=40), "O")
        _find(clinic, 64, "caries", local_today() - timedelta(days=10), "O")
        clinic["db"].session.commit()
    page = clinic["sign_in"]("doc").get(f"/visits/{clinic['ids']['visit']}/record").get_data(as_text=True)
    assert "data-dmft" in page and "dmft 2" in page and "data-dmft-trend" in page
    assert "DMFT 0" in page


def test_no_dentistry_no_count(clinic):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("facility_configured", "1")
        Setting.set("mod_enabled:dentistry", "0")
        _find(clinic, 54, "caries", date(2026, 3, 1), "O")
        clinic["db"].session.commit()
    page = clinic["sign_in"]("doc").get(f"/visits/{clinic['ids']['visit']}/record").get_data(as_text=True)
    assert "data-dmft" not in page
