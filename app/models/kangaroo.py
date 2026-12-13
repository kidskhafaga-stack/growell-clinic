"""Kangaroo care — skin to skin on a parent's chest (the NICU review, 12 Dec
2026). One row per session: who held the baby, when it started, when it
ended. The minutes are worked out from the rows; the program sets no target.
"""
from datetime import datetime

from app.extensions import db

#: Who held the baby. WHO calls it «kangaroo mother care», and a father or
#: another family member can give it too — the row says which.
CARERS = ("mother", "father", "other")


class KangarooSession(db.Model):
    __tablename__ = "kangaroo_sessions"

    id = db.Column(db.Integer, primary_key=True)
    admission_id = db.Column(db.Integer, db.ForeignKey("admissions.id"),
                             nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"),
                           nullable=False, index=True)
    carer = db.Column(db.String(10), nullable=False, default="mother")
    started_at = db.Column(db.DateTime, nullable=False, index=True)
    started_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    stopped_at = db.Column(db.DateTime, index=True)
    stopped_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    note = db.Column(db.String(160))

    admission = db.relationship("Admission", backref="kangaroo_sessions")

    @property
    def is_on(self):
        return self.stopped_at is None

    def minutes(self, now=None):
        end = self.stopped_at or now or datetime.utcnow()
        return max(int((end - self.started_at).total_seconds() // 60), 0)
