"""The specialty cards on the family's page (PARENTS_ONLINE_PLAN.md أ-١٢).

The owner, 22 Dec 2026: «كل الأمراض المزمنة اللي هتبقى معانا ككروت في
البرنامج هتبقى محتاجة برضه متابعة» — and «كروت الأهل دي هنفصلها برضه عن كروت
الدكتور»: what the family reads lives in ``app/data/parents_cards.json``, not
in ``specialty_panels.json``.

The heart card is the first. On the page of a child the heart panel records a
defect for, once a doctor who works the heart panel switched it on:

* **the next heart review** — only a date a doctor gave: the doctor's own
  «ميعاد متابعة القلب الجاي», or the doctor's answer to the suggestion (ق-٥).
  The engine's suggestion alone is not shown: the program suggests, a person
  confirms. With it, the tests the rule asks for (echo, ECG, chest X-ray);
* **the warning signs** — the text the heart doctor approved. The program
  ships a draft with a source beside every line, and nothing of it reaches a
  family before a doctor who works the heart panel approves a version; who
  approved it and when are kept, and the page says so.

Fixed limits: no dose, no number the doctor did not write, nothing the
engine worked out by itself.
"""
import json
import os
import re

from app.extensions import db

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "parents_cards.json")
SWITCH = "parents_card_on_{}"
MAX_LINES = 20
TESTS = {"TTE": ("إيكو على القلب", "Echocardiogram"), "ECG": ("رسم قلب", "ECG"),
         "CXR": ("أشعة على الصدر", "Chest X-ray")}


def _data():
    with open(DATA, encoding="utf-8") as fh:
        return json.load(fh)


def cards():
    """``{key: card}`` — every card the file defines."""
    return {k: v for k, v in _data().items() if not k.startswith("_") and isinstance(v, dict)}


def card(key):
    return cards().get(key)


# ------------------------------------------------------------- who
def can_approve(user, key):
    """A doctor who works the card's panel (as for the heart rules, ق-٤).
    The administrator alone does not."""
    c = card(key)
    if c is None or not getattr(user, "is_authenticated", False):
        return False
    mine = [p.strip() for p in (getattr(user, "specialty_panels", None) or "").split(",")]
    return c.get("panel") in mine


def doors_for(user):
    """``{panel: card key}`` — the family's-page cards this doctor may set,
    for a link beside the panel. Empty with the panels part off."""
    from app.utils.facility import module_enabled

    if not module_enabled("panels"):
        return {}
    return {c["panel"]: k for k, c in cards().items() if can_approve(user, k)}


def on(key):
    from app.models import Setting

    return (Setting.get(SWITCH.format(key)) or "") == "1"


def set_on(key, value, user):
    """On: only that doctor. Off: that doctor or the administrator."""
    from app.models import Setting

    if value and not can_approve(user, key):
        raise PermissionError("parents_card_on")
    if not value and not (getattr(user, "is_admin", False) or can_approve(user, key)):
        raise PermissionError("parents_card_off")
    Setting.set(SWITCH.format(key), "1" if value else "")


# ------------------------------------------------------------- home readings
#: What a card may ask the family to send from home (أ-١٢): ``sx`` the signs
#: they noticed (a checklist), ``sp`` the saturation at home.
READS = ("sx", "sp")
#: What each card may ask for. The diabetes card asks for the glucose
#: device's report (أ-١٦, ``utils/sugar_report``), the heart card for the
#: signs and the saturation.
READS_FOR = {"cardiology": READS, "diabetes": ("cgm", "bg"), "seizures": ("sz",)}
READS_KEY = "parents_card_reads_{}"
SPO2_RANGE = (50, 100)


def reads_config(key):
    """The home readings the card asks for — none after an update."""
    from app.models import Setting

    raw = Setting.get(READS_KEY.format(key)) or ""
    return [k for k in READS_FOR.get(key, ()) if k in raw.split(",")]


def reads_allowed(key):
    """The kinds this card may ask for at all — none for a card without."""
    return READS_FOR.get(key, ())


def set_reads(key, kinds, user):
    """Asking for more: only that doctor. Asking for fewer: that doctor or
    the administrator."""
    from app.models import Setting

    kinds = [k for k in READS_FOR.get(key, ()) if k in (kinds or [])]
    before = reads_config(key)
    more = [k for k in kinds if k not in before]
    if more and not can_approve(user, key):
        raise PermissionError("parents_card_reads")
    if not more and not (getattr(user, "is_admin", False) or can_approve(user, key)):
        raise PermissionError("parents_card_reads")
    Setting.set(READS_KEY.format(key), ",".join(kinds))
    return kinds


