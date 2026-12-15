"""Fenton preterm growth charts, read from the clinic's own copy of the
official file — the owner, 9 Dec 2026: «ايوه بس بص على الى احنا عاملينه فى
منحنيات النمو علشان ميتعارضش معاه ويبقى بيكمل».

**Fenton 2025 ships with the program** (``app/data/fenton``) — the owner,
14 Dec 2026: «انا عايزه يبقى على طول فى البرنامج من غير رفع», chosen with
the licence in front of him: the charts' data is shared «at no charge for
individual researchers and individual hospitals under a Creative Commons
licence. For commercial uses of the data, a licencing manager negotiates the
licencing fee» (Fenton et al., Paediatr Perinat Epidemiol 2025, PMC12391854);
``app/data/fenton/README.md`` says where the file came from and whose
decision it was. Before that (9 Dec) nothing shipped and every clinic loaded
the file itself.

A clinic can still load its own copy of an official file here — Fenton
2013, or a newer Fenton 2025 extract — and it is kept in the clinic's own
folder (``instance/growth_refs``), which no update replaces. The clinic's
copy wins over the one that ships; removing it brings the shipped one back.

The file is the official extract's shape, one row per age, sex and measure::

    "chart","age","age_units","gender","measure","measure_units","L","M","S"
    "fenton_2025",22.5,"weeks","f","head_circ","cm",1,19.44,0.0675

**One chart is one reference.** Fenton 2013 and Fenton 2025 are separate
entries on the growth chart's reference list, and neither is ever mixed with
WHO: the screen shows one reference at a time, as it always has.

What it adds to the chart that is already there (``blueprints/growth``):

* the x-axis is postmenstrual age in weeks — the gestation at birth plus the
  days since; a child with no gestation on file has no Fenton point;
* the lines P3, P10, P25, P50, P75, P90 and P97 from the file's LMS, by the
  same Cole formulas the WHO/CDC charts use (``utils/growth``);
* each measurement's Z and percentile, and the birth weight at its own
  gestation — on Fenton that is where it belongs;
* weight gain between consecutive weights in g/kg/day, by the exponential
  model (Patel 2005; ``utils/neonatal.gain_velocity``).

Outside the file's weeks nothing is computed: the screen says the child has
moved on to WHO at corrected age.
"""
import csv
import io
import json
import math
import os
from datetime import datetime

#: The charts this reader knows, by the ``chart`` value in the official file.
CHARTS = {
    "fenton_2013": {"en": "Fenton 2013 (preterm)", "ar": "Fenton 2013 (الخُدَّج)"},
    "fenton_2025": {"en": "Fenton 2025 (preterm)", "ar": "Fenton 2025 (الخُدَّج)"},
}

#: The file's measures, as the growth chart's indicator keys.
MEASURES = {"weight": "wfa", "length": "hfa", "head_circ": "hcfa"}

#: The unit each measure may come in, and the factor to the chart's unit
#: (the chart is in kg and cm, as the WHO/CDC charts are).
UNITS = {"weight": {"g": 0.001, "kg": 1.0}, "length": {"cm": 1.0}, "head_circ": {"cm": 1.0}}

#: The lines drawn, with their Z.
LINES = [("P3", -1.88079), ("P10", -1.28155), ("P25", -0.67449), ("P50", 0.0),
         ("P75", 0.67449), ("P90", 1.28155), ("P97", 1.88079)]

COLUMNS = ("chart", "age", "age_units", "gender", "measure", "measure_units", "L", "M", "S")

#: Fewest rows a measure needs for one sex, so a cut-off paste is refused.
MIN_ROWS = 20


def ref_key(chart):
    """``fenton_2025`` → ``FENTON_2025``, the key on the chart's list."""
    return chart.upper()


def chart_of(ref):
    """The chart a reference key names, or ``None``."""
    chart = (ref or "").lower()
    return chart if chart in CHARTS else None


# ------------------------------------------------------------- the file --
def parse(text):
    """``(chart, tables, None)`` or ``(None, None, why)`` — ``why`` is an i18n
    key. ``tables`` is ``{indicator: {"male"|"female": [(weeks, L, M, S)]}}``
    with weight already in kg."""
    try:
        rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    except csv.Error:
        return None, None, "fenton.bad_file"
    if not rows or any(c not in (rows[0] or {}) for c in COLUMNS):
        return None, None, "fenton.bad_columns"
    charts = {(r.get("chart") or "").strip().lower() for r in rows}
    if len(charts) != 1 or next(iter(charts)) not in CHARTS:
        return None, None, "fenton.bad_chart"
    chart = next(iter(charts))
    tables = {}
    for r in rows:
        measure = (r["measure"] or "").strip()
        unit = (r["measure_units"] or "").strip()
        sex = {"m": "male", "f": "female"}.get((r["gender"] or "").strip().lower())
        if measure not in MEASURES or unit not in UNITS[measure] or sex is None:
            return None, None, "fenton.bad_row"
        if (r["age_units"] or "").strip() != "weeks":
            return None, None, "fenton.bad_row"
        try:
            weeks, l, m, s = (float(r[k]) for k in ("age", "L", "M", "S"))
        except (TypeError, ValueError):
            return None, None, "fenton.bad_row"
        if not all(math.isfinite(v) for v in (weeks, l, m, s)) or m <= 0 or s <= 0 or not 20 <= weeks <= 52:
            return None, None, "fenton.bad_row"
        tables.setdefault(MEASURES[measure], {}).setdefault(sex, []).append(
            (weeks, l, m * UNITS[measure][unit], s))
    for indicator in MEASURES.values():
        for sex in ("male", "female"):
            rows_ = tables.get(indicator, {}).get(sex) or []
            if len(rows_) < MIN_ROWS:
                return None, None, "fenton.too_few"
            rows_.sort()
    return chart, tables, None


