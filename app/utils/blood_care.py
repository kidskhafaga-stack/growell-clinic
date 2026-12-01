"""Three things the blood specialty asked of its panel — the review of
1 Dec 2026 (SPECIALTY_REVIEW_PLAN, «أمراض الدم»):

* **when the next transfusion is due** — the newest transfusion on file
  (the date the doctor wrote on the panel, or one the hospital recorded in
  its transfusion log, whichever is later) plus the interval the doctor wrote;
* **the chelator per kilogram** — the iron-chelating agents (ATC V03AC) of
  the latest visit that wrote one, in mg/kg/day on the newest weight; the
  number only;
* **a medicine on the clinic's own G6PD list written for a child with G6PD
  deficiency on file.** The list is the clinic's — nothing is shipped —
  the way the high-alert list is the hospital's: a list bundled with the
  software would be someone else's judgement in this clinic's name.

None of these decides anything; each says what the record holds.
"""
import json
from datetime import timedelta

from app.extensions import db

#: The clinic's list of active ingredients to avoid in G6PD deficiency.
G6PD_SETTING = "g6pd_avoid_generics"

#: How G6PD deficiency is written on a child's file: the chip «أنيميا الفول
#: (نقص G6PD)» (utils/patient_chips), any problem naming it, or ICD-10 D55.0.
G6PD_WORDS = ("g6pd",)
G6PD_ICD = "D55.0"


# ------------------------------------------------------- the transfusion ----
def last_transfusion(patient_id):
    """The newest transfusion day on file, or ``None``: the panel's «تاريخ
    آخر نقل» from any visit, or the hospital's transfusion log."""
    from app.models import Transfusion
    from app.utils import panel_alerts
    from app.utils.clock import local_date

    days = []
    written = panel_alerts._panel_date(patient_id, "last_transfusion_date")
    if written:
        days.append(written)
    row = (Transfusion.query.filter(Transfusion.patient_id == patient_id,
                                    Transfusion.started_at.isnot(None))
           .order_by(Transfusion.started_at.desc()).first())
    if row is not None:
        days.append(local_date(row.started_at))
    return max(days) if days else None


def transfusion_due(patient_id):
    """``{"date", "days", "last", "interval"}`` when the next transfusion's
    day has gone by with none recorded since, else ``None``."""
    from app.utils import panel_alerts
    from app.utils.clock import local_today

    last = last_transfusion(patient_id)
    interval, _ = panel_alerts._latest_panel(patient_id, "tx_interval")
    if last is None or not interval or interval <= 0:
        return None
    due = last + timedelta(days=int(interval))
    today = local_today()
    if due >= today:
        return None
    return {"date": due, "days": (today - due).days, "last": last, "interval": int(interval)}


# ------------------------------------------------------- the chelator -------
def per_kg(patient_id, prefix):
    """``[{"name", "mg_day", "per_kg", "kg"}]`` for the latest regimen of
    this ATC family on the newest weight — the lines that can be read."""
    from app.utils import dose_per_kg

    _day, lines = dose_per_kg.regimen(patient_id, prefix)
    weights = dose_per_kg.weights(patient_id)
    if not lines or not weights:
        return []
    kg = weights[-1][1]
    out = []
    for med in lines:
        mg = dose_per_kg.mg_per_day(med)
        out.append({"name": med.name, "mg_day": mg, "kg": kg,
                    "per_kg": round(mg / kg, 1) if mg else None})
    return out


# ------------------------------------------------------------ G6PD ----------
def avoid_ids():
    from app.models import Setting

    try:
        ids = json.loads(Setting.get(G6PD_SETTING) or "[]")
    except (TypeError, ValueError):
        ids = []
    return [int(i) for i in ids if str(i).isdigit()]


def set_avoid_ids(ids):
    from app.models import Setting

    Setting.set(G6PD_SETTING, json.dumps(sorted({int(i) for i in ids})))


def has_g6pd(patient_id):
    """Whether the file records G6PD deficiency."""
    from app.models import Patient, PatientProblem

    child = db.session.get(Patient, patient_id)
    text = (getattr(child, "chronic_diseases", None) or "").lower()
    if any(w in text for w in G6PD_WORDS):
        return True
    for p in PatientProblem.query.filter_by(patient_id=patient_id).all():
        if p.status == "resolved":
            continue
        words = f"{p.title or ''} {p.title_en or ''}".lower()
        if any(w in words for w in G6PD_WORDS) or (p.icd_code or "").upper().startswith(G6PD_ICD):
            return True
    return False


def _generic_ids(med):
    drug = med.drug
    ids = {med.generic_id}
    if drug is not None:
        ids.add(drug.generic_id)
        ids.update(g.id for g in (drug.ingredients or []))
    return {i for i in ids if i}


def g6pd_lines(patient_id):
    """``{"on", "drugs"}`` when the child has G6PD deficiency on file and the
    latest visit that prescribed anything wrote a medicine on the clinic's
    list; else ``None``."""
    from app.models import Visit, VisitMedication

    avoid = set(avoid_ids())
    if not avoid or not has_g6pd(patient_id):
        return None
    latest = (db.session.query(Visit.visit_date)
              .join(VisitMedication, VisitMedication.visit_id == Visit.id)
              .filter(VisitMedication.patient_id == patient_id)
              .order_by(Visit.visit_date.desc()).first())
    if latest is None:
        return None
    rows = (VisitMedication.query.join(Visit, VisitMedication.visit_id == Visit.id)
            .filter(VisitMedication.patient_id == patient_id, Visit.visit_date == latest[0]).all())
    hit = [m.name for m in rows if _generic_ids(m) & avoid]
    return {"date": latest[0], "drugs": hit} if hit else None
