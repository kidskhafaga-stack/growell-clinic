"""Inbound WhatsApp handling — provider-agnostic normalize + route.

Normalizes Meta Cloud API and WaPilot v2 webhook payloads to one shape, matches
the sender to a patient — a guardian's number, the patient's own, or a number
reception linked by hand — logs the message, saves any file it carries onto
the patient's record, and, when it is a rating reply, fills the patient's open
satisfaction survey. The result lands in
the same ``Feedback`` model, so the existing stars/analytics keep working; only
the collection *channel* differs.

The WaPilot half of this was written before anybody had seen a real request
from WaPilot, and its tests sent the shape this file had invented — so they
proved the code understood itself, not the provider. The API v2 contract has
since been read, and it is what the WaPilot functions below are pinned to:
two public events, ``message`` and ``message.any``, wrapping the same object
under different keys.
"""
import re
from datetime import datetime, timedelta

from app.extensions import db
from app.models import Feedback, MessageLog
from app.utils.whatsapp import normalize_phone


# --- Provider payload normalizers --------------------------------------
def normalize_meta(payload):
    """Meta Cloud API webhook → list of normalized items."""
    items = []
    for entry in (payload or {}).get("entry", []):
        for change in entry.get("changes", []):
            for m in (change.get("value") or {}).get("messages", []):
                items.append(_meta_message(m))
    return [i for i in items if i and i.get("from_phone")]


def _meta_message(m):
    mtype = m.get("type")
    # The id too: Meta delivers again when it is not sure it was taken, and
    # the old chats (``wa_coexist``) can carry a message already filed.
    item = {"from_phone": m.get("from"), "text": None, "button_id": None, "media": None,
            "msg_id": m.get("id")}
    if mtype == "text":
        item["text"] = (m.get("text") or {}).get("body")
    elif mtype == "interactive":
        inter = m.get("interactive") or {}
        reply = inter.get("button_reply") or inter.get("list_reply") or {}
        item["button_id"] = reply.get("id")
        item["text"] = reply.get("title")
    elif mtype == "button":
        # A tap on a template's quick-reply button (the quick survey): Meta
        # sends the payload the program set when it sent the message.
        tap = m.get("button") or {}
        item["button_id"] = tap.get("payload")
        item["text"] = tap.get("text")
    elif mtype in ("image", "document", "audio", "video"):
        media = m.get(mtype) or {}
        item["media"] = {"id": media.get("id"), "mime": media.get("mime_type"), "kind": mtype}
        item["text"] = media.get("caption")
    return item


def normalize_meta_statuses(payload):
    """Meta delivery receipts → ``{msg_id, status, error}`` items.

    The same webhook that carries a family's reply also carries these, in
    ``value["statuses"]`` — and this program read only ``value["messages"]``
    and dropped them on the floor. That is why a message here could never say
    more than "the provider accepted it": a number disconnected a year ago and
    a message somebody read looked exactly alike on every screen.

    Meta's own vocabulary is kept (``sent`` / ``delivered`` / ``read`` /
    ``failed``) rather than translated, so what the log says and what the Meta
    dashboard says are the same word.
    """
    items = []
    for entry in (payload or {}).get("entry", []):
        for change in entry.get("changes", []):
            for st in (change.get("value") or {}).get("statuses", []):
                items.append({
                    "msg_id": st.get("id"),
                    "status": st.get("status"),
                    "error": _status_error(st),
                })
    return [i for i in items if i.get("msg_id") and i.get("status")]


def _status_error(st):
    """The provider's own words for why a message failed, or None.

    Shown as it arrived. "This number is not on WhatsApp" is something
    reception can act on; a code is something they will ask somebody about.
    """
    errors = st.get("errors") or []
    if not errors:
        return None
    first = errors[0] or {}
    text = (first.get("title") or first.get("message")
            or str(first.get("code") or ""))
    return (text or None) and text[:200]


