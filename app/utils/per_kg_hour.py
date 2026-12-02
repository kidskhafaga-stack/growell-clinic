"""An amount per kilogram per hour, worked out instead of typed — the kidney
review of 30 Nov 2026 (SPECIALTY_REVIEW_PLAN): «كمية البول مل/كجم/ساعة
تتحسب من الكمية والمدة والوزن بدل ما تتحسب بإيد».

Arithmetic only: the amount collected ÷ the hours ÷ the weight the nurse took
on this visit. A field asks for it in the catalogue (``"calc":
"per_kg_hour"`` with ``"from": {"amount": …, "hours": …}``). With any of the
three missing nothing is worked out, and a figure the doctor typed by hand
stays as typed. No threshold here: what output is too little is the
doctor's.

The same for a day (``"calc": "per_kg_day"``, ``"from": {"amount": …}``) —
the newborn review of 2 Dec 2026: «تسجيل إجمالي كمية الحليب خلال 24 ساعة،
وحساب مل/كجم/يوم اعتماداً على الوزن المستخدم في الزيارة» — the 24-hour
total ÷ the visit's weight.
"""
from app.extensions import db


def work_out(amount, hours, weight_kg):
    try:
        amount, hours, weight_kg = float(amount), float(hours), float(weight_kg)
    except (TypeError, ValueError):
        return None
    if amount < 0 or hours <= 0 or weight_kg <= 0:
        return None
    return round(amount / hours / weight_kg, 2)


def per_day(amount, weight_kg):
    """A 24-hour amount per kilogram, or ``None``."""
    try:
        amount, weight_kg = float(amount), float(weight_kg)
    except (TypeError, ValueError):
        return None
    if amount < 0 or weight_kg <= 0:
        return None
    return round(amount / weight_kg, 1)


CALCS = ("per_kg_hour", "per_kg_day")


def fields_asking(keys):
    """``{code: (panel, field)}`` for the boxes on these panels worked out
    this way."""
    from app.utils import panels

    out = {}
    for key in keys or ():
        for code, field in panels.field_map(key).items():
            if field.get("calc") in CALCS and (field.get("from") or {}).get("amount"):
                out.setdefault(code, (field.get("borrowed_from") or key, field))
    return out


def save(visit, keys, user_id=None):
    """After the panel is saved: each such box worked out from this visit's
    own amount, hours and weight. ``{code: value}`` of what was written."""
    from app.models import Measurement

    rows = {m.code: m for m in Measurement.query.filter_by(visit_id=visit.id).all()}
    weight = getattr(visit.vitals, "weight_kg", None)
    done = {}
    for code, (panel, field) in fields_asking(keys).items():
        src = field.get("from") or {}
        amount, hours = rows.get(src.get("amount")), rows.get(src.get("hours"))
        if field.get("calc") == "per_kg_day":
            value = per_day(getattr(amount, "value_num", None), weight)
        else:
            value = work_out(getattr(amount, "value_num", None), getattr(hours, "value_num", None), weight)
        if value is None:
            continue
        row = rows.get(code)
        if row is None:
            row = Measurement(patient_id=visit.patient_id, visit_id=visit.id, code=code, panel=panel)
            db.session.add(row)
        row.value_num, row.value_text, row.recorded_by = value, None, user_id
        done[code] = value
    return done
