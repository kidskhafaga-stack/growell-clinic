"""The clinic's number on the WhatsApp Business app **and** in the program
(Meta's «coexistence», CONNECTHUB_PLAN.md §13).

What must hold:

* what reception sends from the phone is filed as the clinic's own message
  on that family's conversation, once, whichever way it came;
* the old chats come in once, each message the right way round, quietly
  (no away-reply, no survey answer), and never twice;
* the phone's contacts are counted, never turned into patients;
* «اسحب» asks Meta once only, and needs the Cloud key;
* the linking page on the relay is offered only when its two ids are set.
"""
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

CLINIC = "201000000099"
MOTHER = "201000000001"


def _wrap(field, value):
    value = dict(value, messaging_product="whatsapp",
                 metadata={"display_phone_number": CLINIC, "phone_number_id": "555"})
    return {"object": "whatsapp_business_account",
            "entry": [{"id": "1", "changes": [{"field": field, "value": value}]}]}


def _echo(wamid, text):
    return _wrap("smb_message_echoes", {"message_echoes": [
        {"from": CLINIC, "to": MOTHER, "id": wamid, "timestamp": "1786300000",
         "type": "text", "text": {"body": text}}]})


@pytest.fixture()
def family(clinic):
    with clinic["app"].app_context():
        from app.models import Family, Parent, Patient
        db = clinic["db"]
        fam = Family(family_name="عائلة التجربة")
        db.session.add(fam)
        db.session.flush()
        db.session.add(Parent(family_id=fam.id, full_name="الأم", relation="mother",
                              phone="01000000001"))
        child = Patient(patient_number="C1", full_name="طفل التجربة", gender="male",
                        date_of_birth=date(2022, 1, 1), family_id=fam.id)
        db.session.add(child)
        db.session.commit()
        clinic["child_id"] = child.id
    return clinic


def _rows(**kw):
    from app.models import MessageLog
    return MessageLog.query.filter_by(**kw).order_by(MessageLog.id).all()


def test_what_reception_sends_from_the_phone_is_on_the_conversation(family):
    from app.utils import wa_coexist
    with family["app"].app_context():
        assert wa_coexist.take(_echo("wamid.E1", "ميعادكم بكرة الساعة ٥"))["echoes"] == 1
        family["db"].session.commit()
        (row,) = _rows(provider_msg_id="wamid.E1")
        assert row.direction == "out" and row.body == "ميعادكم بكرة الساعة ٥"
        assert row.patient_id == family["child_id"]
        assert row.template_type == wa_coexist.ECHO
        # Meta delivers again when unsure: still one message.
        assert wa_coexist.take(_echo("wamid.E1", "ميعادكم بكرة الساعة ٥"))["echoes"] == 0
        assert len(_rows(provider_msg_id="wamid.E1")) == 1


def test_a_deleted_message_on_the_phone_files_nothing(family):
    from app.utils import wa_coexist
    payload = _wrap("smb_message_echoes", {"message_echoes": [
        {"from": CLINIC, "to": MOTHER, "id": "wamid.R1", "timestamp": "1786300000",
         "type": "revoke", "revoke": {"original_message_id": "wamid.E1"}}]})
    with family["app"].app_context():
        assert wa_coexist.take(payload)["echoes"] == 0
        assert _rows(provider_msg_id="wamid.R1") == []


def _history(*messages):
    return _wrap("history", {"history": [{
        "metadata": {"phase": 0, "chunk_order": 1, "progress": 100},
        "threads": [{"id": MOTHER, "context": {"wa_id": MOTHER}, "messages": list(messages)}]}]})


def test_the_old_chats_come_in_once_each_the_right_way_round(family):
    from app.utils import wa_coexist
    payload = _history(
        {"from": MOTHER, "from_user_id": "EG.1", "id": "wamid.H1", "timestamp": "1780000000",
         "type": "text", "text": {"body": "عايزة أحجز"}, "history_context": {"status": "READ"}},
        {"from": CLINIC, "id": "wamid.H2", "timestamp": "1780000100",
         "type": "text", "text": {"body": "تمام، بكرة ٥"}, "history_context": {"status": "DELIVERED"}},
        {"from": MOTHER, "from_user_id": "EG.1", "id": "wamid.H3", "timestamp": "1780000200",
         "type": "image", "image": {"caption": ""}})
    with family["app"].app_context():
        assert wa_coexist.take(payload)["history"] == 3
        family["db"].session.commit()
        h1, h2, h3 = (_rows(provider_msg_id=w)[0] for w in ("wamid.H1", "wamid.H2", "wamid.H3"))
        assert (h1.direction, h1.status) == ("in", "received")
        assert (h2.direction, h2.status) == ("out", "delivered")
        assert h3.body == "[image]"
        assert h1.created_at.year == 2026 and h1.created_at < h2.created_at
        assert {h1.patient_id, h2.patient_id} == {family["child_id"]}
        # The same chunk again — Meta may resend it — adds nothing.
        assert wa_coexist.take(payload)["history"] == 0