def symptoms(key="cardiology"):
    """``[{"code", "ar", "en"}]`` — the signs the family can tick."""
    return list((card(key) or {}).get("home_symptoms") or [])


def spo2_target(patient_id):
    """The doctor's own saturation target for this child (the heart panel's
    ``spo2_target``), or ``None``."""
    from app.models import Measurement

    row = (Measurement.query.filter_by(patient_id=patient_id, code="spo2_target")
           .filter(Measurement.value_num.isnot(None))
           .order_by(Measurement.recorded_at.desc(), Measurement.id.desc()).first())
    return row.value_num if row is not None else None


def heart_reads(patient):
    """The home readings this child's page asks for: the signs, when the
    heart doctor asked for them; the saturation only for a child whose
    doctor wrote a target — every other family is not asked to buy an
    oximeter. ``[]`` when the heart section does not show."""
    kinds = reads_config("cardiology")
    if not kinds or not _heart_applies(patient):
        return []
    out = []
    if "sx" in kinds and symptoms():
        out.append("sx")
    if "sp" in kinds and spo2_target(patient.id) is not None:
        out.append("sp")
    return out


def reads_any():
    return bool(reads_config("cardiology"))


def sugar_reads(patient):
    """The typed sugar readings (أ-١٦) this child's page asks for: the five
    times of day, when the diabetes doctor asked for them and the card
    applies to the child; ``[]`` otherwise."""
    from app.utils.parents_readings import SUGAR

    if "bg" not in reads_config("diabetes") or not _diabetes_applies(patient):
        return []
    return list(SUGAR)


def sugar_reads_any():
    return "bg" in reads_config("diabetes")


def seizure_reads(patient):
    """The seizure diary (أ-١٧) this child's page asks for: the day's count,
    the longest seizure and the rescue medicine, when the card's doctor asked
    for it and the card applies to the child; ``[]`` otherwise."""
    from app.utils.parents_readings import SEIZURE

    if "sz" not in reads_config("seizures") or not _condition_card_applies("seizures", patient):
        return []
    return list(SEIZURE)


def seizure_reads_any():
    return "sz" in reads_config("seizures")


# ------------------------------------------------------------- the visit
#: How far back the summary looks when the child has no earlier visit.
SUMMARY_DAYS = 90


def visit_summary(visit):
    """«من البيت من آخر زيارة» for the doctor in the visit (أ-١٢): what the
    family sent from the heart check since the child's last visit, so the
    doctor reads it in one place instead of opening the panel's history.

    Only facts: the signs as the family ticked them (how many times, the last
    day), the saturation as sent (how many, the last, the lowest, and how
    many were under the doctor's own target), and how many readings are
    still waiting for someone to confirm them. No judgement, nothing new.
    ``None`` when there is nothing to say."""
    from datetime import timedelta

    from app.models import ParentReading, Visit
    from app.utils.facility import module_enabled

    if not module_enabled("panels"):
        return None
    prev = (Visit.query.filter(Visit.patient_id == visit.patient_id, Visit.id != visit.id,
                               Visit.visit_date < visit.visit_date)
            .order_by(Visit.visit_date.desc(), Visit.id.desc()).first())
    since = prev.visit_date if prev is not None else visit.visit_date - timedelta(days=SUMMARY_DAYS)
    rows = (ParentReading.query
            .filter(ParentReading.patient_id == visit.patient_id,
                    ParentReading.status == "accepted",
                    ParentReading.measured_on >= since,
                    ParentReading.measured_on <= visit.visit_date,
                    db.or_(ParentReading.spo2.isnot(None), ParentReading.symptoms.isnot(None)))
            .order_by(ParentReading.measured_on.asc(), ParentReading.id.asc()).all())
    waiting = (ParentReading.query
               .filter(ParentReading.patient_id == visit.patient_id, ParentReading.status == "new",
                       db.or_(ParentReading.spo2.isnot(None), ParentReading.symptoms.isnot(None),
                              ParentReading.glucose.isnot(None), ParentReading.seizures.isnot(None)))
               .count())
    sugar = _sugar_summary(visit, since)
    seizures = _seizure_summary(visit, since)
    if not rows and not waiting and not sugar and not seizures:
        return None
    names = {x["code"]: x for x in symptoms()}
    signs = {}
    for r in rows:
        for code in [c for c in (r.symptoms or "").split(",") if c]:
            got = signs.setdefault(code, {"code": code, "ar": names.get(code, {}).get("ar", code),
                                          "en": names.get(code, {}).get("en", code), "n": 0, "last": None})
            got["n"] += 1
            got["last"] = r.measured_on
    order = [x["code"] for x in symptoms()]
    signs = sorted(signs.values(), key=lambda g: order.index(g["code"]) if g["code"] in order else 99)
    sat = [(r.measured_on, r.spo2) for r in rows if r.spo2 is not None]
    target = spo2_target(visit.patient_id)
    spo2 = None
    if sat:
        low = min(sat, key=lambda x: (x[1], x[0]))
        spo2 = {"n": len(sat), "last": sat[-1], "low": low, "target": target,
                "under": sum(1 for _, v in sat if target is not None and v < target)}
    return {"since": since, "since_visit": prev is not None, "signs": signs, "spo2": spo2,
            "sugar": sugar, "seizures": seizures, "days": len({r.measured_on for r in rows}),
            "waiting": waiting}


