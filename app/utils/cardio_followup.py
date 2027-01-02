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

**The suggestion and the doctor's answer** (ق-٥). The card under the panel
offers the suggestion and the doctor answers it: «موافق», or another date
with a reason that cannot be left empty — and a date with a reason when the
engine stopped on a missing fact. Each answer is a ``CardioFollowupDecision``
row that keeps what was suggested (version, source, row, facts) beside what
was chosen; it is tied to the heart review it was made on, so a newer review
asks again. Who wins, in order: the doctor's own «ميعاد متابعة القلب الجاي»
written on the panel (as since 10 Dec), then the answer for this review, then
the suggestion.

**After the repair** (ق-٦, 19 Dec 2026). A repaired defect follows its own
rows, and three things in a rule set's row are for it alone:

* how it was closed — surgery or catheter — read from the same «حالة العيب»
  the doctor writes («اتصلح جراحة» / «اتقفل بالقسطرة»); a residual defect
  says nothing about how, so a row that asks does not match it;
* months since the repair, from / up to — the date is the panel's
  «تاريخ التدخل اللي اتعمل» (the intervention fields, PR #588), read only for
  a repaired or residual defect, never typed again;
* counting the months **from the repair** instead of from the last review,
  for the visits fixed to the operation (a month after, six months after).

A row that asks for the repair's date when the file has none stops the
engine like any missing fact («ناقص: تاريخ التدخل»). The program ships no
row here either — the intervals are the clinic's, from its source.

**What ACC 2026's pathways ask** (ق-٤ب, 22 Dec 2026). The guideline's
figures give ranges by age and by findings, not one number per defect, so a
rule set's row may now also say:

* the child's age at the last review, above / up to, in months;
* the interval as a range in weeks, months or years («every 3–6 months») —
  the date suggested is the range's start, the range is shown beside it, a
  date the doctor picks inside it needs no reason (ACC point 6: the clinician
  chooses within the range), and the visit is late only once the range ends;
* findings the doctor writes on the panel — the shunt significant, the right
  or the left heart dilated, a concern for pulmonary vascular disease, the PDA
  silent or audible, the residual defect, the left AV valve's regurgitation
  (``COND_FIELDS``); a row asking one the file does not hold stops the engine;
* what the pathway does instead of a date: discharge from heart follow-up,
  consider an intervention, or evaluate further (catheterisation) — shown, and
  the doctor answers it like any suggestion;
* counting from the date of birth («follow up at 1 y of age», «at 3–5 y of
  age») as well as from the last review or the repair;
* the tests for the visit (echo, ECG, chest X-ray — needed or «if needed»),
  a short note and where in the source the row comes from.

None of it is read under the old table, which works as it did.

**A draft from ACC 2026's figures** (ق-٤ج). ``data/cardio_acc2026_draft.json``
holds rows transcribed from Figures 2–11, each with its figure and page. A
button on the table saves them as a *draft* version; like any draft it
suggests nothing until a heart doctor checks the rows against the figures and
approves. The program still decides no interval of its own: the rows are the
guideline's, and the approval is the clinic's.

**The reminder** (ق-٧, 22 Dec 2026). The request asked for alerts and
reminders built from what exists, and for them not to run on real patients
before the cardiologist has reviewed the results. So the reminder is **off
until a doctor who works the heart panel switches it on** (``can_approve`` —
the administrator alone cannot), and the switch keeps who turned it on and
when. Once on:

* the day's work list (``utils/worklist``) gets the children whose heart
  follow-up is due within the clinic's days (``cardio_fu_remind_days``) or
  already late, with **no appointment booked** from today on;
* the message is its own type, ``cardio_followup_due``, worded by the clinic
  in the templates like every other, and pressed by a person;
* nobody is reminded twice inside ``REMIND_GUARD_DAYS``, and a reminder
  waiting in the queue is dropped if the family books before it leaves.

The live alert «متابعة القلب فات ميعادها» on the visit screen is not touched
by the switch: it was already there (PR #630) and stays as it was.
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
FACT_NAMES = ("size", "symptoms", "subtype", "state", "repair_date")
#: How a repaired defect was closed (ق-٦), from the «حالة العيب» text.
HOWS = ("any", "surgery", "catheter")
HOW_OF = {"اتصلح جراحة": "surgery", "اتقفل بالقسطرة": "catheter"}
#: The panel's «تاريخ التدخل اللي اتعمل» (PR #588).
DONE_FIELD = "intervention_done_on"
#: Where a row's months count from.
ANCHORS = ("review", "repair", "birth")
#: ق-١ (the owner, 2 Jan 2027: «كل فتحة بسطرها»): up to three defects, each
#: with its own type, subtype, size, state and repair date. The first is the
#: panel's fields as they always were; the second and third carry «_2», «_3».
COUNT_FIELD = "defect_count"
COUNT_OPTIONS = ("فتحة واحدة", "فتحتين", "تلات فتحات")
SLOTS = (1, 2, 3)


def slot_codes(slot):
    """The panel's codes for one defect: ``kind``, ``subtypes`` (by defect),
    ``size``, ``state`` and ``done`` (its repair date)."""
    if slot == 1:
        return {"kind": KIND_FIELD, "subtypes": dict(SUBTYPE_FIELDS), "size": SIZE_FIELD,
                "state": STATE_FIELD, "done": DONE_FIELD}
    return {"kind": f"{KIND_FIELD}_{slot}",
            "subtypes": {k: f"{v}_{slot}" for k, v in SUBTYPE_FIELDS.items()},
            "size": f"{SIZE_FIELD}_{slot}", "state": f"{STATE_FIELD}_{slot}",
            "done": f"defect_repaired_on_{slot}"}


#: «مركبة» / «مستبعدة»: not for the isolated-defect table.
EXCLUDED_SCOPES = ("مركبة (جزء من عيب أكبر)", "مستبعدة من متابعة الفتحة المعزولة")

# ق-٤ب: the findings ACC 2026's figures branch on, as panel fields the doctor
# writes. A row asks for some of their answers; the program guesses none.
COND_FIELDS = ("hemo_significant", "rv_dilation", "lv_dilation", "pvd_concern",
               "pda_character", "residual_grade", "av_regurg")
# One unit in months, the same 30.4375-day month the rest of this file uses.
UNITS = {"week": 7 / 30.4375, "month": 1.0, "year": 12.0}
TESTS = ("TTE", "ECG", "CXR")
TEST_LEVELS = ("yes", "maybe")
ACTIONS = ("follow", "discharge", "refer", "evaluate")


def subtypes():
    """``{defect: [subtype, …]}`` as the panel lists them."""
    from app.utils import panels

    by_code = {f["code"]: f for f in panels.panel(PANEL)["fields"]}
    return {d: list(by_code.get(code, {}).get("options") or [])
            for d, code in SUBTYPE_FIELDS.items()}
MAX_MONTHS = 240
# How many rows the screen reads back. ACC's ten figures alone are 57 rows.
MAX_ROWS = 120
ACC_DRAFT = "cardio_acc2026_draft.json"


def acc_draft():
    """The rows transcribed from ACC 2026's figures, with their source."""
    import os

    from flask import current_app

    path = os.path.join(current_app.root_path, "data", ACC_DRAFT)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def start_acc_draft(user):
    """Save ACC 2026's rows as a new draft version — nothing more."""
    got = acc_draft()
    return save_draft(got["rows"], user, got["source"], got.get("source_ref"), got.get("notes"))


def cond_options():
    """``{code: [answer, …]}`` for ``COND_FIELDS``, as the panel lists them."""
    from app.utils import panels

    by_code = {f["code"]: f for f in panels.panel(PANEL)["fields"]}
    return {c: list(by_code.get(c, {}).get("options") or []) for c in COND_FIELDS}


def cond_label(code, lang="ar"):
    from app.utils import panels

    f = next((f for f in panels.panel(PANEL)["fields"] if f["code"] == code), {})
    return f.get("label_" + lang) or f.get("label_ar") or code


def record_answer(visit, value, user_id=None):
    """The doctor's tap on an answer the card asked for (22 Dec 2026).

    ``value`` is ``"<code>:<answer>"`` from the button, and is taken only for
    a finding a rule may ask about (``COND_FIELDS``) and an answer the panel
    offers. It is saved on *this* visit, as if ticked in the panel, by the
    same Save that keeps everything else the doctor wrote — the card asks,
    the doctor answers, nothing is lost and nothing is guessed.

    A finding the panel shows only after another answer (the PDA's
    description after «PDA») would be dropped by the next Save if that
    answer were not on today's visit, so the newest one on the file is
    copied onto it too — the answer the card itself was built from. Returns
    ``(code, answer)`` when something was written, else ``None``.
    """
    from app.extensions import db
    from app.models import Measurement
    from app.utils import panels

    code, _, answer = (value or "").partition(":")
    code, answer = code.strip(), answer.strip()
    if code not in COND_FIELDS or answer not in cond_options().get(code, []):
        return None
    by_code = {f["code"]: f for f in panels.panel(PANEL)["fields"]}
    today = {r.code: r for r in Measurement.query.filter_by(visit_id=visit.id).all()}
    cond = by_code[code].get("show_if") or {}
    if cond.get("code"):
        # ق-١: «وصف الـ PDA» belongs to whichever defect is the PDA — the
        # first, the second or the third (``also``).
        wanted = cond.get("in") or []
        parents = [cond["code"]] + list(cond.get("also") or [])
        if not any(today.get(c) is not None and today[c].value_text in wanted for c in parents):
            for parent in parents:
                if today.get(parent) is not None and today[parent].value_text:
                    continue        # today says another defect there
                newest = (Measurement.query
                          .filter(Measurement.patient_id == visit.patient_id,
                                  Measurement.code == parent,
                                  Measurement.value_text.isnot(None))
                          .order_by(Measurement.recorded_at.desc(), Measurement.id.desc())
                          .first())
                if newest is not None and newest.value_text in wanted:
                    db.session.add(Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                                               code=parent, panel=PANEL, value_text=newest.value_text,
                                               recorded_by=user_id))
                    if parent != cond["code"]:
                        _carry_count(visit, today, user_id)
                    break
            else:
                return None
    row = today.get(code)
    if row is None:
        row = Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                          code=code, panel=PANEL, recorded_by=user_id)
        db.session.add(row)
    row.panel, row.value_num, row.value_text = PANEL, None, answer
    return code, answer


