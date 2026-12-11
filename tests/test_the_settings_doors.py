"""«كل الإعدادات في أبوابها» — SETTINGS_PLAN.md إ-١.

One page, four doors, a card for every settings screen; no screen changes.
The walk at the bottom is the point of the stage: it fails the day somebody
writes a settings screen and puts it in no door.
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _cards(body):
    return set(re.findall(r'data-card="([a-z_0-9]+)"', body))


def _shut(body):
    return set(re.findall(r'data-card="([a-z_0-9]+)" data-shut', body))


def test_the_page_has_the_doors_and_a_search(clinic):
    body = clinic["sign_in"]("boss").get("/settings/doors").get_data(as_text=True)
    for door in ("medical", "operational", "devices", "it"):
        assert f'data-door="{door}"' in body
    assert "data-settings-search" in body
    cards = _cards(body)
    for key in ("clinical", "consent", "drugs", "identity", "users", "devices",
                "update", "data"):
        assert key in cards
    # The administrator opens everything but the owner's own screens.
    assert not _shut(body) - {"facility", "licence", "support", "old_demo"}


def test_the_settings_page_has_the_door(clinic):
    body = clinic["sign_in"]("boss").get("/settings/").get_data(as_text=True)
    assert "data-to-settings-doors" in body and "/settings/doors" in body


def test_every_open_card_opens(clinic):
    """Each card is a link to the screen as it is — none of them may lead
    to an error page."""
    boss = clinic["sign_in"]("boss")
    body = boss.get("/settings/doors").get_data(as_text=True)
    links = re.findall(r'<a class="sd-card gc-press" data-card="([a-z_0-9]+)" href="([^"]+)"', body)
    assert len(links) > 30
    bad = []
    for key, href in links:
        code = boss.get(href.replace("&amp;", "&")).status_code
        if code not in (200, 302):
            bad.append((key, href, code))
    assert not bad, bad


def test_a_tab_card_lands_on_its_tab(clinic):
    with clinic["app"].test_request_context("/"):
        from flask import url_for

        assert url_for("settings.index", tab="consent").endswith("/settings/?tab=consent")


def test_a_card_the_person_cannot_open_is_grey_with_the_reason(clinic):
    """The administrator is not the owner: the owner's own screens show
    grey, with the reason, and are not links."""
    body = clinic["sign_in"]("boss").get("/settings/doors").get_data(as_text=True)
    shut = _shut(body)
    assert {"licence", "facility"} <= shut
    with clinic["app"].test_request_context("/"):
        from app.i18n import t

        assert t("settings_doors.shut_owner") in body
    assert 'data-card="licence" href=' not in body


def test_a_role_without_settings_is_refused_the_page(clinic):
    """Behind the settings module like every settings screen
    (tests/test_permission_sweep.py)."""
    for user in ("desk", "doc", "acct"):
        assert clinic["sign_in"](user).get("/settings/doors").status_code == 403


def test_a_clinic_does_not_see_hospital_settings(clinic):
    from app.models import Setting
    from app.utils.request_cache import forget

    boss = clinic["sign_in"]("boss")
    with clinic["app"].app_context():
        Setting.set("mod_enabled:beds", "0")
        Setting.set("mod_enabled:theatres", "0")
        clinic["db"].session.commit()
        forget()
    body = boss.get("/settings/doors").get_data(as_text=True)
    assert "beds" not in _cards(body) and "theatres" not in _cards(body)
    with clinic["app"].app_context():
        Setting.set("mod_enabled:beds", "1")
        clinic["db"].session.commit()
        forget()
    body = boss.get("/settings/doors").get_data(as_text=True)
    assert "beds" in _cards(body)


def test_every_card_points_at_a_real_screen(clinic):
    from app.utils import settings_doors

    with clinic["app"].app_context():
        there = {r.endpoint for r in clinic["app"].url_map.iter_rules()}
    missing = sorted(settings_doors.in_a_door() - there)
    assert not missing, missing


def test_both_languages_name_every_card(clinic):
    import json

    from app.utils import settings_doors

    root = os.path.join(os.path.dirname(__file__), "..", "app", "i18n", "locales")
    for lang in ("ar", "en"):
        with open(os.path.join(root, f"{lang}.json"), encoding="utf-8") as fh:
            block = json.load(fh)["settings_doors"]
        for card in settings_doors.CARDS:
            assert block.get("c_" + card[1]) and block.get("h_" + card[1]), (lang, card[1])
        for door, _icon in settings_doors.DOORS:
            assert block.get("door_" + door), (lang, door)


#: What a settings screen's route is called — its name says it configures
#: something. The walk below catches every route of the settings and panels
#: blueprints, and every route anywhere whose name reads like this.
_LOOKS_LIKE_SETTINGS = re.compile(
    r"setup|manage|catalogue|lookups|_rules|autoverify|texts|phrases|templates|"
    r"schedule|retention|permissions|roles|channels|devices|labels|fenton_file|"
    r"licensed|_list$|micro_lists|library|abbreviations|risks|wizard|licence|"
    r"bands|cost_centre|followup|dev_progress|g6pd")


def test_no_settings_screen_is_in_no_door(clinic):
    """The day somebody writes a settings screen, it gets its door — or this
    fails and says which one. A route the walk catches that is not a
    setting goes in ``NOT_SETTINGS`` with why."""
    from app.utils import settings_doors

    placed = settings_doors.in_a_door() | set(settings_doors.NOT_SETTINGS)
    loose = []
    for rule in clinic["app"].url_map.iter_rules():
        if rule.arguments or "GET" not in rule.methods or rule.endpoint == "static":
            continue
        blueprint, _, name = rule.endpoint.partition(".")
        if blueprint in ("settings", "panels") or _LOOKS_LIKE_SETTINGS.search(name):
            if rule.endpoint not in placed:
                loose.append(f"{rule.endpoint} {rule.rule}")
    assert not loose, ("settings screens in no door — add each to "
                       "utils/settings_doors.CARDS: " + ", ".join(sorted(loose)))


def test_the_handbook_names_the_page():
    from app.utils.handbook import SECTIONS

    text = " ".join(ar + en for s in SECTIONS for ar, en in s["lines"])
    assert "كل الإعدادات في أبوابها" in text and "All settings, by door" in text
