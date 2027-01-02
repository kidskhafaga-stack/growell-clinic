"""Which extra fields a visit screen shows, and where they come from.

Asked directly: *"هل هنعمل شاشة مختلفة للزيارة لو الدكتور دكتور اسنان ولو غدد
ولو رمد؟"* — and the answer is no, one screen with a panel on it.

**Why not a screen per specialty.** The file is one, and the survey's own
strongest argument is that: *"طبيب الأسنان لا يعرف أن الطفل عنده فتحة في القلب"*.
Separate screens would break the very thing it says is valuable. A child with
asthma and caries is one visit; if the dental screen is its own, the weight is
recorded twice or not at all. And the constant part is the larger part —
complaint, examination, diagnosis, plan, investigations, prescription do not
change by specialty. What changes is which measurements and which alerts.

**Whose choice it is.** Both, in an order. The panel follows the doctor by
default, because nobody opens a dropdown forty times a day. The visit can
change it, because the panel is a property of *what this visit is about* rather
than of who is typing: a cardiologist seeing a child with a cold does not want
LVEDD on the screen. The panel actually used is recorded on the visit, since
the readings taken belong to it.

**Why the doctor's `specialty` field cannot drive it.** It is free text — a
doctor has typed "طب أطفال" or "استشاري قلب أطفال" or anything else into it, and
it prints on the prescription. Matching a panel against prose would work in
testing and fail on a real clinic. So the panel is its own coded field, and the
free-text one is left alone doing the job it already has.
"""
import json
import os

from app.utils.request_cache import remember

_PATH = os.path.join(os.path.dirname(__file__), "..", "data",
                     "specialty_panels.json")


def _load():
    with open(os.path.abspath(_PATH), encoding="utf-8") as fh:
        return json.load(fh)


def catalogue():
    """The whole catalogue, read once per request."""
    return remember("panels:catalogue", _load)


def catalogue_panels():
    """``{key: panel}`` as the catalogue ships them — before this clinic's
    own changes (ASSESSMENTS_PLAN.md ق-١)."""
    return catalogue().get("panels", {})


#: Where a clinic's changes to one panel are kept: ``panel_edit:<key>``.
EDIT_PREFIX = "panel_edit"


def edits():
    """``{panel key: changes}`` — what this clinic changed, one read.
    Nothing outside the app (a script reading the catalogue itself)."""
    from flask import has_app_context

    from app.models import Setting

    if not has_app_context():
        return {}
    out = {}
    for skey, raw in Setting.group(EDIT_PREFIX).items():
        try:
            data = json.loads(raw or "{}")
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict):
            out[skey.split(":", 1)[1]] = data
    return out


def _alerts_for_own_numbers(meta, fields):
    """«Above / below the number you write» for a number the clinic said may
    carry an alert — the same two shapes the catalogue's own alerts use, so
    «أرقام تنبيهات التخصصات» offers the box and nothing fires until a figure
    is written there."""
    have = {((a.get("watches") or {}).get("of"), (a.get("watches") or {}).get("when"))
            for a in meta.get("alerts") or []}
    out = []
    for f in fields:
        if f.get("type") != "number" or not f.get("alert"):
            continue
        for when, ar, en in (("above", "أعلى من الرقم اللي كتبته", "above the number you set"),
                             ("below", "أقل من الرقم اللي كتبته", "below the number you set")):
            if (f["code"], when) in have:
                continue
            out.append({"code": f"{f['code']}_{when}", "own": True,
                        "label_ar": f"{f.get('label_ar') or f['code']} {ar}",
                        "label_en": f"{f.get('label_en') or f.get('label_ar') or f['code']} {en}",
                        "needs": "number",
                        "watches": {"source": "panel", "of": f["code"], "when": when}})
    return out


def merged(meta, change):
    """One panel with this clinic's changes laid over it.

    The catalogue is never written to. A field the clinic hid is moved to
    ``hidden_fields`` — not asked, not saved, and its readings keep their
    name on the file and on the curves. A field the clinic added carries
    ``own: True`` and a code that never changes.
    """
    # A field the catalogue itself retired (``"retired": true``) is hidden
    # the same way: no longer asked, and the readings already on the file
    # keep their name — «أطول فترة بلا نوبة» gave way to «تاريخ آخر نوبة»
    # (30 Nov 2026) and years of readings still say what they were.
    retired = {f["code"] for f in meta.get("fields", []) if f.get("retired")}
    if not change and not retired:
        return meta
    change = change or {}
    out = dict(meta)
    over = change.get("fields") or {}
    hidden = set(change.get("hidden") or []) | retired
    rows = [dict(f, **(over.get(f["code"]) or {})) for f in meta.get("fields", [])]
    rows += [dict(f, own=True) for f in change.get("added") or []]
    order = {code: i for i, code in enumerate(change.get("order") or [])}
    rows = [f for _, f in sorted(enumerate(rows), key=lambda p: (
        order.get(p[1]["code"], len(order) + p[0]), p[0]))]
    out["fields"] = [f for f in rows if f["code"] not in hidden]
    out["hidden_fields"] = [f for f in rows if f["code"] in hidden]
    out["alerts"] = list(meta.get("alerts") or []) + _alerts_for_own_numbers(meta, out["fields"])
    out["edited"] = bool(change)
    return out


