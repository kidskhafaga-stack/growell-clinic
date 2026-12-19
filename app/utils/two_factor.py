"""Two-step sign-in with an authenticator app (SECURITY_PLAN أ-٤).

The owner, 14 Dec 2026: «التحقق بخطوتين من البرنامج اللي بتعمل كود مؤقت».
After the password, a six-digit code from Google Authenticator, Microsoft
Authenticator or any app that follows **RFC 6238** (TOTP): HMAC-SHA1, six
digits, a new code every 30 seconds. One step either side is accepted for a
phone clock a little off, and a code is never accepted twice.

* **The secret** is encrypted with a key kept in a file beside the database
  (``two_factor.key``), never in it: a copy of the database alone cannot
  make a code.
* **Eight emergency codes** (``XXXX-XXXX``), shown once, stored hashed, each
  good once — for «الموبايل مش معايا».
* **Who must use it** is the clinic's choice in the settings; out of the box
  the owner, the administrators and the doctors. «بعدين» is allowed a few
  times, then the setup screen is the only screen.
* **The way back in** when the phone and the codes are both gone: the owner
  clears a person's code; and for the owner, a file ``disable_2fa.txt`` put
  beside the database on the server machine skips the step for everybody
  while it is there — and the bell is red for as long as it is.

Written with the standard library (``hmac``, ``struct``, ``base64``) rather
than another package: the algorithm is thirty lines and its test vectors
are in the RFC.
"""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from datetime import datetime
from urllib.parse import quote

from flask import current_app, has_request_context, session

DIGITS = 6
PERIOD = 30
WINDOW = 1          # steps either side
CODES = 8
KEY_FILE = "two_factor.key"
BYPASS_FILE = "disable_2fa.txt"

POLICIES = ("owner_admins_doctors", "owner_admins", "everyone", "off")
POLICY_SETTING = "two_factor_required"
DEFERRALS_SETTING = "two_factor_deferrals"
DEFAULT_DEFERRALS = 3
TEMP_SETTING = "temp_password_first_login"
APPS = ("google", "microsoft", "other")
GATE = "twofa_gate"

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # no 0/O, 1/I


# ------------------------------------------------------------- TOTP -------
def new_secret():
    """160 random bits, base32 — what the apps expect."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _key_bytes(secret):
    s = secret.strip().replace(" ", "").upper()
    s += "=" * (-len(s) % 8)
    return base64.b32decode(s)


def code_at(secret, step, digits=DIGITS):
    """RFC 4226 HOTP for counter ``step`` — RFC 6238 is this with time."""
    mac = hmac.new(_key_bytes(secret), struct.pack(">Q", step),
                   hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % (10 ** digits)).zfill(digits)


def current_step(now=None):
    return int((time.time() if now is None else now) // PERIOD)


def verify(secret, code, last_step=None, now=None):
    """The step ``code`` belongs to, or None.

    One step either side of now. A step at or before ``last_step`` — the
    one a code was last accepted for — is refused, so a code seen over a
    shoulder cannot be used again.
    """
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != DIGITS or not secret:
        return None
    here = current_step(now)
    for step in range(here - WINDOW, here + WINDOW + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def provisioning_uri(secret, username, issuer):
    label = quote(f"{issuer}:{username}", safe="")
    return (f"otpauth://totp/{label}?secret={secret}"
            f"&issuer={quote(issuer, safe='')}&algorithm=SHA1"
            f"&digits={DIGITS}&period={PERIOD}")


def qr_svg(text):
    """The QR as an inline SVG string, large enough to scan off a screen."""
    import io

    import segno

    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=6, border=2,
                                     xmldecl=False, svgns=True)
    return buf.getvalue().decode("utf-8")


def grouped(secret):
    """The secret in fours, for typing it by hand."""
    return " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))


# ------------------------------------------------- the key and the file ----
def _folder():
    """The folder beside the database, where the key and the bypass file
    live; None on a test run that did not ask for one."""
    cfg = current_app.config
    if cfg.get("TWO_FACTOR_FOLDER"):
        return cfg["TWO_FACTOR_FOLDER"]
    if cfg.get("TESTING"):
        return None
    from app.utils.backups import db_path

    db_file = db_path()
    return os.path.dirname(db_file) if db_file else current_app.instance_path


def key_path():
    folder = _folder()
    return os.path.join(folder, KEY_FILE) if folder else None


def _key():
    """The 256-bit key, from the file beside the database (made on first
    use, readable by its owner only)."""
    p = key_path()
    if p is None:
        # A test run with no folder: a key from the app's secret, so the
        # suite needs no file and the secret is still not stored in clear.
        return hashlib.sha256(
            ("2fa:" + str(current_app.config.get("SECRET_KEY"))).encode()
        ).digest()
    if not os.path.isfile(p):
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(base64.b64encode(secrets.token_bytes(32)))
    with open(p, "rb") as fh:
        return base64.b64decode(fh.read().strip())


def seal(secret):
    """AES-256-GCM: a fresh 96-bit nonce, then the ciphertext and its tag."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = secrets.token_bytes(12)
    sealed = AESGCM(_key()).encrypt(nonce, secret.encode("ascii"), b"totp")
    return base64.b64encode(nonce + sealed).decode("ascii")


