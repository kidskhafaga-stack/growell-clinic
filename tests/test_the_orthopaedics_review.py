"""لوح عظام الأطفال بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٩ ديسمبر
٢٠٢٦). The two questions, answered «الاتنين»:

* **a Cobb angle for each curve** — proximal thoracic, main thoracic and
  thoracolumbar/lumbar, the three regions of Lenke et al. 2001; the old box
  is now «the largest curve», worked out from them, so the readings already on
  file and the «Cobb rose» alert keep their meaning — and the alert now reads
  every curve and says which one moved;
* **the leg-length difference worked out from each leg** — the gap, always
  positive, with the shorter leg said in words; typed by hand when it was
  measured another way (blocks) and the two lengths are empty.

Arithmetic only: no threshold, no «significant».
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _number, _reading, specialty  # noqa: E402,F401


@pytest.fixture()
def ortho(specialty):
    from app.extensions import db
    from app.models import Setting, User

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "orthopaedics"
        db.session.commit()
    return specialty


def _rows(c):
    from app.models import Measurement

    with c["app"].app_context():
        return {m.code: m.value_num for m in Measurement.query.filter_by(visit_id=c["ids"]["visit"])}


def _save(c, **boxes):
    url = f"/visits/{c['ids']['visit']}/record"
    data = {"chief_complaint": "متابعة", "specialty_panel": "orthopaedics"}
    data.update({f"m_{k}": str(v) for k, v in boxes.items()})
    return c["sign_in"]("doc").post(url, data=data)


# ------------------------------------------------------------ arithmetic --
def test_the_arithmetic():
    from app.utils import from_boxes as fb

    assert fb.work_out("difference", [72.5, 70.0]) == 2.5
    assert fb.work_out("difference", [70.0, 72.5]) == 2.5, "always positive"
    assert fb.work_out("difference", [70.0, None]) is None, "one leg is not a difference"
    assert fb.shorter([72.5, 70.0]) == 1 and fb.shorter([70, 72.5]) == 0
    assert fb.shorter([70, 70]) is None
    assert fb.work_out("largest", [None, 34, 22]) == 34
    assert fb.work_out("largest", [None, None, None]) is None


def test_the_panel_has_each_leg_and_each_curve():
    from app.utils import panels

    fields = panels.field_map("orthopaedics")
    assert {"leg_length_r", "leg_length_l", "cobb_pt", "cobb_mt", "cobb_tll"} <= set(fields)
    assert fields["leg_length_diff"]["calc"] == "difference"
    assert fields["leg_length_diff"]["from"]["of"] == ["leg_length_r", "leg_length_l"]
    assert fields["cobb_angle"]["calc"] == "largest"
    assert fields["cobb_angle"]["from"]["of"] == ["cobb_pt", "cobb_mt", "cobb_tll"]


# ------------------------------------------------------------- the visit --
def test_the_visit_works_out_the_difference_and_says_the_shorter_leg(ortho):
    page = ortho["sign_in"]("doc").get(f"/visits/{ortho['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-from-boxes="difference:leg_length_r,leg_length_l"' in page
    assert 'data-from-boxes="largest:cobb_pt,cobb_mt,cobb_tll"' in page
    _save(ortho, leg_length_r=71, leg_length_l=73.5, leg_length_diff=9)
    rows = _rows(ortho)
    assert rows["leg_length_diff"] == 2.5, "what the page sent is not what is kept"
    page = ortho["sign_in"]("doc").get(f"/visits/{ortho['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-shorter="0"' in page and "الأقصر: طول الساق اليمنى" in page


def test_a_difference_typed_by_hand_stays(ortho):
    _save(ortho, leg_length_diff=1.5)
    assert _rows(ortho)["leg_length_diff"] == 1.5
    _save(ortho, leg_length_r=70, leg_length_diff=1.5)
    assert _rows(ortho)["leg_length_diff"] == 1.5, "one leg only: nothing to work from"


def test_the_largest_curve_is_worked_out(ortho):
    _save(ortho, cobb_mt=34, cobb_tll=22)
    rows = _rows(ortho)
    assert rows["cobb_angle"] == 34 and (rows["cobb_mt"], rows["cobb_tll"]) == (34, 22)


def test_one_box_typed_by_hand_stays(ortho):
    _save(ortho, cobb_angle=18)
    assert _rows(ortho)["cobb_angle"] == 18


# ------------------------------------------------------------ the alert --
def test_a_smaller_curve_that_rose_fires_and_is_named(ortho):
    from app.utils import panel_alerts

    _number(ortho, "orthopaedics", "cobb_progress", 5)
    _reading(ortho, "cobb_mt", num=40, days_ago=180)
    _reading(ortho, "cobb_angle", num=40, days_ago=180)
    _reading(ortho, "cobb_tll", num=15, days_ago=180)
    _reading(ortho, "cobb_mt", num=41, days_ago=2)
    _reading(ortho, "cobb_angle", num=41, days_ago=2)
    _reading(ortho, "cobb_tll", num=24, days_ago=2)
    assert "cobb_progress" in _fired(ortho, ["orthopaedics"]), "the lumbar curve rose 9°"
    with ortho["app"].app_context():
        got = panel_alerts._moved(ortho["ids"]["child"],
                                  {"source": "panel", "of": "cobb_pt,cobb_mt,cobb_tll,cobb_angle", "when": "rise"}, 5)
    assert got["of"] == "cobb_tll" and (got["from"], got["to"]) == (15, 24)


def test_the_screen_says_which_curve_moved(ortho):
    _number(ortho, "orthopaedics", "cobb_progress", 5)
    _reading(ortho, "cobb_tll", num=15, days_ago=180)
    _reading(ortho, "cobb_tll", num=24, days_ago=2)
    page = ortho["sign_in"]("doc").get(f"/visits/{ortho['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-moved-of="cobb_tll"' in page and "15.0 → 24.0" in page


def test_the_old_single_box_still_counts(ortho):
    _number(ortho, "orthopaedics", "cobb_progress", 5)
    _reading(ortho, "cobb_angle", num=20, days_ago=180)
    _reading(ortho, "cobb_angle", num=28, days_ago=2)
    assert "cobb_progress" in _fired(ortho, ["orthopaedics"])
