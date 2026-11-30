"""SCORAD worked out from its parts — the owner's choice of 30 Nov 2026 for
the box «شدّة الأكزيما SCORAD» (SPECIALTY_REVIEW_PLAN, the chest and allergy
review): «أداة بتحسب المعادلة».

The published index, nothing of ours:

    SCORAD = A/5 + 7B/2 + C

* **A** — extent, the percentage of the body surface affected (0–100, by the
  rule of nines);
* **B** — intensity, six signs each 0–3 on a representative area: erythema,
  oedema/papulation, oozing/crusts, excoriations, lichenification, dryness
  (0–18);
* **C** — the two symptoms over the last three days and nights, each 0–10:
  itch and sleeplessness (0–20).

The maximum is 103. The severity words beside it are the consensus report's
own (Kunz et al. 1997): under 25 mild, 25 to 50 moderate, over 50 severe.

Which panel box takes the result is the catalogue's (``"calc": "scorad"`` on a
field), so the same tool works wherever a specialty asks for it.
"""
from app.extensions import db

SOURCE = ("European Task Force on Atopic Dermatitis. Severity scoring of atopic "
          "dermatitis: the SCORAD index. Dermatology 1993;186:23–31")
BANDS_SOURCE = ("Kunz B, Oranje AP, Labrèze L, et al. Clinical validation and guidelines "
                "for the SCORAD index. Dermatology 1997;195:10–19")

#: The six signs of B, in the published order.
SIGNS = ("erythema", "oedema", "oozing", "excoriation", "lichenification", "dryness")


#: The parts are kept beside the result so the screen shows them again.
PARTS_SUFFIX = "_parts"


def compute(extent, signs, itch, sleep):
    """The index, to one decimal, or ``None`` when a part is missing or
    outside its published range."""
    try:
        extent = float(extent)
        signs = [int(s) for s in signs]
        itch, sleep = float(itch), float(sleep)
    except (TypeError, ValueError):
        return None
    if not 0 <= extent <= 100 or len(signs) != len(SIGNS) or any(not 0 <= s <= 3 for s in signs):
        return None
    if not (0 <= itch <= 10 and 0 <= sleep <= 10):
        return None
    return round(extent / 5 + 7 * sum(signs) / 2 + itch + sleep, 1)


def band(total):
    if total is None:
        return None
    if total < 25:
        return "mild"
    if total <= 50:
        return "moderate"
    return "severe"


def fields_asking(keys):
    """``{code: panel}`` — the boxes on these panels the catalogue works out
    with this tool."""
    from app.utils import panels

    out = {}
    for key in keys or ():
        for code, field in panels.field_map(key).items():
            if field.get("calc") == "scorad":
                out.setdefault(code, key)
    return out


def _from_form(form, code):
    get = lambda part: (form.get(f"{code}__{part}") or "").strip()  # noqa: E731
    raw = {"a": get("a"), "signs": [get(s) for s in SIGNS], "itch": get("itch"), "sleep": get("sleep")}
    return raw


def _pack(raw):
    return "|".join([raw["a"], ",".join(raw["signs"]), raw["itch"], raw["sleep"]])[:80]


def unpack(text):
    parts = (text or "").split("|")
    if len(parts) != 4:
        return None
    signs = parts[1].split(",")
    if len(signs) != len(SIGNS):
        return None
    return {"a": parts[0], "signs": dict(zip(SIGNS, signs)), "itch": parts[2], "sleep": parts[3]}


def save(visit, form, keys, user_id=None):
    """Work out every SCORAD box on these panels whose parts were all posted,
    and keep the parts beside it. A tool left empty changes nothing; one
    half filled is not a score and is not saved — the box keeps what the
    doctor typed."""
    from app.models import Measurement

    saved = {}
    for code, panel in fields_asking(keys).items():
        raw = _from_form(form, code)
        if not any([raw["a"], raw["itch"], raw["sleep"], *raw["signs"]]):
            continue
        total = compute(raw["a"], raw["signs"], raw["itch"], raw["sleep"])
        if total is None:
            continue
        for c, num, text in ((code, total, None), (code + PARTS_SUFFIX, None, _pack(raw))):
            row = Measurement.query.filter_by(visit_id=visit.id, code=c).first()
            if row is None:
                row = Measurement(patient_id=visit.patient_id, visit_id=visit.id, code=c,
                                  panel=panel if c == code else "calc")
                db.session.add(row)
            row.value_num, row.value_text, row.recorded_by = num, text, user_id
        saved[code] = total
    return saved


def state(visit, keys):
    """``{code: {"parts", "total", "band"}}`` for the screen."""
    from app.models import Measurement

    out = {}
    for code in fields_asking(keys):
        parts_row = Measurement.query.filter_by(visit_id=visit.id, code=code + PARTS_SUFFIX).first()
        row = Measurement.query.filter_by(visit_id=visit.id, code=code).first()
        total = row.value_num if row is not None else None
        out[code] = {"parts": unpack(parts_row.value_text) if parts_row else None,
                     "total": total, "band": band(total)}
    return out
