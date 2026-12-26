"""Audit trail of significant user actions.

Phase 1 records authentication and user-management events; later phases reuse
the same table for clinical and financial auditing.
"""
from datetime import datetime

from app.extensions import db

# Every row the sign-in page writes — the login log (SECURITY_PLAN أ-٥ (٣))
# is these, with the browser each came from.
LOGIN_ACTIONS = ("login", "login_failed", "login_disabled", "login_locked",
                 "login_device_locked", "login_support_closed", "login_2fa",
                 "login_2fa_failed")
# The words a successful sign-in can carry in ``detail``.
LOGIN_FLAGS = ("new_device", "after_hours")


def _agent():
    from flask import has_request_context, request

    if not has_request_context():
        return None
    return (request.headers.get("User-Agent") or "")[:200] or None


class ActivityLog(db.Model):
    __tablename__ = "activity_log"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.String(80), nullable=False)
    entity = db.Column(db.String(80))
    entity_id = db.Column(db.Integer)
    detail = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    # The browser line, on the sign-in rows only (SECURITY_PLAN أ-٥ (٣)).
    agent = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship("User", backref="activities")

    @classmethod
    def record(cls, action, user_id=None, entity=None, entity_id=None,
               detail=None, ip_address=None):
        entry = cls(
            action=action,
            user_id=user_id,
            entity=entity,
            entity_id=entity_id,
            detail=detail,
            ip_address=ip_address,
            agent=_agent() if action in LOGIN_ACTIONS else None,
        )
        db.session.add(entry)
        return entry

    def __repr__(self):
        return f"<ActivityLog {self.action} by {self.user_id}>"