def apply_status(item):
    """Record one delivery receipt against the message it belongs to.

    Two rules, both learned from how these actually arrive:

    * **Only ever upward.** Receipts come out of order — a ``delivered`` lands
      after a ``read`` often enough that a plain assignment would quietly
      downgrade the better fact and the clinic would read fewer opens than
      really happened.
    * **``failed`` always wins.** It is not a rung on the ladder; it is the
      message not arriving, and it is the one status somebody has to act on.

    Returns the row it touched, or None when the id is unknown — a receipt for
    a message this clinic never sent is not an error, it is a webhook for
    somebody else's message or one sent before this column existed.
    """
    from app.models import DELIVERY_RANK

    row = (MessageLog.query
           .filter_by(provider_msg_id=item.get("msg_id")).first())
    if row is None:
        return None
    incoming = item.get("status")
    if incoming == "failed":
        was = row.status
        row.status = "failed"
        row.error = item.get("error") or row.error or "provider_failed"
        if was != "failed":
            # «لو مش واتس اب يبعت اس ام اس». A number that is not on WhatsApp
            # is accepted when sent and reported failed only here, minutes
            # later — so the SMS fallback has to be offered here too, not
            # only when the send itself is refused. ``fallback`` decides
            # (switched on, a WhatsApp row, not a test, not sent twice).
            try:
                from app.utils import sms

                sms.fallback(row)
            except Exception:  # noqa: BLE001 — a receipt is recorded whatever happens
                pass
        return row
    if incoming not in DELIVERY_RANK:
        return None
    if DELIVERY_RANK[incoming] > DELIVERY_RANK.get(row.status, 0):
        row.status = incoming
    return row


#: The WaPilot v2 events that carry a message. Both are public; a clinic
#: subscribes to whichever it wants, and it may subscribe to both.
WAPILOT_MESSAGE_EVENTS = ("message", "message.any")


def _wapilot_message(payload):
    """The message object inside a WaPilot envelope.

    The two events wrap it differently — ``message`` puts it under
    ``message``, ``message.any`` under ``payload`` (WaPilot API v2 →
    Webhooks). Reading only the first meant a clinic subscribed to the
    broader stream answered 200 to every message and filed none of them.

    Whichever key is present is read, so an envelope that carries both, or
    one with no ``event`` at all, still resolves to the same object.
    """
    p = payload or {}
    return p.get("message") or p.get("payload") or {}


def carries_a_wapilot_message(payload):
    """Whether this envelope was supposed to contain a message.

    The pair to :func:`normalize_wapilot`: on its own that function answers
    the empty list to *"nothing here concerns messages"* and to *"a message
    arrived and I could not read it"* alike — and the second one is a
    parent's message disappearing behind a 200. This separates them.
    """
    p = payload or {}
    return p.get("event") in WAPILOT_MESSAGE_EVENTS or bool(p.get("message"))


def normalize_wapilot(payload):
    """WaPilot v2 message webhook → list of normalized items."""
    m = _wapilot_message(payload)
    # A message with nobody on it is not a message this program can use, and
    # saying so here is what lets the caller keep the envelope instead of
    # filing a row with an empty body and no number — same rule
    # ``normalize_meta`` already applies to its own items.
    if not m or not (m.get("chat_id") or m.get("from")):
        return []
    reply = m.get("list_reply") or m.get("button_reply") or {}
    return [{
        # WaPilot's own id for this message. It is what tells the same
        # message arriving twice — a clinic subscribed to both events gets
        # each one on ``message`` and again on ``message.any`` — from two
        # messages that happen to read alike.
        "msg_id": m.get("id"),
        "from_phone": m.get("chat_id") or m.get("from"),
        "text": m.get("text"),
        "button_id": reply.get("id") or m.get("button_id"),
        "media": None,
    }]


# --- Matching + rating capture -----------------------------------------
def _match_patients(phone):
    """Who this number belongs to: a guardian's family, the patient's own
    number, or whoever reception already said it was."""
    from app.utils.inbox import known_patient_for_phone, match_patients

    found = match_patients(phone)
    if found:
        return found
    # Nothing on file matches, but a human may have linked this number to a
    # patient before — that decision stands for every message after it.
    known = known_patient_for_phone(normalize_phone(phone))
    return [known] if known is not None else []


_RATE_RE = re.compile(r"([0-9]{1,2})")


def _extract_rating(item):
    """A 1..5 rating from a button id (``rate_5``) or a numeric reply."""
    raw = (item.get("button_id") or item.get("text") or "").strip()
    if not raw:
        return None
    m = _RATE_RE.search(raw)
    if not m:
        return None
    try:
        n = int(m.group(1))
    except ValueError:
        return None
    return n if 1 <= n <= 5 else None


