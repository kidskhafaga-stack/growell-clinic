"""The family sends the report the doctor asked for, from its page (أ-٨).

Asked as: *«الدكتور طلب أشعة أو تحاليل … فهو المفترض لما يفتح صفحة الأهل
وتختار الطفل فيظهر إن هو مطلوبله … ارفع النتيجة أو التقرير، والتقرير يترفع
… ويتبعت للدكتور»* (the owner, 15 and 22 December 2026).

**A second door onto a road that already exists.** A report sent on WhatsApp
is filed on the child's record and tied to the order it answers
(``utils/wa_media``), and then waits in «النتايج اللي وصلت ومحدش قراها»
(``utils/results_inbox``) for the doctor who asked for it. A file sent from
the page lands in exactly the same place, on the order itself — so it needs
no matching guess and nobody at the desk has to tie it by hand.

* **Only what the doctor asked for, done outside.** The page lists the
  child's orders marked «بيتعمل برّه» that have no result yet; there is no
  upload without one, so the page cannot become a place for any file at all.
* **The Worker never reads it.** The phone shrinks a photo, then seals each
  file with AES-256-GCM under a key that lives only inside the sealed page
  (:func:`upload_key`, derived from the program's secret per child, so
  nothing is stored for it). The Worker keeps the sealed bytes at most seven
  days; the program takes them on the heartbeat and deletes them outside.
* **Nothing is read into the record by itself.** A picture arriving is not a
  result: the doctor opens it, writes what it says — the assistant can read
  the values or the report's text as a proposal (``utils/lab_read``) — and
  saves. Off until the clinic turns it on.
"""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta

from app.extensions import db

KEY = "parents_uploads"
TICK_KEY = "parents_uploads_tick"
#: The page shows an order for this long after its result was written, so the
#: family sees «الدكتور شافها» and not the line simply vanishing.
SHOW_DAYS = 30
#: Orders on one page, newest first.
MAX_ORDERS = 12
#: What the program keeps: what the page may send, checked again on the bytes.
TYPES = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG", "application/pdf": b"%PDF"}
#: One file, sealed — the Worker refuses more (``MAX_UP``).
MAX_BYTES = 3 * 1024 * 1024
SOURCE = "parents_page"


# ------------------------------------------------------------- settings
def on():
    from app.models import Setting

    try:
        return bool(json.loads(Setting.get(KEY) or "{}").get("on"))
    except (TypeError, ValueError):
        return False


def save(turn_on):
    from app.models import Setting

    Setting.set(KEY, json.dumps({"on": bool(turn_on)}))


def offered():
    return on()


# ------------------------------------------------------------- tokens
def _secret():
    from flask import current_app

    return (current_app.config.get("SECRET_KEY") or "pediapro").encode()


def upload_key(patient_id):
    """The child's 32-byte sealing key. It goes out only inside the sealed
    page, so the family's phone has it and Cloudflare does not."""
    return hmac.new(_secret(), f"pp-up:{patient_id}".encode(), hashlib.sha256).digest()


def order_token(order_id):
    """The order as the Worker sees it: sixteen hex characters nobody
    outside can turn back into an order number."""
    return hmac.new(_secret(), f"pp-ord:{order_id}".encode(), hashlib.sha256).hexdigest()[:16]


def aad(token):
    """What each sealed file is bound to, on both sides: a file sealed for
    one order cannot be passed off as another's."""
    return f"pp-up:{token}".encode()


# ------------------------------------------------------------- the page
def orders(patient):
    """The child's orders done outside: still open, or answered lately."""
    from app.models import VisitInvestigation
    from app.models.visit import INVESTIGATION_OPEN

    since = datetime.utcnow() - timedelta(days=SHOW_DAYS)
    rows = (VisitInvestigation.query
            .filter(VisitInvestigation.patient_id == patient.id,
                    VisitInvestigation.done_outside.is_(True),
                    db.or_(VisitInvestigation.status.in_(INVESTIGATION_OPEN),
                           VisitInvestigation.resulted_at >= since))
            .order_by(VisitInvestigation.id.desc()).limit(MAX_ORDERS * 3).all())
    # Answered ones only while fresh, even where the answer was written
    # without the order's status moving on.
    keep = [o for o in rows if is_open(o) or (o.resulted_at and o.resulted_at >= since)]
    return keep[:MAX_ORDERS]


