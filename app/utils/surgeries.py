"""The child's operations and the post-operative day worked out from them —
the surgery review, 10 Dec 2026 (SPECIALTY_REVIEW_PLAN «جراحة الأطفال»).

The owner: «Operation Date, Operation Name, Operation Type, Hospital /
Surgeon, Postoperative Day (يُحسب تلقائياً) … POD = CurrentDate −
OperationDate … العملية يوم 1 ديسمبر، والزيارة يوم 5 ديسمبر = POD 4 …
يظهر في كل زيارة تلقائياً … ونسمح بتسجيل أكثر من عملية للطفل».

* The day of the operation is POD 0 — the surgeons' count, not the fever's.
* The panel's «اليوم بعد العملية» box is filled on save from the latest
  operation on or before the visit's date. With none, a figure the doctor
  typed stays as typed — the same rule as the fever days.
* A case done in this hospital's own theatre (``Operation``, status
  ``done``) is read beside the clinic's list, never copied into it.
"""
from datetime import date

from app.extensions import db

FIELD = "post_op_day"
PANEL = "surgery"


class SurgeryError(ValueError):
    """A form that cannot be saved; the message is an i18n key's tail."""


def pod(op_date, on):
    """The post-operative day on ``on``, or ``None`` before the operation."""
    if op_date is None or on is None or on < op_date:
        return None
    return (on - op_date).days


def _parse_date(text):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise SurgeryError("bad_date") from exc


def _theatre_rows(patient_id):
    """Cases done in this hospital's own theatre, as plain dicts — only
    where the theatres module is on (a hospital part, CLAUDE.md)."""
    from app.models import Operation
    from app.utils.facility import module_enabled

    if not module_enabled("theatres"):
        return []
    out = []
    for op in (Operation.query.filter_by(patient_id=patient_id, status="done")
               .order_by(Operation.on_date.desc()).all()):
        surgeon = getattr(op, "surgeon", None)
        out.append({
            "id": None, "theatre_id": op.id, "op_date": op.on_date,
            # ``case_type`` is the theatre's price category (private /
            # hospital / emergency), not the kind of operation.
            "name": op.procedure, "op_type": "",
            "hospital": "", "surgeon": getattr(surgeon, "full_name", "") or "",
            "notes": "", "from_theatre": True,
        })
    return out


def operations(patient_id, on=None):
    """Every operation of this child, newest first, each with its POD on
    ``on`` (today when not given)."""
    from app.models import PatientSurgery
    from app.utils.clock import local_today

    on = on or local_today()
    rows = [{
        "id": s.id, "theatre_id": None, "op_date": s.op_date, "name": s.name,
        "op_type": s.op_type or "", "hospital": s.hospital or "",
        "surgeon": s.surgeon or "", "notes": s.notes or "",
        "from_theatre": False,
    } for s in PatientSurgery.query.filter_by(patient_id=patient_id).all()]
    rows += _theatre_rows(patient_id)
    rows.sort(key=lambda r: (r["op_date"], r["id"] or 0), reverse=True)
    for r in rows:
        r["pod"] = pod(r["op_date"], on)
    return rows


def latest_on(patient_id, on):
    """The newest operation on or before ``on``, or ``None``."""
    for r in operations(patient_id, on):
        if r["pod"] is not None:
            return r
    return None


def save(patient, form, user, surgery=None):
    """Add (or edit) one operation from a form. Returns the row."""
    from app.models import ActivityLog, PatientSurgery
    from app.utils.clock import local_today

    name = (form.get("name") or "").strip()
    if not name:
        raise SurgeryError("no_name")
    op_date = _parse_date(form.get("op_date"))
    if op_date is None:
        raise SurgeryError("no_date")
    if op_date > local_today():
        # A planned operation is the panel's own «العملية المخطط لها».
        raise SurgeryError("future")
    before = None
    if surgery is None:
        surgery = PatientSurgery(patient_id=patient.id, created_by=user.id)
        db.session.add(surgery)
    else:
        before = f"{surgery.op_date} {surgery.name}"
    surgery.op_date = op_date
    surgery.name = name[:200]
    surgery.op_type = (form.get("op_type") or "").strip()[:80] or None
    surgery.hospital = (form.get("hospital") or "").strip()[:160] or None
    surgery.surgeon = (form.get("surgeon") or "").strip()[:120] or None
    surgery.notes = (form.get("notes") or "").strip() or None
    db.session.flush()
    after = f"{surgery.op_date} {surgery.name}"
    ActivityLog.record("patient.surgery", user_id=user.id, entity="patient",
                       entity_id=patient.id,
                       detail=(f"{before} → {after}" if before else f"new: {after}"))
    return surgery


def remove(surgery, user):
    from app.models import ActivityLog

    ActivityLog.record("patient.surgery", user_id=user.id, entity="patient",
                       entity_id=surgery.patient_id,
                       detail=f"deleted: {surgery.op_date} {surgery.name}")
    db.session.delete(surgery)


def _num(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def fill_visit(visit, keys, user_id=None, typed=None):
    """After the panel is saved: «اليوم بعد العملية» from the latest operation
    on or before this visit's date. Returns the value written, or ``None``.

    **A number the doctor typed stays** (code review, 10 Dec 2026):
    ``typed`` is what the box posted. A figure different from the worked-out
    day is the doctor's — an operation done elsewhere and not recorded yet —
    and is not overwritten. An empty box, or the same figure, gets the
    worked-out day. (The box is not carried between visits, so what it posts
    is this visit's own figure.)"""
    from app.models import Measurement

    if PANEL not in (keys or ()):
        return None
    latest = latest_on(visit.patient_id, visit.visit_date)
    if latest is None:
        return None
    mine = _num(typed)
    if mine is not None and mine != latest["pod"]:
        return None
    row = Measurement.query.filter_by(visit_id=visit.id, code=FIELD).first()
    if row is None:
        row = Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                          code=FIELD, panel=PANEL)
        db.session.add(row)
    row.value_num, row.value_text, row.recorded_by = latest["pod"], None, user_id
    return latest["pod"]


def for_visit(patient_id, keys, on):
    """What the visit's surgery panel shows, or ``None`` off that panel."""
    if PANEL not in (keys or ()):
        return None
    rows = operations(patient_id, on)
    return {"rows": rows, "latest": next((r for r in rows if r["pod"] is not None), None)}
