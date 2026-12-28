"""WhatsApp Cloud without a public address: the relay on Cloudflare
(CONNECTHUB_PLAN.md §14, ``outside/wa``).

The program lives inside the clinic, and Meta can only deliver to an
address on the internet. Until now that meant a tunnel and
``wa_public_base_url`` — which a clinic like Dr. Ahmed's does not have, so
replies, incoming messages and «delivered / read» never arrived. The owner,
27 Dec 2026: «عن طريق Cloudflare يبقى امن لان لو سيفر مقفول اكيد كلاود فلير
لما يفتح السيفر هيبعت على طول».

So Meta delivers to the relay, which keeps each delivery **untouched** — the
raw bytes and Meta's signature — and the program collects them from the
screens' heartbeat, every minute. Each one is then proved here exactly as a
direct delivery is (``webhook_auth.meta_signature_ok``, the App Secret in the
program's own settings) and goes the same way as one (``take_meta``). The
relay never holds the WhatsApp key or the App Secret; a delivery nobody
signed is thrown away here. With the program off, deliveries wait there and
arrive as soon as it opens.

``clinic.env`` holds the relay's address and the key it knows the program by::

    WA_RELAY_URL=https://<the relay's address>
    WA_RELAY_KEY=<the same key the owner put on the relay as WA_RELAY_KEY>
"""
import base64
import hashlib
import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from app.extensions import db

ENV_URL = "WA_RELAY_URL"
ENV_KEY = "WA_RELAY_KEY"
USER_AGENT = "PediaPro"
TIMEOUT = 20
PULL_MINUTES = 1
LAST_KEY = "wa_relay_last_pull"
SENT_KEY = "wa_relay_word_sent"


