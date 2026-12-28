"""«صورة الغلاف» — the clinic's banner on its pages outside (WEBSITE_PLAN.md
م-٢٦). The owner, 28 Dec 2026: «نحط الحته اللي هي فيها صورة دكتور احمد اللي
احنا كنا عاملينها على جوجل وعلى صفحة اليوتيوب … في الخلفية».

What is held here: the administrator chooses it on «الشكل والقوالب»; only a
small png/jpeg/webp is kept; it goes out with «انشر على الموقع» and the
privacy page puts it on top; a new one replaces the old file; «شيل صورة
الغلاف» takes it off; the desk cannot touch it.
"""
import io
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _switch(clinic, on):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("mod_enabled:website", "1" if on else "0")
        clinic["db"].session.commit()


@pytest.fixture()
def boss(clinic):
    _switch(clinic, True)
    return clinic["sign_in"]("boss")


def _look(client, **extra):
    data = {"action": "look", "tab": "look", "theme": "site", "motion": "fade", "corners": "round"}
    data.update(extra)
    return client.post("/website/", data=data, content_type="multipart/form-data")


def _bundle(clinic):
    from app.utils import site_outside

    with clinic["app"].app_context():
        return site_outside.bundle()


def _kept(clinic):
    from app.utils import site_outside

    with clinic["app"].app_context():
        return site_outside.banner_name()


def test_the_screen_has_the_banner_field(clinic, boss):
    body = boss.get("/website/?tab=look").get_data(as_text=True)
    assert "data-banner-file" in body
    assert 'enctype="multipart/form-data"' in body
    assert "data-banner-remove" not in body          # nothing to remove yet


def test_a_banner_goes_out_with_the_site_and_replaces_the_old_one(clinic, boss):
    from app.utils import site_outside

    assert "banner" not in _bundle(clinic)
    _look(boss, banner=(io.BytesIO(JPEG), "banner.jpg"))
    first = _kept(clinic)
    assert first
    out = _bundle(clinic)
    assert out["banner"].startswith("data:image/jpeg;base64,")
    assert boss.get("/website/banner").status_code == 200
    assert "data-banner-remove" in boss.get("/website/?tab=look").get_data(as_text=True)
    _look(boss, banner=(io.BytesIO(PNG), "banner.png"))
    second = _kept(clinic)
    assert second and second != first
    with clinic["app"].app_context():
        assert site_outside.photo_path(first) is None      # the old file is gone
    assert _bundle(clinic)["banner"].startswith("data:image/png;base64,")


def test_only_a_small_picture_is_kept(clinic, boss):
    from app.utils import site_outside

    _look(boss, banner=(io.BytesIO(b"<svg onload=alert(1)>"), "x.svg"))
    assert _kept(clinic) == ""
    _look(boss, banner=(io.BytesIO(JPEG + b"\x00" * site_outside.MAX_PHOTO), "big.jpg"))
    assert _kept(clinic) == ""


def test_remove_takes_it_off(clinic, boss):
    _look(boss, banner=(io.BytesIO(JPEG), "banner.jpg"))
    assert _kept(clinic)
    _look(boss, banner_remove="1")
    assert _kept(clinic) == ""
    assert "banner" not in _bundle(clinic)
    assert boss.get("/website/banner").status_code == 404


def test_the_desk_cannot_touch_it(clinic):
    _switch(clinic, True)
    desk = clinic["sign_in"]("desk")
    assert _look(desk, banner=(io.BytesIO(JPEG), "banner.jpg")).status_code in (302, 403)
    assert _kept(clinic) == ""
    assert desk.get("/website/banner").status_code in (302, 403, 404)
