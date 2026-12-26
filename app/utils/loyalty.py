"""نقاط الولاء للأهل — LOYALTY_PLAN.md ن-١.

صاحب العيادة (٢٦ ديسمبر) بعت التسليم من برنامج التطعيمات: الأهل بيجمعوا
نقاط من الفلوس اللي دفعوها ومن التطعيمات اللي اتدّت في العيادة، والنقاط
للعيلة كلها لو الطفل في عيلة، وكل نقطة صالحة مدة من يوم ما اتكسبت.

What is held here:

* **Off out of the box.** A clinic that updates does not find a points
  system it never asked for (CLAUDE.md: the clinic's behaviour does not
  change after an update unless it asks).
* **Nothing is given for what was not paid or not given.** Money is the
  payments actually taken, less refunds, on the children's bills; a dose
  counts only if it is recorded as given here (not outside).
* **The balance is worked out, never stored**: earned inside the window −
  taken inside the window. A cancelled redemption stops counting.
* A reward shows only while it is on and today is inside its dates; once
  taken ``limit`` times in the window it is «maxed».
"""
from datetime import date, datetime, time, timedelta
import json
import re
import secrets

ON_KEY = "pts_on"
SHOW_KEY = "pts_show"
UNIT_KEY = "pts_money_unit"
MONEY_KEY = "pts_money"
VAX_KEY = "pts_vax"
DAYS_KEY = "pts_days"
REWARDS_KEY = "pts_rewards"
KEYS = (ON_KEY, SHOW_KEY, UNIT_KEY, MONEY_KEY, VAX_KEY, DAYS_KEY, REWARDS_KEY)

KINDS = ("cert", "disc", "free", "gift")
MAX_REWARDS = 15
SOON_DAYS = 30
DAYS_MIN, DAYS_MAX = 30, 1095


class RewardError(ValueError):
    """A reward list that cannot be saved; ``key`` is the i18n key, ``n`` the row."""

    def __init__(self, key, n=0):
        super().__init__(key)
        self.key, self.n = key, n


def _num(raw, default, lo=0.0, hi=1e9):
    try:
        return max(lo, min(hi, float(raw)))
    except (TypeError, ValueError):
        return default


def cfg():
    from app.models import Setting

    g = lambda k, d="": Setting.get(k, d) or d  # noqa: E731
    return {"on": g(ON_KEY, "0") == "1", "show": g(SHOW_KEY, "0") == "1",
            "money_unit": _num(g(UNIT_KEY, "100"), 100.0, 1),
            "pts_money": _num(g(MONEY_KEY, "1"), 1.0),
            "pts_vax": _num(g(VAX_KEY, "5"), 5.0),
            "days": int(_num(g(DAYS_KEY, "365"), 365, DAYS_MIN, DAYS_MAX))}


def default_rewards():
    return [{"key": "cert", "kind": "cert", "icon": "🎁", "ar": "شهادة تطعيمات مجانية",
             "en": "A free vaccination certificate", "cost": 50, "value": 0, "on": True,
             "from": "", "to": "", "limit": 0},
            {"key": "disc", "kind": "disc", "icon": "💸", "ar": "خصم ١٠٠ ج.م على الزيارة",
             "en": "EGP 100 off the visit", "cost": 100, "value": 100, "on": True,
             "from": "", "to": "", "limit": 0}]


def rewards_all():
    """Every reward the clinic set, live or not, in its order."""
    from app.models import Setting

    raw = Setting.get(REWARDS_KEY, "")
    try:
        got = json.loads(raw) if raw else None
    except ValueError:
        got = None
    return got if isinstance(got, list) else default_rewards()


def live(r, today=None):
    today = (today or _today()).isoformat()
    return bool(r.get("on", True)) and (not r.get("from") or r["from"] <= today) \
        and (not r.get("to") or r["to"] >= today)


