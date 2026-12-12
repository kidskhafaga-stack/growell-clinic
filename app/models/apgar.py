"""The Apgar score — one row per minute it was given, per child.

A fact about the birth, not about a visit: it is written once, from the
delivery note or the discharge summary, and read wherever the newborn is
looked at. Kept per minute (1, 5, 10, 15, 20) because that is how it is
recorded and said: «Apgar 6 then 8».
"""
from datetime import datetime

from app.extensions import db

#: The minutes a score is given at. The program offers the slots; when to
#: keep scoring is the team's call, not the program's.
APGAR_MINUTES = (1, 5, 10, 15, 20)

#: The five signs, in the order of the 1953 table (Apgar 1953, as printed in
#: Dalili et al., PLoS One 2016;11:e0149464, Table 1). Each 0, 1 or 2.
APGAR_SIGNS = ("heart_rate", "respiration", "tone", "reflex", "color")


class ApgarScore(db.Model):
    __tablename__ = "apgar_scores"
    __table_args__ = (db.UniqueConstraint("patient_id", "minute",
                                          name="uq_apgar_patient_minute"),)

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"),
                           nullable=False, index=True)
    minute = db.Column(db.Integer, nullable=False)
    # The five signs, 0–2 each. All five or none: a total from four signs is
    # not an Apgar score.
    heart_rate = db.Column(db.Integer)
    respiration = db.Column(db.Integer)
    tone = db.Column(db.Integer)
    reflex = db.Column(db.Integer)
    color = db.Column(db.Integer)
    # The total. Worked out from the five signs when they are recorded; typed
    # as the paper says it when only the total is known («Apgar 8»).
    total = db.Column(db.Integer, nullable=False)
    # Given while the baby was being resuscitated. AAP/ACOG 2015: a score
    # assigned during resuscitation is not equivalent to one assigned to a
    # baby breathing on its own — so it is said beside the number.
    resuscitation = db.Column(db.Boolean)
    notes = db.Column(db.String(300))

    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    author = db.relationship("User", foreign_keys=[updated_by])

    @property
    def has_signs(self):
        return all(getattr(self, s) is not None for s in APGAR_SIGNS)

    def __repr__(self):
        return f"<ApgarScore p={self.patient_id} {self.minute}′={self.total}>"
