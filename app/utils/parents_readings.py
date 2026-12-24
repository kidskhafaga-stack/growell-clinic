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
from datetime import date, datetime, time, timedelta

from app.extensions import db

KINDS = ("w", "h", "hc")
#: The heart child's home check (أ-١٢, ``utils/parents_cards``): the signs
#: (``sx``) and the saturation (``sp``). Asked per child, not per clinic.
HEART = ("sx", "sp")
#: The diabetic child's typed readings (أ-١٦, ``utils/parents_cards``): the
#: meter's number by the time of day — fasting, before lunch, before dinner,
#: bedtime, at night. Asked per child, like the heart check.
SUGAR = ("gf", "gl", "gd", "gb", "gn")
SUGAR_LABELS = {
    "gf": ("صايم", "Fasting"),
    "gl": ("قبل الغدا", "Before lunch"),
    "gd": ("قبل العشا", "Before dinner"),
    "gb": ("قبل النوم", "Bedtime"),
    "gn": ("بالليل", "At night"),
}
#: What the page takes in mg/dL — a typing slip, not a clinical judgement
#: (the Worker refuses the same).
SUGAR_RANGE = (20, 600)
#: The seizure diary (أ-١٧): that day's count, the longest seizure in
#: minutes, and the rescue medicine given (a tick, sent as 1). No seizure
#: type: classing a seizure is the doctor's work.
SEIZURE = ("zc", "zm", "zr")
SEIZURE_LABELS = {
    "zc": ("عدد النوبات", "Seizures", "مرة", "times"),
    "zm": ("أطول نوبة", "Longest seizure", "دقيقة", "min"),
    "zr": ("اتدّى دوا الإنقاذ", "Rescue medicine given", "", ""),
}
#: What the page takes — a typing slip, not a clinical judgement (the Worker
#: refuses the same).
SEIZURE_RANGE = {"zc": (1, 30), "zm": (0.1, 120), "zr": (1, 1)}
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


def wants(patient):
    """Every reading this child's page asks for: the clinic's growth kinds,
    then the heart check when it applies to the child."""
    from app.utils import parents_cards

    return (offered() + parents_cards.heart_reads(patient) + parents_cards.sugar_reads(patient)
            + parents_cards.seizure_reads(patient))


def any_on():
    from app.utils import parents_cards

    return (bool(offered()) or parents_cards.reads_any() or parents_cards.sugar_reads_any()
            or parents_cards.seizure_reads_any())


def symptom_labels(codes, lang="ar"):
    from app.utils import parents_cards

    names = {s["code"]: s["ar" if lang == "ar" else "en"] for s in parents_cards.symptoms()}
    return [names.get(c, c) for c in codes]


def clean_glucose(kind, raw):
    """A whole mg/dL inside :data:`SUGAR_RANGE`; ``None`` for anything else."""
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    lo, hi = SUGAR_RANGE
    return int(round(v)) if v == v and lo <= v <= hi else None


def glucose_of(reading):
    """``[(kind, mg/dL)]`` in :data:`SUGAR`'s order — what the family typed."""
    got = {}
    for part in (getattr(reading, "glucose", None) or "").split(","):
        k, _, v = part.partition(":")
        if k in SUGAR and v.isdigit():
            got[k] = int(v)
    return [(k, got[k]) for k in SUGAR if k in got]


def clean_seizure(kind, raw):
    """A count, minutes to one place, or the tick — inside :data:`SEIZURE_RANGE`."""
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    lo, hi = SEIZURE_RANGE[kind]
    if v != v or not (lo <= v <= hi):
        return None
    return round(v, 1) if kind == "zm" else int(round(v))


def seizure_of(reading):
    """``[(kind, value)]`` in :data:`SEIZURE`'s order — what the family wrote."""
    got = {}
    for part in (getattr(reading, "seizures", None) or "").split(","):
        k, _, v = part.partition(":")
        if k in SEIZURE:
            try:
                got[k] = float(v) if k == "zm" else int(v)
            except ValueError:
                continue
    return [(k, got[k]) for k in SEIZURE if k in got]