def state(order):
    """``open`` nothing sent yet · ``sent`` a file is here, unread ·
    ``seen`` a doctor read it and wrote what it says."""
    return {"requested": "open", "arrived": "sent", "resulted": "seen"}[order.result_state]


def is_open(order):
    """Still waiting for its answer: not closed, and nobody has written a
    result on it yet."""
    from app.models.visit import INVESTIGATION_OPEN

    return order.status in INVESTIGATION_OPEN and not order.has_result


def open_tokens(patient):
    """The orders the Worker may take a file for — only the open ones —
    and the diabetes card's standing line (أ-١٦), when it is asked."""
    from app.utils import sugar_report

    out = [order_token(o.id) for o in orders(patient) if is_open(o)]
    if sugar_report.asked(patient):
        out.insert(0, sugar_report.token(patient.id))
    return out


def for_page(patient):
    """``{"key", "orders": [...]}`` for the sealed page, or ``None`` when
    the child has nothing asked for outside."""
    rows = []
    for o in orders(patient):
        visit = o.visit
        doctor = getattr(visit, "doctor", None) if visit else None
        rows.append({
            "o": order_token(o.id), "kind": o.kind,
            "name": o.name, "name_en": o.name_en or o.name,
            "by": doctor.display_name("ar") if doctor else "",
            "by_en": doctor.display_name("en") if doctor else "",
            "on": visit.visit_date.isoformat() if visit and visit.visit_date else "",
            "place": o.outside_place or "",
            "state": state(o),
            "open": is_open(o),
        })
    # What is still asked of the family first, then what is waiting for the
    # doctor, then what the doctor has read.
    rank = {"open": 0, "sent": 1, "seen": 2}
    rows.sort(key=lambda r: rank[r["state"]])
    # The glucose device's report (أ-١٦) heads the list: asked every visit.
    from app.utils import sugar_report
    standing = sugar_report.page_row(patient)
    if standing:
        rows.insert(0, standing)
    if not rows:
        return None
    return {"key": base64.b64encode(upload_key(patient.id)).decode(), "orders": rows}


