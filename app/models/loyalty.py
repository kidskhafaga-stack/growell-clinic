"""A reward taken with loyalty points (LOYALTY_PLAN.md ن-١).

The points themselves are never stored: they are worked out from what was
paid and the doses given here, inside the validity window, every time. Only
what was **taken** is a row, so a balance is always «earned − taken» and a
cancelled redemption simply stops counting. Rows are never deleted.
"""
from datetime import datetime

from app.extensions import db


class LoyaltyRedemption(db.Model):
    __tablename__ = "loyalty_redemptions"

    id = db.Column(db.Integer, primary_key=True)
    # "f:<family id>" — the brothers share one balance — or "p:<patient id>".
    unit = db.Column(db.String(24), nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    reward = db.Column(db.String(20), nullable=False)      # the reward's key
    title = db.Column(db.String(120))                      # its name when taken
    points = db.Column(db.Integer, nullable=False)
    value = db.Column(db.Float, default=0, nullable=False)  # pounds, for a discount
    note = db.Column(db.String(120))
    status = db.Column(db.String(8), default="ok", nullable=False)   # ok · cancel
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=True)
    by_user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)   # UTC
    cancelled_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    cancelled_at = db.Column(db.DateTime)

    invoice = db.relationship("Invoice")
    patient = db.relationship("Patient")
