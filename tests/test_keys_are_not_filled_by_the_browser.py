"""A key field the browser fills by itself (28 Dec 2026, «القنوات» on the
clinic's computer): Chrome put the program's own login password into «Page
access token» and the login name into the mail box, so a press of «Save»
would have stored the staff password as the clinic's Meta token — and an
autofilled field elsewhere in the form kept the save from going through.

``autocomplete="off"`` is ignored by Chrome for password fields; it honours
``new-password``. Every field that holds a key of an outside service carries
it, so the browser never offers a saved login there.
"""
import os
import re

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app", "templates"))

KEYS = {
    "messages/channels.html": ["meta_page_token", "meta_app_secret", "ig_app_secret",
                               "tg_bot_token", "tt_app_secret", "mail_password",
                               "mail_oauth_client_secret"],
    "messages/occasions.html": ["wa_meta_app_secret", "sms_auth_value"],
    "settings/index.html": ["eta_client_secret", "eta_client_secret2", "ai_api_key",
                            "icd11_client_secret"],
}


@pytest.mark.parametrize("page,name", [(p, n) for p, names in KEYS.items() for n in names])
def test_a_key_field_is_never_filled_with_a_saved_login(page, name):
    html = open(os.path.join(ROOT, page), encoding="utf-8").read()
    tag = re.search(r'<input\b[^>]*\bname="%s"[^>]*>' % name, html, re.S)
    assert tag, f"{name} is not on {page}"
    assert 'autocomplete="new-password"' in tag.group(0), f"{name} on {page}"
