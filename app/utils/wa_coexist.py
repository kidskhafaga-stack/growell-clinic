"""The clinic's number on the phone app and in the program at once
(Meta's «coexistence», CONNECTHUB_PLAN.md §13).

The owner chose to keep the clinic's number on the WhatsApp Business app on
reception's phone **and** have the program send and receive on it. Meta
links such a number through Embedded Signup (the page ``/connect`` on the
relay, ``outside/wa``); from then on the same webhook carries three more
kinds of delivery, all taken here so a conversation reads the same in both
places:

* ``smb_message_echoes`` — what reception sends **from the phone**: filed as
  the clinic's own message on that family's conversation;
* ``history`` — the last 180 days of one-to-one chats, once, after the owner
  presses «اسحب المحادثات القديمة» (Meta allows it once, within 24 hours of
  linking): filed quietly — no routing, no away-reply, no survey answer;
* ``smb_app_state_sync`` — the phone's contacts: **not** turned into
  patients (a contact list is not a register); counted only.

Nothing here invents a patient: a number nobody on file has is filed with no
patient, exactly as an ordinary incoming message is. The same Meta id twice
is one message, whichever way it came.
"""
import urllib.error
from datetime import datetime

from app.extensions import db

ECHO = "from_phone_app"
HISTORY = "history"
_STATUS = {"DELIVERED": "delivered", "READ": "read", "PLAYED": "read",
           "SENT": "sent", "PENDING": "sent", "ERROR": "failed"}


def _when(raw):
    try:
        return datetime.utcfromtimestamp(int(str(raw).strip()))
    except (TypeError, ValueError, OverflowError, OSError):
        return datetime.utcnow()


def _text(msg):
    kind = (msg or {}).get("type") or ""
    part = (msg or {}).get(kind) or {}
    if kind == "text":
        return (part.get("body") or "").strip()
    if kind in ("image", "video", "document", "audio", "sticker"):
        return (part.get("caption") or "").strip() or f"[{kind}]"
    if kind == "media_placeholder":
        return "[media]"
    if kind == "edit":
        inner = part.get("message") or {}
        return _text(inner) or "[edit]"
    return f"[{kind}]" if kind else ""


def _seen(msg_id):
    from app.models import MessageLog

    return bool(msg_id) and db.session.query(
        MessageLog.query.filter_by(provider_msg_id=msg_id).exists()).scalar()


def _patient_id(phone):
    from app.utils.inbound import _match_patients

    found = _match_patients(phone) if phone else []
    return found[0].id if found else None


def _file(direction, phone, msg, status, kind):
    from app.models import MessageLog
    from app.utils.whatsapp import normalize_phone

    msg_id = (msg.get("id") or "").strip() or None
    if _seen(msg_id):
        return False
    phone = normalize_phone(phone) if phone else None
    when = _when(msg.get("timestamp"))
    log = MessageLog(direction=direction, provider="cloud_api", to_phone=phone,
                     body=_text(msg) or "", status=status, provider_msg_id=msg_id,
                     template_type=kind, patient_id=_patient_id(phone),
                     created_at=when, sent_at=when if direction == "out" else None)
    db.session.add(log)
    return True


def _changes(payload, field):
    for entry in (payload or {}).get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            if change.get("field") == field and isinstance(change.get("value"), dict):
                yield change["value"]


def take(payload):
    """Every coexistence part of one delivery. The caller commits.
    Returns {"echoes", "history", "contacts"} — how many were filed."""
    counts = {"echoes": 0, "history": 0, "contacts": 0}
    for value in _changes(payload, "smb_message_echoes"):
        for msg in value.get("message_echoes") or []:
            if msg.get("type") == "revoke":
                continue
            if _file("out", msg.get("to"), msg, "sent", ECHO):
                counts["echoes"] += 1
    for value in _changes(payload, "history"):
        business = ((value.get("metadata") or {}).get("display_phone_number") or "").lstrip("+")
        for chunk in value.get("history") or []:
            for thread in chunk.get("threads") or []:
                family = thread.get("id") or (thread.get("context") or {}).get("wa_id")
                for msg in thread.get("messages") or []:
                    sender = (msg.get("from") or "").lstrip("+")
                    mine = (not msg.get("from_user_id")) and (not sender or sender == business)
                    raw = ((msg.get("history_context") or {}).get("status") or "").upper()
                    if mine:
                        done = _file("out", family, msg, _STATUS.get(raw, "sent"), HISTORY)
                    else:
                        done = _file("in", family or sender, msg, "received", HISTORY)
                    counts["history"] += int(done)
    for value in _changes(payload, "smb_app_state_sync"):
        counts["contacts"] += len(value.get("state_sync") or [])
    return counts


# ----------------------------------------------------------- the moves
SYNC_KEYS = {"smb_app_state_sync": "wa_coexist_contacts_at", "history": "wa_coexist_history_at"}


