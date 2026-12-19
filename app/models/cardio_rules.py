"""«قواعد متابعة القلب بإصدارات» — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٤.

The owner, 19 Dec 2026: «موافق، المحرك يقترح من قواعد العيادة المعتمدة». A
rule set is the clinic's table of follow-up rows (``utils/cardio_followup``)
with what makes it a rule set and not a setting:

* a **version** number that only goes up, and a **source** — where the rows
  were written from (ACC 2026, a table, a page) — without which it is not
  kept;
* who wrote it and when, and **who approved it** and when. A draft suggests
  nothing: only an approved set reaches a child, and only the newest one;
* nothing is edited in place. A change is a new draft; an approved set is
  later only *retired*, never rewritten, so a suggestion made last month can
  still say which rows it came from (ق-٥).
"""
from datetime import datetime

from app.extensions import db

#: draft → approved → retired. A draft that is replaced stays a draft.
RULE_STATUSES = ("draft", "approved", "retired")


class CardioRuleSet(db.Model):
    __tablename__ = "cardio_rule_sets"

    id = db.Column(db.Integer, primary_key=True)
    version = db.Column(db.Integer, nullable=False, unique=True, index=True)
    status = db.Column(db.String(10), nullable=False, default="draft", index=True)
    # Where the rows were written from — required («ACC 2026, Table 4»).
    source = db.Column(db.String(300), nullable=False)
    # A DOI, a PMID or a link, when there is one.
    source_ref = db.Column(db.String(200))
    notes = db.Column(db.String(1000))
    # The rows, as ``cardio_followup.clean`` keeps them (JSON list).
    rows_json = db.Column(db.Text, nullable=False, default="[]")

    written_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    written_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    approved_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    approved_at = db.Column(db.DateTime)
    retired_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    retired_at = db.Column(db.DateTime)

    writer = db.relationship("User", foreign_keys=[written_by])
    approver = db.relationship("User", foreign_keys=[approved_by])
    retirer = db.relationship("User", foreign_keys=[retired_by])

    @property
    def rows(self):
        import json

        try:
            got = json.loads(self.rows_json or "[]")
        except (TypeError, ValueError):
            return []
        return [r for r in got if isinstance(r, dict)]
