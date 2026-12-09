"""A count of days worked out from a date box instead of typed — the
infection review of 9 Dec 2026 (SPECIALTY_REVIEW_PLAN): «خانة تاريخ بداية
الحمى، وعدد الأيام يتحسب لوحده».

A field asks for it in the catalogue (``"calc": "days_from"`` with
``"from": {"date": …}``). The count is the day of illness: the first day is
day 1, the way the fever of Kawasaki disease is counted (AHA scientific
statement, McCrindle 2017: «the first day of fever is considered day 1»).
So a fever that began on the visit's own day is 1, and one that began
yesterday is 2. With no date, or a date after the visit, nothing is worked
out and a figure the doctor typed by hand stays as typed. No threshold here:
how long is too long is the alert's (the clinic's number).
"""
from datetime import date

from app.extensions import db


def work_out(text, on):
    """The day of illness on ``on`` for a start written as ``text``, or
    ``None``."""
    try:
        then = date.fromisoformat((text or "").strip())
    except ValueError:
        return None
    if on is None or then > on:
        return None
    return (on - then).days + 1


def fields_asking(keys):
    """``{code: (panel, field)}`` for the boxes on these panels worked out
    this way."""
    from app.utils import panels

    out = {}
    for key in keys or ():
        for code, field in panels.field_map(key).items():
            if field.get("calc") == "days_from" and (field.get("from") or {}).get("date"):
                out.setdefault(code, (field.get("borrowed_from") or key, field))
    return out


def save(visit, keys, user_id=None):
    """After the panel is saved: each such box worked out from this visit's
    own date box. ``{code: value}`` of what was written."""
    from app.models import Measurement

    rows = {m.code: m for m in Measurement.query.filter_by(visit_id=visit.id).all()}
    done = {}
    for code, (panel, field) in fields_asking(keys).items():
        src = rows.get((field.get("from") or {}).get("date"))
        value = work_out(getattr(src, "value_text", None), visit.visit_date)
        if value is None:
            continue
        row = rows.get(code)
        if row is None:
            row = Measurement(patient_id=visit.patient_id, visit_id=visit.id, code=code, panel=panel)
            db.session.add(row)
        row.value_num, row.value_text, row.recorded_by = value, None, user_id
        done[code] = value
    return done
