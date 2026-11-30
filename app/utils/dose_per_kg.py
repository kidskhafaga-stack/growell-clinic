"""How much a written dose has thinned as the child grew — the neurology
review of 30 Nov 2026 (SPECIALTY_REVIEW_PLAN): «الجرعة بقت أقل لكل كجم بعد
زيادة الوزن»; the dose from the prescription, the weight from the vitals,
and **only the number said** — never a new dose.

* **Which drugs:** the regimen now — the lines of the most recent visit that
  wrote any drug of the family the alert names by ATC code (``N03A``,
  antiepileptics). A drug left off since is not this child's dose.
* **The fall:** the same milligrams over more kilograms. mg/kg falls by
  ``1 − weight then / weight now`` whatever the dose was, so the percentage
  needs no dose at all; the mg/kg themselves are said beside it only when
  the line can be read (``250 mg`` / ``5 ml`` of a product with its
  concentration / ``1`` tablet of a product with its strength, and a
  frequency the shorthand reader knows).
* **The weights:** the newest weight on or before the day it was written,
  and the newest weight of all — from the vitals and the growth chart both.

How big a fall matters is the clinic's number. Nothing here is a threshold.
"""
import re

_MG_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(mg|ملجم|مجم|مج|ملغ)\b", re.I)
_ML_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(ml|مل)\b", re.I)
_COUNT_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(t|tab|tabs|قرص|اقراص|أقراص|c|cap|كبسولة|ق|ك)?\s*$", re.I)
_SOLID = ("tablet", "capsule")


def _num(text):
    return float(text.replace(",", "."))


def _family(med, prefix):
    drug = med.drug
    for g in [med.generic] + ([drug.generic] + list(drug.ingredients or []) if drug else []):
        if g is not None and (g.atc_code or "").upper().startswith(prefix.upper()):
            return True
    return False


def mg_per_day(med):
    """Milligrams a day this line writes, or ``None`` when it cannot be read."""
    from app.utils.rx_shorthand import _to_western, parse_frequency

    freq = parse_frequency(med.frequency or "")
    per_day = freq.get("per_day") if freq else None
    if not per_day:
        return None
    dose = _to_western(med.dose or "").strip()
    drug = med.drug
    m = _MG_RE.search(dose)
    if m:
        return round(_num(m.group(1)) * per_day, 1)
    m = _ML_RE.search(dose)
    if m and drug is not None and drug.conc_mg_per_ml:
        return round(_num(m.group(1)) * drug.conc_mg_per_ml * per_day, 1)
    m = _COUNT_RE.match(dose)
    if m and drug is not None and (drug.form or "").lower() in _SOLID:
        strength = _MG_RE.search(_to_western(drug.strength or ""))
        if strength:
            return round(_num(m.group(1)) * _num(strength.group(1)) * per_day, 1)
    return None


def weights(patient_id):
    """``[(date, kg)]`` oldest first, from the vitals and the growth chart."""
    from app.models import GrowthRecord, Visit, VitalSigns

    rows = [(v_date, kg) for kg, v_date in
            VitalSigns.query.join(Visit, VitalSigns.visit_id == Visit.id)
            .filter(Visit.patient_id == patient_id, VitalSigns.weight_kg.isnot(None))
            .with_entities(VitalSigns.weight_kg, Visit.visit_date).all()]
    rows += [(g.record_date, g.weight_kg) for g in
             GrowthRecord.query.filter(GrowthRecord.patient_id == patient_id,
                                       GrowthRecord.weight_kg.isnot(None)).all()]
    return sorted((d, float(kg)) for d, kg in rows if d is not None and kg)


def regimen(patient_id, prefix):
    """``(day, [lines])`` — the most recent visit that wrote this family."""
    from app.models import Visit, VisitMedication

    rows = (VisitMedication.query.join(Visit, VisitMedication.visit_id == Visit.id)
            .filter(VisitMedication.patient_id == patient_id)
            .order_by(Visit.visit_date.desc(), VisitMedication.id).all())
    day, lines = None, []
    for med in rows:
        if not _family(med, prefix):
            continue
        if day is None:
            day = med.visit.visit_date
        if med.visit.visit_date != day:
            break
        lines.append(med)
    return day, lines


def fall(patient_id, prefix):
    """``{"pct", "on", "then_kg", "now_kg", "now_on", "drugs": [...]}`` when
    the child weighs more now than when the regimen was written, else
    ``None``."""
    day, lines = regimen(patient_id, prefix)
    if not lines:
        return None
    w = weights(patient_id)
    before = [kg for d, kg in w if d <= day]
    if not before or not w:
        return None
    then_kg, (now_on, now_kg) = before[-1], w[-1]
    if now_kg <= then_kg:
        return None
    drugs = []
    for med in lines:
        mg = mg_per_day(med)
        drugs.append({"name": med.name, "mg_day": mg,
                      "then": round(mg / then_kg, 1) if mg else None,
                      "now": round(mg / now_kg, 1) if mg else None})
    return {"pct": round((1 - then_kg / now_kg) * 100, 1), "on": day, "then_kg": then_kg,
            "now_kg": now_kg, "now_on": now_on, "drugs": drugs}
