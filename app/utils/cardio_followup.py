"""When a child with a septal defect or a duct is next due at the heart
clinic — by the clinic's own table, and the doctor can move it.

The owner, 10 Dec 2026, on the cardiology review's open question (ACC's
pathways for ASD / VSD / PDA / AVSD): *«العيادة هي التي تحدد فترات المتابعة،
والبرنامج يتولى التذكير فقط … يحسب موعد الزيارة القادمة، يعرض المتأخر من
المتابعات، يسمح بتعديل الموعد حسب تقييم الطبيب … ويُفضل أن تكون الفترات
قابلة للتخصيص حسب حجم الفتحة، والأعراض، والنتائج السابقة، وليس التشخيص
وحده»*.

**The program ships no row.** Each row is the clinic's:

* the defects it covers (none ticked = every defect);
* the defect's size — above (``>``) and up to (``≤``), in mm, each optional;
* symptoms at the last review: any, none recorded as «yes», or some;
* every how many months.

The **first** row that matches wins, so the clinic writes the narrow rows
first. A row that asks about something the file does not hold — no size
written, no symptom asked — does not match; nothing is assumed.

The date counts from the **last cardiology review** (the newest day the heart
panel recorded anything). The doctor's own «ميعاد متابعة القلب الجاي», when
written at or after that review, wins over the table — the clinic's interval
is the default, the doctor's assessment of this child is the answer.

**Subtypes and the complex child** (CARDIOLOGY_FOLLOWUP_PLAN.md ق-١,
19 Dec 2026). A row may name subtypes (Secundum, Perimembranous …); such a row
matches only a child whose subtype the doctor wrote — none written, no match.
The table is for an *isolated* defect: a child the doctor marked «مركبة» or
«مستبعدة» on the panel gets no date from it (``facts()["excluded"]``), and the
doctor's own date still works for them. A table written before either existed
reads as it always did: a row with no subtypes asks nothing about them, and a
child with no mark is not excluded.
"""
import json
import math
from datetime import timedelta

SETTING = "cardio_followup_schedule"
PANEL = "cardiology"
DEFECTS = ("ASD", "VSD", "PDA", "AVSD")
SYMPTOMS = ("any", "none", "some")
KIND_FIELD, SIZE_FIELD, OWN_FIELD = "defect_kind", "defect_size_mm", "next_cardio_review"
SYMPTOM_PREFIX = "sym_"
#: The panel's subtype field for each defect (PDA has none in the list).
SUBTYPE_FIELDS = {"ASD": "asd_subtype", "VSD": "vsd_subtype", "AVSD": "avsd_subtype"}
SCOPE_FIELD = "lesion_scope"
#: «مركبة» / «مستبعدة»: not for the isolated-defect table.
EXCLUDED_SCOPES = ("مركبة (جزء من عيب أكبر)", "مستبعدة من متابعة الفتحة المعزولة")


def subtypes():
    """``{defect: [subtype, …]}`` as the panel lists them."""
    from app.utils import panels

    by_code = {f["code"]: f for f in panels.panel(PANEL)["fields"]}
    return {d: list(by_code.get(code, {}).get("options") or [])
            for d, code in SUBTYPE_FIELDS.items()}
MAX_MONTHS = 240


def _study_codes():
    from app.utils import panels

    return {f["code"] for f in panels.panel(PANEL)["fields"] if f.get("from_study")}


def _is_review(code, study=None):
    """A heart review is the doctor filling the panel. A number an echo
    study pulled into it (``from_study`` — EF, LVEDD) does not restart the
    interval, and does not drop the doctor's own next date (code review,
    10 Dec 2026)."""
    return code not in (_study_codes() if study is None else study)


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v >= 0 else None


def rows():
    from app.models import Setting

    try:
        got = json.loads(Setting.get(SETTING) or "[]")
    except (TypeError, ValueError):
        return []
    return [r for r in got if isinstance(r, dict) and _num(r.get("months"))
            and _num(r.get("months")) <= MAX_MONTHS]


def clean(row):
    """One row as kept, or ``None`` when it has no months (or more than
    ``MAX_MONTHS`` — a typo there would put the date past any calendar)."""
    months = _num(row.get("months"))
    if not months or months > MAX_MONTHS:
        return None
    known = {s for opts in subtypes().values() for s in opts}
    out = {"defects": [d for d in (row.get("defects") or []) if d in DEFECTS],
           "symptoms": row.get("symptoms") if row.get("symptoms") in SYMPTOMS else "any",
           "months": months}
    picked = [s for s in (row.get("subtypes") or []) if s in known]
    if picked:
        out["subtypes"] = picked
    for k in ("size_above", "size_upto"):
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


