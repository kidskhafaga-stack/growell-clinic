"""The child's own operations — the surgery review, 10 Dec 2026
(SPECIALTY_REVIEW_PLAN «جراحة الأطفال»).

The owner: «نسمح بتسجيل أكثر من عملية للطفل، لأن كل عملية لها تاريخها ومسار
متابعتها الخاص», with the date, the name, the type and the hospital or
surgeon. One row per operation, written once — wherever it was done. A case
booked in this hospital's own theatre (``Operation``) is read beside these,
not copied into them: the theatre list is its record.

What is worked out from it is the post-operative day, the surgeons' own count:
the day of the operation is day 0 (POD 0), so an operation on 1 December seen
on 5 December is POD 4 — the opposite of the fever count, where the first day
is day 1, and said on the screen so nobody mixes the two.
"""
from datetime import datetime

from app.extensions import db


class PatientSurgery(db.Model):
    __tablename__ = "patient_surgeries"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"),
                           nullable=False, index=True)
    op_date = db.Column(db.Date, nullable=False, index=True)
    name = db.Column(db.String(200), nullable=False)
    # Free text on purpose — the clinic's words (open, laparoscopic,
    # emergency …), not a list the program made up.
    op_type = db.Column(db.String(80))
    hospital = db.Column(db.String(160))
    surgeon = db.Column(db.String(120))
    notes = db.Column(db.Text)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow)

    patient = db.relationship("Patient", backref=db.backref(
        "surgeries", lazy="dynamic", cascade="all, delete-orphan"))

    def __repr__(self):
        return f"<PatientSurgery {self.patient_id} {self.op_date} {self.name!r}>"
