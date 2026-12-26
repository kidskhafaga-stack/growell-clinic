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
    # أ-٤: the family page (``f``) belongs to a family, not to one child —
    # ``patient_id`` is then the child it was first made from.
    family_id = db.Column(db.Integer, db.ForeignKey("families.id"), index=True)
    # Children the reception took off the family page (ids, comma-separated).
    left_out = db.Column(db.String(400))
    # What the page offered the family when it was last sent (أ-٧ «اتعرض»):
    # the follow-up screen's action keys, comma-separated — requests, vax,
    # questions, readings, uploads, ratings. None on a page sent before this.
    offers = db.Column(db.String(80))
    # When the page was last sent with something new on it — a dose, a
    # result — as opposed to made, or re-sent unchanged to keep it alive
    # (أ-٧ «🔄 فتح تاني بعد التحديث»). UTC; None until it first changes.
    changed_at = db.Column(db.DateTime)
    # The six-digit code, when the clinic opens pages with a code (أ-٤). It
    # is what the WhatsApp message carries; kept so an update does not
    # change it under the family — a new one only when a person asks.
    code = db.Column(db.String(6))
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
    def left_out_ids(self):
        return {int(x) for x in (self.left_out or "").split(",") if x.strip().isdigit()}

    @property
    def live(self):
        return (self.stopped_at is None and self.expires_at is not None
                and self.expires_at > datetime.utcnow())