def _with_borrowed(built):
    """Lay each panel's borrowed boxes (``"borrows"``) into its field list.

    One measurement is one code, kept by the panel that owns it — but another
    specialty may need to write it too: the neurologist asks the same four
    milestones the developmental panel asks (30 Nov 2026, «نوحّدهم»). The
    borrower gets the owner's own fields, marked ``borrowed_from``, so one
    reading answers both and a doctor working both panels is asked once
    (``on_screen``).
    """
    out = {}
    for key, meta in built.items():
        borrow = meta.get("borrows") or {}
        owner = built.get(borrow.get("panel") or "")
        if not owner:
            out[key] = meta
            continue
        theirs = {f["code"]: f for f in owner.get("fields", [])}
        mine = {f["code"] for f in meta.get("fields", [])}
        extra = [dict(theirs[c], borrowed_from=borrow["panel"])
                 for c in borrow.get("fields") or [] if c in theirs and c not in mine]
        out[key] = dict(meta, fields=list(meta.get("fields", [])) + extra)
    return out


def days_since(text, on):
    """Whole days from a date written in a box to ``on`` (the visit's day),
    or ``None`` — for a date field marked ``days_since``: «تاريخ آخر نوبة»
    says how long the child has been seizure-free without a second box."""
    from datetime import date

    try:
        then = date.fromisoformat((text or "").strip())
    except ValueError:
        return None
    if on is None or then > on:
        return None
    return (on - then).days


def on_screen(fields, keys):
    """The fields a panel shows when ``keys`` are the panels on the screen:
    a borrowed box is left to its owner when the owner is there too, so one
    form never carries two inputs with one name."""
    keys = set(keys or ())
    return [f for f in fields if f.get("borrowed_from") not in keys]


def all_panels():
    """``{key: panel}`` — every panel a clinic could choose, with this
    clinic's own changes in (ق-١)."""
    def build():
        mine = edits()
        return _with_borrowed({key: merged(meta, mine.get(key))
                               for key, meta in catalogue_panels().items()})

    return remember("panels:merged", build)


def field_labels():
    """``{code: field}`` across every panel, the hidden fields too — for
    naming a reading already on the file."""
    out = {}
    for meta in all_panels().values():
        for f in list(meta.get("fields", [])) + list(meta.get("hidden_fields", [])):
            out.setdefault(f["code"], f)
    return out


def check_number(field, value):
    """``(value, problem)`` for a number typed into a panel box: rounded to
    the places the clinic set, or refused when it is outside the range the
    clinic called sensible. ``problem`` is ``None`` or ``(low, high)``."""
    if value is None:
        return None, None
    low, high = field.get("min"), field.get("max")
    if (low is not None and value < low) or (high is not None and value > high):
        return None, (low, high)
    places = field.get("decimals")
    if isinstance(places, int) and 0 <= places <= 6:
        value = round(value, places)
    return value, None


def panel(key):
    """One panel, or ``None`` for a key nothing answers to.

    ``None`` rather than a default, deliberately. A visit recorded under a
    panel that has since been renamed should show no panel and keep its
    readings, not silently acquire a different specialty's fields.
    """
    return all_panels().get((key or "").strip()) or None


def choices(lang="ar"):
    """``[(key, label)]`` for a menu, in catalogue order."""
    key = "name_en" if lang == "en" else "name_ar"
    return [(pid, meta.get(key) or meta.get("name_ar") or pid)
            for pid, meta in all_panels().items()]


def field_map(key):
    """``{code: field}`` for one panel — for validating what a form sent.

    A form posts field names; nothing else may be written to `measurements`
    from it. Without this a crafted request could invent a code and the file
    would carry a reading no catalogue describes.
    """
    meta = panel(key)
    return {f["code"]: f for f in (meta or {}).get("fields", [])}


