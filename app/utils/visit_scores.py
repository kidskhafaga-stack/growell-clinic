"""Assessment tools inside the visit (DOCTOR_EASE_PLAN.md ب-٤).

The tools live in ``data/visit_scores.json`` — items and points exactly as the
published source has them, the source named beside each. The doctor marks
what they see; the program only adds it up. The result is a **score**, never
a decision: the band beside it is printed only where the source itself
defines one, with that source.

A finished score is kept as an ordinary reading (``Measurement``) on the
visit, so it draws a curve with every other number the child has. Which
answer was picked for each item rides in ``value_text`` (option positions,
dot-separated) so the visit screen can show them again.

The server adds it up again from the posted answers; what the page showed is
a convenience, never what is saved.
"""
import json
import os
from functools import lru_cache

_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "visit_scores.json")


@lru_cache(maxsize=1)
def _catalogue():
    with open(_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def catalogue_tools():
    """The tools as the catalogue has them — a licensed one without wording."""
    return list(_catalogue()["tools"])


# ---- licensed tools (c-ACT, ACT) ---------------------------------------
# Their wording is copyrighted. The catalogue carries only their shape; a
# clinic that holds a licence enters the official text and who granted it
# (Setting ``score_text:<key>``), and only then does the tool appear.
def licence_text(key):
    from app.models import Setting

    try:
        data = json.loads(Setting.get(f"score_text:{key}") or "{}")
    except (TypeError, ValueError):
        data = {}
    return data if isinstance(data, dict) else {}


def _lang_ready(tool, text, lang):
    items = text.get("items") or []
    if len(items) != len(tool["items"]):
        return False
    for shape, given in zip(tool["items"], items):
        opts = given.get(f"options_{lang}") or []
        if not (given.get(lang) or "").strip() or len(opts) != len(shape["options"]) \
                or not all((o or "").strip() for o in opts):
            return False
    return True


def licence_ready(tool, text=None):
    """``[langs]`` the clinic has entered the full wording in, when it has
    also said whose licence it is; ``[]`` otherwise."""
    if not tool.get("licensed"):
        return ["ar", "en"]
    text = licence_text(tool["key"]) if text is None else text
    if not (text.get("holder") or "").strip():
        return []
    return [lang for lang in ("ar", "en") if _lang_ready(tool, text, lang)]


def _with_text(tool):
    """A licensed tool with the clinic's wording put into its shape."""
    if not tool.get("licensed"):
        return tool
    text = licence_text(tool["key"])
    langs = licence_ready(tool, text)
    if not langs:
        return None
    out = dict(tool, licence_holder=text.get("holder", ""), licence_ref=text.get("ref", ""))
    items = []
    for shape, given in zip(tool["items"], text["items"]):
        item = dict(shape)
        for lang in langs:
            item[f"label_{lang}"] = given[lang].strip()
        item.setdefault("label_ar", item.get("label_en", ""))
        options = []
        for k, opt in enumerate(shape["options"]):
            o = dict(opt)
            for lang in langs:
                o[lang] = given[f"options_{lang}"][k].strip()
            o.setdefault("ar", o.get("en", ""))
            options.append(o)
        item["options"] = options
        items.append(item)
    out["items"] = items
    return out


# ---- the clinic's band limits (the owner, 10 Dec 2026) -----------------
# «حدود wPCDAI: ٤٠ خفيف و٥٧٫٥ متوسط — اه ويقدر يعدله». The published limits
# stay the default; the clinic may move a band's upper limit (never its name,
# never the points, never the tool's maximum). Kept as Setting
# ``score_bands:<key>`` — one number per band but the last — and a moved band
# says so on the visit, beside the published one.
def editable_tools():
    """Tools whose source prints bands: the ones a clinic may adjust."""
    return [t for t in catalogue_tools() if len(t.get("bands") or []) > 1]


def _limit(b):
    return b["below"] if "below" in b else b.get("max")


def clinic_bands(key):
    """The clinic's limits for ``key`` (``[number, ...]``) or ``None``."""
    from app.models import Setting

    try:
        data = json.loads(Setting.get(f"score_bands:{key}") or "null")
    except (TypeError, ValueError):
        return None
    if not isinstance(data, list) or not all(isinstance(x, (int, float)) for x in data):
        return None
    return data


def check_bands(tool, limits):
    """``None`` when ``limits`` fit ``tool`` — one per band but the last,
    each above the one before, inside the tool's range — else what is wrong
    (an i18n key)."""
    bands = tool.get("bands") or []
    if len(limits) != len(bands) - 1:
        return "vs.bands_count"
    lo, hi = tool.get("min", 0), tool.get("max")
    prev = None
    for x in limits:
        if x <= lo or (hi is not None and x >= hi):
            return "vs.bands_range"
        if prev is not None and x <= prev:
            return "vs.bands_order"
        prev = x
    return None


def _with_bands(tool):
    """The tool with the clinic's limits put into its bands, when it has
    written valid ones; ``bands_clinic`` marks it, ``bands_published`` keeps
    the source's."""
    limits = clinic_bands(tool["key"]) if tool.get("bands") else None
    if not limits or check_bands(tool, limits):
        return tool
    out = dict(tool, bands_published=tool["bands"], bands_clinic=True)
    bands = []
    for b, x in zip(tool["bands"], limits + [None]):
        b = dict(b)
        if x is not None:
            b[("below" if "below" in b else "max")] = x
        bands.append(b)
    out["bands"] = bands
    return out


def save_bands(key, limits):
    from app.models import Setting

    Setting.set(f"score_bands:{key}", json.dumps(limits) if limits else "")


def all_tools():
    """Every tool ready to use: a licensed one only once its wording is in,
    and with the clinic's band limits where it has moved them."""
    return [_with_bands(t) for t in (_with_text(t) for t in catalogue_tools()) if t is not None]


def save_licence(key, holder, ref, items):
    """Keep a clinic's licensed wording. ``items``: one dict per question,
    ``{ar, en, options_ar: [...], options_en: [...]}``."""
    from app.models import Setting

    Setting.set(f"score_text:{key}", json.dumps(
        {"holder": (holder or "").strip()[:200], "ref": (ref or "").strip()[:200],
         "items": items}, ensure_ascii=False))


def by_code():
    """Every tool in the catalogue by its reading code (shape and names)."""
    return {t["code"]: t for t in catalogue_tools()}


def tools_for(panel_keys=()):
    """The tools offered on a visit: everywhere ones (``"*"``) and those
    named for one of the visit's specialty panels."""
    keys = set(panel_keys or ())
    return [t for t in all_tools() if "*" in t.get("for", []) or keys & set(t.get("for", []))]


def band(tool, total):
    """The first band holding ``total``: ``below`` is a strict limit
    («PUCAI < 10»), ``max`` an inclusive one — each band written the way its
    source prints it."""
    for b in tool.get("bands") or []:
        if ("below" in b and total < b["below"]) or ("max" in b and total <= b["max"]):
            return b
    return None


def total_of(tool, picks):
    """``picks``: one option position per item, or ``None`` where unanswered.
    The sum when every item is answered with an option it has, else ``None``.

    A tool scored as a **proportion** (``"scoring": "proportion"`` — the PSQ,
    8 Dec 2026) gives its points over the items answered, an option marked
    ``missing`` («don't know») counting as not answered; to two decimals, and
    ``None`` when nothing was answered at all."""
    if len(picks) != len(tool["items"]):
        return None
    total, answered = 0, 0
    for item, pick in zip(tool["items"], picks):
        if pick is None or not 0 <= pick < len(item["options"]):
            return None
        opt = item["options"][pick]
        if opt.get("missing"):
            continue
        total += opt["points"]
        answered += 1
    if tool.get("scoring") == "proportion":
        return round(total / answered, 2) if answered else None
    return total


def age_pick(tool, patient):
    """For an item answered by the patient's age (``from_age``): the option
    whose years hold this patient, by item position. ``{}`` when none does."""
    if patient is None or not patient.date_of_birth:
        return {}
    years = patient.age_parts[0]
    out = {}
    for i, item in enumerate(tool["items"]):
        if not item.get("from_age"):
            continue
        for j, opt in enumerate(item["options"]):
            low, high = opt.get("years") or (None, None)
            if low is not None and low <= years <= high:
                out[i] = j
    return out


def in_age(tool, patient):
    """Whether the patient is inside the ages the tool was made for (when the
    tool says), so the screen can say when it is used outside them."""
    rng = tool.get("age_months")
    if not rng or patient is None or not patient.date_of_birth:
        return True
    years, months = patient.age_parts
    age = years * 12 + months
    return rng[0] <= age <= rng[1]


def _picks_from_form(tool, form):
    picks = []
    for item in tool["items"]:
        raw = form.get(f"sc_{tool['key']}_{item['code']}")
        picks.append(int(raw) if raw is not None and str(raw).lstrip("-").isdigit() else None)
    return picks


def save(visit, form, user_id=None):
    """Keep each tool the doctor finished on this visit; a tool marked
    cleared is removed; one half answered is left as it was."""
    from app.extensions import db
    from app.models import Measurement

    saved = {}
    for tool in all_tools():
        row = Measurement.query.filter_by(visit_id=visit.id, code=tool["code"]).first()
        if form.get(f"sc_{tool['key']}_clear") == "1":
            if row is not None:
                db.session.delete(row)
            continue
        picks = _picks_from_form(tool, form)
        if all(p is None for p in picks):
            continue
        total = total_of(tool, picks)
        if total is None:
            continue
        if row is None:
            row = Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                              code=tool["code"], panel="score")
            db.session.add(row)
        row.value_num = float(total)
        row.value_text = ".".join(str(p) for p in picks)
        row.unit = None
        row.recorded_by = user_id
        saved[tool["key"]] = total
        _fill_panel(visit, tool, total, user_id)
    return saved