def clean_rewards(rows):
    """The list as the settings screen sent it, made safe to keep — or
    :class:`RewardError` naming the first row that cannot be saved."""
    if not isinstance(rows, list):
        raise RewardError("loyalty.err_list")
    if len(rows) > MAX_REWARDS:
        raise RewardError("loyalty.err_too_many")
    cut = lambda v, n: re.sub(r'[<>`"]', "", str(v or "")).strip()[:n]  # noqa: E731

    def day(v):
        v = str(v or "").strip()[:10]
        return v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else ""

    clean, keys = [], set()
    for i, r in enumerate(rows, 1):
        if not isinstance(r, dict):
            continue
        ar, en = cut(r.get("ar"), 80), cut(r.get("en"), 80)
        if not ar or not en:
            raise RewardError("loyalty.err_names", i)
        try:
            cost = int(float(r.get("cost")))
            value = float(r.get("value") or 0)
            limit = int(float(r.get("limit") or 0))
        except (TypeError, ValueError):
            raise RewardError("loyalty.err_numbers", i)
        if not 1 <= cost <= 100000:
            raise RewardError("loyalty.err_cost", i)
        if value < 0 or limit < 0:
            raise RewardError("loyalty.err_negative", i)
        kind = r.get("kind") if r.get("kind") in KINDS else "gift"
        if kind == "disc" and value <= 0:
            raise RewardError("loyalty.err_disc_value", i)
        f, to = day(r.get("from")), day(r.get("to"))
        if f and to and f > to:
            raise RewardError("loyalty.err_dates", i)
        key = re.sub(r"[^a-z0-9_]", "", str(r.get("key") or "").lower())[:20]
        if not key or key in keys:
            key = "r" + secrets.token_hex(3)
        keys.add(key)
        clean.append({"key": key, "kind": kind, "icon": cut(r.get("icon"), 4), "ar": ar, "en": en,
                      "cost": cost, "value": round(value, 2), "on": bool(r.get("on", True)),
                      "from": f, "to": to, "limit": limit})
    return clean


def used_counts():
    """{reward key: times taken} over all time — a reward taken once is
    stopped, never deleted, so the old rows keep their meaning."""
    from sqlalchemy import func

    from app.extensions import db
    from app.models import LoyaltyRedemption

    return dict(db.session.query(LoyaltyRedemption.reward, func.count(LoyaltyRedemption.id))
                .filter(LoyaltyRedemption.status == "ok").group_by(LoyaltyRedemption.reward).all())


def _today():
    from app.utils.clock import local_today

    return local_today()


def _utc(day):
    """The start of a clinic day as the naive UTC the database stores."""
    from app.utils.clock import to_utc

    return to_utc(datetime.combine(day, time.min))


def unit(patient):
    """The family when the child is in one — the brothers share a balance —
    otherwise the child alone."""
    from app.models import Patient

    if patient.family_id:
        kids = [pid for (pid,) in Patient.query.with_entities(Patient.id)
                .filter(Patient.family_id == patient.family_id).all()]
        name = patient.family.family_name if patient.family else ""
        return {"unit": f"f:{patient.family_id}", "kind": "family", "name": name or "",
                "pids": kids or [patient.id]}
    return {"unit": f"p:{patient.id}", "kind": "child", "name": "", "pids": [patient.id]}


def _money_by_day(pids, start):
    """{clinic day: pounds paid less refunded} on the children's bills since ``start``."""
    from app.models import Invoice, Payment
    from app.utils import money
    from app.utils.clock import to_local

    out = {}
    rows = (Payment.query.join(Invoice, Payment.invoice_id == Invoice.id)
            .filter(Invoice.patient_id.in_(pids), Payment.paid_at >= _utc(start),
                    Payment.kind.in_(("payment", "refund")))
            .with_entities(Payment.paid_at, Payment.amount, Payment.kind).all())
    for at, amount, kind in rows:
        d = (to_local(at) or at).date()
        p = money.piastres(amount or 0)
        out[d] = out.get(d, 0) + (p if kind == "payment" else -p)
    return {d: money.pounds(v) for d, v in out.items()}


def _doses_by_day(pids, start):
    from sqlalchemy import func

    from app.extensions import db
    from app.models import PatientVaccine

    return dict(db.session.query(PatientVaccine.given_date, func.count(PatientVaccine.id))
                .filter(PatientVaccine.patient_id.in_(pids), PatientVaccine.event_type == "given",
                        PatientVaccine.given_outside.is_(False), PatientVaccine.given_date.isnot(None),
                        PatientVaccine.given_date >= start)
                .group_by(PatientVaccine.given_date).all())


