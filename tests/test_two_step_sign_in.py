"""SECURITY_PLAN أ-٤ — two-step sign-in and the temporary password.

The owner, 14 Dec 2026: «التحقق بخطوتين من البرنامج اللي بتعمل كود مؤقت —
للطبيب ومالك الجهاز».

* **The code** is RFC 6238 — the RFC's own test vectors hold — so Google
  and Microsoft Authenticator make the same six digits. A code is good
  once; the secret is not stored in clear.
* **Sign-in** stops after the password until the code is right; the
  emergency codes work once each.
* **Required** for the owner, administrators and doctors out of the box;
  «بعدين» a few times, then the setup screen is the only screen.
* **The owner** clears a lost phone; nobody else. ``disable_2fa.txt`` on the
  server skips the step for everyone and rings the bell.
* **A password an administrator sets** is changed at its first use.
"""
import base64
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


@pytest.fixture()
def secured(clinic, tmp_path):
    from app.extensions import db
    from app.models import Setting, User

    app = clinic["app"]
    app.config["TWO_FACTOR_FOLDER"] = str(tmp_path)
    app.config["OWNER_LOCK_PATH"] = str(tmp_path / "owner.lock")
    with app.app_context():
        Setting.set("two_factor_required", "owner_admins_doctors")
        Setting.set("temp_password_first_login", "1")
        Setting.set("facility_configured", "1")
        db.session.get(User, clinic["ids"]["admin"]).is_super_admin = True
        db.session.commit()
    clinic["folder"] = tmp_path
    return clinic


def _password(client, username):
    return client.post("/login", data={"username": username, "password": "secret"})


def _turn_on(clinic, username="doc"):
    """Set the app up for ``username`` directly; returns the secret."""
    from app.extensions import db
    from app.models import User
    from app.utils import two_factor

    with clinic["app"].app_context():
        user = User.query.filter_by(username=username).first()
        two_factor.start_setup(user, "google")
        secret = two_factor.pending_secret(user)
        assert two_factor.finish_setup(
            user, two_factor.code_at(secret, two_factor.current_step() - 1))
        codes = two_factor.make_backup_codes(user)
        db.session.commit()
    return secret, codes


def _now_code(secret):
    from app.utils import two_factor
    return two_factor.code_at(secret, two_factor.current_step())


