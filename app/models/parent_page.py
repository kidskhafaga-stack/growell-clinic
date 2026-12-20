"""A page the program has put outside the clinic for a family
(PARENTS_ONLINE_PLAN.md أ-٢).

Only what is needed to update or take the page down lives here: the page
id, its link key (the part after ``#``, which the Worker never sees), when
it was sent and until when it stays. What was on the page is not kept —
it is rebuilt from the child's file each time.
"""
from datetime import datetime

from app.extensions import db


class ParentPage(db.Model):
    __tablename__ = "parent_pages"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    kind = db.Column(db.String(4), nullable=False, default="p")
    # What the page is about when it is one document (أ-٣): the
    # prescription for ``rx``, the report for ``r``. Empty for the child's
    # page (``p``).
    ref_id = db.Column(db.Integer, index=True)
    # Which kind of document ``ref_id`` is, where one page kind serves
    # more than one (``r``: ``assessment`` or ``lab`` — a lab share's id).
    ref_kind = db.Column(db.String(12))
    page_id = db.Column(db.String(40), unique=True, nullable=False)
    link_key = db.Column(db.String(64), nullable=False)
    digest = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    uploaded_at = db.Column(db.DateTime)
    expires_at = db.Column(db.DateTime)
    stopped_at = db.Column(db.DateTime)
    stopped_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    patient = db.relationship("Patient")

    @property
    def live(self):
        return (self.stopped_at is None and self.expires_at is not None
                and self.expires_at > datetime.utcnow())
