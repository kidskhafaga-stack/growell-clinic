"""Caries-risk assessment by the AAPD's own forms — the dentistry review
(SPECIALTY_REVIEW_PLAN), waiting since 29 Nov 2026 for the official form,
which the owner sent on 1 Dec: *Caries-risk Assessment and Management for
Infants, Children, and Adolescents*, The Reference Manual of Pediatric
Dentistry 2026:349-355, Tables 1 (0-5 years) and 2 (≥6 years).

**The form gives no formula, and neither does this.** Its own instruction:
*«Use this balance or imbalance, together with clinical judgment, to assign
a caries risk level of low, moderate, or high based on the preponderance of
factors for the individual.»* So the doctor ticks the factors that apply,
the program counts the «Yes» in each of the form's three columns, and the
level is the doctor's choice in the panel box the catalogue marks
``"calc": "aapd_cra"``. Which form is
by the child's age on the day of the visit.
"""
import json
import os
from functools import lru_cache

from app.extensions import db

_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "caries_risk.json")
COLUMNS = ("high", "moderate", "low")
#: Where the ticked factors are kept, beside the level the doctor chose.
FACTORS_SUFFIX = "_factors"


@lru_cache(maxsize=1)
def catalogue():
    with open(_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def form_key(patient, on):
    """``"0-5"`` or ``"6+"`` by the child's whole years on that day, or
    ``None`` with no date of birth."""
    dob = getattr(patient, "date_of_birth", None)
    if dob is None or on is None:
        return None
    years = on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))
    return "0-5" if years <= catalogue()["forms"]["0-5"]["max_years"] else "6+"


def tally(key, codes):
    """``{column: number of «Yes»}`` for the ticked codes of this form."""
    items = {it["code"]: it for it in catalogue()["forms"][key]["items"]}
    out = dict.fromkeys(COLUMNS, 0)
    for code in codes or ():
        if code in items:
            out[items[code]["column"]] += 1
    return out


def fields_asking(keys):
    """``{code: panel}`` — the level boxes on these panels that carry the form."""
    from app.utils import panels

    out = {}
    for key in keys or ():
        for code, field in panels.field_map(key).items():
            if field.get("calc") == "aapd_cra":
                out.setdefault(code, field.get("borrowed_from") or key)
    return out


def save(visit, form, keys, user_id=None):
    """Keep the ticked factors of the child's form beside the level box. Only
    when the form was on the screen (``cra_shown``); nothing ticked clears."""
    from app.models import Measurement

    key = form_key(visit.patient, visit.visit_date)
    if key is None or form.get("cra_shown") != "1":
        return None
    allowed = [it["code"] for it in catalogue()["forms"][key]["items"]]
    codes = [c for c in allowed if form.get(f"cra_{c}") == "1"]
    for box, panel in fields_asking(keys).items():
        row = Measurement.query.filter_by(visit_id=visit.id, code=box + FACTORS_SUFFIX).first()
        if not codes:
            if row is not None:
                db.session.delete(row)
            continue
        if row is None:
            row = Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                              code=box + FACTORS_SUFFIX, panel=panel)
            db.session.add(row)
        row.value_num, row.value_text, row.recorded_by = None, ",".join(codes)[:80], user_id
    return codes


def state(visit, keys, lang="ar"):
    """What the screen needs: the form for this child, the ticked codes on
    this visit, and the tally — ``None`` when no panel here carries it."""
    from app.models import Measurement

    boxes = fields_asking(keys)
    key = form_key(visit.patient, visit.visit_date)
    if not boxes or key is None:
        return None
    box = next(iter(boxes))
    row = Measurement.query.filter_by(visit_id=visit.id, code=box + FACTORS_SUFFIX).first()
    ticked = [c for c in ((row.value_text or "").split(",") if row else []) if c]
    cat = catalogue()
    return {"box": box, "key": key, "table": cat["forms"][key]["table"], "source": cat["source"],
            "groups": cat["groups"], "items": cat["forms"][key]["items"], "ticked": ticked,
            "tally": tally(key, ticked), "footnotes": cat["footnotes"],
            "instructions": cat["instructions"].get(lang) or cat["instructions"]["ar"]}
