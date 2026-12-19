"""Backups kept in layers, carried off the machine, and tested every month —
SECURITY_PLAN أ-١.

The owner's spec: «لا عملية خطيرة بدون نسخة قبلها». Five parts:

* **Layers.** On top of the newest N of each kind, the newest database copy
  of each day for a month and of each week for a quarter — a mistake noticed
  a fortnight late still has a copy from before it. Full archives are not
  layered (gigabytes each). The screen says what a change would keep and
  delete before it is saved.
* **Off the machine.** A copy beside the database dies with the disk that
  holds both. The newest whole, *encrypted* copy goes to a folder the clinic
  chose, every night, read back byte for byte; never unencrypted; and the
  bell rings when two days pass without one.
* **A copy before a big change** — merging two files, importing a list. If
  the copy fails, the change does not run.
* **The account password again before a restore.** An open session on the
  reception computer must not be enough to replace every record.
* **A restore test each month**, on a temporary copy, never the live data.
"""
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


@pytest.fixture()
def clinic(tmp_path, monkeypatch):
    """A real on-disk database (backups need a file), an admin, a child."""
    import config as app_config
    from app import create_app
    from app.extensions import db

    db_file = tmp_path / "clinic.db"
    original = app_config.DevelopmentConfig.SQLALCHEMY_DATABASE_URI
    app_config.DevelopmentConfig.SQLALCHEMY_DATABASE_URI = "sqlite:///" + str(db_file)
    app = create_app("development")
    monkeypatch.setenv("BACKUP_PASSWORD", "")
    app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, BACKUP_PASSWORD="")
    static = tmp_path / "static"
    (static / "uploads").mkdir(parents=True)
    app.static_folder = str(static)
    app.config["UPLOAD_FOLDER"] = str(static / "uploads")
    app.instance_path = str(tmp_path / "instance")
    os.makedirs(app.instance_path, exist_ok=True)
    with app.app_context():
        db.create_all()
        from app.models import Patient, User

        boss = User(username="boss", full_name="المدير", role="admin", is_active=True)
        boss.set_password("secret")
        db.session.add(boss)
        for n in ("P1", "P2"):
            db.session.add(Patient(patient_number=n, full_name="طفل " + n,
                                   gender="male", date_of_birth=date(2024, 1, 1),
                                   is_active=True))
        db.session.commit()
        from app.utils.backups import db_path
        assert db_path() == str(db_file)   # never the developer's own clinic
        yield {"app": app, "db": db, "tmp": tmp_path}
    app_config.DevelopmentConfig.SQLALCHEMY_DATABASE_URI = original


def _admin(clinic):
    client = clinic["app"].test_client()
    client.post("/login", data={"username": "boss", "password": "secret"})
    return client


def _row(day, kind="db", reason="auto", size=1048576):
    stamp = day.strftime("%Y%m%d-%H%M%S")
    return {"name": f"backup-{stamp}-{reason}.zip", "kind": kind, "size": size}


NOW = datetime(2026, 12, 13, 12, 0, 0)


# =================================================================== layers ==
def test_a_month_of_days_is_kept_on_top_of_the_count():
    from app.utils.backups import retention_plan

    rows = [_row(NOW - timedelta(days=i, hours=1)) for i in range(40)]
    plan = retention_plan(3, 3, daily_days=30, weekly_weeks=0, now=NOW, entries=rows)
    assert len(plan["keep"]) == 30
    assert len(plan["delete"]) == 10
    # The ten deleted are the oldest ones.
    assert set(plan["delete"]) == {r["name"] for r in rows[30:]}


def test_one_copy_per_day_survives_not_every_copy_that_day():
    from app.utils.backups import retention_plan

    rows = []
    for d in range(5):
        for h in (1, 5, 9):
            rows.append(_row(NOW - timedelta(days=d, hours=h)))
    plan = retention_plan(1, 1, daily_days=30, weekly_weeks=0, now=NOW, entries=rows)
    kept_days = {r["name"][7:15] for r in rows if r["name"] in plan["keep"]}
    assert len(plan["keep"]) == 5 and len(kept_days) == 5
    # The newest of each day is the one kept.
    for d in range(5):
        assert _row(NOW - timedelta(days=d, hours=1))["name"] in plan["keep"]