def _panel_of(code):
    """The specialty panel whose box this is, from the catalogue."""
    from app.utils import panels

    return next((key for key in panels.all_panels() if code in panels.field_map(key)), None)


def _fill_panel(visit, tool, total, user_id=None):
    """A tool the catalogue says ``fills`` a panel box writes its total
    there, and the boxes named in ``also`` with their answer — the chest
    review of 30 Nov 2026: «درجة السيطرة» is c-ACT's or ACT's own total,
    not a second number typed by hand. The tool is saved after the panel,
    so on the same save the finished tool is what the box holds."""
    from app.extensions import db
    from app.models import Measurement

    fills = tool.get("fills") or {}
    field = fills.get("field")
    panel = _panel_of(field) if field else None
    if panel is None:
        return
    values = {field: (float(total), None)}
    for code, text in (fills.get("also") or {}).items():
        if _panel_of(code) is not None:
            values[code] = (None, text)
    for code, (num, text) in values.items():
        row = Measurement.query.filter_by(visit_id=visit.id, code=code).first()
        if row is None:
            row = Measurement(patient_id=visit.patient_id, visit_id=visit.id, code=code,
                              panel=_panel_of(code))
            db.session.add(row)
        row.value_num, row.value_text, row.recorded_by = num, text, user_id