def _sugar_summary(visit, since):
    """The typed sugar readings (أ-١٦) confirmed since ``since``, by time of
    day: how many, the last with its day, the lowest and the highest — as
    the family wrote them. No average, no «in range»: the program works
    nothing out from a number typed at home. ``[]`` when there are none."""
    from app.models import ParentReading
    from app.utils.parents_readings import SUGAR, glucose_of, sugar_label

    rows = (ParentReading.query
            .filter(ParentReading.patient_id == visit.patient_id,
                    ParentReading.status == "accepted",
                    ParentReading.glucose.isnot(None),
                    ParentReading.measured_on >= since,
                    ParentReading.measured_on <= visit.visit_date)
            .order_by(ParentReading.measured_on.asc(), ParentReading.id.asc()).all())
    by = {}
    for r in rows:
        for k, v in glucose_of(r):
            by.setdefault(k, []).append((r.measured_on, v))
    out = []
    for k in SUGAR:
        got = by.get(k)
        if not got:
            continue
        out.append({"kind": k, "ar": sugar_label(k, "ar"), "en": sugar_label(k, "en"), "n": len(got),
                    "last": got[-1], "low": min(got, key=lambda x: (x[1], x[0])),
                    "high": max(got, key=lambda x: (x[1], x[0]))})
    return out


# ------------------------------------------------------------- the text
def _https(urls):
    keep = [u.strip() for u in re.split(r"[\s·]+", urls or "") if u.strip().startswith("https://")]
    return " · ".join(keep)[:600]


def clean_lines(raw):
    """The lines as kept: Arabic required; English, source and https links
    optional; at most ``MAX_LINES``."""
    out = []
    for ln in raw or []:
        if not isinstance(ln, dict):
            continue
        ar = " ".join((ln.get("ar") or "").split())[:200]
        if not ar:
            continue
        out.append({"ar": ar, "en": " ".join((ln.get("en") or "").split())[:200],
                    "source": " ".join((ln.get("source") or "").split())[:120],
                    "url": _https(ln.get("url"))})
        if len(out) >= MAX_LINES:
            break
    return out


def versions(key):
    from app.models import ParentCardText

    return (ParentCardText.query.filter_by(card=key)
            .order_by(ParentCardText.version.desc()).all())


def approved(key):
    from app.models import ParentCardText

    return (ParentCardText.query.filter_by(card=key, status="approved")
            .order_by(ParentCardText.version.desc()).first())


def draft(key):
    from app.models import ParentCardText

    return (ParentCardText.query.filter_by(card=key, status="draft")
            .order_by(ParentCardText.version.desc()).first())


def working_lines(key):
    """What the editor starts from: the newest draft, else the approved
    text, else the program's draft from the file."""
    got = draft(key) or approved(key)
    if got is not None:
        return got.lines
    return clean_lines((card(key) or {}).get("draft"))


