"""The clinic's own table for how often a child with JIA has the eye
checked for uveitis — the rheumatology review of 9 Dec 2026
(SPECIALTY_REVIEW_PLAN), the owner's answer «العيادة تكتب جدول العين».

**The program ships no row.** The published schedules (by JIA category, ANA,
age at onset and years since onset) differ between guidelines and are
revised; which one a clinic follows is its rheumatologist's choice. Each row
here is the clinic's own:

* the JIA categories it covers (none ticked = every category);
* ANA positive, negative or either;
* age at onset — above (``>``) and up to (``≤``), in years, each optional;
* years since onset — above (``>``) and up to (``≤``), each optional;
* every how many months.

The **first** row that matches the child wins, so the clinic writes the
narrow rows first. A row that asks about something the file does not hold —
ANA never written, no onset date — does not match; the program never
assumes. No row matching: the «فحص العين فات ميعاده» alert falls back to the
clinic's one number on the alerts screen, as it worked before.
"""
import json

SETTING = "rheum_eye_schedule"
ANA = ("any", "pos", "neg")
ANA_WORDS = {"pos": "إيجابي", "neg": "سلبي"}
TYPE_FIELD, ANA_FIELD, ONSET_FIELD = "jia_type", "ana_status", "jia_onset_date"


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v and v >= 0 else None


def rows():
    from app.models import Setting

    try:
        got = json.loads(Setting.get(SETTING) or "[]")
    except (TypeError, ValueError):
        return []
    return [r for r in got if isinstance(r, dict) and _num(r.get("months"))]


def clean(row):
    """One row as kept, or ``None`` when it has no months."""
    months = _num(row.get("months"))
    if not months:
        return None
    out = {"types": [t for t in (row.get("types") or []) if t], "ana": row.get("ana") if row.get("ana") in ANA else "any",
           "months": months}
    for k in ("onset_above", "onset_upto", "years_above", "years_upto"):
        v = _num(row.get(k))
        if v is not None:
            out[k] = v
    return out


def set_rows(new):
    from app.models import Setting

    kept = [c for c in (clean(r) for r in new) if c]
    Setting.set(SETTING, json.dumps(kept, ensure_ascii=False))
    return kept


def _in(value, above, upto):
    if above is None and upto is None:
        return True
    if value is None:
        return False
    if above is not None and not value > above:
        return False
    if upto is not None and not value <= upto:
        return False
    return True


def child_facts(patient_id, on=None):
    """What the file holds for the table: the category, ANA, age at onset
    and years since onset (years as decimals, from the dates)."""
    from app.extensions import db
    from app.models import Patient
    from app.utils import jadas, panel_alerts
    from app.utils.clock import local_today

    on = on or local_today()
    child = db.session.get(Patient, patient_id)
    onset = panel_alerts._panel_date(patient_id, ONSET_FIELD)
    dob = getattr(child, "date_of_birth", None)
    return {
        "type": jadas.latest_text(patient_id, TYPE_FIELD),
        "ana": jadas.latest_text(patient_id, ANA_FIELD),
        "onset": onset,
        "onset_age": round((onset - dob).days / 365.25, 2) if onset and dob and onset >= dob else None,
        "years": round((on - onset).days / 365.25, 2) if onset and on >= onset else None,
    }


def matches(row, facts):
    if row.get("types") and (facts.get("type") or "") not in row["types"]:
        return False
    if row.get("ana", "any") != "any" and (facts.get("ana") or "") != ANA_WORDS[row["ana"]]:
        return False
    return (_in(facts.get("onset_age"), row.get("onset_above"), row.get("onset_upto"))
            and _in(facts.get("years"), row.get("years_above"), row.get("years_upto")))


def months_for(patient_id, on=None):
    """``{"months", "row"}`` from the first matching row (``row`` counted
    from 1), or ``None``."""
    table = rows()
    if not table:
        return None
    facts = child_facts(patient_id, on)
    for i, row in enumerate(table, start=1):
        if matches(row, facts):
            return {"months": row["months"], "row": i}
    return None
