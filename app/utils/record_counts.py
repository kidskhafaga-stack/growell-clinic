"""Two things the record already holds, counted for an alert — the chest and
allergy review of 30 Nov 2026 (SPECIALTY_REVIEW_PLAN).

The owner ticked both alerts that had been waiting on «cross_check»:

* **courses of oral corticosteroid** — every prescription written in a visit
  for a *systemic* glucocorticoid taken *by mouth*. The family is read off the
  ATC code the drug reference already carries (``H02AB``, glucocorticoids for
  systemic use), so no list of ingredients is kept here; *by mouth* is the
  product's route, or, where nobody filled the route, its form. A cream, an
  inhaler and an injection are not a course by mouth. Two steroid lines on
  one day are one course.
* **emergency visits for the chest** — an emergency visit whose diagnosis is
  in ICD-10 chapter X, *Diseases of the respiratory system* (codes J00–J99).
  A visit with no diagnosis written is not counted: the program does not
  guess why a child came.

How many is too many, and over what time, is the clinic's number (the alert
settings screen), never one of ours. These functions only count.
"""
from datetime import timedelta

#: ATC level 4 for glucocorticoids, systemic use — prednisolone (H02AB06),
#: dexamethasone (H02AB02), hydrocortisone (H02AB09) …
SYSTEMIC_GLUCOCORTICOID_ATC = "H02AB"

#: The forms that are swallowed, for a product whose route was never filled.
#: «drops» is not here: eye and ear drops share the word.
ORAL_FORMS = ("tablet", "capsule", "syrup", "suspension")

#: ICD-10 chapter X, Diseases of the respiratory system.
RESPIRATORY_CHAPTER = "J"


def _steroid_generic(med):
    drug = med.drug
    candidates = [med.generic]
    if drug is not None:
        candidates.append(drug.generic)
        candidates.extend(drug.ingredients or [])
    for g in candidates:
        if g is not None and (g.atc_code or "").upper().startswith(SYSTEMIC_GLUCOCORTICOID_ATC):
            return g
    return None


def by_mouth(med):
    """Whether this prescription line is a systemic glucocorticoid by mouth."""
    generic = _steroid_generic(med)
    if generic is None:
        return False
    drug = med.drug
    if drug is not None:
        route = (drug.route or "").strip().lower()
        if route:
            return route == "oral"
        form = (drug.form or "").strip().lower()
        if form:
            return form in ORAL_FORMS
    # No product, or a product with neither route nor form: only an
    # ingredient that is given by mouth and no other way is counted.
    routes = [r.strip().lower() for r in (generic.routes or "").split(",") if r.strip()]
    return routes == ["oral"]


def oral_steroid_courses(patient_id, months, today=None):
    """``[(date, name)]``, oldest first: one per day a course by mouth was
    written in the last ``months`` months."""
    from app.models import Visit, VisitMedication
    from app.utils.clock import local_today

    today = today or local_today()
    start = today - timedelta(days=round(months * 30.44))
    rows = (VisitMedication.query.join(Visit, VisitMedication.visit_id == Visit.id)
            .filter(VisitMedication.patient_id == patient_id,
                    Visit.visit_date >= start, Visit.visit_date <= today)
            .order_by(Visit.visit_date, VisitMedication.id).all())
    days = {}
    for med in rows:
        if by_mouth(med):
            days.setdefault(med.visit.visit_date, med.name)
    return sorted(days.items())


def chest_emergencies(patient_id, months, today=None):
    """``[(date, code)]``, oldest first: the emergency visits in the last
    ``months`` months whose diagnosis is in the respiratory chapter."""
    from app.models import Diagnosis, EmergencyVisit
    from app.utils.clock import local_date, local_today

    today = today or local_today()
    start = today - timedelta(days=round(months * 30.44))
    rows = (EmergencyVisit.query
            .filter(EmergencyVisit.patient_id == patient_id,
                    EmergencyVisit.visit_id.isnot(None))
            .order_by(EmergencyVisit.arrived_at).all())
    out = []
    for row in rows:
        day = local_date(row.arrived_at) if row.arrived_at else None
        if day is None or not start <= day <= today:
            continue
        code = next((d.code for d in Diagnosis.query.filter_by(visit_id=row.visit_id)
                     if (d.code or "").strip().upper().startswith(RESPIRATORY_CHAPTER)), None)
        if code:
            out.append((day, code.strip().upper()))
    return out
