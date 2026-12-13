"""رعاية الكنغر — مراجعة الحضّانة، ١٣ ديسمبر ٢٠٢٦ (HOSPITAL_PLAN «الحضانات»).

* A session is a start and an end, with who held the baby; a session nobody
  recorded live is written afterwards with both times, never overlapping.
* Minutes are per day of the clinic's calendar; past midnight splits.
* The board says «now» and «today»; the program sets no target.
"""
import os
import sys
from datetime import datetime, time, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from tests.test_the_umbilical_lines_are_two import nicu  # noqa: E402,F401


def _local(moment):
    from app.utils.clock import to_local

    return to_local(moment).strftime("%Y-%m-%dT%H:%M")


def _post(env, data):
    with env["app"].app_context():
        return env["sign_in"]("boss").post(f"/beds/stay/{env['stay']}/kangaroo",
                                           data=data, follow_redirects=True)


def _sessions(env):
    from app.models import KangarooSession

    with env["app"].app_context():
        return [(s.carer, s.started_at, s.stopped_at) for s in
                KangarooSession.query.order_by(KangarooSession.started_at).all()]


def _backdate_admission(env, days):
    from app.models import Admission

    with env["app"].app_context():
        stay = env["db"].session.get(Admission, env["stay"])
        stay.admitted_at = datetime.utcnow() - timedelta(days=days)
        env["db"].session.commit()


def test_started_then_ended_with_who_held_the_baby(nicu):
    _backdate_admission(nicu, 1)
    with nicu["app"].app_context():
        began = _local(datetime.utcnow() - timedelta(minutes=90))
    page = _post(nicu, {"action": "start", "carer": "father", "at": began}).get_data(as_text=True)
    assert "جلسة الكنغر بدأت" in page
    assert "data-kmc-on" in page and "الأب" in page
    again = _post(nicu, {"action": "start", "carer": "mother"}).get_data(as_text=True)
    assert "فيه جلسة شغالة" in again
    _post(nicu, {"action": "stop"})
    rows = _sessions(nicu)
    assert len(rows) == 1 and rows[0][0] == "father" and rows[0][2] is not None
    assert 88 <= (rows[0][2] - rows[0][1]).total_seconds() / 60 <= 92


def test_ending_with_nothing_running_is_refused(nicu):
    page = _post(nicu, {"action": "stop"}).get_data(as_text=True)
    assert "مفيش جلسة شغالة" in page


def test_a_session_written_afterwards_and_no_overlap(nicu):
    _backdate_admission(nicu, 1)
    with nicu["app"].app_context():
        a = datetime.utcnow() - timedelta(hours=6)
        b = datetime.utcnow() - timedelta(hours=4)
        fa, fb = _local(a), _local(b)
        fo1, fo2 = _local(a + timedelta(minutes=30)), _local(b + timedelta(minutes=30))
    page = _post(nicu, {"action": "record", "carer": "mother", "from": fa, "to": fb}).get_data(as_text=True)
    assert "الجلسة اتسجّلت" in page
    clash = _post(nicu, {"action": "record", "from": fo1, "to": fo2}).get_data(as_text=True)
    assert "داخل في جلسة متسجلة" in clash
    backwards = _post(nicu, {"action": "record", "from": fb, "to": fa}).get_data(as_text=True)
    assert "النهاية بعد البداية" in backwards
    blank = _post(nicu, {"action": "record", "from": fa}).get_data(as_text=True)
    assert "اكتب وقت البداية ووقت النهاية" in blank
    assert len(_sessions(nicu)) == 1


def test_a_session_before_admission_is_refused(nicu):
    with nicu["app"].app_context():
        a, b = _local(datetime.utcnow() - timedelta(days=3)), _local(datetime.utcnow() - timedelta(days=3, hours=-1))
    page = _post(nicu, {"action": "record", "from": a, "to": b}).get_data(as_text=True)
    assert "بعد الدخول" in page
    assert _sessions(nicu) == []


def test_minutes_per_clinic_day_and_past_midnight_splits(nicu):
    """22:00 → 01:30 by the clinic's clock is 120 minutes on one day and 90
    on the next; a 45-minute session the next afternoon adds to the second."""
    from app.models import Admission, KangarooSession
    from app.utils import kangaroo
    from app.utils.clock import local_today, to_utc

    with nicu["app"].app_context():
        day = local_today() - timedelta(days=2)
        stay = nicu["db"].session.get(Admission, nicu["stay"])
        stay.admitted_at = to_utc(datetime.combine(day - timedelta(days=1), time(8, 0)))
        for start, end in ((datetime.combine(day, time(22, 0)),
                            datetime.combine(day + timedelta(days=1), time(1, 30))),
                           (datetime.combine(day + timedelta(days=1), time(15, 0)),
                            datetime.combine(day + timedelta(days=1), time(15, 45)))):
            nicu["db"].session.add(KangarooSession(
                admission_id=stay.id, patient_id=stay.patient_id, carer="mother",
                started_at=to_utc(start), stopped_at=to_utc(end)))
        nicu["db"].session.commit()
        days = {d: (m, n) for d, m, n in kangaroo.by_day(stay)}
    assert days == {day: (120, 1), day + timedelta(days=1): (135, 2)}


def test_the_board_says_now_and_today(nicu):
    _backdate_admission(nicu, 1)
    with nicu["app"].app_context():
        began = _local(datetime.utcnow() - timedelta(minutes=30))
    _post(nicu, {"action": "start", "carer": "mother", "at": began})
    body = nicu["sign_in"]("boss").get("/nicu/").get_data(as_text=True)
    assert "data-board-kmc-on" in body and "كنغر دلوقتي" in body
    assert "data-board-kmc" in body and "كنغر النهارده 0:" in body


def test_the_stay_page_has_the_card_for_an_incubator(nicu):
    body = nicu["sign_in"]("boss").get(f"/beds/admission/{nicu['stay']}").get_data(as_text=True)
    assert 'id="kmc"' in body and "data-kmc-none" in body and "data-kmc-start" in body


def test_no_target_is_set_by_the_program(nicu):
    """No band, no «below target»: the page counts, the unit decides."""
    _backdate_admission(nicu, 1)
    with nicu["app"].app_context():
        began = _local(datetime.utcnow() - timedelta(minutes=10))
    _post(nicu, {"action": "start", "at": began})
    _post(nicu, {"action": "stop"})
    body = nicu["sign_in"]("boss").get(f"/beds/admission/{nicu['stay']}").get_data(as_text=True)
    i = body.index('id="kmc"')
    card = body[i:body.index("</form>", i)]
    assert "badge--danger" not in card and "badge--warn" not in card


def test_a_closed_stay_takes_no_session(nicu):
    from app.models import Admission

    with nicu["app"].app_context():
        stay = nicu["db"].session.get(Admission, nicu["stay"])
        stay.discharged_at = datetime.utcnow()
        nicu["db"].session.commit()
    page = _post(nicu, {"action": "start"}).get_data(as_text=True)
    assert "الإقامة مقفولة" in page
    assert _sessions(nicu) == []
