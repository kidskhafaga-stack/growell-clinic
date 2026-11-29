"""لوح قلب الأطفال بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٢٨ نوفمبر ٢٠٢٦).

He ticked, from the cardiologist's list: the four-limb and pre/post-ductal
differences (already shown on the panel — the plan had them as «لسه»), where
the saturation reading came from, an INR range, the child's state each
visit, the target saturation and endocarditis prophylaxis, and body surface
area by **both** published formulas, the doctor choosing.

* the new choices are on the panel; the states the doctor decides each visit
  do not carry over, the ones that last offer «same as last time»;
* BSA by Mosteller or Haycock, each with its source; both when none chosen;
* «INR خارج المدى» fires on a band — a low and a high, both the clinic's —
  and a low without a high is still waiting;
* «التشبّع تحت الرقم» compares with this child's target when the doctor
  wrote one, without waiting for the clinic's single figure;
* the dentist's «وقاية قبل الخلع» reads the cardiologist's answer.
"""
import math
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _number, _reading, specialty  # noqa: E402,F401


def _field(code):
    from app.utils import panels

    return next(f for f in panels.panel("cardiology")["fields"] if f["code"] == code)


# --------------------------------------------------------------- the panel --
def test_the_new_choices_are_on_the_panel():
    from app.utils import panels

    assert _field("status_today")["options"] == ["مستقر", "بيتدهور", "مرشح لتدخل", "متابعة بعد تدخل"]
    assert not panels.carries(_field("status_today")), "decided each visit"
    assert not panels.carries(_field("vs_last_visit")) and not panels.carries(_field("echo_vs_previous"))
    assert panels.carries(_field("treatment_stage")) and panels.carries(_field("defect_state")), \
        "they last until changed — «same as last time» on the doctor's press"
    assert _field("spo2_source")["options"][1] == "من تقرير مستشفى الولادة"
    assert _field("spo2_report_date")["show_if"] == {"code": "spo2_source", "in": ["من تقرير مستشفى الولادة"]}
    assert _field("bsa_formula")["options"] == ["Mosteller", "Haycock"]
    assert _field("endocarditis_prophylaxis")["options"] == ["نعم", "لأ", "لسه ما اتحددش"]
    assert _field("spo2_target")["type"] == "number"


# -------------------------------------------------------------------- BSA --
def test_body_surface_area_by_the_chosen_formula():
    from app.utils import cardio

    both = {b["formula"]: b for b in cardio.bsa(10, 80)}
    assert both["Mosteller"]["m2"] == round(math.sqrt(10 * 80 / 3600), 2)
    assert both["Haycock"]["m2"] == round(0.024265 * 10 ** 0.5378 * 80 ** 0.3964, 2)
    assert "1987" in both["Mosteller"]["source"] and "1978" in both["Haycock"]["source"]
    assert [b["formula"] for b in cardio.bsa(10, 80, "Haycock")] == ["Haycock"]
    assert cardio.bsa(10, None) == [] and cardio.bsa(None, 80) == []


def test_the_visit_page_shows_it(specialty):
    from app.extensions import db
    from app.models import Measurement, Setting, User, Visit, VitalSigns

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        doc = db.session.get(User, specialty["ids"]["doctor"])
        doc.specialty_panels = "cardiology"
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        db.session.add(VitalSigns(visit_id=visit.id, weight_kg=10, height_cm=80))
        db.session.add(Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                                   code="bsa_formula", value_text="Mosteller",
                                   panel="cardiology", recorded_at=datetime.utcnow()))
        db.session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert "data-bsa" in page and 'data-bsa-formula="Mosteller"' in page
    assert 'data-bsa-formula="Haycock"' not in page, "the doctor chose one"
    assert "0.47 m²" in page
    assert 'data-pchips="status_today"' in page and 'data-field="spo2_target"' in page


# ------------------------------------------------------------- INR band --
def test_the_inr_alert_takes_a_band(specialty, monkeypatch):
    from app.utils import panel_alerts

    boss = specialty["sign_in"]("boss")
    boss.post("/panels/alerts/set", data={"panel_key": "cardiology", "alert_code": "inr_out",
                                          "threshold": "2", "is_active": "1"})
    reading = {"v": 3.5}
    real = panel_alerts.measure
    monkeypatch.setattr(panel_alerts, "measure", lambda pid, w: (
        (reading["v"], datetime.utcnow()) if w.get("of") == "inr" else real(pid, w)))
    assert "inr_out" not in _fired(specialty, ["cardiology"]), "a low without a high is not a band"
    with specialty["app"].app_context():
        assert panel_alerts.waiting(["cardiology"]).get("overdue", 0) >= 1
    page = boss.get("/panels/alerts").get_data(as_text=True)
    assert "data-threshold-high" in page
    boss.post("/panels/alerts/set", data={"panel_key": "cardiology", "alert_code": "inr_out",
                                          "threshold": "2", "threshold_high": "3", "is_active": "1"})
    assert "inr_out" in _fired(specialty, ["cardiology"])
    reading["v"] = 2.5
    assert "inr_out" not in _fired(specialty, ["cardiology"])
    reading["v"] = 1.6
    assert "inr_out" in _fired(specialty, ["cardiology"])


