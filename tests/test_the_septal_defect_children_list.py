"""«قايمة أطفال الفتحات» — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٨.

Every child with a defect on the heart panel, read from the engine the card
under the panel reads — so the list and the card cannot disagree. The late
first; filtered by defect, state, late and missing; the last weight's Z
beside the one before, from the growth chart's own arithmetic.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _put, _table, heart  # noqa: E402,F401


def _second_child(c, name="ليلى", days_old=2000):
    from app.models import Patient

    with c["app"].app_context():
        p = Patient(patient_number="CK-2", full_name=name, date_of_birth=date.today() - timedelta(days=days_old),
                    gender="female")
        c["db"].session.add(p)
        c["db"].session.commit()
        return p.id


def _put_for(c, pid, code, text=None, num=None, days_ago=0):
    from datetime import datetime

    from app.models import Measurement

    with c["app"].app_context():
        c["db"].session.add(Measurement(
            patient_id=pid, code=code, panel="cardiology", value_text=text, value_num=num,
            recorded_at=datetime.utcnow() - timedelta(days=days_ago)))
        c["db"].session.commit()


def _list(c, **kw):
    from app.utils import cardio_followup

    with c["app"].app_context():
        return [(r["patient"].id, r["late"], r["missing"]) for r in cardio_followup.children(**kw)]


def test_the_late_come_first_and_the_card_agrees(heart):
    from app.utils import cardio_followup

    _table(heart, [{"defects": ["VSD"], "months": 3}, {"defects": ["ASD"], "months": 12}])
    _put(heart, "defect_kind", text="VSD", days_ago=200)          # 3 months: late
    other = _second_child(heart)
    _put_for(heart, other, "defect_kind", text="ASD", days_ago=30)  # 12 months: not yet
    got = _list(heart)
    assert [g[0] for g in got] == [heart["ids"]["child"], other]
    assert got[0][1] and got[0][1] > 0 and got[1][1] is None
    with heart["app"].app_context():
        card = cardio_followup.late(heart["ids"]["child"])
    assert card["days"] == got[0][1], "the list and the card disagree"


def test_a_child_with_no_defect_is_not_on_it(heart):
    _put(heart, "ef_pct", num=60, days_ago=3)
    assert _list(heart) == []


def test_the_filters(heart):
    _table(heart, [{"defects": ["VSD"], "months": 3}, {"defects": ["ASD"], "months": 12}])
    _put(heart, "defect_kind", text="VSD", days_ago=200)
    _put(heart, "defect_state", text="اتصلح جراحة", days_ago=200)
    other = _second_child(heart)
    _put_for(heart, other, "defect_kind", text="ASD", days_ago=30)
    assert [g[0] for g in _list(heart, defect="ASD")] == [other]
    assert [g[0] for g in _list(heart, state="repaired")] == [heart["ids"]["child"]]
    assert [g[0] for g in _list(heart, state="unknown")] == [other]
    assert [g[0] for g in _list(heart, only="late")] == [heart["ids"]["child"]]


def test_an_archived_file_is_not_followed(heart):
    from app.models import Patient

    _put(heart, "defect_kind", text="VSD", days_ago=5)
    with heart["app"].app_context():
        heart["db"].session.get(Patient, heart["ids"]["child"]).is_active = False
        heart["db"].session.commit()
    assert _list(heart) == []


def test_the_weight_is_the_growth_chart_s_own(heart):
    from app.models import GrowthRecord, Patient
    from app.utils import cardio_followup, growth

    _put(heart, "defect_kind", text="VSD", days_ago=5)
    with heart["app"].app_context():
        pid = heart["ids"]["child"]
        for days, kg in ((120, 20.0), (10, 19.0)):
            heart["db"].session.add(GrowthRecord(patient_id=pid, weight_kg=kg,
                                                 record_date=date.today() - timedelta(days=days)))
        heart["db"].session.commit()
        row = cardio_followup.children()[0]
        w = row["weight"]
        patient = heart["db"].session.get(Patient, pid)
        rec = GrowthRecord.query.filter_by(patient_id=pid, weight_kg=19.0).one()
        z = next(r["z"] for r in growth.summarise(patient, rec) if r["indicator"] == "wfa")
    assert w["kg"] == 19.0 and w["z"] == z
    assert w["prev_z"] is not None and w["prev_z"] > w["z"]


def test_the_screen_its_doors_and_who_reaches_it(heart):
    _table(heart, [{"defects": ["VSD"], "months": 3}])
    _put(heart, "defect_kind", text="VSD", days_ago=200)
    doc = heart["sign_in"]("doc")
    page = doc.get("/panels/cardio-followup/children").get_data(as_text=True)
    assert f'data-cardio-kid="{heart["ids"]["child"]}"' in page
    assert "data-cardio-kid-late" in page
    # Doors: the rules screen and the card under the panel.
    assert "data-to-cardio-children" in doc.get("/panels/cardio-followup").get_data(as_text=True)
    assert "data-to-cardio-children" in doc.get(
        f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    # The administrator too; the desk not.
    assert heart["sign_in"]("boss").get("/panels/cardio-followup/children").status_code == 200
    assert heart["sign_in"]("desk").get("/panels/cardio-followup/children").status_code in (302, 403, 404)
    # Filtered by a value the screen does not know: ignored, not an error.
    assert doc.get("/panels/cardio-followup/children?defect=XYZ&only=zzz").status_code == 200


def test_a_clinic_without_the_panels_part_does_not_have_it(heart):
    from app.models import Setting

    with heart["app"].app_context():
        Setting.set("mod_enabled:panels", "0")
        heart["db"].session.commit()
    assert heart["sign_in"]("boss").get("/panels/cardio-followup/children").status_code == 404