def _carry_count(visit, today, user_id):
    """A second or third defect is shown only under «عدد الفتحات»: copy the
    newest count onto this visit when it has none, so the Save keeps it."""
    from app.extensions import db
    from app.models import Measurement

    if today.get(COUNT_FIELD) is not None and today[COUNT_FIELD].value_text:
        return
    newest = (Measurement.query
              .filter(Measurement.patient_id == visit.patient_id,
                      Measurement.code == COUNT_FIELD, Measurement.value_text.isnot(None))
              .order_by(Measurement.recorded_at.desc(), Measurement.id.desc()).first())
    if newest is not None:
        db.session.add(Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                                   code=COUNT_FIELD, panel=PANEL, value_text=newest.value_text,
                                   recorded_by=user_id))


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


def _interval(row):
    """``(months, months_to, extra)`` from a row: the range in its unit
    (ق-٤ب), else the old «months». ``months`` is ``None`` when there is none
    or it is past ``MAX_MONTHS`` — a typo there would put the date past any
    calendar."""
    unit = row.get("unit") if row.get("unit") in UNITS else None
    every = _num(row.get("every"))
    if unit and every:
        months = every * UNITS[unit]
        if months > MAX_MONTHS:
            return None, None, {}
        extra = {"unit": unit, "every": every}
        upto = _num(row.get("every_to"))
        months_to = None
        if upto and upto > every and upto * UNITS[unit] <= MAX_MONTHS:
            extra["every_to"] = upto
            months_to = upto * UNITS[unit]
        return round(months, 4), (round(months_to, 4) if months_to else None), extra
    months = _num(row.get("months"))
    if not months or months > MAX_MONTHS:
        return None, None, {}
    return months, None, {}


