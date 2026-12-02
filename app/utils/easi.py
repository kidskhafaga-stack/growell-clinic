"""EASI worked out from its parts — the owner's choice of 2 Dec 2026 for the
dermatology panel (SPECIALTY_REVIEW_PLAN, «الجلدية»): «EASI كمقياس أساسي».

The published index, nothing of ours — as Hanifin et al. print it in their
practical guide (Dermatitis 2022;33:187–192, PMC9154300, Figure 1 and «The
EASI basics»):

* each of the four regions — head and neck, trunk, upper extremities, lower
  extremities — gets an **area score** from the share of it involved: 0 none,
  1 for 1–9 %, 2 for 10–29 %, 3 for 30–49 %, 4 for 50–69 %, 5 for 70–89 %,
  6 for 90–100 %;
* and four signs, each 0–3 (half points allowed between 1 and 3, so 1.5 and
  2.5 but not 0.5): erythema, oedema/papulation, excoriation,
  lichenification;
* region score = (sum of the four signs) × area score × the region's
  multiplier — for a child **under 8**: head/neck 0.2, trunk 0.3, upper 0.2,
  lower 0.3; from 8 on: 0.1, 0.3, 0.2, 0.4;
* EASI = the sum of the four region scores, 0–72.

The severity words beside it are the guide's Figure 1 «EASI score
interpretation» (from Leshem et al., Br J Dermatol 2015): 0 clear, 0.1–1.0
almost clear, 1.1–7.0 mild, 7.1–21.0 moderate, 21.1–50.0 severe, 50.1–72.0
very severe.

Which panel box takes the result is the catalogue's (``"calc": "easi"``).
"""
from app.extensions import db

SOURCE = ("Hanifin JM, Baghoomian W, Grinich E, et al. The Eczema Area and Severity "
          "Index — a practical guide. Dermatitis 2022;33:187–192 (PMC9154300), Figure 1")
BANDS_SOURCE = "Leshem YA et al., Br J Dermatol 2015, as printed in Hanifin 2022 Figure 1"

REGIONS = ("head", "trunk", "upper", "lower")
SIGNS = ("erythema", "oedema", "excoriation", "lichenification")
MULTIPLIERS = {
    "child": {"head": 0.2, "trunk": 0.3, "upper": 0.2, "lower": 0.3},   # under 8 years
    "adult": {"head": 0.1, "trunk": 0.3, "upper": 0.2, "lower": 0.4},   # 8 years and over
}
CHILD_UNDER_YEARS = 8
SIGN_VALUES = (0, 1, 1.5, 2, 2.5, 3)

#: (the % the band stops below, area score) — 0 % is 0, 90 % and over is 6.
AREA_BANDS = ((10, 1), (30, 2), (50, 3), (70, 4), (90, 5))

PARTS_SUFFIX = "_parts"


def area_score(percent):
    """The area score (0–6) for the share of a region involved, or ``None``."""
    try:
        p = float(percent)
    except (TypeError, ValueError):
        return None
    if not 0 <= p <= 100:
        return None
    if p == 0:
        return 0
    for below, score in AREA_BANDS:
        if p < below:
            return score
    return 6


def group_for(age_years):
    """``"child"`` under 8, ``"adult"`` from 8, ``None`` with no age."""
    if age_years is None:
        return None
    return "child" if age_years < CHILD_UNDER_YEARS else "adult"


def compute(regions, group):
    """The index from ``{region: {"area": %, sign: 0–3, …}}``, or ``None``
    when a part is missing or outside its published range."""
    mult = MULTIPLIERS.get(group)
    if not mult:
        return None
    total = 0.0
    for r in REGIONS:
        part = (regions or {}).get(r) or {}
        area = area_score(part.get("area"))
        if area is None:
            return None
        signs = []
        for s in SIGNS:
            try:
                v = float(part.get(s))
            except (TypeError, ValueError):
                return None
            if v not in SIGN_VALUES:
                return None
            signs.append(v)
        total += sum(signs) * area * mult[r]
    return round(total, 2)


def band(total):
    if total is None:
        return None
    if total == 0:
        return "clear"
    for top, name in ((1.0, "almost_clear"), (7.0, "mild"), (21.0, "moderate"), (50.0, "severe")):
        if total <= top:
            return name
    return "very_severe"


def age_years(patient, on_date):
    dob = getattr(patient, "date_of_birth", None)
    if dob is None or on_date is None:
        return None
    return (on_date - dob).days / 365.25


def fields_asking(keys):
    """``{code: panel}`` — the boxes on these panels worked out with EASI."""
    from app.utils import panels

    out = {}
    for key in keys or ():
        for code, field in panels.field_map(key).items():
            if field.get("calc") == "easi":
                out.setdefault(code, key)
    return out


def _from_form(form, code):
    get = lambda name: (form.get(f"{code}__{name}") or "").strip()  # noqa: E731
    return {r: {"area": get(f"{r}_area"), **{s: get(f"{r}_{s}") for s in SIGNS}} for r in REGIONS}


def _pack(raw):
    return "|".join(",".join([raw[r]["area"], *[raw[r][s] for s in SIGNS]]) for r in REGIONS)[:120]


def unpack(text):
    rows = (text or "").split("|")
    if len(rows) != len(REGIONS):
        return None
    out = {}
    for r, row in zip(REGIONS, rows):
        cells = row.split(",")
        if len(cells) != 1 + len(SIGNS):
            return None
        out[r] = {"area": cells[0], **dict(zip(SIGNS, cells[1:]))}
    return out


def save(visit, form, keys, user_id=None):
    """Work out every EASI box on these panels whose parts were all posted,
    and keep the parts beside it. A tool left empty changes nothing; one half
    filled is not a score — the box keeps what the doctor typed."""
    from app.models import Measurement

    group = group_for(age_years(visit.patient, visit.visit_date))
    saved = {}
    for code, panel in fields_asking(keys).items():
        raw = _from_form(form, code)
        if not any(v for part in raw.values() for v in part.values()):
            continue
        total = compute(raw, group)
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
    """``{code: {"parts", "total", "band", "group", "mult"}}`` for the screen."""
    from app.models import Measurement

    group = group_for(age_years(visit.patient, visit.visit_date))
    out = {}
    for code in fields_asking(keys):
        parts_row = Measurement.query.filter_by(visit_id=visit.id, code=code + PARTS_SUFFIX).first()
        row = Measurement.query.filter_by(visit_id=visit.id, code=code).first()
        total = row.value_num if row is not None else None
        out[code] = {"parts": unpack(parts_row.value_text) if parts_row else None,
                     "total": total, "band": band(total), "group": group,
                     "mult": MULTIPLIERS.get(group)}
    return out
