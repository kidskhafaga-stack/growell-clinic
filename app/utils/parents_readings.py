"""«قراءات من الأهل» — measurements a family sends from its page outside
(PARENTS_ONLINE_PLAN.md أ-١١, §3-ح-٢).

* The clinic chooses whether the page asks for anything, and which of
  weight, height and head circumference. Nothing is asked until somebody
  switches it on: a clinic that updates sees no new box on its families'
  pages. It needs the growth module (``utils/facility.py``).
* The family's reading reaches the Worker as numbers, a day and, on a family
  page, an opaque token for the child. :func:`pull` collects them on the same
  heartbeat as the requests.
* A reading is never the child's file by itself. A nurse or a doctor
  confirms it («اعتمد»), and only then it becomes a growth record marked
  ``home``; or turns it down with a reason. The page shows the family which
  of theirs are still waiting.
* The program flags a reading only by the published rule for a value that
  cannot be right (the «biologically implausible» z-score limits, see
  :data:`IMPLAUSIBLE`). It
  sets no limit of its own for «too big a change»; it puts the last clinic
  measurement beside the reading, and the person confirming judges.
"""
import json
from datetime import date, datetime, timedelta

from app.extensions import db

KINDS = ("w", "h", "hc")
#: The growth record's column for each kind.
FIELD = {"w": "weight_kg", "h": "height_cm", "hc": "head_circ_cm"}
#: The chart indicator each kind is scored on.
INDICATOR = {"w": "wfa", "h": "hfa", "hc": "hcfa"}
#: What the page will take at all — a typing slip, not a clinical judgement.
#: The Worker refuses the same ranges (``outside/parents/worker.js``).
RANGE = {"w": (0.3, 200.0), "h": (25.0, 220.0), "hc": (18.0, 70.0)}
LABELS = {
    "w": ("الوزن", "Weight", "كجم", "kg"),
    "h": ("الطول", "Height", "سم", "cm"),
    "hc": ("محيط الرأس", "Head circumference", "سم", "cm"),
}
#: The «biologically implausible value» limits, (low, high) z-scores, that
#: WHO Anthro uses to set a record aside: weight-for-age below −6 or above
#: +5, length/height-for-age beyond ±6 (WHO 2006 standards). WHO Anthro
#: flags no head circumference; ±5 is the limit in CDC's SAS program for the
#: WHO growth charts (cdc.gov/growth-chart-training, «SAS Program for WHO
#: Growth Charts»). A flag says «look again», never «wrong».
IMPLAUSIBLE = {"wfa": (-6.0, 5.0), "hfa": (-6.0, 6.0), "hcfa": (-5.0, 5.0)}
#: How far back a family may date a reading.
MAX_AGE_DAYS = 60
KEY = "parents_readings"
TICK_KEY = "parents_readings_tick"
#: How long a confirmed or turned-down reading still shows on the page.
SHOW_DAYS = 30


# ------------------------------------------------------------- settings
def config():
    """``{"on", "kinds"}`` — off until the clinic turns it on; weight only
    by default once it does."""
    from app.models import Setting

    try:
        raw = json.loads(Setting.get(KEY) or "{}")
    except (TypeError, ValueError):
        raw = {}
    kinds = [k for k in KINDS if k in (raw.get("kinds") or [])] or ["w"]
    return {"on": bool(raw.get("on")), "kinds": kinds}


def save_config(on, kinds):
    from app.models import Setting

    kinds = [k for k in KINDS if k in (kinds or [])] or ["w"]
    value = {"on": bool(on), "kinds": kinds}
    Setting.set(KEY, json.dumps(value, sort_keys=True))
    return value


def module_on():
    from app.utils.facility import module_enabled

    return module_enabled("growth")


def offered():
    """The kinds the page asks for right now, in order — ``[]`` when off."""
    cfg = config()
    if not cfg["on"] or not module_on():
        return []
    return list(cfg["kinds"])


def labels(lang="ar"):
    i = 0 if lang == "ar" else 1
    return {k: LABELS[k][i] for k in KINDS}


def unit(kind, lang="ar"):
    return LABELS[kind][2 if lang == "ar" else 3]


