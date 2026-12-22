"""One child's growth chart as numbers: the reference curves and the child's points.

Both the growth screen (``growth/<id>/data``) and the parents' page
(``parents_pages``, PARENTS_ONLINE_PLAN.md أ-١٠) read the chart from here, so
the curve the family sees on the phone and the curve the doctor sees in the
clinic come from the same reference, the same corrected age and the same
arithmetic. Two copies of this would drift, and the family would be the
first to notice.

Fenton is not here: it has its own axis (weeks) and its own file, and the
screen keeps it in ``growth/routes._fenton_data``.
"""
from app.models import GrowthRecord
from app.utils import rcpch
from app.utils.growth import (
    INDICATORS,
    age_for,
    compute_point,
    reference_curves,
    reference_range,
    status_for_z,
)


def records(patient):
    return (GrowthRecord.query.filter_by(patient_id=patient.id)
            .order_by(GrowthRecord.record_date).all())


def birth_point(patient, indicator, ref, is_rcpch, rng):
    """The birth weight as the age-zero point on weight-for-age, or ``None``.

    Only weight, and only at age zero. A birth weight is not a height and not
    a head circumference, and putting it anywhere else on the chart would be
    the program plotting a measurement nobody took.

    Scored at zero months even for a premature child: the reference's zero *is*
    birth at term, so a 32-weeker's birth weight genuinely belongs off the
    bottom of it — correcting the point would move a real measurement to hide
    that. It is drawn where it happened and marked for what it is.
    """
    if indicator != "wfa" or not patient.birth_weight_kg:
        return None
    if rng and rng[0] > 0.5:              # a reference that starts after birth
        return None
    if is_rcpch:
        pt = rcpch.compute_point(ref, indicator, patient.gender, 0.0,
                                 patient.birth_weight_kg)
    else:
        pt = compute_point(ref, indicator, patient.gender,
                           patient.date_of_birth, patient.date_of_birth,
                           patient.birth_weight_kg, age_months=0.0)
    if not pt:
        return None
    pt["date"] = patient.date_of_birth.isoformat() if patient.date_of_birth else None
    pt["status"] = status_for_z(pt["z"])
    pt["source"] = "birth"
    pt["corrected"] = False
    return pt


def series(patient, ref, indicator, rows=None):
    """``{curves, points, corrected, unit, gender}`` for one indicator.

    ``rows`` lets a caller that draws several indicators read the records
    once. Readings outside the reference's ages are left off — not scored,
    not drawn.
    """
    if indicator not in INDICATORS:
        indicator = "wfa"
    field = INDICATORS[indicator]["field"]
    is_rcpch = rcpch.is_rcpch(ref)
    if is_rcpch:
        curves = rcpch.reference_curves(ref, indicator, patient.gender)
        rng = rcpch.reference_range(ref)
    else:
        curves = reference_curves(ref, indicator, patient.gender)
        rng = reference_range(ref)

    points = []
    corrected_any = False
    for rec in (records(patient) if rows is None else rows):
        value = getattr(rec, field, None)
        # The age this child is scored at — corrected while they are inside the
        # window for how early they were born. See app/utils/growth.py.
        age = age_for(patient, rec.record_date)
        months = age["months"]
        # Don't plot/score measurements outside the reference's valid ages.
        if months is None or (rng and (months < rng[0] - 0.5 or months > rng[1] + 0.5)):
            continue
        if is_rcpch:
            pt = rcpch.compute_point(ref, indicator, patient.gender, months, value)
        else:
            pt = compute_point(ref, indicator, patient.gender, patient.date_of_birth,
                               rec.record_date, value, age_months=months)
        if pt:
            pt["date"] = rec.record_date.isoformat()
            pt["status"] = status_for_z(pt["z"])
            pt["corrected"] = age["corrected"]
            # A measurement the family took at home and the clinic confirmed
            # (أ-١١) says so, like the birth weight — a point carries where
            # it came from. Every other point is as it always was.
            if getattr(rec, "source", None) == "home":
                pt["source"] = "home"
            corrected_any = corrected_any or age["corrected"]
            points.append(pt)

    # The weight the child was born with is a weight-for-age reading at age
    # zero, and it is the one point that says where the line started. It is
    # marked `birth` because it is usually the parent's memory rather than a
    # measurement this clinic took — the same rule as every other curve here:
    # a point carries where it came from.
    birth = birth_point(patient, indicator, ref, is_rcpch, rng)
    if birth:
        points.insert(0, birth)

    return {"curves": curves, "points": points, "corrected": corrected_any,
            "unit": INDICATORS[indicator]["unit"], "gender": patient.gender}
