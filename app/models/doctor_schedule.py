"""Doctor working-hours schedule.

Each row is a working window for a doctor on a given weekday. A doctor may
have several windows per day (e.g. a morning and an evening shift). Slot
generation for smart booking reads these windows.
"""
from datetime import datetime, timedelta

from app.extensions import db

# Weekday convention follows Python's date.weekday(): Monday=0 .. Sunday=6.
# Display order starts on Saturday to match the Egyptian working week.
WEEKDAY_ORDER = [5, 6, 0, 1, 2, 3, 4]


class DoctorSchedule(db.Model):
    __tablename__ = "doctor_schedules"

    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(
        db.Integer, db.ForeignKey("users.id"), nullable=False, index=True
    )
    weekday = db.Column(db.Integer, nullable=False)  # 0=Mon .. 6=Sun
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    slot_minutes = db.Column(db.Integer, default=15, nullable=False)
    max_patients = db.Column(db.Integer)  # optional daily cap
    # Of those, how many are kept for families booking online — the website
    # and the family's page (WEBSITE_PLAN م-١٧). Empty: no separate count.
    online_patients = db.Column(db.Integer)
    # Where online booking starts in this window, as the doctor sets it: a
    # time («HH:MM», booking by time) or a turn number (booking by turn).
    online_from = db.Column(db.String(5))

    def online_start(self):
        """The first time an online booking may take here, or ``None``.
        A turn number N is the window's Nth place: start + (N-1) slots."""
        raw = (self.online_from or "").strip()
        if not raw:
            return None
        if raw.isdigit():
            n = max(int(raw), 1)
            anchor = datetime.combine(datetime.today(), self.start_time)
            return (anchor + timedelta(minutes=(n - 1) * (self.slot_minutes or 15))).time()
        try:
            return datetime.strptime(raw, "%H:%M").time()
        except ValueError:
            return None
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    # Optional seasonal window (e.g. Ramadan): a row with a date range overrides
    # the always-on schedule while the date falls inside it, then reverts.
    start_date = db.Column(db.Date)
    end_date = db.Column(db.Date)
    season_label = db.Column(db.String(60))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    doctor = db.relationship("User", backref="schedules")

    @property
    def is_seasonal(self):
        return bool(self.start_date or self.end_date)

    def iter_slots(self):
        """Yield ``time`` objects from start to end stepped by slot length."""
        anchor = datetime.combine(datetime.today(), self.start_time)
        end = datetime.combine(datetime.today(), self.end_time)
        step = timedelta(minutes=self.slot_minutes or 15)
        while anchor < end:
            yield anchor.time()
            anchor += step

    def __repr__(self):
        return f"<DoctorSchedule doc={self.doctor_id} wd={self.weekday}>"
