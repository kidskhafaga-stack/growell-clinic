"""How long a medicine the clinic marked has been written, visit after visit
— the dermatology review of 9 Dec 2026 (SPECIALTY_REVIEW_PLAN): «كورتيزون
موضعي قوي لفترة طويلة»، «اعمله، والعيادة تختار الأدوية والمدة».

**Which products count is the clinic's.** Nothing here knows a steroid's
potency: a product counts only when the clinic ticked «كورتيزون موضعي قوي» on
it in the drug guide (``drugs.potent_topical_steroid``). The period is the
clinic's number in weeks, on the alerts screen.

What is measured is read from the prescriptions, not from the «duration»
text, which is free writing: the child's visits that prescribed anything,
newest first, as long as each one wrote a marked product. The run is from the
oldest of those to the newest. A visit that prescribed something else and no
marked product ends it — the cream was stopped. Two visits on one day are one.
"""
from app.extensions import db

MARK = "potent_topical_steroid"


def run(patient_id, mark=MARK):
    """``{"since", "on", "span_days", "visits", "drugs"}`` for the unbroken run of
    prescribing days that wrote a marked product, newest first; ``None`` when
    the newest prescribing day wrote none."""
    from app.models import Visit, VisitMedication

    rows = (db.session.query(Visit.visit_date, VisitMedication)
            .join(VisitMedication, VisitMedication.visit_id == Visit.id)
            .filter(VisitMedication.patient_id == patient_id)
            .order_by(Visit.visit_date.desc()).all())
    by_day = {}
    for day, med in rows:
        by_day.setdefault(day, []).append(med)
    days, names = [], set()
    for day in sorted(by_day, reverse=True):
        hit = [m.name for m in by_day[day] if getattr(m.drug, mark, None)]
        if not hit:
            break
        days.append(day)
        names.update(hit)
    if not days:
        return None
    return {"since": days[-1], "on": days[0], "span_days": (days[0] - days[-1]).days,
            "visits": len(days), "drugs": sorted(names)}
