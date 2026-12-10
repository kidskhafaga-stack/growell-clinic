"""The newborn screen and the emergency plan — the genetics and metabolic
review (10 Dec 2026).

The owner's decisions, kept here because the code follows them line by line:

* **One newborn-screen record, two places.** In full beside the genetics
  panel, as a summary with a door beside the newborn panel. Seven states, and
  «unknown» is never merged into «not done»: *we do not know* is not *it was
  not done*.
* **Each state its own alert.** «Not done» asks for it to be done; «unknown»
  asks somebody to check, without saying it was not done; «pending» follows
  the result and does not repeat «not done»; «abnormal» is urgent; «repeat»
  asks for the new sample. «Declined» is the parents' recorded choice and
  raises nothing.
* **The emergency plan is a file and its facts** — the condition, how
  serious, the centre, who issued it and when it was last revised — and the
  program **never writes one from the diagnosis's name**. It says the plan is
  missing; the plan itself comes from the centre.
"""
from datetime import datetime

from app.extensions import db

SOURCE_NBS = ("NHS Newborn Blood Spot Screening programme; "
              "NCBI — Newborn screening follow-up")
SOURCE_PLAN = "NHS / BIMDG emergency management letters (MSUD, MCADD, GA1, IVA, PKU)"

#: The states that raise an alert, and the alert's code for each.
SCREEN_ALERTS = {
    "not_done": "newborn_screen_missing",
    "unknown": "newborn_screen_unknown",
    "pending": "newborn_screen_pending",
    "abnormal": "newborn_screen_abnormal",
    "repeat": "newborn_screen_repeat",
}

#: The genetics panel's own conditions that are metabolic — the chip writes
#: the Arabic title, so a chip pressed is recognised by it.
METABOLIC_CHIPS = ("pku", "galactosaemia", "mitochondrial", "storage_disease")
#: Inborn errors on the problem list by ICD-10: amino-acid, organic-acid and
#: fatty-acid oxidation disorders (E70–E72) and carbohydrate (E74) — the
#: families the owner's examples (MSUD, MCADD, GA1, IVA, PKU) belong to.
METABOLIC_ICD = ("E70", "E71", "E72", "E74")
NO_DIET = "لا توجد حمية"


# ------------------------------------------------------------- reading -----
def screen_of(patient_id):
    from app.models import NewbornScreen

    return NewbornScreen.query.filter_by(patient_id=patient_id).first()


def plan_of(patient_id):
    from app.models import EmergencyPlan

    return EmergencyPlan.query.filter_by(patient_id=patient_id).first()


def status_of(patient_id):
    """The screen's state, with no record read as «unknown» — nobody has
    written anything, which is exactly *we do not know*."""
    row = screen_of(patient_id)
    return (row.status if row is not None else "unknown"), row