def save_draft(key, lines, user):
    from app.models import ParentCardText

    c = card(key)
    if c is None:
        raise ValueError("card")
    kept = clean_lines(lines)
    if not kept:
        raise ValueError("empty")
    top = (db.session.query(db.func.max(ParentCardText.version))
           .filter(ParentCardText.card == key).scalar() or 0)
    row = ParentCardText(card=key, version=top + 1, status="draft",
                         lines_json=json.dumps(kept, ensure_ascii=False),
                         title=c.get("warn_title"), title_en=c.get("warn_title_en"),
                         written_by=user.id)
    db.session.add(row)
    db.session.flush()
    return row


def approve(text, user):
    """Approve a draft; the version approved before it is retired."""
    from datetime import datetime

    if text.status != "draft":
        raise ValueError("not_draft")
    if not can_approve(user, text.card):
        raise PermissionError("parents_card_approve")
    before = approved(text.card)
    now = datetime.utcnow()
    if before is not None:
        before.status, before.retired_by, before.retired_at = "retired", user.id, now
    text.status, text.approved_by, text.approved_at = "approved", user.id, now
    return before


def retire(text, user):
    from datetime import datetime

    if text.status != "approved":
        raise ValueError("not_approved")
    if not (getattr(user, "is_admin", False) or can_approve(user, text.card)):
        raise PermissionError("parents_card_retire")
    text.status, text.retired_by, text.retired_at = "retired", user.id, datetime.utcnow()


# ------------------------------------------------------------- the page
def _heart_review(patient_id):
    """``(due, due_to, tests)`` for a date a doctor gave, else ``None``.
    ``due_to`` is the end of the range when the doctor accepted one."""
    from app.models import CardioRuleSet
    from app.utils import cardio_followup as sched

    got = sched.next_for(patient_id)
    if not got or got.get("due") is None or got.get("by") not in ("doctor", "decision"):
        return None
    tests = {}
    dec = got.get("decision")
    if dec is not None and dec.rule_set_id and dec.row:
        rs = db.session.get(CardioRuleSet, dec.rule_set_id)
        rows = rs.rows if rs is not None else []
        if 0 < dec.row <= len(rows):
            tests = rows[dec.row - 1].get("tests") or {}
    return got["due"], got.get("due_to"), tests


def _heart_applies(patient):
    from app.utils import cardio_followup as sched
    from app.utils.facility import module_enabled

    return (card("cardiology") is not None and on("cardiology") and module_enabled("panels")
            and sched.facts(patient.id).get("kind") in sched.DEFECTS)


def heart_due(patient):
    """The heart review day a doctor gave, when the heart section shows for
    this child — what «اطلب ميعاد» asks for. ``None`` otherwise."""
    if not _heart_applies(patient):
        return None
    got = _heart_review(patient.id)
    return got[0] if got else None


def heart_window(patient):
    """``(due, due_to)`` — the window a doctor gave (``due_to`` is ``None``
    for one day), when the heart section shows for this child; else ``None``."""
    if not _heart_applies(patient):
        return None
    got = _heart_review(patient.id)
    return (got[0], got[1]) if got else None


def _heart(patient):
    if not _heart_applies(patient):
        return []
    c = card("cardiology")
    out = []
    review = _heart_review(patient.id)
    rows, rows_en = [], []
    if review is not None:
        due, due_to, tests = review
        if due_to and due_to > due:
            # «من… لحد…»: any day in the window the doctor accepted.
            rows.append(["ميعاد مراجعة القلب الجاية", f"أي يوم من {due.isoformat()} لحد {due_to.isoformat()}"])
            rows_en.append(["Next heart review", f"Any day from {due.isoformat()} to {due_to.isoformat()}"])
        else:
            rows.append(["ميعاد مراجعة القلب الجاية", due.isoformat()])
            rows_en.append(["Next heart review", due.isoformat()])
        if tests:
            want = [k for k in TESTS if k in tests]
            ar = "، ".join(TESTS[k][0] + (" (لو احتاج)" if tests[k] == "maybe" else "") for k in want)
            en = ", ".join(TESTS[k][1] + (" (if needed)" if tests[k] == "maybe" else "") for k in want)
            rows.append(["الفحوص المطلوبة", ar])
            rows_en.append(["Tests to bring or do", en])
    from app.utils import parents_requests as preq
    book = rows and "appt" in preq.offered()
    # ط-٦: the specialty leads a heart child's page (pp-16): the review day
    # as data, so the page says «in 12 days» by the phone's own date.
    nx = None
    if review is not None:
        due, due_to, tests = review
        want = [k for k in TESTS if k in (tests or {})]
        nx = {"at": due.isoformat(), "to": due_to.isoformat() if due_to and due_to > due else "",
              "label": "ميعاد مراجعة القلب الجاية", "label_en": "Next heart review",
              "tests": "، ".join(TESTS[k][0] + (" (لو احتاج)" if tests[k] == "maybe" else "") for k in want),
              "tests_en": ", ".join(TESTS[k][1] + (" (if needed)" if tests[k] == "maybe" else "") for k in want)}
    out.append({"spec": "cardiology", "nx": nx,
                "title": c["title"], "title_en": c["title_en"], "rows": rows, "rows_en": rows_en,
                "note": ("تقدروا تطلبوا الميعاد ده من زرار «طلب ميعاد» تحت." if book else "") if rows
                else "العيادة هتبلّغكم بميعاد مراجعة القلب الجاية.",
                "note_en": ("You can ask for this day with «Ask for an appointment» below." if book else "") if rows
                else "The clinic will tell you the next heart review."})
    out.extend(_warn("cardiology"))
    return out


