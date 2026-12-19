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

**Rule sets with versions** (ق-٤, 19 Dec 2026 — the owner: «المحرك يقترح من
قواعد العيادة المعتمدة»). Saving the table now writes a *draft* rule set
(``models.CardioRuleSet``) with its source; it suggests nothing until somebody
who works the heart panel approves it. From the first approval on, the newest
approved set is the table, and the old unversioned one is not read again.
Two things are new for a rule set, and only for it — the old table keeps
working exactly as it did until a set is approved:

* a row may ask whether the defect is unrepaired, repaired or has a residual
  defect (``defect_state`` on the panel);
* a row that asks about something the file does not hold **stops the
  engine** instead of being passed over: an earlier, narrower row might have
  been the one, so no date is suggested and the card says what is missing
  («ناقص: الحجم»). Under the old table such a row simply did not match.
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
STATE_FIELD = "defect_state"
#: What a row may ask about the defect itself (ق-٤), and the panel's answers.
STATES = ("any", "unrepaired", "repaired", "residual")
STATE_OF = {"مش مُصلح": "unrepaired", "اتصلح جراحة": "repaired",
            "اتقفل بالقسطرة": "repaired", "فيه عيب متبقي": "residual"}
#: The facts a row can ask for, in the words the card says them.
FACT_NAMES = ("size", "symptoms", "subtype", "state")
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
    if row.get("state") in STATES and row.get("state") != "any":
        out["state"] = row["state"]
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
                "own": None, "subtype": None, "scope": None, "excluded": False,
                "state": None}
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
    state_text = next((r.value_text for r in found
                       if r.code == STATE_FIELD and r.value_text), None)
    return {"kind": kind, "size": size, "symptoms": symptoms, "last": last,
            "own": own, "subtype": subtype, "scope": scope,
            "excluded": scope in EXCLUDED_SCOPES,
            "state": STATE_OF.get(state_text)}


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
    if row.get("state") and got.get("state") != row["state"]:
        return False
    if row.get("symptoms", "any") != "any" and got.get("symptoms") != row["symptoms"]:
        return False
    return _in(got.get("size"), row.get("size_above"), row.get("size_upto"))


def missing(row, got):
    """What ``row`` asks that the file does not hold, as ``FACT_NAMES`` —
    empty when the row can be judged. A row that is already ruled out by
    what *is* on file (another defect, another subtype, a size outside it)
    needs nothing more, so it misses nothing."""
    if not got.get("kind") or got.get("excluded"):
        return []
    if row.get("defects") and got["kind"] not in row["defects"]:
        return []
    if row.get("subtypes") and got.get("subtype") is not None \
            and got["subtype"] not in row["subtypes"]:
        return []
    if row.get("state") and got.get("state") is not None and got["state"] != row["state"]:
        return []
    if row.get("symptoms", "any") != "any" and got.get("symptoms") is not None \
            and got["symptoms"] != row["symptoms"]:
        return []
    asks_size = row.get("size_above") is not None or row.get("size_upto") is not None
    if asks_size and got.get("size") is not None \
            and not _in(got["size"], row.get("size_above"), row.get("size_upto")):
        return []
    out = []
    if asks_size and got.get("size") is None:
        out.append("size")
    if row.get("symptoms", "any") != "any" and got.get("symptoms") is None:
        out.append("symptoms")
    if row.get("subtypes") and got.get("subtype") is None:
        out.append("subtype")
    if row.get("state") and got.get("state") is None:
        out.append("state")
    return out


# ------------------------------------------------------------- rule sets
def approved_set():
    """The newest approved rule set, or ``None``."""
    from app.models import CardioRuleSet

    return (CardioRuleSet.query.filter_by(status="approved")
            .order_by(CardioRuleSet.version.desc()).first())


def rules_mode():
    """Has any rule set ever been approved? From then on the old table is
    not read — retiring every set leaves no table, not the old one back."""
    from app.models import CardioRuleSet

    return CardioRuleSet.query.filter(CardioRuleSet.approved_at.isnot(None)).first() is not None


def active_rows():
    """The rows that suggest dates today: the approved set's, or the old
    table's while no set was ever approved."""
    if rules_mode():
        got = approved_set()
        return got.rows if got else []
    return rows()


def can_approve(user):
    """Who approves a rule set: a doctor who works the heart panel (the
    owner: «دكتور القلب يعتمدها»). An administrator alone does not."""
    if not getattr(user, "is_authenticated", False):
        return False
    panels_ = [p.strip() for p in (getattr(user, "specialty_panels", None) or "").split(",")]
    return PANEL in panels_


def save_draft(new_rows, user, source, source_ref=None, notes=None):
    """A new draft version from the screen's rows. ``source`` is required."""
    from app.extensions import db
    from app.models import CardioRuleSet

    source = (source or "").strip()[:300]
    if not source:
        raise ValueError("source")
    kept = [c for c in (clean(r) for r in new_rows) if c]
    top = db.session.query(db.func.max(CardioRuleSet.version)).scalar() or 0
    rs = CardioRuleSet(version=top + 1, status="draft", source=source,
                       source_ref=(source_ref or "").strip()[:200] or None,
                       notes=(notes or "").strip()[:1000] or None,
                       rows_json=json.dumps(kept, ensure_ascii=False),
                       written_by=user.id)
    db.session.add(rs)
    db.session.flush()
    return rs


def approve(rule_set, user):
    """Approve a draft; the set approved before it is retired. Returns the
    retired one, if any."""
    from datetime import datetime

    if rule_set.status != "draft":
        raise ValueError("not_draft")
    if not can_approve(user):
        raise PermissionError("cardio_rules_approve")
    before = approved_set()
    now = datetime.utcnow()
    if before is not None:
        before.status, before.retired_by, before.retired_at = "retired", user.id, now
    rule_set.status, rule_set.approved_by, rule_set.approved_at = "approved", user.id, now
    return before


def retire(rule_set, user):
    from datetime import datetime

    if rule_set.status != "approved":
        raise ValueError("not_approved")
    rule_set.status, rule_set.retired_by, rule_set.retired_at = "retired", user.id, datetime.utcnow()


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
    if rules_mode():
        rs = approved_set()
        if rs is None:
            return None
        base = {"last": got["last"], "by": "rules", "version": rs.version,
                "source": rs.source, "rule_set_id": rs.id, "facts": got}
        for i, row in enumerate(rs.rows, start=1):
            need = missing(row, got)
            if need:
                # An earlier, narrower row might have been the one: suggest
                # nothing and say what the file lacks.
                return dict(base, due=None, months=None, row=i, missing=need)
            if matches(row, got):
                return dict(base, due=_add_months(got["last"], row["months"]),
                            months=row["months"], row=i, missing=[])
        return None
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
    if got is None or got.get("due") is None:
        return None
    today = local_today()
    if got["due"] >= today:
        return None
    return {"date": got["due"], "days": (today - got["due"]).days,
            "by": got["by"], "row": got["row"], "months": got["months"],
            "last": got["last"]}
