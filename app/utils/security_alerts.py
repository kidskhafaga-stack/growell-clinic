"""The bell's security alerts for the administrators (SECURITY_PLAN.md أ-٥ (٤)).

Read off the sign-in log in **one** query over the last day, because the bell
is rebuilt for everybody on one unlucky request and its cost has to stay a
fixed number of table reads:

* ``failed_burst`` — a name that took three wrong passwords inside a quarter
  of an hour (the spec's own numbers);
* ``new_device`` — somebody signed in from a browser they never used before;
* ``after_hours`` — a sign-in outside the clinic's hours (only once the clinic
  wrote hours down);
* ``device_locked`` — a desk that was locked out for too many wrong tries.

Each is switched on and off in the settings, all on out of the box. They sit
under the ``settings`` module, so only administrators see them, and each one
opens the sign-in log on just that.
"""
from datetime import datetime, timedelta

WINDOW = timedelta(hours=24)
BURST_TRIES, BURST_MINUTES = 3, 15
# (alert, setting key, icon, severity, the log's own filter)
ALERTS = (
    ("failed_burst", "alert_failed_burst", "shield-exclamation", "danger", {"flag": "failed"}),
    ("device_locked", "alert_device_locked", "lock", "danger", {"flag": "failed"}),
    ("new_device", "alert_new_device", "laptop", "warning", {"flag": "new_device"}),
    ("after_hours", "alert_after_hours", "moon-stars", "warning", {"flag": "after_hours"}),
)
KEYS = tuple(key for _a, key, *_rest in ALERTS)


def on(key):
    from app.models import Setting

    return (Setting.get(key, "1") or "1") != "0"


def _bursts(failures):
    """Names with ``BURST_TRIES`` wrong passwords inside ``BURST_MINUTES``."""
    by_name = {}
    for name, at in failures:
        by_name.setdefault((name or "").strip().lower(), []).append(at)
    hit = 0
    span = timedelta(minutes=BURST_MINUTES)
    for name, times in by_name.items():
        if not name:
            continue
        times.sort()
        if any(times[i + BURST_TRIES - 1] - times[i] <= span
               for i in range(len(times) - BURST_TRIES + 1)):
            hit += 1
    return hit


def counts(now=None):
    """``{alert: count}`` over the last day, for the alerts switched on."""
    wanted = [a for a, key, *_r in ALERTS if on(key)]
    if not wanted:
        return {}
    from app.extensions import db
    from app.models import ActivityLog

    since = (now or datetime.utcnow()) - WINDOW
    rows = (db.session.query(ActivityLog.action, ActivityLog.detail, ActivityLog.created_at)
            .filter(ActivityLog.created_at >= since,
                    ActivityLog.action.in_(("login", "login_failed", "login_device_locked")))
            .all())
    found = {
        "failed_burst": _bursts([(d, at) for a, d, at in rows if a == "login_failed"]),
        "device_locked": sum(1 for a, _d, _at in rows if a == "login_device_locked"),
        "new_device": sum(1 for a, d, _at in rows if a == "login" and "new_device" in (d or "").split(",")),
        "after_hours": sum(1 for a, d, _at in rows if a == "login" and "after_hours" in (d or "").split(",")),
    }
    return {a: found[a] for a in wanted if found[a]}


def items(now=None):
    """The bell's entries."""
    got = counts(now)
    return [{"key": f"security_{alert}", "module": "settings", "icon": icon,
             "severity": severity, "count": got[alert], "endpoint": "users.audit",
             "kwargs": {"kind": "login", **args}}
            for alert, _key, icon, severity, args in ALERTS if alert in got]
