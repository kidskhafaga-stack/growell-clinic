"""Messenger and Instagram through the clinic's WhatsApp relay (§14).

The program is inside the clinic; Meta delivers only to the internet. The
relay already keeps WhatsApp deliveries for the program — the Page's and
Instagram's come to the same address and the same queue. What must hold:

* each is proved **here**, with the Page app's secret (or the WhatsApp
  app's, when the clinic uses one Meta app for all three) — a forged one
  writes nothing and is still cleared from the relay;
* a channel the clinic has not switched on is cleared and not filed;
* a message is filed once into the one inbox, as ``/webhooks/social`` does;
* both handshake words reach the relay, so either product's webhook opens;
* the screen gives Meta the relay's address once the relay is set.
"""
import base64
import hashlib
import hmac
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

PAGE_SECRET = "page-app-secret"
WA_SECRET = "whatsapp-app-secret"
PAGE_ID = "1122334455"


def _messenger(mid="m_1", text="عايزة أحجز لابني"):
    return {"object": "page", "entry": [{"id": PAGE_ID, "time": 1786300000000, "messaging": [{
        "sender": {"id": "9988776655"}, "recipient": {"id": PAGE_ID},
        "timestamp": 1786300000000, "message": {"mid": mid, "text": text}}]}]}


def _instagram(mid="ig_1"):
    return {"object": "instagram", "entry": [{"id": "17841400000000000", "time": 1786300000000, "messaging": [{
        "sender": {"id": "5566778899"}, "recipient": {"id": "17841400000000000"},
        "timestamp": 1786300000000, "message": {"mid": mid, "text": "سعر الكشف كام؟"}}]}]}


def _event(payload, secret, eid):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return {"id": eid, "at": "2026-12-28T00:00:00Z", "sig": sig, "body": base64.b64encode(raw).decode()}


class FakeRelay:
    def __init__(self, events=()):
        self.events = list(events)
        self.config = None

    def __call__(self, method, path, payload=None):
        if path == "/api/config":
            self.config = payload
            return {"ok": True}
        if path == "/api/events":
            return {"ok": True, "events": list(self.events), "more": False}
        if path == "/api/events/done":
            self.events = [e for e in self.events if e["id"] not in payload["ids"]]
            return {"ok": True}
        raise AssertionError(path)


@pytest.fixture()
def relay(clinic, monkeypatch):
    monkeypatch.setenv("WA_RELAY_URL", "https://wa.example.workers.dev")
    monkeypatch.setenv("WA_RELAY_KEY", "k" * 40)
    with clinic["app"].app_context():
        from app.models import Setting
        from app.utils import channels
        Setting.set("meta_app_secret", PAGE_SECRET)
        Setting.set("wa_meta_app_secret", WA_SECRET)
        Setting.set("meta_verify_token", "page-word")
        Setting.set("wa_meta_verify_token", "wa-word")
        Setting.set("wa_inbound_enabled", "1")
        channels.set_enabled(list(channels.DEFAULT_ENABLED) + ["messenger", "instagram"])
        clinic["db"].session.commit()
    return clinic


def _pull(clinic, monkeypatch, events):
    from app.utils import wa_relay
    fake = FakeRelay(events)
    monkeypatch.setattr(wa_relay, "_call", fake)
    with clinic["app"].app_context():
        got = wa_relay.pull()
    return got, fake


def _inbox(clinic, channel):
    from app.models import MessageLog
    with clinic["app"].app_context():
        return [(m.channel, m.body) for m in MessageLog.query.filter_by(direction="in", channel=channel).all()]


def test_a_messenger_message_is_filed_once(relay, monkeypatch):
    ev = _event(_messenger(), PAGE_SECRET, "0000000001aaaaaaaaaaaa")
    got, fake = _pull(relay, monkeypatch, [ev, dict(ev, id="0000000002aaaaaaaaaaaa")])
    assert got["taken"] == 2 and got["forged"] == 0
    assert _inbox(relay, "messenger") == [("messenger", "عايزة أحجز لابني")]
    assert fake.events == []


def test_instagram_comes_the_same_way(relay, monkeypatch):
    got, _ = _pull(relay, monkeypatch, [_event(_instagram(), PAGE_SECRET, "0000000003aaaaaaaaaaaa")])
    assert got["taken"] == 1
    assert _inbox(relay, "instagram") == [("instagram", "سعر الكشف كام؟")]


def test_one_meta_app_for_all_three(relay, monkeypatch):
    """Signed with the WhatsApp app's secret — the clinic's one Meta app."""
    got, _ = _pull(relay, monkeypatch, [_event(_messenger("m_2"), WA_SECRET, "0000000004aaaaaaaaaaaa")])
    assert got["taken"] == 1 and len(_inbox(relay, "messenger")) == 1


def test_a_forged_one_writes_nothing_and_is_cleared(relay, monkeypatch):
    got, fake = _pull(relay, monkeypatch, [_event(_messenger("m_3"), "someone-else", "0000000005aaaaaaaaaaaa")])
    assert got == {"taken": 0, "forged": 1, "off": 0}
    assert _inbox(relay, "messenger") == [] and fake.events == []


def test_a_channel_not_switched_on_is_not_filed(relay, monkeypatch):
    with relay["app"].app_context():
        from app.utils import channels
        channels.set_enabled(list(channels.DEFAULT_ENABLED) + ["messenger"])
        relay["db"].session.commit()
    got, fake = _pull(relay, monkeypatch, [_event(_instagram("ig_2"), PAGE_SECRET, "0000000006aaaaaaaaaaaa")])
    assert got["off"] == 1 and _inbox(relay, "instagram") == [] and fake.events == []


def test_whatsapp_still_proved_with_its_own_secret(relay, monkeypatch):
    """A WhatsApp delivery signed with the Page app's secret is not WhatsApp's."""
    wa = {"object": "whatsapp_business_account", "entry": [{"changes": []}]}
    got, _ = _pull(relay, monkeypatch, [_event(wa, PAGE_SECRET, "0000000007aaaaaaaaaaaa")])
    assert got["forged"] == 1


def test_both_handshake_words_reach_the_relay(relay, monkeypatch):
    _, fake = _pull(relay, monkeypatch, [])
    assert fake.config["verify_tokens"] == ["wa-word", "page-word"]
    assert fake.config["verify_token"] == "wa-word"


def test_the_screen_gives_meta_the_relays_address(relay):
    c = relay["sign_in"]("boss")
    page = c.get("/messages/channels").get_data(as_text=True)
    assert "https://wa.example.workers.dev/meta" in page
    assert "data-social-via-relay" in page


def test_the_worker_accepts_both_words():
    src = open(os.path.join(os.path.dirname(__file__), "..", "outside", "wa", "worker.js"), encoding="utf-8").read()
    assert "verify_tokens" in src and "verifyWords" in src
