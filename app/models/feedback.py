"""Patient satisfaction feedback — post-visit surveys and doctor ratings.

A ``Feedback`` row is created when a survey is sent (usually on visit
completion) and carries a public ``token``. The guardian opens a tokenised,
login-free page and submits star ratings + an optional comment; the row then
flips to ``submitted``. Doctor star roll-ups and CRM analytics read from here.
"""
import secrets
from datetime import datetime

from app.extensions import db

FEEDBACK_STATUSES = ["sent", "submitted"]


class Feedback(db.Model):
    __tablename__ = "feedback"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=True, index=True)
    visit_id = db.Column(db.Integer, db.ForeignKey("visits.id"), nullable=True, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    token = db.Column(db.String(32), unique=True, index=True, nullable=False)

    doctor_rating = db.Column(db.Integer)   # 1..5 stars for the doctor
    service_rating = db.Column(db.Integer)  # 1..5 stars for the service
    nps = db.Column(db.Integer)             # 0..10 "would you recommend us?"
    comment = db.Column(db.Text)
    # **The money side** — was the bill clear, was the price fair for what
    # was done. 1..5 like the other two. Asked because a family that leaves
    # over the bill rates the doctor five and the service five, and the
    # survey had nowhere to say what actually went wrong.
    finance_rating = db.Column(db.Integer)
    # What bothered them, tapped under a low score: "finance:price,
    # service:waiting". Fixed keys (``utils/feedback.CONCERNS``) so the
    # report can count them.
    concerns = db.Column(db.String(255))
    # The clinic's own questions (``models/survey_question``), as
    # ``{"q3": {"q": the question as asked, "a": the answer}}`` — only those
    # on the path the family's answers drew (``utils/survey_flow``).
    answers = db.Column(db.Text)
    # On the page outside the clinic (``utils/survey_outside``): "pending"
    # (waiting to be sent out), "out" (there, waiting for the family),
    # "answered" (collected, and deleted outside). Empty for the rest.
    outside_state = db.Column(db.String(12), index=True)
    # **What the survey is about** when it is not a visit: a stay on a ward
    # or in the NICU, an emergency attendance. And the part of the clinic
    # it is about (the unit's cost centre), so a rating is read per unit.
    admission_id = db.Column(db.Integer, db.ForeignKey("admissions.id"),
                             nullable=True, index=True)
    emergency_visit_id = db.Column(db.Integer,
                                   db.ForeignKey("emergency_visits.id"),
                                   nullable=True, index=True)
    cost_centre_id = db.Column(db.Integer, db.ForeignKey("cost_centres.id"),
                               nullable=True, index=True)

    # **On the clinic's website** (``WEBSITE_PLAN.md``): the family said yes
    # to «انشروا رأيي» (``publish_ok``) and typed the name to show
    # (``publish_name`` — its first word only). Shown only when somebody at
    # the clinic also pressed «اعرضه» (``site_shown``): neither alone is
    # enough.
    publish_ok = db.Column(db.Boolean, default=False, nullable=False)
    publish_name = db.Column(db.String(30))
    site_shown = db.Column(db.Boolean, default=False, nullable=False)

    status = db.Column(db.String(12), default="sent", nullable=False, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    submitted_at = db.Column(db.DateTime)

    patient = db.relationship("Patient")
    visit = db.relationship("Visit")
    doctor = db.relationship("User", foreign_keys=[doctor_id])
    admission = db.relationship("Admission")
    emergency_visit = db.relationship("EmergencyVisit")
    cost_centre = db.relationship("CostCentre")
    creator = db.relationship("User", foreign_keys=[created_by])

    @staticmethod
    def new_token():
        return secrets.token_urlsafe(18)[:24]

    def __repr__(self):
        return f"<Feedback {self.token} {self.status}>"
