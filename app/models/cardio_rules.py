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


#: What the doctor did with a suggestion (ق-٥).
DECISION_STATUSES = ("accepted", "changed")


class CardioFollowupDecision(db.Model):
    """«الاقتراح والموافقة والتجاوز» — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٥.

    One row each time the doctor answers the program's suggestion for the
    next heart review: what was suggested (the rule set's version and source,
    the row, the facts it was built on, or what was missing), what the doctor
    chose, and — when it is not what was suggested — why. Tied to the heart
    review it was made on (``last_review``): a newer review asks again. Rows
    are never edited or deleted; a second answer is a second row.
    """
    __tablename__ = "cardio_followup_decisions"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"),
                           nullable=False, index=True)
    visit_id = db.Column(db.Integer, db.ForeignKey("visits.id"), index=True)
    # The heart review the suggestion counted from.
    last_review = db.Column(db.Date, nullable=False)

    # What was suggested. No rule set for the old unversioned table.
    rule_set_id = db.Column(db.Integer, db.ForeignKey("cardio_rule_sets.id"))
    rule_version = db.Column(db.Integer)
    rule_source = db.Column(db.String(300))
    basis = db.Column(db.String(10))          # "rules" / "table" / "none"
    row = db.Column(db.Integer)
    months = db.Column(db.Float)
    suggested_due = db.Column(db.Date)        # none when facts were missing
    missing_json = db.Column(db.String(200))
    facts_json = db.Column(db.Text)

    # What the doctor chose.
    status = db.Column(db.String(10), nullable=False)
    final_due = db.Column(db.Date, nullable=False)
    # ق-٤ب/أ-١٢: «موافق» on a suggestion that is a range keeps the range —
    # the visit is due from final_due to final_due_to, late once it ends.
    # Empty for one day the doctor chose.
    final_due_to = db.Column(db.Date)
    reason = db.Column(db.String(500))
    decided_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    decided_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    doctor = db.relationship("User", foreign_keys=[decided_by])
    rule_set = db.relationship("CardioRuleSet", foreign_keys=[rule_set_id])

    @property
    def missing(self):
        import json

        try:
            return list(json.loads(self.missing_json or "[]"))
        except (TypeError, ValueError):
            return []
