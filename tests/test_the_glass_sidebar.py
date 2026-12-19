"""«زجاجي» — the sidebar look a person chooses on «صفحتي».

Asked for with a picture of a floating glass sidebar and one word more:
«والحركات» — the motion too. So: a translucent, blurred panel in the
clinic's own colours, clear of the screen's edge, a lens of glass that
follows the pointer down the doors and settles back on the page you are on,
and the night switch and the person at the bottom.

**A choice, not a change.** CLAUDE.md: the clinic's behaviour does not
change after an update without being asked. Nobody's sidebar changes until
they pick «زجاجي» themselves, and picking it changes their screen only.
"""
import os
import re

from app.models import User


def _read(*parts):
    root = os.path.join(os.path.dirname(__file__), "..")
    with open(os.path.join(root, *parts), encoding="utf-8") as fh:
        return fh.read()


def _look(clinic, username, look):
    with clinic["app"].app_context():
        u = User.query.filter_by(username=username).first()
        u.sidebar_look = look
        clinic["db"].session.commit()


def test_nobody_sees_it_until_they_choose_it(clinic):
    """An update brings the option, not the look."""
    page = clinic["sign_in"]("doc").get("/dashboard").get_data(as_text=True)
    assert 'data-look="classic"' in page
    assert "data-glass-lens" not in page
    assert "data-glass-foot" not in page


def test_the_profile_offers_it_and_keeps_it(clinic):
    client = clinic["sign_in"]("doc")
    page = client.get("/profile").get_data(as_text=True)
    assert "data-sidebar-look" in page
    client.post("/profile", data={"sidebar_look": "glass"}, follow_redirects=True)
    with clinic["app"].app_context():
        assert User.query.filter_by(username="doc").first().sidebar_look == "glass"
    page = client.get("/dashboard").get_data(as_text=True)
    assert 'data-look="glass"' in page
    # And back: «عادي» is stored as nothing, which is what everyone had.
    client.post("/profile", data={"sidebar_look": "classic"}, follow_redirects=True)
    with clinic["app"].app_context():
        assert User.query.filter_by(username="doc").first().sidebar_look is None


def test_anything_else_posted_is_the_classic_look(clinic):
    client = clinic["sign_in"]("doc")
    client.post("/profile", data={"sidebar_look": "<script>"}, follow_redirects=True)
    with clinic["app"].app_context():
        assert User.query.filter_by(username="doc").first().sidebar_look is None


def test_the_glass_brings_the_lens_the_night_switch_and_the_person(clinic):
    _look(clinic, "doc", "glass")
    page = clinic["sign_in"]("doc").get("/dashboard").get_data(as_text=True)
    assert "data-glass-lens" in page
    assert "data-glass-night" in page and "glassNight()" in page
    foot = page[page.index("data-glass-foot"):]
    assert 'href="/profile"' in foot[:2500]


def test_it_is_one_persons_choice(clinic):
    """The doctor's glass is not the admin's."""
    _look(clinic, "doc", "glass")
    page = clinic["sign_in"]("boss").get("/dashboard").get_data(as_text=True)
    assert 'data-look="classic"' in page


def test_the_same_doors_either_way(clinic):
    """Looks only: the menu is the same list of doors in both."""
    import re

    client = clinic["sign_in"]("doc")
    plain = re.findall(r'data-nav-door="([^"]+)"', client.get("/dashboard").get_data(as_text=True))
    _look(clinic, "doc", "glass")
    glass = re.findall(r'data-nav-door="([^"]+)"', client.get("/dashboard").get_data(as_text=True))
    assert plain and plain == glass


def test_every_rule_waits_for_the_choice():
    """glass.css is linked on every page, so a rule that is not under the
    glass look would restyle everybody's screen."""
    css = _read("app", "static", "css", "glass.css")
    assert 'css/glass.css' in _read("app", "templates", "base.html")
    body = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for block in re.findall(r"([^{}@]+)\{[^{}]*\}", body):
        sel = block.strip()
        if not sel or sel in ("from", "to") or "%" in sel:
            continue
        for one in sel.split(","):
            one = one.strip()
            assert ('[data-look="glass"]' in one or one.startswith(".glass-")
                    or one.startswith(':root[data-theme="dark"] .glass-')), one


def test_the_motion_stops_for_people_who_asked_for_less():
    css = _read("app", "static", "css", "glass.css")
    assert "prefers-reduced-motion" in css
    # The general switch in animations.css covers the keyframes too.
    assert "prefers-reduced-motion" in _read("app", "static", "css", "animations.css")


def test_the_phone_drawer_is_not_overridden_by_the_entrance():
    """The entrance animates `transform`, which is how the phone drawer
    slides in and out; on a phone it is off."""
    css = _read("app", "static", "css", "glass.css")
    phone = css[css.index("@media (max-width: 880px)"):]
    assert "animation: none" in phone[:300]


def test_the_column_comes_with_an_update():
    from app.utils.schema import ADDITIONS
    assert ("users", "sidebar_look", "VARCHAR(10)") in ADDITIONS


def test_the_guide_says_where_it_is():
    from app.utils.handbook import SECTIONS
    text = " ".join(a + b for sec in SECTIONS for a, b in sec.get("lines", []))
    assert "«زجاجي»" in text and "«Glass»" in text