def test_a_quarter_of_weeks_is_kept():
    from app.utils.backups import retention_plan

    rows = [_row(NOW - timedelta(days=i, hours=1)) for i in range(120)]
    plan = retention_plan(1, 1, daily_days=0, weekly_weeks=13, now=NOW, entries=rows)
    weeks = {datetime.strptime(n[7:15], "%Y%m%d").isocalendar()[:2]
             for n in plan["keep"]}
    assert 13 <= len(plan["keep"]) <= 14
    assert len(weeks) == len(plan["keep"]), "two copies kept from one week"


def test_full_archives_keep_their_own_count_only():
    """Thirty full archives would fill the disk the backups protect."""
    from app.utils.backups import retention_plan

    rows = [_row(NOW - timedelta(days=7 * i, hours=1), kind="full", size=900 * 1048576)
            for i in range(10)]
    plan = retention_plan(14, 2, daily_days=30, weekly_weeks=13, now=NOW, entries=rows)
    assert len(plan["keep"]) == 2


def test_manual_copies_are_never_in_the_plan():
    from app.utils.backups import retention_plan

    rows = [_row(NOW - timedelta(days=200 + i), reason="manual") for i in range(5)]
    plan = retention_plan(1, 1, now=NOW, entries=rows)
    assert plan["keep"] == [] and plan["delete"] == []


def test_the_newest_copy_is_never_deleted_whatever_the_numbers():
    from app.utils.backups import retention_plan

    rows = [_row(NOW - timedelta(days=400 + i)) for i in range(5)]
    plan = retention_plan(0, 0, daily_days=0, weekly_weeks=0, now=NOW, entries=rows)
    assert rows[0]["name"] in plan["keep"]


def test_the_plan_counts_what_it_frees():
    from app.utils.backups import retention_plan

    rows = [_row(NOW - timedelta(days=i), size=2 * 1048576) for i in range(5)]
    plan = retention_plan(2, 2, now=NOW, entries=rows)
    assert plan["keep_bytes"] == 4 * 1048576
    assert plan["delete_bytes"] == 6 * 1048576


def test_the_screen_previews_before_saving_and_saves_the_layers(clinic):
    from app.models import ActivityLog, Setting

    client = _admin(clinic)
    page = client.get("/settings/data").get_data(as_text=True)
    assert "data-bk-plan" in page and 'name="backup_daily_days"' in page
    reply = client.get("/settings/data/backup/retention-preview"
                       "?keep=3&full_keep=2&daily_days=30&weekly_weeks=13")
    assert reply.status_code == 200
    assert set(reply.get_json()) == {"keep", "delete", "keep_mb", "delete_mb"}
    client.post("/settings/data/backup-settings",
                data={"backup_hour": "2", "backup_every_days": "1",
                      "backup_full_every_days": "7", "backup_keep": "14",
                      "backup_full_keep": "4", "backup_daily_days": "10",
                      "backup_weekly_weeks": "0"})
    with clinic["app"].app_context():
        assert Setting.get("backup_daily_days") == "10"
        assert Setting.get("backup_weekly_weeks") == "0"
        assert ActivityLog.query.filter_by(action="backup.retention").count() == 1


def test_the_scheduler_trims_with_the_layers(clinic):
    import inspect

    from app.utils import backups

    retain = inspect.getsource(backups.retention_settings)
    assert "backup_daily_days" in retain and "backup_weekly_weeks" in retain


# ======================================================= off the machine ====
def _encrypt(clinic, monkeypatch):
    clinic["app"].config["BACKUP_PASSWORD"] = "a long passphrase"


def test_nothing_leaves_the_machine_unencrypted(clinic, tmp_path):
    from app.models import Setting
    from app.utils.backups import OffsiteError, create_backup, offsite_copy

    folder = tmp_path / "usb"
    folder.mkdir()
    with clinic["app"].app_context():
        Setting.set("backup_offsite_dir", str(folder))
        clinic["db"].session.commit()
        create_backup("manual", kind="db")
        with pytest.raises(OffsiteError, match="no_password"):
            offsite_copy()
    assert os.listdir(folder) == []


