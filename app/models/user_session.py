"""One signed-in device (SECURITY_PLAN.md أ-٥ «المراقبة»).

Every sign-in gets a row and a random token, and the token rides inside the
login itself (``User.get_id``), so the «remember me» cookie carries it too.
Ending the row — «اطرده», the idle lock, a new password, a new sign-in on a
single-login account — ends that device on its next request, cookie and
all. Rows are never deleted: ended ones are the record of who was in, and
how they left.
"""
from datetime import datetime

from app.extensions import db


class UserSession(db.Model):
    __tablename__ = "user_sessions"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    token = db.Column(db.String(64), nullable=False, unique=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)   # UTC
    # The last thing the person did — a page opened, a form sent. The
    # screens that ask the server on their own (the bell, the queue board)
    # are not the person, and do not move it.
    last_seen_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)  # UTC
    ip = db.Column(db.String(45))
    agent = db.Column(db.String(200))
    # The browser's own long-lived mark (cookie ``gc_device``), so «a new
    # device» is this browser never seen for the person — not a new address,
    # which the clinic's router hands out afresh every morning.
    device_id = db.Column(db.String(32), index=True)
    ended_at = db.Column(db.DateTime)         # UTC; None while the device is in
    # logout · idle · kicked · kicked_all · password · role · disabled · new_login
    ended_reason = db.Column(db.String(20))
    ended_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    user = db.relationship("User", foreign_keys=[user_id])

    REASONS = ("logout", "idle", "kicked", "kicked_all", "password", "role", "disabled", "new_login")

    def __repr__(self):
        return f"<UserSession {self.user_id} {'live' if self.ended_at is None else self.ended_reason}>"
