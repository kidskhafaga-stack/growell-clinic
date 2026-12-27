"""إ-٢ — شاشة الإعدادات الحالية متقسّمة على الأبواب (SETTINGS_PLAN).

**وغلطة اتلاقت وأنا بقسّمها.** تبويبا «إكلينيكي» و«نص الموافقة» اتضافوا
للشاشة وما اتضافوش لقايمة التبويبات (لا في الراوت ولا في نسخة القالب)،
فـ ``?tab=consent`` — اللينك اللي ملف الطفل بيطبعه جنب نص الموافقة، وكارت
صفحة الأبواب — كان بيفتح تبويب العيادة، والحفظ في أي واحد منهم كان
بيرجّعك لتبويب العيادة.
"""
import os
import re
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: F401,E402


def _page(clinic):
    return clinic["sign_in"]("boss").get("/settings/").get_data(as_text=True)


def test_every_tab_on_the_screen_is_in_the_list_and_back():
    from app.blueprints.settings.routes import SETTINGS_TABS

    html = open("app/templates/settings/index.html", encoding="utf-8").read()
    # The medical tabs' cards are partials the medical page shares (إ-٣).
    for part in re.findall(r"\{% include '(settings/_[a-z_]+\.html)' %\}", html):
        html += open("app/templates/" + part, encoding="utf-8").read()
    drawn = set(re.findall(r"x-show=\"tab==='([a-z_0-9]+)'", html))
    assert drawn == set(SETTINGS_TABS)


def test_each_tab_sits_in_exactly_one_door():
    from app.blueprints.settings.routes import SETTINGS_TAB_DOORS, SETTINGS_TABS

    assert len(SETTINGS_TABS) == len(set(SETTINGS_TABS))
    doors = dict(SETTINGS_TAB_DOORS)
    assert set(doors["medical"]) == {"clinical", "consent"}
    assert set(doors["it"]) == {"ai", "update"}
    assert "clinic" in doors["operational"]


def test_the_doors_here_are_the_doors_page_s_doors():
    from app.blueprints.settings.routes import SETTINGS_TAB_DOORS
    from app.utils import settings_doors

    known = {door for door, _icon in settings_doors.DOORS}
    assert {door for door, _tabs in SETTINGS_TAB_DOORS} <= known


def test_the_buttons_are_grouped_under_their_door(clinic):
    page = _page(clinic)
    for door, tabs in (("medical", ("clinical", "consent")),
                       ("operational", ("clinic", "eta")),
                       ("it", ("ai", "update"))):
        m = re.search(r'data-tab-door="%s".*?(?=data-tab-door=|<!-- Clinic identity)' % door,
                      page, re.S)
        assert m, door
        for tab in tabs:
            assert 'data-tab="%s"' % tab in m.group(0), (door, tab)


def test_a_link_to_the_consent_tab_can_open_it(clinic):
    """القايمة اللي Alpine بيقرا منها ``?tab=`` لازم يبقى فيها التبويب،
    وإلا بيفتح العيادة."""
    page = _page(clinic)
    m = re.search(r"tabs: (\[[^\]]*\])", page)
    assert m
    listed = m.group(1).replace("&#34;", '"').replace("&quot;", '"')
    for tab in ("clinical", "consent", "clinic", "ai", "update"):
        assert '"%s"' % tab in listed, tab


def test_saving_the_clinical_tab_comes_back_to_it(clinic):
    from app.blueprints.settings.routes import _saved_tab

    with clinic["app"].test_request_context("/settings/", method="POST",
                                            data={"active_tab": "clinical"}):
        assert _saved_tab() == "clinical"
    with clinic["app"].test_request_context("/settings/", method="POST",
                                            data={"active_tab": "consent"}):
        assert _saved_tab() == "consent"
    with clinic["app"].test_request_context("/settings/", method="POST",
                                            data={"active_tab": "<script>"}):
        assert _saved_tab() == "clinic"
