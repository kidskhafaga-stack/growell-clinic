"""«الخصم ده محتاج موافقة المدير» — the refund's twin, for a discount.

Asked for by the clinic's owner: a refund from the desk already waits for a
manager, who says «موافق» or «لا» from the bell, and the owner wanted the same
for a discount — *«عايزه للخصم كمان»*.

* **Off** unless the clinic switches it on (``discount_approval_required``).
  A clinic that never asked keeps its desk exactly as it was.
* A manager (an admin) never waits for themselves.
* Up to ``discount_no_approval_over`` per cent of the line the desk may give
  alone; past it the discount waits. Blank or zero: every manual discount
  waits.
* **Who says «موافق»** is the clinic's choice (``discount_approvers``): the
  people the admin ticks — the clinic's doctor, who owns it — hear it in the
  bell and the pop-up and decide. None ticked: the admins, as before. An admin
  may always decide from the list, so nothing is left stuck when the person
  named is away; and whoever may decide never waits for themselves.
* The discount somebody types on a line — and, when the clinic ticks it too
  (``discount_named_needs_approval``), a **named discount**: the one the
  program picks by itself (siblings, a club…) and the one the desk picks from
  the list, held by the same per cent. A contract's cover and a family's group
  discount still go on as they always did.

While it waits, the line keeps its full price — the bill never shows a
discount nobody approved — and the line says «خصم مستني موافقة». Approving puts
the discount on the line as it was written; «لا» leaves the line alone. The
person who asked hears the answer in their bell.
"""
from datetime import datetime

from app.extensions import db

ON_KEY = "discount_approval_required"
FREE_KEY = "discount_no_approval_over"
WHO_KEY = "discount_approvers"
NAMED_KEY = "discount_named_needs_approval"


def on():
    from app.models import Setting

    return Setting.get(ON_KEY, "0") == "1"


def free_up_to():
    """The share of a line, in per cent, the desk may take off alone."""
    from app.models import Setting

    try:
        return max(0.0, float(Setting.get(FREE_KEY, "") or 0))
    except (TypeError, ValueError):
        return 0.0


def approver_ids():
    """The people the clinic named to say «موافق» — empty: the admins."""
    from app.models import Setting

    raw = Setting.get(WHO_KEY, "") or ""
    return {int(x) for x in raw.split(",") if x.strip().isdigit()}


def notified(user):
    """Whether ``user`` hears a request in the bell and the pop-up."""
    if user is None or getattr(user, "id", None) is None:
        return False
    ids = approver_ids()
    if ids:
        return user.id in ids
    return bool(getattr(user, "is_admin", False))


def can_decide(user):
    """Whether ``user`` may say «موافق / لا» — the people named, or an admin."""
    if user is None or getattr(user, "id", None) is None:
        return False
    if not getattr(user, "is_authenticated", True):
        return False
    return bool(getattr(user, "is_admin", False)) or user.id in approver_ids()


def people():
    """Everyone who could be named, for the settings screen: admins and
    doctors first, as they are who a clinic means."""
    from app.models import User

    rows = User.query.filter(User.is_active.is_(True)).all()
    order = {"admin": 0, "doctor": 1}
    return sorted(rows, key=lambda u: (order.get(u.role, 2), u.full_name or u.username or ""))


def named_on():
    from app.models import Setting

    return on() and Setting.get(NAMED_KEY, "0") == "1"


def needs(user, item):
    """Whether the discount now written on ``item`` must wait for a manager."""
    if not on() or user is None or can_decide(user):
        return False
    amount = item.discount_amount or 0
    if amount <= 0:
        return False
    gross = item.gross or 0
    if gross <= 0:
        return True
    return 100.0 * amount / gross > free_up_to() + 1e-9


def hold(item, invoice, user, before=(0, False)):
    """Take the discount off the line and leave it waiting for a manager.

    ``before`` is the discount the line carried until now: it stays, and only
    the new one waits. Returns the request."""
    from app.models import DiscountRequest

    req = DiscountRequest(
        invoice_id=invoice.id, item_id=item.id,
        value=item.discount_value or 0, is_percent=bool(item.discount_is_percent),
        amount=item.discount_amount or 0, line_gross=item.gross or 0,
        requested_by=getattr(user, "id", None))
    item.discount_value, item.discount_is_percent = before
    db.session.add(req)
    return req


def before_named(invoice):
    """What every line carries now, taken just before a named discount goes on
    — so :func:`hold_named` knows which lines it touched."""
    return {id(it): (it.discount_value, it.discount_is_percent, it.discount_amount or 0)
            for it in invoice.items}


