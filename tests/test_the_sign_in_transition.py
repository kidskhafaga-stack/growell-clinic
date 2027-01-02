"""The sign-in's transition — the owner's reference (2 Jan 2027).

The button folds into a circle while the password is checked, the form
drops away, and a wave of the clinic's colour fills the screen; on the next
page the wave draws back upward and the home screen's figures count up. A
wrong password opens the circle back into the button and says why, in
place.

The server still does all of it: the same form, token, lockout and
session. Only the answer to that button changes — JSON saying where to go
or why not (``X-Login-Morph``, as the code boxes ask with
``X-Twofa-Check``). Without the header every answer is the page's own.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_two_step_sign_in import _turn_on, secured  # noqa: E402,F401

MORPH = {"X-Login-Morph": "1"}


def _post(client, password="secret", username="boss", headers=MORPH):
    return client.post("/login", data={"username": username, "password": password},
                       headers=headers)


def test_the_right_password_answers_where_to_go_and_signs_in(clinic):
    client = clinic["app"].test_client()
    resp = _post(client)
    assert resp.status_code == 200 and resp.is_json
    got = resp.get_json()
    assert got["ok"] is True and got["next"].startswith("/")
    assert "/login" not in got["next"]
    # Signed in, exactly as the plain post would have done it.
    page = client.get(got["next"], follow_redirects=True)
    assert page.status_code == 200
    assert client.get("/patients/").status_code == 200


def test_the_welcome_waits_for_the_next_page(clinic):
    """The JSON answer takes nothing the next page is meant to say."""
    from app.i18n import t

    client = clinic["app"].test_client()
    got = _post(client).get_json()
    html = client.get(got["next"], follow_redirects=True).get_data(as_text=True)
    with clinic["app"].test_request_context():
        hello = t("auth.welcome_back", name="").strip(" ،,!")
    assert hello.split()[0] in html


def test_a_wrong_password_says_why_and_keeps_nothing_for_later(clinic):
    from app.i18n import t

    client = clinic["app"].test_client()
    resp = _post(client, password="nope")
    assert resp.status_code == 401 and resp.is_json
    got = resp.get_json()
    with clinic["app"].test_request_context():
        assert got == {"ok": False, "message": t("auth.invalid_credentials"),
                       "category": "danger"}
    # Said once, by the button — the login page does not say it again.
    again = client.get("/login").get_data(as_text=True)
    assert got["message"] not in again
    assert client.get("/patients/").status_code in (302, 401)


def test_without_the_header_every_answer_is_the_page_s_own(clinic):
    client = clinic["app"].test_client()
    bad = _post(client, password="nope", headers={})
    assert bad.status_code == 401 and not bad.is_json
    assert 'id="login-form"' in bad.get_data(as_text=True)
    good = _post(client, headers={})
    assert good.status_code == 302


def test_the_code_step_is_where_the_wave_goes_when_it_is_on(secured):
    _turn_on(secured)
    client = secured["app"].test_client()
    got = _post(client, username="doc").get_json()
    assert got["ok"] is True and got["next"].endswith("/login/verify")
    assert client.get("/patients/").status_code in (302, 401)


def test_the_lockout_still_counts_the_button_s_tries(clinic):
    """The animated button is not a way around the wrong-password lockout."""
    client = clinic["app"].test_client()
    codes = [_post(client, password=f"x{i}").status_code for i in range(12)]
    assert 429 in codes
    assert _post(client).status_code != 200 or _post(client).get_json()["ok"] is False


def test_the_page_has_the_button_the_wave_and_the_way_back(clinic):
    html = clinic["app"].test_client().get("/login").get_data(as_text=True)
    assert 'id="login-card"' in html and 'data-morph="idle"' in html
    assert 'id="login-go"' in html and "login-go__spin" in html
    assert "X-Login-Morph" in html and "form.submit()" in html
    assert "gc-login-wave" in html and "prefers-reduced-motion" in html
    assert 'id="login-said"' in html and "hidden" in html
    # The clinic's own colour, not a fixed one.
    assert "var(--green-700)" in html


def test_the_next_page_draws_the_wave_back_once(clinic):
    html = clinic["sign_in"]().get("/", follow_redirects=True).get_data(as_text=True)
    assert "sessionStorage.removeItem('gc-login-wave')" in html
    assert "gc-wave-back" in html and ".stat-chip strong" in html
    css = open(os.path.join(clinic["app"].static_folder, "css", "animations.css"),
               encoding="utf-8").read()
    assert ".gc-wave-back" in css


def test_the_words_are_in_both_languages():
    import json

    here = os.path.join(os.path.dirname(__file__), "..", "app", "i18n", "locales")
    for lang in ("ar", "en"):
        with open(os.path.join(here, f"{lang}.json"), encoding="utf-8") as fh:
            assert json.load(fh)["auth"]["morph_offline"]
