"""JADAS-10 and cJADAS-10 — the rheumatology review of 9 Dec 2026
(SPECIALTY_REVIEW_PLAN), the owner's answer «JADAS-10».

The score, as the published papers print it (Consolaro et al., Arthritis
Rheum 2009; the footnote of Table 1 in PMC13312513, and PMC10225886 /
PMC10284920 the same):

* the physician's global assessment, 0–10;
* the parent's/child's global assessment, 0–10;
* the active joint count, **cut to a maximum of 10**;
* the ESR normalised to 0–10: ``(ESR mm/h − 20) / 10``, an ESR below 20
  counted as 20 (→ 0) and one above 120 counted as 120 (→ 10).

The simple sum, 0–40. **cJADAS-10** is the same without the ESR, 0–30 —
worked out whenever the three clinical parts are there, so a visit without
a same-day ESR still has a number.

The disease-activity states are the ACR 2021 cutoffs (Trincianti et al.,
Arthritis Rheumatol 2021;73:1966–75, PMC8597164, Table 2), for the two
categories they were made on: oligoarthritis (the definition cohort was
persistent oligoarthritis) and polyarthritis (extended oligoarthritis and
RF-negative polyarthritis). For any other category no state is said — the
paper did not make one, and the program does not borrow it.

Nothing fires on a score: the state is written beside the number, and what
to do about it is the doctor's.
"""
from app.extensions import db

SOURCE = "Consolaro A et al. Arthritis Rheum 2009;61:658–66 (JADAS)"
BANDS_SOURCE = "Trincianti C et al. Arthritis Rheumatol 2021;73:1966–75 (ACR 2021 cutoffs, PMC8597164)"

# Upper edge of each state, inclusive; above the last is high activity.
CUTOFFS = {
    "oligo": {"jadas10": (1.4, 4, 13), "cjadas10": (1.1, 4, 12)},
    "poly": {"jadas10": (2.7, 6, 17), "cjadas10": (2.5, 5, 16)},
}
STATES = ("inactive", "minimal", "moderate", "high")
GROUP_OF = {
    "قليل المفاصل (مستمر)": "oligo",
    "قليل المفاصل (ممتد)": "poly",
    "متعدد المفاصل RF سلبي": "poly",
}


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def esr_part(esr):
    """The ESR on 0–10, or ``None``."""
    esr = _num(esr)
    if esr is None or esr < 0:
        return None
    return (min(max(esr, 20.0), 120.0) - 20.0) / 10.0


def work_out(md, parent, joints, esr=None):
    """``{"jadas10", "cjadas10"}`` — each ``None`` when a part it needs is
    missing or outside its range."""
    md, parent, joints = _num(md), _num(parent), _num(joints)
    ok = (md is not None and 0 <= md <= 10 and parent is not None and 0 <= parent <= 10
          and joints is not None and joints >= 0)
    if not ok:
        return {"jadas10": None, "cjadas10": None}
    clinical = md + parent + min(joints, 10.0)
    e = esr_part(esr)
    return {"jadas10": round(clinical + e, 1) if e is not None else None,
            "cjadas10": round(clinical, 1)}


def state(score, which, jia_type):
    """One of STATES for this category, or ``None`` when the 2021 cutoffs
    were not made for it."""
    group = GROUP_OF.get((jia_type or "").strip())
    if score is None or group is None:
        return None
    for name, edge in zip(STATES, CUTOFFS[group][which]):
        if score <= edge:
            return name
    return "high"


def _fields(keys):
    from app.utils import panels

    out = {}
    for key in keys or ():
        for code, field in panels.field_map(key).items():
            if field.get("calc") in ("jadas10", "cjadas10"):
                out.setdefault(code, (field.get("borrowed_from") or key, field))
    return out


def _parts(rows, src):
    def val(code):
        m = rows.get(code)
        return None if m is None else (m.value_num if m.value_num is not None else m.value_text)
    return val(src.get("md")), val(src.get("parent")), val(src.get("joints")), val(src.get("esr"))


def save(visit, keys, user_id=None):
    """After the panel is saved: each score worked out from this visit's own
    parts. A score typed with its parts missing stays as typed."""
    from app.models import Measurement

    rows = {m.code: m for m in Measurement.query.filter_by(visit_id=visit.id).all()}
    done = {}
    for code, (panel, field) in _fields(keys).items():
        md, parent, joints, esr = _parts(rows, field.get("from") or {})
        value = work_out(md, parent, joints, esr)[field["calc"]]
        if value is None:
            continue
        row = rows.get(code)
        if row is None:
            row = Measurement(patient_id=visit.patient_id, visit_id=visit.id, code=code, panel=panel)
            db.session.add(row)
        row.value_num, row.value_text, row.recorded_by = value, None, user_id
        done[code] = value
    return done


def for_visit(visit, keys):
    """``{code: {"calc", "state", "group"}}`` for the screen: the state of
    the score kept on this visit, for the child's category."""
    from app.models import Measurement

    rows = {m.code: m for m in Measurement.query.filter_by(visit_id=visit.id).all()}
    out = {}
    for code, (_panel, field) in _fields(keys).items():
        src = field.get("from") or {}
        row = rows.get(code)
        kind = rows.get(src.get("type"))
        jia = kind.value_text if kind is not None else None
        if jia is None and src.get("type"):
            jia = latest_text(visit.patient_id, src["type"])
        score = row.value_num if row is not None else None
        out[code] = {"calc": field["calc"], "group": GROUP_OF.get((jia or "").strip()),
                     "state": state(score, field["calc"], jia)}
    return out


def latest_text(patient_id, code):
    """The newest written answer in this box for the child, or ``None``."""
    from app.models import Measurement

    row = (Measurement.query.filter(Measurement.patient_id == patient_id, Measurement.code == code,
                                    Measurement.value_text.isnot(None))
           .order_by(Measurement.recorded_at.desc(), Measurement.id.desc()).first())
    return row.value_text if row is not None else None
