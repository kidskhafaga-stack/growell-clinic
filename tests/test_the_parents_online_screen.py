"""«🌐 الأهل أونلاين» — PARENTS_ONLINE_PLAN.md أ-١.

The screen where the admin sets up the parents' page outside the clinic:
it says whether clinic.env holds the address and the key (never the key),
hands IT the Cloudflare files, tests the connection with a made-up child's
page, and sends the clinic's name and logo.
"""
import io
import zipfile

import pytest

from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture

URL = "/settings/parents-online"


@pytest.fixture
def no_outside(monkeypatch):
    from app.utils import parents_outside as po
    monkeypatch.delenv(po.ENV_URL, raising=False)
    monkeypatch.delenv(po.ENV_KEY, raising=False)
    return po


def test_only_the_admin_opens_it(clinic, no_outside):
    assert clinic["sign_in"]("boss").get(URL).status_code == 200
    assert clinic["sign_in"]("doc").get(URL).status_code in (302, 403)


def test_its_door_is_in_the_settings_doors_for_the_admin_only(clinic, no_outside):
    assert f'href="{URL}"' in clinic["sign_in"]("boss").get("/settings/doors").get_data(as_text=True)
    page = clinic["sign_in"]("doc").get("/settings/doors")
    assert page.status_code != 200 or f'href="{URL}"' not in page.get_data(as_text=True)


def test_it_says_what_is_missing_and_never_shows_the_key(clinic, monkeypatch, no_outside):
    po = no_outside
    page = clinic["sign_in"]().get(URL).get_data(as_text=True)
    assert 'data-parents-status="not_ready"' in page and "PARENTS_SYNC_KEY" in page
    secret = "S3cr3t-" + "x" * 30
    monkeypatch.setenv(po.ENV_URL, "https://clinic-parents.example.workers.dev")
    monkeypatch.setenv(po.ENV_KEY, secret)
    page = clinic["sign_in"]().get(URL).get_data(as_text=True)
    assert 'data-parents-status="ready"' in page
    assert "clinic-parents.example.workers.dev" in page
    assert secret not in page


def test_the_files_for_it_are_the_worker_and_the_guide_only(clinic, no_outside):
    reply = clinic["sign_in"]().get(URL + "/files.zip")
    assert reply.status_code == 200 and reply.mimetype == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(reply.data)).namelist()
    assert "clinic-parents/worker.js" in names and "clinic-parents/README.md" in names
    assert "clinic-parents/wrangler.toml.template" in names
    assert not [n for n in names if "/test/" in n or "/reference/" in n or n.endswith("wrangler.toml")]


def test_choices_are_kept_inside_bounds_and_logged(clinic, no_outside):
    po = no_outside
    client = clinic["sign_in"]()
    client.post(URL, data={"action": "save", "keep_days": "5000", po.HOURS_KEY: "السبت ٥–٩\nالأحد ٥–٩",
                           po.MAP_KEY: "http://not-safe.example", po.ANNOUNCE_KEY: "إجازة الجمعة"})
    with clinic["app"].app_context():
        from app.models import ActivityLog, Setting
        assert po.keep_days() == po.KEEP_MAX
        assert not Setting.get(po.MAP_KEY)
        b = po.brand()
        assert b["hours"] == ["السبت ٥–٩", "الأحد ٥–٩"] and b["announce"] == "إجازة الجمعة"
        assert ActivityLog.query.filter_by(action="parents_online.settings").count() == 1


def test_the_brand_holds_the_clinic_and_no_child(clinic, no_outside):
    with clinic["app"].app_context():
        from app.models import Patient
        b = no_outside.brand()
        text = repr(b)
        for p in Patient.query.all():
            assert p.full_name not in text
        assert set(b) <= {"name", "name_en", "tagline", "address", "address_en", "phones", "whatsapp",
                          "hours", "hours_en", "announce", "announce_en", "color", "map", "logo"}


def test_try_needs_the_address_and_the_key(clinic, no_outside):
    page = clinic["sign_in"]().post(URL, data={"action": "try"}, follow_redirects=True).get_data(as_text=True)
    assert "data-parents-tried" not in page


def test_try_goes_up_opens_back_and_gives_the_link(clinic, local_worker):  # noqa: F811
    po, port = local_worker
    with clinic["app"].app_context():
        from app.extensions import db
        from app.models import Setting
        Setting.set("clinic_name_ar", "عيادة التجربة")
        db.session.commit()
    page = clinic["sign_in"]().post(URL, data={"action": "try"}).get_data(as_text=True)
    assert "data-parents-tried" in page and f"127.0.0.1:{port}/p/" in page
    assert "data-parents-outdated" not in page
    status, got = po._call("GET", "/api/brand", auth=False)
    assert status == 200 and got["name"] == "عيادة التجربة"


def test_a_wrong_key_is_a_calm_message(clinic, local_worker, monkeypatch):  # noqa: F811
    po, _ = local_worker
    monkeypatch.setenv(po.ENV_KEY, "w" * 32)
    reply = clinic["sign_in"]().post(URL, data={"action": "brand"}, follow_redirects=True)
    assert reply.status_code == 200
    assert "wrangler secret put UPLOAD_TOKEN" in reply.get_data(as_text=True)