def _warn(key):
    """The warning signs a doctor of the panel approved — ``[]`` until then."""
    c = card(key)
    text = approved(key)
    if c is None or text is None or not text.lines:
        return []
    who = text.approver.display_name("ar") if text.approver else ""
    who_en = text.approver.display_name("en") if text.approver else ""
    from app.utils.clock import local_date

    # The clinic's day it was approved on, not UTC's (a day behind at night).
    day = local_date(text.approved_at).isoformat() if text.approved_at else ""
    return [{"spec": key, "warn": 1,
             "title": text.title or c["warn_title"], "title_en": text.title_en or c["warn_title_en"],
             "rows": [[ln["ar"]] for ln in text.lines],
             "rows_en": [[ln.get("en") or ln["ar"]] for ln in text.lines],
             # The day in its own left-to-right run, or Arabic turns it round.
             "note": f"اعتمدها {who} · \u2066{day}\u2069" if day else f"اعتمدها {who}",
             "note_en": f"Approved by {who_en} · {day}".strip(" ·")}]


#: How many seizure days the visit's card lists before «and n more».
SEIZURE_ROWS = 10


def _seizure_summary(visit, since):
    """The seizure diary (أ-١٧) confirmed since ``since``: one row a day,
    newest first — the count, the longest and the rescue medicine as the
    family wrote them. No «per month»: the program works nothing out.
    ``{"rows", "more"}`` or ``None``."""
    from app.models import ParentReading
    from app.utils.parents_readings import seizure_of

    rows = (ParentReading.query
            .filter(ParentReading.patient_id == visit.patient_id,
                    ParentReading.status == "accepted",
                    ParentReading.seizures.isnot(None),
                    ParentReading.measured_on >= since,
                    ParentReading.measured_on <= visit.visit_date)
            .order_by(ParentReading.measured_on.desc(), ParentReading.id.desc()).all())
    out = []
    for r in rows:
        got = dict(seizure_of(r))
        if got:
            out.append({"day": r.measured_on, "count": got.get("zc"), "longest": got.get("zm"),
                        "rescue": bool(got.get("zr"))})
    if not out:
        return None
    return {"rows": out[:SEIZURE_ROWS], "more": max(0, len(out) - SEIZURE_ROWS)}


# ---------------------------------------------------------- the diabetes card
def conditions_of(key):
    """``[{"code", "ar", "en"}]`` — the panel's conditions this card is for,
    by the titles the problem-list chip writes."""
    from app.utils import panels

    c = card(key) or {}
    want = c.get("conditions") or []
    rows = (panels.panel(c.get("panel")) or {}).get("conditions") or []
    return [{"code": r["code"], "ar": r["label_ar"], "en": r.get("label_en") or r["label_ar"]}
            for r in rows if r.get("code") in want]


def conditions_on_file(key, patient_id):
    """This card's conditions on the child's problem list, active ones only,
    matched on the stored Arabic title as the chip writes it — a condition
    typed by hand in other words is not guessed at."""
    from app.models import PatientProblem

    mine = {c["ar"]: c for c in conditions_of(key)}
    if not mine:
        return []
    rows = (PatientProblem.query
            .filter(PatientProblem.patient_id == patient_id, PatientProblem.title.in_(list(mine)))
            .all())
    seen, out = set(), []
    for r in rows:
        if r.is_active and r.title not in seen:
            seen.add(r.title)
            out.append(mine[r.title])
    return sorted(out, key=lambda c: [x["code"] for x in conditions_of(key)].index(c["code"]))