def unseal(token):
    if not token:
        return None
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        raw = base64.b64decode(token)
        return AESGCM(_key()).decrypt(raw[:12], raw[12:], b"totp").decode("ascii")
    except (InvalidTag, ValueError):
        # The key file was replaced or lost: this secret can make no code.
        # The owner clears it and the person sets the app up again.
        return None


def bypass_path():
    folder = _folder()
    return os.path.join(folder, BYPASS_FILE) if folder else None


def bypassed():
    """The emergency file is there: nobody is asked for a code."""
    p = bypass_path()
    return bool(p) and os.path.isfile(p)


# ----------------------------------------------------------- the person ---
def security(user, create=False):
    from app.models import UserSecurity

    return UserSecurity.of(user, create=create)


def enabled(user):
    row = security(user)
    return bool(row and row.totp_secret and row.totp_enabled_at)


def policy():
    from app.models import Setting

    value = Setting.get(POLICY_SETTING) or current_app.config.get(
        "TWO_FACTOR_POLICY_DEFAULT", "owner_admins_doctors")
    return value if value in POLICIES else "owner_admins_doctors"


def required_for(user):
    """Whether the clinic asks this person for the code."""
    from app.models import User

    rule = policy()
    if rule == "off" or getattr(user, "is_vendor", False):
        # The developer's account comes in through a window the owner
        # opens for it, each time; it carries no phone of the clinic's.
        return False
    if rule == "everyone":
        return True
    if user.is_owner or user.is_admin:
        return True
    if rule == "owner_admins_doctors":
        return User.sees_patients(user.role, user.is_practitioner)
    return False


def max_deferrals():
    from app.models import Setting

    try:
        n = int(Setting.get(DEFERRALS_SETTING) or DEFAULT_DEFERRALS)
    except (TypeError, ValueError):
        n = DEFAULT_DEFERRALS
    return max(0, min(n, 10))


def deferrals_left(user):
    row = security(user)
    used = row.deferrals if row else 0
    return max(0, max_deferrals() - (used or 0))


def must_set_up_now(user):
    """Required, not set up, and no «بعدين» left: the setup screen only."""
    return (required_for(user) and not enabled(user)
            and deferrals_left(user) == 0)


def temp_passwords_on():
    from app.models import Setting

    value = Setting.get(TEMP_SETTING)
    if not value:
        return bool(current_app.config.get("TEMP_PASSWORD_DEFAULT", True))
    return value == "1"


def password_is_temporary(user):
    row = security(user)
    return bool(row and row.password_temporary)


