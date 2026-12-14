"""SECURITY_PLAN أ-٣ — «مالك البرنامج وحدش يقدر يغيره» (the owner, 14 Dec 2026).

* **The file decides.** The owner is the account an ``owner.lock`` on the
  server names, by id and username. A box ticked in the database — by a
  screen or by an old backup restored — makes nobody the owner.
* **The owner's operations**, refused on the server for anybody else:
  deleting a user, making or promoting an administrator, editing another
  administrator. The buttons say so instead of leading to the refusal.
* **Nobody changes their own role**, switches themselves off, or widens
  their own access. The owner's role and status are nobody's to change —
  the owner's own included.
* **A user with records is switched off, not deleted**, so what they wrote
  keeps their name.
* **A file changed from outside** rings the bell for administrators and is
  written in the activity log. Moving the ownership is ``flask set-owner``
  on the server machine — no screen does it.
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


@pytest.fixture()
def owned(clinic, tmp_path):
    """The clinic with an owner file: ``boss`` is the owner, ``boss2`` is a
    second administrator."""
    from app.extensions import db
    from app.models import User

    app = clinic["app"]
    app.config["OWNER_LOCK_PATH"] = str(tmp_path / "owner.lock")
    with app.app_context():
        boss = db.session.get(User, clinic["ids"]["admin"])
        boss.is_super_admin = True
        # An owner signing in to an unconfigured program is sent to the
        # setup wizard; this clinic was set up long ago.
        from app.models import Setting
        Setting.set("facility_configured", "1")
        second = User(username="boss2", full_name="مدير تاني", role="admin",
                      is_active=True)
        second.set_password("secret")
        db.session.add(second)
        db.session.commit()
        clinic["ids"]["admin2"] = second.id
    clinic["lock"] = tmp_path / "owner.lock"
    return clinic


def _user(clinic, user_id):
    from app.extensions import db
    from app.models import User

    with clinic["app"].app_context():
        u = db.session.get(User, user_id)
        return None if u is None else {"role": u.role, "active": u.is_active,
                                       "username": u.username,
                                       "owner": u.is_owner}


def _form(clinic, user_id, **changes):
    """The edit form as the screen would post it for ``user_id``."""
    from app.extensions import db
    from app.models import User

    with clinic["app"].app_context():
        u = db.session.get(User, user_id)
        data = {"username": u.username, "full_name": u.full_name,
                "role": u.role, "is_active": "1" if u.is_active else ""}
    data.update(changes)
    return {k: v for k, v in data.items() if v != ""}


# ----------------------------------------------------------- the file -----
def test_the_file_names_the_owner_and_a_ticked_box_does_not(owned):
    from app.extensions import db
    from app.models import User
    from app.utils import owner_lock

    with owned["app"].app_context():
        rec = owner_lock.record()
        assert rec["user_id"] == owned["ids"]["admin"]
        assert rec["username"] == "boss"
        assert json.loads(owned["lock"].read_text())["username"] == "boss"

        # An old backup restored, or a box ticked: boss2 is "super admin" in
        # the database — and still not the owner.
        second = db.session.get(User, owned["ids"]["admin2"])
        second.is_super_admin = True
        db.session.commit()
        assert second.is_owner is False
        assert db.session.get(User, owned["ids"]["admin"]).is_owner is True


def test_no_file_on_a_test_run_keeps_the_old_rule(clinic):
    from app.extensions import db
    from app.models import User
    from app.utils import owner_lock

    with clinic["app"].app_context():
        assert owner_lock.path() is None
        assert owner_lock.active() is False
        boss = db.session.get(User, clinic["ids"]["admin"])
        assert boss.is_owner is False
        boss.is_super_admin = True
        assert boss.is_owner is True


# ------------------------------------------------- the owner's operations --
@pytest.mark.parametrize("method,path,data", [
    ("post", "/users/{desk}/delete", None),
    ("get", "/users/{admin}/edit", None),
    ("post", "/users/{admin}/edit", "admin"),
    ("post", "/users/new", "new_admin"),
    ("post", "/users/{desk}/edit", "promote_desk"),
])
def test_a_second_administrator_is_refused_the_owners_operations(owned, method,
                                                                 path, data):
    client = owned["sign_in"]("boss2")
    ids = owned["ids"]
    url = path.format(desk=ids["desk"], admin=ids["admin"])
    if data == "admin":
        body = _form(owned, ids["admin"], full_name="غيّرته")
    elif data == "new_admin":
        body = {"username": "sneaky", "full_name": "مدير جديد", "role": "admin",
                "password": "long-enough-1", "is_active": "1"}
    elif data == "promote_desk":
        body = _form(owned, ids["desk"], role="admin")
    else:
        body = {}
    resp = getattr(client, method)(url, data=body)
    assert resp.status_code == 403

    # Nothing happened.
    assert _user(owned, ids["desk"])["role"] == "reception"
    assert _user(owned, ids["desk"])["active"] is True
    from app.models import User
    with owned["app"].app_context():
        assert User.query.filter_by(username="sneaky").first() is None


def test_the_owner_does_them(owned):
    client = owned["sign_in"]("boss")
    ids = owned["ids"]
    resp = client.post(f"/users/{ids['desk']}/edit",
                       data=_form(owned, ids["desk"], role="admin"))
    assert resp.status_code == 302
    assert _user(owned, ids["desk"])["role"] == "admin"
    resp = client.post("/users/new", data={
        "username": "newadmin", "full_name": "مدير جديد", "role": "admin",
        "password": "long-enough-1", "is_active": "1"})
    assert resp.status_code == 302
    assert _user(owned, ids["admin2"]) is not None


def test_an_administrator_still_runs_the_ordinary_staff(owned):
    """Editing and switching off a receptionist stays an administrator's job."""
    client = owned["sign_in"]("boss2")
    ids = owned["ids"]
    resp = client.post(f"/users/{ids['desk']}/edit",
                       data=_form(owned, ids["desk"], is_active=""))
    assert resp.status_code == 302
    assert _user(owned, ids["desk"])["active"] is False