def _folder():
    from flask import current_app

    return os.path.join(current_app.instance_path, "growth_refs")


def _path(chart):
    return os.path.join(_folder(), f"{chart}.json")


def save(chart, tables, filename, user_name):
    """Keep the clinic's copy, replacing an older one of the same chart."""
    os.makedirs(_folder(), exist_ok=True)
    weeks = [w for t in tables.values() for rows in t.values() for w, *_ in rows]
    meta = {"chart": chart, "file": filename, "by": user_name,
            "at": datetime.utcnow().isoformat(timespec="seconds"),
            "min_weeks": min(weeks), "max_weeks": max(weeks)}
    with open(_path(chart), "w", encoding="utf-8") as fh:
        json.dump({"meta": meta, "tables": tables}, fh)
    _cache.pop(chart, None)
    return meta


def remove(chart):
    if os.path.exists(_path(chart)):
        os.remove(_path(chart))
    _cache.pop(chart, None)


_cache = {}
_shipped_cache = {}

#: The charts that ship with the program, and their file in ``app/data/fenton``.
SHIPPED = {"fenton_2025": "fenton2025_lmsdata.csv"}


def _shipped_path(chart):
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "data", "fenton", SHIPPED[chart])


def _shipped(chart):
    """The copy that comes with the program, read once per process."""
    from flask import current_app

    if chart not in SHIPPED or not current_app.config.get("FENTON_SHIPPED", True):
        return None
    if chart not in _shipped_cache:
        try:
            with open(_shipped_path(chart), encoding="utf-8") as fh:
                got, tables, why = parse(fh.read())
        except OSError:
            got, tables, why = None, None, "missing"
        if why or got != chart:
            _shipped_cache[chart] = None
        else:
            weeks = [w for t in tables.values() for rows in t.values() for w, *_ in rows]
            _shipped_cache[chart] = {
                "meta": {"chart": chart, "file": SHIPPED[chart], "by": "", "at": "",
                         "shipped": True, "min_weeks": min(weeks), "max_weeks": max(weeks)},
                "tables": tables}
    return _shipped_cache[chart]


def _load(chart):
    """The clinic's own copy if it loaded one, else the one that ships."""
    if chart not in CHARTS:
        return None
    if chart not in _cache:
        try:
            with open(_path(chart), encoding="utf-8") as fh:
                _cache[chart] = json.load(fh)
        except (OSError, ValueError):
            return _shipped(chart)
    return _cache[chart]


def loaded():
    """``{chart: meta}`` for the charts on hand — the clinic's own copies
    and the ones that ship (``meta["shipped"]``)."""
    out = {}
    for chart in CHARTS:
        data = _load(chart)
        if data:
            out[chart] = data["meta"]
    return out


def references():
    """Entries for the growth chart's reference list, one per loaded chart."""
    return [{"key": ref_key(c), "label": CHARTS[c], "weeks": True,
             "min_week": m["min_weeks"], "max_week": m["max_weeks"]}
            for c, m in loaded().items()]


def _table(chart, indicator, gender):
    data = _load(chart)
    sex = "female" if gender == "female" else "male" if gender == "male" else None
    if not data or sex is None:
        return None
    rows = (data["tables"].get(indicator) or {}).get(sex)
    return [tuple(r) for r in rows] if rows else None


# ---------------------------------------------------------- the numbers --
def pma_weeks(patient, on_date):
    """Postmenstrual age in weeks on ``on_date``: gestation at birth plus the
    days since. ``None`` without a gestation or a date of birth."""
    ga = getattr(patient, "gestation_total_days", None)
    dob = getattr(patient, "date_of_birth", None)
    if not ga or dob is None or on_date is None or on_date < dob:
        return None
    return (ga + (on_date - dob).days) / 7.0


def curves(chart, indicator, gender):
    """``{"weeks": [...], "P3": [...], …}`` or ``None``."""
    from app.utils.growth import value_at_z

    table = _table(chart, indicator, gender)
    if not table:
        return None
    out = {"weeks": [], **{name: [] for name, _ in LINES}}
    for weeks, l, m, s in table:
        out["weeks"].append(round(weeks, 3))
        for name, z in LINES:
            v = value_at_z(l, m, s, z)
            out[name].append(round(v, 4) if v is not None else None)
    return out


def point(chart, indicator, gender, weeks, value):
    """``{"weeks", "value", "z", "percentile"}`` or ``None`` outside the
    file's weeks."""
    from app.utils.growth import _lms, percentile_from_z, zscore

    table = _table(chart, indicator, gender)
    if not table or weeks is None or value is None:
        return None
    if weeks < table[0][0] or weeks > table[-1][0]:
        return None
    z = zscore(float(value), *_lms(table, weeks))
    return {"weeks": round(weeks, 2), "value": round(float(value), 3),
            "z": round(z, 2) if z is not None else None,
            "percentile": percentile_from_z(z)}


def velocities(weights):
    """g/kg/day between consecutive ``(date, kg)`` weights, exponential model
    (Patel 2005) — ``[{"from", "to", "days", "gv"}]``."""
    from app.utils.neonatal import gain_velocity

    out = []
    ordered = sorted((d, w) for d, w in weights if d is not None and w)
    for (d1, w1), (d2, w2) in zip(ordered, ordered[1:]):
        gv = gain_velocity(w1, d1, w2, d2)
        if gv is not None:
            out.append({"from": d1, "to": d2, "days": (d2 - d1).days, "gv": round(gv, 1)})
    return out