def _earned(c, money_total, doses):
    return int(max(0.0, money_total) // c["money_unit"] * c["pts_money"]) + int(doses * c["pts_vax"])


def balance(patient, today=None):
    """Everything the child's screen and the parents' card show."""
    from app.models import LoyaltyRedemption

    c = cfg()
    today = today or _today()
    u = unit(patient)
    since = today - timedelta(days=c["days"])
    money_days = _money_by_day(u["pids"], since)
    dose_days = _doses_by_day(u["pids"], since)
    paid = round(sum(money_days.values()), 2)
    doses = sum(dose_days.values())
    p_money = int(max(0.0, paid) // c["money_unit"] * c["pts_money"])
    p_vax = int(doses * c["pts_vax"])
    taken = (LoyaltyRedemption.query.filter(LoyaltyRedemption.unit == u["unit"],
                                            LoyaltyRedemption.status == "ok",
                                            LoyaltyRedemption.created_at >= _utc(since))
             .order_by(LoyaltyRedemption.created_at.desc()).all())
    used = sum(r.points for r in taken)
    bal = max(0, p_money + p_vax - used)

    times = {}
    for r in taken:
        times[r.reward] = times.get(r.reward, 0) + 1
    rewards = []
    for r in rewards_all():
        if not live(r, today):
            continue
        n = times.get(r["key"], 0)
        limit = int(r.get("limit") or 0)
        maxed = bool(limit) and n >= limit
        cost = int(r.get("cost") or 1)
        rewards.append({**r, "cost": cost, "limit": limit, "value": float(r.get("value") or 0),
                        "taken": n, "maxed": maxed, "can": bal >= cost and not maxed})
    nxt = min((r for r in rewards if not r["can"] and not r["maxed"]), key=lambda r: r["cost"], default=None)

    # What runs out within a month: earned in the window's first 30 days.
    edge = since + timedelta(days=SOON_DAYS)
    soon = min(bal, _earned(c, sum(v for d, v in money_days.items() if d < edge),
                            sum(v for d, v in dose_days.items() if d < edge)))
    soon_by = None
    if soon > 0:
        first = min([d for d in list(money_days) + list(dose_days) if d < edge] or [edge])
        soon_by = min(today + timedelta(days=SOON_DAYS), first + timedelta(days=c["days"]))

    # Worth: the best discount the balance can buy, within each reward's limit.
    worth = 0.0
    for r in rewards:
        if r["kind"] == "disc" and r["value"] > 0 and not r["maxed"]:
            k = bal // r["cost"]
            if r["limit"]:
                k = min(k, r["limit"] - r["taken"])
            worth = max(worth, k * r["value"])

    recent = []
    for d in set(money_days) | set(dose_days):
        pts = _earned(c, money_days.get(d, 0), dose_days.get(d, 0))
        if pts > 0:
            recent.append({"day": d, "kind": "earn", "doses": dose_days.get(d, 0), "pts": pts})
    from app.utils.clock import to_local
    allr = {r["key"]: r for r in rewards_all()}
    for r in taken:
        known = allr.get(r.reward) or {}
        recent.append({"day": (to_local(r.created_at) or r.created_at).date(), "kind": "use",
                       "pts": -r.points, "ar": r.title or known.get("ar", ""),
                       "en": known.get("en") or r.title or ""})
    recent.sort(key=lambda x: x["day"], reverse=True)

    return {"cfg": c, "unit": u, "since": since, "paid": paid, "doses": doses,
            "p_money": p_money, "p_vax": p_vax, "used": used, "balance": bal,
            "rewards": rewards, "next": nxt, "soon": soon, "soon_by": soon_by,
            "worth": worth, "recent": recent[:6]}


def save_settings(form_on, form_show, unit_v, money_v, vax_v, days_v, rows, user_id=None, ip=None):
    """Keep the settings and the reward list; logs what changed. Raises
    :class:`RewardError` before writing anything when the list is wrong, or
    when a reward taken before was deleted instead of stopped."""
    from app.extensions import db
    from app.models import ActivityLog, Setting

    clean = clean_rewards(rows)
    used = used_counts()
    kept = {r["key"] for r in clean}
    for r in rewards_all():
        if r.get("key") in used and r["key"] not in kept:
            raise RewardError("loyalty.err_used_deleted")
    before = (cfg(), rewards_all())
    Setting.set(ON_KEY, "1" if form_on else "0")
    Setting.set(SHOW_KEY, "1" if form_show else "0")
    Setting.set(UNIT_KEY, str(_num(unit_v, 100.0, 1, 1e6)))
    Setting.set(MONEY_KEY, str(_num(money_v, 1.0, 0, 1e6)))
    Setting.set(VAX_KEY, str(_num(vax_v, 5.0, 0, 1e6)))
    Setting.set(DAYS_KEY, str(int(_num(days_v, 365, DAYS_MIN, DAYS_MAX))))
    Setting.set(REWARDS_KEY, json.dumps(clean, ensure_ascii=False))
    after = (cfg(), clean)
    if before != after:
        c = after[0]
        detail = (f"on={int(c['on'])} show={int(c['show'])} {c['pts_money']:g}/{c['money_unit']:g}EGP "
                  f"vax={c['pts_vax']:g} days={c['days']} · "
                  + "، ".join(f"{r['ar']} ({r['cost']}){'' if r['on'] else ' ×'}" for r in clean))[:400]
        ActivityLog.record("settings.loyalty", user_id=user_id, entity="settings", detail=detail,
                           ip_address=ip)
    db.session.commit()
    return before != after


def dmy(d):
    return d.strftime("%d/%m/%Y") if isinstance(d, date) else ""


# ------------------------------------------------- ن-٣: the discount on the bill
def till_offers(patient):
    """The «disc» rewards this family can take on the bill being collected —
    on, in their dates, under their limit and within the balance. ``None``
    while points are off; an empty list when nothing is in reach."""
    c = cfg()
    if not c["on"]:
        return None
    b = balance(patient)
    return {"balance": b["balance"],
            "rewards": [r for r in b["rewards"] if r["kind"] == "disc" and r["value"] > 0 and r["can"]]}


def _room(item):
    """What a fixed discount can still take off this line."""
    if item.discount_is_percent and (item.discount_value or 0) > 0:
        return 0.0
    return max(0.0, round(item.net, 2))


def apply_to_invoice(invoice, patient, key, user_id=None):
    """Take the reward ``key`` off ``invoice`` as a discount, and write the
    redemption against the bill so the points and the money move together.

    Everything is checked again here — the page is never trusted. A bill
    smaller than the reward is refused rather than eating the points for a
    part of it. Returns the :class:`LoyaltyRedemption`; raises
    :class:`RewardError` with the reason."""
    from app.extensions import db
    from app.models import LoyaltyRedemption

    c = cfg()
    if not c["on"]:
        raise RewardError("loyalty.err_off")
    b = balance(patient)
    rw = next((r for r in b["rewards"] if r["key"] == key), None)
    if rw is None or rw["kind"] != "disc" or rw["value"] <= 0:
        raise RewardError("loyalty.err_not_live")
    if rw["maxed"]:
        raise RewardError("loyalty.err_maxed")
    if b["balance"] < rw["cost"]:
        raise RewardError("loyalty.err_short")
    value = round(rw["value"], 2)
    lines = [i for i in invoice.items if _room(i) > 0]
    if round(sum(_room(i) for i in lines), 2) < value:
        raise RewardError("loyalty.err_bill_small")
    left = value
    for item in lines:
        take = round(min(left, _room(item)), 2)
        if take <= 0:
            break
        item.discount_value = round((item.discount_value or 0) + take, 2)
        item.discount_is_percent = False
        if (item.commission_amount or 0) > 0 and item.service is not None:
            item.commission_amount = item.service.doctor_share(item.net, item.doctor or invoice.doctor)
        left = round(left - take, 2)
    title = ((rw.get("icon") or "") + " " + rw.get("ar", "")).strip()[:120]
    if not invoice.discount_name:
        invoice.discount_name = title
    row = LoyaltyRedemption(unit=b["unit"]["unit"], patient_id=patient.id, reward=rw["key"], title=title,
                            points=rw["cost"], value=value, invoice_id=invoice.id, by_user_id=user_id)
    db.session.add(row)
    db.session.flush()
    return row


def return_for_invoice(invoice, user_id=None):
    """The whole bill went back: the points it spent come back too. The row
    stays, crossed out, like an admin's cancel. Returns the rows returned."""
    from app.models import LoyaltyRedemption

    rows = LoyaltyRedemption.query.filter_by(invoice_id=invoice.id, status="ok").all()
    now = datetime.utcnow()
    for r in rows:
        r.status, r.cancelled_by, r.cancelled_at = "cancel", user_id, now
        r.note = (r.note or "")[:80] + (" · " if r.note else "") + "↩ " + (invoice.invoice_number or "")
    return rows
