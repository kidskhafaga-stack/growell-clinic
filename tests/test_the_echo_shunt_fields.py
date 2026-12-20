"""«الإيكو بيكمّل لوح القلب» — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٢.

The owner, 19 Dec 2026: «المفترض ان جهاز الايكو بيتربط من البرنامج برضه …
عشان بس ما نعملش حاجات مكررة ويبقى كله انتجريتد مع بعض».

So the shunt measurements went into the echo device's own template — the
existing devices and studies — and not into a second "echo" screen. A study's
«قطر الفتحة» joins the panel's «حجم الفتحة» through ``from_study``: shown
beside the box, drawn on its curve, never written into it.
"""
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_a_reading_is_drawn_against_its_date import _study, echo  # noqa: E402,F401
from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _put, heart  # noqa: E402,F401

SHUNT = ("قطر الفتحة", "اتجاه الشنت", "Qp:Qs", "فرق الضغط عبر الفتحة",
         "حواف الفتحة", "ضغط الشريان الرئوي المقدَّر", "LMCA", "LAD", "LCx", "RCA")


def _names(app, device_id):
    from app.extensions import db
    from app.models import MedicalDevice

    with app.app_context():
        dev = db.session.get(MedicalDevice, device_id)
        return [m.name for m in sorted(dev.measurements, key=lambda m: m.sort_order)]


def test_a_new_echo_is_seeded_with_the_shunt_fields(clinic):
    from app.extensions import db
    from app.models import MedicalDevice
    from app.utils.device_templates import seed_device_measurements

    with clinic["app"].app_context():
        dev = MedicalDevice(name="إيكو جديد", device_type="echo", is_active=True)
        db.session.add(dev)
        db.session.commit()
        seed_device_measurements(dev)
        db.session.commit()
        dev_id = dev.id
    names = _names(clinic["app"], dev_id)
    for n in SHUNT:
        assert n in names, n
    # The impression stays last: the report reads numbers, then the verdict.
    assert names.index("قطر الفتحة") < names.index("الانطباع")


def test_none_of_the_new_fields_carries_a_normal_range():
    """A coronary diameter is normal or not by the child's size (Z-score),
    and a defect has no normal size at all — a fixed range would print a
    verdict nobody measured."""
    from app.utils.device_templates import measurements_for

    for name, _en, _unit, low, high in measurements_for("echo"):
        if name in SHUNT:
            assert low is None and high is None, name


def test_an_older_echo_is_offered_only_what_it_lacks(echo):
    """The fixture's echo has EF and «الصمامات» of its own. The missing list
    leaves them out, and a field renamed in English still counts as there."""
    from app.extensions import db
    from app.models import DeviceMeasurement, MedicalDevice
    from app.utils.device_templates import missing_for

    with echo["app"].app_context():
        db.session.add(DeviceMeasurement(device_id=echo["device_id"],
                                         name="قطر العيب", name_en="Defect diameter"))
        db.session.commit()
        dev = db.session.get(MedicalDevice, echo["device_id"])
        missing = [f[0] for f in missing_for(dev)]
    assert "الكسر القذفي (EF)" not in missing
    assert "الصمامات" not in missing
    assert "قطر الفتحة" not in missing, "a renamed field was offered again"
    assert "LMCA" in missing


def test_the_button_appends_and_touches_nothing(echo):
    from app.extensions import db
    from app.models import DeviceMeasurement, MedicalDevice

    with echo["app"].app_context():
        ef = DeviceMeasurement.query.filter_by(device_id=echo["device_id"],
                                               name="الكسر القذفي (EF)").one()
        before = (ef.id, ef.unit, ef.normal_low, ef.normal_high, ef.sort_order)
    admin = echo["sign_in"]()
    page = admin.get(f"/settings/devices/{echo['device_id']}/measurements").get_data(as_text=True)
    assert "data-missing-fields" in page
    r = admin.post(f"/settings/devices/{echo['device_id']}/measurements",
                   data={"action": "add_missing"})
    assert r.status_code == 302
    names = _names(echo["app"], echo["device_id"])
    assert names[:2] == ["الكسر القذفي (EF)", "الصمامات"], "the clinic's own fields moved"
    for n in SHUNT:
        assert names.count(n) == 1, n
    with echo["app"].app_context():
        ef = db.session.get(DeviceMeasurement, before[0])
        assert (ef.id, ef.unit, ef.normal_low, ef.normal_high, ef.sort_order) == before
        dev = db.session.get(MedicalDevice, echo["device_id"])
        from app.utils.device_templates import missing_for
        assert missing_for(dev) == []
    # Pressed twice, nothing doubles; and the card is gone.
    admin.post(f"/settings/devices/{echo['device_id']}/measurements", data={"action": "add_missing"})
    assert _names(echo["app"], echo["device_id"]) == names
    page = admin.get(f"/settings/devices/{echo['device_id']}/measurements").get_data(as_text=True)
    assert "data-missing-fields" not in page


