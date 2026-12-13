"""Kangaroo care sessions (the NICU review, 12 Dec 2026; rows in
``models/kangaroo``).

What the code follows:

* **A session is a start and an end**, like phototherapy: the nurse presses
  «started» when the baby goes onto the parent's chest and «ended» when the
  baby comes back. A session nobody saw live is written afterwards with both
  times.
* **The total is per day of the clinic's own calendar.** A session that runs
  past midnight counts its minutes in each day it touched — «how much today»
  is the question a nursery asks, and a night session belongs to two days.
* **No target of ours.** How many hours a day this unit aims for is its own
  policy; the program counts and shows, and does not judge the number.
"""
from datetime import datetime, time, timedelta

from app.extensions import db
from app.models.kangaroo import CARERS, KangarooSession

SOURCE = ("WHO recommendations for care of the preterm or low-birth-weight "
          "infant, 2022 — kangaroo mother care")


class KangarooError(ValueError):
    """A refusal with a key (``kmc.err_<key>``)."""


def _check_window(admission, at, now):
    if at > now + timedelta(minutes=5) or at < admission.admitted_at - timedelta(minutes=5):
        raise KangarooError("at")


def running(admission):
    return next((s for s in (admission.kangaroo_sessions or []) if s.is_on), None)


def start(admission, carer=None, user=None, at=None, note=None, now=None):
    if admission is None or not admission.is_open:
        raise KangarooError("closed")
    if running(admission) is not None:
        raise KangarooError("already_on")
    now = now or datetime.utcnow()
    at = at or now
    _check_window(admission, at, now)
    row = KangarooSession(admission_id=admission.id, patient_id=admission.patient_id,
                          carer=carer if carer in CARERS else "mother", started_at=at,
                          started_by=getattr(user, "id", None),
                          note=(note or "").strip()[:160] or None)
    db.session.add(row)
    db.session.flush()
    return row


def stop(admission, user=None, at=None, now=None):
    row = running(admission)
    if row is None:
        raise KangarooError("not_on")
    now = now or datetime.utcnow()
    at = at or now
    if at <= row.started_at or at > now + timedelta(minutes=5):
        raise KangarooError("at")
    row.stopped_at = at
    row.stopped_by = getattr(user, "id", None)
    return row


def record(admission, started, stopped, carer=None, user=None, note=None, now=None):
    """A finished session written afterwards, both times at once."""
    if admission is None or not admission.is_open:
        raise KangarooError("closed")
    if started is None or stopped is None:
        raise KangarooError("times")
    now = now or datetime.utcnow()
    _check_window(admission, started, now)
    if stopped <= started or stopped > now + timedelta(minutes=5):
        raise KangarooError("at")
    for s in admission.kangaroo_sessions or []:
        end = s.stopped_at or now
        if started < end and s.started_at < stopped:
            raise KangarooError("overlap")
    row = KangarooSession(admission_id=admission.id, patient_id=admission.patient_id,
                          carer=carer if carer in CARERS else "mother",
                          started_at=started, stopped_at=stopped,
                          started_by=getattr(user, "id", None),
                          stopped_by=getattr(user, "id", None),
                          note=(note or "").strip()[:160] or None)
    db.session.add(row)
    db.session.flush()
    return row


def sessions(admission):
    return sorted(admission.kangaroo_sessions or [], key=lambda s: s.started_at,
                  reverse=True)


def _day_bounds(day):
    """A day of the clinic's calendar as naive-UTC ``[start, end)``."""
    from app.utils.clock import to_utc

    return (to_utc(datetime.combine(day, time.min)),
            to_utc(datetime.combine(day + timedelta(days=1), time.min)))


def _overlap_minutes(session, lo, hi, now):
    start = max(session.started_at, lo)
    end = min(session.stopped_at or now, hi)
    return max(int((end - start).total_seconds() // 60), 0)


def by_day(admission, now=None):
    """``[(day, minutes, sessions_touching_it), …]`` newest day first."""
    from app.utils.clock import local_date

    now = now or datetime.utcnow()
    rows = admission.kangaroo_sessions or []
    if not rows:
        return []
    first = min(local_date(s.started_at) for s in rows)
    last = max(local_date(s.stopped_at or now) for s in rows)
    out = []
    day = first
    while day <= last:
        lo, hi = _day_bounds(day)
        touching = [s for s in rows if s.started_at < hi and (s.stopped_at or now) > lo]
        minutes = sum(_overlap_minutes(s, lo, hi, now) for s in touching)
        if touching:
            out.append((day, minutes, len(touching)))
        day += timedelta(days=1)
    return list(reversed(out))


def today_minutes(admission_ids, now=None):
    """``{admission_id: (minutes_today, running_session_or_None)}`` — one
    query for the incubators' board."""
    from app.utils.clock import local_today

    if not admission_ids:
        return {}
    now = now or datetime.utcnow()
    lo, hi = _day_bounds(local_today())
    rows = (KangarooSession.query
            .filter(KangarooSession.admission_id.in_(list(admission_ids)),
                    KangarooSession.started_at < hi,
                    db.or_(KangarooSession.stopped_at.is_(None),
                           KangarooSession.stopped_at > lo)).all())
    out = {}
    for r in rows:
        minutes, on = out.get(r.admission_id, (0, None))
        out[r.admission_id] = (minutes + _overlap_minutes(r, lo, hi, now),
                               r if r.is_on else on)
    return out


def shown(admission):
    if admission.kangaroo_sessions:
        return True
    unit = getattr(getattr(admission, "bed", None), "unit", None)
    return getattr(unit, "kind", None) == "nicu"


def hm(minutes):
    """``"3:05"`` — hours and minutes, the way a nursery says it."""
    minutes = int(minutes or 0)
    return f"{minutes // 60}:{minutes % 60:02d}"
