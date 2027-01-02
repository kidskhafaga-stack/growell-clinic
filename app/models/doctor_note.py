"""A doctor's own message to the clinic's WhatsApp, read as time off.

«الدكتور بعت تليفون العيادة انا معتذر يوم كذا ويوم كذا … فهو يستوعب الرسايل
ويشوف الرقم الدكتور ده متسجل مع فلان فلان، فيبعت … معتذر» (the owner,
28 Dec 2026).

The program reads the days out of the message and keeps them here as a
suggestion. Nothing is written into the doctor's schedule and no family is
told until a person at the clinic opens «رسائل الأطباء», checks the days and
presses save — the ordinary time-off form, with everything it does after.
See ``app/utils/doctor_note.py``.
"""
from datetime import datetime

from app.extensions import db

#: new → waiting for a person; applied → saved as time off; dismissed →
#: a person said it was not time off (or handled it by hand).
NOTE_STATES = ("new", "applied", "dismissed")


class DoctorNote(db.Model):
    __tablename__ = "doctor_notes"

    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey("message_logs.id"), index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    text = db.Column(db.Text, nullable=False, default="")
    #: What was read, as JSON: ``[{"first": "YYYY-MM-DD", "last": …,
    #: "start": "HH:MM" | null, "end": …}]``. Empty when no day could be read:
    #: the person fills the days in.
    periods = db.Column(db.Text, nullable=False, default="[]")
    #: rules → read by the program's own rules; ai → by the clinic's AI;
    #: none → the words say «away» but no day could be read.
    read_by = db.Column(db.String(8), nullable=False, default="rules")
    state = db.Column(db.String(10), nullable=False, default="new", index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    closed_at = db.Column(db.DateTime)
    closed_by = db.Column(db.Integer, db.ForeignKey("users.id"))

    doctor = db.relationship("User", foreign_keys=[doctor_id])
    message = db.relationship("MessageLog", foreign_keys=[message_id])

    def __repr__(self):
        return f"<DoctorNote d={self.doctor_id} {self.state}>"
