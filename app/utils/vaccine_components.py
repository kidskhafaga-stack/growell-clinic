"""Measles, mumps, rubella and varicella counted one component at a time.

The owner, 10 Dec 2026 (the immunology review's follow-up): *«لا تجعل النظام
يساوي بين اسم اللقاحين، بل اجعله يعتمد على مكونات اللقاح … جرعة M تغطي مكون
Measles فقط … ويجب أن يحسب النظام الجرعات المستحقة لكل مكون بصورة مستقلة،
مع مراعاة العمر عند الجرعة والفاصل الزمني»*, and *«جدول التطعيم المصري
الرسمي يجب أن يظل المرجع الأساسي … وتُستخدم قواعد CDC للمقارنة والتحقق وليس
لاستبدال السياسة الوطنية»*.

So this is a card **beside** the schedule, the way polio's series is
(``utils/polio_series``): it changes no due date, no reminder and no
certificate. It reads the doses that were given, asks each one what is in the
vial (``app/data/vaccine_components.json``, or the catalogue's own field for a
clinic vaccine under another code), and counts each component by CDC's rules
— copied, with the page they come from, into that file:

* a dose counts from **12 months** (the routine minimum age), and a dose up to
  **4 days** early still counts — CDC's own words, not a tolerance of ours;
* **two** doses for each component;
* at least **28 days** between two doses of a component;
* the earliest *next* varicella dose is **3 months** after the last one under
  13 years (CDC's routine interval), 28 days from 13 years on;
* two MMRV doses less than **3 months** apart are flagged for the doctor, not
  struck out — the same page says a varicella dose after four weeks «may be
  counted as valid», so the program says what the page says and stops there.

A measles-only dose therefore counts for measles and for nothing else, and a
child with M + MMR is still owed a mumps and a rubella dose.
"""
import json
import os
from datetime import timedelta
from functools import lru_cache

_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data",
                     "vaccine_components.json")


@lru_cache(maxsize=1)
def data():
    with open(_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def order():
    return list(data()["order"])


def name(component, lang="ar"):
    names = data()["components"].get(component) or {}
    return names.get("en" if lang == "en" else "ar", component)


def parse(text):
    """The catalogue field «مكونات اللقاح» — comma-separated keys — read
    back, unknown words dropped, in the file's order."""
    words = {w.strip().lower() for w in (text or "").split(",")}
    return [c for c in order() if c in words]


def components_of(vaccine, brand=None):
    """Which of the four components this product carries — read from its
    antigens (``utils/vaccine_antigens``: the product's own list, the
    vaccine's «مكونات اللقاح», the composition text, then the code)."""
    if vaccine is None and brand is None:
        return []
    from app.utils.vaccine_antigens import antigens_of

    mine = set(antigens_of(vaccine, brand))
    return [c for c in order() if c in mine]


def _add_months(day, months):
    from app.utils.vaccines import add_months

    return add_months(day, months)


def _given(patient_id):
    """``[(row, components)]`` given, oldest first — only doses that carry at
    least one of the four components."""
    from app.models import PatientVaccine

    rows = (PatientVaccine.query.filter_by(patient_id=patient_id)
            .order_by(PatientVaccine.given_date, PatientVaccine.id).all())
    out = []
    for row in rows:
        if (row.event_type or "given") != "given" or row.given_date is None:
            continue
        comps = components_of(row.vaccine, row.brand)
        if comps:
            out.append((row, comps))
    return out


def _is_mmrv(comps):
    return set(comps) >= {"measles", "mumps", "rubella", "varicella"}


def _read(component, dob, given, rules):
    """``(counted, not_counted, flags)`` for one component."""
    grace = timedelta(days=rules["grace_days"])
    min_day = (_add_months(dob, rules["min_age_months"]) - grace
               if dob else None)
    gap = timedelta(days=rules["min_gap_days"]) - grace
    counted, not_counted, flags = [], [], []
    last = None
    for row, comps in given:
        if component not in comps:
            continue
        if min_day is not None and row.given_date < min_day:
            not_counted.append({"row": row, "why": "too_young"})
            continue
        if last is not None and row.given_date - last[0].given_date < gap:
            not_counted.append({"row": row, "why": "too_soon"})
            continue
        if (last is not None and _is_mmrv(comps) and _is_mmrv(last[1])
                and row.given_date < _add_months(last[0].given_date,
                                                 rules["mmrv_gap_months"])):
            flags.append({"row": row, "why": "mmrv_gap"})
        counted.append(row)
        last = (row, comps)
    return counted, not_counted, flags


def _next_day(component, dob, counted, rules, today):
    if dob is None:
        return None
    earliest = _add_months(dob, rules["min_age_months"])
    if counted:
        last = counted[-1].given_date
        adult = _add_months(dob, 12 * rules["varicella_adult_age_years"])
        if component == "varicella" and today < adult:
            after = _add_months(last, rules["varicella_next_months_under_13"])
        else:
            after = last + timedelta(days=rules["min_gap_days"])
        earliest = max(earliest, after)
    return max(earliest, today)


def _covering(missing):
    """Catalogue vaccines that carry every missing component, the ones with
    the fewest extra components first. Said, never chosen."""
    from app.models import Vaccine

    if not missing:
        return []
    found = []
    for v in Vaccine.query.order_by(Vaccine.sort_order).all():
        comps = set(components_of(v))
        if comps and comps >= set(missing):
            found.append((len(comps - set(missing)), v.sort_order or 0, v))
    found.sort(key=lambda x: (x[0], x[1]))
    return [v for _, _, v in found]


def status(patient, today=None):
    """The four components for one child, by CDC's rules."""
    from app.utils.clock import local_today

    today = today or local_today()
    rules = data()["rules"]
    dob = patient.date_of_birth
    given = _given(patient.id)
    rows = []
    for c in order():
        counted, not_counted, flags = _read(c, dob, given, rules)
        missing = max(rules["doses"] - len(counted), 0)
        rows.append({
            "component": c, "counted": counted, "not_counted": not_counted,
            "flags": flags, "need": rules["doses"], "missing": missing,
            "complete": not missing,
            "next": (_next_day(c, dob, counted, rules, today)
                     if missing else None),
        })
    missing = [r["component"] for r in rows if r["missing"]]
    return {
        "rows": rows,
        "given": given,
        "complete": not missing,
        "done": len(rows) - len(missing),
        "total": len(rows),
        "missing": missing,
        "covering": _covering(missing),
        "source": data()["source"],
        "rules": rules,
    }
