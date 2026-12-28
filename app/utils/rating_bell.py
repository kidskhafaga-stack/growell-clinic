"""«وصل تقييم جديد» — the families' ratings in the bell.

The owner asked for it (28 ديسمبر): a rating should not wait in a monthly
average for somebody to go and look. Every way a survey is answered — the
page, the page outside the clinic, a WhatsApp reply, the quick buttons —
stamps ``Feedback.submitted_at``, so the bell counts what arrived since this
person last opened «إجابات الاستبيان» (``messages.satisfaction_answers``,
which marks them seen).

Per person, so it is added in ``notifications.get_notifications`` and not in
the list shared by everybody. A low one (the same line the complaints use,
``utils/complaints.is_complaint``) turns the alert red: that family is
already a conversation in the inbox, and this says so to whoever reads
ratings.
"""
from datetime import datetime, timedelta

#: Never further back than this — a person who has not looked for a month is
#: told about this week, not handed a hundred.
LOOKBACK_DAYS = 7
#: Somebody who never opened the answers starts from the last day.
FIRST_LOOK_HOURS = 24
#: The most rows read to find the low ones.
SCAN = 200


#: Where this person's «seen up to» is kept: beside their dismissed alerts
#: (``notif_dismiss:<id>``), which the bell reads anyway — a key of its own
#: would cost every page one more read.
SEEN = "_ratings_seen"


def recent(now=None):
    """``[(submitted_at, low)]`` for the last ``LOOKBACK_DAYS`` — worked out
    with the bell's shared list (``notifications._compute``), not per page."""
    from app.models import Feedback
    from app.utils.complaints import is_complaint

    now = now or datetime.utcnow()
    rows = (Feedback.query
            .filter(Feedback.status == "submitted",
                    Feedback.submitted_at > now - timedelta(days=LOOKBACK_DAYS))
            .order_by(Feedback.submitted_at.desc())
            .limit(SCAN).all())
    return [(fb.submitted_at, is_complaint(fb)) for fb in rows]


def since(dismissed, now=None):
    """From when this person's new ratings are counted."""
    now = now or datetime.utcnow()
    floor = now - timedelta(days=LOOKBACK_DAYS)
    raw = ((dismissed or {}).get(SEEN) or {}).get("t") or ""
    try:
        seen = datetime.fromisoformat(raw) if raw else now - timedelta(hours=FIRST_LOOK_HOURS)
    except ValueError:
        seen = now - timedelta(hours=FIRST_LOOK_HOURS)
    return max(seen, floor)


def new_for(rows, dismissed, now=None):
    """``(how many, how many of them low)`` arrived since this person looked."""
    after = since(dismissed, now)
    mine = [low for at, low in rows if at and at > after]
    return len(mine), sum(1 for low in mine if low)


def mark_seen(user, now=None):
    """Opened the answers: nothing before now is new for this person."""
    import json

    from app.extensions import db
    from app.models import Setting
    from app.utils.notifications import _dismissed_map

    data = _dismissed_map(user)
    data[SEEN] = {"t": (now or datetime.utcnow()).isoformat()}
    Setting.set(f"notif_dismiss:{user.id}", json.dumps(data))
    db.session.commit()


def bell_item(user, rows, dismissed):
    """The bell's line for this person, or None."""
    if not user.can_access("messages"):
        return None
    n, low = new_for(rows, dismissed)
    if not n:
        return None
    return {"key": "new_ratings_low" if low else "new_ratings", "module": "messages",
            "icon": "star-half" if low else "star", "severity": "danger" if low else "info",
            "count": n, "endpoint": "messages.satisfaction_answers",
            "kwargs": {}}