def _condition_card_applies(key, patient):
    """A card for children with one of its conditions (the diabetes card,
    the seizures card): the card on, the panels part on, and one of its
    conditions active on the child's problem list."""
    from app.utils.facility import module_enabled

    return (card(key) is not None and on(key) and module_enabled("panels")
            and bool(conditions_on_file(key, patient.id)))


def _diabetes_applies(patient):
    return _condition_card_applies("diabetes", patient)


def last_hba1c(patient_id):
    """``(value, unit, day)`` of the newest HbA1c the clinic has, or ``None``.
    As it was resulted: the program does not judge the number."""
    from app.models import Investigation, VisitInvestigation

    row = (VisitInvestigation.query
           .join(Investigation, VisitInvestigation.investigation_id == Investigation.id)
           .filter(VisitInvestigation.patient_id == patient_id, Investigation.code == "hba1c",
                   VisitInvestigation.status == "resulted",
                   VisitInvestigation.result_value.isnot(None))
           .order_by(VisitInvestigation.resulted_at.desc(), VisitInvestigation.id.desc())
           .first())
    if row is None:
        return None
    when = row.resulted_at or row.created_at
    return row.result_value, (row.result_unit or "").strip(), when.date() if when else None


def _diabetes(patient):
    if not _diabetes_applies(patient):
        return []
    c = card("diabetes")
    found = conditions_on_file("diabetes", patient.id)
    rows = [["الحالة", "، ".join(x["ar"] for x in found)]]
    rows_en = [["Condition", ", ".join(x["en"] for x in found)]]
    got = last_hba1c(patient.id)
    if got is not None:
        value, unit, day = got
        shown = f"{value:g}" if isinstance(value, (int, float)) else str(value)
        shown = f"{shown} {unit}".strip()
        when = f" · \u2066{day.isoformat()}\u2069" if day else ""
        # The number and its unit in their own left-to-right run, or «7.6 %»
        # reads «% 7.6» in an Arabic line.
        rows.append(["آخر HbA1c", f"\u2066{shown}\u2069{when}"])
        rows_en.append(["Latest HbA1c", f"{shown} · {day.isoformat()}" if day else shown])
    return [{"spec": "diabetes", "title": c["title"], "title_en": c["title_en"], "rows": rows, "rows_en": rows_en,
             "note": "ميعاد المراجعة الجاية هو «الميعاد الجاي» فوق، لو العيادة حجزته.",
             "note_en": "The next review is «Next appointment» above, once the clinic books it."}] + _warn("diabetes")


def last_seizure_day(patient_id):
    """The «date of the last seizure» as the clinic last wrote it on the
    panel, as written; ``None`` when it never was."""
    from app.models import Measurement

    row = (Measurement.query
           .filter(Measurement.patient_id == patient_id, Measurement.code == "last_seizure_date",
                   Measurement.value_text.isnot(None), Measurement.value_text != "")
           .order_by(Measurement.recorded_at.desc(), Measurement.id.desc())
           .first())
    return row.value_text.strip() if row is not None else None


def _seizures(patient):
    if not _condition_card_applies("seizures", patient):
        return []
    c = card("seizures")
    found = conditions_on_file("seizures", patient.id)
    rows = [["الحالة", "، ".join(x["ar"] for x in found)]]
    rows_en = [["Condition", ", ".join(x["en"] for x in found)]]
    last = last_seizure_day(patient.id)
    if last:
        rows.append(["آخر نوبة متسجلة في العيادة", f"\u2066{last}\u2069"])
        rows_en.append(["Last seizure on the clinic's record", last])
    return [{"spec": "seizures", "title": c["title"], "title_en": c["title_en"], "rows": rows, "rows_en": rows_en,
             "note": "ميعاد المراجعة الجاية هو «الميعاد الجاي» فوق، لو العيادة حجزته.",
             "note_en": "The next review is «Next appointment» above, once the clinic books it."}] + _warn("seizures")


def for_page(patient):
    """The sections the family's page adds for this child — empty when none
    applies, so a page stays exactly as it was."""
    return _heart(patient) + _diabetes(patient) + _seizures(patient)