class RelayError(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def base_url():
    url = (os.environ.get(ENV_URL) or "").strip().rstrip("/")
    return url if url.startswith("https://") else None


def key():
    return (os.environ.get(ENV_KEY) or "").strip() or None


def configured():
    return bool(base_url() and key())


def meta_url():
    """The address to give Meta, when the relay is set."""
    return f"{base_url()}/meta" if configured() else None


def _call(method, path, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(
        f"{base_url()}{path}", data=body, method=method,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key()}",
                 # Cloudflare refuses Python's own name (error 1010).
                 "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raise RelayError("key_mismatch" if exc.code == 401 else "unreachable") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RelayError("unreachable") from exc


# ------------------------------------------------------- one delivery
def take_meta(raw, signature):
    """One delivery from Meta, direct or through the relay. Returns
    ``"forged"`` (not signed with the clinic's App Secret — nothing read),
    ``"off"`` (receiving switched off) or ``"ok"``. The caller commits."""
    from app.models import Setting
    from app.utils import inbound
    from app.utils.webhook_auth import meta_signature_ok

    try:
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except (ValueError, UnicodeDecodeError, AttributeError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    # Messenger and Instagram come the same way (CONNECTHUB_PLAN.md §14): the
    # kind is only read to choose which secret proves it — nothing is taken
    # before the signature holds.
    if payload.get("object") in ("page", "instagram"):
        return _take_social(raw, signature, payload)
    from app.utils.wa_coexist import app_secret
    if not meta_signature_ok(raw, signature, app_secret()):
        return "forged"
    if Setting.get("wa_inbound_enabled", "0") != "1":
        return "off"
    for item in inbound.normalize_meta(payload):
        inbound.handle_inbound(item, "cloud_api")
    # The same delivery carries the receipts for what the clinic sent.
    for item in inbound.normalize_meta_statuses(payload):
        inbound.apply_status(item)
    # The number on the phone app too: what reception sends from the phone,
    # and the old chats once asked for (``utils/wa_coexist``).
    from app.utils import wa_coexist
    wa_coexist.take(payload)
    return "ok"


def _take_social(raw, signature, payload):
    """A Page (Messenger) or Instagram delivery, proved with the Page app's
    secret — or the WhatsApp one, when the clinic uses one Meta app for all
    three — and filed as ``/webhooks/social`` files it."""
    from app.models import Setting
    from app.utils import channels, social, social_inbound
    from app.utils.webhook_auth import meta_signature_ok

    secrets_ = {(Setting.get(k, "") or "").strip()
                for k in ("meta_app_secret", "wa_meta_app_secret")} - {""}
    if not any(meta_signature_ok(raw, signature, s) for s in secrets_):
        return "forged"
    channel = "messenger" if payload.get("object") == "page" else "instagram"
    if channel not in channels.enabled():
        return "off"
    for item in social.parse_meta(payload):
        social_inbound.receive(item)
    return "ok"


# ----------------------------------------------------------- the moves
def _words():
    """Every handshake word Meta may ask the relay for: WhatsApp's, and the
    Page app's (Messenger and Instagram)."""
    from app.models import Setting

    out = []
    for k in ("wa_meta_verify_token", "meta_verify_token"):
        w = (Setting.get(k, "") or "").strip()
        if w and w not in out:
            out.append(w)
    return out


def send_word():
    """Give the relay the handshake word Meta will ask for — the program's
    own «verify token» — whenever it changed. The word is not the App
    Secret and not the WhatsApp key."""
    from app.models import Setting

    words = _words()
    stamp = hashlib.sha256("\n".join(words).encode()).hexdigest()
    if Setting.get(SENT_KEY, "") == stamp:
        return False
    _call("PUT", "/api/config", {"verify_token": words[0] if words else "",
                                 "verify_tokens": words})
    Setting.set(SENT_KEY, stamp)
    db.session.commit()
    return True


def pull():
    """Collect what waits on the relay, prove and take each, then clear them
    there. Returns {"taken", "forged", "off"}. Raises ``RelayError``."""
    if not configured():
        raise RelayError("not_configured")
    send_word()
    counts = {"taken": 0, "forged": 0, "off": 0}
    for _ in range(10):                       # up to 2,000 at one go
        got = _call("GET", "/api/events")
        events = got.get("events") or []
        if not events:
            break
        done = []
        for ev in events:
            try:
                raw = base64.b64decode(ev.get("body") or "", validate=True)
            except ValueError:
                raw = None
            verdict = take_meta(raw, ev.get("sig")) if raw is not None else "forged"
            counts["taken" if verdict == "ok" else verdict] += 1
            done.append(ev.get("id"))
        db.session.commit()                   # kept here first …
        _call("POST", "/api/events/done", {"ids": done})   # … only then cleared there
        if not got.get("more"):
            break
    if counts["taken"]:
        # The bell keeps its list for a minute and a half; a message just
        # collected is counted on the next look, not after that.
        from app.utils import notifications
        notifications.invalidate()
        # A photo a family sent on Messenger or Instagram is fetched once
        # its message is kept (``utils/social_media``), as /webhooks/social does.
        try:
            from app.utils import social_media
            social_media.fetch_pending()
        except Exception:  # noqa: BLE001 — a file never costs a message
            db.session.rollback()
    return counts


def maybe_pull(min_gap_minutes=PULL_MINUTES):
    """From the screens' heartbeat: at most once a minute, the turn taken
    with ``Setting.swap`` as the WhatsApp queue's is. Never raises."""
    from app.models import Setting

    if not configured():
        return None
    try:
        now = datetime.utcnow()
        last = Setting._read(LAST_KEY)
        if last:
            try:
                if now - datetime.fromisoformat(last) < timedelta(minutes=min_gap_minutes):
                    return None
            except ValueError:
                pass
        if not Setting.swap(LAST_KEY, last, now.isoformat()):
            db.session.rollback()
            return None
        db.session.commit()
        return pull()
    except Exception:  # noqa: BLE001 — a heartbeat never breaks a screen
        db.session.rollback()
        return None


def status():
    """For the settings screen: set or not, and what waits there."""
    if not configured():
        return {"configured": False}
    try:
        got = _call("GET", "/api/ping")
        return {"configured": True, "ok": True, "waiting": got.get("waiting", 0)}
    except RelayError as exc:
        return {"configured": True, "ok": False, "reason": exc.reason}
