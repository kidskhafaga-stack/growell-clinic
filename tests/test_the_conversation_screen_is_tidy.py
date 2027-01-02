"""The conversation screen, laid out so the desk can find things.

The owner, 28 Dec 2026, from a screenshot of an unlinked WhatsApp number:
«الحته دي بايظه ومحتاجه تبقى اسهل واوضح» and «نفس الباج بيتكرر ان البحث
بيختفى وراء الحته الى تحتيه». Two things were wrong:

* **The search list hid behind the next card.** Every card ends its entrance
  animation on a transform, so every card is its own stacking layer, and the
  patient picker's list, however high its own z-index, was painted under the
  card below. The rule that already lifted a card holding an open
  ``<details>`` now also lifts a card being typed in, or whose list is open —
  by one layer, never into the chrome (``test_the_bell_is_not_painted_over``).
* **The screen was one column of paragraphs.** The chat and the reply are
  what the screen is for; the owner, the topic, the note, the link, the lead
  and the booking request are tools beside them. Each tool keeps a short line
  and puts the long explanation behind an ⓘ, where it still is for whoever
  wants it.
"""
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PHONE = "01099998888"


@pytest.fixture()
def desk(clinic):
    from app.models import MessageLog

    with clinic["app"].app_context():
        clinic["db"].session.add(MessageLog(
            direction="in", provider="meta", to_phone=PHONE, status="received",
            body="عايزة أحجز كشف بكرة", created_at=datetime.utcnow()))
        clinic["db"].session.commit()
    clinic["desk"] = clinic["sign_in"]("boss")
    return clinic


def _page(desk):
    html = desk["desk"].get("/messages/inbox").get_data(as_text=True)
    keys = [k for k in re.findall(r'href="/messages/inbox/([^"/?#]+)"', html)
            if any(ch.isdigit() for ch in k)]
    assert keys, "the conversation is on the list"
    r = desk["desk"].get(f"/messages/inbox/{keys[0]}")
    assert r.status_code == 200
    return r.get_data(as_text=True)


def test_the_chat_comes_first_and_the_tools_sit_beside_it(desk):
    html = _page(desk)
    assert 'class="th-grid"' in html
    main, side = html.index('class="th-main"'), html.index("data-thread-side")
    assert main < html.index('id="chat"') < side, "the chat is in the main column"
    assert main < html.rindex('name="body"') < side, "and so is the reply"
    for part in ("data-thread-link", "data-thread-controls", "data-thread-lead"):
        assert html.index(part) > side, f"{part} is a tool, in the side panel"


def test_an_unknown_number_says_what_to_do_in_one_line(desk):
    import json

    with open(os.path.join(ROOT, "app", "i18n", "locales", "en.json"), encoding="utf-8") as fh:
        long_ = json.load(fh)["inbox"]["link_hint"]
    html = _page(desk)
    link = html[html.index("data-thread-link"):html.index("data-thread-controls")]
    assert 'name="patient_id"' in link and "data-patient-picker" in link
    # The short line is shown; the long one waits behind the ⓘ.
    assert 'class="th-say"' in link
    assert 'class="bi bi-info-circle th-tip"' in link
    from markupsafe import escape
    assert f'title="{escape(long_)}"' in link or long_[:20] not in link.split("th-say", 1)[1]


def test_the_owner_and_the_topic_save_as_soon_as_they_change(desk):
    html = _page(desk)
    ctrl = html[html.index("data-thread-controls"):]
    ctrl = ctrl[:ctrl.index("data-from-chat") if "data-from-chat" in ctrl else ctrl.index("data-thread-lead")]
    assert ctrl.count('onchange="this.form.submit()"') == 2
    assert 'name="assigned_to"' in ctrl and 'name="topic"' in ctrl and 'name="note"' in ctrl


def test_a_card_with_an_open_search_list_rises_above_the_next_one():
    with open(os.path.join(ROOT, "app", "static", "css", "theme.css"), encoding="utf-8") as fh:
        css = re.sub(r"/\*.*?\*/", "", fh.read(), flags=re.S)
    rule = re.search(r"([^{}]*\.card:focus-within[^{}]*)\{([^{}]*)\}", css)
    assert rule, "a card being typed in is lifted"
    assert ".gc-picker" in rule.group(1), "and so is one whose list is open"
    assert re.search(r"z-index\s*:\s*1\s*;", rule.group(2)), \
        "by one layer — enough to clear its siblings, never the chrome"


def test_on_a_phone_the_chat_is_not_pushed_under_the_tools():
    with open(os.path.join(ROOT, "app", "templates", "messages", "thread.html"),
              encoding="utf-8") as fh:
        src = fh.read()
    phone = src[src.index("@media (max-width: 980px)"):]
    phone = phone[:phone.index("\n  }\n")]
    assert ".th-side { display:contents; }" in phone
    assert "[data-thread-link] { order:-1; }" in phone
    assert ".card:not([data-thread-link]) { order:1; }" in phone
    assert "align-items:stretch" in phone


# ------------------------------------------------ the child's file menu --
# The same day: «ليه ظاهر العمليات مع ان دي عيادة؟» — the item is the
# operations the child had (a tonsillectomy elsewhere), not a theatre, and the
# two FHIR files said nothing about who they were for.
def test_the_file_menu_says_past_operations_and_who_the_files_are_for(clinic):
    from datetime import date

    from app.models import Family, Patient

    with clinic["app"].app_context():
        fam = Family(family_name="عائلة")
        clinic["db"].session.add(fam)
        clinic["db"].session.flush()
        kid = Patient(patient_number="P-1", full_name="طفل", gender="male",
                      date_of_birth=date(2022, 1, 1), family_id=fam.id, is_active=True)
        clinic["db"].session.add(kid)
        clinic["db"].session.commit()
        kid_id = kid.id
    c = clinic["sign_in"]("boss")
    c.get("/lang/ar")
    html = c.get(f"/patients/{kid_id}").get_data(as_text=True)
    menu = html[html.index("data-file-more"):]
    assert "عمليات سابقة للطفل" in menu
    share = menu.index("data-file-share")
    assert "لمستشفى أو دكتور تاني" in menu[share:share + 200]
    assert share < menu.index("data-ips-export") < menu.index("data-fhir-export")
    # The group is the last thing before the archive, with nothing else in it.
    between = menu[menu.index("data-fhir-export"):menu.index("archive")]
    assert "data-log-complaint" not in between and "data-to-forms" not in between