def for_page(patient):
    """What the page shows the family: the kinds asked for, with their labels
    and units, and the readings they sent lately with where each stands."""
    from app.models import ParentReading

    kinds = offered()
    since = datetime.utcnow() - timedelta(days=SHOW_DAYS)
    rows = (ParentReading.query.filter(ParentReading.patient_id == patient.id,
                                       db.or_(ParentReading.status == "new",
                                              ParentReading.done_at >= since))
            .order_by(ParentReading.measured_on.desc(), ParentReading.id.desc()).limit(10).all())
    mine = []
    for r in rows:
        vals = [[k, getattr(r, FIELD[k])] for k in KINDS if getattr(r, FIELD[k]) is not None]
        mine.append({"d": r.measured_on.isoformat(), "v": vals, "state": r.status})
    return {"kinds": [{"t": k, "label": LABELS[k][0], "label_en": LABELS[k][1],
                       "unit": LABELS[k][2], "unit_en": LABELS[k][3],
                       "min": RANGE[k][0], "max": RANGE[k][1]} for k in kinds],
            "mine": mine}


# ------------------------------------------------------------- checking
def clean_value(kind, raw):
    """A number inside :data:`RANGE`, to one decimal place for lengths and
    two for weight; ``None`` for anything else."""
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    if v != v or not (RANGE[kind][0] <= v <= RANGE[kind][1]):
        return None
    return round(v, 2 if kind == "w" else 1)


def clean_day(raw, patient, today=None):
    from app.utils.clock import local_today

    today = today or local_today()
    try:
        d = date.fromisoformat(str(raw or ""))
    except ValueError:
        return None
    # A day ahead is the phone's clock in another zone, not the future.
    if d > today + timedelta(days=1) or d < today - timedelta(days=MAX_AGE_DAYS):
        return None
    dob = getattr(patient, "date_of_birth", None)
    if dob and d < dob:
        return None
    return min(d, today)


def z_for(patient, kind, on_date, value):
    """The reading's z-score on the child's own reference, or ``None``."""
    from app.utils import rcpch
    from app.utils.growth import age_for, compute_point, reference_for

    ref = reference_for(patient)
    ind = INDICATOR[kind]
    age = age_for(patient, on_date)
    months = age["months"]
    if months is None or value is None:
        return None
    try:
        if rcpch.is_rcpch(ref):
            pt = rcpch.compute_point(ref, ind, patient.gender, months, value)
        else:
            pt = compute_point(ref, ind, patient.gender, patient.date_of_birth,
                               on_date, value, age_months=months)
    except Exception:  # noqa: BLE001 — a reference that has no row for this age
        return None
    return pt["z"] if pt else None


def flags(reading):
    """The kinds whose value WHO's limits call implausible."""
    out = []
    for k in KINDS:
        v = getattr(reading, FIELD[k])
        if v is None:
            continue
        z = z_for(reading.patient, k, reading.measured_on, v)
        lo, hi = IMPLAUSIBLE[INDICATOR[k]]
        if z is not None and (z < lo or z > hi):
            out.append(k)
    return out


def last_clinic(reading):
    """The last measurement the clinic took of each kind before or on the
    reading's day — ``{kind: (value, date)}`` — for the person confirming."""
    from app.models import GrowthRecord

    out = {}
    for k in KINDS:
        if getattr(reading, FIELD[k]) is None:
            continue
        col = getattr(GrowthRecord, FIELD[k])
        row = (GrowthRecord.query.filter(GrowthRecord.patient_id == reading.patient_id,
                                         GrowthRecord.source != "home", col.isnot(None))
               .order_by(GrowthRecord.record_date.desc(), GrowthRecord.id.desc()).first())
        if row is not None:
            out[k] = (getattr(row, FIELD[k]), row.record_date)
    return out


