"""A parenteral-nutrition order for one child in a bed (TPN_PLAN.md ت-١).

One row is one day's bag as the doctor wrote it: the amounts **per kilo** and
the weight they were worked from. Everything the screens print about it — the
dextrose concentration, the rates, the non-protein calories — is worked from
these numbers each time (``utils/tpn``) and never stored, so a row cannot say
one thing and its arithmetic another.

**The order of work is the safety rule.** The doctor writes; a pharmacist
verifies it; a pharmacist prepares it; only then may a nurse hang it. Unlike a
ward drug, where the pharmacist's check is a record and never a block, a bag
the pharmacy has not made up does not exist to be hung — the owner's decision
of 13 Dec 2026: «التمريض ميعلقش قبل تحضير الصيدلي».

A written order is never edited. A change is a new order, and the old one is
stopped with the reason «replaced» — so what was hung last night stays
readable as it was.
"""
from datetime import datetime

from app.extensions import db

#: The stages, in the only order they may happen.
STAGES = ("written", "verified", "prepared", "hung", "stopped")


class TpnOrder(db.Model):
    __tablename__ = "tpn_orders"

    id = db.Column(db.Integer, primary_key=True)
    admission_id = db.Column(db.Integer, db.ForeignKey("admissions.id"),
                             nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"),
                           nullable=False, index=True)

    weight_kg = db.Column(db.Float, nullable=False)
    fluid_ml_kg = db.Column(db.Float, nullable=False)
    gir = db.Column(db.Float, nullable=False)            # mg/kg/min
    amino_g_kg = db.Column(db.Float, nullable=False, default=0)
    lipid_g_kg = db.Column(db.Float, nullable=False, default=0)
    lipid_pct = db.Column(db.Float)                      # the emulsion, e.g. 20
    aqueous_hours = db.Column(db.Float, nullable=False)
    lipid_hours = db.Column(db.Float)
    sodium = db.Column(db.Float)                         # mmol/kg/day
    potassium = db.Column(db.Float)
    calcium = db.Column(db.Float)
    phosphate = db.Column(db.Float)
    magnesium = db.Column(db.Float)
    note = db.Column(db.Text)

    written_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    written_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    verified_at = db.Column(db.DateTime)
    verified_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    prepared_at = db.Column(db.DateTime)
    prepared_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    batch = db.Column(db.String(80))
    use_by = db.Column(db.DateTime)
    hung_at = db.Column(db.DateTime)
    hung_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    stopped_at = db.Column(db.DateTime)
    stopped_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    stop_reason = db.Column(db.String(200))

    admission = db.relationship("Admission", backref=db.backref(
        "tpn_orders", lazy="dynamic", order_by="TpnOrder.written_at.desc()"))
    writer = db.relationship("User", foreign_keys=[written_by])
    verifier = db.relationship("User", foreign_keys=[verified_by])
    preparer = db.relationship("User", foreign_keys=[prepared_by])
    hanger = db.relationship("User", foreign_keys=[hung_by])
    stopper = db.relationship("User", foreign_keys=[stopped_by])

    @property
    def stage(self):
        if self.stopped_at:
            return "stopped"
        if self.hung_at:
            return "hung"
        if self.prepared_at:
            return "prepared"
        if self.verified_at:
            return "verified"
        return "written"

    @property
    def is_open(self):
        return self.stopped_at is None
