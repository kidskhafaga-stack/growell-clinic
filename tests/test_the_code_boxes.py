"""The six code boxes on the second sign-in step.

They ask the server with ``fetch`` so they can fold into dots while it checks,
then show a tick or a shake. The check, the count of wrong codes and the login
are the same as the plain form's; only the answer is JSON. These tests hold
that: a right code signs in, a wrong one is counted and leaves no stale
«wrong code» for the next page, five wrong ones go back to the password with
the reason waiting there, and a browser without JavaScript is untouched.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

ASK = {"X-Twofa-Check": "1"}


@pytest.fixture()
def secured(clinic, tmp_path):
    from app.extensions import db
    from app.models import Setting, User

    app = clinic["app"]
    app.config["TWO_FACTOR_FOLDER"] = str(tmp_path)
    app.config["OWNER_LOCK_PATH"] = str(tmp_path / "owner.lock")
    with app.app_context():
        Setting.set("two_factor_required", "owner_admins_doctors")
        Setting.set("facility_configured", "1")
        db.session.get(User, clinic["ids"]["admin"]).is_super_admin = True
        db.session.commit()
    return clinic


def _secret(clinic, username="doc"):
    from app.extensions import db
    from app.models import User
    from app.utils import two_factor

    with clinic["app"].app_context():
        user = User.query.filter_by(username=username).first()
        two_factor.start_setup(user, "google")
        secret = two_factor.pending_secret(user)
        assert two_factor.finish_setup(
            user, two_factor.code_at(secret, two_factor.current_step() - 1))
        two_factor.make_backup_codes(user)
        db.session.commit()
    return secret


def _at_the_boxes(clinic):
    client = clinic["app"].test_client()
    resp = client.post("/login", data={"username": "doc", "password": "secret"})
    assert resp.location.endswith("/login/verify")
    return client


def _now(secret):
    from app.utils import two_factor
    return two_factor.code_at(secret, two_factor.current_step())


def test_the_screen_has_the_stage_the_timer_and_a_no_script_form(secured):
    _secret(secured)
    html = _at_the_boxes(secured).get("/login/verify").get_data(as_text=True)
    assert "data-six-boxes" in html and "data-twofa-stage" in html
    assert 'class="tf-blob"' in html and "tf-ring" in html
    assert "X-Twofa-Check" in html
    assert "<noscript>" in html and 'name="code" inputmode="numeric" maxlength="6"' in html


def test_a_right_code_answers_where_to_go_and_signs_in(secured):
    secret = _secret(secured)
    client = _at_the_boxes(secured)
    resp = client.post("/login/verify", data={"code": _now(secret)}, headers=ASK)
    body = resp.get_json()
    assert resp.status_code == 200 and body["ok"] is True
    assert "/login" not in body["next"]
    assert client.get("/patients/").status_code == 200


def test_a_wrong_code_is_counted_and_leaves_no_old_message(secured):
    _secret(secured)
    client = _at_the_boxes(secured)
    body = client.post("/login/verify", data={"code": "000000"}, headers=ASK).get_json()
    assert body["ok"] is False and "next" not in body and body["message"]
    with client.session_transaction() as s:
        assert s["twofa_pending"]["misses"] == 1
    # The boxes said it already; the page must not greet the next code with it.
    html = client.get("/login/verify").get_data(as_text=True)
    assert body["message"] not in html
    assert client.get("/patients/").status_code in (302, 401)


def test_five_wrong_codes_go_back_to_the_password_with_the_reason(secured):
    _secret(secured)
    client = _at_the_boxes(secured)
    for _ in range(4):
        assert "next" not in client.post("/login/verify", data={"code": "000000"},
                                         headers=ASK).get_json()
    body = client.post("/login/verify", data={"code": "000000"}, headers=ASK).get_json()
    assert body["ok"] is False and body["next"].endswith("/login")
    from app.i18n import t
    with secured["app"].test_request_context():
        reason = t("twofa.too_many")
    assert reason in client.get("/login").get_data(as_text=True)


def test_without_a_pending_sign_in_the_boxes_are_sent_to_the_password(secured):
    client = secured["app"].test_client()
    body = client.post("/login/verify", data={"code": "123456"}, headers=ASK).get_json()
    assert body == {"ok": False, "next": "/login"}


def test_the_plain_form_still_reloads_and_redirects(secured):
    secret = _secret(secured)
    client = _at_the_boxes(secured)
    assert client.post("/login/verify", data={"code": "000000"}).status_code == 200
    resp = client.post("/login/verify", data={"code": _now(secret)})
    assert resp.status_code == 302 and "/login" not in resp.location