def test_a_desk_user_cannot_press_it(echo):
    desk = echo["sign_in"]("desk")
    desk.post(f"/settings/devices/{echo['device_id']}/measurements", data={"action": "add_missing"})
    assert len(_names(echo["app"], echo["device_id"])) == 2


def _with_shunt(echo):
    from app.extensions import db
    from app.models import MedicalDevice
    from app.utils.device_templates import add_missing

    with echo["app"].app_context():
        add_missing(db.session.get(MedicalDevice, echo["device_id"]))
        db.session.commit()


def test_the_echo_diameter_shows_beside_the_panel_s_size_box(echo):
    _with_shunt(echo)
    _study(echo["app"], echo["ids"]["child"], date(2026, 6, 5),
           {"قطر الفتحة": "6.5", "LAD": "2.1"}, echo["device_id"])

    from app.models import Measurement
    from app.utils import panels, series

    with echo["app"].app_context():
        last = series.last_study_readings(echo["ids"]["child"], panels.panel("cardiology"))
        assert last["defect_size_mm"]["value"] == 6.5
        assert last["lad_mm"]["value"] == 2.1
        # Beside the box, never in it.
        assert Measurement.query.filter_by(code="defect_size_mm").count() == 0

    # The doctor's own size a month earlier and the echo's join one curve.
    from datetime import datetime
    with echo["app"].app_context():
        echo["db"].session.add(Measurement(
            patient_id=echo["ids"]["child"], code="defect_size_mm", panel="cardiology",
            value_num=8.0, unit="mm", recorded_at=datetime(2026, 5, 1)))
        echo["db"].session.commit()
        curve = next(c for c in series.curves_for(echo["ids"]["child"])
                     if c["key"] == "panel:defect_size_mm")
        assert curve["sources"] == ["panel", "study"], curve["sources"]
        assert [p["value"] for p in curve["points"]] == [8.0, 6.5]


def test_the_engine_reads_the_size_but_a_size_alone_is_not_a_review(heart):
    """Linked to the echo now, the size box is like EF: writing it alone does
    not restart the interval. The newest size still reaches the rules."""
    from app.utils import cardio_followup

    _put(heart, "defect_kind", text="VSD", days_ago=40)
    _put(heart, "defect_size_mm", num=4.0, days_ago=40)
    _put(heart, "defect_size_mm", num=3.0, days_ago=2)
    with heart["app"].app_context():
        f = cardio_followup.facts(heart["ids"]["child"])
    assert f["kind"] == "VSD"
    assert f["size"] == 3.0, "the newest size did not reach the rules"
    assert (date.today() - f["last"]).days >= 39, "a size alone counted as a review"


def test_every_echo_link_has_the_same_unit_on_both_ends(clinic):
    """A curve's unit is part of its identity (series.curves_for): an echo
    «mm» and a panel box with no unit would draw two lines for one reading."""
    from app.utils import panels
    from app.utils.device_templates import measurements_for

    echo = {}
    for name, name_en, unit, _lo, _hi in measurements_for("echo"):
        echo[name.casefold()] = unit
        if name_en:
            echo[name_en.casefold()] = unit
    linked = 0
    with clinic["app"].test_request_context():
        for key, meta in panels.all_panels().items():
            for f in meta.get("fields", []):
                for n in f.get("from_study") or []:
                    if n.casefold() in echo:
                        linked += 1
                        assert (f.get("unit") or None) == (echo[n.casefold()] or None), \
                            (key, f["code"], n)
    assert linked >= 8