def clean(row):
    """One row as kept, or ``None`` when it has no interval — unless it is a
    row whose pathway ends in something other than a date (ق-٤ب)."""
    action = row.get("action") if row.get("action") in ACTIONS else "follow"
    months, months_to, extra = _interval(row)
    if action == "follow" and not months:
        return None
    known = {s for opts in subtypes().values() for s in opts}
    out = {"defects": [d for d in (row.get("defects") or []) if d in DEFECTS],
           "symptoms": row.get("symptoms") if row.get("symptoms") in SYMPTOMS else "any"}
    if action == "follow":
        out["months"] = months
        if months_to:
            out["months_to"] = months_to
        out.update(extra)
    else:
        out["action"] = action
    picked = [s for s in (row.get("subtypes") or []) if s in known]
    if picked:
        out["subtypes"] = picked
    if row.get("state") in STATES and row.get("state") != "any":
        out["state"] = row["state"]
    for k in ("size_above", "size_upto", "since_above", "since_upto"):
        v = _num(row.get(k))
        if v is not None:
            out[k] = v
    # After the repair (ق-٦): how it was closed, and the months counted from
    # the repair. Kept only when set, so an older row reads as it was.
    if row.get("how") in HOWS and row.get("how") != "any":
        out["how"] = row["how"]
    if row.get("anchor") in ("repair", "birth"):
        out["anchor"] = row["anchor"]
    # ق-٤ب: age, findings, tests, a note and the place in the source.
    for k in ("age_above", "age_upto"):
        v = _num(row.get(k))
        if v is not None and v <= MAX_MONTHS:
            out[k] = v
    opts = cond_options()
    conds = {}
    for code, allowed in (row.get("conds") or {}).items():
        if code in opts and isinstance(allowed, (list, tuple)):
            keep = [a for a in opts[code] if a in allowed]
            # Every answer ticked asks nothing, but still needs it written.
            if keep:
                conds[code] = keep
    if conds:
        out["conds"] = conds
    tests = {k: v for k, v in (row.get("tests") or {}).items()
             if k in TESTS and v in TEST_LEVELS}
    if tests:
        out["tests"] = {k: tests[k] for k in TESTS if k in tests}
    for k, n in (("note", 300), ("ref", 120)):
        v = (row.get(k) or "").strip()[:n] if isinstance(row.get(k), str) else ""
        if v:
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