def test_the_newest_encrypted_copy_is_carried_and_compared(clinic, tmp_path, monkeypatch):
    from app.models import Setting
    from app.utils.backups import (_sha256, backup_path, create_backup,
                                   offsite_copy, offsite_overdue, offsite_status)

    _encrypt(clinic, monkeypatch)
    folder = tmp_path / "usb"
    folder.mkdir()
    (folder / "family-photos.jpg").write_bytes(b"not ours")
    with clinic["app"].app_context():
        Setting.set("backup_offsite_dir", str(folder))
        clinic["db"].session.commit()
        assert offsite_overdue(), "a folder with no copy yet is overdue"
        name = create_backup("manual", kind="db")
        assert offsite_copy() == name
        assert _sha256(str(folder / name)) == _sha256(backup_path(name))
        st = offsite_status()
        assert st["name"] == name and st["error"] is None and st["last"]
        assert not offsite_overdue()
        assert offsite_overdue(now=datetime.now() + timedelta(days=3))
    assert (folder / "family-photos.jpg").exists(), "a file not ours was touched"
    assert not [f for f in os.listdir(folder) if f.endswith(".part")]


def test_old_copies_there_go_but_only_ours(clinic, tmp_path, monkeypatch):
    from app.models import Setting
    from app.utils.backups import create_backup, offsite_copy

    _encrypt(clinic, monkeypatch)
    folder = tmp_path / "usb"
    folder.mkdir()
    old = folder / "backup-20250101-020000-auto.zip"
    old.write_bytes(b"old")
    mine_named_oddly = folder / "backup-old-notes.txt"
    mine_named_oddly.write_bytes(b"keep")
    with clinic["app"].app_context():
        Setting.set("backup_offsite_dir", str(folder))
        clinic["db"].session.commit()
        create_backup("manual", kind="db")
        offsite_copy()
    assert not old.exists()
    assert mine_named_oddly.exists()


def test_a_missing_folder_is_said_and_recorded(clinic, tmp_path, monkeypatch):
    from app.models import Setting
    from app.utils.backups import OffsiteError, offsite_copy, offsite_status

    _encrypt(clinic, monkeypatch)
    with clinic["app"].app_context():
        Setting.set("backup_offsite_dir", str(tmp_path / "unplugged"))
        clinic["db"].session.commit()
        with pytest.raises(OffsiteError, match="missing_folder"):
            offsite_copy()
        assert offsite_status()["error"] == "missing_folder"


def test_the_backup_folder_itself_is_refused(clinic, monkeypatch):
    from app.models import Setting
    from app.utils.backups import OffsiteError, backup_dir, create_backup, offsite_copy

    _encrypt(clinic, monkeypatch)
    with clinic["app"].app_context():
        create_backup("manual", kind="db")
        Setting.set("backup_offsite_dir", backup_dir())
        clinic["db"].session.commit()
        with pytest.raises(OffsiteError, match="same_folder"):
            offsite_copy()


def test_the_nightly_run_carries_it(clinic, tmp_path, monkeypatch):
    import inspect

    from app.utils import backups

    assert "_offsite_if_due()" in inspect.getsource(backups.auto_backup_if_due)
    assert "_drill_if_due()" in inspect.getsource(backups.auto_backup_if_due)
    _encrypt(clinic, monkeypatch)
    folder = tmp_path / "usb"
    folder.mkdir()
    from app.models import Setting
    with clinic["app"].app_context():
        Setting.set("backup_offsite_dir", str(folder))
        clinic["db"].session.commit()
        backups.create_backup("manual", kind="db")
        assert backups._offsite_if_due() is not None
        # Once a day, not on every request.
        assert backups._offsite_if_due() is None


def test_the_screen_and_the_bell_say_when_it_stopped(clinic, tmp_path):
    from app.models import Setting
    from app.utils import notifications

    client = _admin(clinic)
    folder = tmp_path / "usb"
    folder.mkdir()
    reply = client.post("/settings/data/backup/offsite",
                        data={"backup_offsite_dir": str(folder)})
    assert reply.status_code == 302
    with clinic["app"].app_context():
        assert Setting.get("backup_offsite_dir") == str(folder)
        keys = [i["key"] for i in notifications._compute()]
    assert "backup_offsite_late" in keys
    page = client.get("/settings/data").get_data(as_text=True)
    assert 'data-bk-offsite-state="never"' in page
    # Without a passphrase the button says why it refused.
    reply = client.post("/settings/data/backup/offsite/now", follow_redirects=True)
    assert "تشفير" in reply.get_data(as_text=True)


