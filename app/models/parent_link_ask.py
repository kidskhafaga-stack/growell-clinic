"""A family wrote «بوابة الأهل» to the clinic's WhatsApp and asked for its
page (PARENTS_ONLINE_PLAN.md أ-١٨).

The program answers by itself when the clinic chose «تلقائي» and the number
is a parent's number on file: the family's page goes to that same number.
Otherwise the ask waits here for a person — «ابعت الرابط» or «اقفل». The link
only ever goes to a number already on the child's file; a number the clinic
does not know is told so, never sent a page.
"""
from datetime import datetime

from app.extensions import db

ASK_STATUSES = ("new", "sent", "closed")


class ParentLinkAsk(db.Model):
    __tablename__ = "parent_link_asks"

    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(32), nullable=False, index=True)
    # The family the number belongs to, when exactly one does.
    family_id = db.Column(db.Integer, db.ForeignKey("families.id"), index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), index=True)
    lang = db.Column(db.String(2), nullable=False, default="ar")
    status = db.Column(db.String(8), nullable=False, default="new", index=True)
    # Sent by the program on its own (no person pressed anything).
    auto = db.Column(db.Boolean, nullable=False, default=False)
    asked_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    done_at = db.Column(db.DateTime)
    done_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    message_log_id = db.Column(db.Integer, db.ForeignKey("message_logs.id"))
    # Why it was not sent on its own (``not_on_file``, ``approve``,
    # ``two_families``, ``no_children``, ``outside``) — shown to reception.
    why = db.Column(db.String(20))

    family = db.relationship("Family")
    patient = db.relationship("Patient")
    doer = db.relationship("User", foreign_keys=[done_by])