def for_doctor(doctor):
    """The panel keys this doctor works, in catalogue order.

    A list, because a doctor works more than one: paediatrics and
    gastroenterology follow the same children, and a screen that made them
    choose would make them choose again on the next visit. Stored as a
    comma-separated string on the user — a join table for a handful of keys
    per doctor would be three files to answer a question one column answers.

    Falls back to the single `specialty_panel` a doctor already had, so
    nobody's setting is lost by this arriving.
    """
    if doctor is None:
        return []
    raw = (getattr(doctor, "specialty_panels", None) or "").strip()
    if not raw:
        one = (getattr(doctor, "specialty_panel", None) or "").strip()
        raw = one
    known = all_panels()
    seen, out = set(), []
    for key in raw.split(","):
        key = key.strip()
        if key and key in known and key not in seen:
            seen.add(key)
            out.append(key)
    return out


def default_for_doctor(doctor):
    """Which of their panels opens first — **or none, which is an answer.**

    A neurologist who works only neurology opens that screen forty times a
    day; making them pass through anything else first is forty clicks, so
    they say so once and the screen remembers. There is no "general" panel to
    default to — the complaint, the examination and the vitals are the screen
    itself and never go away.

    And it used to fall back to the first panel they work, which quietly
    turned *"I see newborns sometimes"* into *"open every visit on newborn
    care"*. Those are different statements, and the doctor is the one who
    knows which they meant. Empty means the visit screen opens as it does for
    everybody else, with the panel there to be opened when the child in front
    of them needs it.
    """
    mine = for_doctor(doctor)
    if not mine:
        return ""
    chosen = (getattr(doctor, "specialty_panel", None) or "").strip()
    return chosen if chosen in mine else ""


def for_visit(visit, doctor=None, lang="ar"):
    """The panel this visit should show: its own, else the doctor's, else none.

    Returns ``(key, panel_or_None)``. The key is returned even when nothing
    answers to it, so a screen can say "this visit was recorded under
    `cardiology`, which this clinic no longer has" rather than pretending the
    reading came from nowhere.
    """
    key = (getattr(visit, "specialty_panel", None) or "").strip()
    if not key and doctor is not None:
        key = default_for_doctor(doctor)
    return key, panel(key)


def readings(visit, key):
    """``{code: Measurement}`` already recorded on this visit for that panel."""
    from app.models import Measurement

    if not visit or not getattr(visit, "id", None):
        return {}
    rows = Measurement.query.filter_by(visit_id=visit.id).all()
    wanted = set(field_map(key))
    return {row.code: row for row in rows if row.code in wanted}


def all_readings(visit):
    """``{code: Measurement}`` for everything recorded on this visit.

    Not filtered to one panel, because the screen now renders them all: a
    reading taken under cardiology must still be in its box when the doctor
    flicks the menu back to cardiology, without a round trip to find out — and
    a visit whose panel was later put away must not appear to have lost the
    readings it took.
    """
    from app.models import Measurement

    if not visit or not getattr(visit, "id", None):
        return {}
    return {row.code: row
            for row in Measurement.query.filter_by(visit_id=visit.id).all()}


def last_values(visit):
    """``{code: {"value", "date", "number"}}`` — the newest reading of each
    field for this child **before** this visit (DOCTOR_EASE_PLAN.md أ-٢).

    Shown beside the box. A choice can be copied into today's box by the
    doctor's own press; a number or a date never is — last month's blood
    pressure is not a reading anybody took today.
    """
    from app.models import Measurement, Visit

    if not visit or not getattr(visit, "id", None):
        return {}
    rows = (Measurement.query.join(Visit, Measurement.visit_id == Visit.id)
            .filter(Measurement.patient_id == visit.patient_id,
                    Measurement.visit_id != visit.id,
                    Visit.visit_date <= visit.visit_date)
            .order_by(Visit.visit_date.desc(), Measurement.recorded_at.desc(),
                      Measurement.id.desc())
            .all())
    out = {}
    for row in rows:
        if row.visit and row.visit.visit_date == visit.visit_date and row.visit_id > visit.id:
            continue                    # a later visit the same day is not «before»
        if row.code in out:
            # The readings before the last one, for the trend beside a
            # number (أ-٧): newest first here, turned round below.
            seen = out[row.code]
            if seen["number"] and row.value_num is not None and len(seen["trend"]) < TREND_POINTS:
                seen["trend"].append({"v": row.value_num, "date": row.visit.visit_date.isoformat()
                                      if row.visit else ""})
            continue
        value = (row.value_text if row.value_num is None
                 else ("%g" % row.value_num))
        if value in (None, ""):
            continue
        day = row.visit.visit_date if row.visit else None
        out[row.code] = {"value": value, "date": day, "number": row.value_num is not None,
                         "num": row.value_num,
                         "trend": ([{"v": row.value_num, "date": day.isoformat() if day else ""}]
                                   if row.value_num is not None else [])}
    for item in out.values():
        item["trend"].reverse()         # oldest first, as a line is read
    return out