def test_a_folder_that_does_not_exist_is_not_saved(clinic, tmp_path):
    from app.models import Setting

    client = _admin(clinic)
    client.post("/settings/data/backup/offsite",
                data={"backup_offsite_dir": str(tmp_path / "nowhere")})
    with clinic["app"].app_context():
        assert not Setting.get("backup_offsite_dir", "")


# =================================================== a copy before a change ==
def test_a_copy_is_taken_before_a_merge(clinic):
    from app.models import Patient
    from app.utils.backups import list_backups

    client = _admin(clinic)
    with clinic["app"].app_context():
        keep = Patient.query.filter_by(patient_number="P1").first().id
        drop = Patient.query.filter_by(patient_number="P2").first().id
    client.post("/patients/merge", data={"keep_id": keep, "drop_id": drop,
                                         "confirm": "P2", "reason": "تكرار"})
    with clinic["app"].app_context():
        names = [b["name"] for b in list_backups()]
        assert any(n.endswith("-premerge.zip") for n in names)
        from app.models import PatientMerge
        assert PatientMerge.query.count() == 1


def test_when_the_copy_fails_the_merge_does_not_run(clinic, monkeypatch):
    from app.models import Patient

    def broken(*a, **k):
        raise RuntimeError("disk full")

    monkeypatch.setattr("app.utils.backups.create_backup", broken)
    client = _admin(clinic)
    with clinic["app"].app_context():
        keep = Patient.query.filter_by(patient_number="P1").first().id
        drop = Patient.query.filter_by(patient_number="P2").first().id
    reply = client.post("/patients/merge", data={"keep_id": keep, "drop_id": drop,
                                                 "confirm": "P2"},
                        follow_redirects=True)
    assert "فشلت" in reply.get_data(as_text=True)
    with clinic["app"].app_context():
        from app.models import PatientMerge
        assert PatientMerge.query.count() == 0


def test_imports_take_a_copy_first(clinic):
    """Every bulk import route asks for the copy before it writes."""
    import inspect

    from app.blueprints.patients import routes as pr
    from app.blueprints.prescriptions import routes as rx

    for fn in (pr.import_confirm, pr.history_import_commit):
        assert '_backup_first("preimport")' in inspect.getsource(fn)
    for fn in (rx.drugbook_import, rx.drugbook_import_map):
        assert '_backup_first("preimport")' in inspect.getsource(fn)


def test_a_database_server_is_not_blocked(clinic, monkeypatch):
    """A database that is not a file keeps its own backups; the change goes on."""
    from app.utils import backups

    monkeypatch.setattr(backups, "db_path", lambda: None)
    with clinic["app"].app_context():
        assert backups.backup_before("premerge") is None


# ==================================================== restore asks again ====
def test_restore_needs_the_account_password(clinic):
    from app.models import ActivityLog
    from app.utils.backups import create_backup, list_backups

    client = _admin(clinic)
    with clinic["app"].app_context():
        name = create_backup("manual", kind="db")
        before = len(list_backups())
    reply = client.post(f"/settings/data/backup/{name}/restore",
                        data={"confirm": "RESTORE", "admin_password": "wrong"},
                        follow_redirects=True)
    assert "غلط" in reply.get_data(as_text=True)
    with clinic["app"].app_context():
        # No pre-restore copy was taken: nothing was started.
        assert len(list_backups()) == before
        assert ActivityLog.query.filter_by(action="backup.restore_refused").count() == 1
    reply = client.post(f"/settings/data/backup/{name}/restore",
                        data={"confirm": "RESTORE", "admin_password": "secret"})
    assert reply.status_code == 302
    with clinic["app"].app_context():
        assert ActivityLog.query.filter_by(action="backup.restore").count() == 1


