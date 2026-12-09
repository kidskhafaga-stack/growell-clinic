"""لوح الأمراض المعدية بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN
(٩ ديسمبر ٢٠٢٦). He said «الاتنين»:

* «تاريخ بداية الحمى»، and «عدد أيام الحمى» worked out from it — the first
  day is day 1, the way Kawasaki fever is counted (AHA 2017); a figure typed
  by hand stays when no date is written;
* «مخالطة درن ومفيش فحص» made live: the newest «مخالطة حالة معروفة» says
  «درن» and no tuberculin skin test or IGRA was asked for, on or after the day
  the contact was written down. Any request clears it, answered or not.
"""
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _reading, specialty  # noqa: E402,F401


# --------------------------------------------------------- days of fever --
def test_the_first_day_of_fever_is_day_one():
    from app.utils import days_from

    on = date(2026, 12, 9)
    assert days_from.work_out("2026-12-09", on) == 1
    assert days_from.work_out("2026-12-05", on) == 5
    assert days_from.work_out("2026-12-10", on) is None, "a start after the visit"
    assert days_from.work_out("", on) is None and days_from.work_out("x", on) is None


def test_the_catalogue_asks_for_it():
    from app.utils import days_from, panels

    fields = panels.field_map("infectious")
    assert fields["fever_start_date"]["type"] == "date"
    assert days_from.fields_asking(["infectious"])["fever_days"][0] == "infectious"


def _setup(c):
    from app.extensions import db
    from app.models import Setting, User

    with c["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, c["ids"]["doctor"]).specialty_panels = "infectious"
        db.session.commit()


def _visit_date(c):
    from app.models import Visit

    with c["app"].app_context():
        return c["db"].session.get(Visit, c["ids"]["visit"]).visit_date


def _days_on_record(c):
    from app.models import Measurement

    with c["app"].app_context():
        row = Measurement.query.filter_by(visit_id=c["ids"]["visit"], code="fever_days").first()
        return row and row.value_num


def test_saving_the_start_works_out_the_days(specialty):
    _setup(specialty)
    start = _visit_date(specialty) - timedelta(days=4)
    doc = specialty["sign_in"]("doc")
    doc.post(f"/visits/{specialty['ids']['visit']}/record",
             data={"m_fever_start_date": start.isoformat(), "m_fever_days": "2"})
    assert _days_on_record(specialty) == 5, "the date wins over a stale typed figure"


def test_without_a_date_the_typed_figure_stays(specialty):
    _setup(specialty)
    doc = specialty["sign_in"]("doc")
    doc.post(f"/visits/{specialty['ids']['visit']}/record", data={"m_fever_days": "3"})
    assert _days_on_record(specialty) == 3


def test_the_screen_works_it_out_as_the_date_is_picked(specialty):
    _setup(specialty)
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'name="m_fever_start_date"' in page
    assert 'data-days-from="fever_start_date"' in page


# ------------------------------------------------ TB contact, no test --
def _order(c, code, days_ago=0):
    from app.models import Investigation, VisitInvestigation

    with c["app"].app_context():
        inv = Investigation.query.filter_by(code=code).first()
        if inv is None:
            inv = Investigation(code=code, name_ar=code, kind="lab")
            c["db"].session.add(inv)
            c["db"].session.flush()
        c["db"].session.add(VisitInvestigation(
            visit_id=c["ids"]["visit"], patient_id=c["ids"]["child"], investigation_id=inv.id,
            kind="lab", name=inv.name_ar,
            created_at=datetime.utcnow() - timedelta(days=days_ago)))
        c["db"].session.commit()


def test_a_tb_contact_with_no_test_asked_for_rings(specialty):
    _reading(specialty, "contact_history", text="درن", days_ago=3)
    assert "contact_untraced" in _fired(specialty, ["infectious"]), "no number needed"


def test_another_contact_does_not(specialty):
    _reading(specialty, "contact_history", text="جدري مائي", days_ago=3)
    assert "contact_untraced" not in _fired(specialty, ["infectious"])
    _reading(specialty, "contact_history", text="درن", days_ago=10)
    _reading(specialty, "contact_history", text="لا يوجد", days_ago=1)
    assert "contact_untraced" not in _fired(specialty, ["infectious"]), "the newest answer is read"


@pytest.mark.parametrize("code", ["tst", "igra"])
def test_a_test_asked_for_after_it_clears_it(specialty, code):
    _reading(specialty, "contact_history", text="درن", days_ago=3)
    _order(specialty, code, days_ago=1)
    assert "contact_untraced" not in _fired(specialty, ["infectious"])


def test_a_test_from_before_the_contact_does_not(specialty):
    _reading(specialty, "contact_history", text="درن", days_ago=3)
    _order(specialty, "tst", days_ago=200)
    assert "contact_untraced" in _fired(specialty, ["infectious"])


def test_another_test_does_not_clear_it(specialty):
    _reading(specialty, "contact_history", text="درن", days_ago=3)
    _order(specialty, "cbc", days_ago=1)
    assert "contact_untraced" in _fired(specialty, ["infectious"])


def test_the_two_tests_are_on_the_starter_list():
    from app.utils import investigations

    codes = {row[0] for row in investigations.COMMON_INVESTIGATIONS}
    assert {"tst", "igra"} <= codes
