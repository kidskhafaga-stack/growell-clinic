"""«الدرجة ما اتحسنتش بعد جلستين» — the developmental panel, by the clinic's
own table.

The owner, 10 Dec 2026: «نُبقي التنبيه … لا نفعّل التنبيه إلا بعد تحديد مقياس
التقييم المستخدم، واتجاه التحسن، والحد الأدنى للتحسن ذي الدلالة. لا نفترض أن
كل انخفاض أو ارتفاع في الدرجات يعني تحسناً … ويكون التنبيه قابلاً للضبط حسب
نوع برنامج التأهيل».

What is held:

* the program ships no row; without one the alert is silent, and the table
  is the administrator's;
* a row missing the scale, the direction or the smallest change is not kept;
* the baseline is the score on or before «تاريخ بداية الجلسات», and each
  later visit with a score is one session;
* «better» is the clinic's direction — the same scores fire for one and not
  for the other;
* fewer sessions than the row asks, no start date or no baseline: silent;
* a programme's own row wins over the general one wherever it sits, and a
  row for another programme does not touch this child;
* the visit says the two scores, their days and the row;
* until a row is written it counts as waiting for the admin, and readings
  of one day without a visit are one session.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401


@pytest.fixture()
def dev(specialty):
    from app.extensions import db
    from app.models import Setting, User

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "developmental"
        db.session.commit()
    return specialty


def _put(c, code, text=None, num=None, days_ago=0):
    from app.models import Measurement

    with c["app"].app_context():
        c["db"].session.add(Measurement(
            patient_id=c["ids"]["child"], code=code, panel="developmental",
            value_text=text, value_num=num,
            recorded_at=datetime.utcnow() - timedelta(days=days_ago, hours=1)))
        c["db"].session.commit()


def _start(c, days_ago, programme=None):
    from app.utils.clock import local_date

    with c["app"].app_context():
        day = local_date(datetime.utcnow() - timedelta(days=days_ago, hours=1))
    _put(c, "rehab_start", text=day.isoformat(), days_ago=days_ago)
    if programme:
        _put(c, "rehab_programme", text=programme, days_ago=days_ago)


def _scores(c, *pairs):
    for days_ago, value in pairs:
        _put(c, "therapy_score", num=value, days_ago=days_ago)


def _table(c, rows, who="boss"):
    form = {"n": str(len(rows))}
    for i, r in enumerate(rows):
        for k, v in r.items():
            form[f"{k}_{i}"] = str(v)
    return c["sign_in"](who).post("/panels/dev-progress", data=form)


ROW = {"scale": "therapy_score", "better": "higher", "min_change": 5}


def _fires(c):
    return "no_improvement" in _fired(c, ["developmental"])


def test_no_row_ships_and_the_alert_is_silent_without_one(dev):
    from app.utils import dev_progress

    with dev["app"].app_context():
        assert dev_progress.rows() == []
    _start(dev, 60)
    _scores(dev, (60, 10), (40, 10), (20, 10))
    assert not _fires(dev)

    admin = dev["sign_in"]("boss")
    page = admin.get("/panels/dev-progress")
    assert page.status_code == 200
    assert "data-dev-progress-empty" in page.get_data(as_text=True)
    assert "data-to-dev-progress" in admin.get("/panels/alerts").get_data(as_text=True)
    assert dev["sign_in"]("doc").get("/panels/dev-progress").status_code in (302, 403)
    resp = _table(dev, [ROW], who="doc")
    assert resp.status_code in (302, 403)
    with dev["app"].app_context():
        assert dev_progress.rows() == []


def test_a_row_without_scale_direction_or_change_is_not_kept(dev):
    from app.models import ActivityLog
    from app.utils import dev_progress

    _table(dev, [{"scale": "therapy_score", "min_change": 5},
                 {"scale": "therapy_score", "better": "lower"},
                 {"better": "lower", "min_change": 3},
                 {"scale": "not_a_box", "better": "lower", "min_change": 3},
                 dict(ROW, programme="  تخاطب "),
                 {"scale": "mchat", "better": "lower", "min_change": 2, "sessions": 4}])
    with dev["app"].app_context():
        kept = dev_progress.rows()
        assert kept == [dict(ROW, min_change=5.0, sessions=2, programme="تخاطب"),
                        {"scale": "mchat", "better": "lower", "min_change": 2.0, "sessions": 4}]
        assert ActivityLog.query.filter_by(action="dev_progress_saved").count() == 1


def test_two_sessions_without_the_change_fire_with_the_scores(dev):
    _table(dev, [ROW])
    _start(dev, 60)
    _scores(dev, (61, 10), (40, 12))
    assert not _fires(dev), "one session is not two"
    _scores(dev, (20, 13))
    assert _fires(dev)

    from app.utils import dev_progress

    with dev["app"].app_context():
        got = dev_progress.check(dev["ids"]["child"])
    assert (got["base"], got["now"], got["sessions"], got["row"]) == (10, 13, 2, 1)
    assert got["change"] == 3


def test_enough_change_is_quiet(dev):
    _table(dev, [ROW])
    _start(dev, 60)
    _scores(dev, (60, 10), (40, 13), (20, 15))
    assert not _fires(dev)


def test_better_is_the_clinics_direction(dev):
    _start(dev, 60)
    _scores(dev, (60, 20), (40, 17), (20, 12))
    _table(dev, [ROW])  # higher is better: 20 → 12 is worse
    assert _fires(dev)
    _table(dev, [dict(ROW, better="lower")])  # lower is better: 8 points down
    assert not _fires(dev)


def test_no_start_or_no_baseline_is_silent(dev):
    _table(dev, [ROW])
    _scores(dev, (60, 10), (40, 10), (20, 10))
    assert not _fires(dev), "no start date"
    _start(dev, 70)
    assert not _fires(dev), "no score on or before the start"


def test_the_programmes_own_row_wins_and_another_programme_is_left_alone(dev):
    _start(dev, 60, programme="تخاطب")
    _scores(dev, (60, 10), (40, 12), (20, 13))
    _table(dev, [dict(ROW, programme="علاج وظيفي", min_change=1)])
    assert not _fires(dev), "a row for another programme"
    _table(dev, [dict(ROW, programme="تخاطب", min_change=2), ROW])
    assert not _fires(dev), "its own row, 3 ≥ 2"
    _table(dev, [ROW, dict(ROW, programme="تخاطب", min_change=2)])
    assert not _fires(dev), "the general row is first, but the programme's own is the one meant"
    _table(dev, [ROW, dict(ROW, programme="علاج وظيفي", min_change=1)])
    assert _fires(dev), "another programme's row: the general one, 3 < 5"


def test_the_visit_says_the_scores_and_the_row(dev):
    from app.extensions import db
    from app.models import Setting

    with dev["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.commit()
    _table(dev, [ROW])
    _start(dev, 60)
    _scores(dev, (60, 10), (40, 11), (20, 11))
    page = dev["sign_in"]("doc").get(f"/visits/{dev['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-dev-progress="therapy_score"' in page
    assert 'data-dev-progress-row="1"' in page
    assert "درجة تقييم الجلسة" in page


def test_it_counts_as_waiting_until_the_clinic_writes_a_row(dev):
    from app.utils import panel_alerts

    with dev["app"].app_context():
        before = panel_alerts.waiting(["developmental"]).get("trend", 0)
    assert before >= 1, "silent with no table — the admin is told it waits"
    _table(dev, [ROW])
    with dev["app"].app_context():
        assert panel_alerts.waiting(["developmental"]).get("trend", 0) == before - 1


def test_two_readings_of_one_day_without_a_visit_are_one_session(dev):
    _table(dev, [ROW])
    _start(dev, 60)
    _scores(dev, (61, 10), (20, 11))
    _put(dev, "therapy_score", num=12, days_ago=20)   # same day, a correction
    assert not _fires(dev), "one day is one session, not two"
    _scores(dev, (10, 12))
    assert _fires(dev)
