"""The program's owner, kept in a file nobody can edit from a screen.

SECURITY_PLAN أ-٣ — the owner's words, 14 December 2026: «مالك البرنامج
وحدش يقدر يغيره». Before this, the owner was whoever had ``is_super_admin``
ticked in the database, and an owner could tick it for anybody — so
"the owner" was a checkbox, and restoring an old backup brought back
whoever held it on that day.

Now the owner is written in ``owner.lock`` beside the database, on the
server machine:

* the owner is the account whose **id and username both** match the file.
  A restored backup cannot change it, and no screen writes the file;
* moving the ownership is done on the server machine itself, with
  ``flask set-owner`` (or by editing the file) — never from a browser;
* the file's fingerprint is kept in the settings, and a file changed from
  outside rings the bell for every administrator.

With no file (a fresh install before its first owner, or the test suite's
in-memory database) the old rule stands: an administrator with
``is_super_admin`` is the owner. The file is written the first time it is
asked for and there is an owner to write — the oldest one, never a
developer's account.
"""
import hashlib
import json
import os
from datetime import datetime

from flask import current_app

FILENAME = "owner.lock"
FINGERPRINT = "owner_lock_fingerprint"
CHANGED_AT = "owner_lock_changed_at"
# How long the bell keeps saying the file changed. Each administrator can
# dismiss it sooner.
ALERT_DAYS = 14

_cache = {}


def path():
    """Where the file lives, or None when this run keeps no file.

    ``OWNER_LOCK_PATH`` wins when it is set. Otherwise beside an SQLite file,
    or in the instance folder for a server database. A test run keeps none
    unless a test asks for one — the suite shares one interpreter, and a file
    written by one test would make the owner of the next.
    """
    cfg = current_app.config
    if cfg.get("OWNER_LOCK_PATH"):
        return cfg["OWNER_LOCK_PATH"]
    if cfg.get("TESTING"):
        return None
    uri = cfg.get("SQLALCHEMY_DATABASE_URI", "") or ""
    if uri.endswith(":memory:"):
        return None
    from app.utils.backups import db_path

    db_file = db_path()
    folder = os.path.dirname(db_file) if db_file else current_app.instance_path
    return os.path.join(folder, FILENAME)


def _read_file(p):
    try:
        st = os.stat(p)
    except OSError:
        return None
    key = (p, st.st_mtime_ns, st.st_size)
    if key in _cache:
        return _cache[key]
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
        record = {"user_id": int(data["user_id"]),
                  "username": str(data["username"]),
                  "since": str(data.get("since") or "")}
    except (OSError, ValueError, KeyError, TypeError):
        # A file that cannot be read names nobody. Better no owner on the
        # screens than a guessed one; the bell says the file changed.
        record = {"user_id": None, "username": None, "since": ""}
    _cache.clear()
    _cache[key] = record
    return record


def write(user, p=None):
    """Write ``user`` as the owner. For the server machine and first use only."""
    p = p or path()
    if not p:
        return None
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    body = {"user_id": user.id, "username": user.username,
            "since": datetime.now().strftime("%Y-%m-%d")}
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, p)
    _cache.clear()
    return body


def _first_owner():
    from app.models import User

    return (User.query.filter_by(is_super_admin=True, is_vendor=False)
            .order_by(User.id).first())


def record():
    """``{"user_id", "username", "since"}`` from the file, or None with no file.

    The first call with no file and an owner to name writes it.
    """
    p = path()
    if not p:
        return None
    found = _read_file(p)
    if found is not None:
        return found
    try:
        first = _first_owner()
    except Exception:  # noqa: BLE001 - tables not there yet
        return None
    if first is None:
        return None
    try:
        write(first, p)
    except OSError:
        return None
    return _read_file(p)


def active():
    """Whether the owner is decided by the file on this run."""
    return record() is not None


def is_owner(user):
    """Whether ``user`` is the owner named in the file.

    None when there is no file — the caller falls back to the old rule.
    """
    rec = record()
    if rec is None:
        return None
    return (rec["user_id"] is not None and user.id == rec["user_id"]
            and user.username == rec["username"])


def owner_user():
    """The owner's account, or None."""
    from app.models import User
    from app.extensions import db

    rec = record()
    if rec is None:
        return _first_owner()
    if rec["user_id"] is None:
        return None
    user = db.session.get(User, rec["user_id"])
    if user is None or user.username != rec["username"]:
        return None
    return user


def follow_rename(user, old_username):
    """The owner renamed their own login: the file follows, or they would
    stop being the owner the moment they saved."""
    rec = record()
    if (rec and rec["user_id"] == user.id and rec["username"] == old_username
            and user.username != old_username):
        p = path()
        with open(p, encoding="utf-8") as fh:
            body = json.load(fh)
        body["username"] = user.username
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(body, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, p)
        _cache.clear()
        remember_fingerprint()


def fingerprint():
    p = path()
    if not p or not os.path.isfile(p):
        return None
    with open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def remember_fingerprint():
    """Store the file as it is now as the expected one (no alarm)."""
    from app.models import Setting

    fp = fingerprint()
    if fp:
        Setting.set(FINGERPRINT, fp)


def check():
    """Compare the file with the fingerprint kept in the settings.

    The first look stores it. A different file stores the new one, writes
    the change in the activity log, and starts the bell for administrators.
    Returns True when the bell should ring.
    """
    from app.extensions import db
    from app.models import ActivityLog, Setting

    record()        # writes the file on first use
    fp = fingerprint()
    if fp is None:
        return False
    kept = Setting.get(FINGERPRINT)
    if kept is None:
        Setting.set(FINGERPRINT, fp)
        db.session.commit()
    elif kept != fp:
        rec = record() or {}
        Setting.set(FINGERPRINT, fp)
        Setting.set(CHANGED_AT, datetime.now().isoformat(timespec="seconds"))
        ActivityLog.record(
            "owner.lock_changed", entity="user", entity_id=rec.get("user_id"),
            detail=f"owner.lock → {rec.get('username') or '?'}")
        db.session.commit()
    changed = Setting.get(CHANGED_AT)
    if not changed:
        return False
    try:
        when = datetime.fromisoformat(changed)
    except ValueError:
        return False
    return (datetime.now() - when).days < ALERT_DAYS