def test_the_restore_form_asks_for_the_password_not_a_prompt(clinic):
    from app.utils.backups import create_backup

    with clinic["app"].app_context():
        create_backup("manual", kind="db")
    page = _admin(clinic).get("/settings/data").get_data(as_text=True)
    assert 'name="admin_password"' in page and 'type="password"' in page
    assert "restore_prompt" not in page


# ====================================================== the restore test ====
def test_the_drill_opens_the_newest_copy_on_the_side(clinic):
    from app.utils.backups import create_backup, drill_alarm, drill_due, restore_drill

    with clinic["app"].app_context():
        assert drill_due() and not drill_alarm()
        name = create_backup("manual", kind="db")
        st = restore_drill()
        assert st["ok"] and st["name"] == name
        assert st["counts"]["patients"] == 2
        assert not drill_due() and not drill_alarm()
        assert drill_alarm(now=datetime.now() + timedelta(days=50))


def test_a_copy_that_went_bad_since_fails_the_drill(clinic):
    import json

    from app.utils.backups import _check_path, create_backup, drill_alarm, restore_drill

    with clinic["app"].app_context():
        name = create_backup("manual", kind="db")
        path = _check_path(name)
        with open(path, encoding="utf-8") as fh:
            check = json.load(fh)
        check["counts"]["patients"] = 99     # what it held on the day it was taken
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(check, fh)
        st = restore_drill()
        assert not st["ok"] and st["reason"] == "changed_since"
        assert drill_alarm()


def test_no_copy_at_all_fails_the_drill(clinic):
    from app.utils.backups import restore_drill

    with clinic["app"].app_context():
        st = restore_drill()
    assert not st["ok"] and st["reason"] == "no_copy"


def test_the_drill_opens_the_copy_off_the_machine_too(clinic, tmp_path, monkeypatch):
    from app.models import Setting
    from app.utils.backups import create_backup, offsite_copy, restore_drill

    _encrypt(clinic, monkeypatch)
    folder = tmp_path / "usb"
    folder.mkdir()
    with clinic["app"].app_context():
        Setting.set("backup_offsite_dir", str(folder))
        clinic["db"].session.commit()
        name = create_backup("manual", kind="db")
        offsite_copy()
        assert restore_drill()["offsite"] == {"ok": True, "reason": None}
        (folder / name).write_bytes(b"broken on the flash drive")
        st = restore_drill()
        assert not st["ok"] and st["offsite"]["ok"] is False


def test_the_drill_button_and_the_bell(clinic, monkeypatch):
    import time

    from app.models import ActivityLog
    from app.utils import backups, notifications

    # The automatic copy asks «is one due?» on the first request after five
    # minutes. On CI those five minutes can run out inside this test, and after
    # two in the morning the login then takes tonight's copy — so the drill
    # finds a good one and the «no copy yet» this test is about never shows.
    # The question is held off for the test, as `bell_held_warm` does.
    monkeypatch.setattr(backups, "_AUTO_CHECK_EVERY", 10 ** 9)
    monkeypatch.setitem(backups._AUTO, "checked_at", time.time())
    client = _admin(clinic)
    reply = client.post("/settings/data/backup/drill", follow_redirects=True)
    page = reply.get_data(as_text=True)
    assert 'data-bk-drill-state="bad"' in page        # no copy to test yet
    with clinic["app"].app_context():
        assert ActivityLog.query.filter_by(action="backup.drill").count() == 1
        assert "backup_drill_bad" in [i["key"] for i in notifications._compute()]


def test_the_new_doors_are_the_admins_only(clinic):
    from app.extensions import db
    from app.models import User

    with clinic["app"].app_context():
        u = User(username="desk", full_name="الاستقبال", role="reception", is_active=True)
        u.set_password("x")
        db.session.add(u)
        db.session.commit()
    client = clinic["app"].test_client()
    client.post("/login", data={"username": "desk", "password": "x"})
    for method, url in (("get", "/settings/data/backup/retention-preview"),
                        ("post", "/settings/data/backup/offsite"),
                        ("post", "/settings/data/backup/offsite/now"),
                        ("post", "/settings/data/backup/drill")):
        assert getattr(client, method)(url).status_code in (302, 403, 404)