# ------------------------------------------------------------- writing -----
def _date(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return "bad"


def save_screen(patient_id, form, user_id=None):
    """Write the child's screen. Returns an i18n error key, or ``None``."""
    from app.models import SCREEN_STATUSES, ActivityLog, NewbornScreen
    from app.utils.clock import local_today

    status = (form.get("status") or "").strip()
    if status not in SCREEN_STATUSES:
        return "metabolic.err_status"
    sample, result = _date(form.get("sample_date")), _date(form.get("result_date"))
    if "bad" in (sample, result):
        return "metabolic.err_date"
    today = local_today()
    if (sample and sample > today) or (result and result > today):
        return "metabolic.err_future"
    if sample and result and result < sample:
        return "metabolic.err_order"
    # A result that came back needs the day it came back on; «pending» is
    # the one state that has a sample and no result.
    if status in ("normal", "abnormal") and not result:
        return "metabolic.err_result_date"
    findings = (form.get("findings") or "").strip() or None
    if status == "abnormal" and not findings:
        return "metabolic.err_findings"

    row = screen_of(patient_id)
    before = row.status if row is not None else None
    if row is None:
        row = NewbornScreen(patient_id=patient_id)
        db.session.add(row)
    row.status = status
    row.sample_date = sample
    row.result_date = result
    row.lab = (form.get("lab") or "").strip()[:160] or None
    row.conditions = (form.get("conditions") or "").strip() or None
    row.findings = findings
    row.notes = (form.get("notes") or "").strip() or None
    row.updated_by = user_id
    db.session.flush()
    ActivityLog.record("newborn_screen", user_id=user_id, entity="patient",
                       entity_id=patient_id, detail=f"{before or '—'} → {status}")
    db.session.commit()
    return None


def save_plan(patient_id, form, upload=None, user_id=None):
    """Record the centre's plan, with its file when one is sent. Returns an
    i18n error key, or ``None``."""
    from app.models import PLAN_SEVERITIES, ActivityLog, EmergencyPlan, PatientAttachment
    from app.utils.clock import local_today
    from app.utils.uploads import save_document

    condition = (form.get("condition") or "").strip()[:200]
    if not condition:
        return "metabolic.err_condition"
    severity = (form.get("severity") or "").strip() or None
    if severity is not None and severity not in PLAN_SEVERITIES:
        return "metabolic.err_severity"
    issued, reviewed = _date(form.get("issued_on")), _date(form.get("reviewed_on"))
    if "bad" in (issued, reviewed):
        return "metabolic.err_date"
    today = local_today()
    if (issued and issued > today) or (reviewed and reviewed > today):
        return "metabolic.err_future"
    if issued and reviewed and reviewed < issued:
        return "metabolic.err_order"

    row = plan_of(patient_id)
    attachment_id = row.attachment_id if row is not None else None
    if upload is not None and getattr(upload, "filename", ""):
        stored = save_document(upload)
        if not stored:
            return "visits.att_bad_type"
        att = PatientAttachment(patient_id=patient_id, filename=stored,
                                original_name=upload.filename, kind="emergency_plan",
                                label=condition, uploaded_by=user_id)
        db.session.add(att)
        db.session.flush()
        attachment_id = att.id
    issued_by = (form.get("issued_by") or "").strip()[:160] or None
    # **A plan is a file or a named issuer** — a diagnosis written into the
    # form with neither is not a plan, and saving it as one would silence
    # the «no plan» alert with nothing behind it.
    if not attachment_id and not issued_by:
        return "metabolic.err_no_plan"

    created = row is None
    if created:
        row = EmergencyPlan(patient_id=patient_id, condition=condition)
        db.session.add(row)
    row.condition = condition
    row.severity = severity
    row.centre = (form.get("centre") or "").strip()[:200] or None
    row.contact = (form.get("contact") or "").strip()[:200] or None
    row.issued_by = issued_by
    row.issued_on = issued
    row.reviewed_on = reviewed
    row.attachment_id = attachment_id
    row.updated_by = user_id
    db.session.flush()
    ActivityLog.record("emergency_plan", user_id=user_id, entity="patient",
                       entity_id=patient_id,
                       detail=("new" if created else "edit") + f": {condition}")
    db.session.commit()
    return None


# ----------------------------------------------------- who needs a plan -----
def metabolic_reason(patient_id):
    """What on the file says this child has a metabolic disease, or ``None``.

    Read from what is already written — a condition chip of the genetics
    panel, an inborn error's ICD code on the problem list, a therapeutic diet
    or a metabolic crisis recorded in the panel. Nothing is guessed from a
    name typed in free text.
    """
    from app.models import PatientProblem
    from app.utils import panels
    from app.utils.panel_alerts import _latest_panel, _latest_panel_reading

    chips = {row["label_ar"]: row["code"]
             for row in (panels.panel("genetics") or {}).get("conditions") or []
             if row["code"] in METABOLIC_CHIPS}
    for p in PatientProblem.query.filter_by(patient_id=patient_id).all():
        if p.status == "resolved":
            continue
        if p.title in chips:
            return {"kind": "problem", "what": p.title}
        icd = (p.icd_code or "").upper()
        if icd and icd.startswith(METABOLIC_ICD):
            return {"kind": "problem", "what": f"{p.title or ''} ({icd})".strip()}
    diet, _ = _latest_panel_reading(patient_id, "diet_restriction")
    if diet and diet != NO_DIET:
        return {"kind": "diet", "what": diet}
    crises, _ = _latest_panel(patient_id, "metabolic_crises")
    if crises and crises >= 1:
        return {"kind": "crises", "what": "%g" % crises}
    return None


# --------------------------------------------------------------- alerts -----
def _screen_alert(state):
    def check(patient_id):
        status, row = status_of(patient_id)
        if status != state:
            return None
        out = {"screen": status, "recorded": row is not None}
        if row is not None:
            out.update(sample_date=row.sample_date, result_date=row.result_date,
                       findings=row.findings)
        return out
    check.__name__ = f"newborn_screen_{state}"
    return check


def plan_missing(patient_id):
    """A child the file says is metabolic, and no plan that stands."""
    reason = metabolic_reason(patient_id)
    if reason is None:
        return None
    row = plan_of(patient_id)
    if row is not None and row.stands:
        return None
    return {"plan_missing": True, "reason": reason}


LIVE = {code: _screen_alert(state) for state, code in SCREEN_ALERTS.items()}
LIVE["emergency_plan_missing"] = plan_missing


# -------------------------------------------------------- on the visit -----
#: The calculations a panel's catalogue entry names to show these here.
CALCS = {"newborn_screen", "newborn_screen_summary", "emergency_plan"}


def for_visit(patient_id, keys):
    """``{"full": key|None, "summary": key|None, "plan": key|None, ...}`` —
    which open panels show which card, and what they show."""
    from app.utils import panels

    out = {"full": None, "summary": None, "plan_key": None}
    for key in keys or ():
        calcs = set((panels.panel(key) or {}).get("calcs") or [])
        if "newborn_screen" in calcs and out["full"] is None:
            out["full"] = key
        if "newborn_screen_summary" in calcs and out["summary"] is None:
            out["summary"] = key
        if "emergency_plan" in calcs and out["plan_key"] is None:
            out["plan_key"] = key
    if not any(out.values()):
        return None
    status, row = status_of(patient_id)
    out["status"] = status
    out["screen"] = row
    out["plan"] = plan_of(patient_id)
    out["needs_plan"] = metabolic_reason(patient_id) if out["plan_key"] else None
    return out
