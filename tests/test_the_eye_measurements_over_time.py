"""القياسات عبر الزيارات في لوح العيون — صاحب العيادة (٩ ديسمبر ٢٠٢٦): «محتاجين
يقارن بين القياسات … النظر يتحسن بيسوء كل اد ايه ثابت فى خلال الفترة».

Acuity in lines (a better line is better); the spherical equivalent and the
axial length as the change, its rate a year and the side it moved to — no
verdict on a sign, and «unchanged» only for a figure that did not move.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401


def _visit(c, days_ago, **values):
    from app.models import Measurement, Visit
    from app.utils.clock import local_today

    with c["app"].app_context():
        db = c["db"]
        if days_ago == 0:
            vid = c["ids"]["visit"]
        else:
            v = Visit(patient_id=c["ids"]["child"], doctor_id=c["ids"]["doctor"],
                      visit_date=local_today() - timedelta(days=days_ago), status="completed")
            db.session.add(v)
            db.session.flush()
            vid = v.id
        for code, val in values.items():
            num, text = (None, val) if isinstance(val, str) else (val, None)
            db.session.add(Measurement(patient_id=c["ids"]["child"], visit_id=vid, code=code,
                                       value_num=num, value_text=text, panel="ophthalmology",
                                       recorded_at=datetime.utcnow() - timedelta(days=days_ago)))
        db.session.commit()


def _trend(c):
    from app.utils import eyes
    from app.utils.clock import local_today

    with c["app"].app_context():
        return eyes.trend(c["ids"]["child"], local_today())


def test_one_visit_is_not_a_trend(specialty):
    _visit(specialty, 0, va_right="6/9", refraction_sph_r=-1.0)
    assert _trend(specialty) is None


def test_acuity_in_lines_and_se_with_its_rate(specialty):
    _visit(specialty, 365, va_right="6/18", refraction_sph_r=-1.0, refraction_cyl_r=-0.5, axial_length_r=23.0)
    _visit(specialty, 180, va_right="6/12", refraction_sph_r=-1.5)
    _visit(specialty, 0, va_right="6/9", refraction_sph_r=-2.0, refraction_cyl_r=-0.5, axial_length_r=23.4)
    t = _trend(specialty)
    assert len(t["rows"]) == 3
    assert t["r"]["va"]["lines"] == 2, "6/18 → 6/9 is two lines up the chart"
    se = t["r"]["se"]
    assert (se["from"], se["to"], se["change"], se["days"]) == (-1.25, -2.25, -1.0, 365)
    assert se["per_year"] == -1.0
    al = t["r"]["al"]
    assert al["change"] == 0.4 and al["per_year"] == 0.4
    assert t["l"] == {"va": None, "se": None, "al": None}


def test_worse_acuity_and_unchanged(specialty):
    _visit(specialty, 200, va_left="6/6", refraction_sph_l=1.0)
    _visit(specialty, 0, va_left="6/12", refraction_sph_l=1.0)
    t = _trend(specialty)
    assert t["l"]["va"]["lines"] == -2 and t["l"]["se"]["change"] == 0


def test_not_measured_is_not_a_reading(specialty):
    _visit(specialty, 100, va_right="6/12")
    _visit(specialty, 0, va_right="لم تُقَس")
    assert _trend(specialty) is None or _trend(specialty)["r"]["va"] is None


def test_the_panel_shows_it(specialty):
    from app.extensions import db
    from app.models import Setting, User

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "ophthalmology"
        db.session.commit()
    _visit(specialty, 365, va_right="6/18", refraction_sph_r=-1.0)
    _visit(specialty, 0, va_right="6/9", refraction_sph_r=-2.0)
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-eyes-trend="2"' in page and 'data-trend-va="2"' in page and 'data-trend-se="-1.0"' in page
    assert "-1.00 D</bdi>" in page and "data-trend-table" in page