# ------------------------------------------------------------- pulling
def pull():
    """Collect the families' readings from the Worker and keep them.
    Returns ``{"new": n, "dropped": n}``. Raises
    ``parents_outside.OutsideError`` when the Worker does not answer."""
    from app.models import Family, ParentPage, ParentReading
    from app.utils import notifications
    from app.utils import parents_outside as po
    from app.utils.parents_requests import kid_token

    status, data = po._call("GET", "/api/reads")
    if status == 401:
        raise po.OutsideError("key_mismatch")
    if status != 200:
        raise po.OutsideError(f"pull_refused ({status})")
    taken, new, dropped, kids = [], 0, 0, {}
    asked = set(offered())
    for r in data.get("reads") or []:
        key = str(r.get("key") or "")
        if not key.startswith("hm:"):
            continue
        taken.append(key)
        page = ParentPage.query.filter_by(kind=r.get("kind"), page_id=r.get("id")).first()
        if page is None or ParentReading.query.filter_by(remote_key=key).first():
            dropped += 1
            continue
        patient, family_id = None, None
        if page.kind == "p":
            patient = page.patient
            family_id = getattr(patient, "family_id", None)
        elif page.kind == "f" and page.family_id:
            family = db.session.get(Family, page.family_id)
            family_id = page.family_id
            patient = next((k for k in (family.patients if family else [])
                            if kid_token(k.id) == r.get("k")), None)
        day = clean_day(r.get("d"), patient) if patient is not None else None
        vals = {k: clean_value(k, r.get(k)) for k in KINDS if k in asked}
        if patient is None or day is None or not any(v is not None for v in vals.values()):
            dropped += 1
            continue
        try:
            sent = datetime.utcfromtimestamp(int(r.get("at")))
        except (TypeError, ValueError, OverflowError):
            sent = datetime.utcnow()
        db.session.add(ParentReading(
            patient_id=patient.id, family_id=family_id, measured_on=day,
            weight_kg=vals.get("w"), height_cm=vals.get("h"), head_circ_cm=vals.get("hc"),
            page_kind=page.kind, page_id=page.page_id, remote_key=key, sent_at=sent))
        kids[patient.id] = patient
        new += 1
    db.session.commit()
    if taken:
        po._call("DELETE", "/api/reads", {"keys": taken})
    if new:
        notifications.invalidate()
    # The page says «مستني تأكيد العيادة» the next time it is opened, not
    # only on the phone that sent it.
    from types import SimpleNamespace
    from app.utils.parents_requests import republish
    for patient in kids.values():
        republish(SimpleNamespace(patient=patient))
    return {"new": new, "dropped": dropped}


def maybe_pull(min_gap_minutes=5):
    """The heartbeat: at most every five minutes, one process at a time,
    and never an error on the screen that happened to call it."""
    from app.models import Setting
    from app.utils import parents_outside as po

    if not po.configured() or not offered():
        return None
    try:
        now = datetime.utcnow()
        last = Setting._read(TICK_KEY)
        if last:
            try:
                if now - datetime.fromisoformat(last) < timedelta(minutes=min_gap_minutes):
                    return None
            except ValueError:
                pass
        if not Setting.swap(TICK_KEY, last, now.isoformat()):
            db.session.rollback()
            return None
        db.session.commit()
        return pull()
    except Exception:  # noqa: BLE001 — a heartbeat never breaks a screen
        db.session.rollback()
        return None


def waiting_count():
    from app.models import ParentReading

    return ParentReading.query.filter_by(status="new").count()


def waiting_for(patient_id):
    from app.models import ParentReading

    return ParentReading.query.filter_by(patient_id=patient_id, status="new").count()


# ------------------------------------------------------------- deciding
class ReadingError(ValueError):
    """Why a reading could not be decided (an i18n key's last part)."""


def accept(reading, user):
    """«اعتمد»: the reading becomes the child's growth record, marked as
    measured at home, and the family's page says so."""
    from app.models import ActivityLog, GrowthRecord

    if reading.status != "new":
        raise ReadingError("not_open")
    if not module_on():
        raise ReadingError("no_growth")
    w, h, hc = reading.weight_kg, reading.height_cm, reading.head_circ_cm
    bmi = None
    if w and h:
        m = h / 100.0
        bmi = round(w / (m * m), 1) if m > 0 else None
    rec = GrowthRecord(patient_id=reading.patient_id, record_date=reading.measured_on,
                       source="home", weight_kg=w, height_cm=h, head_circ_cm=hc, bmi=bmi)
    db.session.add(rec)
    db.session.flush()
    reading.growth_record_id = rec.id
    reading.status, reading.done_at = "accepted", datetime.utcnow()
    reading.done_by = getattr(user, "id", None)
    ActivityLog.record("parents_reading.accept", user_id=getattr(user, "id", None),
                       entity="patient", entity_id=reading.patient_id,
                       detail=f"reading:{reading.id} growth:{rec.id}")
    db.session.commit()
    _republish(reading)
    return rec


def reject(reading, user, reason=""):
    from app.models import ActivityLog

    if reading.status != "new":
        raise ReadingError("not_open")
    reading.status, reading.done_at = "rejected", datetime.utcnow()
    reading.done_by = getattr(user, "id", None)
    reading.reject_reason = (reason or "").strip()[:160] or None
    ActivityLog.record("parents_reading.reject", user_id=getattr(user, "id", None),
                       entity="patient", entity_id=reading.patient_id,
                       detail=f"reading:{reading.id}")
    db.session.commit()
    _republish(reading)


def _republish(reading):
    """The page says «اتأكد ✅» or «ماتأكدش» — same best effort as a request."""
    from app.utils.parents_requests import republish

    republish(reading)
