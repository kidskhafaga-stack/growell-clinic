"""روشتة النظارة — صاحب العيادة (٨–٩ ديسمبر ٢٠٢٦): «ورقة لوحدها، وزوّد PD وADD
ونوع العدسة … وممكن تضاف فى الروشته».

* a sheet of its own on the doctor's prescription layout, from this visit's
  eye panel: Sph, Cyl, Axis and ADD for each eye, PD, lens type and notes —
  the doctor's numbers as typed, nothing worked out;
* the same table on the medicines prescription only when the doctor chose
  «اطبع مقاس النظارة في الروشتة كمان» on the panel.
"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


@pytest.fixture()
def eyes(clinic):
    from app.extensions import db
    from app.models import Setting, User

    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "ophthalmology"
        db.session.commit()
    return clinic


def _write(c, **values):
    from app.models import Measurement

    with c["app"].app_context():
        for code, v in values.items():
            num, text = (None, v) if isinstance(v, str) else (v, None)
            c["db"].session.add(Measurement(patient_id=c["ids"]["child"], visit_id=c["ids"]["visit"],
                                            code=code, value_num=num, value_text=text,
                                            panel="ophthalmology", recorded_at=datetime.utcnow()))
        c["db"].session.commit()


GLASSES = dict(refraction_sph_r=-2.0, refraction_cyl_r=-0.75, refraction_axis_r=180,
               refraction_sph_l=1.25, add_r=1.5, add_l=1.5, pd_mm=56,
               lens_type="متعددة البؤر", lens_notes="بولي كربونيت")


def test_what_the_sheet_reads(eyes):
    from app.models import Visit
    from app.utils import glasses

    with eyes["app"].app_context():
        assert glasses.read(eyes["db"].session.get(Visit, eyes["ids"]["visit"])) is None
    _write(eyes, **GLASSES)
    with eyes["app"].app_context():
        g = glasses.read(eyes["db"].session.get(Visit, eyes["ids"]["visit"]))
    assert g["r"] == {"sph": -2.0, "cyl": -0.75, "axis": 180, "add": 1.5}
    assert g["l"] == {"sph": 1.25, "cyl": None, "axis": None, "add": 1.5}
    assert (g["pd"], g["lens"], g["notes"]) == (56, "متعددة البؤر", "بولي كربونيت")


def test_the_sheet_prints_as_written(eyes):
    _write(eyes, **GLASSES)
    doc = eyes["sign_in"]("doc")
    record = doc.get(f"/visits/{eyes['ids']['visit']}/record").get_data(as_text=True)
    assert "data-to-glasses" in record
    page = doc.get(f"/visits/{eyes['ids']['visit']}/glasses").get_data(as_text=True)
    assert "data-glasses-sheet" in page and 'data-glasses-eye="r"' in page
    for text in ("-2.00", "-0.75", "180°", "+1.25", "+1.50", "56 mm", "متعددة البؤر", "بولي كربونيت"):
        assert text in page, text


def test_no_sph_no_sheet_and_no_door(eyes):
    doc = eyes["sign_in"]("doc")
    assert "data-to-glasses" not in doc.get(f"/visits/{eyes['ids']['visit']}/record").get_data(as_text=True)
    page = doc.get(f"/visits/{eyes['ids']['visit']}/glasses").get_data(as_text=True)
    assert "data-glasses-empty" in page and "data-glasses-sheet" not in page


def _rx(c):
    from app.models import Prescription

    with c["app"].app_context():
        rx = Prescription(patient_id=c["ids"]["child"], visit_id=c["ids"]["visit"], doctor_id=c["ids"]["doctor"])
        c["db"].session.add(rx)
        c["db"].session.commit()
        return rx.id


def test_on_the_prescription_only_when_asked(eyes):
    _write(eyes, **GLASSES)
    rx_id = _rx(eyes)
    doc = eyes["sign_in"]("doc")
    assert "data-paper-glasses" not in doc.get(f"/prescriptions/{rx_id}").get_data(as_text=True)
    _write(eyes, glasses_on_rx="نعم")
    page = doc.get(f"/prescriptions/{rx_id}").get_data(as_text=True)
    assert "data-paper-glasses" in page and "-2.00" in page and "56 mm" in page


def test_the_block_can_be_moved_like_the_others():
    from app.models import RxPrintTemplate

    assert "glasses" in RxPrintTemplate.BLOCKS
    order = RxPrintTemplate.clean_order("glasses,meds")
    assert order.index("glasses") < order.index("meds") and sorted(order) == sorted(RxPrintTemplate.BLOCKS)