def test_an_old_message_already_filed_is_not_filed_again(family):
    """The live webhook took it first; the history brings it again."""
    from app.models import MessageLog
    from app.utils import wa_coexist
    with family["app"].app_context():
        family["db"].session.add(MessageLog(direction="in", provider="cloud_api", to_phone=MOTHER,
                                            body="عايزة أحجز", status="received",
                                            provider_msg_id="wamid.H1"))
        family["db"].session.commit()
        payload = _history({"from": MOTHER, "from_user_id": "EG.1", "id": "wamid.H1",
                            "timestamp": "1780000000", "type": "text", "text": {"body": "عايزة أحجز"}})
        assert wa_coexist.take(payload)["history"] == 0


def test_the_old_chats_send_no_away_reply_and_no_survey_answer(family, monkeypatch):
    from app.utils import inbound, wa_coexist
    monkeypatch.setattr(inbound, "handle_inbound",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("routed")))
    with family["app"].app_context():
        wa_coexist.take(_history({"from": MOTHER, "from_user_id": "EG.1", "id": "wamid.H9",
                                  "timestamp": "1780000000", "type": "text", "text": {"body": "5"}}))


def test_the_phones_contacts_are_counted_not_made_patients(family):
    from app.models import Patient
    from app.utils import wa_coexist
    payload = _wrap("smb_app_state_sync", {"state_sync": [
        {"type": "contact", "contact": {"full_name": "شخص جديد", "phone_number": "201000000077"},
         "action": "add", "metadata": {"timestamp": "1786300000"}}]})
    with family["app"].app_context():
        before = Patient.query.count()
        assert wa_coexist.take(payload)["contacts"] == 1
        assert Patient.query.count() == before


def test_the_relay_hands_these_on(family, monkeypatch):
    """Through the relay the echo arrives with the same signature check."""
    import hashlib
    import hmac

    from app.utils import wa_relay
    monkeypatch.setenv("WA_RELAY_URL", "https://wa.example.workers.dev")
    monkeypatch.setenv("WA_RELAY_KEY", "k" * 40)
    raw = json.dumps(_echo("wamid.E7", "أهلاً")).encode()
    sig = "sha256=" + hmac.new(b"secret-x", raw, hashlib.sha256).hexdigest()
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("wa_inbound_enabled", "1")
        Setting.set("wa_meta_app_secret", "secret-x")
        assert wa_relay.take_meta(raw, sig) == "ok"
        family["db"].session.commit()
        assert _rows(provider_msg_id="wamid.E7")[0].direction == "out"
        assert wa_relay.take_meta(raw, "sha256=" + "0" * 64) == "forged"


def test_asking_meta_for_the_old_chats_is_once_only(family, monkeypatch):
    from app.utils import wa_coexist, whatsapp
    calls = []
    monkeypatch.setattr(whatsapp, "_post_json",
                        lambda url, payload, headers, timeout=12: calls.append((url, payload)) or (200, "{}"))
    with family["app"].app_context():
        from app.models import Setting
        assert wa_coexist.sync("history") == (False, "cloud_not_configured")
        Setting.set("wa_cloud_token", "tok")
        Setting.set("wa_cloud_phone_id", "555")
        assert wa_coexist.sync("history") == (True, None)
        assert calls[0][0].endswith("/555/smb_app_data")
        assert calls[0][1] == {"messaging_product": "whatsapp", "sync_type": "history"}
        assert wa_coexist.sync("history") == (False, "already")
        assert len(calls) == 1
        assert wa_coexist.sync("smb_app_state_sync") == (True, None)
        assert wa_coexist.sync("nonsense") == (False, "unknown")


