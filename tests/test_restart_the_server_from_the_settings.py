"""«أعد تشغيل السيرفر» from the settings, and «تم التحديث بنجاح» after an
update (UPGRADE_PLAN.md, ٢٨ ديسمبر; ``utils/restart``).

What must hold:

* the button is the admin's, POST only, and offered only where serve.bat
  starts the program again — a copy run by hand is told why instead;
* pressing it leaves the note serve.bat looks for and closes the program the
  way an update does (nothing is closed where it would not come back);
* serve.bat serves again when it finds the note, and stops as before without it;
* /healthz says when the server started, the same for all its processes;
* the restart page and the update page both carry the counting popup, and
  the update's says «تم التحديث بنجاح» only on a new version.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

HERE = os.path.dirname(__file__)


@pytest.fixture()
def closing(monkeypatch, tmp_path):
    """Where the note goes, and a close that is watched instead of done."""
    from app.utils import restart, updates
    closed = []
    monkeypatch.setattr(restart, "_root", lambda: str(tmp_path))
    monkeypatch.setattr(updates, "close_after", lambda *a, **k: closed.append(True))
    return {"closed": closed, "note": tmp_path / "logs" / "restart.request"}


def test_run_by_hand_there_is_no_button_and_nothing_closes(clinic, closing, monkeypatch):
    monkeypatch.delenv("PEDIAPRO_SERVICE", raising=False)
    boss = clinic["sign_in"]()
    page = boss.get("/settings/?tab=update").get_data(as_text=True)
    assert "data-restart-not-here" in page and "data-restart " not in page
    r = boss.post("/server/restart")
    assert r.status_code == 302 and "tab=update" in r.headers["Location"]
    assert not closing["closed"] and not closing["note"].exists()


def test_under_the_service_the_button_restarts_and_counts(clinic, closing, monkeypatch):
    monkeypatch.setenv("PEDIAPRO_SERVICE", "1")
    boss = clinic["sign_in"]()
    page = boss.get("/settings/?tab=update").get_data(as_text=True)
    assert 'formaction="/server/restart"' in page and "data-restart" in page
    r = boss.post("/server/restart")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert 'id="comeback"' in body and 'data-mode="restart"' in body
    from app.utils import restart
    assert f'data-before="{restart.STARTED}"' in body
    assert closing["closed"] == [True] and closing["note"].exists()
    with clinic["app"].app_context():
        from app.models import ActivityLog
        assert ActivityLog.query.filter_by(action="app.server_restart").count() == 1


def test_the_button_is_the_admins_and_post_only(clinic, closing, monkeypatch):
    monkeypatch.setenv("PEDIAPRO_SERVICE", "1")
    assert clinic["sign_in"]().get("/server/restart").status_code == 405
    desk = clinic["sign_in"]("desk")
    assert desk.post("/server/restart").status_code in (302, 403)
    doc = clinic["sign_in"]("doc")
    assert doc.post("/server/restart").status_code in (302, 403)
    assert not closing["closed"] and not closing["note"].exists()


def test_healthz_says_when_the_server_started(clinic):
    from app.utils import restart
    j = clinic["app"].test_client().get("/healthz").get_json()
    assert j["status"] == "ok" and j["started"] == restart.STARTED and j["version"]
    # Every process of one server says the same time: the workers inherit it.
    assert os.environ[restart.STARTED_ENV] == restart.STARTED


def test_the_update_page_counts_too_and_checks_the_version(clinic):
    with clinic["app"].test_request_context():
        from flask import render_template
        from flask_login import login_user

        from app.models import User
        login_user(User.query.filter_by(username="boss").first())
        html = render_template("main/update_started.html", before="2026-12-28T00:00:00",
                               old_version="2026.12.27")
    assert 'data-mode="update"' in html and 'data-old="2026.12.27"' in html
    assert "j.version === oldVersion" in html            # same version: not «تم»
    import json
    assert json.dumps("تم التحديث بنجاح")[1:-1] in html   # tojson keeps it escaped


def _script(name):
    with open(os.path.join(HERE, "..", name), encoding="utf-8") as fh:
        return fh.read()


def test_serve_bat_serves_again_only_when_asked():
    body = _script("serve.bat")
    assert 'set "PEDIAPRO_SERVICE=1"' in body
    serve_at = body.index(":serve")
    note_at = body.index('if exist "%~dp0logs\\restart.request"')
    assert serve_at < body.index("run.py", serve_at) < note_at
    after = body[note_at:]
    # The note is removed before serving again, or one press would loop forever.
    assert after.index("del /q") < after.index("goto serve")
    # The database is matched again, and a failure stops rather than serves.
    assert after.index("sync-db") < after.index("goto serve")
    assert "exit /b 1" in after[:after.index("goto serve")]
    # Without the note it stops exactly as before, with the program's own code.
    assert body.rstrip().endswith("exit /b !CODE!")
    assert all(ord(c) < 128 for c in body), "serve.bat must stay ASCII"


def test_the_guide_has_the_button():
    from app.utils.handbook import SECTIONS
    text = " ".join(" ".join(pair) for sec in SECTIONS for pair in sec.get("lines", []))
    assert "أعد تشغيل السيرفر" in text and "Restart the server" in text


def test_the_dashboard_keeps_the_clinics_own_name_in_the_sidebar(clinic):
    """Found while trying the restart, which lands on the dashboard: its
    «العيادة النهارده» card was passed as ``clinic`` and hid the clinic's
    identity, so the sidebar there said the program's default name."""
    with clinic["app"].app_context():
        from app.models import Setting
        Setting.set("clinic_name", "GROWELL CLINIC")
        Setting.set("clinic_tagline", "Health. Growth. Happiness")
        clinic["db"].session.commit()
    page = clinic["sign_in"]().get("/dashboard").get_data(as_text=True)
    brand = page[page.index('class="sidebar__brand"'):]
    brand = brand[:brand.index("</aside>")][:600]
    assert "GROWELL CLINIC" in brand and "Health. Growth. Happiness" in brand
