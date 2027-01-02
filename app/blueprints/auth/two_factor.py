"""The second sign-in step and the account's security screen (SECURITY_PLAN أ-٤).

* ``/login/verify`` — six boxes after the password; ``/login/backup`` — an
  emergency code, for «الموبايل مش معايا».
* ``/account/security`` — the app the code is on and since when, the
  emergency codes left, new codes; and setting the app up: choose it, scan
  the QR (or type the secret), the first code, then the eight emergency
  codes shown once.
* ``/account/password/first`` — a password an administrator set is
  changed at its first use, and nothing else opens until it is.

A gate on every request keeps a person on these screens while their
password is temporary, or while the code is required and «بعدين» has run
out.
"""
from datetime import datetime

from flask import (abort, flash, get_flashed_messages, jsonify, redirect,
                   render_template, request, session, url_for)
from flask_login import current_user, login_required

from app.blueprints.auth import auth_bp
from app.extensions import db
from app.i18n import t
from app.models import ActivityLog, Setting, User
from app.utils import two_factor
from app.utils.decorators import client_ip

PENDING = "twofa_pending"
PENDING_SECONDS = 300
MISSES = 5


# --------------------------------------------------------------- the gate -
@auth_bp.before_app_request
def _security_gate():
    if not current_user.is_authenticated:
        return None
    endpoint = request.endpoint or ""
    if endpoint == "static" or endpoint.startswith("auth."):
        return None
    # Worked out once per sign-in and kept in the session — no query here.
    state = two_factor.gate_state(current_user)
    if state["temp"]:
        return redirect(url_for("auth.first_password"))
    if state["setup"]:
        return redirect(url_for("auth.two_factor_setup"))
    return None


def after_password(user):
    """Where a person goes once they are signed in, before their own home:
    the temporary password first, then the reminder to set the code up."""
    if two_factor.password_is_temporary(user):
        return url_for("auth.first_password")
    if two_factor.required_for(user) and not two_factor.enabled(user):
        return url_for("auth.two_factor_setup")
    return None


# ------------------------------------------------------ the second step ---
def _pending_user():
    pending = session.get(PENDING)
    if not pending:
        return None, None
    age = datetime.utcnow().timestamp() - float(pending.get("at") or 0)
    if age > PENDING_SECONDS:
        session.pop(PENDING, None)
        flash(t("twofa.expired"), "warning")
        return None, None
    user = db.session.get(User, pending.get("uid"))
    if user is None or not user.is_active:
        session.pop(PENDING, None)
        return None, None
    return user, pending


def _missed(user, pending, kind):
    ActivityLog.record("login_2fa_failed", user_id=user.id, entity="user",
                       entity_id=user.id, detail=f"{user.username} — {kind}",
                       ip_address=client_ip())
    db.session.commit()
    pending["misses"] = int(pending.get("misses") or 0) + 1
    if pending["misses"] >= MISSES:
        # Five wrong codes: back to the password, which the device lock
        # counts.
        session.pop(PENDING, None)
        flash(t("twofa.too_many"), "danger")
        return redirect(url_for("auth.login"))
    session[PENDING] = pending
    flash(t("twofa.wrong_code"), "danger")
    return None


def _passed(user, pending, how):
    from app.blueprints.auth.routes import finish_login

    session.pop(PENDING, None)
    ActivityLog.record("login_2fa", user_id=user.id, entity="user",
                       entity_id=user.id, detail=f"{user.username} — {how}",
                       ip_address=client_ip())
    return finish_login(user, bool(pending.get("remember")),
                        pending.get("next") or None)


def _asked_by_the_boxes():
    """The six boxes ask with ``fetch`` so they can show «checking», then a
    tick or a shake, without reloading the page. Same check, same counting of
    misses, same login — only the answer comes back as a few words of JSON
    instead of a page. A browser without JavaScript posts the form as before
    and never sends this header."""
    return request.method == "POST" and request.headers.get("X-Twofa-Check") == "1"


@auth_bp.route("/login/verify", methods=["GET", "POST"])
def verify_code():
    quiet = _asked_by_the_boxes()
    user, pending = _pending_user()
    if user is None:
        if quiet:
            return jsonify(ok=False, next=url_for("auth.login"))
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        if two_factor.check_code(user, request.form.get("code")):
            done = _passed(user, pending, "app")
            if quiet:
                return jsonify(ok=True, next=done.location)
            return done
        back = _missed(user, pending, "code")
        if back is not None:
            # Five wrong codes: back to the password. The flash stays for
            # the login page to say why.
            if quiet:
                return jsonify(ok=False, next=back.location)
            return back
        if quiet:
            # The boxes say it themselves; the flash would otherwise wait and
            # greet the next page with an old «wrong code».
            get_flashed_messages()
            return jsonify(ok=False, message=t("twofa.wrong_code"))
    return render_template("auth/verify.html", backup=False, user=user)


@auth_bp.route("/login/backup", methods=["GET", "POST"])
def verify_backup():
    user, pending = _pending_user()
    if user is None:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        if two_factor.use_backup_code(user, request.form.get("code")):
            left = two_factor.codes_left(user)
            flash(t("twofa.backup_used").replace("{n}", str(left)), "warning")
            return _passed(user, pending, f"emergency code, {left} left")
        back = _missed(user, pending, "emergency code")
        if back is not None:
            return back
    return render_template("auth/verify.html", backup=True, user=user)


