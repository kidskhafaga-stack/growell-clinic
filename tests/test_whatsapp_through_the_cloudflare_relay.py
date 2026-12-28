"""WhatsApp Cloud without a public address (CONNECTHUB_PLAN.md §14).

Meta can only deliver to the internet; the program lives inside the clinic.
The relay (``outside/wa``) keeps each delivery as it came — bytes and
signature — and the program collects it. What must hold:

* a delivery is proved **here**, with the App Secret the relay never sees;
* a forged one is cleared from the relay but writes nothing;
* it is kept here **before** it is cleared there;
* the address Meta is given is the relay's once it is set;
* the heartbeat collects at most once a minute and never breaks a screen.
"""
import base64
import hashlib
import hmac
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

WAMID = "wamid.HBgLMjAxMDAwMDAwMDkVAgARGBI5QUY5"
SECRET = "app-secret-of-the-clinic"


def _receipt(status):
    return {"entry": [{"changes": [{"value": {"statuses": [
        {"id": WAMID, "status": status, "timestamp": "1786300000", "recipient_id": "201000000009"}]}}]}]}


def _event(payload, secret=SECRET, eid="0000000001aaaaaaaaaaaa"):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return {"id": eid, "at": "2026-12-27T22:00:00Z", "sig": sig, "body": base64.b64encode(raw).decode()}


class FakeRelay:
    def __init__(self, events=()):
        self.events = list(events)
        self.calls = []
        self.word = None

    def __call__(self, method, path, payload=None):
        self.calls.append((method, path))
        if path == "/api/config":
            self.word = payload["verify_token"]
            return {"ok": True}
        if path == "/api/events":
            return {"ok": True, "events": list(self.events), "more": False}
        if path == "/api/events/done":
            self.events = [e for e in self.events if e["id"] not in payload["ids"]]
            return {"ok": True}
        if path == "/api/ping":
            return {"ok": True, "waiting": len(self.events)}
        raise AssertionError(path)


@pytest.fixture()
def relay(clinic, monkeypatch):
    monkeypatch.setenv("WA_RELAY_URL", "https://wa.example.workers.dev")
    monkeypatch.setenv("WA_RELAY_KEY", "k" * 40)
    with clinic["app"].app_context():
        from app.models import MessageLog, Setting
        Setting.set("wa_inbound_enabled", "1")
        Setting.set("wa_meta_app_secret", SECRET)
        Setting.set("wa_meta_verify_token", "the-word")
        clinic["db"].session.add(MessageLog(
            to_phone="201000000009", body="تذكير", provider="cloud_api", direction="out",
            status="sent", provider_msg_id=WAMID, template_type="appointment_reminder"))
        clinic["db"].session.commit()
    return clinic


def _status(clinic):
    from app.models import MessageLog
    return MessageLog.query.filter_by(provider_msg_id=WAMID).first().status


def test_a_receipt_through_the_relay_reaches_the_message(relay, monkeypatch):
    from app.utils import wa_relay
    fake = FakeRelay([_event(_receipt("delivered"))])
    monkeypatch.setattr(wa_relay, "_call", fake)
    with relay["app"].app_context():
        assert wa_relay.pull() == {"taken": 1, "forged": 0, "off": 0}
        assert _status(relay) == "delivered"
    assert fake.events == []                                 # cleared there
    assert fake.word == "the-word"                           # Meta's handshake word sent


def test_a_forged_delivery_is_cleared_and_writes_nothing(relay, monkeypatch):
    from app.utils import wa_relay
    fake = FakeRelay([_event(_receipt("read"), secret="somebody-else")])
    monkeypatch.setattr(wa_relay, "_call", fake)
    with relay["app"].app_context():
        assert wa_relay.pull()["forged"] == 1
        assert _status(relay) == "sent"
    assert fake.events == []