def defect_count(patient_id, rows=None):
    """How many defects the doctor wrote (the newest «عدد الفتحات»); one
    when it was never answered, as before ق-١."""
    rows = _panel_rows(patient_id) if rows is None else rows
    said = next((r.value_text for r in rows if r.code == COUNT_FIELD and r.value_text), None)
    return COUNT_OPTIONS.index(said) + 1 if said in COUNT_OPTIONS else 1


def all_facts(patient_id):
    """``facts`` for every defect the doctor wrote, in their order — only
    the ones with a type. What is the child's and not one defect's (the
    symptoms, the review, the doctor's own date, «مركبة», the findings) is
    the same in each."""
    rows = _panel_rows(patient_id)
    out = []
    for slot in SLOTS[:defect_count(patient_id, rows)]:
        got = facts(patient_id, slot=slot, _rows=rows)
        if got["kind"]:
            out.append(got)
    return out


def facts(patient_id, slot=1, _rows=None):
    """What the file holds: the defect, its newest size, the symptoms at the
    last review, the last review's day and the doctor's own date. ``slot``
    2 or 3 is the second or third defect (ق-١); those carry ``slot``."""
    from app.utils.panel_alerts import _date_in

    codes = slot_codes(slot)
    study = _study_codes()
    rows = _panel_rows(patient_id) if _rows is None else _rows
    found = [r for r in rows if _is_review(r.code, study)]
    if not found:
        return {"kind": None, "size": None, "symptoms": None, "last": None,
                "own": None, "subtype": None, "scope": None, "excluded": False,
                "state": None, "how": None, "repaired_on": None, "since": None,
                "age": None, "born": None, "conds": {}, **({"slot": slot} if slot != 1 else {})}
    last = _day(found[0])
    kind = next((r.value_text for r in found
                 if r.code == codes["kind"] and r.value_text), None)
    # The newest size from every row of it — the size box reads the echo's
    # «قطر الفتحة» (`from_study`, ق-٢), so, like EF, writing it alone is not a
    # review; but a size is a size, and the rules need the newest one.
    size = next((r.value_num for r in rows
                 if r.code == codes["size"] and r.value_num is not None), None)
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
    sub_code = codes["subtypes"].get(kind or "")
    subtype = next((r.value_text for r in found
                    if sub_code and r.code == sub_code and r.value_text), None)
    scope = next((r.value_text for r in found
                  if r.code == SCOPE_FIELD and r.value_text), None)
    state_text = next((r.value_text for r in found
                       if r.code == codes["state"] and r.value_text), None)
    state = STATE_OF.get(state_text)
    # The repair's date: the panel's intervention date, read only once the
    # doctor says the defect was closed — the same box also dates an ablation
    # or a device, which is not this defect's repair.
    repaired_on = since = None
    if state in ("repaired", "residual"):
        done = next((r for r in rows if r.code == codes["done"] and r.value_text), None)
        repaired_on = _date_in(done.value_text) if done is not None else None
        if repaired_on is not None:
            from app.utils.clock import local_today
            since = round(max(0, (local_today() - repaired_on).days) / 30.4375, 1)
    # ق-٤ب: the child's age at that review, and the findings as written last.
    from app.extensions import db
    from app.models import Patient

    child = db.session.get(Patient, patient_id)
    dob = getattr(child, "date_of_birth", None)
    age = round((last - dob).days / 30.4375, 1) if dob and last >= dob else None
    conds = {}
    for code in COND_FIELDS:
        v = next((r.value_text for r in found if r.code == code and r.value_text), None)
        if v is not None:
            conds[code] = v
    out = {"kind": kind, "size": size, "symptoms": symptoms, "last": last,
           "own": own, "subtype": subtype, "scope": scope,
           "excluded": scope in EXCLUDED_SCOPES,
           "state": state, "how": HOW_OF.get(state_text),
           "repaired_on": repaired_on, "since": since,
           "age": age, "born": dob, "conds": conds}
    if slot != 1:
        out["slot"] = slot
    return out