def _as_written(value):
    value = round(value, 2)
    return int(value) if value == int(value) else value


def state(visit, tools, lang="ar"):
    """What the visit screen needs for each tool: the answers already saved
    on this visit (or the age-given one), the saved total and its band, the
    last finished score on an earlier visit, and whether the patient is in
    the tool's ages."""
    from app.models import Measurement, Visit

    out = {}
    for tool in tools:
        row = Measurement.query.filter_by(visit_id=visit.id, code=tool["code"]).first()
        picks = {}
        if row is not None and row.value_text:
            for i, part in enumerate(row.value_text.split(".")):
                if part.lstrip("-").isdigit():
                    picks[i] = int(part)
        else:
            picks = age_pick(tool, visit.patient)
        last = (Measurement.query.join(Visit, Measurement.visit_id == Visit.id)
                .filter(Measurement.patient_id == visit.patient_id,
                        Measurement.code == tool["code"],
                        Measurement.visit_id != visit.id,
                        Measurement.value_num.isnot(None),
                        Visit.visit_date <= visit.visit_date)
                .order_by(Visit.visit_date.desc(), Measurement.id.desc()).first())
        # A proportion keeps its two decimals; a sum is a whole number —
        # unless its points have halves (wPCDAI's 7.5, 9 Dec 2026), which
        # are kept: 117.5 cut to 117 would also read in the wrong band.
        whole = (lambda v: round(v, 2)) if tool.get("scoring") == "proportion" else _as_written
        total = whole(row.value_num) if row is not None and row.value_num is not None else None
        b = band(tool, total) if total is not None else None
        out[tool["key"]] = {
            "picks": picks, "total": total,
            "band": (b.get(lang) or b.get("ar")) if b else "",
            "bands_clinic": bool(tool.get("bands_clinic")),
            "last": ({"total": whole(last.value_num), "date": last.visit.visit_date.isoformat()}
                     if last is not None else None),
            "in_age": in_age(tool, visit.patient),
            "age_found": bool(age_pick(tool, visit.patient)) or not any(
                it.get("from_age") for it in tool["items"]),
        }
    return out


__all__ = ["age_pick", "all_tools", "band", "by_code", "in_age", "save", "state",
           "tools_for", "total_of"]
