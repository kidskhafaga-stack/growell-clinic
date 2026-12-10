"""The newborn screen and the family's emergency plan — one each per child.

The genetics and metabolic review (10 Dec 2026). Both are facts about the
child, not about a visit: a screen is done once (or repeated once), and a plan
is issued by a metabolic centre and replaced when that centre revises it.
Writing either into a visit's boxes would scatter one fact over many visits and
make «what is the newborn screen» a question with several answers.
"""
from datetime import datetime

from app.extensions import db

#: The states the owner listed (10 Dec 2026). «unknown» and «not_done» are
#: kept apart on purpose: «we do not know» is not «it was not done».
SCREEN_STATUSES = ("not_done", "unknown", "pending", "normal", "abnormal",
                   "repeat", "declined")

#: How serious the condition behind a plan is — the centre's own word,
#: chosen from three, never worked out by the program.
PLAN_SEVERITIES = ("high", "moderate", "low")


class NewbornScreen(db.Model):
    """The child's newborn screen: one row, shown in the genetics panel in
    full and in the newborn panel as a summary — one record, two places."""
    __tablename__ = "newborn_screens"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"),
                           nullable=False, unique=True, index=True)
    status = db.Column(db.String(12), nullable=False, default="unknown")
    sample_date = db.Column(db.Date)
    result_date = db.Column(db.Date)
    # Where it was done — the lab or programme, as the paper says.
    lab = db.Column(db.String(160))
    # What was screened, and what came back abnormal, as written on the
    # result. Free text: panels differ by country and by year.
    conditions = db.Column(db.Text)
    findings = db.Column(db.Text)
    notes = db.Column(db.Text)

    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    patient = db.relationship("Patient", backref=db.backref("newborn_screen", uselist=False))
    author = db.relationship("User", foreign_keys=[updated_by])

    def __repr__(self):
        return f"<NewbornScreen p={self.patient_id} {self.status}>"


class EmergencyPlan(db.Model):
    """The emergency management plan a metabolic centre issued for this child.

    **Never made by the program.** It is uploaded, or recorded as issued by a
    named specialist; the program keeps it, shows it and says when it is
    missing. A plan written from the diagnosis's name would be general advice
    dressed as this child's plan — the exact thing the owner ruled out.
    """
    __tablename__ = "emergency_plans"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"),
                           nullable=False, unique=True, index=True)
    condition = db.Column(db.String(200), nullable=False)
    severity = db.Column(db.String(10))
    centre = db.Column(db.String(200))
    # The doctor or the centre's line to call.
    contact = db.Column(db.String(200))
    # Who issued it, when it is recorded without a file.
    issued_by = db.Column(db.String(160))
    issued_on = db.Column(db.Date)
    reviewed_on = db.Column(db.Date)
    attachment_id = db.Column(db.Integer, db.ForeignKey("patient_attachments.id"),
                              nullable=True)

    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False)
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    patient = db.relationship("Patient", backref=db.backref("emergency_plan", uselist=False))
    attachment = db.relationship("PatientAttachment")
    author = db.relationship("User", foreign_keys=[updated_by])

    @property
    def stands(self):
        """A plan counts when there is a file, or a named issuer — a row with
        only a diagnosis written in is not a plan."""
        return bool(self.attachment_id or (self.issued_by or "").strip())

    def __repr__(self):
        return f"<EmergencyPlan p={self.patient_id} {self.condition}>"
