"""The counts the parents' page Worker keeps for each page, kept here too
(PARENTS_ONLINE_PLAN.md أ-٧, §3-ز).

The Worker deletes a page's counts with the page, so the program keeps its
own copy each time it pulls. Counts only — how many times, from which
country and city (approximate, from Cloudflare), which kind of device, which
channel, which hour. No IP address and no full User-Agent ever reach here.
"""
import json
from datetime import datetime

from app.extensions import db


class ParentPageStat(db.Model):
    __tablename__ = "parent_page_stats"

    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(4), nullable=False)
    page_id = db.Column(db.String(40), nullable=False, unique=True, index=True)
    opens = db.Column(db.Integer, nullable=False, default=0)
    first_at = db.Column(db.DateTime)       # UTC
    last_at = db.Column(db.DateTime)        # UTC
    bad = db.Column(db.Integer, nullable=False, default=0)
    bad_last = db.Column(db.DateTime)       # UTC
    # {"EG": 3, ...} for each of: countries, cities, devices, channels,
    # languages, hours (UTC hour → count).
    counts = db.Column(db.Text)
    pulled_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    FIELDS = ("cc", "ci", "dv", "ch", "lg", "hr")

    def tally(self, field):
        try:
            return dict((json.loads(self.counts or "{}") or {}).get(field) or {})
        except (TypeError, ValueError):
            return {}