#: How many earlier readings the small line beside a number shows (أ-٧).
#: A display length, not a clinical number.
TREND_POINTS = 6


#: What a «flag» field (one symptom, yes or no — أ-٧) can hold. Not touched
#: is not saved at all: «not asked» is a different answer from «no».
FLAG_YES, FLAG_NO = "نعم", "لأ"
FLAG_VALUES = (FLAG_YES, FLAG_NO)


def flag_groups(meta):
    """The panel's flag fields in their groups, in catalogue order:
    ``[{"key", "label_ar", "label_en", "fields": [...]}]``."""
    out, seen = [], {}
    labels = meta.get("groups") or {}
    for f in meta.get("fields", []):
        if f.get("type") != "flag":
            continue
        key = f.get("group") or "_"
        if key not in seen:
            info = labels.get(key) or {}
            seen[key] = {"key": key, "label_ar": info.get("label_ar", ""),
                         "label_en": info.get("label_en", ""), "fields": []}
            out.append(seen[key])
        seen[key]["fields"].append(f)
    return out


def carries(field):
    """Whether «same as last time» is offered for this field: a choice the
    specialty did not mark ``carry: false``."""
    return field.get("type") == "choice" and field.get("carry", True) is not False


def shown(field, answers):
    """Whether a field with a ``show_if`` applies, given ``{code: answer}``
    for the same panel. A field without a condition always applies."""
    cond = field.get("show_if")
    if not cond:
        return True
    if "above" in cond:
        # A number that has to be more than this: «نوع النوبة» only when the
        # month had seizures (30 Nov 2026). Empty is not more than anything.
        try:
            return float(answers.get(cond.get("code")) or "") > float(cond["above"])
        except (TypeError, ValueError):
            return False
    # ``also``: the same question for the second and third heart defect
    # («وصف الـ PDA» when any of them is a PDA — ق-١, 2 Jan 2027).
    codes = [cond.get("code")] + list(cond.get("also") or [])
    return any((answers.get(c) or "") in (cond.get("in") or []) for c in codes)


def every_panel_for(visit, vitals, lang="ar"):
    """Every panel, ready to render, so choosing one costs nothing.

    The screen used to say *"choose one and save the visit to see its
    fields"* — and it was reported exactly as it reads: *"علشان ده يظهر لازم
    ادوس حفظ وده مش منطقي"*. It is not. Picking a specialty is how a doctor
    says what this visit is about, and answering with a round trip through the
    server puts a save between the question and the fields — on a screen that
    is filled in forty times a day, and before there is anything worth saving.

    The catalogue is a small data file already read once per request, so the
    honest fix is to hand the screen all of it and let the choice be a choice.

    What the save does with them is decided in `_save_panel`: every panel this
    doctor works is written, because one visit can be a cardiology visit and a
    gastroenterology visit at once and a child is not asked to come back twice.
    A panel outside that list is ignored exactly as an invented field name is —
    the list is worked out on the server and never read from the form.

    Returns ``[{key, meta, label, reads}]`` in catalogue order.
    """
    out = []
    name_key = "name_en" if lang == "en" else "name_ar"
    for key, meta in all_panels().items():
        out.append({
            "key": key,
            "meta": meta,
            "label": meta.get(name_key) or meta.get("name_ar") or key,
            "reads": vitals_shown(meta, vitals),
        })
    return out


def vitals_shown(meta, vitals):
    """What the panel *reads* rather than asks for.

    Returns ``[(code, value)]`` for the vital signs this panel wants to see,
    skipping the ones that were never taken — a panel showing "—" against six
    empty rows is a panel that looks broken.
    """
    out = []
    for code in (meta or {}).get("reads", []):
        value = getattr(vitals, code, None) if vitals is not None else None
        if value not in (None, ""):
            out.append((code, value))
    return out


