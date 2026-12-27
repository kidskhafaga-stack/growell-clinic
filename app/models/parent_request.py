"""A family asked the clinic for something from its page outside
(PARENTS_ONLINE_PLAN.md أ-٥, §3-د): a vaccination certificate, a
vaccination report or a medical report.

The request reaches the Worker with nothing but its type (and, on a family
page, an opaque token for the child); the program pulls it every few
minutes and keeps it here. It is closed by a person: «إصدار» for the
vaccination papers, and — for the medical report, which only the doctor
writes and approves — the doctor issuing it from the visit.

Money is never taken here. A paid request may open an ordinary unpaid
invoice; whether it is paid is what the cashier says.
"""
from datetime import datetime

from app.extensions import db

REQ_KINDS = ("cert", "vrep", "med")
REQ_STATUSES = ("new", "done", "cancelled")


class ParentRequest(db.Model):
    __tablename__ = "parent_requests"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    family_id = db.Column(db.Integer, db.ForeignKey("families.id"), index=True)
    kind = db.Column(db.String(8), nullable=False)
    status = db.Column(db.String(12), nullable=False, default="new", index=True)
    # Where it came from: the page (``p`` or ``f``) and the Worker's key,
    # so the same request pulled twice is kept once.
    page_kind = db.Column(db.String(4))
    page_id = db.Column(db.String(40))
    remote_key = db.Column(db.String(80), unique=True)
    asked_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    pulled_at = db.Column(db.DateTime, default=datetime.utcnow)
    done_at = db.Column(db.DateTime)
    done_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    # The medical report it was closed with, when it was.
    certificate_id = db.Column(db.Integer, db.ForeignKey("medical_certificates.id"))
    # A paid request's bill (never marked paid here).
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"))
    cancel_reason = db.Column(db.String(160))
    # أ-١٢ «اطلب ميعاد»: the request it put in «طلبات المواعيد» — the desk
    # books it there, and the family's page reads where it stands.
    booking_request_id = db.Column(db.Integer, db.ForeignKey("booking_requests.id"))
    # أ-٩ «اسأل العيادة عن التطعيم ده»: which vaccine, and the customer-service
    # lead it opened (``utils/leads``) — a person answers it there.
    vaccine_id = db.Column(db.Integer, db.ForeignKey("vaccines.id"))
    lead_id = db.Column(db.Integer, db.ForeignKey("crm_leads.id"))
    # §3-ي «ادفع أونلاين»: the family says it paid by InstaPay or a wallet
    # and gives the transaction number. ``pay_state`` is ``claimed`` until a
    # person at the clinic looks in the bank or wallet app and says ``ok``
    # (the payment is then recorded on the bill) or ``no``. The program
    # never decides it on its own.
    pay_method = db.Column(db.String(10))
    pay_ref = db.Column(db.String(40))
    pay_amount = db.Column(db.Float)
    pay_state = db.Column(db.String(8), index=True)
    pay_at = db.Column(db.DateTime)
    pay_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    pay_decided_at = db.Column(db.DateTime)

    patient = db.relationship("Patient")
    booking_request = db.relationship("BookingRequest")
    vaccine = db.relationship("Vaccine")
    lead = db.relationship("Lead")
    invoice = db.relationship("Invoice")
    doer = db.relationship("User", foreign_keys=[done_by])
    pay_checker = db.relationship("User", foreign_keys=[pay_by])
