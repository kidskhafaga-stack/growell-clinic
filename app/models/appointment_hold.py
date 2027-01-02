"""A booking moved because the doctor apologised, held for the family.

«اعتذار يتبعت للحالات الحجزه … ونطلب منهم يحجزوا موعد اخر ولهم الاولوية فى
اقرب وقت … بعد تاريخ الاعتذار» (the owner, 28 Dec 2026), and the way chosen:
«ميعاد مقترح محجوز ليهم».

The appointment itself moves to the nearest free time after the doctor's time
off, so the time is really kept (nobody else can book it). This row remembers
where it was, until when it is kept, and how it ended. See
``app/utils/apology.py``.
"""
from datetime import datetime

from app.extensions import db

#: waiting → the family has the message and has not answered;
#: confirmed → they (or the desk for them) said yes;
#: moved → the desk gave them another time; released → nobody answered in
#: time, the time went back to everybody and the family waits on the list;
#: cancelled → the family does not want a new time; done → the desk called a
#: released family and settled it.
HOLD_STATES = ("waiting", "confirmed", "moved", "released", "cancelled", "done")
OPEN_STATES = ("waiting", "released")


class AppointmentHold(db.Model):
    __tablename__ = "appointment_holds"

    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id"),
                               nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    # Where it was, before the apology.
    old_date = db.Column(db.Date, nullable=False)
    old_time = db.Column(db.Time, nullable=False)
    # Where it was put. Empty when nothing was free in the lookahead: the
    # family is then straight on the list.
    new_date = db.Column(db.Date)
    new_time = db.Column(db.Time)
    held_until = db.Column(db.DateTime)            # UTC
    state = db.Column(db.String(12), default="waiting", nullable=False, index=True)
    reason = db.Column(db.String(200))
    message_id = db.Column(db.Integer, db.ForeignKey("message_logs.id"))
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    closed_at = db.Column(db.DateTime)
    closed_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    appointment = db.relationship("Appointment", foreign_keys=[appointment_id])
    patient = db.relationship("Patient", foreign_keys=[patient_id])
    doctor = db.relationship("User", foreign_keys=[doctor_id])
    message = db.relationship("MessageLog", foreign_keys=[message_id])

    @property
    def is_open(self):
        return self.state in OPEN_STATES

    def __repr__(self):
        return f"<AppointmentHold a={self.appointment_id} {self.state}>"