def _capture_rating(patients, item):
    """Fill the most recent open survey for these patients from a reply."""
    if not patients:
        return False
    rating = _extract_rating(item)
    if rating is None:
        return False
    pids = [p.id for p in patients]
    fb = (Feedback.query
          .filter(Feedback.patient_id.in_(pids), Feedback.status == "sent",
                  Feedback.created_at >= datetime.utcnow() - timedelta(days=14))
          .order_by(Feedback.created_at.desc()).first())
    if fb is None:
        return False
    fb.doctor_rating = rating
    fb.status = "submitted"
    fb.submitted_at = datetime.utcnow()
    return True


def record_unreadable(payload, provider):
    """File an envelope that said it carried a message but did not parse.

    Answering 200 to it is right — the provider has done its job and a retry
    would only deliver the same bytes again — but answering 200 and keeping
    nothing is how a parent's message disappears with no trace anywhere. So
    the envelope itself is kept, as what it is: something that arrived and
    could not be read. Whoever is called about it can then see the shape
    instead of guessing at it.
    """
    import json

    try:
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):      # noqa: BLE001 — never break the webhook
        raw = repr(payload)
    log = MessageLog(direction="in", provider=provider, body=raw[:4000],
                     status="received", error="unreadable_payload")
    db.session.add(log)
    return log


def _already_logged(msg_id):
    """Has this provider message id been filed before?"""
    return db.session.query(
        MessageLog.query.filter_by(direction="in",
                                   provider_msg_id=msg_id).exists()).scalar()


def handle_inbound(item, provider):
    """Log one normalized inbound message and capture a rating if present.

    Caller commits. Returns ``{"matched", "captured"}``.
    """
    phone = normalize_phone(item.get("from_phone"))
    # The same message twice is one message. A clinic subscribed to both of
    # WaPilot's message events receives each reply on each of them, and
    # filing it twice would show the parent as having written twice and
    # would answer their survey twice. Only guards where the provider gave
    # an id: without one there is nothing to compare, and a caller that
    # never sends ids behaves exactly as it did.
    msg_id = (item.get("msg_id") or "").strip() or None
    if msg_id and _already_logged(msg_id):
        return {"matched": False, "captured": False,
                "away": False, "attachment": False, "duplicate": True}
    patients = _match_patients(phone)
    body = (item.get("text") or item.get("button_id")
            or ("[media]" if item.get("media") else ""))
    log = MessageLog(direction="in", provider=provider, to_phone=phone,
                     body=body or "", status="received",
                     provider_msg_id=msg_id,
                     patient_id=(patients[0].id if patients else None))
    db.session.add(log)
    # A file is usually the X-ray or the lab report the doctor asked for.
    # Download it and file it on the child's record — noticing that a file
    # existed and then throwing it away is worse than not supporting files.
    attachment = None
    if item.get("media"):
        from app.utils.wa_media import capture
        db.session.flush()
        attachment = capture(item, log)
    from app.utils import quick_survey
    captured = quick_survey.on_reply(patients, item) or _capture_rating(patients, item)
    # Who takes it, by the clinic's own rules — nothing when routing is off.
    from app.utils.routing import on_inbound
    db.session.flush()
    on_inbound(log)
    # Outside working hours, say so — a parent writing at 1 a.m. shouldn't be
    # left wondering whether the message arrived at all. At most once a day
    # per conversation, and never for a reply that just answered a survey.
    # «بوابة الأهل» (أ-١٨): the family asked for its page — answered here,
    # so the away reply does not answer it a second time.
    link_ask = None
    if not captured:
        from app.utils import parents_link_ask
        link_ask = parents_link_ask.handle(log)
    # «أكّد» to the doctor's apology (utils/apology): the kept time stays theirs.
    kept = None
    if not captured and link_ask is None:
        from app.utils import apology
        kept = apology.on_reply(log)
    # A doctor writing that they will not be there («رسائل الأطباء»): a
    # suggestion for a person to check — never time off by itself, and never
    # an away reply to the doctor.
    note = None
    if not captured and link_ask is None and kept is None:
        from app.utils import doctor_note
        note = doctor_note.on_message(log)
    away = None
    if not captured and link_ask is None and kept is None and note is None:
        from app.utils.service_desk import maybe_send_away_reply
        away = maybe_send_away_reply(log)
    return {"matched": bool(patients), "captured": captured,
            "away": away is not None, "attachment": attachment is not None,
            "duplicate": False, "link_ask": link_ask is not None,
            "apology_kept": kept is not None, "doctor_note": note is not None}
