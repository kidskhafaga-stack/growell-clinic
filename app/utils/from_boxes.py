"""A box worked out from other boxes of the same panel — the orthopaedics
review of 9 Dec 2026 (SPECIALTY_REVIEW_PLAN): «زاوية كوب لكل انحناء» and
«فرق طول الساقين يتحسب من طول كل ساق», the owner's answer «الاتنين».

Two shapes, named in the catalogue on the box that is worked out:

* ``"calc": "difference", "from": {"of": [right, left]}`` — the two
  readings apart, always positive (the leg-length difference). Which of the
  two was the shorter is said beside it on the screen, not folded into a sign.
* ``"calc": "largest", "from": {"of": [...]}`` — the biggest of the readings
  typed (the largest Cobb angle, the one the old single box held, so the
  «زاوية الجنف زادت» alert keeps reading the same thing).

Arithmetic only. With nothing to work from — one leg only, no curve typed —
nothing is written and a figure the doctor typed by hand stays as typed: the
leg-length difference measured with blocks has no two lengths behind it.
"""
from app.extensions import db

CALCS = ("difference", "largest")


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v else None          # NaN is not a reading


def work_out(calc, values):
    """``values`` in the order the catalogue names them; ``None`` when there
    is not enough to work from."""
    nums = [_num(v) for v in values]
    if calc == "difference":
        if len(nums) != 2 or None in nums:
            return None
        return round(abs(nums[0] - nums[1]), 2)
    if calc == "largest":
        got = [n for n in nums if n is not None]
        return round(max(got), 2) if got else None
    return None


def shorter(values):
    """0 or 1 — which of the two is the smaller; ``None`` when equal or
    missing."""
    nums = [_num(v) for v in values]
    if len(nums) != 2 or None in nums or nums[0] == nums[1]:
        return None
    return 0 if nums[0] < nums[1] else 1


def fields_asking(keys):
    """``{code: (panel, field)}`` for the boxes on these panels worked out
    this way."""
    from app.utils import panels

    out = {}
    for key in keys or ():
        for code, field in panels.field_map(key).items():
            if field.get("calc") in CALCS and (field.get("from") or {}).get("of"):
                out.setdefault(code, (field.get("borrowed_from") or key, field))
    return out


def save(visit, keys, user_id=None):
    """After the panel is saved: each such box worked out from this visit's
    own readings. ``{code: value}`` of what was written."""
    from app.models import Measurement

    rows = {m.code: m for m in Measurement.query.filter_by(visit_id=visit.id).all()}
    done = {}
    for code, (panel, field) in fields_asking(keys).items():
        of = field["from"]["of"]
        value = work_out(field["calc"], [getattr(rows.get(c), "value_num", None) for c in of])
        if value is None:
            continue
        row = rows.get(code)
        if row is None:
            row = Measurement(patient_id=visit.patient_id, visit_id=visit.id, code=code, panel=panel)
            db.session.add(row)
        row.value_num, row.value_text, row.recorded_by = value, None, user_id
        done[code] = value
    return done


def for_visit(visit, keys):
    """``{code: {"calc", "of", "shorter"}}`` — what the screen says beside a
    worked-out box: for a difference, which side is the shorter."""
    from app.models import Measurement

    rows = {m.code: m for m in Measurement.query.filter_by(visit_id=visit.id).all()}
    out = {}
    for code, (_panel, field) in fields_asking(keys).items():
        of = field["from"]["of"]
        entry = {"calc": field["calc"], "of": of, "shorter": None}
        if field["calc"] == "difference":
            entry["shorter"] = shorter([getattr(rows.get(c), "value_num", None) for c in of])
        out[code] = entry
    return out
