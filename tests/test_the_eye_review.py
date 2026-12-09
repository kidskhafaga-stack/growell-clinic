"""لوح عيون الأطفال بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٨ ديسمبر ٢٠٢٦).

He ticked all three, and chose that old readings are moved by the doctor:

* the refraction (Sph/Cyl/Axis), the pressure and the axial length for each
  eye on its own; the single boxes retired, their readings keep their name
  and the doctor moves each one to an eye — nothing is guessed;
* the spherical equivalent, Sph + Cyl/2, for each eye;
* «amblyopia not better»: the clinic's period in weeks from the patch start;
  the amblyopic eye's acuity on or before that day against its newest.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _number, _reading, specialty  # noqa: E402,F401


def test_the_spherical_equivalent():
    from app.utils import eyes

    assert eyes.spherical_equivalent(-2.0, -1.5) == -2.75
    assert eyes.spherical_equivalent(1.25, -0.5) == 1.0
    assert eyes.spherical_equivalent(-2.0, None) is None


def test_each_eye_has_its_own_boxes_and_the_old_ones_are_retired():
    import json

    from app.utils import panels

    path = os.path.join(os.path.dirname(__file__), "..", "app", "data", "specialty_panels.json")
    raw = {f["code"]: f for f in json.load(open(path, encoding="utf-8"))["panels"]["ophthalmology"]["fields"]}
    for old, (r, l) in {"refraction_sph": ("refraction_sph_r", "refraction_sph_l"),
                        "refraction_cyl": ("refraction_cyl_r", "refraction_cyl_l"),
                        "refraction_axis": ("refraction_axis_r", "refraction_axis_l"),
                        "iop": ("iop_r", "iop_l"),
                        "axial_length": ("axial_length_r", "axial_length_l")}.items():
        assert raw[old].get("retired") and r in raw and l in raw, old
    shown = {f["code"] for f in panels.panel("ophthalmology")["fields"]}
    assert "refraction_sph" not in shown and "iop_r" in shown, "retired is not asked"


# ------------------------------------------------------------ on screen --
def _visit_setup(c):
    from app.extensions import db
    from app.models import Setting, User

    with c["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, c["ids"]["doctor"]).specialty_panels = "ophthalmology"
        db.session.commit()


def _page(c):
    return c["sign_in"]("doc").get(f"/visits/{c['ids']['visit']}/record").get_data(as_text=True)


def test_the_panel_shows_each_eyes_se(specialty):
    _visit_setup(specialty)
    from app.models import Measurement

    with specialty["app"].app_context():
        for code, v in (("refraction_sph_r", -2.0), ("refraction_cyl_r", -1.5), ("refraction_sph_l", 1.25)):
            specialty["db"].session.add(Measurement(
                patient_id=specialty["ids"]["child"], visit_id=specialty["ids"]["visit"], code=code,
                value_num=v, panel="ophthalmology", recorded_at=datetime.utcnow()))
        specialty["db"].session.commit()
    page = _page(specialty)
    assert 'data-se="r"' in page and "-2.75 D" in page
    assert 'data-se="l"' not in page, "no Cyl for the left: no number"
    assert 'name="m_refraction_sph_r"' in page and 'name="m_refraction_sph"' not in page


def test_the_doctor_moves_an_old_reading_to_an_eye(specialty):
    from app.models import ActivityLog, Measurement

    _visit_setup(specialty)
    _reading(specialty, "iop", num=24)
    with specialty["app"].app_context():
        mid = Measurement.query.filter_by(code="iop").first().id
    page = _page(specialty)
    assert f'data-side-old-row="{mid}"' in page and f'id="side-move-{mid}-l"' in page
    doc = specialty["sign_in"]("doc")
    doc.post(f"/visits/{specialty['ids']['visit']}/side-reading/{mid}", data={"side": "x"})
    with specialty["app"].app_context():
        assert specialty["db"].session.get(Measurement, mid).code == "iop", "no such side"
    doc.post(f"/visits/{specialty['ids']['visit']}/side-reading/{mid}", data={"side": "l"})
    with specialty["app"].app_context():
        row = specialty["db"].session.get(Measurement, mid)
        assert (row.code, row.value_num) == ("iop_l", 24)
        assert ActivityLog.query.filter_by(action="side_reading_moved", entity_id=mid).count() == 1
    assert f'data-side-old-row="{mid}"' not in _page(specialty)
    doc.post(f"/visits/{specialty['ids']['visit']}/side-reading/{mid}", data={"side": "r"})
    with specialty["app"].app_context():
        assert specialty["db"].session.get(Measurement, mid).code == "iop_l", "moved once, not again"


def test_another_childs_reading_is_not_moved_from_here(specialty):
    from app.models import Measurement

    with specialty["app"].app_context():
        row = Measurement(patient_id=specialty["ids"]["other_child"], code="iop", value_num=30,
                          panel="ophthalmology", recorded_at=datetime.utcnow())
        specialty["db"].session.add(row)
        specialty["db"].session.commit()
        mid = row.id
    specialty["sign_in"]("doc").post(f"/visits/{specialty['ids']['visit']}/side-reading/{mid}",
                                     data={"side": "r"})
    with specialty["app"].app_context():
        assert specialty["db"].session.get(Measurement, mid).code == "iop"


# ----------------------------------------------------- the pressure alert --
def test_the_pressure_alert_reads_either_eye(specialty):
    _number(specialty, "ophthalmology", "iop_high", 21)
    _reading(specialty, "iop_r", num=16)
    _reading(specialty, "iop_l", num=26)
    assert "iop_high" in _fired(specialty, ["ophthalmology"])


def test_an_old_single_box_pressure_does_not_fire_it(specialty):
    _number(specialty, "ophthalmology", "iop_high", 21)
    _reading(specialty, "iop", num=30)
    assert "iop_high" not in _fired(specialty, ["ophthalmology"]), "which eye? moved first"


# ---------------------------------------------------- amblyopia not better --
def _va(c, code, text, days_ago):
    from app.models import Measurement, Visit
    from app.utils.clock import local_today

    with c["app"].app_context():
        db = c["db"]
        v = Visit(patient_id=c["ids"]["child"], doctor_id=c["ids"]["doctor"],
                  visit_date=local_today() - timedelta(days=days_ago), status="completed")
        db.session.add(v)
        db.session.flush()
        db.session.add(Measurement(patient_id=v.patient_id, visit_id=v.id, code=code, value_text=text,
                                   panel="ophthalmology",
                                   recorded_at=datetime.utcnow() - timedelta(days=days_ago)))
        db.session.commit()


def _patching(c, eye="اليسرى", weeks_ago=10):
    from app.utils.clock import local_today

    _va(c, "amblyopia_eye", eye, weeks_ago * 7)
    _va(c, "patch_start", (local_today() - timedelta(weeks=weeks_ago)).isoformat(), weeks_ago * 7)


def test_not_better_after_the_clinics_weeks(specialty):
    _patching(specialty)
    _va(specialty, "va_left", "6/24", 10 * 7)
    _va(specialty, "va_left", "6/24", 3)
    assert "amblyopia_stuck" not in _fired(specialty, ["ophthalmology"]), "no number: silent"
    _number(specialty, "ophthalmology", "amblyopia_stuck", 8)
    assert "amblyopia_stuck" in _fired(specialty, ["ophthalmology"])
    _number(specialty, "ophthalmology", "amblyopia_stuck", 12)
    assert "amblyopia_stuck" not in _fired(specialty, ["ophthalmology"]), "the period is not over"


def test_one_line_better_is_better(specialty):
    _patching(specialty)
    _va(specialty, "va_left", "6/24", 10 * 7)
    _va(specialty, "va_left", "6/18", 3)
    _number(specialty, "ophthalmology", "amblyopia_stuck", 8)
    assert "amblyopia_stuck" not in _fired(specialty, ["ophthalmology"])


def test_the_other_eye_does_not_count(specialty):
    _patching(specialty, eye="اليمنى")
    _va(specialty, "va_left", "6/24", 10 * 7)
    _va(specialty, "va_left", "6/24", 3)
    _number(specialty, "ophthalmology", "amblyopia_stuck", 8)
    assert "amblyopia_stuck" not in _fired(specialty, ["ophthalmology"]), "no reading of the right eye"


def test_not_measured_is_not_a_reading(specialty):
    _patching(specialty)
    _va(specialty, "va_left", "6/24", 10 * 7)
    _va(specialty, "va_left", "لم تُقَس", 3)
    _number(specialty, "ophthalmology", "amblyopia_stuck", 8)
    assert "amblyopia_stuck" not in _fired(specialty, ["ophthalmology"])
