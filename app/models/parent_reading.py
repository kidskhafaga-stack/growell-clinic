"""A measurement a family took at home and sent from its page outside
(PARENTS_ONLINE_PLAN.md أ-١١, §3-ح-٢).

It is not the child's file. It waits here until a nurse or a doctor looks at
it and confirms it, and only then becomes a growth record marked «قياس في
البيت» (``source="home"``). It can also be turned down, with the reason kept.

What reaches the Worker is the numbers, the day and, on a family page, an
opaque token for the child — never a name.
"""
from datetime import datetime

from app.extensions import db

READING_STATUSES = ("new", "accepted", "rejected")


class ParentReading(db.Model):
    __tablename__ = "parent_readings"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    family_id = db.Column(db.Integer, db.ForeignKey("families.id"), index=True)
    status = db.Column(db.String(12), nullable=False, default="new", index=True)
    measured_on = db.Column(db.Date, nullable=False)
    weight_kg = db.Column(db.Float)
    height_cm = db.Column(db.Float)
    head_circ_cm = db.Column(db.Float)
    # Where it came from: the page (``p`` or ``f``) and the Worker's key, so
    # the same reading pulled twice is kept once.
    page_kind = db.Column(db.String(4))
    page_id = db.Column(db.String(40))
    remote_key = db.Column(db.String(80), unique=True)
    sent_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    pulled_at = db.Column(db.DateTime, default=datetime.utcnow)
    done_at = db.Column(db.DateTime)
    done_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    # The growth record it became, once confirmed.
    growth_record_id = db.Column(db.Integer, db.ForeignKey("growth_records.id"))
    reject_reason = db.Column(db.String(160))
    # أ-١٢ the heart child's home check: the saturation (a whole %) and the
    # signs the family ticked (the heart panel's ``sym_*`` codes, comma-
    # separated). A sign not ticked is «not asked», never «no».
    spo2 = db.Column(db.Integer)
    symptoms = db.Column(db.String(400))
    # أ-١٦ the diabetic child's typed readings: the meter's number in mg/dL by
    # the time of day it was taken (``parents_readings.SUGAR``), as
    # ``"gf:112,gb:180"``. Kept as sent; nothing is worked out from them.
    glucose = db.Column(db.String(120))
    # أ-١٧ the seizure diary: that day's count, the longest in minutes and
    # whether the rescue medicine was given (``parents_readings.SEIZURE``), as
    # ``"zc:2,zm:3.5,zr:1"``. Kept as sent.
    seizures = db.Column(db.String(60))

    patient = db.relationship("Patient")
    doer = db.relationship("User", foreign_keys=[done_by])
    growth_record = db.relationship("GrowthRecord")
