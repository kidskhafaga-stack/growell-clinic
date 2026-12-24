"""«تقرير جهاز السكر» — PARENTS_ONLINE_PLAN.md أ-١٦ (step ١).

Asked as: *«او يسحب قياسات السكر فى الفترات إلى عيبعتها»*. A child on a
sensor or a meter at home has two weeks of readings the clinic never sees;
the device's own app prints them as a report (LibreView, Dexcom Clarity,
the meter's app). The family sends that report from the child's page, and
the doctor reads it at the visit.

* **Asked by the diabetes doctor only**, from the diabetes card
  (``parents_cards.reads_config("diabetes")`` holds ``cgm``), for a child
  the card applies to, while the clinic takes files from families at all
  (``parents_uploads.on``). Nothing is asked after an update.
* **The same road as an outside result** (أ-٩): the page offers a standing
  line «🩸 تقرير جهاز السكر» with its own token, the file is sealed on the
  phone with the child's key, and the Worker carries bytes bound to a token
  it cannot turn back into anything. The line stays open — a new report
  every visit — and says «مستنية الدكتور» while one is unread.
* **Read by a person.** The assistant may copy the numbers printed on the
  report (:func:`read`), each as printed or not at all: it is not asked to
  judge, convert or work anything out. The doctor checks them against the
  paper and confirms (:func:`confirm`). Only the time in range goes into the
  panel's «القراءات داخل المدى»; the report's low events cover its whole
  period, so they are not turned into a weekly number by the program.
"""
import hashlib
import hmac
import json
import re
from datetime import datetime, timedelta

from app.extensions import db
from app.models.sugar_report import FIELDS

KIND = "cgm"
LABEL = "تقرير جهاز السكر"
LABEL_EN = "Glucose device report"
#: How long a report sent from the page is listed on the doctor's screen.
SHOW_DAYS = 120
#: The panel field the time in range goes into. The panel itself is the
#: diabetes card's (app/data/parents_cards.json), not named here: a specialty
#: is data, never code (tests/test_the_rest_of_the_specialties.py).
TIR_FIELD = "in_range_pct"
CARD = "diabetes"


def panel_key():
    from app.utils import parents_cards as pc

    return (pc.card(CARD) or {}).get("panel")

SYSTEM = (
    "You read a report exported from a child's glucose sensor or glucose "
    "meter app (for example LibreView, Dexcom Clarity, or a meter's app). "
    "Copy only numbers printed on the report, exactly as printed with their "
    "unit or percent sign. Keys: period (the dates the report covers), avg "
    "(average glucose), tir (time in range, percent), tbr (time below range, "
    "percent, all lows together or the 'low' band), tbr2 (time very low, "
    "percent), tar (time above range, percent), gmi (glucose management "
    "indicator or estimated A1c), active (percent of time the sensor was "
    "active, or readings per day for a meter), lows (number of low glucose "
    "events). Do not calculate, add up, convert units or interpret; leave a "
    "key out when the report does not print it clearly. Answer with one JSON "
    "object only, mapping each key you found to its value as a string."
)


# ------------------------------------------------------------- who is asked
def token(patient_id):
    """The standing line as the Worker sees it: sixteen hex characters,
    not the order tokens' kind, and nothing outside can turn it back."""
    from app.utils.parents_uploads import _secret

    return hmac.new(_secret(), f"pp-cgm:{patient_id}".encode(), hashlib.sha256).hexdigest()[:16]


def asked_any():
    from app.utils import parents_cards as pc
    from app.utils import parents_uploads as pu

    return KIND in pc.reads_config("diabetes") and pu.on()


def asked(patient):
    """Does this child's page offer the line?"""
    from app.utils import parents_cards as pc

    return patient is not None and asked_any() and pc._diabetes_applies(patient)


# ------------------------------------------------------------- the papers
def _query(patient_id):
    from app.models import PatientAttachment
    from app.utils.parents_uploads import SOURCE

    return (PatientAttachment.query
            .filter(PatientAttachment.patient_id == patient_id,
                    PatientAttachment.source == SOURCE,
                    PatientAttachment.investigation_id.is_(None),
                    PatientAttachment.original_name.like(LABEL + "%")))


def papers(patient_id, limit=20):
    """The reports the family sent, newest first: ``[(attachment, SugarReport|None)]``."""
    from app.models import PatientAttachment, SugarReport

    since = datetime.utcnow() - timedelta(days=SHOW_DAYS)
    rows = (_query(patient_id).filter(PatientAttachment.created_at >= since)
            .order_by(PatientAttachment.created_at.desc(), PatientAttachment.id.desc())
            .limit(limit).all())
    done = {r.attachment_id: r for r in SugarReport.query.filter(
        SugarReport.attachment_id.in_([a.id for a in rows] or [0]))}
    return [(a, done.get(a.id)) for a in rows]


def waiting(patient_id):
    """How many reports are here and nobody has read."""
    return sum(1 for _, done in papers(patient_id) if done is None)


