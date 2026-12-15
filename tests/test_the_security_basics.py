"""SECURITY_PLAN أ-٢ — the basics: a locked desk, a logged change of access,
a password long enough, and the security screens for the administrator only.

* **The device.** Five wrong passwords from one desk in five minutes lock
  that desk for fifteen, whatever names were typed — the username lock never
  saw a script that tries a new name each time. The refusal says how long is
  left, does not read the password, and does not count as another try.
* **Before and after.** A role changed, an account switched off, a role's
  modules edited: each written with what it was and what it became. A
  password change is written as having happened — never the password.
* **Eight characters**, wherever a person sets a password; the clinic may
  ask for more, never less.
* **The security screens** answer an administrator only — a role holding
  every module and every capability is still refused, read and write.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

DESK = {"REMOTE_ADDR": "10.0.0.5"}
OTHER = {"REMOTE_ADDR": "10.0.0.9"}


def _client(clinic, env=DESK):
    client = clinic["app"].test_client()
    client.environ_base.update(env)
    return client


def _wrong(client, username="nobody"):
    return client.post("/login", data={"username": username, "password": "wrong-one"})


def _right(client, username="doc"):
    return client.post("/login", data={"username": username, "password": "secret"})


def _says(resp, minutes):
    """The refusal names the minutes left, in either language."""
    page = resp.get_data(as_text=True)
    return f"بعد {minutes} دقيقة" in page or f"in {minutes} minutes" in page


def _log(clinic, action):
    from app.models import ActivityLog

    with clinic["app"].app_context():
        return [(r.detail or "") for r in
                ActivityLog.query.filter_by(action=action)
                .order_by(ActivityLog.id).all()]


def _age_failures(clinic, minutes):
    """Move every wrong password back in time, as if ``minutes`` had passed."""
    from app.extensions import db
    from app.models import ActivityLog

    with clinic["app"].app_context():
        for row in ActivityLog.query.filter(ActivityLog.action.in_(
                ("login_failed", "login_device_locked"))):
            row.created_at = row.created_at - timedelta(minutes=minutes)
        db.session.commit()


# ------------------------------------------------------------ the device ---
def test_five_wrong_names_from_one_desk_lock_the_desk(clinic):
    """Every try is a different name, so the username lock never fires — the
    device lock does, on the fifth, and says how long is left."""
    client = _client(clinic)
    for i in range(4):
        assert _wrong(client, f"guess{i}").status_code == 401
    fifth = _wrong(client, "guess4")
    assert fifth.status_code == 429
    assert _says(fifth, 15)

    # The right password for a real account, from the locked desk: refused,
    # and the password is not even looked at.
    locked = _right(client)
    assert locked.status_code == 429
    assert _log(clinic, "login_device_locked")


def test_the_lock_is_the_desk_not_the_clinic(clinic):
    """Another desk signs in while this one waits."""
    desk = _client(clinic)
    for i in range(5):
        _wrong(desk, f"guess{i}")
    assert _right(desk).status_code == 429
    other = _client(clinic, OTHER)
    assert _right(other).status_code == 302


def test_waiting_the_time_out_works_and_refusals_do_not_extend_it(clinic):
    """Tries while locked are not counted, so the lock ends fifteen minutes
    after the fifth wrong password however often the desk tried meanwhile."""
    client = _client(clinic)
    for i in range(5):
        _wrong(client, f"guess{i}")
    for _ in range(3):
        assert _right(client).status_code == 429
    assert len(_log(clinic, "login_failed")) == 5

    _age_failures(clinic, 14)
    assert _right(client).status_code == 429
    _age_failures(clinic, 2)
    assert _right(client).status_code == 302


def test_wrong_tries_spread_beyond_the_window_do_not_lock(clinic):
    client = _client(clinic)
    for i in range(4):
        _wrong(client, f"guess{i}")
    _age_failures(clinic, 6)
    assert _wrong(client, "late").status_code == 401
    assert _right(client).status_code == 302


def test_the_message_counts_down(clinic):
    from app.utils import device_lock

    client = _client(clinic)
    for i in range(5):
        _wrong(client, f"guess{i}")
    _age_failures(clinic, 10)
    with clinic["app"].app_context():
        until = device_lock.locked_until("10.0.0.5")
        assert until is not None
        assert device_lock.minutes_left(until) == 5
    assert _says(_right(client), 5)


def test_attempts_zero_switches_the_device_lock_off(clinic):
    from app.extensions import db
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("login_device_attempts", "0")
        db.session.commit()
    client = _client(clinic)
    for i in range(7):
        assert _wrong(client, f"guess{i}").status_code == 401
    assert _right(client).status_code == 302


def test_the_numbers_come_from_the_settings(clinic):
    from app.extensions import db
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("login_device_attempts", "3")
        Setting.set("login_device_block", "30")
        db.session.commit()
    client = _client(clinic)
    _wrong(client, "a")
    _wrong(client, "b")
    third = _wrong(client, "c")
    assert third.status_code == 429
    assert _says(third, 30)


def test_the_username_lock_still_stands_beside_it(clinic):
    """Five wrong passwords for «doc» from five desks: no desk is locked,
    and «doc» is — the older guard is untouched."""
    for i in range(5):
        _wrong(_client(clinic, {"REMOTE_ADDR": f"10.0.1.{i}"}), "doc")
    assert _right(_client(clinic, {"REMOTE_ADDR": "10.0.2.1"})).status_code == 429


# ------------------------------------------------------- before / after ---
def test_a_users_role_change_is_written_old_and_new(clinic):
    client = clinic["sign_in"]("boss")
    uid = clinic["ids"]["desk"]
    resp = client.post(f"/users/{uid}/edit", data={
        "username": "desk", "full_name": "الاستقبال", "role": "doctor",
        "is_active": "1"})
    assert resp.status_code == 302
    line = _log(clinic, "user.update")[-1]
    assert line.startswith("desk")
    assert "role: reception → doctor" in line


def test_switching_an_account_off_is_written(clinic):
    client = clinic["sign_in"]("boss")
    uid = clinic["ids"]["accountant"]
    client.post(f"/users/{uid}/edit", data={
        "username": "acct", "full_name": "المحاسب", "role": "accountant"})
    assert "is_active: yes → no" in _log(clinic, "user.update")[-1]


def test_a_password_set_by_the_admin_is_written_without_the_password(clinic):
    client = clinic["sign_in"]("boss")
    uid = clinic["ids"]["desk"]
    client.post(f"/users/{uid}/edit", data={
        "username": "desk", "full_name": "الاستقبال", "role": "reception",
        "is_active": "1", "password": "Correct-Horse-9"})
    lines = _log(clinic, "user.password")
    assert lines and "password: changed" in lines[-1]
    from app.models import ActivityLog

    with clinic["app"].app_context():
        every = " ".join((r.detail or "") for r in ActivityLog.query.all())
    assert "Correct-Horse-9" not in every


def test_a_password_changed_on_ones_own_profile_is_written(clinic):
    client = clinic["sign_in"]("doc")
    client.post("/profile", data={"full_name": "د. أحمد",
                                  "password": "Longer-Pass-1"})
    assert any("password: changed" in x for x in _log(clinic, "profile.password"))


def test_a_role_edited_on_the_roles_screen_is_written(clinic):
    """This screen used to change what a role reaches and write nothing."""
    from app.extensions import db
    from app.models import Role

    client = clinic["sign_in"]("boss")
    with clinic["app"].app_context():
        from app.cli import _ensure_default_roles

        _ensure_default_roles()
        db.session.commit()
        role = Role.query.filter_by(name="reception").first()
        rid = role.id
        mods = list(role.module_list)
    keep = [m for m in mods if m != "appointments"]
    client.post(f"/users/roles/{rid}/edit", data={
        "label_ar": "الاستقبال", "modules": keep + ["finance"]})
    line = _log(clinic, "role.update")[-1]
    assert line.startswith("reception")
    assert "+finance" in line
    if "appointments" in mods:
        assert "−appointments" in line


def test_a_role_deleted_is_written_with_what_it_reached(clinic):
    client = clinic["sign_in"]("boss")
    client.post("/users/roles/new", data={"name": "frontdesk",
                                          "label_ar": "مكتب", "modules": ["patients"]})
    assert "+patients" in _log(clinic, "role.create")[-1]
    from app.models import Role

    with clinic["app"].app_context():
        rid = Role.query.filter_by(name="frontdesk").first().id
    client.post(f"/users/roles/{rid}/delete")
    assert "−patients" in _log(clinic, "role.delete")[-1]


def test_the_lock_settings_changed_are_written(clinic):
    client = clinic["sign_in"]("boss")
    client.post("/settings/", data={"login_device_attempts": "0"})
    lines = _log(clinic, "settings.security")
    assert lines and "login_device_attempts" in lines[-1]


def test_describe_says_only_what_changed():
    from app.utils.access_audit import describe

    assert describe({"role": "a", "is_active": True},
                    {"role": "a", "is_active": True}) == ""
    assert describe({"modules": ["a", "b"]}, {"modules": ["b", "c"]}) \
        == "modules: +c −a"
    assert describe({}, {}, password_changed=True) == "password: changed"


# ------------------------------------------------------------ password ---
def test_a_new_user_needs_eight_characters(clinic):
    from app.models import User

    client = clinic["sign_in"]("boss")
    short = client.post("/users/new", data={
        "username": "nurse1", "full_name": "ممرضة", "role": "reception",
        "is_active": "1", "password": "1234567"})
    assert short.status_code == 200
    with clinic["app"].app_context():
        assert User.query.filter_by(username="nurse1").first() is None
    client.post("/users/new", data={
        "username": "nurse1", "full_name": "ممرضة", "role": "reception",
        "is_active": "1", "password": "12345678"})
    with clinic["app"].app_context():
        assert User.query.filter_by(username="nurse1").first() is not None


def test_a_short_password_on_the_profile_saves_nothing(clinic):
    from app.models import User

    client = clinic["sign_in"]("doc")
    client.post("/profile", data={"full_name": "اسم تاني", "password": "short"})
    with clinic["app"].app_context():
        doc = User.query.filter_by(username="doc").first()
        assert doc.full_name == "د. أحمد"
        assert doc.check_password("secret")


def test_the_clinic_may_ask_more_never_less(clinic):
    from app.extensions import db
    from app.models import Setting
    from app.utils.passwords import min_length, too_short

    with clinic["app"].app_context():
        Setting.set("password_min_length", "4")
        db.session.commit()
        assert min_length() == 8
        Setting.set("password_min_length", "12")
        db.session.commit()
        assert min_length() == 12
        assert too_short("elevenchars")
        assert not too_short("twelve-chars")


def test_an_old_short_password_still_signs_in(clinic):
    """The fixture's accounts all have «secret» — six characters."""
    assert _right(_client(clinic)).status_code == 302