def test_meta_refusing_says_why_and_can_be_tried_again(family, monkeypatch):
    import io
    import urllib.error

    from app.utils import wa_coexist, whatsapp

    def refuse(url, payload, headers, timeout=12):
        raise urllib.error.HTTPError(url, 400, "Bad", {}, io.BytesIO(
            b'{"error":{"message":"History sync not available"}}'))
    monkeypatch.setattr(whatsapp, "_post_json", refuse)
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("wa_cloud_token", "tok")
        Setting.set("wa_cloud_phone_id", "555")
        assert wa_coexist.sync("history") == (False, "History sync not available")
        assert not Setting.get("wa_coexist_history_at", "")


def test_subscribing_the_app_needs_a_real_account_id(family, monkeypatch):
    from app.utils import wa_coexist, whatsapp
    calls = []
    monkeypatch.setattr(whatsapp, "_post_json",
                        lambda url, payload, headers, timeout=12: calls.append(url) or (200, "{}"))
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("wa_cloud_token", "tok")
        assert wa_coexist.subscribe_app("../me") == (False, "bad_waba")
        assert wa_coexist.subscribe_app("1234567890") == (True, None)
        assert calls == [f"https://graph.facebook.com/{whatsapp.GRAPH_VERSION}/1234567890/subscribed_apps"]


def test_the_screen_offers_the_link_only_when_ready(family, monkeypatch):
    admin_client = family["sign_in"]()
    page = admin_client.get("/messages/occasions").get_data(as_text=True)
    assert "data-coexist" in page and "data-coexist-not-ready" in page
    assert "data-coexist-connect" not in page
    monkeypatch.setenv("WA_RELAY_URL", "https://wa.example.workers.dev")
    monkeypatch.setenv("WA_RELAY_KEY", "k" * 40)
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("wa_meta_app_id", "123456789")
        Setting.set("wa_signup_config_id", "987654321")
        family["db"].session.commit()
    page = admin_client.get("/messages/occasions").get_data(as_text=True)
    assert "https://wa.example.workers.dev/connect?app=123456789&amp;config=987654321" in page


def test_the_buttons_are_for_the_admin_only_and_post_only(family):
    admin_client = family["sign_in"]()
    assert admin_client.get("/messages/connection/coexist").status_code == 405
    r = admin_client.post("/messages/connection/coexist", data={"action": "history"})
    assert r.status_code == 302 and r.headers["Location"].endswith("#coexist")
    assert admin_client.post("/messages/connection/coexist", data={"action": "x"}).status_code == 400


# --------------------------------------------- «اربط الواتساب», one press
def _fake_meta(monkeypatch, token="EAAG-linked", fail=None):
    """Meta's code-for-key trade, and the two calls that follow it."""
    from app.utils import wa_coexist, whatsapp
    traded, posted = [], []

    def trade(app_id, secret, code):
        traded.append((app_id, secret, code))
        return (None, fail) if fail else (token, None)
    monkeypatch.setattr(wa_coexist, "_trade_code", trade)
    monkeypatch.setattr(whatsapp, "_post_json",
                        lambda url, payload, headers, timeout=12: posted.append((url, headers)) or (200, "{}"))
    return traded, posted


def test_one_press_links_the_number_and_asks_for_the_old_chats(family, monkeypatch):
    from app.utils import wa_coexist
    traded, posted = _fake_meta(monkeypatch)
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("wa_meta_app_id", "123456789")
        Setting.set("meta_app_secret", "s" * 32)        # written once, for Facebook
        out = wa_coexist.finish_link("CODE-1", "433509537493090", "2269744523140310")
        assert out == {"ok": True, "subscribed": True, "smb_app_state_sync": True, "history": True}
        assert traded == [("123456789", "s" * 32, "CODE-1")]
        assert Setting.get("wa_cloud_token") == "EAAG-linked"
        assert Setting.get("wa_waba_id") == "433509537493090"
        assert Setting.get("wa_cloud_phone_id") == "2269744523140310"
        assert Setting.get("wa_inbound_enabled") == "1"
        assert Setting.get("wa_provider") == "cloud_api"
        assert Setting.get("wa_coexist_history_at") and Setting.get("wa_coexist_contacts_at")
        urls = [u for u, _ in posted]
        assert any(u.endswith("/433509537493090/subscribed_apps") for u in urls)
        assert sum(u.endswith("/2269744523140310/smb_app_data") for u in urls) == 2
        assert all(h["Authorization"] == "Bearer EAAG-linked" for _, h in posted)