def _asks_repair(row):
    return (row.get("since_above") is not None or row.get("since_upto") is not None
            or row.get("anchor") == "repair")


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
    if row.get("how") and got.get("how") != row["how"]:
        return False
    if _asks_repair(row) and got.get("repaired_on") is None:
        return False
    if not _in(got.get("since"), row.get("since_above"), row.get("since_upto")):
        return False
    if not _in(got.get("age"), row.get("age_above"), row.get("age_upto")):
        return False
    if row.get("anchor") == "birth" and got.get("born") is None:
        return False
    have = got.get("conds") or {}
    for code, allowed in (row.get("conds") or {}).items():
        if have.get(code) not in allowed:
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
    # How it was closed is known from the state: a state on file that is not
    # this «how» (unrepaired, residual, the other way) rules the row out.
    if row.get("how") and got.get("state") is not None and got.get("how") != row["how"]:
        return []
    if got.get("since") is not None \
            and not _in(got["since"], row.get("since_above"), row.get("since_upto")):
        return []
    asks_age = row.get("age_above") is not None or row.get("age_upto") is not None
    if asks_age and got.get("age") is not None \
            and not _in(got["age"], row.get("age_above"), row.get("age_upto")):
        return []
    have = got.get("conds") or {}
    for code, allowed in (row.get("conds") or {}).items():
        if code in have and have[code] not in allowed:
            return []
    out = []
    if asks_size and got.get("size") is None:
        out.append("size")
    if row.get("symptoms", "any") != "any" and got.get("symptoms") is None:
        out.append("symptoms")
    if row.get("subtypes") and got.get("subtype") is None:
        out.append("subtype")
    if (row.get("state") or row.get("how") or _asks_repair(row)) and got.get("state") is None:
        out.append("state")
    if _asks_repair(row) and got.get("state") is not None and got.get("repaired_on") is None:
        # Not repaired at all is not «missing a date»: such a row is about
        # another child, unless the row itself asks for a repaired state.
        if got["state"] in ("repaired", "residual"):
            out.append("repair_date")
    if (asks_age or row.get("anchor") == "birth") and got.get("age") is None:
        out.append("age")
    out += ["cond_" + code for code in (row.get("conds") or {}) if code not in have]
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
    ``"doctor"``, ``"decision"``, ``"rules"`` or ``"table"`` — or ``None``
    when there is no review on file, or no date from the doctor and no row
    for this child."""
    got = facts(patient_id)
    if got["last"] is None:
        return None
    if got["own"] is not None:
        return {"due": got["own"], "last": got["last"], "by": "doctor",
                "months": None, "row": None, "facts": got}
    dec = decision_for(patient_id, got["last"])
    if dec is not None:
        return {"due": dec.final_due, "due_to": dec.final_due_to, "last": got["last"], "by": "decision",
                "months": dec.months, "row": dec.row, "version": dec.rule_version,
                "source": dec.rule_source, "decision": dec, "facts": got,
                "missing": [], "each": _each(patient_id)}
    return suggest_all(patient_id)


def _each(patient_id):
    """Every defect with the program's suggestion for it — for the card and
    the list to name each one (ق-١). Empty for a child with one defect."""
    every = all_facts(patient_id)
    if len(every) < 2:
        return []
    return [{"facts": got, "sug": suggest(patient_id, got)} for got in every]


def suggest_all(patient_id):
    """The suggestion for the child when they have more than one defect
    (ق-١): one for each, and the card follows the one that matters first —

    * a defect whose row lacks a fact stops everything, as one defect does:
      the rules refuse to suggest while something is missing, and the missing
      defect might have been the earliest;
    * otherwise the nearest date;
    * otherwise the first one whose pathway ends in a step (refer, evaluate,
      discharge).

    With one defect this is ``suggest`` exactly."""
    every = all_facts(patient_id)
    if len(every) < 2:
        return suggest(patient_id, every[0] if every else None)
    each = [{"facts": got, "sug": suggest(patient_id, got)} for got in every]
    sugs = [e["sug"] for e in each if e["sug"]]
    pick = next((s for s in sugs if s.get("missing")), None)
    if pick is None:
        dated = [s for s in sugs if s.get("due")]
        if dated:
            pick = min(dated, key=lambda s: (s["due"], s["facts"].get("slot", 1)))
    if pick is None:
        pick = next((s for s in sugs if s.get("action")), None)
    if pick is None:
        return None
    return dict(pick, each=each)


def suggest(patient_id, got=None):
    """The program's suggestion alone — the table or the approved rules,
    ignoring the doctor's own date and any answer already given."""
    got = got or facts(patient_id)
    if got["last"] is None:
        return None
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
                if row.get("action") in ACTIONS[1:]:
                    # ق-٤ب: the pathway ends in something other than a date.
                    return dict(base, due=None, months=None, row=i, missing=[],
                                action=row["action"], rule=row)
                # ق-٦: the visits fixed to the operation count from it.
                # ق-٤ب: «at 1 y of age», «at 3–5 y of age» count from birth.
                start = {"repair": got["repaired_on"],
                         "birth": got.get("born")}.get(row.get("anchor"), got["last"])
                due_to = (_add_months(start, row["months_to"])
                          if row.get("months_to") else None)
                return dict(base, due=_add_months(start, row["months"]),
                            due_to=due_to, months=row["months"], row=i, missing=[],
                            anchor=row.get("anchor") or "review", rule=row)
        return None
    for i, row in enumerate(rows(), start=1):
        if matches(row, got):
            return {"due": _add_months(got["last"], row["months"]),
                    "last": got["last"], "by": "table", "months": row["months"],
                    "row": i, "facts": got}
    return None