def test_the_boxes_say_the_minimum(clinic):
    client = clinic["sign_in"]("boss")
    assert 'minlength="8"' in client.get("/users/new").get_data(as_text=True)
    assert 'minlength="8"' in client.get("/profile").get_data(as_text=True)


# ------------------------------------------------ the security screens ---
# Read and write, answered to an administrator only. Each is checked with a
# role that holds every module a role can hold and every capability there
# is — so nothing but `is_admin` stands between it and the screen.
SECURITY_ENDPOINTS = (
    "settings.index", "settings.data_tools", "settings.backup_settings",
    "settings.backup_create", "settings.backup_restore", "settings.backup_download",
    "settings.backup_upload", "settings.backup_delete", "settings.backup_password_set",
    "settings.backup_offsite_set", "settings.backup_offsite_now",
    "settings.backup_drill_now", "settings.licence", "settings.licence_install",
    "settings.support", "settings.ai_test", "settings.ai_models",
    "settings.update_check_now", "settings.reset_data",
    "users.index", "users.create", "users.edit", "users.delete",
    "users.roles", "users.role_new", "users.role_edit", "users.role_delete",
    "users.permissions", "users.permissions_save", "users.capability_grant",
    "users.capability_revoke", "users.audit",
    "messages.channels_connect", "messages.sms_save", "messages.sms_test",
)