def seizure_label(kind, lang="ar"):
    return SEIZURE_LABELS.get(kind, (kind, kind))[0 if lang == "ar" else 1]


def sugar_label(kind, lang="ar"):
    return SUGAR_LABELS.get(kind, (kind, kind))[0 if lang == "ar" else 1]


def codes_of(reading):
    return [c for c in (reading.symptoms or "").split(",") if c]


def labels(lang="ar"):
    i = 0 if lang == "ar" else 1
    return {k: LABELS[k][i] for k in KINDS}


def unit(kind, lang="ar"):
    return LABELS[kind][2 if lang == "ar" else 3]


def for_page(patient):
    """What the page shows the family: the kinds asked for, with their labels
    and units, and the readings they sent lately with where each stands."""
    from app.models import ParentReading

    from app.utils import parents_cards

    kinds = wants(patient)
    since = datetime.utcnow() - timedelta(days=SHOW_DAYS)
    rows = (ParentReading.query.filter(ParentReading.patient_id == patient.id,
                                       db.or_(ParentReading.status == "new",
                                              ParentReading.done_at >= since))
            .order_by(ParentReading.measured_on.desc(), ParentReading.id.desc()).limit(10).all())
    mine = []
    for r in rows:
        vals = [[k, getattr(r, FIELD[k])] for k in KINDS if getattr(r, FIELD[k]) is not None]
        if r.spo2 is not None:
            vals.append(["sp", r.spo2])
        vals += [[k, v] for k, v in glucose_of(r)]
        vals += [[k, v] for k, v in seizure_of(r)]
        row = {"d": r.measured_on.isoformat(), "v": vals, "state": r.status}
        if codes_of(r):
            row["sx"], row["sx_en"] = symptom_labels(codes_of(r)), symptom_labels(codes_of(r), "en")
        mine.append(row)
    out = []
    for k in kinds:
        if k in KINDS:
            out.append({"t": k, "label": LABELS[k][0], "label_en": LABELS[k][1],
                        "unit": LABELS[k][2], "unit_en": LABELS[k][3],
                        "min": RANGE[k][0], "max": RANGE[k][1]})
        elif k == "sp":
            lo, hi = parents_cards.SPO2_RANGE
            out.append({"t": "sp", "label": "التشبّع (الأكسجين)", "label_en": "Oxygen saturation",
                        "unit": "%", "unit_en": "%", "min": lo, "max": hi})
        elif k in SUGAR:
            lo, hi = SUGAR_RANGE
            out.append({"t": k, "label": "السكر " + SUGAR_LABELS[k][0],
                        "label_en": "Glucose, " + SUGAR_LABELS[k][1].lower(),
                        "unit": "mg/dL", "unit_en": "mg/dL", "min": lo, "max": hi})
        elif k in SEIZURE:
            ar, en, u_ar, u_en = SEIZURE_LABELS[k]
            lo, hi = SEIZURE_RANGE[k]
            row = {"t": k, "label": ar, "label_en": en, "unit": u_ar, "unit_en": u_en, "min": lo, "max": hi}
            if k == "zr":
                row["tick"] = True
            out.append(row)
        elif k == "sx":
            out.append({"t": "sx", "label": "علامات لاحظتوها", "label_en": "Signs you noticed",
                        "items": [{"c": x["code"], "label": x["ar"], "label_en": x["en"]}
                                  for x in parents_cards.symptoms()]})
    body = {"kinds": out, "mine": mine}
    # The doctor's approved «call straight away» lines are on the page: the
    # box points to them when a sign is ticked (nothing else is said).
    if "sx" in kinds and parents_cards.approved("cardiology") is not None:
        body["warn"] = 1
    return body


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


def clean_spo2(raw):
    from app.utils import parents_cards

    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    lo, hi = parents_cards.SPO2_RANGE
    return int(round(v)) if v == v and lo <= v <= hi else None


