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
* Only the discount somebody types on a line. A named discount, a contract's
  cover and a family's group discount are rules a manager already set, and
  they go on as they always did.

While it waits, the line keeps its full price — the bill never shows a
discount nobody approved — and the line says «خصم مستني موافقة». Approving puts
the discount on the line as it was written; «لا» leaves the line alone. The
person who asked hears the answer in their bell.
"""
from datetime import datetime

from app.extensions import db

ON_KEY = "discount_approval_required"
FREE_KEY = "discount_no_approval_over"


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


def needs(user, item):
    """Whether the discount now written on ``item`` must wait for a manager."""
    if not on() or user is None or getattr(user, "is_admin", False):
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
            "line": req.item.description if req.item is not None else "",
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