# ------------------------------------------------------------- the code ---
def test_the_rfc_6238_vectors(clinic):
    from app.utils import two_factor

    secret = base64.b32encode(b"12345678901234567890").decode()
    for when, expected in ((59, "94287082"), (1111111109, "07081804"),
                           (1111111111, "14050471"), (1234567890, "89005924"),
                           (2000000000, "69279037"), (20000000000, "65353130")):
        assert two_factor.code_at(secret, when // 30, digits=8) == expected


def test_a_code_is_good_once_and_one_step_either_side(clinic):
    from app.utils import two_factor

    secret = two_factor.new_secret()
    now = time.time()
    here = two_factor.current_step(now)
    step = two_factor.verify(secret, two_factor.code_at(secret, here), now=now)
    assert step == here
    assert two_factor.verify(secret, two_factor.code_at(secret, here),
                             last_step=step, now=now) is None
    assert two_factor.verify(secret, two_factor.code_at(secret, here - 1), now=now)
    assert two_factor.verify(secret, two_factor.code_at(secret, here - 3), now=now) is None


def test_the_secret_is_not_kept_in_clear(secured):
    from app.extensions import db
    from app.models import UserSecurity

    secret, _ = _turn_on(secured)
    with secured["app"].app_context():
        row = UserSecurity.query.filter_by(user_id=secured["ids"]["doctor"]).first()
        assert secret not in row.totp_secret
    # The key lives beside the database, never in it.
    assert (secured["folder"] / "two_factor.key").exists()


# ------------------------------------------------------------- sign-in ----
def test_the_password_alone_does_not_sign_in(secured):
    secret, _ = _turn_on(secured)
    client = secured["app"].test_client()
    resp = _password(client, "doc")
    assert resp.status_code == 302 and resp.location.endswith("/login/verify")
    # Nothing opens yet.
    assert client.get("/patients/").status_code in (302, 401)
    assert "data-six-boxes" in client.get("/login/verify").get_data(as_text=True)

    wrong = client.post("/login/verify", data={"code": "000000"})
    assert wrong.status_code == 200
    resp = client.post("/login/verify", data={"code": _now_code(secret)})
    assert resp.status_code == 302 and "/login" not in resp.location
    assert client.get("/patients/").status_code == 200


def test_an_emergency_code_works_once(secured):
    _secret, codes = _turn_on(secured)
    client = secured["app"].test_client()
    _password(client, "doc")
    resp = client.post("/login/backup", data={"code": codes[0].lower()})
    assert resp.status_code == 302 and "/login" not in resp.location
    client.get("/logout")

    _password(client, "doc")
    again = client.post("/login/backup", data={"code": codes[0]})
    assert again.status_code == 200          # refused, still on the code page
    from app.utils import two_factor
    from app.models import User
    with secured["app"].app_context():
        assert two_factor.codes_left(User.query.filter_by(username="doc").first()) == 7


def test_five_wrong_codes_send_back_to_the_password(secured):
    _turn_on(secured)
    client = secured["app"].test_client()
    _password(client, "doc")
    for _ in range(4):
        assert client.post("/login/verify", data={"code": "000000"}).status_code == 200
    fifth = client.post("/login/verify", data={"code": "000000"})
    assert fifth.status_code == 302 and fifth.location.endswith("/login")
    assert client.get("/login/verify").location.endswith("/login")


# ------------------------------------------------------- required / later -
def test_required_people_are_reminded_then_held_to_the_setup_screen(secured):
    client = secured["app"].test_client()
    resp = _password(client, "doc")
    assert resp.location.endswith("/account/security/setup")
    page = client.get("/account/security/setup").get_data(as_text=True)
    assert "data-later" in page and "3" in page
    for _ in range(3):
        assert client.post("/account/security/later").status_code == 302
    # No «later» left: every screen leads to the setup screen.
    assert client.get("/patients/").location.endswith("/account/security/setup")
    assert "data-later" not in client.get("/account/security/setup").get_data(as_text=True)
    # Logging out still works.
    assert client.get("/logout").status_code == 302


def test_a_receptionist_is_not_asked(secured):
    client = secured["app"].test_client()
    resp = _password(client, "desk")
    assert "/account/security" not in resp.location


def test_setting_it_up_from_the_screen(secured):
    from app.models import User
    from app.utils import two_factor

    client = secured["app"].test_client()
    _password(client, "doc")
    client.post("/account/security/setup", data={"app": "microsoft"})
    page = client.get("/account/security/scan").get_data(as_text=True)
    assert "<svg" in page and "data-secret" in page
    with secured["app"].app_context():
        secret = two_factor.pending_secret(User.query.filter_by(username="doc").first())
    assert client.post("/account/security/scan",
                       data={"code": "123456" if _now_code(secret) != "123456"
                             else "654321"}).status_code == 200
    done = client.post("/account/security/scan", data={"code": _now_code(secret)})
    page = done.get_data(as_text=True)
    assert page.count("data-code>") == 8
    status = client.get("/account/security").get_data(as_text=True)
    assert "Microsoft Authenticator" in status


# --------------------------------------------------- the owner's reset ----
def test_only_the_owner_clears_a_lost_phone(secured):
    from app.extensions import db
    from app.models import User
    from app.utils import two_factor

    _turn_on(secured)
    doc = secured["ids"]["doctor"]
    with secured["app"].app_context():
        second = User(username="boss2", full_name="مدير", role="admin", is_active=True)
        second.set_password("secret")
        db.session.add(second)
        db.session.commit()
    other = secured["app"].test_client()
    _password(other, "boss2")
    other.post("/account/security/later")
    assert other.post(f"/users/{doc}/two-factor/reset").status_code == 403

    owner = secured["app"].test_client()
    _password(owner, "boss")
    owner.post("/account/security/later")
    page = owner.get("/users/").get_data(as_text=True)
    assert "data-2fa-reset" in page and 'data-mark-2fa="on"' in page
    assert owner.post(f"/users/{doc}/two-factor/reset").status_code == 302
    with secured["app"].app_context():
        assert not two_factor.enabled(db.session.get(User, doc))


def test_the_emergency_file_skips_the_step_and_rings_the_bell(secured):
    from app.extensions import db
    from app.models import ActivityLog, User
    from app.utils import notifications

    _turn_on(secured)
    (secured["folder"] / "disable_2fa.txt").write_text("phone lost")
    client = secured["app"].test_client()
    resp = _password(client, "doc")
    assert "/login/verify" not in resp.location
    with secured["app"].app_context():
        assert ActivityLog.query.filter_by(action="login_2fa_bypassed").count() == 1
        notifications.invalidate()
        keys = [i["key"] for i in notifications.get_notifications(
            db.session.get(User, secured["ids"]["admin"]))]
        assert "two_factor_bypassed" in keys


# ----------------------------------------------------- temporary password -
def test_a_password_an_administrator_sets_is_changed_first(secured):
    admin = secured["app"].test_client()
    _password(admin, "boss")
    admin.post("/account/security/later")
    admin.post("/users/new", data={"username": "nour", "full_name": "نور",
                                   "role": "reception", "password": "Temp-pass-1",
                                   "is_active": "1"})
    page = admin.get("/users/").get_data(as_text=True)
    assert "data-mark-temp" in page

    client = secured["app"].test_client()
    resp = client.post("/login", data={"username": "nour", "password": "Temp-pass-1"})
    assert resp.location.endswith("/account/password/first")
    assert client.get("/patients/").location.endswith("/account/password/first")
    same = client.post("/account/password/first",
                       data={"password": "Temp-pass-1", "confirm": "Temp-pass-1"})
    assert same.status_code == 200
    differ = client.post("/account/password/first",
                         data={"password": "Mine-only-22", "confirm": "Mine-only-23"})
    assert differ.status_code == 200
    ok = client.post("/account/password/first",
                     data={"password": "Mine-only-22", "confirm": "Mine-only-22"})
    assert ok.status_code == 302
    assert client.get("/patients/").status_code == 200


def test_off_on_a_test_run_unless_asked(clinic):
    """The default the suite runs with: nobody is stopped."""
    client = clinic["app"].test_client()
    resp = _password(client, "doc")
    assert "/account/" not in resp.location and "/login/verify" not in resp.location


def test_the_profile_has_the_door(secured):
    client = secured["app"].test_client()
    _password(client, "desk")
    assert "data-to-2fa" in client.get("/profile").get_data(as_text=True)