# ------------------------------------------------------------- taking them in
def open_sealed(patient_id, token, iv_b64, ct_b64, mime):
    """The file's bytes, or ``None`` when anything about it is off: not
    sealed with this child's key for this order, too big, or not what it
    says it is."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if mime not in TYPES:
        return None
    try:
        iv = base64.b64decode(iv_b64 or "", validate=True)
        ct = base64.b64decode(ct_b64 or "", validate=True)
    except (ValueError, TypeError):
        return None
    if len(iv) != 12 or not ct or len(ct) > MAX_BYTES + 16:
        return None
    try:
        data = AESGCM(upload_key(patient_id)).decrypt(iv, ct, aad(token))
    except InvalidTag:
        return None
    # The type from the bytes, not the label the phone put on them.
    return data if data.startswith(TYPES[mime]) else None


def _patient_for(page, kid):
    from app.models import Family
    from app.utils.parents_requests import kid_token

    if page.kind == "p":
        return page.patient
    if page.kind == "f" and page.family_id:
        family = db.session.get(Family, page.family_id)
        return next((k for k in (family.patients if family else [])
                     if kid_token(k.id) == kid), None)
    return None


def pull():
    """Collect the families' files from the Worker and file them on their
    orders. Returns ``{"new": n, "dropped": n}``. Raises
    ``parents_outside.OutsideError`` when the Worker does not answer."""
    from app.models import ParentPage, PatientAttachment
    from app.utils import notifications
    from app.utils import parents_outside as po
    from app.utils.wa_media import store

    status, data = po._call("GET", "/api/ups")
    if status == 401:
        raise po.OutsideError("key_mismatch")
    if status != 200:
        raise po.OutsideError(f"pull_refused ({status})")
    taken, new, dropped, kids = [], 0, 0, {}
    for item in data.get("ups") or []:
        key = str(item.get("key") or "")
        if not key.startswith("up:"):
            continue
        page = ParentPage.query.filter_by(kind=item.get("kind"), page_id=item.get("id")).first()
        patient = _patient_for(page, item.get("k")) if page is not None else None
        token = str(item.get("o") or "")
        order = None
        sugar = False
        if patient is not None:
            order = next((o for o in orders(patient)
                          if is_open(o) and order_token(o.id) == token), None)
            if order is None:
                from app.utils import sugar_report
                sugar = token == sugar_report.token(patient.id) and sugar_report.asked(patient)
        if (order is None and not sugar) or PatientAttachment.query.filter_by(remote_key=key).first():
            taken.append(key)
            dropped += 1
            continue
        s, body = po._call("GET", f"/api/ups/one?key={key}")
        if s != 200:
            # Left outside for the next heartbeat: a fetch that failed is not
            # a file that was bad.
            continue
        taken.append(key)
        raw = open_sealed(patient.id, token, body.get("iv"), body.get("ct"), body.get("mt"))
        stored = store(raw, body.get("mt")) if raw else None
        if not stored:
            dropped += 1
            continue
        n, of = _int(item.get("n"), 1), _int(item.get("of"), 1)
        if sugar:
            from app.utils import sugar_report
            label = sugar_report.label_for(n, of)
            db.session.add(PatientAttachment(
                patient_id=patient.id, filename=stored, original_name=label[:120],
                kind="report", label=label[:160], source=SOURCE, remote_key=key))
            kids[patient.id] = patient
            new += 1
            continue
        label = order.name + (f" ({n}/{of})" if of > 1 else "")
        db.session.add(PatientAttachment(
            patient_id=patient.id, visit_id=order.visit_id, investigation_id=order.id,
            filename=stored, original_name=label[:120],
            kind="imaging" if order.kind == "imaging" else "lab",
            label=label[:160], source=SOURCE, remote_key=key,
            # Tied by the program on the order the family chose, not by a guess.
            linked_at=datetime.utcnow()))
        kids[patient.id] = patient
        new += 1
    db.session.commit()
    if taken:
        po._call("DELETE", "/api/ups", {"keys": taken})
    if new:
        notifications.invalidate()
    # The page says «اترفعت — مستنية الدكتور» the next time anyone opens it.
    from types import SimpleNamespace
    from app.utils.parents_requests import republish
    for patient in kids.values():
        republish(SimpleNamespace(patient=patient))
    return {"new": new, "dropped": dropped}


def _int(raw, default):
    try:
        return max(1, min(int(raw), 20))
    except (TypeError, ValueError):
        return default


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
        since = None
        if last:
            try:
                since = datetime.fromisoformat(last)
            except ValueError:
                since = None
        refresh(since or now - timedelta(minutes=min_gap_minutes))
        return pull()
    except Exception:  # noqa: BLE001 — a heartbeat never breaks a screen
        db.session.rollback()
        return None


def refresh(since):
    """Seal again the pages of children whose outside orders changed since
    the last heartbeat — a new one the doctor just wrote, or one answered —
    so «مطلوب للطفل» says it without anybody pressing anything. A page
    whose content did not change is not sent again (``parents_pages``)."""
    from types import SimpleNamespace

    from app.models import VisitInvestigation
    from app.utils.parents_requests import republish

    rows = (VisitInvestigation.query
            .filter(VisitInvestigation.done_outside.is_(True),
                    db.or_(VisitInvestigation.created_at >= since,
                           VisitInvestigation.resulted_at >= since))
            .limit(200).all())
    seen = {}
    for o in rows:
        if o.patient_id not in seen and o.patient is not None:
            seen[o.patient_id] = o.patient
    for patient in seen.values():
        republish(SimpleNamespace(patient=patient))
    return len(seen)
