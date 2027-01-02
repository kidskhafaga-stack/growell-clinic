"""Authentication routes: login, logout and language switching."""
from datetime import datetime, timedelta

from flask import (
    flash,
    get_flashed_messages,
    jsonify,
    redirect,
    request,
    render_template,
    session,
    url_for,
)
from werkzeug.routing import BuildError
from flask_login import current_user, login_required, login_user, logout_user

from app.blueprints.auth import auth_bp
from app.extensions import db
from app.i18n import set_locale, t
from app.models import ActivityLog, Setting, User
from app.utils.decorators import client_ip
from app.utils.rate_limit import LOGIN_PER_MINUTE, limit
from app.utils.safe_redirect import same_site_path


def _is_safe_next(target):
    """Only allow same-app relative redirects after login
    (``utils/safe_redirect``: no ``/\\host``, no ``//host``, no scheme)."""
    return same_site_path(target) is not None


def _lockout_config():
    """(max_attempts, window_minutes) for the failed-login lockout; 0 attempts
    disables it. Defaults: 5 attempts / 15 minutes."""
    def _int(key, default):
        try:
            return max(0, int(Setting.get(key, str(default)) or default))
        except (TypeError, ValueError):
            return default
    return _int("login_max_attempts", 5), _int("login_lockout_minutes", 15)


def _recent_failures(username, minutes):
    """How many failed sign-ins this username has had within the window."""
    since = datetime.utcnow() - timedelta(minutes=minutes)
    return (ActivityLog.query
            .filter(ActivityLog.action == "login_failed",
                    ActivityLog.detail == username[:80],
                    ActivityLog.created_at >= since).count())


@auth_bp.route("/login", methods=["GET", "POST"])
# The lockout below counts failures per *username*, which does nothing about
# one machine trying a thousand different names — every one of them is on its
# first attempt. This counts the caller instead.
@limit("login", LOGIN_PER_MINUTE)
def login():
    return _for_the_morph(_login())


def _asked_by_the_morph():
    """The sign-in page's own button (login.html) asks for the answer as
    JSON, to play its transition before it goes — as the code boxes do
    (`two_factor._asked_by_the_boxes`). Everything else gets the page."""
    return request.method == "POST" and request.headers.get("X-Login-Morph") == "1"


def _for_the_morph(resp):
    """The same answer, said to the animated button: where to go next, or
    why not. The checks, the lockout and the session are exactly the
    page's — only the wrapping changes."""
    if not _asked_by_the_morph():
        return resp
    status = 200
    if isinstance(resp, tuple):
        resp, status = resp[0], resp[1]
    if getattr(resp, "status_code", None) in (301, 302, 303, 307, 308):
        return jsonify(ok=True, next=resp.location)
    # Not signed in: the reason the page would have flashed, said by the
    # button instead — and taken, so it does not greet the next page.
    said = get_flashed_messages(with_categories=True)
    category, message = said[-1] if said else ("danger", t("auth.invalid_credentials"))
    return jsonify(ok=False, message=message, category=category), status