# --------------------------------------------------- the account screen ---
def _issuer():
    name = Setting.get("clinic_name") or ""
    return name.strip() or "PediaPro"


@auth_bp.route("/account/security")
@login_required
def two_factor_status():
    row = two_factor.security(current_user)
    return render_template(
        "auth/security.html", step="status", row=row,
        enabled=two_factor.enabled(current_user),
        required=two_factor.required_for(current_user),
        codes_left=two_factor.codes_left(current_user),
        left=two_factor.deferrals_left(current_user),
        bypassed=two_factor.bypassed())


@auth_bp.route("/account/security/setup", methods=["GET", "POST"])
@login_required
def two_factor_setup():
    if request.method == "POST":
        if two_factor.enabled(current_user):
            # Moving to a new phone: the code from the old one first, so a
            # screen left open cannot be moved to somebody else's phone.
            if not two_factor.check_code(current_user, request.form.get("code")):
                db.session.commit()
                flash(t("twofa.wrong_code"), "danger")
                return redirect(url_for("auth.two_factor_status"))
        two_factor.start_setup(current_user, request.form.get("app") or "other")
        db.session.commit()
        return redirect(url_for("auth.two_factor_scan"))
    return render_template(
        "auth/security.html", step="choose",
        required=two_factor.required_for(current_user),
        enabled=two_factor.enabled(current_user),
        left=two_factor.deferrals_left(current_user))


@auth_bp.route("/account/security/later", methods=["POST"])
@login_required
def two_factor_later():
    if two_factor.enabled(current_user):
        return redirect(url_for("main.dashboard"))
    if two_factor.deferrals_left(current_user) <= 0:
        flash(t("twofa.no_more_later"), "warning")
        return redirect(url_for("auth.two_factor_setup"))
    row = two_factor.security(current_user, create=True)
    row.deferrals = (row.deferrals or 0) + 1
    two_factor.drop_gate()
    ActivityLog.record("2fa.later", user_id=current_user.id, entity="user",
                       entity_id=current_user.id,
                       detail=f"{current_user.username} — later "
                              f"({two_factor.deferrals_left(current_user)} left)",
                       ip_address=client_ip())
    db.session.commit()
    return redirect(url_for("main.dashboard"))


@auth_bp.route("/account/security/scan", methods=["GET", "POST"])
@login_required
def two_factor_scan():
    secret = two_factor.pending_secret(current_user)
    if not secret:
        return redirect(url_for("auth.two_factor_setup"))
    if request.method == "POST":
        moving = two_factor.enabled(current_user)
        if two_factor.finish_setup(current_user, request.form.get("code")):
            codes = two_factor.make_backup_codes(current_user)
            ActivityLog.record(
                "2fa.enabled", user_id=current_user.id, entity="user",
                entity_id=current_user.id,
                detail=(f"{current_user.username} — "
                        f"{two_factor.security(current_user).totp_app}"
                        f"{' (new phone)' if moving else ''}"),
                ip_address=client_ip())
            db.session.commit()
            return render_template("auth/security.html", step="codes",
                                   codes=codes, first=True)
        flash(t("twofa.wrong_first_code"), "danger")
    uri = two_factor.provisioning_uri(secret, current_user.username, _issuer())
    return render_template(
        "auth/security.html", step="scan", qr=two_factor.qr_svg(uri),
        secret=two_factor.grouped(secret),
        app=two_factor.security(current_user).totp_app)


@auth_bp.route("/account/security/codes", methods=["POST"])
@login_required
def two_factor_codes():
    """Eight new emergency codes; the old ones stop working. Asks for a
    code from the app, so a screen left open cannot print them."""
    if not two_factor.enabled(current_user):
        abort(404)
    if not two_factor.check_code(current_user, request.form.get("code")):
        db.session.commit()
        flash(t("twofa.wrong_code"), "danger")
        return redirect(url_for("auth.two_factor_status"))
    codes = two_factor.make_backup_codes(current_user)
    ActivityLog.record("2fa.codes", user_id=current_user.id, entity="user",
                       entity_id=current_user.id,
                       detail=f"{current_user.username} — new emergency codes",
                       ip_address=client_ip())
    db.session.commit()
    return render_template("auth/security.html", step="codes", codes=codes,
                           first=False)


# -------------------------------------------------- the temporary password -
@auth_bp.route("/account/password/first", methods=["GET", "POST"])
@login_required
def first_password():
    if not two_factor.password_is_temporary(current_user):
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        from app.utils.passwords import problem

        new = request.form.get("password") or ""
        again = request.form.get("confirm") or ""
        error = problem(new)
        if not error and new != again:
            error = t("twofa.passwords_differ")
        if not error and current_user.check_password(new):
            error = t("twofa.same_as_temporary")
        if error:
            flash(error, "danger")
        else:
            current_user.set_password(new)
            two_factor.mark_temporary(current_user, False)
            from app.utils import user_sessions

            user_sessions.end_all(current_user, "password", by=current_user.id, keep_current=True)
            ActivityLog.record(
                "profile.password", user_id=current_user.id, entity="user",
                entity_id=current_user.id,
                detail=f"{current_user.username} — password: changed (first use)",
                ip_address=client_ip())
            db.session.commit()
            flash(t("twofa.password_changed"), "success")
            nxt = after_password(current_user)
            return redirect(nxt or url_for("main.dashboard"))
    return render_template("auth/first_password.html")
