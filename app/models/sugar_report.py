"""A glucose device's report a family sent from its page outside
(PARENTS_ONLINE_PLAN.md أ-١٦, «تقرير جهاز السكر»).

The file itself is one of the child's papers (``PatientAttachment``); this
row says it was read — by whom, on which visit — and keeps the numbers the
doctor confirmed off it, so the next report can be put beside this one.
The numbers are the report's own, as printed: the assistant may propose
them (``utils/sugar_report.read``), a person checks them against the paper.
"""
from datetime import datetime

from app.extensions import db

#: What is copied off the report, each as printed (text, not a number the
#: program worked out). ``tir`` alone goes into the panel, as «القراءات داخل
#: المدى»; the rest stay here for the doctor to read across reports.
FIELDS = ("period", "avg", "tir", "tbr", "tbr2", "tar", "gmi", "active", "lows")


class SugarReport(db.Model):
    __tablename__ = "sugar_reports"

    id = db.Column(db.Integer, primary_key=True)
    attachment_id = db.Column(db.Integer, db.ForeignKey("patient_attachments.id"),
                              nullable=False, unique=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    visit_id = db.Column(db.Integer, db.ForeignKey("visits.id"), index=True)
    #: ``{field: text}`` as confirmed by the doctor.
    values = db.Column(db.JSON)
    #: Which of them the assistant proposed (the doctor may have kept or changed them).
    from_ai = db.Column(db.JSON)
    read_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    read_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    attachment = db.relationship("PatientAttachment")
    patient = db.relationship("Patient")
    reader = db.relationship("User", foreign_keys=[read_by])

    def __repr__(self):
        return f"<SugarReport p={self.patient_id} att={self.attachment_id}>"
