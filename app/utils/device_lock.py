"""Wrong passwords from one device lock that device for a while
(SECURITY_PLAN أ-٢ (٣)).

Two guards already stood at the login form, and neither was this one:

* **per username** (`auth/routes._lockout_config`) — five bad passwords for
  one name lock that name. A script trying a different name every time never
  meets it.
* **per minute** (`utils/rate_limit`) — ten posts a minute from one caller.
  It forgets on restart and lives in one process's memory, and a script that
  sends nine a minute is never refused at all.

This counts the wrong passwords **from the device**, in the activity log the
login form already writes them to, so it survives a restart and is the same
count for every worker: five wrong in five minutes, and that device is
refused for fifteen. The numbers are the owner's spec and live in the
security settings; attempts = 0 switches it off.

While the device is refused its attempts are not counted again, so waiting
the time out always works — a refusal that renewed itself on every try
would lock a receptionist out for the day.

**The device is `client_ip()`** — the same caller the rate limit counts. On a
clinic network that is the desk. Behind a proxy that forwards
``X-Forwarded-For`` it is what the proxy says, which is as far as this
program can see.
"""
import math
from datetime import datetime, timedelta

DEFAULTS = {"login_device_attempts": 5,
            "login_device_window": 5,
            "login_device_block": 15}
LIMITS = {"login_device_attempts": (0, 50),
          "login_device_window": (1, 1440),
          "login_device_block": (1, 1440)}


def config():
    """``(attempts, window_minutes, block_minutes)`` from the settings."""
    from app.models import Setting

    out = []
    for key, default in DEFAULTS.items():
        low, high = LIMITS[key]
        try:
            value = int(Setting.get(key, str(default)) or default)
        except (TypeError, ValueError):
            value = default
        out.append(max(low, min(value, high)))
    return tuple(out)


def _failures(ip, since):
    from app.models import ActivityLog

    rows = (ActivityLog.query.with_entities(ActivityLog.created_at)
            .filter(ActivityLog.action == "login_failed",
                    ActivityLog.ip_address == ip,
                    ActivityLog.created_at >= since)
            .order_by(ActivityLog.created_at).all())
    return [r[0] for r in rows]


def locked_until(ip, now=None):
    """When this device may try again, or ``None`` if it may now.

    A lock starts at the wrong password that made ``attempts`` inside one
    window, and lasts ``block`` minutes from that try.
    """
    if not ip:
        return None
    attempts, window, block = config()
    if not attempts:
        return None
    now = now or datetime.utcnow()
    times = _failures(ip, now - timedelta(minutes=window + block))
    until = None
    span = timedelta(minutes=window)
    for i in range(attempts - 1, len(times)):
        if times[i] - times[i - attempts + 1] <= span:
            end = times[i] + timedelta(minutes=block)
            if until is None or end > until:
                until = end
    if until is not None and until > now:
        return until
    return None


def minutes_left(until, now=None):
    """Whole minutes until ``until``, never less than one."""
    now = now or datetime.utcnow()
    return max(1, math.ceil((until - now).total_seconds() / 60))