def page_row(patient):
    """The standing line on the child's page, or ``None``."""
    if not asked(patient):
        return None
    # No date on the line: on an order's line the date is the order's, and
    # a standing line has none.
    return {
        "o": token(patient.id), "kind": KIND, "name": LABEL, "name_en": LABEL_EN,
        "by": "", "by_en": "", "place": "", "on": "",
        "note": "صدّروا تقرير آخر ١٤ يوم من تطبيق الجهاز (PDF أو صورة) وارفعوه هنا قبل الميعاد.",
        "note_en": "Export the last 14 days' report from the device's app (PDF or a picture) and upload it here before the visit.",
        "state": "sent" if waiting(patient.id) else "open",
        "open": True,
    }


def label_for(n, of):
    return LABEL + (f" ({n}/{of})" if of > 1 else "")


# ------------------------------------------------------------- reading it
def clean_values(raw):
    """``{field: text}`` for the known fields only, each short, trimmed."""
    out = {}
    for key in FIELDS:
        value = raw.get(key) if isinstance(raw, dict) else None
        if value is None:
            continue
        text = re.sub(r"\s+", " ", str(value)).strip()[:40]
        if text:
            out[key] = text
    return out


def parse_reply(text):
    """The assistant's JSON, kept to the known fields; ``{}`` otherwise."""
    if not text:
        return {}
    match = re.search(r"\{.*\}", str(text), re.S)
    if not match:
        return {}
    try:
        raw = json.loads(match.group(0))
    except ValueError:
        return {}
    return clean_values(raw)


def read(patient, attachment, config=None):
    """Ask the assistant for the numbers printed on the report. Returns
    proposals; nothing is saved. Raises ``lab_read.ReadError``."""
    from app.utils import ai
    from app.utils.lab_read import ReadError, _patient_paper_part

    cfg = config or ai.get_config()
    part = _patient_paper_part(patient, attachment, cfg)
    result = ai.chat([{"role": "user", "content": [
        part, {"type": "text", "text": "Copy the numbers printed on this report."}]}],
        system=SYSTEM, config=cfg, feature="sugar_report")
    if not result.get("ok"):
        raise ReadError("ai:" + str(result.get("error") or "unknown"))
    found = parse_reply(result.get("text"))
    if not found:
        raise ReadError("nothing_found_report")
    return found


def percent(text):
    """The number in «62 %» or «62%», when it is one between 0 and 100."""
    match = re.fullmatch(r"\s*(\d{1,3}(?:[.,]\d+)?)\s*%?\s*", str(text or ""))
    if not match:
        return None
    value = float(match.group(1).replace(",", "."))
    return value if 0 <= value <= 100 else None


class ConfirmError(ValueError):
    """``sugar_report.err_<key>``."""


def confirm(visit, attachment, values, user, from_ai=()):
    """The doctor read the report: keep the numbers, and put the time in
    range into this visit's panel. Returns the ``SugarReport``."""
    from app.models import ActivityLog, Measurement, SugarReport
    from app.utils import notifications

    if attachment is None or visit is None or attachment.patient_id != visit.patient_id:
        raise ConfirmError("no_paper")
    if SugarReport.query.filter_by(attachment_id=attachment.id).first() is not None:
        raise ConfirmError("already")
    values = clean_values(values)
    tir = None
    if values.get("tir"):
        tir = percent(values["tir"])
        if tir is None:
            raise ConfirmError("bad_tir")
    row = SugarReport(attachment_id=attachment.id, patient_id=visit.patient_id, visit_id=visit.id,
                      values=values, from_ai=[k for k in from_ai if k in values],
                      read_by=user.id)
    db.session.add(row)
    if tir is not None:
        existing = Measurement.query.filter_by(visit_id=visit.id, code=TIR_FIELD).first()
        if existing is None:
            existing = Measurement(patient_id=visit.patient_id, visit_id=visit.id,
                                   code=TIR_FIELD, panel=panel_key())
            db.session.add(existing)
        existing.value_num, existing.value_text, existing.unit = tir, None, "%"
        existing.recorded_by = user.id
        existing.recorded_at = datetime.utcnow()
    ActivityLog.record("sugar_report_read", user_id=user.id, entity="patient_attachment",
                       entity_id=attachment.id,
                       detail=f"visit {visit.id}: " + ", ".join(f"{k}={v}" for k, v in values.items())[:400])
    db.session.flush()
    notifications.invalidate()
    # The page stops saying «مستنية الدكتور» the next time it is opened.
    from types import SimpleNamespace
    from app.utils.parents_requests import republish
    republish(SimpleNamespace(patient=visit.patient))
    return row


def history(patient_id, limit=8):
    """The reports already read, newest first — for reading across them."""
    from app.models import SugarReport

    return (SugarReport.query.filter_by(patient_id=patient_id)
            .order_by(SugarReport.read_at.desc(), SugarReport.id.desc()).limit(limit).all())
