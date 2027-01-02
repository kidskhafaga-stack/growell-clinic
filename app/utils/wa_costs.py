"""What WhatsApp costs the clinic (CONNECTHUB_PLAN §14).

Meta charges the account in **dollars** for each template it delivers, at a
price per category: *marketing* (birthdays, recalls) costs more than
*utility* (reminders, the survey). A reply inside the 24 hours after the
family wrote is free, and so is a utility template sent while those 24 hours
are open. The clinic's bank then adds its own fee on top of the dollars (15%
by default). So the bill in pounds is::

    dollars × the rate the clinic enters × (1 + bank fee)

The prices and the rate are the clinic's to type in: Meta's rate card and the
pound both move, and a number invented here would be a wrong number shown as
a right one. Until they are in, the screen counts the messages and asks for
them.

Every message the program hands to Meta records which of these it was
(``MessageLog.billing``), at the moment it left, so the count does not have
to guess later whether the family had written that day.
"""
import json
from datetime import datetime, timedelta

from app.extensions import db
from app.models import MessageLog, Setting

SETTING = "wa_cost"
CHARGED = ("marketing", "utility")
FREE = ("utility_free", "service")
# The ones Meta bills: "sent" is the weakest of the three, but it is what the
# program knows when there is no delivery receipt yet.
GONE = ("sent", "delivered", "read")
DEFAULT_FEE = 15.0
NEAR = 80           # per cent of the budget at which the bell starts warning
WHO = ("admin", "admin_doctor")
PRICING_URL = "https://developers.facebook.com/docs/whatsapp/pricing"


def _num(raw, default=None):
    try:
        out = float(str(raw).replace(",", ".").strip())
    except (TypeError, ValueError):
        return default
    return out if out >= 0 else default


def config():
    """The clinic's prices, rate, fee and budget — ``None`` where not entered."""
    try:
        raw = json.loads(Setting.get(SETTING, "") or "{}")
    except ValueError:
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    who = raw.get("notify") if raw.get("notify") in WHO else "admin_doctor"
    return {"marketing": _num(raw.get("marketing")), "utility": _num(raw.get("utility")),
            "rate": _num(raw.get("rate")), "fee": _num(raw.get("fee"), DEFAULT_FEE),
            "budget": _num(raw.get("budget")), "notify": who,
            "pause": raw.get("pause") == "on"}


def save(form):
    """Store what the costs screen sent. Returns the new config."""
    out = {}
    for key in ("marketing", "utility", "rate", "fee", "budget"):
        value = _num(form.get(key))
        out[key] = "" if value is None else repr(value)
    out["notify"] = form.get("notify") if form.get("notify") in WHO else "admin_doctor"
    out["pause"] = "on" if form.get("pause") else "off"
    Setting.set(SETTING, json.dumps(out))
    return config()


def priced(cfg=None):
    cfg = cfg or config()
    return cfg["rate"] is not None and cfg["marketing"] is not None and cfg["utility"] is not None


# --------------------------------------------------------------- the stamp

def _kind_of_name(name):
    """The automatic type an approved template was made for, if the program
    made it (``pp_birthday_v2`` → ``birthday``)."""
    from app.utils import wa_meta_templates as wmt

    for kind, entry in wmt.rows_state().items():
        if entry.get("name") == name:
            return kind
    return None


def _family_wrote(phone, now):
    if not phone:
        return False
    return db.session.query(MessageLog.id).filter(
        MessageLog.direction == "in", MessageLog.to_phone == phone,
        MessageLog.created_at >= now - timedelta(hours=24)).first() is not None


def billing_for(template_type=None, template_name=None, phone=None, now=None):
    """How Meta bills one template leaving now: ``marketing``, ``utility``,
    or ``utility_free`` (a utility template while the family's 24 hours are
    open). Marketing is billed even then."""
    from app.utils.wa_meta_templates import MARKETING

    kind = template_type
    if kind in (None, "", "approved") and template_name:
        kind = _kind_of_name(template_name)
    if kind in MARKETING:
        return "marketing"
    return "utility_free" if _family_wrote(phone, now or datetime.utcnow()) else "utility"


# --------------------------------------------------------------- the count

def month_start(day=None):
    day = day or datetime.utcnow()
    return day.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _next_month(start):
    return (start + timedelta(days=32)).replace(day=1)


def _usd(cfg, billing):
    if billing not in CHARGED:
        return 0.0
    price = cfg.get(billing)
    return price or 0.0


def pounds(cfg, usd):
    """Dollars → pounds with the bank's fee on top (``None`` with no rate)."""
    if cfg["rate"] is None:
        return None
    return round(usd * cfg["rate"] * (1 + (cfg["fee"] or 0) / 100.0), 2)


