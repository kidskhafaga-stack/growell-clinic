"""The paediatric eye panel after the owner's review of 8 Dec 2026
(SPECIALTY_REVIEW_PLAN, «عيون الأطفال»). He ticked all three:

* **each measurement for each eye on its own** — refraction (Sph, Cyl,
  Axis), intraocular pressure and axial length were one box each, while
  acuity alone had a right and a left. The single boxes are retired
  (``split_into`` in the catalogue); their readings keep their name on the
  file, and **the doctor moves each one to an eye by hand** (the owner's
  choice, utils/sides.py) — the program never guesses which eye it was;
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


# The old single-box readings moved to an eye by the doctor live in
# utils/sides.py — the same for the ear's tympanogram (8 Dec 2026).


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


# --------------------------------------------- the measurements over time --
# The owner, 9 Dec 2026: «محتاجين يقارن بين القياسات … النظر يتحسن بيسوء كل اد
# ايه ثابت فى خلال الفترة». Said the way the numbers allow and no further:
#
# * **acuity** has a direction everyone agrees on — a better line is better —
#   so it is said as lines better or worse, or the same;
# * **the spherical equivalent** has a sign, not a verdict: a drift towards
#   minus is myopia growing in one child and normal emmetropisation in a
#   hyperopic one. So the change, its rate a year and the side it moved to;
#   what that means is the doctor's;
# * **axial length** the change and its rate a year, in mm;
# * «unchanged» only for a figure that did not move at all — any band called
#   «stable» would be a number nobody here was given.

HISTORY_CODES = ("va_right", "va_left", "refraction_sph_r", "refraction_cyl_r",
                 "refraction_sph_l", "refraction_cyl_l", "axial_length_r", "axial_length_l")


def history(patient_id, upto=None, limit=8):
    """``[{date, r: {va, se, al}, l: {…}}]`` oldest first — one row per visit
    that measured any of these, up to ``upto`` (a date), the newest ``limit``."""
    from app.models import Measurement, Visit

    q = (db.session.query(Visit.visit_date, Measurement.visit_id, Measurement.code,
                          Measurement.value_num, Measurement.value_text)
         .join(Visit, Measurement.visit_id == Visit.id)
         .filter(Measurement.patient_id == patient_id, Measurement.code.in_(HISTORY_CODES)))
    if upto is not None:
        q = q.filter(Visit.visit_date <= upto)
    by_visit = {}
    for day, vid, code, num, text in q.all():
        row = by_visit.setdefault(vid, {"date": day, "vals": {}})
        row["vals"][code] = text if code.startswith("va_") else num
    rows = []
    for vid, row in by_visit.items():
        v, out = row["vals"], {"date": row["date"], "visit_id": vid}
        for side in SIDES:
            va = v.get(VA_CODE[side])
            sph, cyl = v.get(f"refraction_sph_{side}"), v.get(f"refraction_cyl_{side}")
            se = spherical_equivalent(sph, cyl if cyl is not None else 0) if sph is not None else None
            out[side] = {"va": va if va and va != NOT_MEASURED else None, "se": se,
                         "al": v.get(f"axial_length_{side}")}
        if any(out[s][k] is not None for s in SIDES for k in ("va", "se", "al")):
            rows.append(out)
    rows.sort(key=lambda r: (r["date"], r["visit_id"]))
    return rows[-limit:]


def _change(rows, side, key):
    """``{from, to, change, days, per_year, first, last}`` between the first
    and the last row that hold this figure, or ``None`` with fewer than two."""
    have = [r for r in rows if r[side][key] is not None]
    if len(have) < 2:
        return None
    a, b = have[0], have[-1]
    days = (b["date"] - a["date"]).days
    change = round(b[side][key] - a[side][key], 2)
    return {"from": a[side][key], "to": b[side][key], "change": change, "days": days,
            "first": a["date"], "last": b["date"],
            "per_year": round(change / days * 365.25, 2) if days > 0 else None}


def _va_change(rows, side):
    """Lines of acuity between the first and the last reading: positive is
    better (a line further up the chart), ``0`` the same."""
    scale = _va_scale()
    have = [r for r in rows if r[side]["va"] in scale]
    if len(have) < 2:
        return None
    a, b = have[0], have[-1]
    return {"from": a[side]["va"], "to": b[side]["va"], "first": a["date"], "last": b["date"],
            "lines": scale.index(a[side]["va"]) - scale.index(b[side]["va"])}


def trend(patient_id, upto=None):
    """``{"rows": [...], "r": {va, se, al}, "l": {...}}`` for the screen, or
    ``None`` with fewer than two visits that measured anything."""
    rows = history(patient_id, upto)
    if len(rows) < 2:
        return None
    out = {"rows": rows}
    for side in SIDES:
        out[side] = {"va": _va_change(rows, side), "se": _change(rows, side, "se"),
                     "al": _change(rows, side, "al")}
    return out
