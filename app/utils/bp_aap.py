"""Blood pressure against the AAP 2017 tables — the owner's rules of 29 Nov
2026 (SPECIALTY_REVIEW_PLAN, the endocrinology review).

The numbers are the guideline's, in ``data/aap2017_bp.json`` exactly as
published (Tables 4 and 5, and Table 3 for the stages); nothing here is a
number of ours. What this module decides is only how to **read** them:

* **under one year** — outside the tables: no stage, and said so;
* **1 to under 13** — the systolic and the diastolic each against the
  child's own age, sex and height, the height matched to the nearest of the
  table's seven measured-height columns (the tables are printed «Height
  Percentile or Measured Height», so the measured height is read directly);
  each cut is the lower of the percentile and Table 3's fixed value;
* **13 and over** — Table 3's fixed values only;
* the stage is the higher of the systolic's and the diastolic's;
* **one reading is not a diagnosis** — the guideline asks for repeated
  measurement, and every answer here says so. Table 6, the simplified
  screening table, is not used for any of this.
"""
import json
import os
from functools import lru_cache

_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "aap2017_bp.json")

#: The stages in order; the higher of the two readings' is the answer.
ORDER = ("normal", "elevated", "stage1", "stage2")


@lru_cache(maxsize=1)
def tables():
    with open(_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _years(dob, on):
    if dob is None or on is None:
        return None
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def _column(row, height_cm):
    """The measured-height column nearest this child's height."""
    heights = row["height_cm"]
    return min(heights, key=lambda pct: (abs(heights[pct] - height_cm), int(pct)))


def _stage(value, elevated, stage1, stage2):
    if value is None:
        return None
    if value >= stage2:
        return "stage2"
    if value >= stage1:
        return "stage1"
    if value >= elevated:
        return "elevated"
    return "normal"


def classify(sex, dob, on, sbp=None, dbp=None, height_cm=None):
    """``{"stage", "sbp_stage", "dbp_stage", "rule", "column", "cuts"}`` or
    ``{"stage": None, "why": …}`` when the tables do not reach this child.

    ``sex``: ``male`` or ``female``. ``on``: the day the pressure was taken.
    """
    if sbp is None and dbp is None:
        return {"stage": None, "why": "no_reading"}
    years = _years(dob, on)
    if years is None:
        return {"stage": None, "why": "no_age"}
    if years < 1:
        return {"stage": None, "why": "under_one"}
    t3 = tables()["table3"]
    if years >= 13:
        a = t3["adolescents"]
        sbp_stage = _stage(sbp, a["elevated"]["sbp"], a["stage1"]["sbp"], a["stage2"]["sbp"])
        # Diastolic has no «elevated» band at 13 and over: under 80 is
        # normal, 80–89 stage 1, 90 and over stage 2.
        dbp_stage = _stage(dbp, a["stage1"]["dbp"], a["stage1"]["dbp"], a["stage2"]["dbp"])
        cuts = {"sbp": {"elevated": a["elevated"]["sbp"], "stage1": a["stage1"]["sbp"],
                        "stage2": a["stage2"]["sbp"]},
                "dbp": {"stage1": a["stage1"]["dbp"], "stage2": a["stage2"]["dbp"]}}
        rule, column = "fixed", None
    else:
        if sex not in ("male", "female"):
            return {"stage": None, "why": "no_sex"}
        if not height_cm:
            return {"stage": None, "why": "no_height"}
        row = tables()["boys" if sex == "male" else "girls"][str(years)]
        column = _column(row, float(height_cm))
        c = t3["children"]
        cuts = {}
        for side in ("sbp", "dbp"):
            p = row[side]
            cuts[side] = {"p90": p["p90"][column], "p95": p["p95"][column],
                          "p95_plus12": p["p95_plus12"][column],
                          "elevated": min(p["p90"][column], c["elevated_fixed"][side]),
                          "stage1": min(p["p95"][column], c["stage1_fixed"][side]),
                          "stage2": min(p["p95_plus12"][column], c["stage2_fixed"][side])}
        sbp_stage = _stage(sbp, cuts["sbp"]["elevated"], cuts["sbp"]["stage1"], cuts["sbp"]["stage2"])
        dbp_stage = _stage(dbp, cuts["dbp"]["elevated"], cuts["dbp"]["stage1"], cuts["dbp"]["stage2"])
        rule = "percentile"
    stages = [s for s in (sbp_stage, dbp_stage) if s]
    return {"stage": max(stages, key=ORDER.index) if stages else None,
            "sbp_stage": sbp_stage, "dbp_stage": dbp_stage, "rule": rule,
            "column": column, "cuts": cuts, "years": years}


def latest_for(patient_id):
    """The newest pressure on file classified, with the height of the same
    visit (or the newest height up to that day), or ``None``."""
    from app.extensions import db
    from app.models import GrowthRecord, Patient, Visit, VitalSigns

    row = (db.session.query(VitalSigns, Visit.visit_date)
           .join(Visit, VitalSigns.visit_id == Visit.id)
           .filter(Visit.patient_id == patient_id,
                   db.or_(VitalSigns.bp_systolic.isnot(None), VitalSigns.bp_diastolic.isnot(None)))
           .order_by(Visit.visit_date.desc(), VitalSigns.id.desc()).first())
    if row is None:
        return None
    vitals, on = row
    height = vitals.height_cm
    if not height:
        g = (GrowthRecord.query.filter(GrowthRecord.patient_id == patient_id,
                                       GrowthRecord.height_cm.isnot(None),
                                       GrowthRecord.record_date <= on)
             .order_by(GrowthRecord.record_date.desc()).first())
        height = g.height_cm if g else None
    child = db.session.get(Patient, patient_id)
    got = classify(getattr(child, "gender", None), getattr(child, "date_of_birth", None), on,
                   vitals.bp_systolic, vitals.bp_diastolic, height)
    got.update({"sbp": vitals.bp_systolic, "dbp": vitals.bp_diastolic, "on": on})
    return got