def _panel_rows(patient_id):
    from app.models import Measurement

    return (Measurement.query
            .filter(Measurement.patient_id == patient_id,
                    Measurement.panel == PANEL)
            .order_by(Measurement.recorded_at.desc(), Measurement.id.desc())
            .all())


def _day(row):
    from app.utils.clock import local_date

    return local_date(row.recorded_at) if row.recorded_at else None


def facts(patient_id):
    """What the file holds: the defect, its newest size, the symptoms at the
    last review, the last review's day and the doctor's own date."""
    from app.utils.panel_alerts import _date_in

    study = _study_codes()
    found = [r for r in _panel_rows(patient_id) if _is_review(r.code, study)]
    if not found:
        return {"kind": None, "size": None, "symptoms": None, "last": None,
                "own": None, "subtype": None, "scope": None, "excluded": False}
    last = _day(found[0])
    kind = next((r.value_text for r in found
                 if r.code == KIND_FIELD and r.value_text), None)
    size = next((r.value_num for r in found
                 if r.code == SIZE_FIELD and r.value_num is not None), None)
    # The symptoms asked at the last review (the newest day a review box was
    # written) — a «yes» from a year ago is not today's answer.
    on_last = [r for r in found if _day(r) == last]
    asked = [r for r in on_last if r.code.startswith(SYMPTOM_PREFIX) and r.value_text]
    from app.utils.panels import FLAG_YES

    symptoms = None
    if asked:
        symptoms = "some" if any(r.value_text == FLAG_YES for r in asked) else "none"
    own_row = next((r for r in found if r.code == OWN_FIELD and r.value_text), None)
    own = None
    if own_row is not None and _day(own_row) is not None and _day(own_row) >= last:
        own = _date_in(own_row.value_text)
    sub_code = SUBTYPE_FIELDS.get(kind or "")
    subtype = next((r.value_text for r in found
                    if sub_code and r.code == sub_code and r.value_text), None)
    scope = next((r.value_text for r in found
                  if r.code == SCOPE_FIELD and r.value_text), None)
    return {"kind": kind, "size": size, "symptoms": symptoms, "last": last,
            "own": own, "subtype": subtype, "scope": scope,
            "excluded": scope in EXCLUDED_SCOPES}


def matches(row, got):
    # No ASD / VSD / PDA / AVSD on file: no row is about this child, not even
    # a row with no defect ticked («any defect» is not «no defect»).
    if not got.get("kind"):
        return False
    # The doctor marked the child complex or excluded: the table is for an
    # isolated defect, and none of its rows is about this child.
    if got.get("excluded"):
        return False
    if row.get("defects") and (got.get("kind") or "") not in row["defects"]:
        return False
    if row.get("subtypes") and got.get("subtype") not in row["subtypes"]:
        return False
    if row.get("symptoms", "any") != "any" and got.get("symptoms") != row["symptoms"]:
        return False
    return _in(got.get("size"), row.get("size_above"), row.get("size_upto"))


def _add_months(day, months):
    """Whole months by the calendar; a fraction as days (30.44 a month)."""
    from app.utils.vaccines import add_months

    whole = int(months)
    out = add_months(day, whole) if whole else day
    rest = months - whole
    return out + timedelta(days=round(rest * 30.44)) if rest else out


def next_for(patient_id):
    """``{"due", "last", "by", "months", "row", "facts"}`` — ``by`` is
    ``"doctor"`` or ``"table"`` — or ``None`` when there is no review on
    file, or no date from the doctor and no row for this child."""
    got = facts(patient_id)
    if got["last"] is None:
        return None
    if got["own"] is not None:
        return {"due": got["own"], "last": got["last"], "by": "doctor",
                "months": None, "row": None, "facts": got}
    for i, row in enumerate(rows(), start=1):
        if matches(row, got):
            return {"due": _add_months(got["last"], row["months"]),
                    "last": got["last"], "by": "table", "months": row["months"],
                    "row": i, "facts": got}
    return None


def late(patient_id):
    """The live alert «متابعة القلب فات ميعادها»: the due day gone by."""
    from app.utils.clock import local_today

    got = next_for(patient_id)
    if got is None:
        return None
    today = local_today()
    if got["due"] >= today:
        return None
    return {"date": got["due"], "days": (today - got["due"]).days,
            "by": got["by"], "row": got["row"], "months": got["months"],
            "last": got["last"]}
