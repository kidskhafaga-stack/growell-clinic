"""Meta's answer on a waiting template is read back by itself, and put in the
bell («قوالب الرسائل هل اتبعتت لميتا … وياريت تتابع الموضوع ده», the owner,
28 Dec 2026).

Sending stays a person's press. What happens by itself is the reading back:
while any template waits, at most every half hour, and the approved and
rejected ones are said in the bell until somebody opens the card. Meta is a
fake here, as in ``test_meta_templates_from_the_program``.
"""
from datetime import datetime, timedelta

import pytest

from tests.test_meta_templates_from_the_program import _body, _connect, meta  # noqa: F401


def _sent(clinic, meta, kind="appointment_reminder"):  # noqa: F811
    _connect(clinic)
    _body(clinic, kind, "أهلاً، موعد {patient} يوم {date}. مستنيينكم")
    boss = clinic["sign_in"]("boss")
    boss.post("/messages/connection/meta-templates", data={"kind": kind})
    return boss


def _follow(clinic, now=None):
    from app.utils import wa_meta_templates as wmt
    with clinic["app"].app_context():
        return wmt.maybe_follow(now=now)


def _bell_keys(clinic):
    from app.models import User
    from app.utils import notifications
    with clinic["app"].app_context():
        notifications.invalidate()
        boss = User.query.filter_by(username="boss").first()
        return {n["key"] for n in notifications.get_notifications(boss)}


def test_nothing_waiting_asks_meta_nothing(clinic, meta):  # noqa: F811
    _connect(clinic)
    assert _follow(clinic) is None
    assert not [c for c in meta["calls"] if c[0] == "GET"]


def test_an_approval_is_read_back_by_itself_and_said_in_the_bell(clinic, meta):  # noqa: F811
    _sent(clinic, meta)
    meta["store"]["templates"]["pp_appointment_reminder"] = "APPROVED"
    posts = len([c for c in meta["calls"] if c[0] == "POST"])
    assert _follow(clinic) == {"approved": ["appointment_reminder"], "rejected": []}
    assert len([c for c in meta["calls"] if c[0] == "POST"]) == posts, "a read, never a send"
    from app.utils import wa_templates
    with clinic["app"].app_context():
        assert wa_templates.for_type("appointment_reminder")["name"] == "pp_appointment_reminder"
    assert "wa_templates_approved" in _bell_keys(clinic)


def test_a_rejection_is_said_too(clinic, meta):  # noqa: F811
    _sent(clinic, meta)
    meta["store"]["templates"]["pp_appointment_reminder"] = "REJECTED"
    _follow(clinic)
    assert "wa_templates_rejected" in _bell_keys(clinic)


def test_it_asks_at_most_every_half_hour(clinic, meta):  # noqa: F811
    _sent(clinic, meta)
    now = datetime.utcnow()
    assert _follow(clinic, now) is not None            # still pending: asked, nothing new
    gets = len([c for c in meta["calls"] if c[0] == "GET"])
    assert _follow(clinic, now + timedelta(minutes=10)) is None
    assert len([c for c in meta["calls"] if c[0] == "GET"]) == gets
    assert _follow(clinic, now + timedelta(minutes=31)) is not None


def test_opening_the_card_clears_the_bell_and_shows_what_changed(clinic, meta):  # noqa: F811
    boss = _sent(clinic, meta)
    meta["store"]["templates"]["pp_appointment_reminder"] = "APPROVED"
    _follow(clinic)
    html = boss.get("/messages/occasions").get_data(as_text=True)
    assert "data-meta-news" in html
    assert "wa_templates_approved" not in _bell_keys(clinic)
    again = boss.get("/messages/occasions").get_data(as_text=True)
    assert "data-meta-news" not in again


def test_the_card_says_it_is_following_up(clinic, meta):  # noqa: F811
    boss = _sent(clinic, meta)
    html = boss.get("/messages/occasions").get_data(as_text=True)
    assert 'data-meta-following="1"' in html


@pytest.mark.parametrize("unused", [None])
def test_the_heartbeat_does_it(unused):
    import inspect

    from app.utils import heartbeat
    assert "wa_meta_templates.maybe_follow()" in inspect.getsource(heartbeat._beat)