def hold_named(invoice, disc, user, before):
    """A named discount just went on ``invoice``: keep it, or — past the per
    cent the desk may give alone — take it back off and leave it waiting.

    Returns the request when it waits, else ``None`` (the discount stays)."""
    from app.models import DiscountRequest

    # Nobody at the desk (a job, a script): nothing to wait for.
    if not named_on() or getattr(user, "id", None) is None or can_decide(user):
        return None
    touched = [it for it in invoice.items
               if (it.discount_amount or 0) > before.get(id(it), (0, False, 0))[2] + 1e-9]
    amount = sum((it.discount_amount or 0) - before.get(id(it), (0, False, 0))[2]
                 for it in touched)
    gross = sum(it.gross or 0 for it in touched)
    if amount <= 0:
        return None
    if gross > 0 and 100.0 * amount / gross <= free_up_to() + 1e-9:
        return None
    for it in touched:
        value, pct, _amount = before.get(id(it), (0, False, 0))
        it.discount_value, it.discount_is_percent = value, pct
        if it.service is not None:
            it.commission_amount = it.service.doctor_share(it.net, invoice.doctor)
    invoice.discount_id = None
    invoice.discount_name = None
    req = DiscountRequest(
        invoice=invoice, discount_id=disc.id,
        value=disc.value or 0, is_percent=bool(disc.is_percent),
        amount=amount, line_gross=gross, reason=disc.display_name()[:200],
        requested_by=getattr(user, "id", None))
    db.session.add(req)
    return req


def waiting_named(invoice):
    """This bill's named discounts still waiting (usually one)."""
    from app.models import DiscountRequest

    if invoice is None or invoice.id is None:
        return []
    return (DiscountRequest.query
            .filter(DiscountRequest.invoice_id == invoice.id,
                    DiscountRequest.status == "pending",
                    DiscountRequest.discount_id.isnot(None))
            .all())


def waiting_on(invoice):
    """``{item_id: request}`` for this bill's lines still waiting."""
    from app.models import DiscountRequest

    if invoice is None or invoice.id is None:
        return {}
    rows = DiscountRequest.query.filter_by(invoice_id=invoice.id,
                                           status="pending").all()
    return {r.item_id: r for r in rows if r.item_id}


def decide(req, approve, user):
    """«موافق» or «لا». Returns ``"approved"``, ``"rejected"``, ``"gone"`` (the
    line was deleted meanwhile) or ``"decided"`` (somebody got there first)."""
    if req.status != "pending":
        return "decided"
    req.decided_by = getattr(user, "id", None)
    req.decided_at = datetime.utcnow()
    item = req.item
    if not approve:
        req.status = "rejected"
        return "rejected"
    if req.discount_id is not None and req.item_id is None:
        inv, disc = req.invoice, req.discount
        # Another named discount went on meanwhile (one per bill), or the
        # rule was deleted: nothing to put on.
        if inv is None or disc is None or inv.discount_id is not None:
            req.status = "rejected"
            return "gone"
        from app.blueprints.finance.routes import _apply_named_discount

        _apply_named_discount(inv, disc)
        inv.recalc_status()
        req.status = "approved"
        return "approved"
    if item is None or item.invoice_id != req.invoice_id:
        req.status = "rejected"
        return "gone"
    item.discount_value = req.value
    item.discount_is_percent = req.is_percent
    if item.service is not None:
        item.commission_amount = item.service.doctor_share(item.net, req.invoice.doctor)
    req.invoice.recalc_status()
    req.status = "approved"
    return "approved"


def bell_rows():
    """One read for the bell: ``(pending, {user_id: answers not seen})``."""
    from app.models import DiscountRequest

    rows = (db.session.query(DiscountRequest.status, DiscountRequest.requested_by)
            .filter(db.or_(DiscountRequest.status == "pending",
                           DiscountRequest.seen_at.is_(None)))
            .all())
    pending = sum(1 for st, _ in rows if st == "pending")
    answers = {}
    for st, who in rows:
        if st != "pending" and who:
            answers[who] = answers.get(who, 0) + 1
    return pending, answers


def mark_seen(user):
    """The person who asked opened the answers: out of their bell."""
    from app.models import DiscountRequest

    n = (DiscountRequest.query
         .filter(DiscountRequest.requested_by == user.id,
                 DiscountRequest.status != "pending",
                 DiscountRequest.seen_at.is_(None))
         .update({"seen_at": datetime.utcnow()}, synchronize_session=False))
    if n:
        db.session.commit()
    return n


def _said(req):
    from app.utils.money import format_money

    bill = req.invoice.invoice_number if req.invoice is not None else ""
    child = (req.invoice.patient.full_name
             if req.invoice is not None and req.invoice.patient is not None else "")
    return {"id": req.id, "amount": format_money(req.amount), "pct": req.percent,
            "bill": bill, "child": child,
            "line": (req.item.description if req.item is not None
                     else (req.reason or "")),
            "by": req.requester.full_name if req.requester is not None else ""}


def latest_pending():
    """The newest request waiting, said for the manager's pop-up."""
    from app.models import DiscountRequest

    req = (DiscountRequest.query.filter_by(status="pending")
           .order_by(DiscountRequest.id.desc()).first())
    return _said(req) if req is not None else None


def latest_answer(user):
    """The newest answer this person has not seen, for their pop-up."""
    from app.models import DiscountRequest

    req = (DiscountRequest.query
           .filter(DiscountRequest.requested_by == user.id,
                   DiscountRequest.status != "pending",
                   DiscountRequest.seen_at.is_(None))
           .order_by(DiscountRequest.decided_at.desc()).first())
    if req is None:
        return None
    out = _said(req)
    out["approved"] = req.status == "approved"
    out["invoice_id"] = req.invoice_id
    return out