def test_kept_here_before_it_is_cleared_there(relay, monkeypatch):
    """If the program dies between the two, Meta's message is not lost."""
    from app.utils import wa_relay
    fake = FakeRelay([_event(_receipt("delivered"))])
    order = []
    real_commit = relay["db"].session.commit

    def call(method, path, payload=None):
        order.append(path)
        return fake(method, path, payload)

    def commit():
        order.append("commit")
        real_commit()

    monkeypatch.setattr(wa_relay, "_call", call)
    with relay["app"].app_context():
        monkeypatch.setattr(relay["db"].session, "commit", commit)
        wa_relay.pull()
    assert order.index("commit", order.index("/api/events")) < order.index("/api/events/done")


def test_receiving_off_takes_nothing(relay, monkeypatch):
    from app.utils import wa_relay
    fake = FakeRelay([_event(_receipt("delivered"))])
    monkeypatch.setattr(wa_relay, "_call", fake)
    with relay["app"].app_context():
        from app.models import Setting
        Setting.set("wa_inbound_enabled", "0")
        relay["db"].session.commit()
        assert wa_relay.pull()["off"] == 1
        assert _status(relay) == "sent"


def test_the_handshake_word_is_sent_once_until_it_changes(relay, monkeypatch):
    from app.utils import wa_relay
    fake = FakeRelay()
    monkeypatch.setattr(wa_relay, "_call", fake)
    with relay["app"].app_context():
        assert wa_relay.send_word() is True
        assert wa_relay.send_word() is False
        from app.models import Setting
        Setting.set("wa_meta_verify_token", "a-new-word")
        assert wa_relay.send_word() is True
    assert fake.word == "a-new-word"


def test_the_address_given_to_meta_is_the_relays(relay):
    from app.utils import wa_connect
    with relay["app"].app_context():
        assert wa_connect.meta_url() == "https://wa.example.workers.dev/meta"


def test_without_the_relay_the_address_is_the_clinics_own(clinic, monkeypatch):
    monkeypatch.delenv("WA_RELAY_URL", raising=False)
    monkeypatch.delenv("WA_RELAY_KEY", raising=False)
    from app.utils import wa_connect
    with clinic["app"].app_context():
        from app.models import Setting
        Setting.set("wa_public_base_url", "https://clinic.example")
        assert wa_connect.meta_url() == "https://clinic.example/wa/webhook/meta"


def test_the_heartbeat_collects_at_most_once_a_minute_and_never_raises(relay, monkeypatch):
    from app.utils import wa_relay
    calls = []

    def boom():
        calls.append(1)
        raise wa_relay.RelayError("unreachable")

    monkeypatch.setattr(wa_relay, "pull", boom)
    with relay["app"].app_context():
        assert wa_relay.maybe_pull() is None
        assert wa_relay.maybe_pull() is None
    assert calls == [1]


def test_the_direct_webhook_still_works_the_same_way(relay):
    payload = json.dumps(_receipt("read")).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), payload, hashlib.sha256).hexdigest()
    client = relay["app"].test_client()
    assert client.post("/wa/webhook/meta", data=payload, content_type="application/json",
                       headers={"X-Hub-Signature-256": "sha256=" + "0" * 64}).status_code == 403
    assert client.post("/wa/webhook/meta", data=payload, content_type="application/json",
                       headers={"X-Hub-Signature-256": sig}).status_code == 200
    with relay["app"].app_context():
        assert _status(relay) == "read"


def test_the_relay_holds_no_whatsapp_key_and_no_app_secret():
    src = open(os.path.join(os.path.dirname(__file__), "..", "outside", "wa", "worker.js"), encoding="utf-8").read()
    for word in ("access_token", "app_secret", "APP_SECRET", "graph.facebook.com"):
        assert word not in src


@pytest.mark.skipif(__import__("shutil").which("node") is None, reason="node is not installed")
def test_the_relay_with_an_in_memory_store():
    import subprocess
    here = os.path.join(os.path.dirname(__file__), "..", "outside", "wa")
    out = subprocess.run(["node", os.path.join(here, "test", "worker.test.mjs")],
                         cwd=here, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "wa relay: ok" in out.stdout


def test_the_screen_gives_meta_the_relays_address(relay):
    html = relay["sign_in"]().get("/messages/occasions").get_data(as_text=True)
    assert "https://wa.example.workers.dev/meta" in html
    assert "data-relay-on" in html