# ---------------------------------------------------- this child's target --
def test_the_saturation_alert_reads_this_childs_target(specialty):
    from app.extensions import db
    from app.models import Visit, VitalSigns

    with specialty["app"].app_context():
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        db.session.add(VitalSigns(visit_id=visit.id, spo2=82))
        db.session.commit()
    assert "spo2_low" not in _fired(specialty, ["cardiology"]), "no figure anywhere: nothing fires"
    _reading(specialty, "spo2_target", num=85)
    assert "spo2_low" in _fired(specialty, ["cardiology"]), "the doctor's figure for this child"
    _reading(specialty, "spo2_target", num=80)
    assert "spo2_low" not in _fired(specialty, ["cardiology"]), "the newest target is the one"


def test_a_clinic_figure_still_works_without_a_target(specialty):
    from app.extensions import db
    from app.models import Visit, VitalSigns

    with specialty["app"].app_context():
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        db.session.add(VitalSigns(visit_id=visit.id, spo2=90))
        db.session.commit()
    _number(specialty, "cardiology", "spo2_low", 92)
    assert "spo2_low" in _fired(specialty, ["cardiology"])


# ---------------------------------------------------- the dentist reads it --
def test_the_dentist_is_told_from_the_cardiologists_answer(specialty):
    assert "heart_defect_prophylaxis" not in _fired(specialty, ["dentistry"])
    _reading(specialty, "endocarditis_prophylaxis", text="لأ")
    assert "heart_defect_prophylaxis" not in _fired(specialty, ["dentistry"])
    _reading(specialty, "endocarditis_prophylaxis", text="نعم")
    assert "heart_defect_prophylaxis" in _fired(specialty, ["dentistry"])
    assert "heart_defect_prophylaxis" not in _fired(
        specialty, ["dentistry"], patient_id=specialty["ids"]["other_child"]), "another child's answer"


# ------------------------------------------- the rest of the list (29 Nov) --
def test_the_rest_of_the_list_is_on_the_panel():
    """The owner ticked the examination, the intervention and after it, the
    implanted device and arrhythmia; the coronary Z-score waits for its two
    papers and the penicillin and Z-score boxes stay shown."""
    from app.utils import panels

    assert _field("murmur_grade")["options"][0] == "مفيش" and not panels.carries(_field("murmur_grade"))
    assert _field("liver_cm")["unit"] == "cm"
    assert _field("pulses")["options"] == ["متساوي في الأربع أطراف", "ضعيف في الرجلين"]
    assert panels.carries(_field("intervention_type")) and panels.carries(_field("implanted_device"))
    for code in ("intervention_priority", "intervention_target_date", "intervention_delay_reason"):
        assert "مفيش" not in _field(code)["show_if"]["in"], code
    assert _field("ecg_documented")["options"] == ["اتوثقت بتخطيط", "ما اتوثقتش"]
    assert "show_if" not in _field("last_penicillin") and "show_if" not in _field("coronary_z")


def test_an_intervention_past_its_date_until_one_is_done(specialty):
    from datetime import timedelta

    from app.utils.clock import local_today

    _reading(specialty, "intervention_target_date",
             text=(local_today() - timedelta(days=3)).isoformat())
    assert "intervention_overdue" in _fired(specialty, ["cardiology"])
    _reading(specialty, "intervention_done_on", text=(local_today() - timedelta(days=1)).isoformat())
    assert "intervention_overdue" not in _fired(specialty, ["cardiology"])


def test_the_days_after_and_the_childs_implants(specialty):
    from datetime import timedelta

    from app.extensions import db
    from app.models import Setting, User
    from app.utils import cardio
    from app.utils.clock import local_today

    _reading(specialty, "intervention_done_on", text=(local_today() - timedelta(days=12)).isoformat())
    with specialty["app"].app_context():
        got = cardio.after_intervention(specialty["ids"]["child"], local_today())
        assert (got["days"], got["implants"]) == (12, [])
        assert cardio.after_intervention(specialty["ids"]["other_child"], local_today()) is None
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "cardiology"
        db.session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert "data-after-intervention" in page and "اليوم الـ 12" in page