def charts_for(key):
    """The investigation codes this panel follows as a curve.

    Empty for a panel that answered the survey's chart question with its own
    measurements and with images rather than with lab tests — ophthalmology and
    dentistry both did. Empty is a real answer here and not a gap: their
    readings are already drawn, because `series.curves_for` has plotted panel
    measurements since the panels existed.
    """
    return list((panel(key) or {}).get("charts") or [])


def chart_tests(key, lang="ar"):
    """``[Investigation]`` for this panel's chart list, in the order it names.

    Resolved by code, never by name. A clinic that renames "مخزون الحديد
    (فيريتين)" to "فيريتين" keeps its curve; a lookup by text would have
    silently stopped matching the day somebody tidied the catalogue.

    A code that answers to nothing is skipped rather than raising: the
    catalogue is a clinic's to edit, and a panel losing one of its tests
    should cost that test and not the screen.
    """
    from app.models import Investigation

    codes = charts_for(key)
    if not codes:
        return []
    found = {row.code: row for row in
             Investigation.query.filter(Investigation.code.in_(codes)).all()}
    return [found[code] for code in codes if code in found]


def conditions_for(key, lang="ar"):
    """``[{code, label}]`` — the conditions this specialty follows long-term.

    Names only. **No ICD code is attached here, and that is a decision rather
    than an omission.**

    The obvious shortcut is to look each condition up in the loaded ICD table
    and store what comes back. It was tried, and what comes back is wrong often
    enough to be dangerous: "Type 1 diabetes mellitus" resolves to `E10.10`,
    which is type 1 *with ketoacidosis*, not the unspecified `E10.9`;
    "Epilepsy" resolves to a specific localisation-related variant rather than
    `G40.909`; and coeliac disease, sickle cell disease and iron deficiency
    anaemia resolve to nothing at all, because the bundled table is the US
    clinical modification and spells them the other way.

    A wrong code on a child's problem list is worse than no code: it is a
    clinical claim nobody made, and it travels — into reports, into insurance,
    into the next doctor's reading of the file. So the panel offers the name
    and the doctor attaches the code through the ICD search already sitting in
    the same form, which knows about the spelling.
    """
    meta = panel(key) or {}
    field = "label_en" if lang == "en" else "label_ar"
    return [{"code": row["code"],
             "label": row.get(field) or row.get("label_ar"),
             "label_ar": row.get("label_ar"),
             "label_en": row.get("label_en")}
            for row in meta.get("conditions") or []]


def problems_already_on(patient_id, keys):
    """The condition codes from these panels that are already on the file.

    Matched on the stored Arabic title, which is what the chip writes, so a
    condition added by pressing the chip is recognised and one typed by hand
    in different words is not. That asymmetry is deliberate: the alternative is
    fuzzy matching a doctor's free text against a fixed list, and a chip that
    greyed itself out because it *guessed* the child already had asthma would
    be hiding a real action behind a guess.

    Worst case here is an offered chip for something already on the list, and
    the problem list itself is visible on the same file — which is a smaller
    cost than a chip that quietly refuses to work.
    """
    from app.models import PatientProblem

    titles = {row.title for row in
              PatientProblem.query.filter_by(patient_id=patient_id).all()}
    if not titles:
        return set()
    found = set()
    for key in keys:
        for row in (panel(key) or {}).get("conditions") or []:
            if row.get("label_ar") in titles:
                found.add(row["code"])
    return found


def history_for(patient_id, keys):
    """``{panel_key: PanelHistory}`` for the panels this doctor works.

    Read for the whole set in one query rather than one per panel: the visit
    screen renders every panel at once, so a per-panel lookup would be twenty
    queries to draw one page.
    """
    from app.models import PanelHistory

    if not keys:
        return {}
    rows = PanelHistory.query.filter(
        PanelHistory.patient_id == patient_id,
        PanelHistory.panel.in_(list(keys))).all()
    return {row.panel: row for row in rows}


def save_history(patient_id, key, text, user_id=None):
    """Write this specialty's case history for this child, or clear it.

    One row per patient per panel, updated in place. Clearing it to blank
    **deletes the row** rather than leaving an empty one behind, so "has this
    specialty written anything" stays a question the data answers by itself.

    Returns the row, or ``None`` when it was cleared.
    """
    from app.extensions import db
    from app.models import PanelHistory

    if panel(key) is None:
        return None

    row = PanelHistory.query.filter_by(patient_id=patient_id, panel=key).first()
    text = (text or "").strip()

    if not text:
        if row is not None:
            db.session.delete(row)
        return None

    if row is None:
        row = PanelHistory(patient_id=patient_id, panel=key)
        db.session.add(row)
    row.text = text
    row.updated_by = user_id
    return row
