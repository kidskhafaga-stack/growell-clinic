"""Three endocrinology numbers the program works out beside the panel — the
owner's review of 29 Nov 2026 (SPECIALTY_REVIEW_PLAN). Each is arithmetic on
readings the file already holds, or a published formula named with its
source; none is a threshold, and none decides anything.

* **Growth velocity** — the difference between the last two heights over the
  time between them, in cm a year, with that time said beside it: a velocity
  over six weeks is mostly measuring error, and the doctor has to see that.
* **Mid-parental (target) height** — Tanner's formula from the parents'
  heights, written once on the panel and read from the newest entry.
* **Insulin per kilogram** — the day's total units over today's weight, so
  nobody divides by hand.
"""

#: Tanner JM, Goldstein H, Whitehouse RH. Standards for children's height at
#: ages 2–9 years allowing for height of parents. Arch Dis Child 1970;45:755.
#: The parents' mean, plus 6.5 cm for a boy or minus 6.5 cm for a girl, and
#: the usual ±8.5 cm range around it.
MPH_SOURCE = "Tanner, Arch Dis Child 1970"
MPH_SEX_CM = 6.5
MPH_RANGE_CM = 8.5


#: What a panel may ask for under it, by name, in the catalogue's ``calcs``.
CALCS = {"growth_velocity", "target_height", "insulin_per_kg"}


def panel_asking(keys):
    """The first of these panels whose catalogue entry asks for one of the
    calculations here, or ``None``."""
    from app.utils import panels

    for key in keys or ():
        if CALCS & set((panels.panel(key) or {}).get("calcs") or []):
            return key
    return None


def _num(value):
    try:
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def velocity(patient_id, upto=None):
    """``{"cm_per_year", "from", "to", "months"}`` from the last two heights
    on different days, or ``None`` with fewer than two."""
    from app.models import GrowthRecord

    q = GrowthRecord.query.filter(GrowthRecord.patient_id == patient_id,
                                  GrowthRecord.height_cm.isnot(None))
    if upto is not None:
        q = q.filter(GrowthRecord.record_date <= upto)
    rows = q.order_by(GrowthRecord.record_date.desc(), GrowthRecord.id.desc()).all()
    if not rows:
        return None
    last = rows[0]
    before = next((r for r in rows[1:] if r.record_date < last.record_date), None)
    if before is None:
        return None
    days = (last.record_date - before.record_date).days
    return {"cm_per_year": round((last.height_cm - before.height_cm) * 365.25 / days, 1),
            "from": before.record_date, "to": last.record_date,
            "from_cm": before.height_cm, "to_cm": last.height_cm,
            "months": round(days / 30.44, 1)}


def target_height(father_cm, mother_cm, sex):
    """``{"cm", "low", "high", "source"}`` or ``None`` without both parents
    or a sex the formula is written for."""
    father, mother = _num(father_cm), _num(mother_cm)
    if not father or not mother or sex not in ("male", "female"):
        return None
    mid = (father + mother) / 2 + (MPH_SEX_CM if sex == "male" else -MPH_SEX_CM)
    return {"cm": round(mid, 1), "low": round(mid - MPH_RANGE_CM, 1),
            "high": round(mid + MPH_RANGE_CM, 1), "source": MPH_SOURCE}


def insulin_per_kg(units_day, weight_kg):
    units, weight = _num(units_day), _num(weight_kg)
    if units is None or not weight or weight <= 0:
        return None
    return round(units / weight, 2)


def latest_panel_number(patient_id, code):
    """The newest number written in this panel box, from any visit — the
    parents' heights are written once."""
    from app.models import Measurement

    row = (Measurement.query
           .filter(Measurement.patient_id == patient_id, Measurement.code == code,
                   Measurement.value_num.isnot(None))
           .order_by(Measurement.recorded_at.desc(), Measurement.id.desc()).first())
    return row.value_num if row else None


def read(visit):
    """Everything above for the visit screen, or ``None`` when there is
    nothing to say."""
    patient = visit.patient
    weight = getattr(visit.vitals, "weight_kg", None)
    units = latest_panel_number_on_visit(visit, "insulin_units_day")
    out = {
        "velocity": velocity(visit.patient_id, upto=visit.visit_date),
        "target": target_height(latest_panel_number(visit.patient_id, "father_height_cm"),
                                latest_panel_number(visit.patient_id, "mother_height_cm"),
                                getattr(patient, "gender", None)),
        "insulin": ({"units": units, "weight": weight, "per_kg": insulin_per_kg(units, weight)}
                    if units is not None and insulin_per_kg(units, weight) is not None else None),
    }
    return out if any(out.values()) else None


def latest_panel_number_on_visit(visit, code):
    """Today's figure only: yesterday's total insulin over today's weight is
    a number nobody gave."""
    from app.models import Measurement

    row = (Measurement.query
           .filter(Measurement.visit_id == visit.id, Measurement.code == code,
                   Measurement.value_num.isnot(None)).first())
    return row.value_num if row else None