def clean_symptoms(raw):
    """The ticked signs that are on the card's list, in its order."""
    from app.utils import parents_cards

    got = set(raw) if isinstance(raw, (list, tuple)) else set()
    return [s["code"] for s in parents_cards.symptoms() if s["code"] in got]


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
        asked = set(wants(patient)) if patient is not None else set()
        vals = {k: clean_value(k, r.get(k)) for k in KINDS if k in asked}
        sp = clean_spo2(r.get("sp")) if "sp" in asked else None
        sx = clean_symptoms(r.get("sx")) if "sx" in asked else []
        bg = [(k, clean_glucose(k, r.get(k))) for k in SUGAR if k in asked]
        bg = [(k, v) for k, v in bg if v is not None]
        sz = [(k, clean_seizure(k, r.get(k))) for k in SEIZURE if k in asked]
        sz = [(k, v) for k, v in sz if v is not None]
        if (patient is None or day is None
                or not (any(v is not None for v in vals.values()) or sp is not None or sx or bg or sz)):
            dropped += 1
            continue
        try:
            sent = datetime.utcfromtimestamp(int(r.get("at")))
        except (TypeError, ValueError, OverflowError):
            sent = datetime.utcnow()
        db.session.add(ParentReading(
            patient_id=patient.id, family_id=family_id, measured_on=day,
            weight_kg=vals.get("w"), height_cm=vals.get("h"), head_circ_cm=vals.get("hc"),
            spo2=sp, symptoms=",".join(sx) or None,
            glucose=",".join(f"{k}:{v}" for k, v in bg) or None,
            seizures=",".join(f"{k}:{v:g}" for k, v in sz) or None,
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

    if not po.configured() or not any_on():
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
    w, h, hc = reading.weight_kg, reading.height_cm, reading.head_circ_cm
    growth = any(v is not None for v in (w, h, hc))
    heart = reading.spo2 is not None or bool(codes_of(reading))
    # A typed sugar reading is confirmed as sent and stays here: it is shown
    # in the visit's «من البيت» card, and goes into no panel field.
    if growth and not module_on():
        raise ReadingError("no_growth")
    if heart:
        from app.utils.facility import module_enabled
        if not module_enabled("panels"):
            raise ReadingError("no_panels")
    rec = None
    if growth:
        bmi = None
        if w and h:
            m = h / 100.0
            bmi = round(w / (m * m), 1) if m > 0 else None
        rec = GrowthRecord(patient_id=reading.patient_id, record_date=reading.measured_on,
                           source="home", weight_kg=w, height_cm=h, head_circ_cm=hc, bmi=bmi)
        db.session.add(rec)
        db.session.flush()
        reading.growth_record_id = rec.id
    if heart:
        _to_heart_panel(reading, user)
    reading.status, reading.done_at = "accepted", datetime.utcnow()
    reading.done_by = getattr(user, "id", None)
    ActivityLog.record("parents_reading.accept", user_id=getattr(user, "id", None),
                       entity="patient", entity_id=reading.patient_id,
                       detail=f"reading:{reading.id} growth:{rec.id if rec else '-'}"
                              + (" heart" if heart else ""))
    db.session.commit()
    _republish(reading)
    return rec


def _to_heart_panel(reading, user):
    """The heart check onto the heart panel, on the day it was measured: each
    ticked sign «نعم» (one not ticked is not written — «not asked» is not
    «no»), the saturation as ``spo2_home`` — its own field, so the clinic's
    «saturation below» alert, which reads the clinic's own vitals, is not
    set off by a reading nobody in the clinic took."""
    from app.models import Measurement
    from app.utils.panels import FLAG_YES

    from app.utils.clock import to_utc

    # Noon of the family's day in the clinic, stored as UTC like every other
    # recorded time, so the day it shows on is the day they wrote.
    at = to_utc(datetime.combine(reading.measured_on, time(12)))
    who = getattr(user, "id", None)
    for code in codes_of(reading):
        db.session.add(Measurement(patient_id=reading.patient_id, code=code, panel="cardiology",
                                   value_text=FLAG_YES, recorded_at=at, recorded_by=who))
    if reading.spo2 is not None:
        db.session.add(Measurement(patient_id=reading.patient_id, code="spo2_home", panel="cardiology",
                                   value_num=float(reading.spo2), unit="%", recorded_at=at,
                                   recorded_by=who))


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
