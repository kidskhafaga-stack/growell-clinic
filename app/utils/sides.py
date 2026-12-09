"""A measurement split into right and left, and the old single readings moved
to a side by the doctor's own press.

The eye panel (8 Dec 2026) split refraction, pressure and axial length by
eye; the ENT panel the same day split the tympanogram by ear. Both times the
owner's answer for the readings already on file was «الطبيب ينقلها بإيده» —
the program never guesses which eye or ear an old number was.

The catalogue says it: a retired field carries ``"split_into": [right,
left]``. Nothing here names a specialty or a field.
"""
SIDES = ("r", "l")


def split_map():
    """``{old_code: (right_code, left_code)}`` from every panel's catalogue."""
    from app.utils import panels

    out = {}
    for key in panels.all_panels():
        meta = panels.panel(key) or {}
        for f in (meta.get("fields") or []) + (meta.get("hidden_fields") or []):
            pair = f.get("split_into")
            if pair and len(pair) == 2:
                out[f["code"]] = tuple(pair)
    return out


def panels_with_splits(keys):
    """``{panel_key: [old codes]}`` for these panels."""
    from app.utils import panels

    out = {}
    for key in keys or ():
        meta = panels.panel(key) or {}
        codes = [f["code"] for f in (meta.get("hidden_fields") or []) if f.get("split_into")]
        if codes:
            out[key] = codes
    return out


def unassigned(patient_id, codes):
    """The child's readings still in these retired single boxes, newest first."""
    from app.models import Measurement

    if not codes:
        return []
    return (Measurement.query
            .filter(Measurement.patient_id == patient_id, Measurement.code.in_(list(codes)))
            .order_by(Measurement.recorded_at.desc(), Measurement.id.desc()).all())


def for_visit(patient_id, keys):
    """``[{"key", "rows"}]`` — each panel's old single readings, for the screen."""
    out = []
    for key, codes in panels_with_splits(keys).items():
        rows = unassigned(patient_id, codes)
        if rows:
            out.append({"key": key, "rows": rows[:12]})
    return out


def move(row, side, user_id=None):
    """Move one old reading to a side: its code becomes that side's box; its
    value, visit and time stay. ``False`` for a reading not in a split box or
    a side that is not r/l. Written in the activity log."""
    from app.models.activity_log import ActivityLog

    split = split_map()
    if side not in SIDES or row is None or row.code not in split:
        return False
    old = row.code
    row.code = split[old][SIDES.index(side)]
    ActivityLog.record("side_reading_moved", user_id=user_id, entity="measurement",
                       entity_id=row.id, detail=f"{old} -> {row.code}")
    return True