def sync(kind):
    """Ask Meta, once, for the phone's contacts or its 180 days of chats.
    Returns (ok, reason)."""
    import json

    from app.models import Setting
    from app.utils import whatsapp as wa

    if kind not in SYNC_KEYS:
        return False, "unknown"
    if Setting.get(SYNC_KEYS[kind], ""):
        return False, "already"
    cfg = wa.get_config()
    token, phone_id = cfg.get("cloud_token"), cfg.get("cloud_phone_id")
    if not token or not phone_id:
        return False, "cloud_not_configured"
    url = f"https://graph.facebook.com/{wa.GRAPH_VERSION}/{phone_id}/smb_app_data"
    try:
        status, raw = wa._post_json(url, {"messaging_product": "whatsapp", "sync_type": kind},
                                    {"Authorization": f"Bearer {token}",
                                     "Content-Type": "application/json"})
    except urllib.error.HTTPError as exc:  # Meta says why in the body
        status, raw = exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 — network
        return False, str(exc)[:120]
    if not 200 <= status < 300:
        try:
            err = (json.loads(raw or "{}").get("error") or {}).get("message")
        except ValueError:
            err = None
        return False, (err or f"http_{status}")[:160]
    Setting.set(SYNC_KEYS[kind], datetime.utcnow().isoformat(timespec="seconds"))
    db.session.commit()
    return True, None


def subscribe_app(waba_id):
    """Tie this app to the clinic's WhatsApp account so its webhook gets the
    account's deliveries (``POST /{waba}/subscribed_apps``). (ok, reason)."""
    import re

    from app.utils import whatsapp as wa

    waba_id = (waba_id or "").strip()
    if not re.fullmatch(r"\d{5,25}", waba_id):
        return False, "bad_waba"
    cfg = wa.get_config()
    if not cfg.get("cloud_token"):
        return False, "cloud_not_configured"
    url = f"https://graph.facebook.com/{wa.GRAPH_VERSION}/{waba_id}/subscribed_apps"
    try:
        status, _raw = wa._post_json(url, {}, {"Authorization": f"Bearer {cfg['cloud_token']}",
                                              "Content-Type": "application/json"})
    except urllib.error.HTTPError as exc:
        status = exc.code
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:120]
    return (True, None) if 200 <= status < 300 else (False, f"http_{status}")


# ----------------------------------------------------- one press, linked
def app_secret():
    """The Meta app's secret: WhatsApp's own box, else the one the clinic
    already wrote for Facebook — one Meta app serves all three, so the owner
    writes it once."""
    from app.models import Setting

    for key in ("wa_meta_app_secret", "meta_app_secret"):
        value = (Setting.get(key, "") or "").strip()
        if value:
            return value
    return ""


def _trade_code(app_id, secret, code):
    """Meta's one-time code from Embedded Signup → the clinic's own lasting
    key (a business-integration token). (token, reason)."""
    import json
    import urllib.parse
    import urllib.request

    from app.utils import whatsapp as wa

    query = urllib.parse.urlencode({"client_id": app_id, "client_secret": secret, "code": code})
    url = f"https://graph.facebook.com/{wa.GRAPH_VERSION}/oauth/access_token?{query}"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:  # TLS verified
            body = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            err = (json.loads(exc.read().decode("utf-8", "replace") or "{}").get("error") or {}).get("message")
        except ValueError:
            err = None
        return None, (err or f"http_{exc.code}")[:160]
    except Exception as exc:  # noqa: BLE001 — network
        return None, str(exc)[:120]
    token = (body or {}).get("access_token") or ""
    return (token, None) if token else (None, "no_token")


def finish_link(code, waba_id, phone_id):
    """After the QR code is scanned: keep the key and the two ids, take the
    WhatsApp messages in, tie the app to the account, and ask Meta at once
    for the phone's contacts and old chats (each allowed once, within 24
    hours — asking now is asking in time). Returns a dict for the screen."""
    import re

    from app.models import Setting

    code = (code or "").strip()
    waba_id, phone_id = (waba_id or "").strip(), (phone_id or "").strip()
    if not code or len(code) > 2000 or not re.fullmatch(r"\d{5,25}", waba_id):
        return {"ok": False, "why": "bad_answer"}
    if phone_id and not re.fullmatch(r"\d{5,25}", phone_id):
        return {"ok": False, "why": "bad_answer"}
    app_id = (Setting.get("wa_meta_app_id", "") or "").strip()
    secret = app_secret()
    if not app_id or not secret:
        return {"ok": False, "why": "no_app_secret"}
    token, why = _trade_code(app_id, secret, code)
    if not token:
        return {"ok": False, "why": why}
    Setting.set("wa_cloud_token", token)
    Setting.set("wa_waba_id", waba_id)
    if phone_id:
        Setting.set("wa_cloud_phone_id", phone_id)
    Setting.set("wa_inbound_enabled", "1")
    # Sending goes the Cloud way — it only counts in «automatic»; «manual»
    # stays click-to-send whatever this says (whatsapp.resolve_provider).
    Setting.set("wa_provider", "cloud_api")
    db.session.commit()
    out = {"ok": True, "subscribed": subscribe_app(waba_id)[0]}
    for kind in SYNC_KEYS:
        out[kind] = sync(kind)[0] if phone_id or Setting.get("wa_cloud_phone_id", "") else False
    return out
