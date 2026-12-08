"""The paediatric eye panel after the owner's review of 8 Dec 2026
(SPECIALTY_REVIEW_PLAN, «عيون الأطفال»). He ticked all three:

* **each measurement for each eye on its own** — refraction (Sph, Cyl,
  Axis), intraocular pressure and axial length were one box each, while
  acuity alone had a right and a left. The single boxes are retired; their
  readings keep their name on the file, and **the doctor moves each one to an
  eye by hand** (the owner's choice) — the program never guesses which eye an
  old number was;
* **the spherical equivalent** — Sph + Cyl/2 for each eye, a fixed identity,
  shown under the panel; the number only;
* **«amblyopia not better after the patching period»** — the clinic writes
  the period in weeks; from the patch start date the doctor wrote, the
  acuity of the amblyopic eye on or before that day is compared with its
  newest one. Not one line better is «not better». Silent without the
  clinic's number, the start date, the eye, or a reading on each side.
"""
from app.extensions import db

#: What a panel may ask for under it, by name, in the catalogue's ``calcs``.
CALCS = {"spherical_equivalent"}

#: The single boxes the per-eye ones replaced, and the per-eye pair of each.
SPLIT = {
    "refraction_sph": ("refraction_sph_r", "refraction_sph_l"),
    "refraction_cyl": ("refraction_cyl_r", "refraction_cyl_l"),
    "refraction_axis": ("refraction_axis_r", "refraction_axis_l"),
    "iop": ("iop_r", "iop_l"),
    "axial_length": ("axial_length_r", "axial_length_l"),
}
SIDES = ("r", "l")

#: Acuity by eye, and how the amblyopic eye is written.
VA_CODE = {"r": "va_right", "l": "va_left"}
EYE_WORDS = {"اليمنى": ("r",), "اليسرى": ("l",), "الاتنين": ("r", "l")}
NOT_MEASURED = "لم تُقَس"


def panel_asking(keys):
    from app.utils import panels

    for key in keys or ():
        if CALCS & set((panels.panel(key) or {}).get("calcs") or []):
            return key
    return None


# --------------------------------------------- the spherical equivalent ----
def spherical_equivalent(sph, cyl):
    """Sph + Cyl/2, or ``None`` without both."""
    try:
        return round(float(sph) + float(cyl) / 2.0, 2)
    except (TypeError, ValueError):
        return None


def read(visit):
    """``{"r": {sph, cyl, se}, "l": …}`` from today's readings, or ``None``."""
    from app.utils import panels

    rows = panels.all_readings(visit)
    out = {}
    for side in SIDES:
        sph = getattr(rows.get(f"refraction_sph_{side}"), "value_num", None)
        cyl = getattr(rows.get(f"refraction_cyl_{side}"), "value_num", None)
        se = spherical_equivalent(sph, cyl)
        if se is not None:
            out[side] = {"sph": sph, "cyl": cyl, "se": se}
    return out or None


# -------------------------------------- old readings, moved by the doctor --
def unassigned(patient_id):
    """The child's readings still in a retired single box, newest first."""
    from app.models import Measurement

    return (Measurement.query
            .filter(Measurement.patient_id == patient_id, Measurement.code.in_(list(SPLIT)))
            .order_by(Measurement.recorded_at.desc(), Measurement.id.desc()).all())


def move(row, side, user_id=None):
    """Move one old reading to an eye: its code becomes that eye's box, its
    value, visit and time stay. ``False`` for a reading that is not in a
    retired box or a side that is not r/l."""
    from app.models.activity_log import ActivityLog

    if side not in SIDES or row is None or row.code not in SPLIT:
        return False
    old = row.code
    row.code = SPLIT[old][SIDES.index(side)]
    ActivityLog.record("eye_reading_moved", user_id=user_id, entity="measurement",
                       entity_id=row.id, detail=f"{old} -> {row.code}")
    return True


# ----------------------------------------------- amblyopia not better ----
def _va_scale():
    """The acuity options best first, «not measured» left out — read from
    whichever panel asks for the right eye's acuity, so the code names no
    specialty (a specialty is added in the catalogue alone)."""
    from app.utils import panels

    for key in panels.all_panels():
        field = panels.field_map(key).get(VA_CODE["r"])
        if field:
            return [o for o in field.get("options") or [] if o != NOT_MEASURED]
    return []


def _readings(patient_id, code):
    """``[(date, text)]`` of a choice box, oldest first, by the visit's day."""
    from app.models import Measurement, Visit

    rows = (db.session.query(Visit.visit_date, Measurement.value_text)
            .join(Visit, Measurement.visit_id == Visit.id)
            .filter(Measurement.patient_id == patient_id, Measurement.code == code,
                    Measurement.value_text.isnot(None))
            .order_by(Visit.visit_date, Measurement.id).all())
    return [(d, t) for d, t in rows if t]


def not_better(patient_id, weeks):
    """``{"eye", "start", "weeks", "then", "now", "then_on", "now_on"}`` when
    the clinic's period has gone by since the patch start and the amblyopic
    eye's acuity is not one line better than on the start day; else ``None``."""
    from datetime import date as _date

    from app.utils import panel_alerts
    from app.utils.clock import local_today

    if weeks is None or weeks <= 0:
        return None
    start = panel_alerts._panel_date(patient_id, "patch_start")
    eye_rows = _readings(patient_id, "amblyopia_eye")
    if not start or not eye_rows:
        return None
    if not isinstance(start, _date):
        return None
    if (local_today() - start).days < weeks * 7:
        return None
    scale = _va_scale()
    for side in EYE_WORDS.get(eye_rows[-1][1], ()):
        rows = [(d, t) for d, t in _readings(patient_id, VA_CODE[side]) if t in scale]
        before = [r for r in rows if r[0] <= start]
        after = [r for r in rows if r[0] > start]
        if not before or not after:
            continue
        then, now = before[-1], after[-1]
        if scale.index(now[1]) >= scale.index(then[1]):
            return {"eye": side, "start": start, "weeks": int(weeks), "limit": weeks,
                    "then": then[1], "now": now[1], "then_on": then[0], "now_on": now[0]}
    return None