# ------------------------------------------------------ nobody themselves --
def test_nobody_changes_their_own_role_or_switches_themselves_off(owned):
    client = owned["sign_in"]("boss2")
    me = owned["ids"]["admin2"]
    assert client.post(f"/users/{me}/edit",
                       data=_form(owned, me, role="doctor")).status_code == 403
    assert client.post(f"/users/{me}/edit",
                       data=_form(owned, me, is_active="")).status_code == 403
    assert _user(owned, me) == {"role": "admin", "active": True,
                                "username": "boss2", "owner": False}
    # The rest of their own record is still theirs to keep up.
    assert client.post(f"/users/{me}/edit",
                       data=_form(owned, me, full_name="اسم جديد")).status_code == 302


def test_nobody_grants_themselves_a_capability(owned):
    client = owned["sign_in"]("boss2")
    me = owned["ids"]["admin2"]
    resp = client.post(f"/users/{me}/capabilities",
                       data={"capability": "medication_order"})
    assert resp.status_code == 403


def test_the_owners_role_and_status_are_nobodys_to_change(owned):
    client = owned["sign_in"]("boss")
    me = owned["ids"]["admin"]
    assert client.post(f"/users/{me}/edit",
                       data=_form(owned, me, role="doctor")).status_code == 403
    assert client.post(f"/users/{me}/edit",
                       data=_form(owned, me, is_active="")).status_code == 403
    assert _user(owned, me)["owner"] is True
    # And the owner cannot be deleted — by another administrator either.
    other = owned["sign_in"]("boss2")
    assert other.post(f"/users/{me}/delete").status_code == 403
    assert _user(owned, me) is not None


