"""The trail of edits and deletions on medical records (SECURITY_PLAN أ-٥ (٥)).

A row is only ever added: nothing in the program updates or deletes one, and
the ORM refuses if anything tries. ``action`` is ``edit`` (``data`` holds each
changed field as ``[before, after]``), ``delete`` (``data`` holds every column
of the row as it was, so «رجّعه» can put it back whole) or ``restore`` (the
manager put a deleted batch back). Rows deleted in one save share ``batch``,
so a prescription comes back with its items.
"""
from datetime import datetime

from app.extensions import db

TRAIL_ACTIONS = ("edit", "delete", "restore")


class RecordTrail(db.Model):
    __tablename__ = "record_trail"

    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.String(10), nullable=False, index=True)
    entity = db.Column(db.String(60), nullable=False)
    entity_id = db.Column(db.Integer)
    patient_id = db.Column(db.Integer, index=True)
    batch = db.Column(db.String(32), index=True)
    # The record the deletion started from (False for what went with it).
    head = db.Column(db.Boolean, default=True, nullable=False)
    data = db.Column(db.Text, nullable=False, default="{}")

    user = db.relationship("User")

    def __repr__(self):
        return f"<RecordTrail {self.action} {self.entity}#{self.entity_id}>"


def _refuse(mapper, connection, target):  # noqa: ARG001
    raise RuntimeError("record_trail rows are only ever added")


db.event.listen(RecordTrail, "before_update", _refuse)
db.event.listen(RecordTrail, "before_delete", _refuse)
