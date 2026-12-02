"""لوح متابعة حديثي الولادة والخُدَّج بعد مراجعة صاحب العيادة —
SPECIALTY_REVIEW_PLAN (٢ ديسمبر ٢٠٢٦). He approved all four; three are here,
Fenton waits for its LMS tables:

* the ages: chronological, gestation at birth, postmenstrual, and corrected
  for a child born before 37 weeks — said with where Fenton 2013 ends
  (50 weeks postmenstrual; WHO at the corrected age after it);
* weight gain in g/kg/day by the exponential model only — Patel 2005 as
  printed in J Perinatol 2009 (PMC2767524): GV = 1000 × ln(Wn/W1)/(Dn − D1);
* feeding in ml/kg/day from the 24-hour milk total and the visit's weight.
"""
import math
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401


class _Child:
    def __init__(self, born, weeks=None, days=0):
        self.date_of_birth = born
        self.gestation_total_days = None if weeks is None else weeks * 7 + days


# ------------------------------------------------------------- the ages --
def test_a_preterm_childs_ages():
    from app.utils import neonatal

    on = date(2026, 12, 2)
    a = neonatal.ages(_Child(on - timedelta(days=84), 28, 3), on)
    assert a["age_wd"] == (12, 0) and a["ga"] == (28, 3)
    assert a["pma"] == (40, 3), "28+3 plus 12 weeks"
    c = a["corrected"]
    assert c["days_early"] == 280 - 199 and c["days"] == 84 - 81 and c["wd"] == (0, 3)
    assert a["fenton"] == "on"


def test_before_the_due_date_and_past_fenton():
    from app.utils import neonatal

    on = date(2026, 12, 2)
    a = neonatal.ages(_Child(on - timedelta(days=30), 30), on)
    assert a["corrected"]["before_term_days"] == 40, "70 days early, 30 days old"
    assert a["pma"] == (34, 2) and a["fenton"] == "on"
    a = neonatal.ages(_Child(on - timedelta(days=120), 30), on)
    assert a["pma"] == (47, 1) and a["fenton"] == "on"
    a = neonatal.ages(_Child(on - timedelta(days=150), 30), on)
    assert a["pma"] == (51, 3) and a["fenton"] == "after", "Fenton runs to 50 weeks"


def test_a_term_child_and_one_with_no_gestation():
    from app.utils import neonatal

    on = date(2026, 12, 2)
    a = neonatal.ages(_Child(on - timedelta(days=20), 39, 2), on)
    assert a["corrected"] is None and a["pma"] == (42, 1)
    a = neonatal.ages(_Child(on - timedelta(days=20)), on)
    assert a["ga"] is None and a["pma"] is None and a["corrected"] is None and a["fenton"] is None
    assert neonatal.ages(_Child(None), on) is None


# ---------------------------------------------------------- weight gain --
def test_the_exponential_model_as_printed():
    from app.utils import neonatal

    d1, d2 = date(2026, 11, 18), date(2026, 12, 2)
    gv = neonatal.gain_velocity(1.000, d1, 1.200, d2)
    assert gv == pytest.approx(1000 * math.log(1200 / 1000) / 14)
    assert round(gv, 2) == 13.02
    two_point = 1000 * (1200 - 1000) / (14 * (1200 + 1000) / 2)
    assert round(two_point, 2) == 12.99 and round(gv, 2) != round(two_point, 2), "the models are not mixed"
    assert neonatal.gain_velocity(1.2, d2, 1.3, d2) is None, "no interval, no rate"
    assert neonatal.gain_velocity(None, d1, 1.3, d2) is None


# ------------------------------------------------------------ feeding ----
def test_feeding_per_kg_per_day():
    from app.utils import per_kg_hour

    assert per_kg_hour.per_day(450, 3) == 150.0
    assert per_kg_hour.per_day(500, 3.2) == 156.2
    assert per_kg_hour.per_day(450, None) is None and per_kg_hour.per_day(None, 3) is None


# ------------------------------------------------------------ on screen --
@pytest.fixture()
def newborn(specialty):
    from app.extensions import db
    from app.models import GrowthRecord, Patient, Setting, User, Visit, VitalSigns

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "neonatology"
        visit = db.session.get(Visit, specialty["ids"]["visit"])
        child = db.session.get(Patient, specialty["ids"]["child"])
        child.date_of_birth = visit.visit_date - timedelta(days=84)
        child.gestation_weeks, child.gestation_days = 28, 3
        db.session.add(GrowthRecord(patient_id=child.id, record_date=visit.visit_date - timedelta(days=14),
                                    weight_kg=1.8))
        db.session.add(VitalSigns(visit_id=visit.id, weight_kg=2.1))
        db.session.commit()
    return specialty


def test_the_panel_shows_the_ages_and_the_gain(newborn):
    page = newborn["sign_in"]("doc").get(f"/visits/{newborn['ids']['visit']}/record").get_data(as_text=True)
    assert "data-neonatal" in page and 'data-neo-corrected="3"' in page and 'data-neo-fenton="on"' in page
    want = 1000 * math.log(2.1 / 1.8) / 14
    assert f'data-neo-gv="{want:.1f}"' in page and "PMC2767524" in page and "Fenton &amp; Kim" in page
    assert 'data-per-kg-hour="feed_total_ml_24h,"' in page


def test_the_visit_works_out_ml_per_kg_per_day(newborn):
    from app.models import Measurement

    url = f"/visits/{newborn['ids']['visit']}/record"
    newborn["sign_in"]("doc").post(url, data={"chief_complaint": "متابعة", "specialty_panel": "neonatology",
                                              "weight_kg": "2.1", "m_feed_total_ml_24h": "336",
                                              "m_feeding_volume": "99"})
    with newborn["app"].app_context():
        rows = {m.code: m.value_num for m in Measurement.query.filter_by(visit_id=newborn["ids"]["visit"])}
    assert rows["feeding_volume"] == 160.0 and rows["feed_total_ml_24h"] == 336
