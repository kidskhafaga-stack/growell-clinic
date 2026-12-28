"""The bell moves without a reload, and «a new message arrived» shows.

Once a minute every open page asks ``/beat``: the bell's count for this
person and the messages nobody opened. It also does what the day board's
refresh does after answering — so a message waiting on the Cloudflare relay
is collected wherever the program is open, not only while the day board or
the till is.
"""
import json
from datetime import datetime


def _inbound(db, body="hi"):
    from app.models import MessageLog

    db.session.add(MessageLog(to_phone="psid-1", body=body, provider="messenger",
                              direction="in", status="received",
                              sent_at=datetime.utcnow()))
    db.session.commit()


def test_the_beat_answers_only_someone_signed_in(clinic):
    anon = clinic["app"].test_client()
    r = anon.get("/beat")
    assert r.status_code in (302, 401)


def test_the_beat_counts_the_bell_and_the_unread_messages(clinic):
    boss = clinic["sign_in"]("boss")
    first = boss.get("/beat").get_json()
    assert first["unread"] == 0
    with clinic["app"].app_context():
        _inbound(clinic["db"])
        from app.utils import notifications
        notifications.invalidate()
    after = boss.get("/beat")
    assert after.headers["Cache-Control"] == "no-store"
    got = after.get_json()
    assert got["unread"] == 1
    assert got["bell"] >= 1           # «رسالة جديدة» is in the bell too


def test_someone_without_the_inbox_is_not_told_of_messages(clinic):
    with clinic["app"].app_context():
        _inbound(clinic["db"])
    doc = clinic["sign_in"]("doc")    # a doctor has no customer-service module
    assert doc.get("/beat").get_json()["unread"] == 0


def test_every_page_carries_the_live_bell(clinic):
    page = clinic["sign_in"]("boss").get("/dashboard", follow_redirects=True)
    html = page.get_data(as_text=True)
    assert "data-bell" in html and "/beat" in html
    assert "data-new-message" in html            # the notice
    # Written into the script with ``tojson``, which escapes the Arabic.
    assert json.dumps("وصلت رسالة جديدة") in html


def test_a_message_collected_from_the_relay_is_on_the_next_look(clinic, monkeypatch):
    from app.utils import notifications, wa_relay

    with clinic["app"].app_context():
        notifications._CACHE.update({"at": 9e12, "data": []})   # a warm, empty bell
        monkeypatch.setattr(wa_relay, "configured", lambda: True)
        monkeypatch.setattr(wa_relay, "send_word", lambda: False)
        monkeypatch.setattr(wa_relay, "take_meta", lambda raw, sig: "ok")
        calls = []

        def fake_call(method, path, payload=None):
            calls.append(path)
            if path == "/api/events":
                return {"events": [{"id": 1, "body": "e30=", "sig": "x"}]}
            return {}

        monkeypatch.setattr(wa_relay, "_call", fake_call)
        assert wa_relay.pull()["taken"] == 1
        assert notifications._CACHE["data"] is None              # counted afresh
        assert "/api/events/done" in calls


def test_the_guide_says_the_bell_moves_by_itself():
    from app.utils import handbook

    text = repr(handbook.__dict__)
    assert "الجرس بيتحدّث لوحده" in text