def test_linking_needs_the_app_secret_and_keeps_nothing_on_a_refusal(family, monkeypatch):
    from app.utils import wa_coexist
    traded, _ = _fake_meta(monkeypatch, fail="Invalid verification code")
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("wa_meta_app_id", "123456789")
        assert wa_coexist.finish_link("C", "433509537493090", "1") == {"ok": False, "why": "bad_answer"}
        assert wa_coexist.finish_link("C", "433509537493090", "22697445") == {"ok": False, "why": "no_app_secret"}
        assert traded == []
        Setting.set("wa_meta_app_secret", "w" * 32)
        assert wa_coexist.finish_link("C", "433509537493090", "22697445") == {
            "ok": False, "why": "Invalid verification code"}
        assert traded[0][1] == "w" * 32                  # WhatsApp's own box first
        assert not Setting.get("wa_cloud_token", "") and Setting.get("wa_inbound_enabled", "0") != "1"
        assert wa_coexist.finish_link("", "433509537493090", "22697445")["why"] == "bad_answer"
        assert wa_coexist.finish_link("C", "../me", "22697445")["why"] == "bad_answer"


def test_the_whatsapp_relay_proves_with_the_facebook_secret_when_its_own_is_empty(family):
    import hashlib
    import hmac

    from app.utils import wa_relay
    raw = json.dumps(_echo("wamid.S1", "تمام")).encode()
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("meta_app_secret", "f" * 32)
        Setting.set("wa_inbound_enabled", "1")
        sig = "sha256=" + hmac.new(b"f" * 32, raw, hashlib.sha256).hexdigest()
        assert wa_relay.take_meta(raw, sig) == "ok"


def test_the_link_button_opens_the_qr_window_and_finishes_here(family, monkeypatch):
    monkeypatch.setenv("WA_RELAY_URL", "https://wa.example.workers.dev")
    monkeypatch.setenv("WA_RELAY_KEY", "k" * 40)
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("wa_meta_app_id", "123456789")
        Setting.set("wa_signup_config_id", "987654321")
        family["db"].session.commit()
    admin_client = family["sign_in"]()
    page = admin_client.get("/messages/occasions").get_data(as_text=True)
    assert 'data-relay="https://wa.example.workers.dev"' in page
    assert 'data-finish="/messages/connection/coexist/finish"' in page
    assert "ev.origin !== btn.dataset.relay" in page and "'pp-wa-linked'" in page
    assert "&back=" in page


def test_the_finish_is_for_the_admin_only_and_post_only(family, monkeypatch):
    _fake_meta(monkeypatch)
    admin_client = family["sign_in"]()
    assert admin_client.get("/messages/connection/coexist/finish").status_code == 405
    r = admin_client.post("/messages/connection/coexist/finish", data={"code": "C", "waba_id": "x"})
    assert r.status_code == 200 and r.get_json() == {"ok": False, "why": "bad_answer"}
    desk = family["sign_in"]("desk")
    assert desk.post("/messages/connection/coexist/finish", data={}).status_code in (302, 403)


def test_metas_own_words_stay_in_the_log_not_on_the_screen(family, monkeypatch):
    """CodeQL on #742: an error's text must not reach the browser. The screen
    gets a fixed reason; Meta's (or the network's) words go to the activity log."""
    _fake_meta(monkeypatch, fail="Traceback: secret internals")
    with family["app"].app_context():
        from app.models import Setting
        Setting.set("wa_meta_app_id", "123456789")
        Setting.set("wa_meta_app_secret", "w" * 32)
        family["db"].session.commit()
    r = family["sign_in"]().post("/messages/connection/coexist/finish",
                                 data={"code": "C", "waba_id": "433509537493090",
                                       "phone_number_id": "22697445"})
    assert r.get_json() == {"ok": False, "why": "link_failed"}
    assert "Traceback" not in r.get_data(as_text=True)
    with family["app"].app_context():
        from app.models import ActivityLog
        row = ActivityLog.query.filter_by(action="wa.coexist.link_failed").first()
        assert row is not None and "Traceback" in (row.detail or "")


def test_a_linked_number_reads_connected_on_the_channels_screen(family):
    from app.utils import channels
    with family["app"].app_context():
        from app.models import Setting
        assert channels.connection("whatsapp") == "link"
        Setting.set("wa_provider", "cloud_api")        # what the screen and the link save
        Setting.set("wa_cloud_token", "tok")
        Setting.set("wa_cloud_phone_id", "555")
        assert channels.connection("whatsapp") == "connected"
