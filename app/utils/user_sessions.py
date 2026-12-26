"""The devices signed in right now (SECURITY_PLAN.md أ-٥ «المراقبة»).

* ``start`` at sign-in: a row and a token. Where the clinic turned single
  login on, an ordinary account's other devices are signed out.
* ``load`` is Flask-Login's loader. The login's id is ``"<user>:<token>"``;
  a row that ended, or that sat idle past the lock, means nobody is signed
  in — on this request, and from the «remember me» cookie too. An id with no
  token is a login from before this release: good until the person is first
  signed out everywhere (``User.session_epoch``).
* ``touch`` moves «last seen» on a page opened or a form sent — never on a
  screen asking the server on its own (the browser marks those fetches) —
  and at most once a minute, so a busy screen writes nothing extra.
* ``end`` / ``end_all`` sign a device, or a person, out.
"""
import secrets
from datetime import datetime, timedelta

from flask import g, has_request_context, request

IDLE_KEY = "idle_lock_minutes"
SINGLE_KEY = "single_login"
IDLE_DEFAULT = 60
TOUCH_EVERY = timedelta(seconds=60)


def idle_minutes():
    from app.models import Setting

    try:
        return max(0, min(24 * 60, int(Setting.get(IDLE_KEY, str(IDLE_DEFAULT)) or 0)))
    except (TypeError, ValueError):
        return IDLE_DEFAULT


def single_login():
    from app.models import Setting

    # Off unless the clinic turns it on: a doctor on the ward PC and on their
    # phone at once is how clinics already work, and an update must not end
    # one of them unasked.
    return (Setting.get(SINGLE_KEY, "0") or "0") == "1"


def _agent():
    if not has_request_context():
        return None
    return (request.headers.get("User-Agent") or "")[:200] or None


def start(user, ip=None):
    """A new row for this sign-in; the token goes on the user for ``get_id``."""
    from app.extensions import db
    from app.models import UserSession

    now = datetime.utcnow()
    if single_login() and not user.is_admin:
        _end_rows(UserSession.query.filter_by(user_id=user.id, ended_at=None), "new_login", None, now)
        user.session_epoch = (user.session_epoch or 0) + 1   # and any login from before
    row = UserSession(user_id=user.id, token=secrets.token_urlsafe(24), created_at=now,
                      last_seen_at=now, ip=ip, agent=_agent())
    db.session.add(row)
    db.session.flush()
    user._sid = row.token
    return row


def load(user_id):
    """Flask-Login's loader — the user, or None when this device is out."""
    from sqlalchemy.orm import joinedload

    from app.extensions import db
    from app.models import User, UserSession

    uid, _, sid = str(user_id).partition(":")
    try:
        uid = int(uid)
    except ValueError:
        return None
    if not sid:
        user = db.session.get(User, uid)
        return user if user is not None and not (user.session_epoch or 0) else None
    row = (UserSession.query.options(joinedload(UserSession.user))
           .filter_by(token=sid, user_id=uid).first())
    if row is None or row.ended_at is not None:
        _say(row.ended_reason if row is not None else "kicked")
        return None
    # The lock is never under a minute, so a device busy in the last one
    # does not read the setting at all — a redirect or a fetch costs nothing.
    quiet = datetime.utcnow() - row.last_seen_at
    idle = idle_minutes() if quiet > TOUCH_EVERY else 0
    if idle and quiet > timedelta(minutes=idle):
        _end_rows([row], "idle", None, datetime.utcnow())
        db.session.commit()
        _say("idle")
        return None
    user = row.user
    user._sid = sid
    user._session_row = row
    return user


def _say(reason):
    """Why the device is out, for the sign-in page to say."""
    if has_request_context():
        g.session_ended = reason


def is_activity():
    """A page the person opened or a form they sent. ``fetch`` from a screen
    (the bell, the dashboard, the queue board) is marked by the browser
    (``Sec-Fetch-Mode``) and is not the person."""
    if request.method not in ("GET", "HEAD"):
        return True
    mode = request.headers.get("Sec-Fetch-Mode")
    if mode is not None:
        return mode == "navigate"
    return request.headers.get("X-Requested-With") != "XMLHttpRequest"


def touch(user):
    from app.extensions import db

    row = getattr(user, "_session_row", None)
    if row is None or not is_activity():
        return
    now = datetime.utcnow()
    if now - row.last_seen_at >= TOUCH_EVERY:
        row.last_seen_at = now
        db.session.commit()


def _end_rows(rows, reason, by, now):
    n = 0
    for r in rows:
        if r.ended_at is None:
            r.ended_at, r.ended_reason, r.ended_by = now, reason, by
            n += 1
    return n


def end(row, reason, by=None):
    return _end_rows([row], reason, by, datetime.utcnow())


def end_all(user, reason, by=None, keep_current=False):
    """Every device of ``user`` out — and any login from before this release.
    ``keep_current`` keeps the device making this request (one's own new
    password does not sign one out of the screen one typed it on)."""
    from app.models import UserSession

    keep = None
    if keep_current and has_request_context():
        from flask_login import current_user

        if getattr(current_user, "id", None) == user.id:
            keep = getattr(current_user, "_sid", None)
    q = UserSession.query.filter_by(user_id=user.id, ended_at=None)
    if keep:
        q = q.filter(UserSession.token != keep)
    n = _end_rows(q.all(), reason, by, datetime.utcnow())
    user.session_epoch = (user.session_epoch or 0) + 1
    return n


def end_current(reason):
    from flask_login import current_user

    row = getattr(current_user, "_session_row", None)
    if row is not None:
        end(row, reason, getattr(current_user, "id", None))


def live():
    """Every device in right now, newest activity first. Rows past the idle
    lock are left out: they are out, and end on their next request."""
    from app.models import UserSession

    q = UserSession.query.filter_by(ended_at=None)
    idle = idle_minutes()
    if idle:
        q = q.filter(UserSession.last_seen_at >= datetime.utcnow() - timedelta(minutes=idle))
    return q.order_by(UserSession.last_seen_at.desc()).all()


def device(agent):
    """«Chrome · Windows» from the browser's own line — for the list."""
    a = agent or ""
    browser = next((name for key, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"),
                                          ("Chrome/", "Chrome"), ("Safari/", "Safari")) if key in a), "")
    system = next((name for key, name in (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                          ("Windows", "Windows"), ("Mac OS", "Mac"), ("Linux", "Linux")) if key in a), "")
    return " · ".join(x for x in (browser, system) if x) or "—"