def _login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        remember = bool(request.form.get("remember_me"))

        # The device first (SECURITY_PLAN أ-٢): too many wrong passwords from
        # this desk, whatever names they were for. Refused without reading
        # the password and without counting the try, and the message says
        # how long is left.
        from app.utils import device_lock

        until = device_lock.locked_until(client_ip())
        if until is not None:
            left = device_lock.minutes_left(until)
            ActivityLog.record(
                "login_device_locked", user_id=None, entity="user",
                detail=username[:80], ip_address=client_ip())
            db.session.commit()
            flash(t("auth.device_locked").replace("{n}", str(left)), "danger")
            return render_template("auth/login.html"), 429

        # Brute-force guard: after N failed attempts within the window, refuse
        # further tries (without touching the password) until it elapses.
        max_attempts, window = _lockout_config()
        if username and max_attempts and _recent_failures(username, window) >= max_attempts:
            ActivityLog.record(
                "login_locked", user_id=None, entity="user",
                detail=username[:80], ip_address=client_ip())
            db.session.commit()
            flash(t("auth.too_many_attempts").replace("{n}", str(window)), "danger")
            return render_template("auth/login.html"), 429

        user = User.query.filter_by(username=username).first()

        if user is None or not user.check_password(password):
            # Audit failed sign-ins (wrong user or password) so brute-force
            # attempts are visible — the username tried is kept, never the
            # password. Attributed to the user id when the name matched.
            ActivityLog.record(
                "login_failed", user_id=(user.id if user else None),
                entity="user", detail=username[:80], ip_address=client_ip(),
            )
            db.session.commit()
            # This try may be the one that locks the desk — say so now
            # rather than on the next try.
            from app.utils import device_lock

            until = device_lock.locked_until(client_ip())
            if until is not None:
                flash(t("auth.device_locked").replace(
                    "{n}", str(device_lock.minutes_left(until))), "danger")
                return render_template("auth/login.html"), 429
            flash(t("auth.invalid_credentials"), "danger")
            return render_template("auth/login.html"), 401

        if not user.is_active:
            ActivityLog.record(
                "login_disabled", user_id=user.id, entity="user",
                entity_id=user.id, detail=username[:80], ip_address=client_ip(),
            )
            db.session.commit()
            flash(t("auth.account_disabled"), "warning")
            return render_template("auth/login.html"), 403

        # The developer's account signs in only through a window the owner
        # opened for it (see `app.models.support_access`). The right password
        # with the door shut is logged — somebody holding it is the fact the
        # owner most needs to know.
        if user.is_vendor:
            from app.utils.support_access import open_window
            if open_window(user) is None:
                ActivityLog.record(
                    "login_support_closed", user_id=user.id, entity="user",
                    entity_id=user.id, detail=username[:80],
                    ip_address=client_ip())
                db.session.commit()
                flash(t("support.door_shut"), "warning")
                return render_template("auth/login.html"), 403

        # The second step (SECURITY_PLAN أ-٤): with an authenticator set
        # up, the password alone does not sign in. The account waits in the
        # session for five minutes, for the code — and nothing is opened.
        from app.utils import two_factor

        if two_factor.enabled(user) and not two_factor.bypassed():
            session["twofa_pending"] = {
                "uid": user.id, "remember": remember,
                "next": request.args.get("next") or "",
                "at": datetime.utcnow().timestamp(), "misses": 0}
            return redirect(url_for("auth.verify_code"))
        if two_factor.enabled(user):
            ActivityLog.record(
                "login_2fa_bypassed", user_id=user.id, entity="user",
                entity_id=user.id, detail=username[:80],
                ip_address=client_ip())
        return finish_login(user, remember, request.args.get("next"))

    return render_template("auth/login.html")




def finish_login(user, remember, next_page=None):
    """Everything after the person is known to be who they say: the
    password alone, or the password and then the code."""
    from app.utils.two_factor import drop_gate

    drop_gate()
    # The device's own row and token (SECURITY_PLAN أ-٥), before the login,
    # so the token is inside it — and inside the «remember me» cookie.
    from app.utils import user_sessions

    row = user_sessions.start(user, client_ip())
    login_user(user, remember=remember)
    # Apply the user's preferred UI language (doctors default to English).
    if user.language:
        set_locale(user.language)
    user.last_login_at = datetime.utcnow()
    # «New device» and «after hours» ride on the row (SECURITY_PLAN أ-٥ (٣)).
    ActivityLog.record(
        "login", user_id=user.id, entity="user", entity_id=user.id,
        ip_address=client_ip(), detail=",".join(row.flags) or None,
    )
    db.session.commit()

    flash(t("auth.welcome_back", name=user.display_name(session.get("lang", "ar"))), "success")

    # A temporary password, then the reminder to set the code up
    # (SECURITY_PLAN أ-٤), before the person's own home screen.
    from app.blueprints.auth.two_factor import after_password

    first = after_password(user)
    if first:
        return redirect(first)
    if _is_safe_next(next_page):
        return redirect(same_site_path(next_page))
    # Honour the user's preferred landing page, if set and openable.
    # `can_access` alone was not enough: a module switched off after
    # somebody chose it still builds a URL and still passes the permission
    # check, so signing in landed them on a 404 every single time. The
    # stored choice is left alone — switching the module back on restores
    # the home screen they picked.
    landing = user.default_landing
    if landing and user.can_open(landing):
        try:
            ep = "main.dashboard" if landing == "dashboard" else f"{landing}.index"
            return redirect(url_for(ep))
        except BuildError:
            pass
    return redirect(url_for("main.dashboard"))


@auth_bp.route("/logout")
@login_required
def logout():
    ActivityLog.record(
        "logout", user_id=current_user.id, entity="user",
        entity_id=current_user.id, ip_address=client_ip(),
    )
    from app.utils import user_sessions

    user_sessions.end_current("logout")
    db.session.commit()
    logout_user()
    flash(t("auth.logged_out"), "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/lang/<lang>")
def set_language(lang):
    """Switch UI language and return to the referring page."""
    set_locale(lang)
    target = request.referrer
    if target and target.startswith(request.host_url):
        return redirect(target)
    return redirect(url_for("main.dashboard"))