@pytest.fixture()
def everything_but_admin(clinic):
    from app.extensions import db
    from app.models import Setting, User
    from app.models.permissions import CAPABILITIES, MODULES
    from app.models.role import Role

    with clinic["app"].app_context():
        for module in MODULES:
            Setting.set(f"mod_enabled:{module}", "1")
        role = Role(name="nearly", label_ar="تقريباً", is_admin=False)
        role.set_modules(MODULES)
        role.set_capabilities(CAPABILITIES)
        db.session.add(role)
        user = User(username="nearly", full_name="تقريباً", role="nearly",
                    is_active=True)
        user.set_password("secret")
        db.session.add(user)
        db.session.commit()
    return clinic["sign_in"]("nearly")


def test_every_security_screen_refuses_a_role_with_everything_else(clinic,
                                                                   everything_but_admin):
    from test_permission_sweep import _fill

    app = clinic["app"]
    seen, answered = set(), []
    with app.app_context():
        for rule in app.url_map.iter_rules():
            if rule.endpoint not in SECURITY_ENDPOINTS:
                continue
            seen.add(rule.endpoint)
            url = _fill(rule)
            for method in ("GET", "POST"):
                if method not in rule.methods:
                    continue
                call = everything_but_admin.get if method == "GET" else everything_but_admin.post
                code = call(url, follow_redirects=False).status_code
                if code != 403:
                    answered.append((method, rule.rule, code))
    assert seen == set(SECURITY_ENDPOINTS), set(SECURITY_ENDPOINTS) - seen
    assert not answered, answered