def mark_temporary(user, temporary):
    """An administrator set this password (True) or the person did (False)."""
    if temporary and not temp_passwords_on():
        temporary = False
    row = security(user, create=temporary)
    if row is not None:
        row.password_temporary = bool(temporary)
    drop_gate()


# --------------------------------------------------------------- gate ---
def gate_state(user):
    """Whether this person is held on the password or the setup screen —
    worked out once per sign-in and kept in the (signed) session, so the
    gate in front of every page costs no query. Anything that changes it
    drops it (``drop_gate``) and the next page works it out again; a
    session restored from «remember me» has none and works it out too."""
    state = session.get(GATE) if has_request_context() else None
    if state and state.get("uid") == user.id:
        return state
    row = security(user)
    temporary = bool(row and row.password_temporary)
    setup = bool(
        not (row and row.totp_enabled_at and row.totp_secret)
        and required_for(user)
        and (row.deferrals if row else 0) >= max_deferrals())
    state = {"uid": user.id, "temp": temporary, "setup": setup}
    if has_request_context():
        session[GATE] = state
    return state


def drop_gate():
    if has_request_context():
        session.pop(GATE, None)


# ------------------------------------------------------- set up / use ----
def start_setup(user, app_name):
    row = security(user, create=True)
    row.pending_secret = seal(new_secret())
    row.totp_app = app_name if app_name in APPS else "other"
    return unseal(row.pending_secret)


def pending_secret(user):
    row = security(user)
    return unseal(row.pending_secret) if row else None


def finish_setup(user, code, now=None):
    """The first code from the phone. Right → the app is the person's and
    True; wrong → nothing changes."""
    row = security(user)
    secret = unseal(row.pending_secret) if row else None
    step = verify(secret, code, now=now) if secret else None
    if step is None:
        return False
    row.totp_secret = row.pending_secret
    row.pending_secret = None
    row.totp_enabled_at = datetime.utcnow()
    row.totp_last_step = step
    row.deferrals = 0
    drop_gate()
    return True


def check_code(user, code, now=None):
    """A sign-in code. Right → the step is spent and True."""
    row = security(user)
    if not row or not row.totp_secret:
        return False
    step = verify(unseal(row.totp_secret), code, last_step=row.totp_last_step,
                  now=now)
    if step is None:
        return False
    row.totp_last_step = step
    return True


def make_backup_codes(user):
    """Eight new codes, the old ones gone. Returns them in clear — the only
    time they are ever seen."""
    from werkzeug.security import generate_password_hash

    from app.extensions import db
    from app.models import BackupCode

    BackupCode.query.filter_by(user_id=user.id).delete()
    plain = []
    for _ in range(CODES):
        raw = "".join(secrets.choice(_ALPHABET) for _ in range(8))
        code = raw[:4] + "-" + raw[4:]
        plain.append(code)
        db.session.add(BackupCode(
            user_id=user.id,
            code_hash=generate_password_hash(raw, method="pbkdf2:sha256:100000")))
    row = security(user, create=True)
    row.codes_made_at = datetime.utcnow()
    return plain


def _normal(code):
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def use_backup_code(user, code):
    from werkzeug.security import check_password_hash

    from app.models import BackupCode

    typed = _normal(code)
    if len(typed) != 8:
        return False
    for row in BackupCode.query.filter_by(user_id=user.id, used_at=None):
        if check_password_hash(row.code_hash, typed):
            row.used_at = datetime.utcnow()
            return True
    return False


def codes_left(user):
    from app.models import BackupCode

    return BackupCode.query.filter_by(user_id=user.id, used_at=None).count()


def clear(user):
    """The owner's reset: the app and the codes go; the person sets up again."""
    from app.models import BackupCode

    BackupCode.query.filter_by(user_id=user.id).delete()
    drop_gate()
    row = security(user)
    if row is not None:
        row.totp_secret = None
        row.pending_secret = None
        row.totp_enabled_at = None
        row.totp_last_step = None
        row.codes_made_at = None
        row.deferrals = 0
