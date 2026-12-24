"""A question a family asked the doctor from its page outside
(PARENTS_ONLINE_PLAN.md أ-١٣, «اسأل الدكتور»).

Not a chat: one question, one answer, on the same road as the requests. It
waits here until someone with the medical file answers it, says the child
needs to be seen, or closes it — and the family's page says which. The text
crossed Cloudflare sealed with a key that lives only inside the sealed page,
so the Worker carried words it could not read.
"""
from datetime import datetime

from app.extensions import db

#: ``new`` waiting · ``answered`` the doctor wrote back · ``see`` the doctor
#: wants to see the child · ``closed`` closed with a reason kept inside.
QUESTION_STATUSES = ("new", "answered", "see", "closed")
#: The longest question the page takes, and the longest answer.
MAX_QUESTION = 500
MAX_ANSWER = 1500


class ParentQuestion(db.Model):
    __tablename__ = "parent_questions"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    family_id = db.Column(db.Integer, db.ForeignKey("families.id"), index=True)
    status = db.Column(db.String(12), nullable=False, default="new", index=True)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text)
    # Why it was closed — the clinic's own words, never shown to the family.
    close_reason = db.Column(db.String(200))
    page_kind = db.Column(db.String(4))
    page_id = db.Column(db.String(40))
    remote_key = db.Column(db.String(80), unique=True)
    asked_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    pulled_at = db.Column(db.DateTime, default=datetime.utcnow)
    done_at = db.Column(db.DateTime)
    done_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    patient = db.relationship("Patient")
    doer = db.relationship("User", foreign_keys=[done_by])

    def __repr__(self):
        return f"<ParentQuestion {self.id} {self.status}>"