def test_the_owner_renaming_their_login_stays_the_owner(owned):
    client = owned["sign_in"]("boss")
    me = owned["ids"]["admin"]
    resp = client.post(f"/users/{me}/edit",
                       data=_form(owned, me, username="chief"))
    assert resp.status_code == 302
    assert _user(owned, me) == {"role": "admin", "active": True,
                                "username": "chief", "owner": True}
    assert json.loads(owned["lock"].read_text())["username"] == "chief"


# --------------------------------------------------------- deleting -------
def test_somebody_with_records_is_switched_off_not_deleted(owned):
    """The doctor has a visit in their name: deleting them would leave it
    pointing at nobody."""
    client = owned["sign_in"]("boss")
    doc = owned["ids"]["doctor"]
    resp = client.post(f"/users/{doc}/delete", follow_redirects=True)
    assert resp.status_code == 200
    assert _user(owned, doc)["active"] is False


def test_somebody_with_no_records_is_deleted(owned):
    from app.extensions import db
    from app.models import User

    with owned["app"].app_context():
        fresh = User(username="fresh", full_name="جديد", role="reception",
                     is_active=True)
        fresh.set_password("secret")
        db.session.add(fresh)
        db.session.commit()
        fresh_id = fresh.id
    client = owned["sign_in"]("boss")
    assert client.post(f"/users/{fresh_id}/delete").status_code == 302
    assert _user(owned, fresh_id) is None


# ---------------------------------------------------- the screen says so --
def test_the_list_crowns_the_owner_and_locks_the_buttons(owned):
    page = owned["sign_in"]("boss2").get("/users/").get_data(as_text=True)
    assert page.count("data-owner-crown") == 1
    assert "👑" in page
    assert "data-owner-only" in page
    assert f'action="/users/{owned["ids"]["desk"]}/delete"' not in page

    page = owned["sign_in"]("boss").get("/users/").get_data(as_text=True)
    assert f'action="/users/{owned["ids"]["desk"]}/delete"' in page
    # No delete button on the owner's own row.
    assert f'action="/users/{owned["ids"]["admin"]}/delete"' not in page


def test_the_owners_own_form_shows_the_role_fixed(owned):
    page = owned["sign_in"]("boss").get(
        f"/users/{owned['ids']['admin']}/edit").get_data(as_text=True)
    assert "data-role-fixed" in page
    assert 'id="is_super_admin"' not in page


# ------------------------------------------------- a file changed outside --
def test_a_file_changed_from_outside_rings_the_bell(owned):
    from app.models import ActivityLog, User
    from app.utils import notifications, owner_lock

    app = owned["app"]
    with app.app_context():
        assert owner_lock.check() is False         # first look: kept, no bell
        owned["lock"].write_text(json.dumps(
            {"user_id": owned["ids"]["admin2"], "username": "boss2",
             "since": "2026-12-14"}))
        assert owner_lock.check() is True
        assert ActivityLog.query.filter_by(action="owner.lock_changed").count() == 1
        from app.extensions import db
        assert db.session.get(User, owned["ids"]["admin2"]).is_owner is True
        assert db.session.get(User, owned["ids"]["admin"]).is_owner is False
        notifications.invalidate()
        keys = [i["key"] for i in notifications.get_notifications(
            db.session.get(User, owned["ids"]["admin"]))]
        assert "owner_lock_changed" in keys


def test_moving_the_ownership_is_done_on_the_server(owned):
    from app.extensions import db
    from app.models import User

    app = owned["app"]
    result = app.test_cli_runner().invoke(args=["set-owner", "boss2"])
    assert "now the program's owner" in result.output
    with app.app_context():
        assert db.session.get(User, owned["ids"]["admin2"]).is_owner is True
        assert db.session.get(User, owned["ids"]["admin"]).is_owner is False
    # A receptionist cannot be made the owner.
    result = app.test_cli_runner().invoke(args=["set-owner", "desk"])
    assert "must be an administrator" in result.output