def decision_for(patient_id, last):
    """The newest answer given for the heart review on ``last``."""
    from app.models import CardioFollowupDecision

    if last is None:
        return None
    return (CardioFollowupDecision.query
            .filter_by(patient_id=patient_id, last_review=last)
            .order_by(CardioFollowupDecision.decided_at.desc(),
                      CardioFollowupDecision.id.desc()).first())


def history(patient_id, limit=10):
    from app.models import CardioFollowupDecision

    return (CardioFollowupDecision.query.filter_by(patient_id=patient_id)
            .order_by(CardioFollowupDecision.decided_at.desc(),
                      CardioFollowupDecision.id.desc()).limit(limit).all())


REASON_MIN = 3


class NotDecided(ValueError):
    """Why an answer was not kept: ``nothing`` (no review / nothing to
    answer), ``no_suggestion`` (an «موافق» with nothing suggested),
    ``date``, ``before_review`` or ``reason``."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


def decide(patient_id, user, action, due=None, reason=None, visit_id=None):
    """Keep the doctor's answer to the suggestion as it stands **now** —
    worked out again here, never taken from the form."""
    from app.extensions import db
    from app.models import CardioFollowupDecision

    got = facts(patient_id)
    if got["last"] is None or not got["kind"]:
        raise NotDecided("nothing")
    sug = suggest_all(patient_id)
    if sug and sug.get("facts"):
        got = sug["facts"]      # the defect the suggestion came from (ق-١)
    reason = (reason or "").strip()[:500]
    if action == "accept":
        if not sug or not sug.get("due"):
            raise NotDecided("no_suggestion")
        status, final = "accepted", sug["due"]
    elif action == "change":
        from app.utils.panel_alerts import _date_in

        final = _date_in(due or "")
        if final is None:
            raise NotDecided("date")
        if final < got["last"]:
            raise NotDecided("before_review")
        # ق-٤ب: a day inside the row's range is the doctor's choice the
        # source itself leaves to them — no reason asked for it.
        inside = bool(sug and sug.get("due") and sug.get("due_to")
                      and sug["due"] <= final <= sug["due_to"])
        if len(reason) < REASON_MIN and not inside:
            raise NotDecided("reason")
        status = "changed"
        # The suggested date itself, typed: that is an «موافق».
        if sug and sug.get("due") == final:
            status = "accepted"
    else:
        raise NotDecided("nothing")
    facts_kept = {k: (v.isoformat() if hasattr(v, "isoformat") else v)
                  for k, v in got.items()}
    if sug and sug.get("each"):
        # Every defect as it stood, so the answer can be read back whole.
        facts_kept["defects"] = [
            {"slot": e["facts"].get("slot", 1), "kind": e["facts"]["kind"],
             "subtype": e["facts"]["subtype"], "state": e["facts"]["state"],
             "size": e["facts"]["size"],
             "due": (e["sug"] or {}).get("due").isoformat() if (e["sug"] or {}).get("due") else None,
             "missing": (e["sug"] or {}).get("missing") or []}
            for e in sug["each"]]
    row = CardioFollowupDecision(
        patient_id=patient_id, visit_id=visit_id, last_review=got["last"],
        rule_set_id=(sug or {}).get("rule_set_id"),
        rule_version=(sug or {}).get("version"),
        rule_source=((sug or {}).get("source") or None),
        basis=(sug or {}).get("by") or "none",
        row=(sug or {}).get("row"), months=(sug or {}).get("months"),
        suggested_due=(sug or {}).get("due"),
        missing_json=json.dumps((sug or {}).get("missing") or []),
        facts_json=json.dumps(facts_kept, ensure_ascii=False),
        status=status, final_due=final, reason=reason or None,
        # Accepting a range accepts the range; a day the doctor picked is a day.
        final_due_to=((sug or {}).get("due_to") if status == "accepted" else None),
        decided_by=user.id)
    db.session.add(row)
    db.session.flush()
    return row


def late(patient_id):
    """The live alert «متابعة القلب فات ميعادها»: the due day gone by."""
    from app.utils.clock import local_today

    got = next_for(patient_id)
    if got is None or got.get("due") is None:
        return None
    today = local_today()
    # ق-٤ب: a range is late once it ends, not the day it opens.
    due = got.get("due_to") or got["due"]
    if due >= today:
        return None
    return {"date": due, "days": (today - due).days,
            "by": got["by"], "row": got["row"], "months": got["months"],
            "last": got["last"]}


# ------------------------------------------------------------- the list
def _weight(patient):
    """The last two weights with their Z, from the growth records as the
    growth chart computes them (``growth.summarise``) — nothing worked out
    here. ``{"kg", "z", "date", "prev_z", "prev_date"}`` or ``None``."""
    from app.models import GrowthRecord
    from app.utils import growth

    recs = (GrowthRecord.query
            .filter(GrowthRecord.patient_id == patient.id, GrowthRecord.weight_kg.isnot(None))
            .order_by(GrowthRecord.record_date.desc(), GrowthRecord.id.desc()).limit(2).all())
    if not recs:
        return None

    def _z(rec):
        row = next((r for r in growth.summarise(patient, rec)
                    if r["indicator"] == "wfa"), None)
        return row.get("z") if row else None

    out = {"kg": recs[0].weight_kg, "date": recs[0].record_date, "z": _z(recs[0]),
           "prev_z": None, "prev_date": None}
    if len(recs) > 1:
        out["prev_z"], out["prev_date"] = _z(recs[1]), recs[1].record_date
    return out


def children(defect=None, state=None, only=None):
    """«قايمة أطفال الفتحات» (ق-٨): every child with a defect written on the
    heart panel, each with what the follow-up card says about them — the
    same ``facts`` and ``next_for`` the visit screen reads, so the list and
    the card never disagree. ``only`` is ``"late"`` or ``"missing"``.

    Ordered by what needs doing: late first (the latest at the top), then
    a fact missing, then the nearest date, then no date at all."""
    from app.extensions import db
    from app.models import Measurement, Patient
    from app.utils.clock import local_today

    ids = [pid for (pid,) in db.session.query(Measurement.patient_id)
           .filter(Measurement.panel == PANEL, Measurement.code == KIND_FIELD,
                   Measurement.value_text.isnot(None)).distinct().all()]
    today = local_today()
    out = []
    for pid in ids:
        patient = db.session.get(Patient, pid)
        if patient is None or not patient.is_active:
            continue                        # an archived file is not followed
        every = all_facts(pid)
        if not every:
            continue
        got = every[0]
        # ق-١: a child with an ASD and a PDA is on the ASD list and the PDA
        # list; the state filter asks the same of any of their defects.
        if defect and defect not in [g["kind"] for g in every]:
            continue
        if state and state not in [(g["state"] or "unknown") for g in every]:
            continue
        nxt = next_for(pid) or {}
        due = nxt.get("due")
        # ق-٤ب: a range is late once it ends, as the card and the alert say.
        end = nxt.get("due_to") or due
        late = (today - end).days if end is not None and end < today else None
        missing_ = nxt.get("missing") or []
        if only == "late" and late is None:
            continue
        if only == "missing" and not missing_:
            continue
        out.append({"patient": patient, "facts": got, "next": nxt, "due": due,
                    "late": late, "missing": missing_, "weight": _weight(patient),
                    "defects": every, "each": nxt.get("each") or []})

    def _order(r):
        if r["late"] is not None:
            return (0, -r["late"])
        if r["missing"]:
            return (1, 0)
        if r["due"] is not None:
            return (2, (r["due"] - today).days)
        return (3, 0)

    out.sort(key=lambda r: (_order(r), r["patient"].id))
    return out


# ---------------------------------------------------- the reminder (ق-٧)
REMIND_ON, REMIND_DAYS = "cardio_fu_remind_on", "cardio_fu_remind_days"
REMIND_BY, REMIND_AT = "cardio_fu_remind_by", "cardio_fu_remind_at"
REMIND_TYPE = "cardio_followup_due"
REMIND_DEFAULT_DAYS, REMIND_MIN_DAYS, REMIND_MAX_DAYS = 14, 0, 90
#: A family reminded is not reminded again inside this many days.
REMIND_GUARD_DAYS = 14
#: An appointment that still counts as «booked».
_BOOKED = ("scheduled", "waiting", "in_progress")


def reminders_on():
    from app.models import Setting

    return str(Setting.get(REMIND_ON) or "") == "1"


def remind_days():
    from app.models import Setting

    try:
        n = int(Setting.get(REMIND_DAYS) or REMIND_DEFAULT_DAYS)
    except (TypeError, ValueError):
        return REMIND_DEFAULT_DAYS
    return max(REMIND_MIN_DAYS, min(REMIND_MAX_DAYS, n))


def reminders_state():
    """``{"on", "days", "by", "at"}`` — ``by`` is the user who switched it on."""
    from app.extensions import db
    from app.models import Setting, User

    by = None
    try:
        uid = int(Setting.get(REMIND_BY) or 0)
    except (TypeError, ValueError):
        uid = 0
    if uid:
        by = db.session.get(User, uid)
    return {"on": reminders_on(), "days": remind_days(), "by": by,
            "at": Setting.get(REMIND_AT) or None}


def set_reminders(on, user, days=None):
    """Switch the reminder on or off. On: a doctor who works the heart panel
    only (the request: not on real patients before the cardiologist's
    review). Off: that doctor or the administrator."""
    from datetime import datetime

    from app.models import Setting

    if on and not can_approve(user):
        raise PermissionError("cardio_reminders_on")
    if not on and not (getattr(user, "is_admin", False) or can_approve(user)):
        raise PermissionError("cardio_reminders_off")
    if days is not None:
        try:
            n = int(days)
        except (TypeError, ValueError):
            n = REMIND_DEFAULT_DAYS
        Setting.set(REMIND_DAYS, str(max(REMIND_MIN_DAYS, min(REMIND_MAX_DAYS, n))))
    Setting.set(REMIND_ON, "1" if on else "0")
    if on:
        Setting.set(REMIND_BY, str(user.id))
        Setting.set(REMIND_AT, datetime.utcnow().replace(microsecond=0).isoformat())


def booked(patient_id, today=None):
    """The nearest appointment on the books from today on, or ``None``."""
    from app.models import Appointment
    from app.utils.clock import local_today

    today = today or local_today()
    return (Appointment.query
            .filter(Appointment.patient_id == patient_id,
                    Appointment.appt_date >= today,
                    Appointment.status.in_(_BOOKED))
            .order_by(Appointment.appt_date, Appointment.appt_time).first())


def last_reminded(patient_id):
    """When this family was last sent the heart reminder (any status but a
    failed or skipped one), or ``None``."""
    from app.models import MessageLog

    row = (MessageLog.query
           .filter(MessageLog.patient_id == patient_id,
                   MessageLog.template_type == REMIND_TYPE,
                   ~MessageLog.status.in_(("failed", "skipped")))
           .order_by(MessageLog.created_at.desc()).first())
    return row.created_at if row is not None else None


def remind_state(patient_id, due, today=None):
    """For one child with a date: ``None`` while it is not yet time, else
    ``{"booked": appt|None, "sent": datetime|None, "ready": bool}`` —
    ``ready`` when a reminder may be sent now."""
    from datetime import timedelta as _td

    from app.utils.clock import local_today

    today = today or local_today()
    if due is None or (due - today).days > remind_days():
        return None
    appt = booked(patient_id, today)
    sent = last_reminded(patient_id)
    fresh = sent is not None and sent.date() >= today - _td(days=REMIND_GUARD_DAYS)
    return {"booked": appt, "sent": sent, "ready": appt is None and not fresh}


def to_remind(today=None):
    """The children to remind today, for the work list: switch on, the date
    within the clinic's days or gone by, nothing booked, not reminded inside
    the guard. ``[{"patient", "due", "days"}]``."""
    from app.utils.clock import local_today
    from app.utils.facility import module_enabled

    if not reminders_on() or not module_enabled("panels"):
        return []
    today = today or local_today()
    out = []
    for r in children():
        st = remind_state(r["patient"].id, r["due"], today)
        if st and st["ready"]:
            out.append({"patient": r["patient"], "due": r["due"],
                        "days": (r["due"] - today).days})
    return out


def render_reminder(patient, due, lang="ar"):
    from app.models import Setting
    from app.utils import whatsapp as wa

    return wa.render(wa.template_body(REMIND_TYPE, getattr(patient, "gender", None)), {
        "patient": patient.display_name(lang),
        "clinic": Setting.get("clinic_name_ar") or Setting.get("clinic_name") or "",
        "date": due.isoformat() if due else "",
    })


def remind(patient, user_id=None, lang="ar"):
    """Send one family the heart reminder, after asking every question again
    here (the switch, the date, a booking, the guard, the opt-out). Returns
    the log row, or the reason it was not sent: ``off``, ``not_due``,
    ``booked``, ``sent``, ``unreachable`` or ``template_off``."""
    from app.utils import whatsapp as wa
    from app.utils.worklist import reachable

    if not reminders_on():
        return "off"
    nxt = next_for(patient.id) or {}
    st = remind_state(patient.id, nxt.get("due"))
    if st is None:
        return "not_due"
    if st["booked"] is not None:
        return "booked"
    if not st["ready"]:
        return "sent"
    if not reachable(patient):
        return "unreachable"
    if wa.type_is_off(REMIND_TYPE):
        return "template_off"
    return wa.send(render_reminder(patient, nxt["due"], lang), patient.contact_phone,
                   patient_id=patient.id, user_id=user_id, template_type=REMIND_TYPE,
                   image_url=wa.template_image(REMIND_TYPE))


def still_wanted(log):
    """Read again when a queued reminder is due to leave: dropped once the
    switch is off or the family has booked."""
    if log.template_type != REMIND_TYPE or not log.patient_id:
        return True
    return reminders_on() and booked(log.patient_id) is None
