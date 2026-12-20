"""Two-step sign-in and the temporary password (SECURITY_PLAN أ-٤).

Kept in tables of their own rather than as columns on ``users``: the users
table is read on every request, and nothing here is needed outside sign-in
and the account's own security screen.
"""
from datetime import datetime

from app.extensions import db


class UserSecurity(db.Model):
    __tablename__ = "user_security"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True,
                        nullable=False, index=True)
    # The authenticator secret, **encrypted** with a key kept outside the
    # database (``utils/two_factor.key_path``). A copy of the database alone
    # cannot make a code.
    totp_secret = db.Column(db.Text)
    # Being set up: encrypted too, and moved to ``totp_secret`` only once the
    # first code from the phone is right.
    pending_secret = db.Column(db.Text)
    # "google" / "microsoft" / "other" — what the person said they use, so
    # the screen can say «مفعّل على Google Authenticator».
    totp_app = db.Column(db.String(20))
    totp_enabled_at = db.Column(db.DateTime)
    # The last 30-second step a code was accepted for: the same code, or an
    # older one, is never accepted twice.
    totp_last_step = db.Column(db.Integer)
    codes_made_at = db.Column(db.DateTime)
    # How many times «بعدين» was pressed while the code is required.
    deferrals = db.Column(db.Integer, default=0, nullable=False)
    # Set by an administrator's password: the next sign-in goes to the
    # change-password screen and nowhere else.
    password_temporary = db.Column(db.Boolean, default=False, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    @classmethod
    def of(cls, user, create=False):
        row = cls.query.filter_by(user_id=user.id).first()
        if row is None and create:
            row = cls(user_id=user.id, deferrals=0, password_temporary=False)
            db.session.add(row)
        return row


class BackupCode(db.Model):
    """One emergency code: shown once, stored hashed, good once."""
    __tablename__ = "user_backup_codes"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False,
                        index=True)
    code_hash = db.Column(db.String(255), nullable=False)
    used_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
