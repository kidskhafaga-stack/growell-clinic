"""«اسأل الدكتور» — a question from the family's page, and the doctor's answer
on the same page (PARENTS_ONLINE_PLAN.md أ-١٣, §3-ح-٤).

The owner's road for it: «طلب له رد، على نفس طريق الطلبات (أ-٥)، مش شات
مفتوح. كده مفيش سؤال يضيع، ومحدش بيستنى رد في ساعتها.»

* **Off after an update.** The clinic turns it on; it needs the visits part
  (``utils/facility.py``). Turning it off stops new questions; every one
  already sent still gets its answer.
* **One open question a child.** The box hides until the doctor answers, so
  the page cannot become a chat, and a family cannot stack ten questions.
* **The Worker cannot read it.** The phone seals the text with AES-256-GCM
  under a key that lives only inside the sealed page (:func:`ask_key`,
  derived per child, so nothing is stored for it), bound to the child's
  token (:func:`aad`), so a question sealed for one child cannot be passed
  off as another's. :func:`pull` opens it here.
* **Nobody's question is lost.** Each ends in an answer, «محتاج يجي
  العيادة», or «اقفل» with a reason kept inside — and the page tells the
  family which. The bell counts the waiting ones for the doctors.
* **Never for emergencies.** The page says so above the box, in words that
  do not change.
"""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta

from app.extensions import db

KEY = "parents_questions"
TICK_KEY = "parents_questions_tick"
MODULE = "visits"
#: How long an answered question still shows on the family's page.
SHOW_DAYS = 30
#: Questions on one child's page, newest first.
MAX_ON_PAGE = 8
DONE = ("answered", "see", "closed")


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


def module_on():
    from app.utils.facility import module_enabled

    return module_enabled(MODULE)


def offered():
    return on() and module_on()


# ------------------------------------------------------------- sealing
def _secret():
    from flask import current_app

    return (current_app.config.get("SECRET_KEY") or "pediapro").encode()


def ask_key(patient_id):
    """The child's 32-byte key for sealing a question. It goes out only
    inside the sealed page, so the family's phone has it and Cloudflare does
    not."""
    return hmac.new(_secret(), f"pp-ask:{patient_id}".encode(), hashlib.sha256).digest()


def aad(kid):
    """What each sealed question is bound to, on both sides."""
    return f"pp-ask:{kid}".encode()


