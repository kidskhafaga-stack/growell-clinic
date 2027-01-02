"""«خصم مستني موافقة» — the list a manager says «موافق / لا» from.

The refund's twin (``utils/discount_approval``). The desk sees what it asked
and what was answered; a manager sees everything waiting and decides it.
"""
from functools import wraps

from flask import (abort, current_app, flash, redirect, render_template,
                   request, url_for)
from flask_login import current_user

from app.blueprints.finance import finance_bp
from app.extensions import db
from app.i18n import t
from app.models import ActivityLog, DiscountRequest
from app.utils import discount_approval
from app.utils.decorators import client_ip
from app.utils.money import format_money


def _desk(user):
    return user.can_access("finance") or user.can("cashier")


def _desk_or_approver(view):
    """The till's people — and whoever the clinic named to say «موافق», who
    may be its doctor with no till of their own (``discount_approvers``)."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return current_app.login_manager.unauthorized()
        from app.utils.facility import module_enabled
        if not module_enabled("finance"):
            abort(404)
        if _desk(current_user) or discount_approval.can_decide(current_user):
            return view(*args, **kwargs)
        abort(403, description=t("auth.no_permission"))

    return wrapped


@finance_bp.route("/discount-requests")
@_desk_or_approver
def discount_requests():
    q = DiscountRequest.query
    if not discount_approval.can_decide(current_user):
        q = q.filter(DiscountRequest.requested_by == current_user.id)
    pending = q.filter(DiscountRequest.status == "pending") \
               .order_by(DiscountRequest.created_at).all()
    history = q.filter(DiscountRequest.status != "pending") \
               .order_by(DiscountRequest.decided_at.desc()).limit(50).all()
    # Opening the answers takes them out of the asker's bell.
    discount_approval.mark_seen(current_user)
    from app.utils import notifications

    notifications.invalidate()
    return render_template("finance/discount_requests.html", pending=pending,
                           history=history, is_on=discount_approval.on(),
                           free=discount_approval.free_up_to())


@finance_bp.route("/discount-requests/<int:req_id>/decide", methods=["POST"])
@_desk_or_approver
def discount_request_decide(req_id):
    if not discount_approval.can_decide(current_user):
        abort(403)
    req = db.get_or_404(DiscountRequest, req_id)
    from app.blueprints.finance import routes as fin
    from app.utils import holds

    # Back to where the answer came from — the bill, or this list. Said as a
    # word, never as an address from the form, so nobody is sent elsewhere.
    if request.form.get("back") == "bill" and _desk(current_user):
        back = url_for("finance.invoice_view", invoice_id=req.invoice_id)
    else:
        back = url_for("finance.discount_requests")
    if req.invoice is not None and fin._period_blocked(req.invoice.invoice_date):
        return redirect(back)
    # Two managers on one request take turns; the second finds it decided.
    holds.bill(req.invoice)
    db.session.refresh(req)
    approve = request.form.get("decision") == "approve"
    said = discount_approval.decide(req, approve, current_user)
    if said == "decided":
        db.session.rollback()
        flash(t("discount_ok.already"), "warning")
        return redirect(back)
    ActivityLog.record("discount." + ("approve" if said == "approved" else "reject"),
                       user_id=current_user.id, entity="invoice",
                       entity_id=req.invoice_id,
                       detail=f"{req.invoice.invoice_number}:{req.amount}",
                       ip_address=client_ip())
    db.session.commit()
    from app.utils import notifications

    notifications.invalidate()
    if said == "approved":
        flash(t("discount_ok.approved", amount=format_money(req.amount)), "success")
        if (req.invoice.balance or 0) < 0:
            # The family had already paid the full price.
            flash(t("discount_ok.paid_already",
                    amount=format_money(-req.invoice.balance)), "info")
    elif said == "gone":
        flash(t("discount_ok.gone"), "warning")
    else:
        flash(t("discount_ok.rejected"), "info")
    return redirect(back)
