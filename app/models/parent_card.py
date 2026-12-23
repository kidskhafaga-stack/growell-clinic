"""What a specialty card shows the family on its page (PARENTS_ONLINE_PLAN.md
أ-١٢, §3-ح-٣) — the text the specialty doctor approved, with its versions.

The program ships a *draft* for each card (``app/data/parents_cards.json``),
every line with its source. Nothing in it reaches a family until a doctor who
works that card's panel approves a version; the newest approved version is
the one the page shows, and who approved it and when are kept — the same way
as the heart follow-up rules (ق-٤).
"""
import json
from datetime import datetime

from app.extensions import db

CARD_TEXT_STATUSES = ("draft", "approved", "retired")


class ParentCardText(db.Model):
    __tablename__ = "parent_card_texts"

    id = db.Column(db.Integer, primary_key=True)
    card = db.Column(db.String(40), nullable=False, index=True)
    version = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(10), nullable=False, default="draft", index=True)
    # ``[{"ar", "en", "source", "url"}]`` — the lines as the family reads them.
    lines_json = db.Column(db.Text, nullable=False, default="[]")
    title = db.Column(db.String(200))
    title_en = db.Column(db.String(200))

    written_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    written_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    approved_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    approved_at = db.Column(db.DateTime)
    retired_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    retired_at = db.Column(db.DateTime)

    writer = db.relationship("User", foreign_keys=[written_by])
    approver = db.relationship("User", foreign_keys=[approved_by])

    __table_args__ = (db.UniqueConstraint("card", "version", name="uq_parent_card_version"),)

    @property
    def lines(self):
        try:
            got = json.loads(self.lines_json or "[]")
        except (TypeError, ValueError):
            return []
        return [ln for ln in got if isinstance(ln, dict) and ln.get("ar")]