def report(start=None, cfg=None):
    """One month of WhatsApp through Meta, type by type.

    ``{"start", "end", "rows": [...], "total": {...}, "forecast": {...},
       "heavy": kind | None, "priced": bool}`` — each row ``{"kind", "count",
       "charged", "free", "usd", "egp", "share", "marketing"}``.
    """
    cfg = cfg or config()
    start = month_start(start)
    end = _next_month(start)
    rows = {}
    q = (db.session.query(MessageLog.template_type, MessageLog.billing, db.func.count(MessageLog.id))
         .filter(MessageLog.direction == "out", MessageLog.billing.isnot(None),
                 MessageLog.status.in_(GONE),
                 MessageLog.sent_at >= start, MessageLog.sent_at < end)
         .group_by(MessageLog.template_type, MessageLog.billing))
    for kind, billing, n in q.all():
        kind = kind or "other"
        row = rows.setdefault(kind, {"kind": kind, "count": 0, "charged": 0, "free": 0,
                                     "usd": 0.0, "marketing": False})
        row["count"] += n
        if billing in CHARGED:
            row["charged"] += n
            row["usd"] += n * _usd(cfg, billing)
            row["marketing"] = row["marketing"] or billing == "marketing"
        else:
            row["free"] += n
    usd = sum(r["usd"] for r in rows.values())
    for row in rows.values():
        row["usd"] = round(row["usd"], 4)
        row["egp"] = pounds(cfg, row["usd"])
        row["share"] = round(100 * row["usd"] / usd) if usd else 0
    ordered = sorted(rows.values(), key=lambda r: (-r["usd"], -r["charged"], r["kind"]))
    total = {"count": sum(r["count"] for r in ordered),
             "charged": sum(r["charged"] for r in ordered),
             "free": sum(r["free"] for r in ordered),
             "usd": round(usd, 4), "egp": pounds(cfg, usd)}
    # The one worth a second look: the type taking the biggest part of the
    # bill, once it is a real part of it.
    heavy = ordered[0]["kind"] if ordered and ordered[0]["usd"] and ordered[0]["share"] >= 40 else None
    return {"start": start, "end": end, "rows": ordered, "total": total,
            "forecast": forecast(cfg), "heavy": heavy, "priced": priced(cfg),
            "budget": budget_state(cfg, total["egp"])}


def forecast(cfg=None, days=30):
    """What is already queued to go through Meta in the next ``days`` days, at
    full price — the most it can cost, since some will turn out free."""
    from app.utils.wa_meta_templates import MARKETING

    cfg = cfg or config()
    now = datetime.utcnow()
    q = (db.session.query(MessageLog.template_type, db.func.count(MessageLog.id))
         .filter(MessageLog.direction == "out", MessageLog.status == "queued",
                 MessageLog.provider == "cloud_api",
                 MessageLog.scheduled_at >= now, MessageLog.scheduled_at < now + timedelta(days=days))
         .group_by(MessageLog.template_type))
    count, usd = 0, 0.0
    for kind, n in q.all():
        count += n
        usd += n * _usd(cfg, "marketing" if kind in MARKETING else "utility")
    return {"count": count, "usd": round(usd, 4), "egp": pounds(cfg, usd), "days": days}


def budget_state(cfg=None, spent=None):
    """``None`` with no budget; else ``{"budget", "spent", "percent", "level"}``
    where level is ``ok`` / ``near`` (80%+) / ``over``."""
    cfg = cfg or config()
    if not cfg["budget"]:
        return None
    if spent is None:
        spent = month_spent(cfg)
    if spent is None:
        return None
    percent = int(round(100 * spent / cfg["budget"]))
    level = "over" if spent >= cfg["budget"] else "near" if percent >= NEAR else "ok"
    return {"budget": cfg["budget"], "spent": spent, "percent": percent, "level": level}


def month_spent(cfg=None):
    """This month's bill in pounds so far (``None`` while not priced)."""
    cfg = cfg or config()
    if not priced(cfg):
        return None
    start = month_start()
    q = (db.session.query(MessageLog.billing, db.func.count(MessageLog.id))
         .filter(MessageLog.direction == "out", MessageLog.billing.in_(CHARGED),
                 MessageLog.status.in_(GONE), MessageLog.sent_at >= start)
         .group_by(MessageLog.billing))
    return pounds(cfg, sum(n * _usd(cfg, b) for b, n in q.all()))


def paused(template_type):
    """A marketing type waits for a person once the month's budget is spent,
    when the clinic asked for that («وقّف رسايل المناسبات…»). Utility —
    reminders, the survey — never stops on money."""
    from app.utils.wa_meta_templates import MARKETING

    if template_type not in MARKETING:
        return False
    cfg = config()
    if not cfg["pause"]:
        return False
    state = budget_state(cfg)
    return bool(state and state["level"] == "over")


# --------------------------------------------------------------- Meta's own

def meta_bill(start=None):
    """Meta's own figure for the month, in its currency, from the account's
    pricing analytics — ``{"usd", "count", "currency"}`` or ``{"error"}``.
    Read only, and only when somebody presses for it."""
    from app.utils import whatsapp as wa

    cfg = wa.get_config()
    token = (cfg.get("cloud_token") or "").strip()
    waba = (Setting.get("wa_waba_id", "") or "").strip()
    if not token or not waba:
        return {"error": "not_connected"}
    start = month_start(start)
    end = min(_next_month(start), datetime.utcnow())
    field = ("pricing_analytics.start({s}).end({e}).granularity(MONTHLY)"
             ".dimensions([\"PRICING_CATEGORY\"])").format(
                 s=int(start.timestamp()), e=int(end.timestamp()))
    import urllib.error
    import urllib.parse
    import urllib.request
    url = (f"https://graph.facebook.com/{wa.GRAPH_VERSION}/{waba}?fields="
           + urllib.parse.quote(field) + ",currency")
    try:
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        return {"error": f"http_{exc.code}"}
    except Exception:  # noqa: BLE001 - network
        return {"error": "network"}
    usd, count = 0.0, 0
    for block in ((data.get("pricing_analytics") or {}).get("data") or []):
        for point in block.get("data_points") or []:
            usd += float(point.get("cost") or 0)
            count += int(point.get("volume") or 0)
    return {"usd": round(usd, 4), "count": count, "currency": data.get("currency") or "USD"}