def open_sealed(patient_id, iv_b64, ct_b64):
    """The question's text, or ``None`` when anything about it is off: not
    sealed with this child's key, empty, too long, or not text."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    from app.models.parent_question import MAX_QUESTION
    from app.utils.parents_requests import kid_token

    try:
        iv = base64.b64decode(iv_b64 or "", validate=True)
        ct = base64.b64decode(ct_b64 or "", validate=True)
    except (ValueError, TypeError):
        return None
    if len(iv) != 12 or not ct or len(ct) > MAX_QUESTION * 4 + 16:
        return None
    try:
        raw = AESGCM(ask_key(patient_id)).decrypt(iv, ct, aad(kid_token(patient_id)))
    except InvalidTag:
        return None
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    text = clean_text(text, MAX_QUESTION)
    return text or None


def clean_text(text, limit):
    """Plain text: control characters out (a new line stays), spaces
    trimmed, at most ``limit`` characters."""
    out = "".join(ch for ch in (text or "") if ch == "\n" or ch >= " ")
    lines = [ln.strip() for ln in out.replace("\r", "").split("\n")]
    out = "\n".join(ln for ln in lines if ln)
    return out[:limit].strip()


# ------------------------------------------------------------- the page
def waiting_for(patient_id):
    from app.models import ParentQuestion

    return (ParentQuestion.query.filter_by(patient_id=patient_id, status="new")
            .order_by(ParentQuestion.asked_at.desc()).first())


def recent(patient):
    from app.models import ParentQuestion

    since = datetime.utcnow() - timedelta(days=SHOW_DAYS)
    return (ParentQuestion.query
            .filter(ParentQuestion.patient_id == patient.id,
                    db.or_(ParentQuestion.status == "new", ParentQuestion.done_at >= since))
            .order_by(ParentQuestion.asked_at.desc()).limit(MAX_ON_PAGE).all())


def _row(q):
    from app.utils.clock import local_date

    out = {"q": q.question, "at": local_date(q.asked_at).isoformat(), "state": q.status}
    if q.status in DONE and q.done_at is not None:
        out["on"] = local_date(q.done_at).isoformat()
    who = q.doer
    if q.status == "answered":
        out.update({"a": q.answer or "",
                    "by": who.display_name("ar") if who else "",
                    "by_en": who.display_name("en") if who else ""})
    elif q.status == "see":
        out.update({"by": who.display_name("ar") if who else "",
                    "by_en": who.display_name("en") if who else ""})
        if q.answer:
            out["a"] = q.answer
    # «closed»: the reason stays inside; the page says «كلّموا العيادة».
    return out


def for_page(patient):
    """``{"key", "open", "list"}`` for the sealed page, or ``None`` when the
    clinic does not offer it and the child has nothing to show. ``open`` is
    whether the box shows: offered, and no question of this child waiting."""
    from app.utils.parents_requests import kid_token

    rows = [_row(q) for q in recent(patient)]
    can = offered() and waiting_for(patient.id) is None
    if not can and not rows:
        return None
    from app.utils import parents_requests as pr
    return {"key": base64.b64encode(ask_key(patient.id)).decode(), "t": kid_token(patient.id),
            "open": can, "list": rows, "book": "appt" in pr.offered()}


# ------------------------------------------------------------- taking them in
def _patient_for(page, kid):
    from app.utils.parents_requests import kid_token

    if page.kind == "p":
        p = page.patient
        return p if p is not None and kid_token(p.id) == kid else None
    from app.utils.parents_uploads import _patient_for as by_token
    return by_token(page, kid)


def pull():
    """Collect the families' questions from the Worker and keep them.
    Returns ``{"new": n, "dropped": n}``. Raises
    ``parents_outside.OutsideError`` when the Worker does not answer."""
    from app.models import ParentPage, ParentQuestion
    from app.utils import notifications
    from app.utils import parents_outside as po

    status, data = po._call("GET", "/api/asks")
    if status == 401:
        raise po.OutsideError("key_mismatch")
    if status != 200:
        raise po.OutsideError(f"pull_refused ({status})")
    taken, new, dropped, kids = [], 0, 0, {}
    for item in data.get("asks") or []:
        key = str(item.get("key") or "")
        if not key.startswith("ak:"):
            continue
        taken.append(key)
        page = ParentPage.query.filter_by(kind=item.get("kind"), page_id=item.get("id")).first()
        patient = _patient_for(page, item.get("k")) if page is not None else None
        if patient is None or ParentQuestion.query.filter_by(remote_key=key).first():
            dropped += 1
            continue
        # One open question a child — the page hides the box, and a second
        # one sent before the page caught up is not kept.
        if waiting_for(patient.id) is not None or patient.id in kids:
            dropped += 1
            continue
        text = open_sealed(patient.id, item.get("iv"), item.get("ct"))
        if text is None:
            dropped += 1
            continue
        try:
            asked = datetime.utcfromtimestamp(int(item.get("at")))
        except (TypeError, ValueError, OverflowError):
            asked = datetime.utcnow()
        db.session.add(ParentQuestion(
            patient_id=patient.id, family_id=getattr(patient, "family_id", None),
            question=text, page_kind=page.kind, page_id=page.page_id,
            remote_key=key, asked_at=asked))
        kids[patient.id] = patient
        new += 1
    db.session.commit()
    if taken:
        po._call("DELETE", "/api/asks", {"keys": taken})
    if new:
        notifications.invalidate()
    # The page says «مستني رد» and hides the box the next time it opens.
    for patient in kids.values():
        _republish(patient)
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


# ------------------------------------------------------------- the clinic
def waiting_count():
    from app.models import ParentQuestion

    return ParentQuestion.query.filter_by(status="new").count()


def any_on():
    """Worth counting at all: offered now, or something still waiting from
    before it was turned off."""
    return on()


def _finish(q, user, status, answer=None, reason=None):
    from app.models import ActivityLog

    if q.status != "new":
        raise ValueError("not_new")
    q.status, q.done_by, q.done_at = status, user.id, datetime.utcnow()
    q.answer = answer
    q.close_reason = reason
    ActivityLog.record(f"parents_question_{status}", user_id=user.id,
                       entity="parent_question", entity_id=q.id,
                       detail=f"patient {q.patient_id}")
    db.session.commit()
    from app.utils import notifications
    notifications.invalidate()
    _republish(q.patient)
    return q


def answer(q, user, text):
    from app.models.parent_question import MAX_ANSWER

    text = clean_text(text, MAX_ANSWER)
    if not text:
        raise ValueError("empty")
    return _finish(q, user, "answered", answer=text)


def see(q, user, text=""):
    """«محتاج يجي العيادة» — with a line of the doctor's own, if any."""
    from app.models.parent_question import MAX_ANSWER

    return _finish(q, user, "see", answer=clean_text(text, MAX_ANSWER) or None)


def close(q, user, reason):
    reason = clean_text(reason, 200)
    if not reason:
        raise ValueError("no_reason")
    return _finish(q, user, "closed", reason=reason)


def _republish(patient):
    from types import SimpleNamespace

    from app.utils.parents_requests import republish

    republish(SimpleNamespace(patient=patient))


def whatsapp_text(q, lang="ar"):
    """The message that tells the family to look — never the answer, never a
    secret."""
    from app.utils import parents_outside as po

    p = q.patient
    name = p.display_name(lang) if hasattr(p, "display_name") else p.full_name
    clinic = po.brand().get("name_en" if lang == "en" else "name") or po.brand().get("name") or ""
    if lang == "en":
        return f"The doctor at {clinic} replied to your question about {name}. Open {name}'s page to read it."
    return f"الدكتور في {clinic} رد على سؤالكم عن {name}. افتحوا صفحة {name} وهتلاقوا الرد."
