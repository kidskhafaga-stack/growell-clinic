"""Two things the newborn and preterm panel works out beside it — the owner's
review of 2 Dec 2026 (SPECIALTY_REVIEW_PLAN, «متابعة حديثي الولادة
والخُدَّج»). The third, feeding in ml/kg/day, is a box the catalogue works
out (``"calc": "per_kg_day"``, utils/per_kg_hour).

* **The ages** — the age from the birth date, the gestation at birth from
  the child's file, the postmenstrual age (gestation + age) and, for a child
  born before 37 weeks, the corrected age (age − the weeks born early). Said
  with the window the program corrects for (utils/growth) and with where the
  Fenton 2013 chart ends: it runs to 50 weeks postmenstrual age, where it
  joins the WHO standard (Fenton & Kim, BMC Pediatr 2013;13:59), so past 50
  weeks the child belongs on the WHO charts at the corrected age.
* **Weight gain in g/kg/day by the exponential model** (Patel AL et al.
  2005; as printed in Patel AL et al., J Perinatol 2009;29:618, PMC2767524):
  ``GV = 1000 × ln(Wn / W1) / (Dn − D1)``, between the last weight before
  this visit and today's. Only this model — the 2-point average-weight model
  gives a different number and the two are never mixed.

Arithmetic on readings the file already holds; no threshold, no verdict.
"""
import math

#: The weight-gain model, named on the screen.
GV_SOURCE = "Patel 2005 (exponential model) — J Perinatol 2009;29:618, PMC2767524"

#: Fenton & Kim 2013: the chart runs from 22 to 50 weeks postmenstrual age.
FENTON_SOURCE = "Fenton & Kim, BMC Pediatr 2013;13:59"
FENTON_FROM_DAYS = 22 * 7
FENTON_TO_DAYS = 50 * 7

#: What a panel may ask for under it, by name, in the catalogue's ``calcs``.
CALCS = {"neonatal_ages", "weight_velocity"}


def panel_asking(keys):
    """The first of these panels whose catalogue entry asks for one of the
    calculations here, or ``None``."""
    from app.utils import panels

    for key in keys or ():
        if CALCS & set((panels.panel(key) or {}).get("calcs") or []):
            return key
    return None


def _wd(days):
    """``(weeks, days)`` of a whole number of days."""
    return divmod(int(days), 7)


def ages(patient, on_date):
    """``{age_days, ga, pma, corrected, fenton}`` — or ``None`` without a
    birth date. Any part the file cannot give is ``None`` and said so."""
    from app.utils import growth

    dob = getattr(patient, "date_of_birth", None)
    if dob is None or on_date is None or on_date < dob:
        return None
    age = (on_date - dob).days
    ga = getattr(patient, "gestation_total_days", None)
    out = {"age_days": age, "age_wd": _wd(age), "age_months": round(age / 30.4375, 1),
           "ga": None, "pma": None, "corrected": None, "fenton": None,
           "fenton_source": FENTON_SOURCE}
    if not ga:
        return out
    out["ga"] = _wd(ga)
    pma = ga + age
    out["pma"] = _wd(pma)
    if pma < FENTON_FROM_DAYS:
        out["fenton"] = "before"
    elif pma <= FENTON_TO_DAYS:
        out["fenton"] = "on"
    else:
        out["fenton"] = "after"
    early = growth.correction_days(ga)
    if early:
        corrected = age - early
        until = growth.correct_until_months(ga)
        out["corrected"] = {
            "days": corrected,
            "wd": _wd(max(corrected, 0)),
            "months": round(max(corrected, 0) / 30.4375, 1),
            "before_term_days": -corrected if corrected < 0 else 0,
            "days_early": early,
            "until_months": until,
            "past_window": age / 30.4375 > until,
        }
    return out


def gain_velocity(w1_kg, d1, w2_kg, d2):
    """g/kg/day by the exponential model, or ``None`` — unrounded."""
    try:
        w1, w2 = float(w1_kg), float(w2_kg)
    except (TypeError, ValueError):
        return None
    if w1 <= 0 or w2 <= 0 or d1 is None or d2 is None:
        return None
    days = (d2 - d1).days
    if days < 1:
        return None
    return 1000.0 * math.log(w2 / w1) / days


def velocity(visit):
    """``{w1_g, d1, w2_g, d2, days, gv, source}`` between the newest weight
    before this visit's day and today's, or ``None``."""
    from app.utils import dose_per_kg

    today = getattr(visit.vitals, "weight_kg", None) if getattr(visit, "vitals", None) else None
    if not today:
        return None
    before = [(d, kg) for d, kg in dose_per_kg.weights(visit.patient_id) if d < visit.visit_date]
    if not before:
        return None
    d1, w1 = before[-1]
    gv = gain_velocity(w1, d1, today, visit.visit_date)
    if gv is None:
        return None
    return {"w1_g": round(w1 * 1000), "d1": d1, "w2_g": round(float(today) * 1000),
            "d2": visit.visit_date, "days": (visit.visit_date - d1).days,
            "gv": gv, "source": GV_SOURCE}


def read(visit):
    """Both for the visit screen, or ``None`` when there is nothing to say."""
    out = {"ages": ages(visit.patient, visit.visit_date), "velocity": velocity(visit)}
    return out if any(out.values()) else None
