"""Finance module — Services & Commissions (foundation).

Manages the clinic's chargeable services: pricing, max discount, doctor
commission (default + per-doctor overrides) and service bundles. Later
phases build invoices, doctor statements and discount claims on top.
"""
import calendar
from contextlib import contextmanager
from datetime import date, datetime, timedelta

from flask import (abort, flash, g, has_request_context, redirect,
                   render_template, request, session, url_for)
from flask_login import current_user

from app.blueprints.finance import finance_bp
from app.extensions import db
from app.i18n import t
from app.models import (
    APPOINTMENT_TYPES,
    CLIENT_CATEGORIES,
    COMMISSION_TYPES,
    COVERAGE_TYPES,
    DISCOUNT_TYPES,
    EXPENSE_CATEGORIES,
    INVOICE_KINDS,
    NamedDiscount,
    PAYER_TYPES,
    PAYMENT_METHODS,
    REFERENCE_METHODS,
    SERVICE_CATEGORIES,
    ActivityLog,
    CashDrawerDay,
    CashierShift,
    Claim,
    ClaimItem,
    DoctorServiceCommission,
    EInvoiceDocument,
    Expense,
    Invoice,
    InvoiceItem,
    Patient,
    PatientVaccine,
    PayerEntity,
    PayerServiceRate,
    Payment,
    Service,
    ServiceBundleItem,
    Setting,
    User,
    Visit,
)
from app.utils.decorators import (admin_required, capability_required,
                                   cashier_access, client_ip, module_required)
from app.utils.paging import paginate
from app.utils.once import once_per_form
from app.utils.finance import generate_invoice_number
from app.utils.money import format_money
from app.utils.vaccine_settlement import apply_settlement, pending_settlements
from app.utils.services import next_service_code
from app.utils.pricing import (
    service_for_visit_type,
)
from app.utils import billing
from app.utils import case_rates
from app.utils import cost_centres
from app.utils import einvoice as eta
from app.utils.sequences import retry_on_number_clash
from app.utils import money

MODULE = "finance"


@finance_bp.route("/refund-requests")
@module_required(MODULE)
def refund_requests():
    """Pending refund requests awaiting a manager + recent decisions (F4)."""
    from app.models import RefundRequest

    pending = (RefundRequest.query.filter_by(status="pending")
               .order_by(RefundRequest.created_at).all())
    history = (RefundRequest.query.filter(RefundRequest.status != "pending")
               .order_by(RefundRequest.decided_at.desc()).limit(50).all())
    from app.models import RefundNotice

    return render_template("finance/refund_requests.html",
                           pending=pending, history=history,
                           details={r.id: _request_details(r) for r in pending},
                           to_hand=RefundRequest.to_hand_over(),
                           # The other half of a refund: the doctor's answer
                           # to one that already went out. It stops nothing,
                           # so it has to be somewhere a person reads.
                           objections=RefundNotice.open_objections(),
                           refund_made=_refund_just_made())


def _paid_twice_today(on_date):
    from app.utils import refunds

    try:
        return refunds.paid_twice_on(on_date)
    except Exception:  # noqa: BLE001 — a suggestion never breaks the till
        return []


def _to_hand_over():
    """Approved refunds the desk still has to hand over — every one of them,
    not only the viewer's: the cashier who asked may have gone home."""
    from app.models import RefundRequest

    return RefundRequest.to_hand_over()


def _request_details(req):
    """What the manager needs beside «وافق / ارفض» (ر-٣): how the family paid,
    the lines asked for, the family's refunds this month — and, to the people
    allowed to see it, how much the doctor's share drops."""
    from app.utils import refunds as rf

    invoice = req.invoice
    if invoice is None:
        return {}
    lines = req.lines
    share = None
    if rf.sees_doctor_share(current_user):
        share = rf.doctor_share_of(invoice, min(req.amount, invoice.paid or 0),
                                   lines=lines or None)
    return {
        "paid_by": rf.original_method(invoice),
        "back_by": req.method,
        "lines": [it.description for it in lines],
        "month": rf.family_this_month(invoice),
        "share": share,
        "paid": round(invoice.paid or 0, 2),
    }


def _paid_twice(invoice):
    from app.utils import refunds

    try:
        return refunds.paid_twice_for(invoice)
    except Exception:  # noqa: BLE001 — a suggestion never breaks the bill
        return []


@finance_bp.route("/invoices/<int:invoice_id>/not-twice", methods=["POST"])
@cashier_access
def invoice_not_twice(invoice_id):
    """«مش مكرر» (ر-٤): the same service twice today was on purpose, and the
    suggestion goes quiet on this bill."""
    invoice = db.get_or_404(Invoice, invoice_id)
    if not invoice.twice_ok:
        invoice.twice_ok = True
        ActivityLog.record("invoice.not_twice", user_id=current_user.id,
                           entity="invoice", detail=invoice.invoice_number,
                           ip_address=client_ip())
        db.session.commit()
    # Back to the page the card was on — named, never a URL from the form.
    if request.form.get("back") == "cashier":
        return redirect(url_for("finance.cashier"))
    return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))


@finance_bp.route("/refund-requests/<int:req_id>/handed", methods=["POST"])
@cashier_access
@once_per_form
def refund_request_handed(req_id):
    """The desk says the approved money is in the family's hand (ر-٣) — the
    requester's bell stops ringing, and the row leaves the hand-over list."""
    from datetime import datetime as _dt

    from flask import abort

    from app.models import RefundRequest

    req = db.get_or_404(RefundRequest, req_id)
    if req.status != "approved" or req.payment_id is None:
        abort(404)
    if req.handed_at is None:
        req.handed_at = _dt.utcnow()
        req.handed_by = current_user.id
        ActivityLog.record("refund.handed", user_id=current_user.id,
                           entity="invoice",
                           detail=req.invoice.invoice_number if req.invoice else "",
                           ip_address=client_ip())
        db.session.commit()
        # The bell's «اتوافق — سلّم الفلوس» goes now, not a refresh later.
        from app.utils import notifications

        notifications.invalidate()
        flash(t("refunds.handed_done"), "success")
    # Back to one of the two pages the card lives on — named, never a URL
    # taken from the form.
    if request.form.get("back") == "requests":
        return redirect(url_for("finance.refund_requests"))
    return redirect(url_for("finance.cashier"))


@finance_bp.route("/refund-requests/<int:req_id>/decide", methods=["POST"])
@module_required(MODULE)
def refund_request_decide(req_id):
    """Approve (posts the real refund + journal entry) or reject. Admin only."""
    from datetime import datetime as _dt

    from flask import abort

    from app.models import RefundRequest

    if not current_user.is_admin:
        abort(403)
    req = db.get_or_404(RefundRequest, req_id)
    # Two managers deciding one request at once take turns, and the second
    # finds it decided (`utils/holds`) — not a second refund.
    from app.utils import holds

    holds.bill(req.invoice)
    db.session.refresh(req)
    if req.status != "pending":
        flash(t("refunds.already_decided"), "warning")
        return redirect(url_for("finance.refund_requests"))

    decision = (request.form.get("decision") or "").strip()
    if decision == "approve":
        invoice = req.invoice
        held = _drawer_short(req.method, min(req.amount, invoice.paid or 0))
        if held is not None:
            db.session.rollback()
            flash(t("refunds.drawer_short", held=format_money(held)), "danger")
            return redirect(url_for("finance.refund_requests"))
        refund_pay, _scope, closed = _post_refund(
            invoice, req.amount, req.method, req.reason,
            user_id=current_user.id, lines=req.lines or None)
        if closed:
            flash(t("refunds.invoice_closed", number=invoice.invoice_number),
                  "info")
        req.status = "approved"
        req.decided_by = current_user.id
        req.decided_at = _dt.utcnow()
        req.payment_id = refund_pay.id
        from app.blueprints.finance.service_change_routes import settle_request

        settle_request(req, True, refund_pay)
        ActivityLog.record("refund.approve", user_id=current_user.id,
                           entity="invoice", detail=invoice.invoice_number,
                           ip_address=client_ip())
        db.session.commit()
        # The requester's bell says «اتوافق» on their next page.
        from app.utils import notifications

        notifications.invalidate()
        session["refund_receipt"] = refund_pay.id
        _post_journal_safe("payment", refund_pay)
        flash(t("refunds.approved"), "success")
    else:
        req.status = "rejected"
        req.decided_by = current_user.id
        req.decided_at = _dt.utcnow()
        from app.blueprints.finance.service_change_routes import settle_request

        settle_request(req, False)
        ActivityLog.record("refund.reject", user_id=current_user.id,
                           entity="invoice",
                           detail=req.invoice.invoice_number if req.invoice else "",
                           ip_address=client_ip())
        db.session.commit()
        flash(t("refunds.rejected"), "info")
    return redirect(url_for("finance.refund_requests"))


def _post_refund(invoice, amount, method, reason, *, user_id, lines=None):
    """Put a refund on an invoice: the money, the closing, the doctor's copy.

    Both ways money goes back — an admin refunding at the desk and a manager
    approving somebody's request — end here, because the three things that
    have to happen alongside the payment are the three that used to happen in
    neither place. See :mod:`app.utils.refunds`.
    """
    from app.utils import refunds

    # Held, then measured: what is left to give back is what is left after
    # any refund saved in the same instant (`utils/holds`).
    from app.utils import holds

    holds.bill(invoice)
    amount = round(min(amount, invoice.paid), 2)
    scope = refunds.scope_of(invoice, amount)
    refund_pay = Payment(
        amount=amount, kind="refund",
        method=method if method in PAYMENT_METHODS else "cash",
        received_by=user_id, shift_id=_current_shift_id(), notes=reason)
    invoice.payments.append(refund_pay)
    db.session.flush()
    closed = refunds.close_if_emptied(invoice)
    invoice.recalc_status()
    # ر-١ — ticked lines carry their own doctor's share, not the bill's.
    refunds.notify_doctor(invoice, refund_pay, amount, scope=scope,
                          reason=reason, user_id=user_id, lines=lines)
    return refund_pay, scope, closed


@finance_bp.route("/journal")
@module_required(MODULE)
def journal():
    """The automatic ledger (F2): chart-of-accounts balances + recent entries.
    Read-only — entries are generated by operational events, not typed here."""
    from app.models import Account, JournalEntry
    from app.utils.accounting import ensure_seeded

    ensure_seeded()
    accounts = (Account.query.filter_by(is_active=True)
                .order_by(Account.code).all())
    entries = (JournalEntry.query
               .order_by(JournalEntry.entry_date.desc(), JournalEntry.id.desc())
               .limit(100).all())
    totals = {
        "debit": round(sum(e.total_debit for e in entries), 2),
        "credit": round(sum(e.total_credit for e in entries), 2),
    }
    from app.utils import ledger_gaps

    return render_template("finance/journal.html", accounts=accounts,
                           entries=entries, totals=totals,
                           # What should be in the ledger and is not — a
                           # posting that failed after the bill was saved.
                           gaps=ledger_gaps.missing(),
                           # And the other way: entries whose expense was
                           # deleted before deleting took the entry with it.
                           left_behind=ledger_gaps.left_behind(),
                           today=local_today().isoformat())


@finance_bp.route("/journal/left-behind", methods=["POST"])
@module_required(MODULE)
def journal_left_behind():
    """Take out the entries whose expense is gone (``ledger_gaps``).

    Admin-only, like every write to the ledger from this screen. A closed
    period keeps its entries; the screen says how many and why."""
    from flask import abort

    from app.utils import ledger_gaps

    if not current_user.is_admin:
        abort(403)
    removed, kept = ledger_gaps.clear_left_behind()
    ActivityLog.record("ledger.left_behind", user_id=current_user.id,
                       detail=f"removed={removed} kept={kept}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("ledger_gaps.left_done", removed=removed), "success")
    if kept:
        flash(t("ledger_gaps.left_kept", kept=kept), "warning")
    return redirect(url_for("finance.journal"))


@finance_bp.route("/journal/repair", methods=["POST"])
@module_required(MODULE)
def journal_repair():
    """Post everything the ledger is missing (``app.utils.ledger_gaps``).

    Admin-only, like the manual entry: it writes to the ledger. Safe to press
    twice — an entry that exists is refreshed or left alone, never doubled.
    """
    from flask import abort

    from app.utils import ledger_gaps

    if not current_user.is_admin:
        abort(403)
    posted, left = ledger_gaps.repair(user_id=current_user.id)
    ActivityLog.record("ledger.repair", user_id=current_user.id,
                       detail=f"posted={posted} left={left}",
                       ip_address=client_ip())
    db.session.commit()
    if left:
        flash(t("ledger_gaps.partly", posted=posted, left=left), "warning")
    else:
        flash(t("ledger_gaps.done", posted=posted), "success")
    return redirect(url_for("finance.journal"))


@finance_bp.route("/journal/changes")
@module_required(MODULE)
def journal_changes():
    """«تعديلات قبل القفل» — every change made to the books while their month
    was still open (``utils/open_month_trail``, MONEY_SAFETY_PLAN.md ف-٧): who,
    when, the document, from how much to how much. Read before closing the
    month; where the clinic chose it, also as the full book and as a file."""
    from flask import Response

    from app.utils import open_month_trail as trail

    d_from, d_to = trail.default_range()
    try:
        d_from = date.fromisoformat(request.args.get("from") or "") or d_from
    except ValueError:
        pass
    try:
        d_to = date.fromisoformat(request.args.get("to") or "") or d_to
    except ValueError:
        pass
    if d_from > d_to:
        d_from, d_to = d_to, d_from
    everything = request.args.get("all") == "1"
    rows, folded = trail.changes(d_from, d_to, everything=everything)
    full = trail.full_book_on()
    view = "book" if (full and request.args.get("view") == "book") else "list"
    if full and request.args.get("format") == "csv":
        return Response(trail.csv_text(rows, getattr(g, "lang", "ar")),
                        mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition":
                                 f"attachment; filename=journal-changes-{d_from}-{d_to}.csv"})
    return render_template("finance/journal_changes.html", rows=rows, folded=folded,
                           everything=everything, d_from=d_from, d_to=d_to,
                           full=full, view=view,
                           book=trail.book(rows) if view == "book" else [])


@finance_bp.route("/journal/new", methods=["POST"])
@module_required(MODULE)
def journal_entry_new():
    """Post a manual, balanced journal entry (adjustments, opening balances,
    depreciation…). Admin-only — this is the one place a human writes to the
    ledger, so it validates that debits equal credits before posting."""
    from flask import abort

    from app.models import Account
    from app.utils.accounting import ensure_seeded, post_entry

    if not current_user.is_admin:
        abort(403)
    ensure_seeded()

    memo = (request.form.get("memo") or "").strip()
    raw_date = (request.form.get("entry_date") or "").strip()
    try:
        entry_date = datetime.strptime(raw_date, "%Y-%m-%d").date() if raw_date else local_today()
    except ValueError:
        entry_date = local_today()
    if _period_blocked(entry_date):
        return redirect(url_for("finance.journal"))

    # Parallel arrays: account code, debit, credit per row.
    codes = request.form.getlist("line_account")
    debits = request.form.getlist("line_debit")
    credits = request.form.getlist("line_credit")
    lines = []
    total_d = total_c = 0.0
    for i, code in enumerate(codes):
        code = (code or "").strip()
        if not code:
            continue
        try:
            d = float(debits[i] or 0) if i < len(debits) else 0.0
            c = float(credits[i] or 0) if i < len(credits) else 0.0
        except ValueError:
            d = c = 0.0
        if d <= 0 and c <= 0:
            continue
        lines.append((code, round(d, 2), round(c, 2), memo))
        total_d += d
        total_c += c

    if len(lines) < 2:
        flash(t("manual_je.need_lines"), "danger")
        return redirect(url_for("finance.journal"))
    if abs(round(total_d - total_c, 2)) > 0.01:
        flash(t("manual_je.unbalanced"), "danger")
        return redirect(url_for("finance.journal"))

    try:
        entry = post_entry("manual", None, memo or t("manual_je.default_memo"),
                           lines, entry_date=entry_date, user_id=current_user.id)
    except ValueError:
        flash(t("manual_je.unbalanced"), "danger")
        return redirect(url_for("finance.journal"))
    if entry is None:
        flash(t("manual_je.failed"), "danger")
        return redirect(url_for("finance.journal"))

    ActivityLog.record("journal.manual", user_id=current_user.id,
                       entity="journal_entry", detail=entry.entry_number,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("manual_je.posted").replace("{n}", entry.entry_number), "success")
    return redirect(url_for("finance.journal"))


def _post_journal_safe(kind, obj):
    """Automatic journal posting (F2). In ``utils/billing`` because the wards
    post too, and a stay billed on the ward reached the revenue report and
    never reached the ledger."""
    billing.post_to_ledger(kind, obj, user_id=current_user.id)


def _doctors():
    """Every doctor a per-service commission can be set for, active or not.

    Inactive ones stay in: a rate that vanished when somebody was deactivated
    would silently stop being the rate their historical invoices were priced
    at. Same "who is a doctor" rule as everywhere else — role-typed *or*
    flagged as a practitioner — otherwise the commission screen would offer a
    different set of people from the one collecting the money.
    """
    return (User.query
            .filter(db.or_(User.role == "doctor",
                           User.is_practitioner.is_(True)))
            .order_by(User.full_name).all())


def _clean_commission():
    """Read & sanitise commission type/value from the request form."""
    ctype = (request.form.get("commission_type") or "none").strip()
    if ctype not in COMMISSION_TYPES:
        ctype = "none"
    cval = request.form.get("commission_value", type=float) or 0
    return ctype, cval


# Service Engine workflow flags read off the edit/add form.
_SERVICE_FLAGS = [
    "needs_doctor", "needs_device", "needs_report", "needs_consumables",
    "needs_booking", "needs_approval", "can_standalone", "can_add_during_visit",
]


def _apply_visit_type_charge(svc):
    """Assign (or clear) the visit type this service is the base charge for.

    Only when the form actually carries the field, so the smaller edit forms
    elsewhere cannot clear it by not mentioning it — the way the workflow flags
    are guarded above, and for the same reason.
    """
    if "visit_type" not in request.form:
        return
    from app.utils.pricing import set_visit_type_service
    from app.utils.visit_types import valid_key

    key = (request.form.get("visit_type") or "").strip()
    if key and valid_key(key):
        set_visit_type_service(key, svc)
    elif not key and svc.visit_type:
        set_visit_type_service(svc.visit_type, None)


def _apply_service_engine_fields(svc):
    """Read the Service Engine fields (type / cost / duration / flags) off the
    form onto ``svc``. Flags are only applied when the form marks itself as
    Service-Engine-aware (``se=1``) so the simple edit popover doesn't wipe them."""
    from app.utils.service_types import valid_key
    stype = (request.form.get("service_type") or "").strip()
    if valid_key(stype):
        svc.service_type = stype
    # Empty is a choice here — «تلقائي» — and it means "let the program work
    # it out from the category", not "no section". A blank stored as a blank
    # is exactly right: `Service.section_key` reads it that way.
    if request.form.get("se") == "1":
        section = (request.form.get("invoice_section") or "").strip()
        from app.utils.invoice_sections import all_sections
        known = {r.key for r in all_sections()}
        svc.invoice_section = section if section in known else None
        # What the family is told to do at home after this procedure, and
        # when it would usually be seen again. Blank stays blank on both: a
        # service with no instructions sends nothing rather than an empty
        # message, and no follow-up days means this procedure does not
        # routinely need one.
        svc.post_op_instructions = (
            (request.form.get("post_op_instructions") or "").strip() or None)
        # The drug and supplies used to give it: in the price, or beside it
        # on the bill. Blank is «not said yet», charged separately.
        from app.utils.emergency_orders import SUPPLIES_MODES

        mode = (request.form.get("supplies_mode") or "").strip()
        svc.supplies_mode = mode if mode in SUPPLIES_MODES else None
        raw_days = (request.form.get("followup_days") or "").strip()
        try:
            svc.followup_days = int(raw_days) if raw_days else None
        except (TypeError, ValueError):
            svc.followup_days = None
    svc.cost = request.form.get("cost", type=float)
    # Only when the form carried the box: a screen that edits the price
    # alone must not send the service back to "worked out" by leaving it off.
    if "cost_centre_id" in request.form:
        svc.cost_centre_id = _cost_centre_arg(
            request.form.get("cost_centre_id", type=int))
    svc.duration_minutes = request.form.get("duration_minutes", type=int)
    svc.device_id = request.form.get("device_id", type=int) or None
    if request.form.get("se") == "1":
        for flag in _SERVICE_FLAGS:
            setattr(svc, flag, bool(request.form.get(flag)))


@finance_bp.route("/")
@module_required(MODULE)
def index():
    from app.utils import invoice_signoff as _review

    services = Service.query.order_by(Service.sort_order, Service.name).all()
    # ``None`` when this clinic asks for no audit, and the card is left off
    # entirely — a way in to a queue that can never hold anything is the
    # «screen with no way in» problem turned inside out.
    waiting = len(_review.waiting()) if _review.policy() else None
    return render_template("finance/index.html", services=services,
                           review_waiting=waiting)


def _service_matches(svc, needle, lang):
    """Does this service answer the typed text? Name in either language, and
    the code — which is what somebody reads off a price list."""
    if not needle:
        return True
    haystack = " ".join(filter(None, [
        svc.name, svc.name_en, svc.code, svc.display_name(lang)])).lower()
    return all(word in haystack for word in needle.lower().split())


@finance_bp.route("/services")
@module_required(MODULE)
def services():
    # Self-heal: a clinic must never see an empty services screen — seed the
    # canonical coded set (and the visit-type map) if the table is empty.
    from app.utils.services import seed_services
    if seed_services():
        db.session.commit()
        flash(t("services.auto_seeded"), "info")
    from app.models import ETA_ITEM_TYPES, MedicalDevice, StoreItem
    from app.models import CARE_BASES, CareCharge, PatientPackage
    from app.utils import case_types as ctypes
    from app.utils import packages as pkgs
    from app.utils import service_types as st
    from app.utils import invoice_sections as isec
    from app.utils.visit_types import label as vt_label
    st.ensure_seeded()
    # And the bill sections, for the same reason and in the same breath. Left
    # out at first, and CI caught it as 33 screens failing to render: the
    # unseeded fallback hands back rows with no id, and the move buttons
    # cannot build a URL from one. Seeding here is what makes the fallback
    # the thing it was meant to be — a cushion for a half-finished upgrade,
    # not the state the screen normally draws from.
    isec.ensure_seeded()

    every = Service.query.order_by(Service.sort_order, Service.name).all()
    lang = getattr(g, "lang", "ar")
    q = (request.args.get("q") or "").strip()
    f_type = (request.args.get("type") or "").strip()
    f_cat = (request.args.get("cat") or "").strip()
    f_status = (request.args.get("status") or "").strip()

    rows = [s for s in every if _service_matches(s, q, lang)]
    if f_type:
        rows = [s for s in rows if s.kind == f_type]
    if f_cat:
        rows = [s for s in rows if s.category == f_cat]
    if f_status == "active":
        rows = [s for s in rows if s.is_active]
    elif f_status == "inactive":
        rows = [s for s in rows if not s.is_active]

    # Grouped by type, because a flat list of eighty services is the complaint.
    order = {row.key: i for i, row in enumerate(st.all_types())}
    groups = {}
    for s in rows:
        groups.setdefault(s.kind, []).append(s)
    grouped = [(key, st.label(key, lang), st.icon(key), items)
               for key, items in sorted(groups.items(),
                                        key=lambda kv: order.get(kv[0], 999))]

    devices = (MedicalDevice.query.filter_by(is_active=True)
               .order_by(MedicalDevice.name).all())
    store_items = (StoreItem.query.filter_by(is_active=True)
                   .order_by(StoreItem.name).all())
    cost_centres.ensure_all()
    db.session.commit()
    return render_template(
        "finance/services.html", services=every, rows=rows, grouped=grouped,
        centres=cost_centres.listing(),
        q=q, f_type=f_type, f_cat=f_cat, f_status=f_status,
        categories=SERVICE_CATEGORIES, commission_types=COMMISSION_TYPES,
        item_types=ETA_ITEM_TYPES, devices=devices,
        type_rows=st.all_types(), type_choices=st.active_types(),
        type_usage=st.usage_counts(), type_label=st.label, type_icon=st.icon,
        type_choices_for=st.choices_for,
        # The bill sections, and how many services somebody **chose** for
        # each. Deliberately not counting the ones the program derives: a
        # count that included them would say a section is in use when
        # deleting it costs nothing.
        section_rows=isec.all_sections(),
        section_choices=isec.active_sections(),
        section_usage={
            key: n for key, n in
            db.session.query(Service.invoice_section, db.func.count(Service.id))
            .filter(Service.invoice_section.isnot(None))
            .group_by(Service.invoice_section).all()},
        store_items=store_items, doctors=_doctors(),
        # The packages, and how many families are on each — a count that
        # decides whether deleting one is allowed at all.
        package_rows=pkgs.catalogue(active_only=False),
        # The kinds of case this clinic prices differently, and the
        # exceptions already set — so the per-doctor editor can draw a row
        # per kind instead of only the one ordinary rate.
        case_kinds=ctypes.active_types(),
        # How this hospital charges nursing and medical care — its own rule,
        # in its own shape, and nothing at all where it defined none.
        care_rows=CareCharge.query.order_by(CareCharge.sort_order,
                                            CareCharge.id).all(),
        care_bases=CARE_BASES,
        care_usage={cid: n for cid, n in
                    db.session.query(InvoiceItem.care_charge_id,
                                     db.func.count(InvoiceItem.id))
                    .filter(InvoiceItem.care_charge_id.isnot(None))
                    .group_by(InvoiceItem.care_charge_id).all()},
        case_rates_for=_case_rate_map(),
        package_usage={
            pid: n for pid, n in
            db.session.query(PatientPackage.package_id,
                             db.func.count(PatientPackage.id))
            .filter(PatientPackage.package_id.isnot(None))
            .group_by(PatientPackage.package_id).all()},
        appt_types=list(APPOINTMENT_TYPES),
        visit_type_label=lambda key: vt_label(key, lang),
    )


def _case_rate_map():
    """Every case-type exception, keyed ``(service, doctor, kind)``.

    Loaded once for the whole screen rather than queried per row: the
    services screen draws every doctor against every kind inside every
    service, and a query in that loop is thousands of them.
    """
    from app.models import DoctorCaseRate

    return {(r.service_id, r.doctor_id, r.case_type): r
            for r in DoctorCaseRate.query.all()}


# ---------------------------------------------------------------- types ----
def _section_redirect():
    """Back to the screen with the filters the user was looking at."""
    return _type_redirect()


def _type_redirect():
    """Back to the screen with the filters the user was looking at."""
    return redirect(url_for(
        "finance.services", q=request.form.get("q") or None,
        type=request.form.get("type") or None,
        cat=request.form.get("cat") or None,
        status=request.form.get("status") or None))


@finance_bp.route("/services/sections/new", methods=["POST"])
@module_required(MODULE)
def invoice_section_new():
    """Add a bill section.

    Open where the accounting category is shut, and the difference is that
    nothing here is read by name: the summary groups by whatever sections
    exist. A hospital typing «مستلزمات غرفة العمليات» gets a section that
    works the same minute.
    """
    from app.models import InvoiceSection
    from app.utils.invoice_sections import ensure_seeded, make_key
    from app.utils.ordering import append_order
    ensure_seeded()

    name = (request.form.get("name") or "").strip()
    if not name:
        flash(t("common.required") + ": " + t("services.invoice_section"), "danger")
        return _section_redirect()
    name_en = (request.form.get("name_en") or "").strip() or None
    db.session.add(InvoiceSection(
        key=make_key(name, name_en), name_ar=name, name_en=name_en,
        icon=(request.form.get("icon") or "").strip() or "bi-tag",
        sort_order=append_order(InvoiceSection), is_active=True,
        is_system=False))
    db.session.commit()
    flash(t("services.section_added"), "success")
    return _section_redirect()


@finance_bp.route("/services/sections/save", methods=["POST"])
@module_required(MODULE)
def invoice_sections_save():
    """Rename / re-order / hide. Keys are never touched — a clinic renaming
    «الإقامة» must not detach every night already billed under it."""
    from app.models import InvoiceSection
    from app.utils.ordering import ordered, renumber

    for row in InvoiceSection.query.all():
        row.name_ar = (request.form.get(f"sname_{row.id}") or "").strip() or None
        row.name_en = (request.form.get(f"sname_en_{row.id}") or "").strip() or None
        row.icon = (request.form.get(f"sicon_{row.id}") or "").strip() or row.icon
        row.is_active = bool(request.form.get(f"sactive_{row.id}"))
    renumber(ordered(InvoiceSection))
    db.session.commit()
    flash(t("services.section_saved"), "success")
    return _section_redirect()


@finance_bp.route("/services/sections/<int:section_id>/delete", methods=["POST"])
@module_required(MODULE)
def invoice_section_delete(section_id):
    from app.models import InvoiceSection

    row = db.get_or_404(InvoiceSection, section_id)
    if row.is_system:
        flash(t("services.section_system"), "warning")
        return _section_redirect()
    used = Service.query.filter_by(invoice_section=row.key).count()
    if used:
        # Reassigning silently would move money onto a summary row nobody
        # chose, and the person deleting is the one who knows where it goes.
        flash(t("services.section_in_use").replace("{n}", str(used)), "danger")
        return _section_redirect()
    db.session.delete(row)
    db.session.commit()
    flash(t("services.section_deleted"), "info")
    return _section_redirect()


@finance_bp.route("/services/care/new", methods=["POST"])
@module_required(MODULE)
def care_charge_new():
    """Define how this hospital charges nursing and medical care.

    A rule, never a number the program picked: *«فى ناس بتحسبها كده وفى ناس
    بتحسبها كده»*. Choosing one shape and shipping it would be this program
    settling a commercial policy that differs from hospital to hospital.
    """
    from app.models import CARE_BASES, CareCharge
    from app.utils.ordering import append_order

    try:
        service_id = int(request.form.get("service_id") or 0)
    except (TypeError, ValueError):
        service_id = 0
    service = db.session.get(Service, service_id) if service_id else None
    if service is None:
        # The price list is where a clinic says what things are, and a care
        # charge is not an exception to that.
        flash(t("common.required") + ": " + t("care.service"), "danger")
        return _care_redirect()

    basis = (request.form.get("basis") or "").strip()
    if basis not in CARE_BASES:
        basis = "per_day"
    try:
        amount = float(request.form.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    if amount <= 0:
        flash(t("care.need_amount"), "danger")
        return _care_redirect()

    db.session.add(CareCharge(
        name_ar=(request.form.get("name") or "").strip() or None,
        name_en=(request.form.get("name_en") or "").strip() or None,
        service_id=service.id, basis=basis, amount=round(amount, 2),
        sections=_care_sections(),
        invoice_kind=_care_kind(),
        is_active=True, sort_order=append_order(CareCharge)))
    db.session.commit()
    flash(t("care.added"), "success")
    return _care_redirect()


def _care_sections():
    """Which bill sections a percentage is levied on, as stored.

    Empty means **everything chargeable** — a real policy, not an unset
    field: a hospital that takes its fee on the whole bill says so by naming
    no exclusions. Checked against the catalogue, because a section nothing
    recognises would silently exclude everything.
    """
    from app.utils.invoice_sections import all_sections

    known = {row.key for row in all_sections()}
    picked = [k for k in request.form.getlist("sections") if k in known]
    return ",".join(picked) or None


def _care_kind():
    from app.models import INVOICE_KINDS

    kind = (request.form.get("invoice_kind") or "").strip()
    return kind if kind in INVOICE_KINDS else None


@finance_bp.route("/services/care/save", methods=["POST"])
@module_required(MODULE)
def care_charges_save():
    """Rename, reprice, retire.

    The **basis** is not editable here on purpose: a rule that changes from a
    daily rate to a percentage is a different rule, and the bills already
    carrying its lines would silently mean something else. A different shape
    is a new rule and the old one switched off.
    """
    from app.models import CareCharge

    for row in CareCharge.query.all():
        row.name_ar = (request.form.get(f"cname_{row.id}") or "").strip() or None
        row.name_en = (request.form.get(f"cname_en_{row.id}") or "").strip() or None
        try:
            row.amount = round(float(request.form.get(f"camount_{row.id}") or 0), 2)
        except (TypeError, ValueError):
            pass
        row.is_active = bool(request.form.get(f"cactive_{row.id}"))
    db.session.commit()
    flash(t("care.saved"), "success")
    return _care_redirect()


@finance_bp.route("/services/care/<int:charge_id>/delete", methods=["POST"])
@module_required(MODULE)
def care_charge_delete(charge_id):
    """Remove a rule nothing has billed under.

    One that has reached a bill is switched off instead: its lines point at
    it, and deleting it would leave charges on somebody's account that nothing
    explains.
    """
    from app.models import CareCharge

    row = db.get_or_404(CareCharge, charge_id)
    used = InvoiceItem.query.filter_by(care_charge_id=row.id).count()
    if used:
        row.is_active = False
        db.session.commit()
        flash(t("care.billed_deactivated").replace("{n}", str(used)), "warning")
        return _care_redirect()
    db.session.delete(row)
    db.session.commit()
    flash(t("care.deleted"), "info")
    return _care_redirect()


def _care_redirect():
    return redirect(url_for("finance.services") + "#care")


@finance_bp.route("/services/packages/new", methods=["POST"])
@module_required(MODULE)
def package_new():
    """Define an offer: *N sessions of this service, for this price.*

    A package is a second way to sell a service the clinic already has, never
    a second service — so nothing about the per-session price, its commission
    or the screens that sell it changes by defining one. A clinic that never
    types one here never sees a package anywhere.
    """
    from app.models import ServicePackage
    from app.utils.ordering import append_order

    try:
        service_id = int(request.form.get("service_id") or 0)
    except (TypeError, ValueError):
        service_id = 0
    service = db.session.get(Service, service_id) if service_id else None
    if service is None:
        flash(t("common.required") + ": " + t("packages.service"), "danger")
        return _package_redirect()
    try:
        sessions = int(request.form.get("sessions") or 0)
    except (TypeError, ValueError):
        sessions = 0
    # A package of one session is the per-session price wearing a hat, and a
    # package of none is nothing at all. Both are somebody mis-typing.
    if sessions < 2:
        flash(t("packages.need_sessions"), "danger")
        return _package_redirect()
    try:
        price = float(request.form.get("price") or 0)
    except (TypeError, ValueError):
        price = 0
    if price <= 0:
        flash(t("common.required") + ": " + t("services.price"), "danger")
        return _package_redirect()
    valid_days = (request.form.get("valid_days") or "").strip()
    try:
        # Blank is "no window" and stays NULL. Zero would read as "expires the
        # day it is sold" — a real thing to say, and not what blank means.
        valid = int(valid_days) if valid_days else None
    except (TypeError, ValueError):
        valid = None
    db.session.add(ServicePackage(
        service_id=service.id,
        name_ar=(request.form.get("name") or "").strip() or None,
        name_en=(request.form.get("name_en") or "").strip() or None,
        sessions=sessions, price=round(price, 2), valid_days=valid,
        is_active=True, sort_order=append_order(ServicePackage)))
    db.session.commit()
    flash(t("packages.added"), "success")
    return _package_redirect()


@finance_bp.route("/services/packages/save", methods=["POST"])
@module_required(MODULE)
def packages_save():
    """Rename / reprice / retire.

    The count and the price are the offer's, not a sold balance's: every
    package a family already bought copied both at the sale, so repricing
    here never rewrites what somebody already paid for.
    """
    from app.models import ServicePackage

    for row in ServicePackage.query.all():
        row.name_ar = (request.form.get(f"pname_{row.id}") or "").strip() or None
        row.name_en = (request.form.get(f"pname_en_{row.id}") or "").strip() or None
        try:
            row.price = round(float(request.form.get(f"pprice_{row.id}") or 0), 2)
        except (TypeError, ValueError):
            pass
        raw = (request.form.get(f"pdays_{row.id}") or "").strip()
        try:
            row.valid_days = int(raw) if raw else None
        except (TypeError, ValueError):
            pass
        row.is_active = bool(request.form.get(f"pactive_{row.id}"))
    db.session.commit()
    flash(t("packages.saved"), "success")
    return _package_redirect()


@finance_bp.route("/services/packages/<int:package_id>/delete", methods=["POST"])
@module_required(MODULE)
def package_delete(package_id):
    """Remove an offer nobody has bought.

    One that has been sold is switched off instead: the balances point at it,
    and deleting it would leave a family's course with no offer behind it —
    the sale is what they paid for, and it has to stay readable.
    """
    from app.models import PatientPackage, ServicePackage

    row = db.get_or_404(ServicePackage, package_id)
    sold = PatientPackage.query.filter_by(package_id=row.id).count()
    if sold:
        row.is_active = False
        db.session.commit()
        flash(t("packages.sold_deactivated").replace("{n}", str(sold)), "warning")
        return _package_redirect()
    db.session.delete(row)
    db.session.commit()
    flash(t("packages.deleted"), "info")
    return _package_redirect()


def _package_redirect():
    return redirect(url_for("finance.services") + "#packages")


@finance_bp.route("/services/types/new", methods=["POST"])
@module_required(MODULE)
def service_type_new():
    """Add a service type — the thing the screen had no room for."""
    from app.models import ServiceType
    from app.utils.service_types import ensure_seeded, make_key
    ensure_seeded()

    name = (request.form.get("name") or "").strip()
    if not name:
        flash(t("common.required") + ": " + t("services.type_name"), "danger")
        return _type_redirect()
    name_en = (request.form.get("name_en") or "").strip() or None
    key = make_key(name, name_en)
    from app.utils.ordering import append_order
    db.session.add(ServiceType(
        key=key, name_ar=name, name_en=name_en,
        icon=(request.form.get("icon") or "").strip() or "bi-tag",
        sort_order=append_order(ServiceType), is_active=True, is_system=False))
    db.session.commit()
    flash(t("services.type_added"), "success")
    return _type_redirect()


@finance_bp.route("/services/types/save", methods=["POST"])
@module_required(MODULE)
def service_types_save():
    """Rename / re-order / hide the existing types. Keys are never touched —
    ``vaccination`` is read by the ledger to split vaccination revenue."""
    from app.models import ServiceType
    for row in ServiceType.query.all():
        name = (request.form.get(f"name_{row.id}") or "").strip()
        row.name_ar = name or None
        row.name_en = (request.form.get(f"name_en_{row.id}") or "").strip() or None
        row.icon = (request.form.get(f"icon_{row.id}") or "").strip() or row.icon
        row.is_active = bool(request.form.get(f"active_{row.id}"))
    # Same as the client categories: the order is moved with buttons, not typed.
    from app.utils.ordering import ordered, renumber
    renumber(ordered(ServiceType))
    db.session.commit()
    flash(t("services.types_saved"), "success")
    return _type_redirect()


@finance_bp.route("/services/types/<int:type_id>/delete", methods=["POST"])
@module_required(MODULE)
def service_type_delete(type_id):
    from app.models import ServiceType
    row = db.get_or_404(ServiceType, type_id)
    if row.is_system:
        flash(t("services.type_system"), "warning")
        return _type_redirect()
    used = Service.query.filter_by(service_type=row.key).count()
    if used:
        # Reassigning silently would move services somewhere nobody chose, and
        # the person deleting is the one who knows where they belong.
        flash(t("services.type_in_use").replace("{n}", str(used)), "danger")
        return _type_redirect()
    db.session.delete(row)
    db.session.commit()
    flash(t("services.type_deleted"), "info")
    return _type_redirect()


@finance_bp.route("/services/new", methods=["POST"])
@module_required(MODULE)
def service_new():
    name = (request.form.get("name") or "").strip()
    if not name:
        flash(t("common.required") + ": " + t("services.name"), "danger")
        return redirect(url_for("finance.services"))
    # What the licence pays for. The refusal is on adding one more, never on
    # the catalogue the clinic already has — a price list that shrank because
    # of a billing question would be a clinic that cannot charge for work it
    # does.
    from app.utils.licensing import room_for_another
    if not room_for_another("services", Service.query.count()):
        flash(t("licence.no_room_services"), "warning")
        return redirect(url_for("finance.services"))
    ctype, cval = _clean_commission()
    category = (request.form.get("category") or "other").strip()
    svc = Service(
        name=name,
        name_en=(request.form.get("name_en") or "").strip() or None,
        # Every service carries a code; auto-generate when none is given.
        code=(request.form.get("code") or "").strip() or next_service_code(),
        eta_item_type=("GS1" if request.form.get("eta_item_type") == "GS1" else "EGS"),
        category=category if category in SERVICE_CATEGORIES else "other",
        price=request.form.get("price", type=float) or 0,
        max_discount=request.form.get("max_discount", type=float),
        commission_type=ctype, commission_value=cval,
        is_bundle=bool(request.form.get("is_bundle")),
        notes=(request.form.get("notes") or "").strip() or None,
    )
    _apply_service_engine_fields(svc)
    db.session.add(svc)
    db.session.flush()
    _apply_visit_type_charge(svc)
    ActivityLog.record("service.add", user_id=current_user.id, entity="service",
                       detail=name, ip_address=client_ip())
    db.session.commit()
    flash(t("services.added"), "success")
    return redirect(url_for("finance.services"))


@finance_bp.route("/services/<int:service_id>/edit", methods=["POST"])
@module_required(MODULE)
def service_edit(service_id):
    svc = db.get_or_404(Service, service_id)
    svc.name = (request.form.get("name") or svc.name).strip()
    svc.name_en = (request.form.get("name_en") or "").strip() or None
    svc.code = (request.form.get("code") or "").strip() or svc.code or next_service_code()
    svc.eta_item_type = "GS1" if request.form.get("eta_item_type") == "GS1" else "EGS"
    category = (request.form.get("category") or svc.category).strip()
    svc.category = category if category in SERVICE_CATEGORIES else svc.category
    svc.price = request.form.get("price", type=float) or 0
    svc.max_discount = request.form.get("max_discount", type=float)
    svc.commission_type, svc.commission_value = _clean_commission()
    svc.is_active = bool(request.form.get("is_active"))
    _apply_service_engine_fields(svc)
    _apply_visit_type_charge(svc)
    db.session.commit()
    flash(t("services.updated"), "success")
    return redirect(url_for("finance.services"))


@finance_bp.route("/services/<int:service_id>/delete", methods=["POST"])
@module_required(MODULE)
def service_delete(service_id):
    svc = db.get_or_404(Service, service_id)
    db.session.delete(svc)
    db.session.commit()
    flash(t("services.deleted"), "info")
    return redirect(url_for("finance.services"))


@finance_bp.route("/services/<int:service_id>/commissions", methods=["POST"])
@module_required(MODULE)
def service_commissions(service_id):
    """Set per-doctor commission overrides for a service."""
    svc = db.get_or_404(Service, service_id)
    existing = {oc.doctor_id: oc for oc in svc.doctor_commissions}
    for doc in _doctors():
        ctype = (request.form.get(f"type_{doc.id}") or "none").strip()
        if ctype not in COMMISSION_TYPES:
            ctype = "none"
        cval = request.form.get(f"value_{doc.id}", type=float) or 0
        # Blank price = no override (default); "0" = free for this doctor.
        raw_price = (request.form.get(f"price_{doc.id}") or "").strip()
        price = request.form.get(f"price_{doc.id}", type=float) if raw_price != "" else None

        oc = existing.get(doc.id)
        # A row is only worth keeping if it sets a commission or a price.
        if ctype == "none" and price is None:
            if oc:  # clearing both falls back to the service default
                db.session.delete(oc)
            continue
        if oc is None:
            oc = DoctorServiceCommission(doctor_id=doc.id, service_id=svc.id)
            db.session.add(oc)
        oc.commission_type, oc.commission_value = ctype, cval
        oc.price_override = price
    _save_case_rates(svc)
    db.session.commit()
    flash(t("services.commissions_saved"), "success")
    return redirect(url_for("finance.services"))


def _save_case_rates(svc):
    """The per-kind exceptions, saved beside the doctor's ordinary rate.

    Two separate emptinesses here, and they are the whole point:

    * a **blank price** means the doctor's ordinary price stands — it is not
      zero, which a hospital list genuinely uses to mean "free on this kind";
    * a **blank commission type** means their ordinary commission stands,
      while ``none`` means nothing is paid on this kind of case.

    A row that says neither is deleted rather than kept as a row full of
    nulls: an exception nobody made should not be findable as one.
    """
    from app.models import DoctorCaseRate
    from app.utils import case_types

    existing = {(r.doctor_id, r.case_type): r for r in
                DoctorCaseRate.query.filter_by(service_id=svc.id).all()}
    kinds = [row.key for row in case_types.active_types()]
    for doc in _doctors():
        for kind in kinds:
            field = f"{doc.id}_{kind}"
            raw_price = (request.form.get(f"cprice_{field}") or "").strip()
            price = (request.form.get(f"cprice_{field}", type=float)
                     if raw_price != "" else None)
            ctype = (request.form.get(f"ctype_{field}") or "").strip()
            if ctype not in COMMISSION_TYPES:
                ctype = ""
            cval = request.form.get(f"cvalue_{field}", type=float) or 0

            row = existing.get((doc.id, kind))
            if price is None and not ctype:
                if row is not None:
                    db.session.delete(row)
                continue
            if row is None:
                row = DoctorCaseRate(doctor_id=doc.id, service_id=svc.id,
                                     case_type=kind)
                db.session.add(row)
            row.price_override = price
            row.commission_type = ctype or None
            row.commission_value = cval if ctype else None


@finance_bp.route("/services/<int:service_id>/bundle", methods=["POST"])
@module_required(MODULE)
def service_bundle(service_id):
    """Replace a bundle's component services."""
    svc = db.get_or_404(Service, service_id)
    svc.is_bundle = True
    # Reset and rebuild components from the submitted checkboxes.
    svc.bundle_items.clear()
    db.session.flush()
    for cid in request.form.getlist("component_id", type=int):
        if cid != svc.id:
            db.session.add(ServiceBundleItem(bundle_id=svc.id, component_id=cid))
    db.session.commit()
    flash(t("services.bundle_saved"), "success")
    return redirect(url_for("finance.services"))


@finance_bp.route("/services/<int:service_id>/consumables", methods=["POST"])
@module_required(MODULE)
def service_consumables(service_id):
    """Set the store items a service consumes on delivery (auto-deducted)."""
    from app.models import ServiceConsumable, StoreItem
    svc = db.get_or_404(Service, service_id)
    svc.consumables.clear()
    db.session.flush()
    for item_id in request.form.getlist("item_id", type=int):
        qty = request.form.get(f"qty_{item_id}", type=int) or 1
        if item_id and db.session.get(StoreItem, item_id) is not None and qty > 0:
            db.session.add(ServiceConsumable(
                service_id=svc.id, store_item_id=item_id, quantity=qty))
    svc.needs_consumables = bool(svc.consumables) or bool(request.form.getlist("item_id"))
    db.session.commit()
    flash(t("services.consumables_saved"), "success")
    return redirect(url_for("finance.services"))


# =======================================================================
# Invoices & payments
# =======================================================================
def _doctors_active():
    """Who can be picked as the doctor on money screens.

    Reported as *"the doctor always shows a dash"* — an empty dropdown with
    only its placeholder in it. The cause: this asked for ``role == "doctor"``
    and nothing else, while the rest of the program has long counted a
    practitioner as somebody who *sees patients* — ``role == "doctor"`` **or**
    the ``is_practitioner`` flag, which is how a clinic marks an owner-admin
    who also runs a clinic day. In a clinic whose doctor is flagged that way
    rather than role-typed, the appointment board listed them and every finance
    screen showed a dash.

    One definition now, shared with the board — so the two cannot drift again
    and leave the money screens disagreeing about who the doctors are.
    """
    from app.utils.appointments import list_doctors

    return list_doctors()


def _add_item_from_form(invoice, prefix=""):
    """Build an InvoiceItem from form fields; returns it or None if empty."""
    service_id = request.form.get(f"{prefix}service_id", type=int)
    desc = (request.form.get(f"{prefix}description") or "").strip()
    price = request.form.get(f"{prefix}unit_price", type=float)
    service = db.session.get(Service, service_id) if service_id else None

    if service and not desc:
        desc = service.name
    if service and price is None:
        price = service.price
    if not desc or price is None:
        return None

    qty = request.form.get(f"{prefix}quantity", type=int) or 1
    disc_val = request.form.get(f"{prefix}discount_value", type=float) or 0
    disc_pct = bool(request.form.get(f"{prefix}discount_is_percent"))

    item = InvoiceItem(
        service_id=service.id if service else None,
        description=desc, unit_price=price, quantity=qty,
        discount_value=disc_val, discount_is_percent=disc_pct,
    )
    # Snapshot the doctor commission for this line's net amount.
    if service is not None:
        item.commission_amount = service.doctor_share(item.net, invoice.doctor)
    return item


def _deduct_service_consumables(item, invoice):
    """Post 'out' stock movements for the consumables a billed service burns
    (qty × line quantity). Returns the number of items deducted.

    All deductions of one invoice share one numbered issue document (ISS),
    opened lazily and cached on the invoice object."""
    from app.models import StockMovement
    from app.utils.store_docs import open_document
    service = item.service if item.service_id else None
    if service is None or not service.consumables:
        return 0
    line_qty = item.quantity or 1
    n = 0
    for cons in service.consumables:
        take = (cons.quantity or 1) * line_qty
        if take <= 0 or cons.store_item_id is None:
            continue
        doc = getattr(invoice, "_iss_doc", None)
        if doc is None:
            doc = open_document("issue", reference=invoice.invoice_number)
            invoice._iss_doc = doc
        from app.utils.costing import issue_unit_cost
        db.session.add(StockMovement(
            item_id=cons.store_item_id, kind="out", qty=-abs(take),
            reason=t("services.consumed_by", svc=service.display_name(getattr(g, "lang", "ar"))),
            # COGS follows the store's dispensing policy (FIFO/LIFO layers).
            unit_cost=(issue_unit_cost(cons.item) if cons.item else None),
            # Burned by this line, so their cost is this line's centre's.
            cost_centre_id=cost_centres.for_item(item),
            created_by=current_user.id, document_id=doc.id,
        ))
        n += 1
    return n


# ------------------------------------------ the bills accounts sign off ----
@finance_bp.route("/invoice-review")
@module_required(MODULE)
def invoice_signoff_queue():
    """What accounts still have to go through — «تدقيق وتصديق الفاتورة».

    Empty, and not offered at all, in a clinic that has asked for no review:
    a queue that is always empty is a menu item people stop seeing.
    """
    from app.utils import invoice_signoff as review

    return render_template("finance/invoice_signoff.html",
                           rows=review.waiting(), review=review,
                           policy=review.policy())


@finance_bp.route("/invoices/<int:invoice_id>/review", methods=["POST"])
@module_required(MODULE)
def invoice_signoff_decide(invoice_id):
    """Submit it, sign it off, or send it back with a sentence."""
    from app.utils import invoice_signoff as review

    invoice = db.get_or_404(Invoice, invoice_id)
    back = url_for("finance.invoice_view", invoice_id=invoice.id)
    action = (request.form.get("action") or "").strip()

    # **Signing off is accounts'; saying «the bill is complete» is anybody's.**
    # The ward coordinator submits it; only an admin signs it or sends it
    # back. Checked here as well as hidden on the screen — a guard from one
    # side is half a rule, and the missing half is the one somebody gets
    # through.
    if action in ("approve", "query") and not review.may_sign_off(current_user):
        flash(t("auth.no_permission"), "warning")
        return redirect(back)

    if action == "approve":
        done = review.approve(invoice, user=current_user)
        said = "invoice_signoff.approved"
    elif action == "query":
        done = review.query(invoice, request.form.get("note"),
                            user=current_user)
        said = "invoice_signoff.queried"
    else:
        done = review.submit(invoice, user=current_user)
        said = "invoice_signoff.submitted"

    if done is None:
        # Either the bill is not one anybody audits, or a query arrived with
        # no sentence on it — and «مرفوضة» on its own is not a finding the
        # ward can act on.
        flash(t("invoice_signoff.refused"), "warning")
        return redirect(back)
    ActivityLog.record("invoice.review." + (action or "submit"),
                       user_id=current_user.id, entity="invoice",
                       detail=invoice.invoice_number, ip_address=client_ip())
    db.session.commit()
    flash(t(said), "success")
    return redirect(back)


@finance_bp.route("/invoices")
@cashier_access
def invoices():
    """Every invoice, findable.

    It was a status filter and a page number — so finding one bill meant
    knowing roughly how long ago it was and paging back to it. An accountant
    reviewing a month, or reception looking up "the Sharif family, some time
    last week", had nothing to type into.
    """
    from sqlalchemy.orm import selectinload

    # ط-٢ (RECEIPT_PLAN.md): the barcode under the receipt is the invoice
    # number. A USB scanner types it into this box and presses Enter, so a
    # search that is exactly one invoice's number opens that invoice — the
    # family hands over the slip and the bill is on the screen. Anything
    # else (part of a number, a name, a phone) is the list, as it was.
    needle = (request.args.get("q") or "").strip()
    if needle and not request.args.get("page"):
        exact = (Invoice.query
                 .filter(db.func.upper(Invoice.invoice_number) == needle.upper())
                 .limit(2).all())
        if len(exact) == 1:
            return redirect(url_for("finance.invoice_view", invoice_id=exact[0].id))

    pagination = paginate(
        _filtered_invoices()
        .options(selectinload(Invoice.items), selectinload(Invoice.payments),
                 selectinload(Invoice.patient))
        .order_by(Invoice.id.desc()))
    rows = pagination.items
    return render_template(
        "finance/invoices.html", pagination=pagination, invoices=rows,
        status=(request.args.get("status") or "").strip(),
        doctors=_doctors_active(),
        f_from=request.args.get("from", ""), f_to=request.args.get("to", ""),
        f_q=(request.args.get("q") or "").strip(),
        f_doctor=request.args.get("doctor_id", type=int),
        f_kind=(request.args.get("kind") or "").strip(),
        invoice_kinds=INVOICE_KINDS,
        # What the filtered set adds up to. A list of money whose total you
        # have to add up yourself is a list you cannot check a handover with.
        sums={"billed": round(sum(i.total for i in rows), 2),
              "collected": round(sum(i.paid for i in rows), 2),
              "outstanding": round(sum(i.balance for i in rows), 2)})


def _line_state(item):
    """A one-line description of a charge, for comparing before with after."""
    disc = ""
    if (item.discount_value or 0) > 0:
        disc = f" −{item.discount_value}{'%' if item.discount_is_percent else ''}"
    return f"{item.description} × {item.quantity} @ {item.unit_price}{disc}"


def _log_invoice_change(invoice, what, detail):
    """Record who changed a bill, when, and to what.

    An invoice can be corrected while its period is open — that is deliberate,
    because the alternative is a clinic that cannot fix a typo without
    reopening the books. What makes it safe rather than merely convenient is
    that the correction is not silent: the accountant reviewing the month can
    see that this bill was 350 and is now 300, who did it and when, and go and
    ask. Without the record, "editable while open" is just an unlogged way to
    change money after the fact.

    The invoice number is in the detail as well as the id, because ids mean
    nothing on a printed audit list.
    """
    ActivityLog.record(f"invoice.{what}", user_id=current_user.id,
                       entity="invoice", entity_id=invoice.id,
                       detail=f"{invoice.invoice_number}: {detail}"[:400],
                       ip_address=client_ip())


def invoice_history(invoice_id):
    """Everything that has been done to this bill, newest first."""
    from app.models import ActivityLog as _Log

    return (_Log.query
            .filter(_Log.entity == "invoice", _Log.entity_id == invoice_id)
            .order_by(_Log.id.desc()).limit(50).all())


def _filtered_invoices():
    """The invoice query the screen's filters describe.

    One function, so the list and its export cannot drift into disagreeing
    about what "this month, unpaid, Dr Sara" means. An export with its own idea
    of the range is an export nobody can reconcile against the screen they were
    looking at when they pressed the button.
    """
    from app.utils.export import parse_date

    query = Invoice.query
    status = (request.args.get("status") or "").strip()
    if status in ("unpaid", "partial", "paid"):
        query = query.filter(Invoice.status == status)

    start = parse_date(request.args.get("from"))
    end = parse_date(request.args.get("to"))
    if start:
        query = query.filter(Invoice.invoice_date >= start)
    if end:
        query = query.filter(Invoice.invoice_date <= end)

    doctor_id = request.args.get("doctor_id", type=int)
    if doctor_id:
        query = query.filter(Invoice.doctor_id == doctor_id)

    # **Inpatient or outpatient**, which is the first cut anybody reviewing a
    # month makes: *«لازم نفرق بين الفواتير الداخلية والفواتير الخارجية»*.
    # Filtered on ``admission_id`` because that *is* the distinction — see
    # ``Invoice.kind``. No column was added to hold it, so this filter works
    # on every bill this clinic has already raised.
    kind = (request.args.get("kind") or "").strip()
    if kind == "inpatient":
        query = query.filter(Invoice.admission_id.isnot(None))
    elif kind == "outpatient":
        query = query.filter(Invoice.admission_id.is_(None))

    # One box for the three things somebody actually remembers: the invoice
    # number, the patient's name, or their file number.
    needle = (request.args.get("q") or "").strip()
    if needle:
        like = f"%{needle}%"
        # The child the way every patient search finds one
        # (`apply_patient_search`) — name, file, guardian, phone, birth date.
        from app.utils.patients import apply_patient_search

        matched = apply_patient_search(db.session.query(Patient.id), needle)
        query = query.filter(db.or_(Invoice.invoice_number.ilike(like),
                                    Invoice.patient_id.in_(matched)))
    return query


TAX_EXPORT_HEADERS = [
    "invoice_no", "date", "patient", "patient_no", "tax_id", "doctor",
    "gross", "discount", "net", "paid", "balance", "status", "issued_by",
]


def _tax_rows(invoices):
    """One row per invoice, shaped for the tax-invoice queue.

    Gross, discount and net are separate columns rather than one total: a tax
    filing wants the discount stated, and an export that has already subtracted
    it cannot be checked against the paper the family was given.
    """
    for inv in invoices:
        patient = inv.patient
        gross = round(sum(i.gross for i in inv.items), 2)
        net = round(inv.total, 2)
        yield {
            "invoice_no": inv.invoice_number,
            "date": inv.invoice_date.isoformat() if inv.invoice_date else "",
            "patient": patient.full_name if patient else "",
            "patient_no": patient.patient_number if patient else "",
            "tax_id": (getattr(patient, "national_id", "") or "") if patient else "",
            "doctor": inv.doctor.full_name if inv.doctor else "",
            "gross": gross,
            "discount": round(gross - net, 2),
            "net": net,
            "paid": round(inv.paid, 2),
            "balance": round(inv.balance, 2),
            "status": inv.status,
            "issued_by": inv.creator.full_name if inv.creator else "",
        }


@finance_bp.route("/invoices/export")
@module_required(MODULE)
def invoices_export():
    """Download the invoices *currently filtered on screen*.

    Built from the same query the list runs, so what the accountant hands over
    is what they just checked. An export with its own idea of the range is an
    export nobody can reconcile against the screen they were looking at.
    """
    import csv
    import io

    from flask import Response

    invoices = _filtered_invoices().order_by(Invoice.id).all()
    rows = list(_tax_rows(invoices))
    stamp = local_today().isoformat()

    if (request.args.get("fmt") or "csv").lower() == "xlsx":
        try:
            from openpyxl import Workbook
        except ImportError:
            pass
        else:
            wb = Workbook()
            ws = wb.active
            ws.title = "invoices"
            ws.append(TAX_EXPORT_HEADERS)
            for r in rows:
                ws.append([r.get(h, "") for h in TAX_EXPORT_HEADERS])
            buf = io.BytesIO()
            wb.save(buf)
            buf.seek(0)
            ActivityLog.record("invoice.export", user_id=current_user.id,
                               entity="invoice", detail=f"{len(rows)} xlsx",
                               ip_address=client_ip())
            db.session.commit()
            return Response(
                buf.read(),
                mimetype="application/vnd.openxmlformats-officedocument."
                         "spreadsheetml.sheet",
                headers={"Content-Disposition":
                         f"attachment; filename=tax_invoices_{stamp}.xlsx"})

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=TAX_EXPORT_HEADERS)
    writer.writeheader()
    writer.writerows(rows)
    # Who took the clinic's billing register out of the building, and when.
    ActivityLog.record("invoice.export", user_id=current_user.id,
                       entity="invoice", detail=f"{len(rows)} csv",
                       ip_address=client_ip())
    db.session.commit()
    # The BOM is what makes Excel open Arabic names as Arabic names.
    return Response(
        "﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition":
                 f"attachment; filename=tax_invoices_{stamp}.csv"})


def _cashier_date():
    raw = (request.values.get("date") or "").strip()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date() if raw else local_today()
    except ValueError:
        return local_today()


def _clinic_day(on_date):
    """``(start, end)`` in stored UTC for one of the clinic's own days.

    Said once because it was written out three times — the cashier screen, the
    drawer summary it prints, and the end-of-day report — and all three read a
    local date as though it were UTC. Three screens reading the same table and
    disagreeing with each other by one late shift is how a clinic stops
    trusting all three.
    """
    from app.utils.clock import to_utc

    return (to_utc(datetime.combine(on_date, datetime.min.time())),
            to_utc(datetime.combine(on_date, datetime.max.time())))


def _shift_number():
    """Serial audit number for a new shift: SHIFT-2026-000001 (per year)."""
    prefix = f"SHIFT-{datetime.utcnow().year}-"
    top = 0
    rows = (CashierShift.query
            .filter(CashierShift.shift_number.like(prefix + "%"))
            .with_entities(CashierShift.shift_number).all())
    for (num,) in rows:
        tail = num[len(prefix):]
        if tail.isdigit():
            top = max(top, int(tail))
    return f"{prefix}{top + 1:06d}"


def _current_shift_id():
    """The open shift this cashier's money should be booked into, if any."""
    shift = CashierShift.open_for(current_user.id) or CashierShift.any_open()
    return shift.id if shift else None


def _warn_stale_shifts(shifts):
    """Say a shift has been open since yesterday. Never close it.

    Closing it would write a ``counted_cash`` nobody counted — the program
    inventing the one number the whole exercise depends on.
    """
    for shift in shifts:
        hours = int((datetime.utcnow() - shift.opened_at).total_seconds() // 3600)
        flash(t("shifts.stale").replace("{n}", str(shift.shift_number or shift.id))
              .replace("{h}", str(hours)), "warning")


def _shift_label_presets():
    """Ready-made shift names (صباحي/مسائي/ليلي) plus any label already used —
    offered as a pick list on a free-text field, so a clinic that names its
    shifts differently just types its own."""
    presets = [t("shifts.preset_morning"), t("shifts.preset_evening"),
               t("shifts.preset_night")]
    used = [lbl for (lbl,) in db.session.query(CashierShift.label)
            .filter(CashierShift.label.isnot(None)).distinct().all() if lbl]
    out = []
    for lbl in presets + used:
        if lbl and lbl not in out:
            out.append(lbl)
    return out


def _shift_gate_blocked(methods=None):
    """Whether collecting must be refused right now.

    The policy ``require_shift_to_collect`` (default ON) says money going into
    the **drawer** belongs to an open shift. It applies to cash only: refusing
    an InstaPay payment because the cash drawer is shut is refusing money for
    no reason — that money never touches the drawer, and the shift's count
    would be identical either way.

    ``methods=None`` means "some cash may be involved", which is what the
    screens that guard before reading the form pass.
    """
    if Setting.get("require_shift_to_collect", "1") == "0":
        return False
    if methods is not None and not any(
            (m or "cash") == "cash" for m in methods):
        return False
    return _current_shift_id() is None


def _till_notice(methods):
    """Say where the money just went, when it did not go in the drawer.

    Not a refusal — a notice. The cashier needs to know the 500 landed in
    InstaPay rather than the drawer, and then get on with their day.
    """
    from app.models import CashAccount

    seen = []
    for method in methods:
        if (method or "cash") == "cash" or method in seen:
            continue
        seen.append(method)
        till = CashAccount.for_method(method)
        if till is not None:
            flash(t("tills.landed_in").replace(
                "{method}", t("payment_methods." + method)).replace(
                "{till}", till.display_name(getattr(g, "lang", "ar"))), "info")


def _period_blocked(on_date, flash_it=True):
    """Whether ``on_date`` falls inside a closed accounting period.

    A closed month is closed for money: the January report a clinic printed
    must still read the same in March. Callers bail out instead of writing.
    The store obeys the same rule through the same helper."""
    from app.utils.periods import period_blocked

    return period_blocked(on_date, flash_it)


def _till_choices():
    """Tills a collection may be sent to, for the picker beside the method.

    Only the ones money can *arrive* in: a bank account is where a transfer
    lands, and reception may need to put this particular cash in the emergency
    drawer instead of their own. Narrowed to the tills this user is allowed to
    work — a drawer they cannot be short on is not a drawer they may fill.
    """
    from app.models import CashAccount

    lang = getattr(g, "lang", "ar")
    return [{"id": a.id, "name": a.display_name(lang), "methods": a.methods,
             "kind": a.kind, "fee_percent": a.fee_percent or 0,
             "settles_into": a.settles_into_id}
            for a in CashAccount.usable_by(current_user)]


def _sees_all_tills():
    """Whether this user's tills screen shows the clinic's whole treasury.

    Finance is a reporting job: an accountant who could only see the drawer
    they happen to be assigned to could not reconcile anything, and the whole
    point of the screen is the total. Reception is not that job — they see the
    tills they work, which is also the shortest list they can act on.
    """
    return current_user.can_access("finance")


def _safe_next(raw):
    """A «back to» address from a form, kept only when it is a page of this
    program — a path, never another site (``//host`` or ``https://…``)."""
    from app.utils.safe_redirect import same_site_path

    return same_site_path(raw)


def _my_till_or_403(account_id):
    """A till this user is allowed to act on, or 403.

    Acting is counting it, moving money out of it, opening a shift on it. Note
    what this is *not*: it does not decide whether the user may do those things
    at all — the capabilities still do that. It only answers "which drawer".
    """
    from app.models import CashAccount

    account = db.get_or_404(CashAccount, account_id)
    if not account.may_be_used_by(current_user):
        abort(403, description=t("tills.not_your_till"))
    return account


def _out_of_till(requested_id, method):
    """The till money is paid out of: what was chosen, else the method's
    default. Supplier methods (bank/cheque) do not all map to a patient
    payment method, so an unmatched one falls back to the main drawer — which
    is where the ledger was already posting it."""
    from app.models import CashAccount

    till = _till_for({"bank": "transfer"}.get(method, method), requested_id)
    if till is not None:
        return till.id
    main = CashAccount.query.filter_by(code="1010").first()
    return main.id if main else None


def _str_at(values, index):
    """The nth value of a form list, or "" — «رقم العملية» is optional per
    line, and a short list must not hand one line's number to another."""
    try:
        return values[index] or ""
    except (IndexError, TypeError):
        return ""


def _family_last_method(patient):
    """How this family paid last time, among the real methods (ح-٣).

    The collect screen opened on «كاش» for everyone; a family that pays by
    InstaPay every visit had the cashier change it every visit — and on the
    day they forgot, the drawer was short by a payment that was never cash.
    Brothers and sisters count: it is the parents who pay.
    """
    ids = [patient.id]
    if patient.family_id:
        ids = [row.id for row in Patient.query.with_entities(Patient.id)
               .filter(Patient.family_id == patient.family_id).all()] or ids
    row = (db.session.query(Payment.method)
           .join(Invoice, Invoice.id == Payment.invoice_id)
           .filter(Invoice.patient_id.in_(ids), Payment.kind == "payment",
                   Payment.method.in_(PAYMENT_METHODS))
           .order_by(Payment.paid_at.desc(), Payment.id.desc()).first())
    return row[0] if row else "cash"


def _int_at(values, index):
    """The nth value of a form list as an int, or None — the till column is
    optional, so a short list must not shift every payment's till by one."""
    try:
        return int(values[index]) or None
    except (IndexError, TypeError, ValueError):
        return None


def _till_for(method, requested_id=None):
    """The till this payment lands in: what the cashier chose, else the
    method's default. Returns None when no till is configured at all, which
    the ledger falls back on rather than refusing the money."""
    from app.models import CashAccount

    if requested_id:
        chosen = db.session.get(CashAccount, requested_id)
        # A till this user may not work is treated as "not chosen", never as a
        # refusal: the patient is standing there and the money is real. It
        # lands in the method's configured default instead, which is where it
        # would have gone if nobody had touched the picker.
        if chosen is not None and chosen.is_active \
                and chosen.may_be_used_by(current_user):
            return chosen
    return CashAccount.for_method(method)


def _take_payment(invoice, amt_raw, method, remaining, shift_id, notes=None,
                  account_id=None, reference=None):
    """Record one collection line and work out the change.

    The cashier types what the patient actually handed over — a 200 note for a
    127.50 bill. Only the open balance is applied to the invoice (so it can
    never be overpaid); the surplus is **change to give back**, stored on the
    payment so the receipt and the audit can show "paid 200, change 72.50".

    Returns ``(payment_or_None, new_remaining, change)``.
    """
    from app.utils import money

    try:
        # Read to the piastre; a third decimal is refused upstream
        # (`_too_precise`), never rounded here behind the cashier's back.
        given = money.parse_amount(amt_raw)
    except money.MoneyError:
        return None, remaining, 0.0
    if given <= 0 or remaining <= 0:
        return None, remaining, 0.0
    applied = money.pounds(min(money.piastres(given), money.piastres(remaining)))
    change = money.pounds(money.piastres(given) - money.piastres(applied))
    method = method if method in PAYMENT_METHODS else "cash"
    till = _till_for(method, account_id)
    pay = Payment(
        amount=applied, method=method,
        tendered=given if change > 0 else None, notes=notes,
        reference=Payment.clean_reference(method, reference),
        received_by=current_user.id, shift_id=shift_id,
        account_id=till.id if till else None)
    invoice.payments.append(pay)
    return pay, money.pounds(money.piastres(remaining) - money.piastres(applied)), change


def _too_precise(amounts):
    """Whether any typed amount has more than two places after the point.

    Refused as a whole, before anything is taken: a split payment of three
    lines with one mistyped must not go in as two (MONEY_SAFETY_PLAN.md ف-٤ —
    «من غير تقريب بصمت»)."""
    from app.utils import money

    for raw in amounts:
        if (raw or "").strip() in ("", "0", "0.0"):
            continue
        try:
            money.parse_amount(raw)
        except money.MoneyError as exc:
            if str(exc) == "too_precise":
                return True
    return False


def _arrived_on_payment(appt):
    """Money taken at the desk for ``appt``: today's booking, still only
    booked, is marked arrived (``app/utils/arrival.py``). The appointment
    when it was, else ``None``."""
    from app.utils import arrival

    return arrival.on_payment(appt, current_user, ip_address=client_ip(),
                              lang=getattr(g, "lang", "ar"))


def _flash_change(change):
    """Tell the cashier, loudly, how much to hand back."""
    if change and change > 0:
        flash(t("cashier.change_flash").replace("{amount}", format_money(change)),
              "warning")


def booking_due(appt, lang="ar"):
    """What this booking would actually cost, before anybody bills it.

    Reused rather than re-derived: `_checkout_lines` is what the checkout
    itself charges, so a booking is "worth collecting" exactly when the
    checkout would ask for something. Working it out a second way here is how
    the till ends up disagreeing with the screen it sends people to.

    Zero is a real answer. A free follow-up, or a consultation a doctor does
    not charge for, has nothing to collect — and a till that lists it anyway
    is asking reception to open a checkout, look at a total of zero and back
    out, for every one of them. That is the sort of step that teaches people
    to ignore the list.
    """
    try:
        lines = _checkout_lines(appt, lang)
    except Exception:  # noqa: BLE001 - a pricing gap must not break the till
        return None
    # **No lines is not a price of zero.** The checkout produced nothing to
    # charge because nothing about this booking is priced — a visit type with
    # no service behind it, most often a clinic still setting itself up — and
    # that is the `None` this function already documents: *"the price could
    # not be worked out, which is a reason to show it rather than hide it"*.
    # It used to fall out of the sum as 0.0, so an unpriced booking was
    # silently treated as a free one and dropped off the chase list — which is
    # the same fault as billing a free visit, facing the other way.
    if not lines:
        return None
    return round(sum((line.get("unit_price") or 0) * (line.get("quantity") or 1)
                     for line in lines), 2)


#: Where `_asked_once` keeps the day's answers while the till adds them up.
_ASKED = "_till_asked_once"


def _asked(name, key, ask):
    """``ask()`` — unless the till has already asked it for the whole list.

    Outside `_asked_once` there is nothing kept, and every caller asks the
    database exactly as it always did: the checkout, a single booking, every
    screen that writes. Inside it, an answer fetched for the whole list is
    read from there, and anything else is asked once and kept.
    """
    answers = getattr(g, _ASKED, None)
    if answers is None:
        return ask()
    kept = answers.setdefault(name, {})
    if key not in kept:
        kept[key] = ask()
    return kept[key]


def _forget_asked(name):
    """Drop a kept answer this request has just made untrue."""
    answers = getattr(g, _ASKED, None)
    if answers is not None:
        answers.pop(name, None)


@contextmanager
def _asked_once(appts):
    """Ask each of the till's questions once for a whole day's bookings.

    Found by the load test: the till adds up what every unbilled booking would
    cost by building its checkout, and each checkout asked the database the
    same seven or eight things about one child — a hundred and twenty
    bookings, a thousand questions, a second on every visit to the screen.

    Nothing about *how* a booking is priced changes. The checkout still builds
    its lines through the same functions; they read the answer from here
    instead of asking, and the answers are the same queries with the whole
    list's ids in them. Only for the length of this block — nothing is written
    while the till adds up, and nothing kept outlives it.
    """
    if not appts:
        yield
        return
    setattr(g, _ASKED, _ask_for_the_list(appts))
    try:
        yield
    finally:
        g.pop(_ASKED, None)


def _ask_for_the_list(appts):
    """The answers `_asked_once` keeps — every child on the list present, so
    "nothing" is an answer and not a reason to ask again."""
    from app.models import VisitService
    from app.utils import packages as pkgs
    from app.utils.facility import module_enabled

    pids = sorted({a.patient_id for a in appts})
    aids = sorted({a.id for a in appts})

    def each(rows, key_of, keys):
        grouped = {k: [] for k in keys}
        for row in rows:
            grouped.setdefault(key_of(row), []).append(row)
        return grouped

    stays = billing.stay_invoices(pids)
    todays = {}
    for inv in (Invoice.query
                .filter(Invoice.patient_id.in_(pids),
                        Invoice.invoice_date == local_today())
                .order_by(Invoice.id.desc()).all()):
        todays.setdefault(inv.patient_id, inv)
    answers = {
        "todays_invoice": {pid: (stays[pid] if pid in stays
                                 else todays.get(pid)) for pid in pids},
        "uncharged_vaccines": {
            (pid, _DOSE_DAYS): doses for pid, doses in each(
                _priced_doses(PatientVaccine.query.filter(
                    PatientVaccine.patient_id.in_(pids),
                    *_uncharged_dose_filter(_DOSE_DAYS))),
                lambda d: d.patient_id, pids).items()},
        "visit_services": {aid: [vs for vs, _ in rows] for aid, rows in each(
            (db.session.query(VisitService, Visit.appointment_id)
             .join(Visit, VisitService.visit_id == Visit.id)
             .filter(Visit.appointment_id.in_(aids),
                     VisitService.invoice_id.is_(None))
             .order_by(VisitService.id).all()),
            lambda pair: pair[1], aids).items()},
        "packages": {**{pid: [] for pid in pids},
                     **pkgs.uncancelled_for(pids)},
    }
    if module_enabled("theatres"):
        from app.utils import theatres

        answers["operations"] = each(theatres.unbilled(patient_ids=pids),
                                     lambda op: op.patient_id, pids)
    if module_enabled("labs"):
        from app.utils import labs

        # The same question `_unbilled_tests` asks one child at a time —
        # and the same answer, or the list and the checkout would disagree.
        answers["tests"] = each(labs.unbilled(patient_ids=pids,
                                              outside_stays=True),
                                lambda row: row.patient_id, pids)
    if module_enabled("pharmacy"):
        from app.utils import pharmacy

        answers["dispensed"] = each(
            pharmacy.unbilled(patient_ids=pids),
            lambda line: line.prescription.patient_id, pids)
    return answers


def _unbilled_bookings(on_date):
    """Today's bookings that nobody has billed yet.

    The till listed unpaid *invoices* and clinical items given without one.
    A booking is neither until somebody makes it one, so a family who came in,
    was booked, and walked to the desk appeared nowhere on this screen —
    reported as "the collect button doesn't show after the booking". It was on
    the appointments board, which meant leaving the till, finding the row, and
    coming back.

    The payment state is `appointments._payment_status`, not a second reading
    of the same question here: the board already decides what "unpaid" means
    for a booking, and two answers to that would eventually disagree in front
    of a family.
    """
    from app.blueprints.appointments.routes import _payment_status
    from app.models import ACTIVE_STATUSES, Appointment

    rows = (Appointment.query
            .options(db.joinedload(Appointment.patient),
                     db.joinedload(Appointment.doctor))
            .filter(Appointment.appt_date == on_date,
                    Appointment.status.in_(ACTIVE_STATUSES))
            .order_by(Appointment.appt_time, Appointment.id)
            .all())
    if not rows:
        return []

    state = _payment_status(rows, on_date)
    lang = getattr(g, "lang", "ar")
    waiting = [a for a in rows
               if a.patient is not None
               and state.get(a.id, {}).get("state") == "none"]
    out = []
    with _asked_once(waiting):
        dues = [(a, booking_due(a, lang)) for a in waiting]
    for a, due in dues:
        # Nothing to collect is not the same as "not collected yet". A free
        # consultation belongs on nobody's chase list; `None` means the price
        # could not be worked out, which is a reason to show it rather than
        # hide it.
        if due is not None and due <= 0:
            continue
        out.append({"appt": a, "patient": a.patient, "doctor": a.doctor,
                    "due": due})
    return out


def _uncollected_by_patient(days=7):
    """Money that silently falls through the till: vaccine doses given (and
    priced) but never invoiced + doctor-added visit services with no invoice —
    typically because the visit was collected *before* the doctor added them.
    Grouped per patient so the cashier can chase each one with one click."""
    from app.models import VisitService

    since = local_today() - timedelta(days=days)
    lang = getattr(g, "lang", "ar")
    out = {}

    def bucket(patient):
        return out.setdefault(patient.id, {"patient": patient, "items": [],
                                           "total": 0.0})

    doses = (PatientVaccine.query.filter(
        PatientVaccine.event_type == "given",
        PatientVaccine.given_outside.is_(False),
        PatientVaccine.invoice_id.is_(None),
        PatientVaccine.given_date >= since).all())
    for d in doses:
        b = d.brand
        if not (b and (b.price or 0) > 0 and d.patient):
            continue
        e = bucket(d.patient)
        name = b.vaccine.display_name(lang) if b.vaccine else d.vaccine.display_name(lang)
        e["items"].append(f"{name} — {b.display_name(lang)}")
        e["total"] = round(e["total"] + (b.price or 0), 2)

    svcs = (VisitService.query.join(Visit, VisitService.visit_id == Visit.id)
            .filter(VisitService.invoice_id.is_(None),
                    Visit.visit_date >= since).all())
    for vs in svcs:
        visit = vs.visit
        if visit is None or visit.patient is None:
            continue
        price = vs.service.price_for(visit.doctor) if vs.service else 0
        if (price or 0) <= 0:
            continue
        e = bucket(visit.patient)
        e["items"].append(vs.name)
        e["total"] = round(e["total"] + price * (vs.quantity or 1), 2)

    return sorted(out.values(), key=lambda e: -e["total"])


def _drawer_summary(on_date):
    """The day's drawer figures (shared by the cashier screen and its print).

    The window is the clinic's day converted to UTC, not the local date read
    as though it were UTC — `paid_at` and `opened_at` are stored naive UTC,
    and the date here is a person's. See `app/utils/shift_rollup._shifts` for
    what the difference costs: three hours a night filed under yesterday.
    """
    from collections import Counter

    start, end = _clinic_day(on_date)
    pays = Payment.query.filter(Payment.paid_at >= start, Payment.paid_at <= end).all()
    by_method = Counter()
    refunds = 0.0
    cash_in = cash_out = 0.0
    for p in pays:
        amt = p.amount or 0
        if p.kind == "refund":
            refunds += amt
            if p.method == "cash":
                cash_out += amt
        else:
            by_method[p.method] += amt
            if p.method == "cash":
                cash_in += amt
    # Cash taken on a patient's account, and balances handed back: in and
    # out of the same drawer, though on no bill.
    from app.models import PatientCredit

    for row in PatientCredit.query.filter(
            PatientCredit.created_at >= start, PatientCredit.created_at <= end,
            PatientCredit.method == "cash",
            PatientCredit.kind.in_(("in", "refund"))).all():
        if row.kind == "in":
            cash_in += row.amount or 0
        else:
            cash_out += row.amount or 0
    drawer = CashDrawerDay.query.filter_by(drawer_date=on_date).first()
    opening_float = drawer.opening_float if drawer else 0
    cash_collected = round(cash_in - cash_out, 2)
    # Only the day's total is wanted from these, and that total is summed in
    # Python from each invoice's lines — so the lines come along rather than
    # one query per invoice raised today.
    from sqlalchemy.orm import selectinload

    todays = (Invoice.query
              .options(selectinload(Invoice.items))
              .filter(Invoice.invoice_date == on_date).all())
    day_shifts = (CashierShift.query
                  .filter(CashierShift.opened_at >= start,
                          CashierShift.opened_at <= end)
                  .order_by(CashierShift.opened_at).all())
    return {
        "drawer": drawer,
        "opening_float": opening_float,
        "by_method": dict(by_method),
        "collected": round(sum(by_method.values()), 2),
        "refunds": round(refunds, 2),
        "cash_collected": cash_collected,
        "expected_cash": round(opening_float + cash_collected, 2),
        "billed_today": round(sum(i.total for i in todays), 2),
        "day_shifts": day_shifts,
    }


@finance_bp.route("/cashier")
@cashier_access
def cashier():
    """Reception's till for the day: opening float, money taken in (by method),
    expected cash to reconcile, and who still owes — with one-click collect."""
    on_date = _cashier_date()
    day = _drawer_summary(on_date)
    drawer = day["drawer"]
    opening_float = day["opening_float"]
    by_method = day["by_method"]
    collected = day["collected"]
    refunds = day["refunds"]
    cash_collected = day["cash_collected"]
    expected_cash = day["expected_cash"]
    billed_today = day["billed_today"]
    from sqlalchemy.orm import selectinload

    outstanding = (Invoice.query
                   .options(selectinload(Invoice.items),
                            selectinload(Invoice.payments),
                            selectinload(Invoice.patient))
                   .filter(Invoice.status.in_(["unpaid", "partial"]))
                   .order_by(Invoice.id.desc()).limit(100).all())
    # The stored status is an index into this list, not the truth about it.
    # It is written when something happens to an invoice, so any rule that was
    # ever wrong leaves rows behind — and the symptom is a debtor with a
    # balance of zero and a Collect button that answers "already fully
    # settled". The balance is right here in the loaded rows, so the screen
    # asks it rather than trusting a word written months ago.
    outstanding = [i for i in outstanding if i.balance > 0]
    outstanding_total = round(sum(i.balance for i in outstanding), 2)

    from app.models import CashAccount
    from app.utils import treasury
    open_shift = CashierShift.open_for(current_user.id) or CashierShift.any_open()
    _warn_stale_shifts(treasury.stale_shifts())
    recent_shifts = (CashierShift.query.order_by(CashierShift.opened_at.desc())
                     .limit(8).all())
    uncollected = _uncollected_by_patient()
    unbilled = _unbilled_bookings(on_date)

    return render_template(
        "finance/cashier.html", on_date=on_date, drawer=drawer,
        opening_float=opening_float, by_method=dict(by_method),
        collected=collected, cash_collected=cash_collected, refunds=refunds,
        expected_cash=expected_cash, billed_today=billed_today,
        outstanding=outstanding, outstanding_total=outstanding_total,
        payment_methods=PAYMENT_METHODS,
        open_shift=open_shift, recent_shifts=recent_shifts,
        uncollected=uncollected, unbilled=unbilled,
        to_hand=_to_hand_over(),
        paid_twice=_paid_twice_today(on_date),
        shift_label_presets=_shift_label_presets(),
        settlements=pending_settlements(),
        suggested_float=treasury.suggested_float(),
        cash_tills=[a for a in CashAccount.usable_by(current_user)
                    if a.counts_by_hand],
    )


@finance_bp.route("/vaccine-settlement/<int:settlement_id>", methods=["POST"])
@cashier_access
def vaccine_settle(settlement_id):
    """Apply a vaccine settlement: rewrite the invoice line to what the doctor
    actually did, then hand back the difference (or leave it to collect).

    Refunds keep the clinic's approval policy: an admin returns the money now,
    anyone else files a refund request for a manager to approve."""
    from app.models import RefundRequest, VaccineSettlement

    s = db.get_or_404(VaccineSettlement, settlement_id)
    # Two cashiers settling one vaccine at once take turns; the second finds
    # it done (`utils/holds`, MONEY_SAFETY_PLAN.md ف-٢).
    from app.utils import holds

    holds.this(s)
    if s.status != "pending":
        flash(t("vaccine_settle.already_done"), "warning")
        return redirect(url_for("finance.cashier"))
    lang = getattr(g, "lang", "ar")
    invoice = apply_settlement(s, lang=lang, user_id=current_user.id)
    if invoice is None:
        flash(t("vaccine_settle.cannot_apply"), "danger")
        db.session.rollback()
        return redirect(url_for("finance.cashier"))

    # Money out: the invoice is now worth less than what was collected.
    refund = round(-invoice.balance, 2)
    if refund > 0:
        refund = min(refund, invoice.paid)
        needs_approval = (Setting.get("refund_approval_required", "1") != "0"
                          and not current_user.is_admin)
        if needs_approval:
            db.session.add(RefundRequest(
                invoice_id=invoice.id, amount=refund, method="cash",
                reason=t("vaccine_settle.reason_note"),
                requested_by=current_user.id))
            db.session.commit()
            flash(t("refunds.request_sent"), "info")
            return redirect(url_for("finance.cashier"))
        pay = Payment(amount=refund, kind="refund", method="cash",
                      received_by=current_user.id, shift_id=_current_shift_id(),
                      notes=t("vaccine_settle.reason_note"))
        invoice.payments.append(pay)
        invoice.recalc_status()
        ActivityLog.record("vaccine.settle_refund", user_id=current_user.id,
                           entity="invoice", detail=f"{invoice.invoice_number}:-{refund}",
                           ip_address=client_ip())
        db.session.commit()
        _post_journal_safe("payment", pay)
        _flash_change(refund)
        return redirect(url_for("finance.cashier"))

    ActivityLog.record("vaccine.settle", user_id=current_user.id, entity="invoice",
                       detail=f"{invoice.invoice_number}:{s.amount}",
                       ip_address=client_ip())
    db.session.commit()
    if invoice.balance > 0:
        flash(t("vaccine_settle.collect_now").replace(
            "{amount}", format_money(invoice.balance)), "warning")
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    flash(t("vaccine_settle.settled"), "success")
    return redirect(url_for("finance.cashier"))


@finance_bp.route("/cashier/print")
@cashier_access
def cashier_print():
    """Printable daily till report (كشف الخزنة اليومي) — a clean standalone
    document (not a screen print): drawer figures, money by method, and the
    day's shifts with over/short. Per-print language via ?lang=ar|en."""
    lang = request.args.get("lang")
    if lang in ("ar", "en"):
        from app.i18n import get_direction
        g.lang = lang
        g.direction = get_direction(lang)
    on_date = _cashier_date()
    day = _drawer_summary(on_date)
    return render_template("finance/cashier_print.html", on_date=on_date,
                           day=day, payment_methods=PAYMENT_METHODS)


@finance_bp.route("/cashier/poll")
@cashier_access
def cashier_poll():
    """Cheap change fingerprint for the cashier's live refresh: the day's
    payments + open invoices + pending refund requests. The page reloads only
    when something actually changed."""
    import hashlib

    from flask import jsonify

    from app.models import RefundRequest

    # The cashier screen polls all day — a free heartbeat that drains the
    # message queue (campaigns included) without a separate scheduler.
    from app.utils import whatsapp as wa
    wa.maybe_dispatch()
    # And the survey page outside the clinic: surveys out, answers in.
    from app.utils import survey_outside
    survey_outside.maybe_sync()
    # And the families' requests from their page outside (أ-٥).
    from app.utils import parents_requests
    parents_requests.maybe_pull()
    # And the measurements families took at home (أ-١١).
    from app.utils import parents_readings
    parents_readings.maybe_pull()
    # And the reports families sent for what the doctor asked (أ-٨).
    from app.utils import parents_uploads
    parents_uploads.maybe_pull()
    # And the questions families asked the doctor (أ-١٣).
    from app.utils import parents_questions
    parents_questions.maybe_pull()

    on_date = _cashier_date()
    start, end = _clinic_day(on_date)
    pays = (db.session.query(Payment.id, Payment.amount, Payment.kind)
            .filter(Payment.paid_at >= start, Payment.paid_at <= end).all())
    open_invs = (db.session.query(Invoice.id)
                 .filter(Invoice.status.in_(["unpaid", "partial"]))
                 .order_by(Invoice.id.desc()).limit(100).all())
    pending_refunds = RefundRequest.query.filter_by(status="pending").count()
    fp = hashlib.md5(repr((sorted(pays), open_invs, pending_refunds)).encode()).hexdigest()
    # And the clinic's mailbox, read after the answer (``utils/mail_channel``).
    from app.utils import heartbeat
    return heartbeat.after_response(jsonify({"fp": fp}))


@finance_bp.route("/cashier/float", methods=["POST"])
@cashier_access
def cashier_float():
    """Set the opening change float reception is handed at the start of the day."""
    on_date = _cashier_date()
    amount = request.form.get("opening_float", type=float) or 0
    drawer = CashDrawerDay.query.filter_by(drawer_date=on_date).first()
    if drawer is None:
        drawer = CashDrawerDay(drawer_date=on_date, opened_by=current_user.id)
        db.session.add(drawer)
    drawer.opening_float = round(amount, 2)
    db.session.commit()
    flash(t("cashier.float_saved"), "success")
    return redirect(url_for("finance.cashier", date=on_date.isoformat()))


# ----------------------------------------------------- cashier shifts ------
@finance_bp.route("/shift/open", methods=["POST"])
@cashier_access
def shift_open():
    """Open a till session (وردية) with a change float. One open shift per
    cashier at a time — money collected from now on is booked into it."""
    if CashierShift.open_for(current_user.id):
        flash(t("shifts.already_open"), "warning")
        return redirect(url_for("finance.cashier"))
    from app.utils import treasury

    # The drawer this session is on. One shift = one person + one till + a
    # window of time, so two desks open at once are two shifts — each person
    # short on their own drawer, not on a shared abstraction.
    till = treasury.shift_till(request.form.get("account_id", type=int),
                               user=current_user)
    shift = CashierShift(
        shift_number=_shift_number(),
        opening_float=round(request.form.get("opening_float", type=float) or 0, 2),
        label=(request.form.get("label") or "").strip() or None,
        account_id=till.id if till else None,
        opened_by=current_user.id,
    )
    db.session.add(shift)
    db.session.flush()
    ActivityLog.record("shift.open", user_id=current_user.id, entity="cashier_shift",
                       detail=str(shift.id), ip_address=client_ip())
    db.session.commit()
    flash(t("shifts.opened"), "success")
    return redirect(url_for("finance.cashier"))


@finance_bp.route("/shift/<int:shift_id>/close", methods=["POST"])
@cashier_access
def shift_close(shift_id):
    """Close a shift against the counted cash and record over/short."""
    shift = db.get_or_404(CashierShift, shift_id)
    if shift.status == "closed":
        flash(t("shifts.already_closed"), "warning")
        return redirect(url_for("finance.shift_report", shift_id=shift.id))
    shift.counted_cash = request.form.get("counted_cash", type=float)
    shift.notes = (request.form.get("notes") or "").strip() or None
    shift.status = "closed"
    shift.closed_by = current_user.id
    shift.closed_at = datetime.utcnow()
    ActivityLog.record("shift.close", user_id=current_user.id, entity="cashier_shift",
                       detail=f"{shift.id}:{shift.variance}", ip_address=client_ip())
    db.session.commit()

    # The takings go to the safe. This is the second half of closing a shift
    # and it used to be missing entirely: the drawer was counted, the variance
    # was written down, and the money stayed in reception's books for ever.
    #
    # The shift is already closed and committed by the time this runs, on
    # purpose. Closing a shift is a fact about a drawer that has been counted;
    # if the transfer cannot be posted the clinic still closed their till, and
    # a program that reopened the shift because the safe was misconfigured
    # would be arguing with something that already happened.
    from app.utils import treasury

    keep = request.form.get("keep_float", type=float)
    try:
        movement = treasury.hand_over(shift, keep=keep, user_id=current_user.id)
    except treasury.MovementError as exc:
        movement = None
        flash(t(f"tills.err_{exc}"), "warning")
    if movement is not None:
        shift.handover_id = movement.id
        db.session.commit()
        flash(t("shifts.handed_over")
              .replace("{amount}", format_money(movement.amount))
              .replace("{safe}", movement.to_account.display_name(
                  getattr(g, "lang", "ar"))), "success")
    flash(t("shifts.closed"), "success")
    return redirect(url_for("finance.shift_report", shift_id=shift.id))


@finance_bp.route("/shifts")
@cashier_access
def shifts():
    """History of till sessions (Z-reports)."""
    pagination = paginate(CashierShift.query.order_by(CashierShift.opened_at.desc()))
    return render_template("finance/shifts.html", pagination=pagination,
                           shifts=pagination.items,
                           open_shift=CashierShift.open_for(current_user.id))


@finance_bp.route("/shifts/summary")
@cashier_access
def shift_summary():
    """Shifts added up per person and per till over a window.

    Asked for while the design of the safe was still open: a clinic deciding
    how the drawer should work is better off looking at what its own shifts
    actually did than at a diagram. The history screen lists sessions one by
    one, and the end-of-day screen covers a day; neither answers "is this
    person short every week" or "does this desk only balance when one
    particular person is on it".

    Read-only, and deliberately so — every number is the shift's own. Nothing
    here closes, adjusts or writes anything off.
    """
    from datetime import datetime

    from app.utils import shift_rollup
    from app.utils.clock import local_today

    today = local_today()

    def _date(name, fallback):
        raw = (request.args.get(name) or "").strip()
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            return fallback

    date_from = _date("date_from", today.replace(day=1))
    date_to = _date("date_to", today)
    if date_from > date_to:
        date_from, date_to = date_to, date_from

    result = shift_rollup.summary(date_from, date_to)
    return render_template(
        "finance/shift_summary.html", date_from=date_from, date_to=date_to,
        today=today, month_start=today.replace(day=1),
        people=result["people"], tills=result["tills"],
        totals=result["totals"],
        # Which desks more than one person worked. The report's own finding,
        # and the reason it was asked for.
        shared=shift_rollup.shared_tills(result))


@finance_bp.route("/eod")
@cashier_access
def eod_report():
    """End-of-day summary: every shift opened that day with its serial,
    cashier, money by method, expected vs counted and the over/short — plus
    a clinic-wide totals row. Printable."""
    on_date = _cashier_date()
    start, end = _clinic_day(on_date)
    shifts = (CashierShift.query
              .filter(CashierShift.opened_at >= start,
                      CashierShift.opened_at <= end)
              .order_by(CashierShift.opened_at).all())
    totals = {
        "float": round(sum(s.opening_float or 0 for s in shifts), 2),
        "collected": round(sum(s.collected for s in shifts), 2),
        "cash": round(sum(s.cash_collected for s in shifts), 2),
        "expected": round(sum(s.expected_cash for s in shifts), 2),
        "counted": round(sum(s.counted_cash or 0 for s in shifts
                             if s.counted_cash is not None), 2),
        "variance": round(sum(s.variance or 0 for s in shifts
                              if s.variance is not None), 2),
        "refunds": round(sum(s.refunds for s in shifts), 2),
    }
    by_method = {}
    for s in shifts:
        for m, v in s.by_method.items():
            by_method[m] = round(by_method.get(m, 0) + v, 2)
    open_count = sum(1 for s in shifts if s.status == "open")
    return render_template("finance/eod_report.html", on_date=on_date,
                           shifts=shifts, totals=totals, by_method=by_method,
                           open_count=open_count,
                           payment_methods=PAYMENT_METHODS)


@finance_bp.route("/shift/<int:shift_id>")
@cashier_access
def shift_report(shift_id):
    """One shift's X/Z report: float, money by method, expected vs counted."""
    shift = db.get_or_404(CashierShift, shift_id)
    pays = sorted(shift.payments, key=lambda p: p.paid_at)
    # **ساعة الطبع نفسها، مش ساعة الوردية.** ورقة اتطبعت مرتين في يومين
    # مختلفين لازم تقول ده — والفرق ده هو اللي بيخلّي حد يعرف أنهي نسخة
    # في إيده.
    from app.utils.clock import local_now

    return render_template("finance/shift_report.html", shift=shift, pays=pays,
                           now_text=local_now().strftime("%Y-%m-%d %H:%M"),
                           payment_methods=PAYMENT_METHODS)


def _paid_service(service):
    """A service that actually costs something.

    The line the whole rule turns on. A consultation the clinic gives free —
    the follow-up inside the exam's window — is not a second paid visit, and
    two children whose "visit" is worth nothing between them are not a pair
    the family is owed a discount on. A *paid* consultation is a real visit
    and counts like any other.
    """
    return service is not None and (service.price or 0) > 0


def _counts_for_sibling_rule(disc, patient_id, day, doctor_id=None):
    """Whether this child had a chargeable, in-scope visit on ``day``.

    Two ways to know, in order, because the answer is needed **before** the
    second child is billed:

    **A billed line.** What was actually charged, gross above zero, and within
    whatever the discount is aimed at.

    **Otherwise the booking.** The first child of the day is priced while the
    second is still in the waiting room, so an appointment or a visit counts
    when its type maps to a service that is in scope and is not free. Without
    this the rule could only ever fire on the last child billed, and reception
    would be told there is no sibling discount while the siblings are visibly
    in the room.
    """
    from app.models import Appointment, InvoiceItem
    from app.utils.pricing import service_for_visit_type

    lines = (InvoiceItem.query.join(Invoice)
             .filter(Invoice.patient_id == patient_id,
                     Invoice.invoice_date == day))
    if doctor_id:
        lines = lines.filter(Invoice.doctor_id == doctor_id)
    for item in lines.all():
        if (item.gross or 0) > 0 and disc.applies_to_line(item):
            return True

    appts = Appointment.query.filter(
        Appointment.patient_id == patient_id, Appointment.appt_date == day,
        Appointment.status.notin_(("cancelled", "no_show")))
    visits = Visit.query.filter(Visit.patient_id == patient_id,
                                Visit.visit_date == day)
    if doctor_id:
        appts = appts.filter(Appointment.doctor_id == doctor_id)
        visits = visits.filter(Visit.doctor_id == doctor_id)
    for row in list(appts.all()) + list(visits.all()):
        kind = getattr(row, "appt_type", None) or getattr(row, "visit_type", None)
        service = service_for_visit_type(kind)
        if service is None:
            # The visit type is not mapped to a priced service, so the program
            # cannot tell an exam from a free consultation here — and "unknown"
            # must not be read as "free". Treating it as free would switch the
            # sibling discount off, silently, in every clinic that has not
            # mapped its visit types yet. The rule engages the moment they do,
            # which they must anyway for the visit to be priced at all.
            return True
        if not _paid_service(service):
            continue

        class _Line:                      # what the scope check reads
            def __init__(self, svc):
                self.service = svc
                self.vaccine_brand_id = None

        if disc.applies_to_line(_Line(service)):
            return True
    return False


def _siblings_seen_today(patient, on_date=None, doctor_id=None, disc=None):
    """How many children of this family had a **chargeable** visit on ``on_date``.

    It used to count any appointment, visit or invoice at all, which made a
    child who came for a free consultation — or for anything outside what the
    discount covers — into half of a qualifying pair. The clinic was explicit:
    the rule is two exams together, not an exam and a free consultation, and a
    consultation that *is* charged counts like any other visit.

    Pass ``doctor_id`` to count only the children that doctor saw: "الأخوين
    سوا" is one doctor's offer on their own list, so two children who saw two
    different doctors on the same day are two separate visits, not a pair."""
    if patient is None or not patient.family_id:
        return 0
    day = on_date or local_today()
    ids = {p.id for p in Patient.query.filter_by(family_id=patient.family_id).all()}
    if not ids:
        return 0
    if disc is None:                      # no rule in hand: the old, loose count
        return _any_siblings_seen(ids, day, doctor_id, patient.id)
    return sum(1 for pid in ids
               if _counts_for_sibling_rule(disc, pid, day, doctor_id))


def _any_siblings_seen(ids, day, doctor_id, self_id):
    """The old generous count, kept for callers with no discount in hand."""
    from app.models import Appointment

    seen = {self_id}
    appts = Appointment.query.filter(
        Appointment.patient_id.in_(ids), Appointment.appt_date == day,
        Appointment.status.notin_(("cancelled", "no_show")))
    visits = Visit.query.filter(Visit.patient_id.in_(ids), Visit.visit_date == day)
    invoices = Invoice.query.filter(Invoice.patient_id.in_(ids),
                                    Invoice.invoice_date == day)
    if doctor_id:
        appts = appts.filter(Appointment.doctor_id == doctor_id)
        visits = visits.filter(Visit.doctor_id == doctor_id)
        invoices = invoices.filter(Invoice.doctor_id == doctor_id)
    for query in (appts, visits, invoices):
        for row in query.all():
            seen.add(row.patient_id)
    return len(seen)


def _sibling_rule_met(disc, patient, on_date=None, doctor_id=None):
    """Whether enough siblings came together for this family rule to fire."""
    if patient is None or not patient.family_id:
        return False
    count = _siblings_seen_today(patient, on_date,
                                 doctor_id if disc.same_doctor else None,
                                 disc=disc)
    return count >= max(disc.min_siblings or 2, 2)


def _line_discount_amount(item, disc):
    """What ``disc`` would take off one invoice line — capped by the service.

    Returns 0 for a line the rule doesn't reach, or one that already carries a
    discount: nothing is ever stacked on top of an existing reduction."""
    return billing.named_discount_on_line(item, disc)


def _discount_worth(invoice, disc):
    """What this rule is actually worth on *this* invoice, in money.

    Comparing rules by their headline percentage is the wrong question: 50% of
    a 100 EGP exam is less than 20% of a 900 EGP bill, and a rule aimed at one
    service may be worth nothing here at all. "The bigger discount" has to mean
    the bigger number on the patient's own bill, so every candidate is priced
    against the real lines before they are compared."""
    return round(sum(_line_discount_amount(i, disc) for i in invoice.items), 2)


def _auto_candidates(invoice, patient, doctor_id=None):
    """Every named discount this invoice legitimately qualifies for."""
    from app.models import NamedDiscount

    on_date = invoice.invoice_date or local_today()
    if doctor_id is None:
        doctor_id = invoice.doctor_id
    out = []
    for disc in NamedDiscount.query.filter(NamedDiscount.is_active.is_(True)).all():
        if disc.dtype == "special" or not disc.auto_apply:
            continue                      # chosen by hand only
        if not disc.applies_to(patient, doctor_id, on_date):
            continue
        if disc.dtype == "sibling" and not _sibling_rule_met(
                disc, patient, on_date, doctor_id):
            continue
        out.append(disc)
    return out


def _best_discount(invoice, patient, doctor_id=None):
    """The single largest discount the patient qualifies for — or None.

    A child can be entitled to several at once: his club gives members 20% and
    he came with his brother for 50%. He gets one of them — the bigger one —
    never both, and reception can still overrule the pick."""
    scored = [(_discount_worth(invoice, d), d.id, d)
              for d in _auto_candidates(invoice, patient, doctor_id)]
    scored = [row for row in scored if row[0] > 0]
    if not scored:
        return None
    scored.sort(key=lambda row: (row[0], row[1]))
    return scored[-1][2]


def _auto_apply_best(invoice, patient, doctor_id=None):
    """Pick and apply the biggest discount, and say which one it was."""
    if invoice.discount_id is not None:
        return None                        # reception already chose
    best = _best_discount(invoice, patient, doctor_id)
    if best is None:
        return None
    if not _named_discount_with_approval(invoice, best):
        return None
    flash(t("discounts.auto_applied")
          .replace("{name}", best.display_name(getattr(g, "lang", "ar"))),
          "info")
    return best


def _apply_cash_prices(invoice):
    """The cash price list. Lives in ``utils/billing`` — see there for why."""
    billing.apply_cash_prices(invoice)


def _apply_coverage(invoice, patient, auto_discount=True):
    """The payer's tariff and cover split — and then the best named discount.

    The work itself is in ``utils/billing``: the wards raise invoices too, and
    a bed night that skipped the insurance was billing a covered family the
    cash rate for eleven nights. What stays here is the half that needs a
    person in front of it — the warnings, and the named discounts, which read
    "did his brother come today" and are the cashier screen's own question.
    """
    billing.apply_coverage(
        invoice, patient,
        warn=lambda key: flash(t(key), "warning"),
        then=((lambda inv, pat: _auto_apply_best(inv, pat))
              if auto_discount else None))


#: How far back a dose given and not charged is still offered at the desk.
_DOSE_DAYS = 2


def _uncharged_dose_filter(days):
    since = local_today() - timedelta(days=days)
    return (PatientVaccine.event_type == "given",
            PatientVaccine.given_outside.is_(False),
            PatientVaccine.invoice_id.is_(None),
            PatientVaccine.given_date >= since)


def _priced_doses(query):
    doses = query.order_by(PatientVaccine.id).all()
    return [d for d in doses if d.brand and (d.brand.price or 0) > 0]


def _uncharged_vaccines(patient_id, days=_DOSE_DAYS):
    """Recently-given, priced, not-yet-billed doses for a patient (charge on exit)."""
    return _asked("uncharged_vaccines", (patient_id, days),
                  lambda: _priced_doses(PatientVaccine.query.filter(
                      PatientVaccine.patient_id == patient_id,
                      *_uncharged_dose_filter(days))))


def _vaccine_service():
    """The coded vaccination service every vaccine line is billed under, so a
    dose reads as a real "تطعيم" service (selectable in the dropdown) instead of
    free text. Self-heals: if the clinic never seeded a vaccination-fee service
    (e.g. the wizard's vaccination capability was left unticked) one is created
    now, editable afterwards like any other service."""
    return _asked("vaccine_service", None, _vaccine_service_asked)


def _vaccine_service_asked():
    svc = service_for_visit_type("vaccination")
    if svc is not None:
        return svc
    svc = (Service.query.filter_by(code="SVC-VACFEE").first()
           or Service.query.filter_by(category="vaccination_fee",
                                       is_active=True).first())
    if svc is None:
        svc = Service(code="SVC-VACFEE", name="رسم تطعيم",
                      name_en="Vaccination fee", price=0,
                      category="vaccination_fee", commission_type="none",
                      commission_value=0, is_active=True)
        db.session.add(svc)
        db.session.flush()
        # Make it the vaccination visit type's base charge, unless a service
        # already claims that slot.
        if Service.query.filter_by(visit_type="vaccination").first() is None:
            svc.visit_type = "vaccination"
            _forget_asked("visit_type_service")
        # Kept, when the screen that needed it only shows things. The booking
        # form, the checkout and the invoice builder all ask for this service
        # to draw themselves, and nothing they do is saved — so the row was
        # made, its number handed to the page, and the row rolled away with
        # the request. The page went on offering a service that did not
        # exist, on every visit, and whatever was saved next took its number.
        # A request that saves (a POST) commits it with everything else, as
        # it always did.
        if has_request_context() and request.method in ("GET", "HEAD"):
            db.session.commit()
    return svc


def _vaccine_prefill_lines(patient_id, doctor, lang, has_vacc_base):
    """Prefill lines for a patient's uncharged vaccine doses.

    Each dose bills as the vaccination *service* (not free text): one line for
    the vaccine itself at the brand price — its doctor share is the brand's
    ``doctor_fee`` tracked on the dose, so this line carries **no** invoice
    commission (``no_commission``) to avoid double-crediting the doctor. On top,
    the administration fee (رسم تطعيم) is added once, priced per the giving
    doctor (free when their price override is 0) — unless the invoice already
    carries a vaccination-visit base charge, which *is* that fee."""
    doses = _uncharged_vaccines(patient_id)
    if not doses:
        return []
    vac_svc = _vaccine_service()
    sid = str(vac_svc.id) if vac_svc else ""
    lines = []
    # Charge the administration fee at most once: not if the visit base already
    # is it, and not if today's invoice already carries a vaccination-fee line
    # (e.g. the exam was collected first and we're now collecting a leftover dose).
    inv_today = _todays_invoice(patient_id)
    already_fee = bool(inv_today) and any(
        it.service and it.service.category == "vaccination_fee"
        for it in inv_today.items)
    admin_added = has_vacc_base or already_fee
    for dose in doses:
        b = dose.brand
        name = (b.vaccine.display_name(lang) if b.vaccine
                else dose.vaccine.display_name(lang))
        lines.append({
            # **Not the fee's service.** The vial and the act of giving it are
            # two charges, and they used to share one service id — so a
            # discount aimed at "رسم تطعيم" reduced the vaccine's price too,
            # and somebody could discount the fee while collecting the vial in
            # full. The vial is identified by its brand, which is what it
            # actually is.
            "service_id": "",
            "description": name + " — " + b.display_name(lang),
            "unit_price": b.price or 0,
            "quantity": 1,
            "no_commission": "1",
            "dose_id": dose.id,
            "brand_id": b.id,
        })
        if not admin_added and vac_svc is not None:
            fee = vac_svc.price_for(dose.doctor or doctor)
            if fee and fee > 0:
                lines.append({
                    "service_id": sid,
                    "description": t("vaccinations.admin_fee_line"),
                    "unit_price": fee,
                    "quantity": 1,
                })
                admin_added = True
    return lines


def _vaccine_doctor(patient_id):
    """The doctor to credit/preselect when collecting a patient's uncharged
    doses — the doctor who actually gave the (first) dose."""
    for dose in _uncharged_vaccines(patient_id):
        if dose.doctor_id:
            return dose.doctor_id
    return None


def _todays_invoice(patient_id):
    """The patient's invoice for today, if any — the visit's ONE bill.

    Exam, in-clinic procedures and vaccines all land on the same invoice
    (appended as the day unfolds) instead of spawning a new invoice per
    collection step, so the patient's statement stays clean and accounting
    correct.

    ``local_today`` and not ``date.today``: the invoice is *written* with the
    clinic's day (``Invoice.invoice_date`` defaults to ``local_today``), and
    looking it up with the server's day meant that for the hours the two
    disagree — every night after 22:00 UTC for a Cairo clinic — this found
    nothing and the second collection of the evening opened a **second
    invoice** for the same visit. Which is the exact thing the paragraph above
    says it exists to prevent."""
    # **A stay's bill first, whatever date it was raised on.** The rule above
    # is right for an outpatient, who arrives and pays on one date. A stay
    # runs across days: the nights are charged on the ward on Tuesday and the
    # family pays at the desk on Thursday, and matching by date opened a
    # *second* invoice and left the ward's one hanging — the same failure as
    # the appointment paid on Thursday for Saturday, and for the same reason:
    # the desk was guessing from a date because nothing said what the bill was
    # for. Only an unsettled one is offered, so a stay paid at discharge does
    # not come back when the child returns for a follow-up.
    return _asked("todays_invoice", patient_id,
                  lambda: _todays_invoice_asked(patient_id))


def _todays_invoice_asked(patient_id):
    stay = billing.stay_invoice(patient_id)
    if stay is not None:
        return stay
    return (Invoice.query
            .filter(Invoice.patient_id == patient_id,
                    Invoice.invoice_date == local_today())
            .order_by(Invoice.id.desc()).first())


def _unbilled_patient_services(patient_id, days=7):
    """Recent doctor-added visit services of this patient not yet invoiced —
    across visits, because a dose/procedure added after the visit was already
    collected would otherwise never reach a bill."""
    from datetime import timedelta

    from app.models import VisitService

    since = local_today() - timedelta(days=days)
    return (VisitService.query.join(Visit, VisitService.visit_id == Visit.id)
            .filter(Visit.patient_id == patient_id,
                    VisitService.invoice_id.is_(None),
                    Visit.visit_date >= since)
            .all())


def _case_for_line(cases, op_ids, index):
    """The unbilled day case this submitted line pays for, if any."""
    return _row_for_line(cases, op_ids, index)


def _worked_on(row):
    """The clinic's day a resolved row's work actually happened.

    One place, because the four kinds of carried-over line each store their
    moment under a different name and each would otherwise be dated by
    whoever wrote the line. **Never read from the form**: a date is as
    forgeable as an id, and this one decides which day of a stay a charge
    lands on.

    ``None`` when the row records no moment — the line then falls back to the
    invoice's date for display, without claiming a day nobody wrote down.
    """
    from app.utils.clock import local_date

    if row is None:
        return None
    # A day case carries a plain date; everything else carries the moment it
    # happened, which has to be read in the clinic's zone and not in UTC.
    plain = getattr(row, "on_date", None)
    if plain is not None:
        return plain
    for field in ("collected_at", "dispensed_at", "recorded_at", "given_at"):
        moment = getattr(row, field, None)
        if moment is not None:
            return local_date(moment)
    visit = getattr(row, "visit", None)
    return getattr(visit, "visit_date", None)


def _row_for_line(known, ids, index):
    """The still-unbilled row a submitted line claims to pay for.

    Resolved against what is *actually* unbilled rather than trusted from the
    form: a posted id is a number anybody can type, and these stamp something
    as paid for.
    """
    raw = ids[index] if index < len(ids) else ""
    if not raw:
        return None
    try:
        return known.get(int(raw))
    except (TypeError, ValueError):
        return None


def _claimed_ids(field, kept_indexes):
    """The ids the surviving invoice lines say they are paying for.

    Each prefilled line carries the id of the thing it charges for — the dose,
    the procedure. Only the lines that actually became invoice items count, so
    a line the cashier deleted claims nothing.
    """
    values = request.form.getlist(field)
    out = set()
    for idx in kept_indexes:
        raw = values[idx] if idx < len(values) else ""
        if not raw:
            continue
        try:
            out.add(int(raw))
        except (TypeError, ValueError):
            continue
    return out


def _mark_billed(invoice, doses, services, dose_ids, service_ids):
    """Stamp only what this invoice actually charged for.

    Both collection screens used to stamp *everything* recent and unbilled,
    on the assumption that whatever was prefilled was also collected. Delete
    the vaccine line and collect the exam only, and the dose was still marked
    paid: it dropped off the "not billed yet" list, and a 900-pound vial left
    the clinic with nothing anywhere recording that it was owed.

    Now a dose or a procedure is billed when a line pays for it, not because
    it happened this week. Anything else keeps showing up at the desk — which
    is the safe direction to be wrong in: an extra prompt costs a second, a
    silent write-off costs the price of the vial.
    """
    unclaimed = []
    for dose in doses:
        if dose.id in dose_ids:
            dose.invoice_id = invoice.id
        else:
            unclaimed.append(dose)
    # A line that named the brand but not the dose — typed by hand at the desk,
    # or submitted by an older form — still pays for one dose of that brand.
    for brand_id in [it.vaccine_brand_id for it in invoice.items
                     if it.vaccine_brand_id]:
        match = next((d for d in unclaimed if d.brand_id == brand_id), None)
        if match is not None:
            match.invoice_id = invoice.id
            unclaimed.remove(match)

    for vs in services:
        if vs.id in service_ids:
            vs.invoice_id = invoice.id


# The invoice *builder* is gone. It was a second collection screen with a
# patient dropdown, a doctor dropdown and blank lines — reported as "it
# shouldn't be chosen from scratch with the patient standing there" — and it
# had no payment section at all: you saved an invoice, opened it, and paid from
# a third screen. finance.checkout / finance.collect is the single path, and
# finance.collect_pick is the only door that still has to ask who it is for.
#
# NOTE: the legacy one-click "collect_appointment" route (silent full payment,
# no visible prices) was removed — finance.checkout is the single reception
# collection path, so pricing/billing logic lives in exactly one place.


def _unbilled_visit_services(appt):
    """Doctor-added services on this appointment's visit(s) not yet invoiced."""
    from app.models import VisitService

    return _asked("visit_services", appt.id, lambda: (
        VisitService.query
        .join(Visit, VisitService.visit_id == Visit.id)
        .filter(Visit.appointment_id == appt.id,
                VisitService.invoice_id.is_(None))
        .order_by(VisitService.id).all()))


def _unbilled_operations(patient_id):
    """Day cases this child was operated on for and nobody has charged.

    **Only the ones with no stay.** An operation on an admitted child belongs
    to the stay's one bill — it is charged there with the nights and the doses
    — and offering it at the desk as well would bill the same knife twice.

    Empty when the theatres module is off, which is what makes this safe to
    call from a screen every clinic opens: a module off is a module absent,
    not a query returning nothing.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("theatres"):
        return []
    from app.utils import theatres

    return [op for op in _asked("operations", patient_id,
                                lambda: theatres.unbilled(patient_id=patient_id))
            if op.admission_id is None]


def _unbilled_dispensed(patient_id):
    """Medicines this clinic's own pharmacy handed over and nobody charged.

    Handed over, not written: a prescription the family took away to fill
    outside costs the clinic nothing, and the moment something is owed is the
    moment a box leaves this shelf. Empty when the counter is off.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("pharmacy"):
        return []
    from app.utils import pharmacy

    return _asked("dispensed", patient_id,
                  lambda: pharmacy.unbilled(patient_id=patient_id))


def _unbilled_tests(patient_id):
    """Lab tests drawn for this child that nobody has charged for.

    Empty when the lab module is off, like every other module-owned question
    asked from a screen every clinic opens.

    **Drawn, not merely ordered.** An order somebody wrote and thought better
    of costs nothing; the clinic has spent something the moment the sample
    exists — and that is also the moment a family can be told what it costs.
    """
    from app.utils.facility import module_enabled

    if not module_enabled("labs"):
        return []
    from app.utils import labs

    # Not the tests ordered from a stay: those go on the stay's bill, never
    # the outpatient till. Everything ordered at a visit is here as before.
    return _asked("tests", patient_id,
                  lambda: labs.unbilled(patient_id=patient_id,
                                        outside_stays=True))


def _test_lines(patient_id, lang):
    """Those tests as checkout lines."""
    from app.utils import labs

    lines = []
    for row in _unbilled_tests(patient_id):
        service = row.investigation.service
        lines.append({
            "service_id": service.id,
            "description": labs.line_for(row, lang),
            "unit_price": service.price or 0,
            "quantity": 1,
            "test_id": row.id,
        })
    return lines


def _dispensed_lines(patient_id, lang):
    """Those medicines as checkout lines.

    Priced from the shelf and carrying **no service**, so no doctor
    commission: nobody's percentage rides on a box being handed across a
    counter — the same rule the ward's doses follow.
    """
    from app.utils import pharmacy

    return [{"service_id": "",
             "description": pharmacy._line_text(line, line.store_item, lang),
             "unit_price": getattr(line.store_item, "sell_price", 0) or 0,
             "quantity": max(1, int(line.quantity or 1)),
             "no_commission": "1",
             "rx_line_id": line.id}
            for line in _unbilled_dispensed(patient_id)]


def _unbilled_emergency(patient_id):
    """Treatment given in emergency to a child with no bed, not charged yet.
    Empty when the emergency module is off."""
    from app.utils.facility import module_enabled

    if not module_enabled("emergency"):
        return []
    from app.utils import emergency_orders

    return _asked("emergency", patient_id,
                  lambda: emergency_orders.unbilled(patient_id))


def _emergency_lines(patient_id, lang):
    """Those treatments as checkout lines — the service, and the drug or
    supply beside it when the service does not include it
    (`Service.supplies_mode`). The desk sees every line before it takes a
    pound, and a line it removes is not charged."""
    from app.utils import emergency_orders

    return emergency_orders.checkout_lines(_unbilled_emergency(patient_id),
                                           lang)


def _operation_lines(patient_id, lang):
    """Those day cases as checkout lines — the surgery, and the anaesthetic.

    Priced at **the surgeon's rate for this kind of case**, through the same
    resolver the ward's posting uses. The two doors used to price the same
    operation differently — this one at the surgeon's rate, the ward's at the
    list price — so a family paid one number as a day case and another as an
    admission, and neither screen knew the other existed.

    The anaesthetic is a **second line**, because it is owed to a second
    person: *«سعر الجراح والمخدر مختلف وبيختلف بين طبيب وطبيب»*. It appears
    only where the clinic priced anaesthesia and named an anaesthetist — a
    clinic whose operation price includes the anaesthetic never sees it.
    """
    from app.utils import case_rates, theatres

    lines = []
    anaes = _asked("anaesthesia_service", None, theatres.anaesthesia_service)
    for op in _unbilled_operations(patient_id):
        service = op.service
        lines.append({
            "service_id": service.id,
            "description": f"{service.display_name(lang)} — {op.procedure}"[:200],
            "unit_price": case_rates.price_for(service, op.surgeon,
                                               op.case_type),
            "quantity": 1,
            "op_id": op.id,
        })
        if (anaes is None or not anaes.is_active
                or op.anaesthetist is None
                or op.anaesthesia_item_id is not None):
            continue
        price = case_rates.price_for(anaes, op.anaesthetist, op.case_type)
        if price <= 0:
            continue
        lines.append({
            "service_id": anaes.id,
            "description": (f"{anaes.display_name(lang)} — "
                            f"{op.procedure}")[:200],
            "unit_price": price,
            "quantity": 1,
            "anaes_op_id": op.id,
        })
    return lines


def _checkout_url(appt, patient_id):
    """Back to whichever door this checkout came in by."""
    if appt is not None:
        return url_for("finance.checkout", appt_id=appt.id)
    return url_for("finance.collect", patient_id=patient_id)


def _patient_checkout_lines(patient, doctor_id, lang):
    """The billable lines for a patient with no appointment to bill against.

    Everything the appointment version resolves except the base visit charge —
    there is no visit type to take one from. What is left is what somebody owes
    for: procedures the doctor added and doses already given, each only while
    still unbilled.
    """
    lines = []
    doctor = db.session.get(User, doctor_id) if doctor_id else None
    for vs in _unbilled_patient_services(patient.id):
        visit_doctor = vs.visit.doctor if vs.visit else doctor
        lines.append({
            "service_id": vs.service_id or "",
            "description": vs.name,
            "unit_price": (vs.service.price_for(visit_doctor)
                           if vs.service else 0) or 0,
            "quantity": vs.quantity or 1,
            "vs_id": vs.id,
        })
    lines.extend(_vaccine_prefill_lines(patient.id, doctor, lang, False))
    # And the theatre. A day case comes in, is operated on and goes home
    # without ever being admitted, so the desk is the only place its bill can
    # be raised — without this the module charged admitted children and quietly
    # nothing at all for everybody else.
    lines.extend(_operation_lines(patient.id, lang))
    # And the lab. A test is drawn at the clinic and paid for at the desk like
    # everything else — without this the bench ran and the money never moved.
    lines.extend(_test_lines(patient.id, lang))
    # And the counter. A box that left our shelf is money and stock, and both
    # moved without anything recording it before this.
    lines.extend(_dispensed_lines(patient.id, lang))
    # And emergency: the injection, the session, the dressing — given to a
    # child with no bed, who pays at the desk on the way out.
    lines.extend(_emergency_lines(patient.id, lang))
    return _cover_with_packages(patient.id, lines, lang)


def _covering(patient_id, service_id):
    """``packages.covering``, read from the till's list when it has one."""
    from app.utils import packages as pkgs

    held = (getattr(g, _ASKED, None) or {}).get("packages")
    if held is None or patient_id not in held:
        return pkgs.covering(patient_id, service_id)
    rows = pkgs.spending_order([p for p in held[patient_id]
                                if p.service_id == service_id])
    return rows[0] if rows else None


def _cover_with_packages(patient_id, lines, lang):
    """Zero the lines a package this family already paid for covers.

    Runs over the assembled prefill, not inside each builder, because the
    question is the same wherever the line came from: *has this session
    already been bought?* Charging it again is the vaccine double-charge in
    another shape — the family paid in March and pays again in April, and the
    second charge looks exactly like an ordinary one.

    Draws are counted **across the lines of this one screen**, so two sessions
    on one bill cannot both come off the last remaining one.
    """
    from app.utils import packages as pkgs

    left = {}
    for line in lines:
        sid = line.get("service_id")
        try:
            sid = int(sid) if sid not in (None, "") else None
        except (TypeError, ValueError):
            sid = None
        if not sid or line.get("pkg_id"):
            continue
        balance = _covering(patient_id, sid)
        if balance is None:
            continue
        spare = left.get(balance.id, balance.remaining)
        want = max(1, int(line.get("quantity") or 1))
        # All of it or none of it. Half a line covered would need the line
        # split in two, and a screen that silently splits a charge is a screen
        # nobody can check against what they were told at the desk.
        if spare < want:
            continue
        left[balance.id] = spare - want
        nth = (balance.sessions_total or 0) - spare + 1
        line["description"] = pkgs.line_label(balance, lang, nth=nth,
                                              count=want)
        line["unit_price"] = 0
        line["pkg_id"] = balance.id
        # The doctor's share was paid when the package was sold. A *fixed*
        # commission does not care that this line is zero, so without this it
        # would be paid again, once per session.
        line["no_commission"] = "1"
    return lines


def _checkout_lines(appt, lang):
    """Resolve the billable lines for an appointment: the base visit-type
    charge (at the doctor's price) + any services the doctor added during the
    visit + any vaccines already given — each only while still unbilled.
    Anything already on today's invoice is skipped, so re-opening the
    checkout never charges the exam (or a booked extra) twice."""
    lines = []
    inv_today = _todays_invoice(appt.patient_id)
    billed_sids = ({i.service_id for i in inv_today.items if i.service_id}
                   if inv_today else set())
    base = _asked("visit_type_service", appt.appt_type,
                  lambda: service_for_visit_type(appt.appt_type))
    has_vacc_base = base is not None and base.category == "vaccination_fee"
    if base is not None and base.id not in billed_sids:
        price = base.price_for(appt.doctor) if appt.doctor else base.price
        lines.append({"service_id": base.id, "description": base.display_name(lang),
                      "unit_price": price or 0, "quantity": 1})
    # Extra services chosen at booking time (comma-separated Service ids).
    for sid_s in (appt.extra_service_ids or "").split(","):
        if not sid_s.strip().isdigit():
            continue
        svc = db.session.get(Service, int(sid_s))
        if (svc is None or (base is not None and svc.id == base.id)
                or svc.id in billed_sids):
            continue
        price = svc.price_for(appt.doctor) if appt.doctor else svc.price
        lines.append({"service_id": svc.id, "description": svc.display_name(lang),
                      "unit_price": price or 0, "quantity": 1})
    for vs in _unbilled_visit_services(appt):
        price = vs.service.price_for(appt.doctor) if vs.service else 0
        lines.append({"service_id": vs.service_id or "", "description": vs.name,
                      "unit_price": price or 0, "quantity": vs.quantity or 1,
                      "vs_id": vs.id})
    # Uncharged vaccines → billed as the vaccination service (brand price +
    # per-doctor admin fee), not free text; the base above already is the fee
    # for a vaccination visit, so the helper won't add it twice.
    vac_lines = _vaccine_prefill_lines(appt.patient_id, appt.doctor, lang,
                                       has_vacc_base)
    lines.extend(vac_lines)
    # Vaccine booked but not given yet: collect it now (the parent pays before
    # seeing the doctor). If the doctor then refuses or swaps it, the clinical
    # record raises a settlement and reception hands back the difference.
    booked = _booked_vaccine_line(appt, lang, vac_lines)
    if booked is not None:
        lines.append(booked)
    # A day case this child was operated on for and nobody has charged. Offered
    # on this door as well as the walk-in one: the family standing at the desk
    # with an appointment is the same family, and a bill that appears on one
    # door and not the other is a bill somebody has to know a trick to find.
    lines.extend(_operation_lines(appt.patient_id, lang))
    lines.extend(_test_lines(appt.patient_id, lang))
    lines.extend(_dispensed_lines(appt.patient_id, lang))
    lines.extend(_emergency_lines(appt.patient_id, lang))
    return _cover_with_packages(appt.patient_id, lines, lang)


def _booked_vaccine_line(appt, lang, vaccine_lines):
    """The vaccine chosen when the visit was booked, as a billable line."""
    brand = appt.vaccine_brand
    if brand is None or (brand.price or 0) <= 0:
        return None
    # Already covered by a recorded dose (or already invoiced today) → skip.
    if any(ln.get("brand_id") == brand.id for ln in vaccine_lines):
        return None
    if any(d.brand_id == brand.id for d in _uncharged_vaccines(appt.patient_id)):
        return None
    inv_today = _todays_invoice(appt.patient_id)
    if inv_today is not None and any(it.vaccine_brand_id == brand.id
                                     for it in inv_today.items):
        return None
    given_today = PatientVaccine.query.filter_by(
        patient_id=appt.patient_id, brand_id=brand.id,
        given_date=appt.appt_date, event_type="given").first()
    if given_today is not None:
        return None
    vac_svc = _vaccine_service()
    name = (brand.vaccine.display_name(lang) if brand.vaccine
            else brand.display_name(lang))
    return {
        "service_id": str(vac_svc.id) if vac_svc else "",
        "description": f"{name} — {brand.display_name(lang)}",
        "unit_price": brand.price or 0,
        "quantity": 1,
        "no_commission": "1",
        "brand_id": brand.id,
    }


@finance_bp.route("/checkout/<int:appt_id>", methods=["GET", "POST"])
@cashier_access
@retry_on_number_clash
@once_per_form
def checkout(appt_id):
    """Reception checkout for a booked appointment."""
    from app.models import Appointment

    return _checkout_screen(db.get_or_404(Appointment, appt_id), None)


@finance_bp.route("/collect")
@cashier_access
def collect_pick():
    """"Who is this for?" — asked only when nothing else has answered it.

    The invoice builder used to be the door with no patient on it, and it asked
    this question *plus* doctor, payer, notes and a set of blank lines, with a
    family standing at the desk. Every door that knows the patient — the
    appointment board, the visit, the cashier's list — now goes straight to
    their checkout. This one is what is left: a search, and nothing else.
    """
    return render_template("finance/collect_pick.html",
                           owing=_uncollected_by_patient())


@finance_bp.route("/collect/<int:patient_id>", methods=["GET", "POST"])
@cashier_access
@retry_on_number_clash
@once_per_form
def collect(patient_id):
    """The same checkout, for a patient who has no appointment to collect on.

    Reception's "collect now" used to open the **invoice builder**: a patient
    dropdown to pick from, a doctor dropdown, and blank lines — with the family
    standing at the desk. Reported as *"it shouldn't be chosen from scratch
    with the patient standing there"*, and *"the multi-payment screen should be
    the one that shows"*, which the builder has no payment section on at all:
    you saved an invoice, opened it, and paid from a third screen.

    Same screen either way now. The only difference between the two doors is
    whether an appointment supplied the base visit charge.
    """
    return _checkout_screen(None, db.get_or_404(Patient, patient_id))


def _screen_doctor(appt, patient_id):
    """Whose work is being collected for — and the doctor the share is owed to.

    Three sources, in the order they are trustworthy: the appointment, the form
    (the screen resolved it on the way in and carries it back), and finally the
    patient's own unbilled work.

    The form matters more than it looks. Without it the POST re-derives the
    doctor from what is *still* unbilled — and by then the very dose or
    procedure that named them is being billed by this request, so the answer
    can come back ``None`` and the invoice is saved with no doctor and no
    commission. The screen showed a name and the record kept nobody.

    The last source is what the retired invoice builder did on its way in, and
    dropping it would have quietly stopped paying doctors for work reception
    collects without an appointment.
    """
    if appt:
        return appt.doctor_id
    from_form = request.form.get("doctor_id", type=int)
    if from_form:
        return from_form
    doctor_id = _vaccine_doctor(patient_id)
    if doctor_id is None:
        for vs in _unbilled_patient_services(patient_id):
            if vs.visit and vs.visit.doctor_id:
                return vs.visit.doctor_id
    return doctor_id


def _checkout_card(patient):
    """The family's card as the cashier needs it, and whether today's bill
    already carries the decision to bill cash."""
    from app.utils import coverage_card

    card = coverage_card.state(patient)
    today = _todays_invoice(patient.id)
    card["decided"] = (today.coverage_decision
                       if today is not None and today.status != "refunded" else None)
    card["wait_days"] = coverage_card.wait_days()
    return card


def _checkout_screen(appt, patient):
    """Reception checkout: show the charges with editable prices, let the user
    add services, pick a named discount, and collect with one or several
    payment methods — then print. Replaces the silent one-click collect so the
    amount is always visible before payment."""
    patient = patient or (appt.patient if appt else None)
    if patient is None:
        abort(404)
    patient_id = patient.id
    doctor_id = _screen_doctor(appt, patient_id)
    lang = getattr(g, "lang", "ar")

    # A quick registration has had its one service, or this bill is more
    # than one: what the clinic asks for is filled in first — where the
    # clinic switched that on, and never for a child in the emergency
    # department or a bed (`utils/patient_basics.needs_completion`).
    from app.utils import patient_basics as _basics

    if request.method == "POST":
        lines_now = sum(1 for d in request.form.getlist("line_desc") if (d or "").strip())
        if _basics.needs_completion(patient, services_now=lines_now):
            flash(t("basics.complete_first"), "error")
            return redirect(_checkout_url(appt, patient_id) + "?complete=1")

    # CONTRACTS_PLAN.md ع-١ — a card that ran out does not stop the family
    # paying: the bill waits for the new card (utils/coverage_card).
    card = _checkout_card(patient)

    if request.method == "POST":
        # One invoice per visit-day: append to today's invoice when it exists
        # (exam collected first, then a procedure/vaccine added later) instead
        # of raising a new invoice for every collection step.
        invoice = _todays_invoice(patient_id)
        # A refunded invoice is closed. Appending to it would put a new charge
        # on a bill whose money went back — and the day's one-invoice rule
        # would quietly reopen it. A new decision gets a new invoice.
        if invoice is not None and invoice.status == "refunded":
            invoice = None
        if invoice is None:
            invoice = Invoice(patient_id=patient_id, doctor_id=doctor_id,
                              # Which appointment the money was taken for. The
                              # board used to match invoices by date and got
                              # this wrong for every family that pays before
                              # the day of their appointment — see the column.
                              appointment_id=appt.id if appt else None,
                              created_by=current_user.id)
            # Numbered while holding the write lock — two cashiers pressing
            # collect together must not both get "the next number".
            from app.utils.sequences import claim
            claim(invoice, "invoice_number", generate_invoice_number)
        else:
            if invoice.doctor_id is None:
                invoice.doctor_id = doctor_id
            # Today's invoice, appended to from an appointment that has not
            # claimed it yet. Never re-pointed: an invoice already raised for
            # one appointment stays that appointment's, or a second collection
            # would quietly move the first one's money onto another row.
            if appt is not None and invoice.appointment_id is None:
                invoice.appointment_id = appt.id
        if card["needs_decision"] and not invoice.coverage_decision:
            from app.utils import coverage_card

            if request.form.get("coverage_cash"):
                coverage_card.decide_cash(invoice, current_user)      # «cash for good»
            else:
                coverage_card.mark_waiting(invoice, current_user)

        descs = request.form.getlist("line_desc")
        sids = request.form.getlist("line_service_id")
        prices = request.form.getlist("line_price")
        qtys = request.form.getlist("line_qty")
        nocomms = request.form.getlist("line_no_commission")
        brands = request.form.getlist("line_brand_id")
        dose_numbers = request.form.getlist("line_dose_number")
        # Which line pays for which day case. Looked up from what is actually
        # still unbilled rather than trusted from the form: a posted id is a
        # number anybody can type, and this one stamps an operation as paid.
        op_ids = request.form.getlist("line_op_id")
        cases = {op.id: op for op in _unbilled_operations(patient_id)}
        billed_cases = {}       # invoice line -> the operation it charged for
        # The anaesthetic is its own claim on its own field: two lines
        # carrying one operation id would both try to stamp
        # ``invoice_item_id``, and the surgeon's fee would end up recorded as
        # whichever was written last.
        anaes_ids = request.form.getlist("line_anaes_op_id")
        billed_anaes = {}       # invoice line -> the operation it gassed
        test_ids = request.form.getlist("line_test_id")
        drawn = {row.id: row for row in _unbilled_tests(patient_id)}
        billed_tests = {}       # invoice line -> the lab order it charged for
        rx_ids = request.form.getlist("line_rx_line_id")
        handed = {row.id: row for row in _unbilled_dispensed(patient_id)}
        billed_rx = {}          # invoice line -> the dispensed medicine
        # Emergency treatment: the service line, and the drug or supply line
        # beside it — each resolved from what is actually still unbilled.
        er_ids = request.form.getlist("line_er_order_id")
        er_item_ids = request.form.getlist("line_er_item_id")
        er_open = {row.id: row for row in _unbilled_emergency(patient_id)}
        billed_er = {}          # invoice line -> the treatment it charged
        billed_er_item = {}     # invoice line -> the treatment's drug/supply
        # Packages, both directions: a line that *buys* one, and a line a
        # bought one *pays for*. Each resolved from what actually exists for
        # this patient, never from the posted number — one of them creates a
        # balance and the other spends it.
        from app.utils import packages as pkgs

        sale_ids = request.form.getlist("line_pkg_sale_id")
        offers = {row.id: row for row in pkgs.sellable(lang)}
        sold_packages = {}      # invoice line -> the offer it bought
        pkg_ids = request.form.getlist("line_pkg_id")
        balances = {row.id: row for row in pkgs.open_for(patient_id)}
        drawn_packages = {}     # invoice line -> the session drawn for it
        # The doctor's own additions, resolved here as well as marked below —
        # a procedure added at last Tuesday's visit and billed today belongs
        # to Tuesday, and the bill is the only place that would say so.
        vs_ids = request.form.getlist("line_vs_id")
        doctor_added = {row.id: row for row in
                        (_unbilled_visit_services(appt) if appt
                         else _unbilled_patient_services(patient_id))}
        new_items = []          # only these burn consumables (see below)
        kept = []               # which submitted lines became real charges
        for i, desc in enumerate(descs):
            desc = (desc or "").strip()
            try:
                price = float(prices[i]) if i < len(prices) and prices[i] != "" else 0
            except (TypeError, ValueError):
                price = 0
            qty = 1
            try:
                qty = int(qtys[i]) if i < len(qtys) and qtys[i] else 1
            except (TypeError, ValueError):
                qty = 1
            # A covered session is a real line at zero: the family already
            # paid for it, and the bill is where they read which session it
            # was. Only a line a live balance actually covers survives the
            # zero test — every other empty row is still dropped, so a price
            # typed as 0 by hand behaves exactly as it always has.
            balance = _row_for_line(balances, pkg_ids, i)
            if balance is not None and not balance.is_open():
                balance = None
            if balance is not None:
                # A covered line is zero, whatever was typed into the price
                # box. Taking a session *and* money for it is the family
                # paying twice for the one thing they prepaid.
                price = 0
            if not desc or (price <= 0 and balance is None):
                continue
            sid = None
            try:
                sid = int(sids[i]) if i < len(sids) and sids[i] else None
            except (TypeError, ValueError):
                sid = None
            item = InvoiceItem(service_id=sid, description=desc,
                               unit_price=round(price, 2), quantity=max(qty, 1))
            # Remember which vaccine this line paid for, so a dose the doctor
            # later refuses or swaps can be settled against it.
            try:
                item.vaccine_brand_id = (int(brands[i])
                                         if i < len(brands) and brands[i] else None)
            except (TypeError, ValueError):
                item.vaccine_brand_id = None
            try:
                item.vaccine_dose_number = (
                    int(dose_numbers[i])
                    if i < len(dose_numbers) and dose_numbers[i] else None)
            except (TypeError, ValueError):
                item.vaccine_dose_number = None
            # A theatre line is owed to **the surgeon**, who is not the
            # doctor this invoice belongs to. Recorded on the line so the
            # share below is worked out at their rate and stays theirs when
            # the cash price list reprices the bill.
            test = _row_for_line(drawn, test_ids, i)
            if test is not None:
                billed_tests[id(item)] = test
            handover = _row_for_line(handed, rx_ids, i)
            if handover is not None:
                billed_rx[id(item)] = handover
            given = _row_for_line(er_open, er_ids, i)
            if given is not None:
                billed_er[id(item)] = given
            given_item = _row_for_line(er_open, er_item_ids, i)
            if given_item is not None:
                billed_er_item[id(item)] = given_item
            if given is not None or given_item is not None:
                cost_centres.stamp(item, "emergency")
            case = _case_for_line(cases, op_ids, i)
            gassed = _case_for_line(cases, anaes_ids, i)
            # Where the line's money belongs, when what it bills says so: a
            # box over the pharmacy's counter, a day case in theatre. The
            # rest is worked out when the bill is posted (cost_centres).
            if handover is not None:
                cost_centres.stamp(item, "pharmacy")
            elif case is not None or gassed is not None:
                cost_centres.stamp(item, "theatres")
            # **Which day this line's work happened**, when it was not today.
            # Left NULL for everything raised on the day, because the
            # invoice's own date already says so and writing it twice would
            # make "nobody recorded it" unreadable.
            item.service_date = _worked_on(
                case or gassed or test or handover or given or given_item
                or _row_for_line(doctor_added, vs_ids, i))
            line_doctor = None
            if gassed is not None:
                # Theirs, on the line. Without this the anaesthetist's fee is
                # paid to whoever the invoice belongs to, and the two people
                # the theatre owes become one person in the books.
                item.doctor_id = gassed.anaesthetist_id or None
                line_doctor = gassed.anaesthetist
                billed_anaes[id(item)] = gassed
            if case is not None:
                item.doctor_id = case.surgeon_id or None
                # The object, not the id: the relationship on a line that has
                # not been flushed yet reads back ``None``, so working the
                # share out from ``item.doctor`` here would quietly pay it at
                # the invoice doctor's rate.
                line_doctor = case.surgeon
                billed_cases[id(item)] = case
            if balance is not None:
                # Taken now rather than after the flush, so the next line of
                # this same checkout sees the balance one lower and cannot
                # draw the session this one just took.
                use = pkgs.draw(balance, visit_id=None,
                                user_id=current_user.id)
                if use is None:
                    continue
                drawn_packages[id(item)] = use
            offer = _row_for_line(offers, sale_ids, i)
            if offer is not None:
                sold_packages[id(item)] = offer
            svc = db.session.get(Service, sid) if sid else None
            # Vaccine product lines carry no invoice commission (doctor share is
            # the brand's doctor_fee, tracked on the dose — never double-paid).
            no_comm = i < len(nocomms) and nocomms[i] in ("1", "on", "true")
            if svc is not None and not no_comm:
                # A theatre line is paid at the rate for **this kind of
                # case**; every other line resolves to exactly what it always
                # did, because a case with no kind falls straight through.
                theatre_case = case or gassed
                item.commission_amount = case_rates.share_for(
                    svc, item.net, line_doctor or invoice.doctor,
                    theatre_case.case_type if theatre_case else None)
            invoice.items.append(item)
            new_items.append(item)
            kept.append(i)

        # Consumables: a billed service burns store items (a spirometry burns a
        # mouthpiece and a filter). This used to happen only when a line was
        # added to an existing invoice, so the main checkout never deducted
        # anything. Deducted once, here, as the invoice is raised.
        db.session.flush()
        # And the day case carries the line that paid for it, which is what
        # stops it being offered at the desk again on the next visit — the
        # same stamp the nights and the doses use.
        for item in new_items:
            case = billed_cases.get(id(item))
            if case is not None:
                case.invoice_item_id = item.id
            gassed = billed_anaes.get(id(item))
            if gassed is not None:
                gassed.anaesthesia_item_id = item.id
            test = billed_tests.get(id(item))
            if test is not None:
                test.invoice_item_id = item.id
            handover = billed_rx.get(id(item))
            if handover is not None:
                handover.invoice_item_id = item.id
            given = billed_er.get(id(item))
            if given is not None:
                given.invoice_item_id = item.id
            given_item = billed_er_item.get(id(item))
            if given_item is not None:
                given_item.item_invoice_item_id = item.id
                # A drug with no service is charged on its own line, and that
                # line is the treatment's charge.
                if given_item.invoice_item_id is None and given_item.service_id is None:
                    given_item.invoice_item_id = item.id
            # The session drawn above, pointed at the line that records it.
            use = drawn_packages.get(id(item))
            if use is not None:
                use.invoice_item_id = item.id
            # And a package bought on this bill becomes a balance — created
            # here, after the flush, because the balance exists *because* the
            # line that paid for it does.
            offer = sold_packages.get(id(item))
            if offer is not None:
                pkgs.sell(patient, offer, invoice=invoice, item=item,
                          user_id=current_user.id)
        # And the boxes the pharmacy handed over leave the shelf, under one
        # issue document that rides on the invoice — so the cost of goods is
        # journalled in the same posting as a service's consumables below.
        if billed_rx:
            from app.utils import pharmacy

            pharmacy.take_off_shelf(list(billed_rx.values()), invoice,
                                    user=current_user, lang=lang)
        # And what the emergency treatments used leaves the shelf once, with
        # the bill — charged on its own line or inside the service's price.
        charged_er = {o.id: o for o in list(billed_er.values())
                      + list(billed_er_item.values())}
        if charged_er:
            from app.utils import emergency_orders

            emergency_orders.take_off_shelf(list(charged_er.values()),
                                            invoice, user=current_user,
                                            lang=lang)
        burned = 0
        for item in new_items:
            if item.service_id is None:
                continue
            burned += _deduct_service_consumables(item, invoice)

        # Mark as billed exactly what these lines charged for (never twice, and
        # never something the cashier took off the bill).
        # Which unbilled procedures this checkout could have charged for:
        # the appointment's visit when there is one, otherwise everything of
        # this patient's that is still unbilled — the same set the screen was
        # filled from, or a line the cashier kept would never be marked.
        billable = (_unbilled_visit_services(appt) if appt
                    else _unbilled_patient_services(patient_id))
        _mark_billed(invoice,
                     _uncharged_vaccines(patient_id),
                     billable,
                     _claimed_ids("line_dose_id", kept),
                     _claimed_ids("line_vs_id", kept))

        if not invoice.items:
            db.session.rollback()
            flash(t("cashier.nothing_to_collect"), "warning")
            return redirect(_checkout_url(appt, patient_id))

        # The clinic's own care charges, where it defined any — a daily rate,
        # a percentage of the sections it named, or both. Before the discount
        # and the coverage, because it is part of what the bill comes to.
        from app.utils import care_charges

        care_charges.apply(invoice, lang=lang)
        disc, auto = _chosen_discount()
        if disc is not None:
            _named_discount_with_approval(invoice, disc)
        _apply_coverage(invoice, patient, auto_discount=auto)
        # LOYALTY_PLAN.md ن-٣ — points taken as a discount on this very bill,
        # after the cover and the named discount, so it comes off what the
        # family pays. Refused (with the reason) rather than half-applied.
        pts_key = (request.form.get("points_reward") or "").strip()
        if pts_key:
            from app.utils import loyalty as _ly
            try:
                _pts = _ly.apply_to_invoice(invoice, patient, pts_key, current_user.id)
                ActivityLog.record("loyalty.redeem", user_id=current_user.id, entity="patient",
                                   entity_id=patient.id, ip_address=client_ip(),
                                   detail=f"#{_pts.id} {_pts.points} → {_pts.title} · {invoice.invoice_number}"[:400])
            except _ly.RewardError as err:
                flash(t(err.key), "warning")
        invoice.recalc_status()

        # Split payment: parallel amount[]/method[] (collect now); may be empty
        # (collect later — leaves an open balance the cashier can settle).
        # Every payment is clamped to the remaining balance so the invoice can
        # never be overpaid (no more negative balances from double submits).
        # RECEPTION_MONEY_PLAN.md ح-٢ — the family's credit first, when the
        # cashier ticked it, so the cash below is measured against what is
        # left. Only ever on a tick: the account is the family's money.
        credit_pay = None
        if request.form.get("use_credit") == "1":
            from app.utils import patient_credit
            try:
                credit_pay = patient_credit.apply_to(invoice, None, current_user)
            except patient_credit.CreditError as err:
                _credit_refused(err)
        amounts = request.form.getlist("amount")
        methods = request.form.getlist("method")
        tills = request.form.getlist("account_id")
        refs = request.form.getlist("reference")
        # Shift gate: cash going into the drawer needs an open shift ("pay
        # later" doesn't, and neither does money that never touches it).
        paying = [m for a, m in zip(amounts, methods)
                  if (a or "").strip() not in ("", "0", "0.0")]
        if _too_precise(amounts):
            db.session.rollback()
            flash(t("money.too_precise"), "danger")
            return redirect(_checkout_url(appt, patient_id))
        if paying and _shift_gate_blocked(paying):
            db.session.rollback()
            flash(t("shifts.gate_blocked"), "warning")
            return redirect(url_for("finance.cashier"))
        shift_id = _current_shift_id()
        remaining = invoice.balance
        change_total = 0.0
        took = False
        for i, (amt_raw, m) in enumerate(zip(amounts, methods)):
            pay, remaining, change = _take_payment(
                invoice, amt_raw, m, remaining, shift_id,
                account_id=_int_at(tills, i), reference=_str_at(refs, i))
            took = took or pay is not None
            change_total = round(change_total + change, 2)
        _till_notice(paying)
        invoice.recalc_status()
        ActivityLog.record("invoice.checkout", user_id=current_user.id, entity="invoice",
                           detail=invoice.invoice_number, ip_address=client_ip())
        # Paid at the desk for today's booking: the family is here.
        if credit_pay is not None:
            ActivityLog.record("credit.applied", user_id=current_user.id,
                               entity="invoice", entity_id=invoice.id,
                               detail=f"{invoice.invoice_number}:{credit_pay.amount}",
                               ip_address=client_ip())
        arrived = _arrived_on_payment(appt) if took else None
        db.session.commit()
        if arrived is not None:
            flash(t("arrival.marked"), "info")
        _post_journal_safe("invoice", invoice)
        if credit_pay is not None:
            from app.utils import patient_credit
            patient_credit.post_applied(credit_pay, user_id=current_user.id)
            flash(t("credit.applied", amount=format_money(credit_pay.amount)), "success")
        flash(t("invoices.created"), "success")
        if burned:
            flash(t("services.consumables_deducted", n=burned), "info")
        _flash_change(change_total)
        # ط-٥: the «payment done» screen with the printer, when the clinic
        # switched it on; otherwise the receipt prints and goes back, as ever.
        if Setting.get("payment_success_screen") == "1":
            return redirect(url_for("finance.invoice_paid", invoice_id=invoice.id))
        return redirect(url_for("finance.invoice_receipt", invoice_id=invoice.id, auto=1))

    lines = (_checkout_lines(appt, lang) if appt
             else _patient_checkout_lines(patient, doctor_id, lang))
    # **Why the screen can come up empty, said out loud.** Every charge this
    # visit would raise is skipped once it is already on today's invoice — so
    # a patient billed earlier today (a second appointment, or reception
    # re-opening the same one) gets a checkout with no lines, a total of zero,
    # and a confirm button that writes nothing and takes no money. Reported
    # exactly that way: *"بحصّل خلاص مش بتسمع مع إن كل الإجراءات صح"*. The
    # screen now names the invoice that already carries it.
    already = _todays_invoice(patient_id) if not lines else None
    suggested, suggested_amount = _discount_preview(patient, doctor_id, lines)
    # The doctor is already settled by the time anybody reaches the till, so
    # this splits on the server — unlike booking, where the doctor is being
    # chosen in the same form and the browser has to do it.
    from app.utils.doctor_services import split as _split_services
    _services = (Service.query.filter_by(is_active=True)
                 .order_by(Service.name).all())
    _my_services, _other_services = _split_services(
        db.session.get(User, doctor_id) if doctor_id else None, _services)
    from app.utils.vaccine_sale import as_json, sellable
    from app.blueprints.basics.routes import window as _window

    asked = (_basics.needs_completion(patient)
             or (_basics.needs_completion(patient, services_now=2)
                 if request.args.get("complete") == "1" else []))
    return render_template(
        "finance/checkout.html", appt=appt, patient=patient, lines=lines, card=card,
        **(_window(patient, _checkout_url(appt, patient_id)) if asked else {}),
        post_url=_checkout_url(appt, patient_id),
        doctor=db.session.get(User, doctor_id) if doctor_id else None,
        # The picker belongs here, on the path reception actually walks. It
        # went onto the invoice builder first, which is the screen this change
        # exists to keep them off.
        vaccine_offers_json=as_json(sellable(patient, lang)),
        vaccine_fee=_vaccine_service(),
        # Said before the work, not after it: the gate used to fire on submit,
        # throw the whole form away and redirect — with a family at the desk.
        shift_needed=_shift_gate_blocked(),
        # Money can come back out on the same screen it went in on. It used to
        # live only on the invoice view, which reception reaches by knowing an
        # invoice number.
        refundable=(_refunds_open := _refundable(patient_id)),
        refund_ctx={inv.id: _refund_ctx(inv) for inv in _refunds_open},
        refund_made=_refund_just_made(patient_id=patient_id),
        already_billed=already,
        # RECEPTION_MONEY_PLAN.md ح-٢ — what the family already owes, and what
        # it holds, said on the screen the money is taken on.
        family_owed=_family_owed(patient, exclude_id=already.id if already else None),
        credit_held=_credit_on_desk(patient_id),
        # ح-٣ — the screen opens on how this family paid last time.
        last_method=_family_last_method(patient),
        reference_methods=REFERENCE_METHODS,
        refund_needs_approval=(Setting.get("refund_approval_required", "1") != "0"
                               and not current_user.is_admin),
        services=_services,
        my_services=_my_services, other_services=_other_services,
        discounts=NamedDiscount.query.filter_by(is_active=True).order_by(NamedDiscount.name).all(),
        suggested=suggested, suggested_amount=suggested_amount,
        points=_till_points(patient),
        # Both halves of «باقة وجلسة بجلسة» on the one screen: the offers this
        # family could buy, and the balances they already have.
        package_offers=_package_offers(lang),
        patient_packages=_open_packages(patient_id),
        payment_methods=PAYMENT_METHODS,
    )


def _till_points(patient):
    """LOYALTY_PLAN.md ن-٣ — the points rewards the family can take off this
    bill, or ``None`` (points off, or nothing in reach)."""
    from app.utils import loyalty

    got = loyalty.till_offers(patient)
    return got if got and got["rewards"] else None


def _family_owed(patient, exclude_id=None, limit=10):
    """Open bills of this child and their brothers and sisters, oldest first.

    RECEPTION_MONEY_PLAN.md ح-٢. The collect screen said nothing about money
    already owed: the family paid today's visit and left with last month's
    bill still open, and nobody at the desk knew to ask. Reads the balance off
    the rows, not the stored status (see the cashier's own list).
    """
    from sqlalchemy.orm import selectinload

    ids = [patient.id]
    if patient.family_id:
        ids = [row.id for row in Patient.query.with_entities(Patient.id)
               .filter(Patient.family_id == patient.family_id).all()] or ids
    rows = (Invoice.query
            .options(selectinload(Invoice.items), selectinload(Invoice.payments),
                     selectinload(Invoice.patient))
            .filter(Invoice.patient_id.in_(ids),
                    Invoice.status.in_(["unpaid", "partial"]),
                    # Old bills: today's are the visit being collected (or
                    # the cashier's own list), and naming one here put an
                    # invoice number on a screen that has a real line to
                    # charge — the «nothing left to charge» notice's look.
                    Invoice.invoice_date < local_today())
            .order_by(Invoice.id).limit(limit * 3).all())
    rows = [i for i in rows if i.id != exclude_id and i.balance > 0.009][:limit]
    return {"rows": rows, "total": round(sum(i.balance for i in rows), 2)}


def _credit_on_desk(patient_id):
    """What the family holds on its account, when the clinic shows one."""
    from app.utils import patient_credit

    held = patient_credit.balance(patient_id)
    return held if held > 0.009 and patient_credit.shown_for(patient_id, held) else 0.0


def _package_offers(lang):
    """The packages reception may sell today, as plain rows for the picker."""
    from app.utils import packages as pkgs

    return [{
        "id": row.id,
        "service_id": row.service_id,
        "name": row.display_name(lang),
        "sessions": row.sessions,
        "price": row.price or 0,
        "per_session": row.per_session,
    } for row in pkgs.sellable(lang)]


def _open_packages(patient_id):
    """The balances this family can draw on — for the note above the lines.

    Shown even when nothing on today's bill is covered: *"عنده باقة"* is what
    reception needs to know before they quote a price, not after.
    """
    from app.utils import packages as pkgs

    return pkgs.open_for(patient_id)


def _refund_ctx(invoice):
    """Everything the refund form needs to say before the click (ر-١).

    The lines to tick, the most that can go back, whether a manager has to
    agree, how much of the doctor's share goes with it and what the drawer
    holds — worked out by the same rules the route applies, so the preview
    and the result cannot disagree.
    """
    from app.blueprints.finance.service_change_routes import _may_change
    from app.utils import refunds

    approval_on = Setting.get("refund_approval_required", "1") != "0"
    # The doctor's share is the manager's figure, not the desk's: left out of
    # the page altogether for anyone else, not merely hidden on it.
    sees = refunds.sees_doctor_share(current_user)
    by_lines = refunds.share_rule() == "lines"
    shift_id = _current_shift_id()
    shift = db.session.get(CashierShift, shift_id) if shift_id else None
    return {
        "id": invoice.id,
        "paid": round(invoice.paid or 0, 2),
        "total": round(invoice.total or 0, 2),
        "share": round(invoice.doctor_share_total or 0, 2) if sees else 0,
        "by_lines": by_lines,
        "method": refunds.original_method(invoice),
        # Each line's own doctor's share: ticked lines take theirs, not the
        # bill's (`refunds._share_of_lines`).
        "lines": [{"id": it.id, "desc": it.description, "net": round(it.net or 0, 2),
                   "share": round(it.commission_amount or 0, 2) if sees else 0}
                  for it in invoice.items if (it.net or 0) > 0],
        # Who waits: nobody when the clinic turned approval off or this is
        # the manager; otherwise a full refund always, a partial one from
        # the threshold up (`refunds.needs_approval`).
        "waits": approval_on and not current_user.is_admin,
        "under": refunds.approval_threshold(),
        "drawer": round(shift.expected_cash, 2) if shift is not None else None,
        "change_url": (url_for("finance.service_change_wizard", invoice_id=invoice.id)
                       if _may_change() else None),
        # ر-٤ — opened from «اتدفعت مرتين؟»: that line ticked and that reason
        # chosen. The desk still reads it and presses the button.
        "preset": _twice_preset(invoice),
    }


def _twice_preset(invoice):
    raw = request.args.get("twice", "")
    if not raw.isdigit():
        return None
    from app.utils import refunds

    for hit in refunds.paid_twice_for(invoice):
        if hit["line_id"] == int(raw):
            return {"line": hit["line_id"], "code": "paid_twice"}
    return None


def _drawer_short(method, amount):
    """The cash in the open drawer when it holds less than ``amount``, else
    None (ر-١). A cash refund the drawer cannot cover is money that will be
    taken from somewhere nobody wrote down; card and transfer refunds never
    touch the drawer and are not asked."""
    if method != "cash":
        return None
    shift_id = _current_shift_id()
    shift = db.session.get(CashierShift, shift_id) if shift_id else None
    if shift is None:
        return None
    held = round(shift.expected_cash, 2)
    return held if round(amount, 2) > held + 0.009 else None


def _refund_lines_picked(invoice):
    """The lines the cashier ticked, read against the invoice's own lines —
    an id from another bill is ignored, not refunded."""
    wanted = set()
    for raw in request.form.getlist("line_id"):
        try:
            wanted.add(int(raw))
        except (TypeError, ValueError):
            continue
    return [it for it in invoice.items if it.id in wanted and (it.net or 0) > 0]


def _refundable(patient_id, days=30):
    """This patient's recent invoices that money can actually come back out of.

    Refunding lived only on the invoice *view* screen, which reception reaches
    by knowing an invoice number — so the one thing a family asks for at the
    desk ("we paid for a vaccine we're not taking") sent the cashier hunting
    through a list. It belongs where the money was taken.

    Only invoices with something collected on them are offered: refunding an
    unpaid invoice is not a refund, it is a discount, and it has its own way in.
    """
    since = local_today() - timedelta(days=days)
    recent = (Invoice.query
              .filter(Invoice.patient_id == patient_id,
                      Invoice.invoice_date >= since)
              .order_by(Invoice.id.desc()).limit(20).all())
    return [inv for inv in recent if inv.paid > 0][:5]


def _discount_preview(patient, doctor_id, lines):
    """What the automatic pick *would* be for these draft lines → (disc, amount).

    The invoice doesn't exist yet on the checkout screen, but the cashier needs
    to see the discount before taking the money — not discover it on the
    printed receipt. The draft lines are priced through the same chooser, so
    what is shown is what will be applied."""
    from types import SimpleNamespace

    if patient is None or not lines:
        return None, 0
    items = []
    for line in lines:
        sid = str(line.get("service_id") or "")
        svc = db.session.get(Service, int(sid)) if sid.isdigit() else None
        try:
            gross = (float(line.get("unit_price") or 0)
                     * float(line.get("quantity") or 1))
        except (TypeError, ValueError):
            gross = 0
        items.append(SimpleNamespace(service=svc, gross=round(gross, 2),
                                     discount_value=0))
    draft = SimpleNamespace(invoice_date=local_today(), doctor_id=doctor_id,
                            items=items)
    best = _best_discount(draft, patient, doctor_id)
    return best, (_discount_worth(draft, best) if best is not None else 0)


def _chosen_discount():
    """Reception's pick on the submitted form → ``(discount, allow_auto)``.

    Three answers, not two. Blank means "work it out for me" — the system
    applies the biggest rule the patient qualifies for. ``none`` means the
    cashier looked and decided this bill carries no discount. An id is the
    cashier overruling the automatic pick, and it is honoured as chosen: they
    are standing in front of the family and we are not."""
    raw = (request.form.get("discount_id") or "").strip()
    if raw == "none":
        return None, False
    if raw.isdigit():
        disc = db.session.get(NamedDiscount, int(raw))
        if disc is not None and disc.is_active:
            return disc, False
    return None, True


def _named_discount_with_approval(invoice, disc):
    """Put a named discount on — or, where the clinic asked for it, leave it
    waiting for whoever says «موافق» (``utils/discount_approval``). True when
    it went on."""
    from app.utils import discount_approval

    before = discount_approval.before_named(invoice)
    _apply_named_discount(invoice, disc)
    req = discount_approval.hold_named(invoice, disc, current_user, before)
    if req is None:
        return True
    flash(t("discount_ok.named_sent").replace(
        "{name}", disc.display_name(getattr(g, "lang", "ar"))), "info")
    return False


def _apply_named_discount(invoice, disc):
    """Apply a named discount to lines that have no discount yet — and, when
    the discount is aimed at a category (كشف / جهاز / تطعيم…) or at one named
    service, only to those lines, so a "vaccination discount" never touches
    the exam line. One named discount per invoice: a line that already carries
    a reduction (manual, coverage, or an earlier rule) is left alone."""
    invoice.discount_id = disc.id
    invoice.discount_name = disc.display_name()
    for item in invoice.items:
        amount = _line_discount_amount(item, disc)
        if amount > 0:
            item.discount_value = amount
            item.discount_is_percent = False
            if item.service is not None:
                item.commission_amount = item.service.doctor_share(item.net, invoice.doctor)


# ------------------------------------------------------ named discounts ----
@finance_bp.route("/discounts", methods=["GET", "POST"])
@module_required(MODULE)
def discounts():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        if not name:
            flash(t("common.required") + ": " + t("discounts.name"), "danger")
            return redirect(url_for("finance.discounts"))
        row = NamedDiscount(name=name)
        _fill_discount(row)
        db.session.add(row)
        db.session.commit()
        flash(t("discounts.added"), "success")
        return redirect(url_for("finance.discounts"))

    from app.utils.client_categories import (active_categories, all_categories,
                                             discount_counts, ensure_seeded,
                                             usage_counts)
    ensure_seeded()
    return render_template(
        "finance/discounts.html",
        discounts=NamedDiscount.query.order_by(NamedDiscount.is_active.desc(),
                                               NamedDiscount.name).all(),
        # The catalogue is managed on this screen because this is where a
        # category earns its keep: "أعضاء نادي سبورتنج" exists so a discount
        # can be aimed at it.
        all_client_categories=all_categories(),
        category_usage=usage_counts(), category_discounts=discount_counts(),
        types=DISCOUNT_TYPES, categories=active_categories(),
        service_categories=SERVICE_CATEGORIES, doctors=_doctors_active(),
        services=Service.query.filter_by(is_active=True)
        .order_by(Service.name).all(),
        payers=PayerEntity.query.filter_by(is_active=True)
        .order_by(PayerEntity.name).all(),
        # "Which club" is not the same question as "who gets it". A rule that
        # names a club and shows nothing else leaves an admin unable to answer
        # the only thing they came to check — so the count of valid cards is
        # on the row, and it is a link to the names.
        member_counts=_valid_member_counts())


# ======================================= client categories (نقدي / عاملين / …)
@finance_bp.route("/client-categories/new", methods=["POST"])
@module_required(MODULE)
def client_category_new():
    """Add a client category — the thing the four fixed names had no room for."""
    from app.models import ClientCategory
    from app.utils.client_categories import ensure_seeded, make_key

    ensure_seeded()
    name = (request.form.get("name") or "").strip()
    if not name:
        flash(t("common.required") + ": " + t("categories.name"), "danger")
        return redirect(url_for("finance.discounts"))
    name_en = (request.form.get("name_en") or "").strip() or None
    from app.utils.ordering import append_order
    db.session.add(ClientCategory(
        key=make_key(name, name_en), name_ar=name, name_en=name_en,
        sort_order=append_order(ClientCategory), is_active=True,
        is_system=False))
    db.session.commit()
    flash(t("categories.added"), "success")
    return redirect(url_for("finance.discounts"))


@finance_bp.route("/client-categories/save", methods=["POST"])
@module_required(MODULE)
def client_categories_save():
    """Rename / reorder / hide the categories in one submit.

    The key is never touched — every parent row and every discount stores it,
    so renaming "عادي" to "نقدي" must move the label and nothing else.
    """
    from app.models import ClientCategory
    from app.utils.client_categories import ensure_seeded

    ensure_seeded()
    for row in ClientCategory.query.all():
        name = (request.form.get(f"name_{row.id}") or "").strip()
        if name:
            row.name_ar = name
        row.name_en = (request.form.get(f"name_en_{row.id}") or "").strip() or None
        row.is_active = bool(request.form.get(f"active_{row.id}"))
    # The order is the program's business — see app/utils/ordering. Compacting
    # it here as well keeps a list that was numbered by hand before this change
    # from staying full of gaps and ties.
    from app.utils.ordering import ordered, renumber
    renumber(ordered(ClientCategory))
    db.session.commit()
    flash(t("settings.saved"), "success")
    return redirect(url_for("finance.discounts"))


@finance_bp.route("/client-categories/<int:cat_id>/move", methods=["POST"])
@module_required(MODULE)
def client_category_move(cat_id):
    """Move one category up or down. Nobody types a sort number.

    See :mod:`app.utils.ordering` for why: typed numbers collide, so two rows
    both numbered 3 sort by their ids and the list refuses to move for a reason
    the person cannot see.
    """
    from app.models import ClientCategory
    from app.utils.ordering import move

    row = db.get_or_404(ClientCategory, cat_id)
    if move(ClientCategory, row, 1 if request.form.get("dir") == "down" else -1):
        db.session.commit()
    return redirect(url_for("finance.discounts"))


@finance_bp.route("/services/types/<int:type_id>/move", methods=["POST"])
@module_required(MODULE)
def service_type_move(type_id):
    """Move one service type up or down — same rule as the categories."""
    from app.models import ServiceType
    from app.utils.ordering import move

    row = db.get_or_404(ServiceType, type_id)
    if move(ServiceType, row, 1 if request.form.get("dir") == "down" else -1):
        db.session.commit()
    return _type_redirect()


@finance_bp.route("/services/sections/<int:section_id>/move", methods=["POST"])
@module_required(MODULE)
def invoice_section_move(section_id):
    """Move one bill section up or down — same rule as the types.

    Buttons and not a typed number: two rows given the same sort number tie,
    and the list then refuses to move for a reason nobody can see.
    """
    from app.models import InvoiceSection
    from app.utils.ordering import move

    row = db.get_or_404(InvoiceSection, section_id)
    if move(InvoiceSection, row, 1 if request.form.get("dir") == "down" else -1):
        db.session.commit()
    return _section_redirect()


@finance_bp.route("/client-categories/<int:cat_id>/delete", methods=["POST"])
@module_required(MODULE)
def client_category_delete(cat_id):
    from app.models import ClientCategory
    from app.utils.client_categories import discount_counts, usage_counts

    row = db.get_or_404(ClientCategory, cat_id)
    if row.is_system:
        flash(t("categories.is_system"), "warning")
        return redirect(url_for("finance.discounts"))
    # Reassigning silently would move families somewhere nobody chose — and
    # take their discount with them. The person deleting knows where they go.
    used = usage_counts().get(row.key, 0)
    if used:
        flash(t("categories.in_use").replace("{n}", str(used)), "danger")
        return redirect(url_for("finance.discounts"))
    aimed = discount_counts().get(row.key, 0)
    if aimed:
        flash(t("categories.has_discount").replace("{n}", str(aimed)), "danger")
        return redirect(url_for("finance.discounts"))
    db.session.delete(row)
    db.session.commit()
    flash(t("categories.deleted"), "info")
    return redirect(url_for("finance.discounts"))


def _valid_member_counts():
    """``{payer_id: how many patients hold a card that is good today}``.

    Counted in one query for the whole screen rather than per row — and
    counting only the *valid* ones, because a club with forty expired cards
    and none current gives nobody a discount, and a row saying "40" there
    would be worse than saying nothing.
    """
    from app.models import PatientCoverage

    today = local_today()
    counts = {}
    for payer_id, active, expiry in db.session.query(
            PatientCoverage.payer_id, PatientCoverage.is_active,
            PatientCoverage.expiry_date).all():
        if not active or (expiry and expiry < today):
            continue
        counts[payer_id] = counts.get(payer_id, 0) + 1
    return counts


def _fill_discount(row):
    """Read one discount's fields off the submitted form (add and edit share it)."""
    name = (request.form.get("name") or "").strip()
    if name:
        row.name = name
    row.name_en = (request.form.get("name_en") or "").strip() or None
    dtype = (request.form.get("dtype") or row.dtype or "special").strip()
    row.dtype = dtype if dtype in DISCOUNT_TYPES else "special"
    scope = (request.form.get("scope") or "all").strip()
    row.scope = scope if scope in SERVICE_CATEGORIES else "all"
    row.service_id = request.form.get("service_id", type=int) or None
    row.value = request.form.get("value", type=float) or 0
    row.is_percent = (request.form.get("unit") or "percent") == "percent"
    row.doctor_id = request.form.get("doctor_id", type=int) or None
    row.client_category = (request.form.get("client_category") or "").strip() or None
    # One offer, however many clubs honour it. Four clubs on the same terms
    # used to mean four identical rules — and four places to forget when the
    # terms change. The single column is still written when exactly one is
    # chosen, so a rule saved today reads the same to older code.
    from app.models import PayerEntity

    wanted = {int(v) for v in request.form.getlist("payer_ids") if str(v).isdigit()}
    single = request.form.get("payer_id", type=int)
    if single:
        wanted.add(single)
    row.payers = (PayerEntity.query.filter(PayerEntity.id.in_(wanted)).all()
                  if wanted else [])
    row.payer_id = next(iter(wanted)) if len(wanted) == 1 else None
    row.min_siblings = max(request.form.get("min_siblings", type=int) or 2, 2)
    row.same_doctor = bool(request.form.get("same_doctor"))
    row.family_wide = bool(request.form.get("family_wide"))
    row.auto_apply = bool(request.form.get("auto_apply"))
    row.members_only = bool(request.form.get("members_only"))
    row.start_date = _parse_date_arg("start_date")
    row.end_date = _parse_date_arg("end_date")
    return row


@finance_bp.route("/discounts/<int:discount_id>/edit", methods=["POST"])
@module_required(MODULE)
def discount_edit(discount_id):
    """Edit a discount in place — the offer changes, the rule shouldn't have to
    be deleted and retyped (and the invoices that used it keep their name)."""
    row = db.get_or_404(NamedDiscount, discount_id)
    _fill_discount(row)
    db.session.commit()
    flash(t("discounts.updated"), "success")
    return redirect(url_for("finance.discounts"))


@finance_bp.route("/discounts/<int:discount_id>/members")
@module_required(MODULE)
def discount_members(discount_id):
    """Who is on this discount, by name — the contract's members screen, for
    a discount.

    Eligibility here has always been *computed*, which is right for the common
    case and useless for the two a clinic actually runs into: "these families,
    by name", and "everyone except him". Both are lists, and a list needs a
    screen somebody can read, search, correct and hand to an accountant.
    """
    from app.models import DiscountMember

    row = db.get_or_404(NamedDiscount, discount_id)
    members = (DiscountMember.query.filter_by(discount_id=row.id)
               .join(Patient).order_by(DiscountMember.mode, Patient.full_name)
               .all())
    return render_template("finance/discount_members.html", discount=row,
                           members=members,
                           # What the rule alone would reach, so the screen can
                           # say what the list is adding to or taking from.
                           rule_reach=_discount_rule_reach(row))


def _discount_rule_reach(disc):
    """How many patients the computed rule covers, ignoring the named list.

    Shown so "12 named" can be read against "and the rule covers 340" — the
    difference between a list that tops a rule up and one that replaces it is
    the single thing somebody misreads on this screen.
    """
    from app.models import PatientCoverage

    if disc.dtype == "payer":
        ids = disc.payer_ids
        if not ids:
            return 0
        today = local_today()
        seen = set()
        for pid, patient_id, active, expiry in db.session.query(
                PatientCoverage.payer_id, PatientCoverage.patient_id,
                PatientCoverage.is_active, PatientCoverage.expiry_date).all():
            if pid in ids and active and not (expiry and expiry < today):
                seen.add(patient_id)
        return len(seen)
    if disc.dtype == "category" and disc.client_category:
        return sum(1 for p in Patient.query.filter_by(is_active=True).all()
                   if disc.client_category in p.client_categories)
    return None                 # not a countable rule (doctor / sibling / …)


@finance_bp.route("/discounts/<int:discount_id>/members/add", methods=["POST"])
@module_required(MODULE)
def discount_member_add(discount_id):
    from app.models import DiscountMember

    row = db.get_or_404(NamedDiscount, discount_id)
    patient_id = request.form.get("patient_id", type=int)
    patient = db.session.get(Patient, patient_id) if patient_id else None
    if patient is None:
        flash(t("common.not_found"), "danger")
        return redirect(url_for("finance.discount_members", discount_id=row.id))

    mode = "exclude" if request.form.get("mode") == "exclude" else "include"
    existing = DiscountMember.query.filter_by(discount_id=row.id,
                                              patient_id=patient.id).first()
    if existing is not None:
        # Adding somebody who is already there is a correction, not an error:
        # the usual reason is switching them between named and excluded.
        existing.mode = mode
        existing.note = (request.form.get("note") or "").strip() or None
    else:
        db.session.add(DiscountMember(
            discount_id=row.id, patient_id=patient.id, mode=mode,
            note=(request.form.get("note") or "").strip() or None,
            created_by=current_user.id))
    ActivityLog.record("discount.member.add", user_id=current_user.id,
                       entity="named_discount", entity_id=row.id,
                       detail=f"{mode}: {patient.full_name}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("discount_members.added"), "success")
    return redirect(url_for("finance.discount_members", discount_id=row.id))


@finance_bp.route("/discounts/members/<int:member_id>/delete", methods=["POST"])
@module_required(MODULE)
def discount_member_delete(member_id):
    from app.models import DiscountMember

    row = db.get_or_404(DiscountMember, member_id)
    discount_id = row.discount_id
    ActivityLog.record("discount.member.remove", user_id=current_user.id,
                       entity="named_discount", entity_id=discount_id,
                       detail=str(row.patient_id), ip_address=client_ip())
    db.session.delete(row)
    db.session.commit()
    flash(t("discount_members.removed"), "info")
    return redirect(url_for("finance.discount_members", discount_id=discount_id))


@finance_bp.route("/discounts/<int:discount_id>/members/export")
@module_required(MODULE)
def discount_members_export(discount_id):
    """The list as a spreadsheet — for the accountant, or for the club."""
    from io import BytesIO

    from flask import send_file
    from openpyxl import Workbook

    row = db.get_or_404(NamedDiscount, discount_id)
    from app.models import DiscountMember

    members = (DiscountMember.query.filter_by(discount_id=row.id)
               .join(Patient).order_by(DiscountMember.mode,
                                       Patient.full_name).all())
    wb = Workbook()
    ws = wb.active
    ws.title = "Members"
    ws.append([t("discount_members.col_file"), t("discount_members.col_name"),
               t("discount_members.col_mode"), t("discount_members.col_note")])
    for m in members:
        lang = getattr(g, "lang", "ar")
        ws.append([m.patient.patient_number if m.patient else "",
                   m.patient.display_name(lang) if m.patient else "",
                   t("discount_members.excluded") if m.is_exclusion
                   else t("discount_members.included"),
                   m.note or ""])
    for col in "ABCD":
        ws.column_dimensions[col].width = 26

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True, download_name=f"discount_{row.id}_members.xlsx")


@finance_bp.route("/discounts/<int:discount_id>/toggle", methods=["POST"])
@module_required(MODULE)
def discount_toggle(discount_id):
    d = db.get_or_404(NamedDiscount, discount_id)
    d.is_active = not d.is_active
    db.session.commit()
    return redirect(url_for("finance.discounts"))


@finance_bp.route("/discounts/<int:discount_id>/delete", methods=["POST"])
@module_required(MODULE)
def discount_delete(discount_id):
    d = db.get_or_404(NamedDiscount, discount_id)
    db.session.delete(d)
    db.session.commit()
    flash(t("discounts.deleted"), "info")
    return redirect(url_for("finance.discounts"))


def _parse_date_arg(name):
    raw = (request.form.get(name) or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


@finance_bp.route("/invoices/<int:invoice_id>")
@cashier_access
def invoice_view(invoice_id):
    from app.utils import invoice_signoff as _review

    invoice = db.get_or_404(Invoice, invoice_id)
    return render_template(
        "finance/invoice_view.html", invoice=invoice, methods=PAYMENT_METHODS,
        # «خصم مستني موافقة» on the lines that wait (`utils/discount_approval`).
        discount_waiting=_discount_waiting(invoice),
        discount_waiting_named=_discount_waiting_named(invoice),
        reference_methods=REFERENCE_METHODS,
        payment_screen=Setting.get("payment_success_screen") == "1",
        refund_ctx=_refund_ctx(invoice) if (invoice.paid or 0) > 0 else None,
        refund_made=_refund_just_made(invoice=invoice),
        paid_twice=_paid_twice(invoice),
        last_method=(_family_last_method(invoice.patient)
                     if invoice.patient is not None and invoice.balance > 0 else "cash"),
        tills=_till_choices(),
        services_active=Service.query.filter_by(is_active=True).order_by(Service.name).all(),
        payers=PayerEntity.query.filter_by(is_active=True).order_by(PayerEntity.name).all(),
        doctors=_doctors_active(),
        # What has been done to this bill, so an accountant reviewing the month
        # can see a correction rather than only its result.
        history=invoice_history(invoice.id),
        period_open=not _period_blocked(invoice.invoice_date, flash_it=False),
        # Where this bill stands with accounts, and whether it is even one
        # they audit — a clinic that asks for no review never sees the card.
        # Signing off is the admin's; sending it to them is anybody's, which
        # is the ward coordinator saying «the bill is complete».
        review_needed=_review.needs_review(invoice),
        review_state=_review.state(invoice),
        may_review=_review.may_sign_off(current_user),
        # The summary a family reads first, over the detail they open when
        # one of its numbers looks wrong. Both are the same lines: the totals
        # here are their own nets added up, never a second figure.
        **_bill_shape(invoice),
        **_online_pay_card(invoice),
        # Services changed on this bill, each with its voucher number — on
        # the screen and on the A4 print (MONEY_SAFETY_PLAN.md ف-٨).
        service_changes=_service_changes(invoice),
        may_change_service=(current_user.is_admin
                            or current_user.can("service_change")),
        **_credit_card(invoice),
    )


def _credit_card(invoice):
    """What the family holds on their own account, for the bill's screen."""
    from app.utils import patient_credit

    if invoice.patient_id is None:
        return {"credit_held": 0.0, "credit_shown": False}
    held = patient_credit.balance(invoice.patient_id)
    return {"credit_held": held,
            "credit_shown": patient_credit.shown_for(invoice.patient_id, held)}


def _service_changes(invoice):
    from app.models import ServiceChange

    return (ServiceChange.query.filter_by(invoice_id=invoice.id)
            .order_by(ServiceChange.id).all())


def _online_pay_card(invoice):
    """The gateways this clinic switched on, and the links already made for
    this bill. Nothing at all when no gateway is on — the usual case — so the
    screen is the one it always was."""
    from app.models import OnlinePayment
    from app.utils import gateways
    from app.utils.whatsapp import (DEFAULT_COUNTRY_CODE, normalize_phone,
                                    wa_link)

    rows = (OnlinePayment.query.filter_by(invoice_id=invoice.id)
            .order_by(OnlinePayment.id.desc()).all())
    on = gateways.enabled()
    labels = {name: cls.label_en if getattr(g, "lang", "ar") == "en"
              else cls.label_ar
              for name, cls in gateways.available().items()}
    phone = invoice.patient.contact_phone if invoice.patient else None
    country = Setting.get("wa_country_code", DEFAULT_COUNTRY_CODE)
    whatsapp = {}
    for row in rows:
        target = row.checkout_url or row.pay_code
        if row.is_open and target and phone:
            whatsapp[row.id] = wa_link(
                normalize_phone(phone, country),
                t("online_pay.wa_text", amount=format_money(row.amount),
                  link=target, reference=row.reference))
    return {"online_gateways": on, "online_payments": rows,
            "online_labels": labels, "online_whatsapp": whatsapp}


@finance_bp.route("/invoices/<int:invoice_id>/pay-link", methods=["POST"])
@cashier_access
def invoice_pay_link(invoice_id):
    """Ask a gateway for a way to pay what is left on this bill.

    What comes back is a link or a code for the family — **not** a payment.
    The bill changes only when the gateway itself confirms, at its webhook
    (``online_pay.receive``)."""
    from app.utils import gateways, online_pay, wa_connect

    invoice = db.get_or_404(Invoice, invoice_id)
    back = redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    name = (request.form.get("provider") or "").strip()
    gateway = next((g for g in gateways.enabled() if g.name == name), None)
    if gateway is None:
        flash(t("online_pay.no_gateway"), "danger")
        return back
    base = wa_connect.base_url()
    if not base:
        # The gateway has to reach us, and the family's phone has to come
        # back to us: an address on the clinic's own network is neither.
        flash(t("online_pay.no_public_address"), "danger")
        return back
    try:
        row = online_pay.ask(
            invoice, gateway, current_user.id,
            return_url=lambda r: base + url_for(
                "webhooks.pay_back", name=gateway.name, reference=r.reference),
            notify_url=lambda r: base + url_for(
                "webhooks.pay_notify", name=gateway.name))
    except ValueError:
        flash(t("online_pay.nothing_owed"), "info")
        return back
    if row.status == "failed":
        flash(t("online_pay.gateway_refused", reason=row.error or ""),
              "danger")
    else:
        flash(t("online_pay.link_made"), "success")
    return back


def _bill_shape(invoice):
    """The sectioned summary and whether the detail is worth dating.

    **Reads, and does not seed.** The first version called
    ``ensure_seeded()`` here, copying the services screen — and a mutation
    test showed every check still passing without it, which was the honest
    answer: the summary draws from the built-in fallback perfectly well, and
    filling a clinic's catalogue as a side effect of *looking at a bill* is a
    write on a read path. Seeding belongs where somebody opened the screen to
    edit the list.
    """
    from app.utils import invoice_totals

    lang = getattr(g, "lang", "ar")
    return {
        "sections": invoice_totals.by_section(invoice, lang),
        "by_day": invoice_totals.by_day,
        "spans_days": invoice_totals.spans_days(invoice),
    }


@finance_bp.route("/invoices/<int:invoice_id>/receipt")
@cashier_access
def invoice_receipt(invoice_id):
    """Compact 80mm thermal receipt — clinic logo on top, PediaPro mark below,
    plus an admin-configurable footer line."""
    from app.models import Setting

    invoice = db.get_or_404(Invoice, invoice_id)
    # When reception reaches the receipt straight after checkout (auto=1), the
    # screen auto-prints and then returns to the appointments board — so it
    # behaves like a print-and-close popup.
    back_url = url_for("appointments.index") if request.args.get("auto") else None
    # ط-٥: printed from the «payment done» screen in a hidden frame
    # (embed=1) — the slip alone, no feed on screen, no buttons, no return.
    embed = request.args.get("embed") == "1"
    # ط-٢: the invoice number is printed as a barcode under the receipt
    # (``_receipt_bits.barcode``), so scanning the slip opens the bill.
    return render_template(
        "finance/receipt_thermal.html", invoice=invoice,
        back_url=None if embed else back_url, embed=embed,
        thermal_footer=(Setting.get("thermal_footer_text") or "").strip(),
    )


@finance_bp.route("/invoices/<int:invoice_id>/paid")
@cashier_access
def invoice_paid(invoice_id):
    """ط-٥ (RECEIPT_PLAN.md) — «payment done», with the receipt printing out
    of a printer on screen (``_receipt_print.html``). Reached after checkout
    when the clinic switched it on, and from the invoice itself."""
    invoice = db.get_or_404(Invoice, invoice_id)
    items = [{"name": it.description, "price": it.net} for it in invoice.items]
    if invoice.balance <= 0 and invoice.paid > 0:
        status_label = t("receipt.paid_full")
    elif invoice.balance > 0:
        status_label = f"{t('receipt.owes')} {format_money(invoice.balance)}"
    else:
        status_label = ""
    return render_template("finance/invoice_paid.html", invoice=invoice,
                           items=items, status_label=status_label)


def refund_whatsapp(pay):
    """The parents' WhatsApp link telling them what came back (ر-٢), or None
    when the bill has no phone to send it to."""
    from app.utils.whatsapp import DEFAULT_COUNTRY_CODE, normalize_phone, wa_link

    invoice = pay.invoice
    patient = invoice.patient if invoice is not None else None
    phone = patient.contact_phone if patient is not None else None
    if not phone:
        return None
    number = normalize_phone(phone, Setting.get("wa_country_code", DEFAULT_COUNTRY_CODE))
    if not number:
        return None
    lang = getattr(g, "lang", "ar")
    clinic = ((Setting.get("clinic_name_ar") if lang == "ar" else None)
              or Setting.get("clinic_name") or "")
    return wa_link(number, t(
        "refunds.wa_text", clinic=clinic, amount=format_money(pay.amount),
        number=invoice.invoice_number, child=patient.display_name(lang),
        method=t("payment_methods." + pay.method),
        date=pay.paid_at.strftime("%Y-%m-%d")))


def _refund_just_made(invoice=None, patient_id=None):
    """The refund this person has just made, once (ر-٢).

    A refund stores its payment in the session; the screen it lands on shows
    it with the receipt and the WhatsApp button, and only there — another
    invoice's page, or the same one opened again later, says nothing.
    """
    pay_id = session.pop("refund_receipt", None)
    if not pay_id:
        return None
    pay = db.session.get(Payment, pay_id)
    if pay is None or pay.kind != "refund":
        return None
    if invoice is not None and pay.invoice_id != invoice.id:
        return None
    if patient_id is not None and (pay.invoice is None or pay.invoice.patient_id != patient_id):
        return None
    return {"pay": pay, "whatsapp": refund_whatsapp(pay)}


@finance_bp.route("/refunds/<int:payment_id>/receipt")
@cashier_access
def refund_receipt(payment_id):
    """The family's paper for money handed back (ر-٢) — 80mm by default,
    ``?size=a5`` for a normal page with a line for the parent to sign."""
    pay = db.get_or_404(Payment, payment_id)
    if pay.kind != "refund":
        abort(404)
    return render_template(
        "finance/refund_receipt.html", pay=pay, invoice=pay.invoice,
        size="a5" if request.args.get("size") == "a5" else "thermal",
        whatsapp=refund_whatsapp(pay),
        thermal_footer=(Setting.get("thermal_footer_text") or "").strip())


@finance_bp.route("/invoices/<int:invoice_id>/payment", methods=["POST"])
@cashier_access
@once_per_form
def invoice_payment(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    # One invoice can be settled with several methods at once (e.g. 500 cash +
    # 1000 card + 500 instapay). The form submits parallel amount[]/method[]
    # lists; a single quick-pay is just a one-element list.
    # A closed accounting period is a harder rule than the shift gate, so it
    # is checked first — the cashier gets the real reason, not "open a shift".
    if _period_blocked(invoice.invoice_date):
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    amounts = request.form.getlist("amount")
    methods = request.form.getlist("method")
    tills = request.form.getlist("account_id")
    refs = request.form.getlist("reference")
    if _too_precise(amounts):
        flash(t("money.too_precise"), "danger")
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    # Shift gate: cash only enters the drawer inside an open shift. Other
    # methods never touch it, so refusing them here would be refusing money
    # for no reason.
    if _shift_gate_blocked([m for a, m in zip(amounts, methods)
                            if (a or "").strip() not in ("", "0", "0.0")]):
        flash(t("shifts.gate_blocked"), "warning")
        return redirect(url_for("finance.cashier"))
    notes = (request.form.get("notes") or "").strip() or None
    added = 0.0
    new_payments = []
    shift_id = _current_shift_id()
    # Never accept more than the open balance: a double click or a stale form
    # can otherwise pay the same invoice twice (negative balance). The bill is
    # held first, so two cashiers at once take turns and the second reads
    # what the first collected (`utils/holds`).
    from app.utils import holds

    holds.bill(invoice)
    remaining = invoice.balance
    if remaining <= 0:
        flash(t("invoices.already_settled"), "warning")
        return redirect(url_for("finance.cashier")
                        if (request.form.get("next") or "") == "cashier"
                        else url_for("finance.invoice_view", invoice_id=invoice.id))
    change_total = 0.0
    for i, (amt_raw, m) in enumerate(zip(amounts, methods)):
        pay, remaining, change = _take_payment(
            invoice, amt_raw, m, remaining, shift_id, notes=notes,
            account_id=_int_at(tills, i), reference=_str_at(refs, i))
        change_total = round(change_total + change, 2)
        if pay is not None:
            new_payments.append(pay)
            added += pay.amount
    if added <= 0:
        flash(t("invoices.bad_amount"), "danger")
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    invoice.recalc_status()
    ActivityLog.record("invoice.payment", user_id=current_user.id, entity="invoice",
                       detail=f"{invoice.invoice_number}:{round(added, 2)}",
                       ip_address=client_ip())
    # Paid at the desk for today's booking: the family is here.
    from app.models import Appointment

    arrived = _arrived_on_payment(
        db.session.get(Appointment, invoice.appointment_id)
        if invoice.appointment_id else None)
    db.session.commit()
    if arrived is not None:
        flash(t("arrival.marked"), "info")
    for pay in new_payments:
        _post_journal_safe("payment", pay)
    flash(t("invoices.payment_added"), "success")
    _till_notice([p.method for p in new_payments])
    _flash_change(change_total)
    if (request.form.get("next") or "") == "cashier":
        return redirect(url_for("finance.cashier"))
    return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))


def _after_refund(invoice):
    """Where a refund puts you back: the screen you started it from.

    A refund taken at the desk used to land on the invoice view, which is a
    different screen from the one the cashier was working on — with the family
    still standing there. Whoever asked for the refund says where they were.
    """
    where = (request.form.get("next") or "").strip()
    if where == "cashier":
        return url_for("finance.cashier")
    if where == "collect" and invoice.patient_id:
        return url_for("finance.collect", patient_id=invoice.patient_id)
    return url_for("finance.invoice_view", invoice_id=invoice.id)


@finance_bp.route("/invoices/<int:invoice_id>/refund", methods=["POST"])
@cashier_access
@once_per_form
def invoice_refund(invoice_id):
    """Return money to the patient (e.g. an exam re-billed as a consultation)
    and reconcile the cashier drawer.

    Reached by anyone who works the till, not only the finance module. It was
    ``module_required("finance")``, which reception does not have — they hold
    the ``cashier`` capability — so the whole approval workflow below was
    unreachable for the only people a family ever asks for their money back.
    They could not even *file* a request.

    The gate that matters is untouched and is two lines down: unless the clinic
    has explicitly turned ``refund_approval_required`` off, a non-admin's
    refund becomes a request a manager must approve, and no cash moves. A
    clinic that turns that setting off has said cashiers may refund, and now
    they can — that is the one behaviour this widens, and it is the behaviour
    the setting is named after.
    """
    from app.models import RefundRequest, Setting

    invoice = db.get_or_404(Invoice, invoice_id)
    from app.utils import money

    # ر-١ — ticked lines decide the figure: their net, capped at what was
    # collected. The typed amount is only read when nothing is ticked.
    picked = _refund_lines_picked(invoice)
    try:
        amount = money.parse_amount(request.form.get("amount"))
    except money.MoneyError as exc:
        if str(exc) == "too_precise" and not picked:
            flash(t("money.too_precise"), "danger")
            return redirect(_after_refund(invoice))
        amount = None
    if picked:
        amount = round(min(sum(it.net for it in picked), invoice.paid or 0), 2)
    from app.utils import refunds as _refunds

    code = (request.form.get("reason_code") or "").strip()
    note = (request.form.get("notes") or "").strip()
    if code == "other" and not note:
        flash(t("refunds.other_needs_words"), "danger")
        return redirect(_after_refund(invoice))
    reason = _refunds.reason_text(code, note, [it.description for it in picked])
    # The refusals go back the same way as the success. A cashier told "bad
    # amount" and then dumped on a screen they did not open has lost the family
    # they were serving as well as the typo.
    if not amount or amount <= 0:
        flash(t("invoices.bad_amount"), "danger")
        return redirect(_after_refund(invoice))
    if _period_blocked(invoice.invoice_date):
        return redirect(_after_refund(invoice))

    # F4 approval workflow: unless the setting is off, only admins refund
    # directly — everyone else files a request a manager must approve.
    from app.utils import refunds

    if refunds.needs_approval(invoice, amount, current_user):
        method = (request.form.get("method") or "cash").strip()
        db.session.add(RefundRequest(
            invoice_id=invoice.id, amount=round(min(amount, invoice.paid), 2),
            method=method if method in PAYMENT_METHODS else "cash",
            reason=reason,
            line_ids=",".join(str(it.id) for it in picked) or None,
            requested_by=current_user.id))
        ActivityLog.record("refund.request", user_id=current_user.id,
                           entity="invoice", detail=invoice.invoice_number,
                           ip_address=client_ip())
        db.session.commit()
        flash(t("refunds.request_sent"), "info")
        return redirect(_after_refund(invoice))
    # Held first, so a second refund at the same moment is measured against
    # what the first gave back (`utils/holds`).
    from app.utils import holds

    holds.bill(invoice)
    if amount > invoice.paid:  # can't refund more than was actually collected
        amount = invoice.paid
    if amount <= 0:
        db.session.rollback()
        flash(t("refunds.nothing_left"), "warning")
        return redirect(_after_refund(invoice))
    method = (request.form.get("method") or "cash").strip()
    held = _drawer_short(method, amount)
    if held is not None:
        db.session.rollback()
        flash(t("refunds.drawer_short", held=format_money(held)), "danger")
        return redirect(_after_refund(invoice))
    refund_pay, _scope, closed = _post_refund(
        invoice, amount, method, reason,
        user_id=current_user.id, lines=picked or None)
    ActivityLog.record("invoice.refund", user_id=current_user.id, entity="invoice",
                       detail=f"{invoice.invoice_number}:-{amount}", ip_address=client_ip())
    db.session.commit()
    session["refund_receipt"] = refund_pay.id
    if closed:
        flash(t("refunds.invoice_closed", number=invoice.invoice_number), "info")
    _post_journal_safe("payment", refund_pay)
    flash(t("invoices.refund_added"), "success")
    return redirect(_after_refund(invoice))


# ---------------------------------------------------------------------------
# The patient's own account — deposits, a stay paid ahead, what is left over
# ---------------------------------------------------------------------------
def _credit_back(patient_id, invoice=None):
    """Back to the screen the desk started from: the stay, the bill, or the
    account itself. Chosen from a fixed list, never a posted address."""
    where = (request.form.get("next") or "").strip()
    if where.startswith("admission:"):
        try:
            return url_for("beds.admission", admission_id=int(where.split(":", 1)[1]))
        except (TypeError, ValueError):
            pass
    if where == "invoice" and invoice is not None:
        return url_for("finance.invoice_view", invoice_id=invoice.id)
    return url_for("finance.patient_account", patient_id=patient_id)


def _credit_refused(err):
    flash(t("credit.err_" + str(err)), "danger")


@finance_bp.route("/patient/<int:patient_id>/account")
@cashier_access
def patient_account(patient_id):
    """What the clinic holds for this family, line by line, and the bills it
    can pay."""
    from app.utils import patient_credit

    patient = db.get_or_404(Patient, patient_id)
    held = patient_credit.balance(patient.id)
    open_bills = [i for i in (Invoice.query.filter_by(patient_id=patient.id)
                              .filter(Invoice.status != "refunded")
                              .order_by(Invoice.invoice_date.desc(),
                                        Invoice.id.desc()).all())
                  if i.balance > 0]
    return render_template(
        "finance/patient_account.html", patient=patient, held=held,
        rows=patient_credit.rows(patient.id), open_bills=open_bills,
        methods=PAYMENT_METHODS, tills=_till_choices(),
        enabled=patient_credit.enabled())


@finance_bp.route("/patient/<int:patient_id>/account/take", methods=["POST"])
@cashier_access
@once_per_form
def credit_take(patient_id):
    """Money received on the family's account — a deposit before a stay, a
    payment ahead of a plan."""
    from app.utils import patient_credit
    from app.utils.clock import local_today

    patient = db.get_or_404(Patient, patient_id)
    back = redirect(_credit_back(patient.id))
    if _period_blocked(local_today()):
        return back
    method = (request.form.get("method") or "cash").strip()
    if _shift_gate_blocked([method]):
        flash(t("shifts.gate_blocked"), "warning")
        return back
    admission_id = request.form.get("admission_id", type=int)
    if admission_id:
        from app.models import Admission

        stay = db.session.get(Admission, admission_id)
        admission_id = stay.id if stay is not None \
            and stay.patient_id == patient.id else None
    till = _till_for(method, request.form.get("account_id", type=int))
    try:
        row = patient_credit.take(
            patient, request.form.get("amount"), method, current_user,
            shift_id=_current_shift_id(),
            account_id=till.id if till else None, admission_id=admission_id,
            note=request.form.get("note"))
    except patient_credit.CreditError as err:
        db.session.rollback()
        _credit_refused(err)
        return back
    ActivityLog.record("credit.in", user_id=current_user.id, entity="patient",
                       entity_id=patient.id, detail=f"{row.amount}",
                       ip_address=client_ip())
    db.session.commit()
    patient_credit.post(row, user_id=current_user.id)
    flash(t("credit.taken", amount=format_money(row.amount)), "success")
    _till_notice([method])
    return back


@finance_bp.route("/invoices/<int:invoice_id>/from-credit", methods=["POST"])
@cashier_access
def invoice_from_credit(invoice_id):
    """Pay this bill from what the family holds."""
    from app.utils import patient_credit

    invoice = db.get_or_404(Invoice, invoice_id)
    back = redirect(_credit_back(invoice.patient_id, invoice))
    if _period_blocked(invoice.invoice_date):
        return back
    try:
        payment = patient_credit.apply_to(
            invoice, (request.form.get("amount") or "").strip() or None,
            current_user)
    except patient_credit.CreditError as err:
        db.session.rollback()
        _credit_refused(err)
        return back
    ActivityLog.record("credit.applied", user_id=current_user.id,
                       entity="invoice", entity_id=invoice.id,
                       detail=f"{invoice.invoice_number}:{payment.amount}",
                       ip_address=client_ip())
    db.session.commit()
    patient_credit.post_applied(payment, user_id=current_user.id)
    flash(t("credit.applied", amount=format_money(payment.amount)), "success")
    return back


@finance_bp.route("/patient/<int:patient_id>/account/give-back", methods=["POST"])
@cashier_access
@once_per_form
def credit_give_back(patient_id):
    """Hand back what is left. The same rule as a refund on a bill: unless
    the clinic turned the sign-off off, it is a manager's to do."""
    from app.utils import patient_credit
    from app.utils.clock import local_today

    patient = db.get_or_404(Patient, patient_id)
    back = redirect(_credit_back(patient.id))
    if Setting.get("refund_approval_required", "1") != "0" \
            and not current_user.is_admin:
        _credit_refused("needs_manager")
        return back
    if _period_blocked(local_today()):
        return back
    method = (request.form.get("method") or "cash").strip()
    if _shift_gate_blocked([method]):
        flash(t("shifts.gate_blocked"), "warning")
        return back
    till = _till_for(method, request.form.get("account_id", type=int))
    try:
        row = patient_credit.give_back(
            patient, request.form.get("amount"), method, current_user,
            shift_id=_current_shift_id(),
            account_id=till.id if till else None,
            note=request.form.get("note"))
    except patient_credit.CreditError as err:
        db.session.rollback()
        _credit_refused(err)
        return back
    ActivityLog.record("credit.refund", user_id=current_user.id,
                       entity="patient", entity_id=patient.id,
                       detail=f"-{row.amount}", ip_address=client_ip())
    db.session.commit()
    patient_credit.post(row, user_id=current_user.id)
    flash(t("credit.given_back", amount=format_money(row.amount)), "success")
    return back


@finance_bp.route("/invoices/<int:invoice_id>/item/add", methods=["POST"])
@cashier_access
def invoice_item_add(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    if _period_blocked(invoice.invoice_date):
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    item = _add_item_from_form(invoice)
    if item is None:
        flash(t("invoices.need_item"), "warning")
    else:
        invoice.items.append(item)
        db.session.flush()
        waits = _discount_waits(item, invoice, (0, False))
        invoice.recalc_status()
        deducted = _deduct_service_consumables(item, invoice)
        _log_invoice_change(invoice, "item_add",
                            f"+ {item.description} × {item.quantity} "
                            f"@ {item.unit_price}")
        db.session.commit()
        flash(t("invoices.item_added"), "success")
        if waits:
            _discount_sent(waits)
        if deducted:
            flash(t("services.consumables_deducted", n=deducted), "info")
    return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))


@finance_bp.route("/invoices/<int:invoice_id>/item/<int:item_id>/delete", methods=["POST"])
@cashier_access
def invoice_item_delete(invoice_id, item_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    if _period_blocked(invoice.invoice_date):
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    item = db.session.get(InvoiceItem, item_id)
    if item and item.invoice_id == invoice.id:
        # Said before the row is gone: afterwards there is nothing left to
        # describe, and "a line was removed" is not a reviewable statement.
        _log_invoice_change(invoice, "item_delete",
                            f"- {item.description} × {item.quantity} "
                            f"@ {item.unit_price}")
        db.session.delete(item)
        db.session.flush()
        invoice.recalc_status()
        db.session.commit()
        flash(t("invoices.item_removed"), "info")
    return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))


@finance_bp.route("/invoices/<int:invoice_id>/item/<int:item_id>/edit", methods=["POST"])
@cashier_access
def invoice_item_edit(invoice_id, item_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    if _period_blocked(invoice.invoice_date):
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    item = db.session.get(InvoiceItem, item_id)
    if not item or item.invoice_id != invoice.id:
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))

    before = _line_state(item)
    was = (item.discount_value or 0, bool(item.discount_is_percent))
    was_amount = item.discount_amount or 0
    desc = (request.form.get("description") or "").strip()
    price = request.form.get("unit_price", type=float)
    if desc:
        item.description = desc
    if price is not None:
        item.unit_price = price
    item.quantity = request.form.get("quantity", type=int) or 1
    item.discount_value = request.form.get("discount_value", type=float) or 0
    item.discount_is_percent = bool(request.form.get("discount_is_percent"))
    # A bigger discount than the desk may give alone waits for a manager
    # (`utils/discount_approval`); the line keeps the discount it had.
    waits = None
    if (item.discount_amount or 0) > was_amount + 0.004:
        waits = _discount_waits(item, invoice, was)
    # Both sides of the change. "The price was edited" tells an accountant
    # nothing; "200 → 150" is the thing they are checking.
    after = _line_state(item)
    if after != before:
        _log_invoice_change(invoice, "item_edit", f"{before} → {after}")
    # Refresh the doctor-commission snapshot for the new net.
    if item.service is not None:
        item.commission_amount = item.service.doctor_share(item.net, invoice.doctor)
    invoice.recalc_status()
    db.session.commit()
    flash(t("invoices.item_updated"), "success")
    if waits:
        _discount_sent(waits)
    return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))


def _discount_waiting_named(invoice):
    try:
        from app.utils import discount_approval

        return discount_approval.waiting_named(invoice)
    except Exception:  # noqa: BLE001 — the bill opens whatever this says
        return []


def _discount_waiting(invoice):
    try:
        from app.utils import discount_approval

        return discount_approval.waiting_on(invoice)
    except Exception:  # noqa: BLE001 — the bill opens whatever this says
        return {}


def _discount_waits(item, invoice, before):
    """Leave a discount past what the desk may give waiting for a manager.
    Returns the request, or ``None`` when it goes on the line now."""
    from app.utils import discount_approval

    if not discount_approval.needs(current_user, item):
        return None
    from app.models import DiscountRequest

    # A newer ask for the same line replaces the one still waiting.
    DiscountRequest.query.filter_by(item_id=item.id, status="pending").delete()
    req = discount_approval.hold(item, invoice, current_user, before)
    if item.service is not None:
        item.commission_amount = item.service.doctor_share(item.net, invoice.doctor)
    return req


def _discount_sent(req):
    from app.utils import notifications

    notifications.invalidate()
    flash(t("discount_ok.sent", amount=format_money(req.amount)), "info")


@finance_bp.route("/invoices/<int:invoice_id>/edit", methods=["POST"])
@cashier_access
def invoice_edit(invoice_id):
    """Edit invoice header fields (patient, doctor, payer, date, notes)."""
    invoice = db.get_or_404(Invoice, invoice_id)
    if _period_blocked(invoice.invoice_date):
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    moved_to = _parse_date_arg2(request.form.get("invoice_date"))
    if moved_to and _period_blocked(moved_to):
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    patient = db.session.get(Patient, request.form.get("patient_id", type=int))
    if patient is not None:
        invoice.patient_id = patient.id
    invoice.doctor_id = request.form.get("doctor_id", type=int) or None
    invoice.payer_id = request.form.get("payer_id", type=int) or None
    invoice.notes = (request.form.get("notes") or "").strip() or None
    raw_date = (request.form.get("invoice_date") or "").strip()
    if raw_date:
        try:
            invoice.invoice_date = datetime.strptime(raw_date, "%Y-%m-%d").date()
        except ValueError:
            pass
    # Re-snapshot commissions against the (possibly new) doctor.
    for item in invoice.items:
        if item.service is not None:
            item.commission_amount = item.service.doctor_share(item.net, invoice.doctor)
    invoice.recalc_status()
    ActivityLog.record("invoice.edit", user_id=current_user.id, entity="invoice",
                       detail=invoice.invoice_number, ip_address=client_ip())
    db.session.commit()
    flash(t("invoices.updated"), "success")
    return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))


# Invoices are never deleted (financial integrity + audit trail). A billing
# mistake is corrected with a refund, not a deletion.


# =======================================================================
# Payer entities & discount claims
# =======================================================================
# ================================================ accounting periods =======
@finance_bp.route("/periods", methods=["GET", "POST"])
@module_required(MODULE)
def periods():
    """The books: which periods are open and which are closed.

    Four granularities, because clinics hand over at different rhythms — the
    month, the quarter, the half, the full year. Closing any of them is an
    admin's decision and it is what makes a printed report permanent: money can
    no longer be written inside it."""
    from flask import abort

    from app.models import AccountingPeriod
    from app.utils.periods import (KINDS, close_period, count_periods,
                                   generate_periods, reopen_period,
                                   selectable_years, valid_year)

    # Typed, not picked from a closed list. The suggestions cover the years a
    # clinic wants nine times out of ten; a clinic entering 2019's books, or
    # opening 2030, was previously told no by a dropdown with nothing on the
    # screen explaining why.
    year = valid_year(request.values.get("year"))
    if request.method == "POST":
        action = (request.form.get("action") or "").strip()
        if action == "generate":
            kind = (request.form.get("kind") or "month").strip()
            if kind not in KINDS:
                kind = "month"
            before = count_periods(year, kind)
            made = generate_periods(year, kind, getattr(g, "lang", "ar"))
            db.session.commit()
            if made:
                flash(t("periods.generated").replace("{n}", str(made)), "success")
            else:
                # Creating is idempotent, so pressing twice is harmless — but
                # "0 created" reported as success reads as a failure nobody can
                # explain. Say which year and which kind already exist.
                flash(t("periods.already_there")
                      .replace("{n}", str(before))
                      .replace("{y}", str(year)), "warning")
            return redirect(url_for("finance.periods", year=year))
        if not current_user.is_admin:
            abort(403)          # closing/reopening the books is admin-only
        period = db.session.get(AccountingPeriod,
                                request.form.get("period_id", type=int))
        if period is None:
            flash(t("common.not_found"), "danger")
            return redirect(url_for("finance.periods", year=year))
        if action == "close":
            close_period(period, current_user.id)
            ActivityLog.record("period.close", user_id=current_user.id,
                               entity="accounting_period", entity_id=period.id,
                               detail=period.name, ip_address=client_ip())
            flash(t("periods.closed_ok").replace("{name}", period.name), "success")
        elif action == "reopen":
            reopen_period(period, current_user.id)
            ActivityLog.record("period.reopen", user_id=current_user.id,
                               entity="accounting_period", entity_id=period.id,
                               detail=period.name, ip_address=client_ip())
            flash(t("periods.reopened_ok").replace("{name}", period.name), "warning")
        db.session.commit()
        return redirect(url_for("finance.periods", year=year))

    query = (AccountingPeriod.query
             .filter(db.extract("year", AccountingPeriod.start_date) == year))
    # Filters, because a year now holds up to nineteen periods across four
    # granularities and an accountant looking for "the closed quarters" should
    # not be reading a wall.
    kind = (request.args.get("kind") or "").strip()
    if kind in KINDS:
        query = query.filter(AccountingPeriod.kind == kind)
    status = (request.args.get("status") or "").strip()
    if status in ("open", "closed"):
        query = query.filter(AccountingPeriod.status == status)
    needle = (request.args.get("q") or "").strip()
    if needle:
        query = query.filter(AccountingPeriod.name.ilike(f"%{needle}%"))
    rows = query.order_by(AccountingPeriod.start_date,
                          AccountingPeriod.end_date).all()
    totals = {}
    for p in rows:
        invoices = Invoice.query.filter(
            Invoice.invoice_date >= p.start_date,
            Invoice.invoice_date <= p.end_date).all()
        totals[p.id] = {
            "billed": round(sum(i.total for i in invoices), 2),
            "collected": round(sum(i.paid for i in invoices), 2),
            "count": len(invoices),
        }
    from app.utils import open_month_trail

    changes = {p.id: open_month_trail.for_period(p) for p in rows if not p.is_closed}
    return render_template("finance/periods.html", periods=rows, year=year,
                           years=selectable_years(), totals=totals, kinds=KINDS,
                           f_kind=kind, f_status=status, f_q=needle,
                           # How many changes each open period's entries had
                           # while open — read before closing it.
                           changes=changes, today=local_today())


@finance_bp.route("/payers", methods=["GET", "POST"])
@module_required(MODULE)
def payers():
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        if not name:
            flash(t("common.required") + ": " + t("claims.entity_name"), "danger")
            return redirect(url_for("finance.payers"))
        from app.utils.payer_types import ensure_seeded, valid_key

        ensure_seeded()
        etype = (request.form.get("entity_type") or "club").strip()
        db.session.add(PayerEntity(
            name=name,
            name_en=(request.form.get("name_en") or "").strip() or None,
            entity_type=etype if valid_key(etype) else "club",
            discount_percent=request.form.get("discount_percent", type=float) or 0,
            contact_person=(request.form.get("contact_person") or "").strip() or None,
            phone=(request.form.get("phone") or "").strip() or None,
            email=(request.form.get("email") or "").strip() or None,
            address=(request.form.get("address") or "").strip() or None,
        ))
        db.session.commit()
        flash(t("claims.entity_added"), "success")
        return redirect(url_for("finance.payers"))

    from app.utils.payer_types import active_types, ensure_seeded, usage_counts
    from app.utils.pricing import cash_payer, ensure_cash_contract

    ensure_seeded()
    renewed = ensure_cash_contract()
    if renewed is not None:
        flash(t("contracts.cash_renewed")
              .replace("{from}", str(renewed.start_date))
              .replace("{to}", str(renewed.end_date)), "info")

    return render_template(
        "finance/payers.html",
        payers=PayerEntity.query.order_by(PayerEntity.name).all(),
        # The clinic's own list now, not six names fixed in the code.
        types=active_types(), all_types=_all_payer_types(),
        type_usage=usage_counts(),
        coverage_types=COVERAGE_TYPES,
        services=Service.query.filter_by(is_active=True).order_by(Service.name).all(),
        cash_payer=cash_payer(),
        # How long each contract has left, whether its renewal is ready,
        # and the one that lapsed with members still carrying cards.
        renewal_state=_renewal_state(),
    )


def _renewal_state():
    from app.utils import contract_renewal as renewal
    from app.utils.clock import local_today

    today, days = local_today(), renewal.remind_days()
    return lambda contract: renewal.state(contract, today, days)


def _all_payer_types():
    from app.utils.payer_types import all_types

    return all_types()


# ============================================ payer types (نادي / نقابة / …)
@finance_bp.route("/payer-types/new", methods=["POST"])
@module_required(MODULE)
def payer_type_new():
    """Add a kind of payer — what the fixed six had no room for."""
    from app.models import PayerType
    from app.utils.ordering import append_order
    from app.utils.payer_types import ensure_seeded, make_key

    ensure_seeded()
    name = (request.form.get("name") or "").strip()
    if not name:
        flash(t("common.required") + ": " + t("claims.entity_type"), "danger")
        return redirect(url_for("finance.payers"))
    name_en = (request.form.get("name_en") or "").strip() or None
    db.session.add(PayerType(key=make_key(name, name_en), name_ar=name,
                             name_en=name_en, is_active=True, is_system=False,
                             sort_order=append_order(PayerType)))
    db.session.commit()
    flash(t("payer_types_admin.added"), "success")
    return redirect(url_for("finance.payers"))


@finance_bp.route("/payer-types/<int:type_id>/edit", methods=["POST"])
@module_required(MODULE)
def payer_type_edit(type_id):
    """Rename a kind. The **key never changes** — every payer stores one, and
    ``cash`` is read by name to find the clinic's own price list."""
    from app.models import PayerType

    row = db.get_or_404(PayerType, type_id)
    name = (request.form.get("name") or "").strip()
    if name:
        row.name_ar = name
    row.name_en = (request.form.get("name_en") or "").strip() or None
    row.is_active = bool(request.form.get("is_active"))
    db.session.commit()
    flash(t("payer_types_admin.updated"), "success")
    return redirect(url_for("finance.payers"))


@finance_bp.route("/payer-types/<int:type_id>/delete", methods=["POST"])
@module_required(MODULE)
def payer_type_delete(type_id):
    """Refused with a reason when anything depends on it.

    Deleting a kind that payers are filed under would leave them pointing at
    something that no longer exists — a report that quietly drops rows rather
    than an error somebody sees. Hiding it is the answer, and that is one
    checkbox away.
    """
    from app.models import PayerType
    from app.utils.payer_types import usage_counts

    row = db.get_or_404(PayerType, type_id)
    if row.is_system:
        flash(t("payer_types_admin.system_kept"), "warning")
        return redirect(url_for("finance.payers"))
    used = usage_counts().get(row.key, 0)
    if used:
        flash(t("payer_types_admin.in_use").replace("{n}", str(used)), "warning")
        return redirect(url_for("finance.payers"))
    db.session.delete(row)
    db.session.commit()
    flash(t("payer_types_admin.deleted"), "info")
    return redirect(url_for("finance.payers"))


@finance_bp.route("/payer-types/<int:type_id>/move", methods=["POST"])
@module_required(MODULE)
def payer_type_move(type_id):
    from app.models import PayerType
    from app.utils.ordering import move

    row = db.get_or_404(PayerType, type_id)
    if move(PayerType, row, 1 if request.form.get("dir") == "down" else -1):
        db.session.commit()
    return redirect(url_for("finance.payers"))


@finance_bp.route("/payers/<int:payer_id>/members")
@module_required(MODULE)
def payer_members(payer_id):
    """The club/company's members with their card data — who exactly gets the
    agreement, and a printable list to hand to the club."""
    from app.models import PatientCoverage

    payer = db.get_or_404(PayerEntity, payer_id)
    rows = (PatientCoverage.query.filter_by(payer_id=payer.id)
            .order_by(PatientCoverage.is_active.desc(),
                      PatientCoverage.expiry_date.is_(None),
                      PatientCoverage.expiry_date.desc()).all())
    from app.models import NamedDiscount
    # Both shapes: the single column an older rule was saved with, and the
    # list a rule covering several clubs uses. Asking only the column would
    # make this screen say "no discount" for a club that has one — on the very
    # screen somebody opens to check.
    member_discounts = [d for d in NamedDiscount.query
                        .filter_by(dtype="payer", is_active=True).all()
                        if payer.id in d.payer_ids]
    if request.args.get("print"):
        lang = request.args.get("lang")
        if lang in ("ar", "en"):
            from app.i18n import get_direction
            g.lang = lang
            g.direction = get_direction(lang)
        return render_template("finance/members_print.html", payer=payer,
                               rows=rows, today=local_today())
    return render_template("finance/payer_members.html", payer=payer, rows=rows,
                           member_discounts=member_discounts, today=local_today())


@finance_bp.route("/payers/cash-list", methods=["POST"])
@module_required(MODULE)
def cash_price_list():
    """Choose which entity holds the clinic's cash price list. Its contract in
    force then prices every invoice that has no payer — no card, no ticking a
    box on each patient."""
    from app.utils.pricing import set_cash_payer

    set_cash_payer(request.form.get("payer_id", type=int))
    db.session.commit()
    flash(t("contracts.cash_saved"), "success")
    return redirect(url_for("finance.payers"))


@finance_bp.route("/payers/<int:payer_id>/rates", methods=["POST"])
@module_required(MODULE)
def payer_rates(payer_id):
    """Set an entity's per-service coverage (benefits table)."""
    payer = db.get_or_404(PayerEntity, payer_id)
    existing = {r.service_id: r for r in payer.service_rates}
    for svc in Service.query.filter_by(is_active=True).all():
        ctype = (request.form.get(f"type_{svc.id}") or "none").strip()
        cval = request.form.get(f"value_{svc.id}", type=float) or 0
        rate = existing.get(svc.id)
        if ctype not in COVERAGE_TYPES or cval <= 0:
            if rate:  # clearing a rule means "not covered"
                db.session.delete(rate)
            continue
        if rate is None:
            rate = PayerServiceRate(payer_id=payer.id, service_id=svc.id)
            db.session.add(rate)
        rate.coverage_type, rate.coverage_value = ctype, cval
    db.session.commit()
    flash(t("coverage.rates_saved"), "success")
    return redirect(url_for("finance.payers"))


@finance_bp.route("/payers/<int:payer_id>/edit", methods=["POST"])
@module_required(MODULE)
def payer_edit(payer_id):
    p = db.get_or_404(PayerEntity, payer_id)
    p.name = (request.form.get("name") or p.name).strip()
    p.name_en = (request.form.get("name_en") or "").strip() or None
    from app.utils.payer_types import valid_key

    etype = (request.form.get("entity_type") or p.entity_type).strip()
    # An inactive kind is still valid for a payer already filed under it —
    # rejecting it here would silently reset them to "club" the next time
    # somebody saved an unrelated field on the same form.
    p.entity_type = etype if valid_key(etype) else p.entity_type
    p.discount_percent = request.form.get("discount_percent", type=float) or 0
    p.contact_person = (request.form.get("contact_person") or "").strip() or None
    p.phone = (request.form.get("phone") or "").strip() or None
    # ع-٥ — where an approval request goes; a form that did not carry them
    # leaves them as they were.
    for field, limit in (("approvals_email", 120), ("approvals_whatsapp", 40)):
        if field in request.form:
            setattr(p, field, (request.form.get(field) or "").strip()[:limit] or None)
    p.is_active = bool(request.form.get("is_active"))
    db.session.commit()
    flash(t("claims.entity_updated"), "success")
    return redirect(url_for("finance.payers"))


@finance_bp.route("/payers/<int:payer_id>/delete", methods=["POST"])
@module_required(MODULE)
def payer_delete(payer_id):
    p = db.get_or_404(PayerEntity, payer_id)
    if p.invoices:
        p.is_active = False  # keep history
    else:
        db.session.delete(p)
    db.session.commit()
    flash(t("claims.entity_deleted"), "info")
    return redirect(url_for("finance.payers"))


def _warn_overlap(contract):
    """Two contracts covering the same days is allowed (a renewal signed while
    the old one still runs) — but the user must know which one will bill: the
    one with the later start date. Say it out loud instead of leaving it to be
    discovered on an invoice."""
    others = contract.overlapping()
    if not others:
        return
    winner = contract.payer.active_contract() if contract.payer else None
    label = (winner.number or (winner.start_date.isoformat() if winner.start_date else "—")) \
        if winner else "—"
    flash(t("contracts.overlap_warn")
          .replace("{n}", str(len(others))).replace("{winner}", label), "warning")


@finance_bp.route("/payers/<int:payer_id>/contract/new", methods=["POST"])
@module_required(MODULE)
def contract_new(payer_id):
    from app.models import PayerContract

    from app.utils.pricing import next_contract_number, year_window

    payer = db.get_or_404(PayerEntity, payer_id)
    start = _parse_date_arg2(request.form.get("start_date")) or local_today()
    end = _parse_date_arg2(request.form.get("end_date"))
    if end is None:
        # A year, unless somebody says otherwise. A contract with no end never
        # prompts a renewal and never lets prices be revised — and the cash
        # list in particular is meant to be looked at once a year.
        _, end = year_window(start)
    contract = PayerContract(
        payer_id=payer.id,
        # Generated, not typed: two contracts sharing a number is a data
        # problem with no clean fix afterwards.
        number=next_contract_number(payer),
        start_date=start,
        end_date=end,
        is_active=True,
    )
    db.session.add(contract)
    db.session.commit()
    flash(t("contracts.added"), "success")
    _warn_overlap(contract)
    return redirect(url_for("finance.payers"))


@finance_bp.route("/contract/<int:contract_id>/edit", methods=["POST"])
@module_required(MODULE)
def contract_edit(contract_id):
    from app.models import PayerContract

    c = db.get_or_404(PayerContract, contract_id)
    # **Only what the form actually carried.** This route had no screen posting
    # to it at all, and now two do — the period on one and the terms on the
    # other. Overwriting every column from every post would mean saving a
    # filing window wiped the contract's dates, which is the shape of bug that
    # only shows up a month later on somebody's bill.
    if "number" in request.form:
        c.number = (request.form.get("number") or "").strip() or None
    if "start_date" in request.form:
        c.start_date = _parse_date_arg2(request.form.get("start_date"))
    if "end_date" in request.form:
        c.end_date = _parse_date_arg2(request.form.get("end_date"))
    if "period" in request.form:
        c.is_active = bool(request.form.get("is_active"))
    # The terms. Blank clears them back to "nothing agreed", which has to stay
    # reachable: a clinic that typed 90 by mistake must be able to get back to
    # no deadline rather than being stuck with a wrong one.
    # The doctor's share before or after the family's discount (ع-٦).
    if "share_base" in request.form:
        c.share_before_discount = request.form.get("share_base") == "before" or None
    if "terms" in request.form:
        for field in ("filing_days", "payment_days", "cycle_day"):
            raw = (request.form.get(field) or "").strip()
            setattr(c, field,
                    int(raw) if raw.isdigit() and int(raw) > 0 else None)
    db.session.commit()
    flash(t("contracts.updated"), "success")
    _warn_overlap(c)
    if "share_base" in request.form:
        return redirect(_groups_back(c.id))
    return redirect(url_for("finance.payers"))


@finance_bp.route("/contract/<int:contract_id>/delete", methods=["POST"])
@module_required(MODULE)
def contract_delete(contract_id):
    from app.models import PayerContract

    c = db.get_or_404(PayerContract, contract_id)
    db.session.delete(c)
    db.session.commit()
    flash(t("contracts.deleted"), "info")
    return redirect(url_for("finance.payers"))


@finance_bp.route("/contract/<int:contract_id>/rates", methods=["GET", "POST"])
@module_required(MODULE)
def contract_rates(contract_id):
    """The contract's own price list: per service a negotiated price (سعر
    تعاقدي, blank = clinic default) + what the entity covers of it. When any
    row exists the contract list is authoritative for billing; empty falls
    back to the payer's default benefits table."""
    from app.models import PayerContract, PayerContractRate

    c = db.get_or_404(PayerContract, contract_id)
    services = Service.query.filter_by(is_active=True).order_by(Service.name).all()
    if request.method == "POST":
        existing = {r.service_id: r for r in c.rates}
        for svc in services:
            raw_price = (request.form.get(f"price_{svc.id}") or "").strip()
            price = request.form.get(f"price_{svc.id}", type=float) if raw_price else None
            ctype = (request.form.get(f"type_{svc.id}") or "none").strip()
            cval = request.form.get(f"value_{svc.id}", type=float) or 0
            has_cov = ctype in COVERAGE_TYPES and cval > 0
            rate = existing.get(svc.id)
            if price is None and not has_cov:
                if rate:            # cleared row = service out of the contract
                    db.session.delete(rate)
                continue
            if rate is None:
                rate = PayerContractRate(contract_id=c.id, service_id=svc.id)
                db.session.add(rate)
            rate.special_price = price
            rate.coverage_type = ctype if has_cov else "percent"
            rate.coverage_value = cval if has_cov else 0
        db.session.commit()
        flash(t("contracts.rates_saved"), "success")
        return redirect(url_for("finance.contract_rates", contract_id=c.id))

    from app.models.service import SERVICE_CATEGORIES
    from app.utils.care_setting import SETTINGS

    from app.models import PayerContract as _PC

    others = (_PC.query.filter(_PC.id != c.id).order_by(_PC.id.desc()).all())
    return render_template("finance/contract_rates.html", contract=c,
                           payer=c.payer, services=services,
                           other_contracts=[o for o in others if o.groups],
                           rates={r.service_id: r for r in c.rates},
                           coverage_types=COVERAGE_TYPES,
                           settings=SETTINGS, categories=SERVICE_CATEGORIES)


@finance_bp.route("/contract/<int:contract_id>/rules", methods=["POST"])
@module_required(MODULE)
def contract_rule_add(contract_id):
    """A coverage rule by department — «حسب كل عقد ايه الى داخل على العقد
    وايه الى المريض بيحاسب عنده». One service, a whole category, or
    everything else in a department; a share, an amount, or not covered."""
    from app.models import PayerContract, PayerContractRule
    from app.utils.care_setting import SETTINGS
    from app.models.service import SERVICE_CATEGORIES

    c = db.get_or_404(PayerContract, contract_id)
    back = url_for("finance.contract_rates", contract_id=c.id) + "#rules"
    setting = request.form.get("setting") or "any"
    scope = request.form.get("scope") or "all"
    if setting not in ("any",) + tuple(SETTINGS) or scope not in ("service", "group", "category", "all"):
        flash(t("contracts.rule_bad"), "danger")
        return redirect(back)
    rule = PayerContractRule(contract_id=c.id, setting=setting, scope=scope)
    if scope == "service":
        svc = db.session.get(Service, request.form.get("service_id", type=int) or 0)
        if svc is None:
            flash(t("contracts.rule_need_service"), "danger")
            return redirect(back)
        rule.service_id = svc.id
    elif scope == "group":
        group = next((g for g in c.groups
                      if g.id == request.form.get("group_id", type=int)), None)
        if group is None:
            flash(t("groups.need_group"), "danger")
            return redirect(back)
        rule.group_id = group.id
    elif scope == "category":
        category = request.form.get("category")
        if category not in SERVICE_CATEGORIES:
            flash(t("contracts.rule_need_category"), "danger")
            return redirect(back)
        rule.category = category
    rule.excluded = request.form.get("excluded") == "1"
    rule.needs_approval = request.form.get("needs_approval") == "1"
    if not rule.excluded:
        if not _rule_figures(rule):
            return redirect(back)
    _replace_rule(c, rule)
    db.session.add(rule)
    db.session.commit()
    flash(t("contracts.rule_saved"), "success")
    return redirect(back)


def _rule_figures(rule):
    """The payer's share and the family's discount from the form, onto
    ``rule``. Either may be zero, not both: «نقدي» is a family discount with
    no cover, «تعاقد» cover with no discount (ع-٦). False, with the reason
    flashed, when the figures do not make a rule."""
    ctype = request.form.get("coverage_type") or "percent"
    value = request.form.get("coverage_value", type=float) or 0
    family = request.form.get("family_discount", type=float) or 0
    if ctype not in COVERAGE_TYPES or value < 0 or not 0 <= family <= 100 \
            or (ctype == "percent" and value > 100) or (value <= 0 and family <= 0):
        flash(t("contracts.rule_need_value"), "danger")
        return False
    rule.coverage_type, rule.coverage_value = ctype, value
    rule.family_discount = family or None
    return True


def _replace_rule(contract, rule):
    """Save ``rule``, replacing the one that answers the same question — one
    rule per department and subject, so the screen never holds two answers."""
    for old in list(contract.rules):
        if (old.setting, old.scope, old.service_id, old.category, old.group_id) == (
                rule.setting, rule.scope, rule.service_id, rule.category, rule.group_id):
            db.session.delete(old)
    db.session.add(rule)
    db.session.commit()
    flash(t("contracts.rule_saved"), "success")


# ------------------------------------------- groups inside a contract (ع-٦) --
def _groups_back(contract_id):
    return url_for("finance.contract_rates", contract_id=contract_id) + "#groups"


def _picked_services(group=None):
    """The services the form names: picked one by one, and a whole category
    at once. ``(services, clashes)`` — a clash is a service already in
    another group of the same contract, which is refused, never moved."""
    from app.models.service import SERVICE_CATEGORIES

    ids = {int(v) for v in request.form.getlist("service_ids") if str(v).isdigit()}
    picked = [db.session.get(Service, i) for i in ids]
    category = request.form.get("category")
    if category in SERVICE_CATEGORIES:
        picked += Service.query.filter_by(category=category, is_active=True).all()
    picked = list({s.id: s for s in picked if s is not None}.values())
    return picked


def _clashes(contract, services, group=None):
    """``[(service, other_group)]`` for each service already in another group
    of ``contract``."""
    out = []
    for svc in services:
        for g in contract.groups:
            if g is not group and g.holds(svc):
                out.append((svc, g))
    return out


def _flash_clashes(clashes):
    lang = getattr(g, "lang", "ar")
    flash(t("groups.clash", items="، ".join(
        f"{svc.display_name(lang)} ← {grp.name}" for svc, grp in clashes)), "danger")


@finance_bp.route("/contract/<int:contract_id>/groups", methods=["POST"])
@module_required(MODULE)
def contract_group_add(contract_id):
    """A group of the clinic's own choosing inside this contract, with what
    it pays: the payer's share, the family's discount, or both (ع-٦)."""
    from app.models import PayerContract, PayerContractGroup, PayerContractRule
    from app.utils.care_setting import SETTINGS

    c = db.get_or_404(PayerContract, contract_id)
    back = _groups_back(c.id)
    name = " ".join((request.form.get("name") or "").split())[:120]
    if not name:
        flash(t("groups.need_name"), "danger")
        return redirect(back)
    if any(g.name == name for g in c.groups):
        flash(t("groups.name_taken", name=name), "danger")
        return redirect(back)
    services = _picked_services()
    if not services:
        flash(t("groups.need_services"), "danger")
        return redirect(back)
    clashes = _clashes(c, services)
    if clashes:
        _flash_clashes(clashes)
        return redirect(back)
    setting = request.form.get("setting") or "any"
    if setting not in ("any",) + tuple(SETTINGS):
        setting = "any"
    group = PayerContractGroup(name=name, services=services)
    c.groups.append(group)
    db.session.flush()
    rule = PayerContractRule(contract_id=c.id, setting=setting, scope="group",
                             group_id=group.id,
                             needs_approval=request.form.get("needs_approval") == "1")
    if not _rule_figures(rule):
        db.session.rollback()
        return redirect(back)
    ActivityLog.record("contract.group_add", user_id=current_user.id,
                       entity="payer_contract", entity_id=c.id, detail=name,
                       ip_address=client_ip())
    _replace_rule(c, rule)
    return redirect(back)


@finance_bp.route("/contract/group/<int:group_id>/services", methods=["POST"])
@module_required(MODULE)
def contract_group_services(group_id):
    """Add services to a group, or take one out."""
    from app.models import PayerContractGroup

    group = db.get_or_404(PayerContractGroup, group_id)
    back = _groups_back(group.contract_id)
    remove = request.form.get("remove_id", type=int)
    if remove:
        group.services = [s for s in group.services if s.id != remove]
        db.session.commit()
        flash(t("groups.saved"), "success")
        return redirect(back)
    services = _picked_services()
    if not services:
        flash(t("groups.need_services"), "danger")
        return redirect(back)
    clashes = _clashes(group.contract, services, group)
    if clashes:
        _flash_clashes(clashes)
        return redirect(back)
    have = {s.id for s in group.services}
    group.services = list(group.services) + [s for s in services if s.id not in have]
    db.session.commit()
    flash(t("groups.saved"), "success")
    return redirect(back)


@finance_bp.route("/contract/group/<int:group_id>/delete", methods=["POST"])
@module_required(MODULE)
def contract_group_delete(group_id):
    """A group and the rules about it. Bills already written keep their
    figures; the line only stops naming the group."""
    from app.models import InvoiceItem, PayerContractGroup

    group = db.get_or_404(PayerContractGroup, group_id)
    contract = group.contract
    for rule in [r for r in contract.rules if r.group_id == group.id]:
        db.session.delete(rule)
    InvoiceItem.query.filter_by(contract_group_id=group.id).update(
        {"contract_group_id": None}, synchronize_session=False)
    ActivityLog.record("contract.group_delete", user_id=current_user.id,
                       entity="payer_contract", entity_id=contract.id,
                       detail=group.name, ip_address=client_ip())
    db.session.delete(group)
    db.session.commit()
    flash(t("groups.deleted"), "info")
    return redirect(_groups_back(contract.id))


@finance_bp.route("/contract/<int:contract_id>/groups/copy", methods=["POST"])
@module_required(MODULE)
def contract_groups_copy(contract_id):
    """Another contract's groups, with their rules, copied into this one.
    A group whose name is already here is left out, and so is a service
    already in one of this contract's groups — said, not guessed."""
    from app.models import PayerContract, PayerContractGroup, PayerContractRule

    c = db.get_or_404(PayerContract, contract_id)
    back = _groups_back(c.id)
    source = db.session.get(PayerContract, request.form.get("from_id", type=int) or 0)
    if source is None or source.id == c.id:
        flash(t("groups.need_source"), "danger")
        return redirect(back)
    made, skipped = 0, []
    names = {g.name for g in c.groups}
    for src in source.groups:
        if src.name in names:
            skipped.append(src.name)
            continue
        free = [s for s in src.services if not _clashes(c, [s])]
        if not free:
            skipped.append(src.name)
            continue
        group = PayerContractGroup(name=src.name, services=free)
        c.groups.append(group)
        db.session.flush()
        for r in source.rules:
            if r.group_id == src.id:
                c.rules.append(PayerContractRule(
                    setting=r.setting, scope="group", group_id=group.id,
                    coverage_type=r.coverage_type, coverage_value=r.coverage_value,
                    family_discount=r.family_discount, excluded=r.excluded,
                    needs_approval=r.needs_approval))
        made += 1
    ActivityLog.record("contract.groups_copy", user_id=current_user.id,
                       entity="payer_contract", entity_id=c.id,
                       detail=f"from {source.id}: {made}", ip_address=client_ip())
    db.session.commit()
    flash(t("groups.copied", n=made), "success" if made else "info")
    if skipped:
        flash(t("groups.copy_skipped", names="، ".join(skipped)), "warning")
    return redirect(back)


# ------------------------------------------------------ prior approvals --
@finance_bp.route("/approvals", methods=["GET", "POST"])
@module_required(MODULE)
def approvals():
    """Prior approvals: asked for, and the payer's answer — «لازم موافقات على
    حجات معينة لان دي بتتبعت مع المطالبات». See `utils/approvals.py`."""
    from app.models import InsuranceApproval, InvoiceItem, PatientCoverage
    from app.models.payer import APPROVAL_STATES

    if request.method == "POST":
        patient = None
        number = (request.form.get("patient_number") or "").strip()
        if request.form.get("patient_id", type=int):
            patient = db.session.get(Patient, request.form.get("patient_id", type=int))
        elif number:
            patient = Patient.query.filter_by(patient_number=number).first()
        payer = db.session.get(PayerEntity, request.form.get("payer_id", type=int) or 0)
        if patient is None or payer is None:
            flash(t("approvals.need_patient_payer"), "danger")
            return redirect(url_for("finance.approvals"))
        row = InsuranceApproval(
            patient_id=patient.id, payer_id=payer.id,
            admission_id=request.form.get("admission_id", type=int) or None,
            service_id=request.form.get("service_id", type=int) or None,
            description=(request.form.get("description") or "").strip()[:200] or None,
            estimate=request.form.get("estimate", type=float),
            note=(request.form.get("note") or "").strip()[:255] or None,
            requested_by=current_user.id)
        db.session.add(row)
        db.session.commit()
        flash(t("approvals.requested"), "success")
        return redirect(url_for("finance.approvals") + f"#a{row.id}")

    state = request.args.get("state")
    query = InsuranceApproval.query
    if state in APPROVAL_STATES:
        query = query.filter(InsuranceApproval.status == state)
    rows = query.order_by(InsuranceApproval.id.desc()).limit(200).all()
    # Asked for from a flagged bill line: the child, the payer, the service,
    # the amount and the stay are already known.
    item = db.session.get(InvoiceItem, request.args.get("item", type=int) or 0)
    waiting = (InvoiceItem.query.filter(InvoiceItem.approval_needed.is_(True))
               .order_by(InvoiceItem.id.desc()).limit(100).all())
    from app.utils import payer_forms
    from app.utils import pdf as pdf_files

    payer_ids = {a.payer_id for a in rows}
    payers_by = {p.id: p for p in PayerEntity.query.filter(PayerEntity.id.in_(payer_ids)).all()} \
        if payer_ids else {}
    return render_template(
        "finance/approvals.html", rows=rows, state=state, states=APPROVAL_STATES,
        item=item, waiting=waiting,
        forms_of={pid: payer_forms.forms_for(p) for pid, p in payers_by.items()},
        pdf_ready=pdf_files.available(),
        send_to={pid: payer_forms.where_to(p) for pid, p in payers_by.items()},
        payers=PayerEntity.query.filter_by(is_active=True).order_by(PayerEntity.name).all(),
        services=Service.query.filter_by(is_active=True).order_by(Service.name).all())


@finance_bp.route("/approvals/<int:approval_id>/decide", methods=["POST"])
@module_required(MODULE)
def approval_decide(approval_id):
    """The payer's answer: approved with its number, amount and date — which
    links it to every bill line that was waiting for it — or refused."""
    from app.models import InsuranceApproval
    from app.utils import approvals as ap

    row = db.get_or_404(InsuranceApproval, approval_id)
    approved = request.form.get("decision") == "approved"
    number = (request.form.get("approval_number") or "").strip()
    if approved and not number:
        flash(t("approvals.need_number"), "danger")
        return redirect(url_for("finance.approvals") + f"#a{row.id}")
    raw = (request.form.get("valid_until") or "").strip()
    try:
        until = datetime.strptime(raw, "%Y-%m-%d").date() if raw else None
    except ValueError:
        until = None
    # The payer's letter, scanned or photographed — kept with the answer.
    from app.utils.uploads import save_document

    letter = request.files.get("letter")
    if letter is not None and letter.filename:
        stored = save_document(letter)
        if stored is None:
            flash(t("approvals.bad_letter"), "danger")
            return redirect(url_for("finance.approvals") + f"#a{row.id}")
        row.letter_file = stored
    linked = ap.decide(row, approved, current_user, number=number,
                       amount=request.form.get("approved_amount", type=float),
                       valid_until=until, note=request.form.get("note"))
    refunds = getattr(row, "refunds", None) or []
    ActivityLog.record("approval." + row.status, user_id=current_user.id,
                       entity="insurance_approval", entity_id=row.id,
                       detail=row.approval_number or "", ip_address=client_ip())
    db.session.commit()
    # The bills covered again, and the refunds to the family's account, in
    # the ledger — best effort, as every posting is.
    for invoice, _amount, _pay in refunds:
        _post_journal_safe("invoice", invoice)
    flash(t("approvals.approved", n=linked) if approved else t("approvals.rejected"),
          "success" if approved else "warning")
    for invoice, amount, _pay in refunds:
        flash(t("approvals.refunded_to_account", amount=format_money(amount),
                number=invoice.invoice_number), "info")
    return redirect(url_for("finance.approvals") + f"#a{row.id}")


@finance_bp.route("/approvals/<int:approval_id>/letter", methods=["POST"])
@module_required(MODULE)
def approval_letter(approval_id):
    """The letter, added after the answer was recorded."""
    from app.models import InsuranceApproval
    from app.utils.uploads import save_document

    row = db.get_or_404(InsuranceApproval, approval_id)
    stored = save_document(request.files.get("letter"))
    if stored is None:
        flash(t("approvals.bad_letter"), "danger")
    else:
        row.letter_file = stored
        db.session.commit()
        flash(t("approvals.letter_saved"), "success")
    return redirect(url_for("finance.approvals") + f"#a{row.id}")


@finance_bp.route("/contract/rule/<int:rule_id>/delete", methods=["POST"])
@module_required(MODULE)
def contract_rule_delete(rule_id):
    from app.models import PayerContractRule

    rule = db.get_or_404(PayerContractRule, rule_id)
    contract_id = rule.contract_id
    db.session.delete(rule)
    db.session.commit()
    flash(t("contracts.rule_deleted"), "success")
    return redirect(url_for("finance.contract_rates", contract_id=contract_id) + "#rules")


def _limit(name):
    """A typed limit: a number above zero, or ``None`` for «no limit».
    ``False`` when what was typed is not one."""
    raw = (request.form.get(name) or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        value = round(float(raw), 2)
    except ValueError:
        return False
    return value if value > 0 else (None if value == 0 else False)


@finance_bp.route("/contract/<int:contract_id>/terms", methods=["POST"])
@module_required(MODULE)
def contract_term_save(contract_id):
    """The family's share and the payer's ceilings in one department — a
    fixed sum per bill, the most per bill, the most per night's bed. Every
    box empty takes the department's row away."""
    from app.models import PayerContract, PayerContractTerm
    from app.utils.care_setting import SETTINGS

    c = db.get_or_404(PayerContract, contract_id)
    back = url_for("finance.contract_rates", contract_id=c.id) + "#terms"
    setting = request.form.get("setting") or "any"
    if setting not in ("any",) + tuple(SETTINGS):
        flash(t("contracts.rule_bad"), "danger")
        return redirect(back)
    figures = {k: _limit(k) for k in ("copay_amount", "ceiling_case", "night_ceiling",
                                       "deposit_amount")}
    if any(v is False for v in figures.values()):
        flash(t("limits.terms_bad"), "danger")
        return redirect(back)
    row = next((r for r in c.terms if r.setting == setting), None)
    if all(v is None for v in figures.values()):
        if row is not None:
            db.session.delete(row)
    else:
        if row is None:
            row = PayerContractTerm(contract_id=c.id, setting=setting)
            db.session.add(row)
        for key, value in figures.items():
            setattr(row, key, value)
    ActivityLog.record("contract.terms", user_id=current_user.id,
                       entity="payer_contract", entity_id=c.id,
                       detail=f"{setting}:{figures}", ip_address=client_ip())
    db.session.commit()
    flash(t("limits.terms_saved"), "success")
    return redirect(back)


@finance_bp.route("/contract/terms/<int:term_id>/delete", methods=["POST"])
@module_required(MODULE)
def contract_term_delete(term_id):
    from app.models import PayerContractTerm

    row = db.get_or_404(PayerContractTerm, term_id)
    contract_id = row.contract_id
    db.session.delete(row)
    db.session.commit()
    flash(t("limits.terms_saved"), "success")
    return redirect(url_for("finance.contract_rates", contract_id=contract_id) + "#terms")


@finance_bp.route("/contract/<int:contract_id>/year", methods=["POST"])
@module_required(MODULE)
def contract_year_save(contract_id):
    """What the family carries over the contract's year: the deductible, and
    the most the payer pays for one member."""
    from app.models import PayerContract

    c = db.get_or_404(PayerContract, contract_id)
    back = url_for("finance.contract_rates", contract_id=c.id) + "#terms"
    deductible, ceiling = _limit("deductible_year"), _limit("ceiling_year")
    if deductible is False or ceiling is False:
        flash(t("limits.terms_bad"), "danger")
        return redirect(back)
    c.deductible_year, c.ceiling_year = deductible, ceiling
    policy = request.form.get("approval_policy")
    if policy in ("wait", "collect"):
        c.approval_policy = None if policy == "wait" else policy
    ActivityLog.record("contract.year", user_id=current_user.id,
                       entity="payer_contract", entity_id=c.id,
                       detail=f"{deductible}/{ceiling}", ip_address=client_ip())
    db.session.commit()
    flash(t("limits.terms_saved"), "success")
    return redirect(back)


@finance_bp.route("/contract/<int:contract_id>/copy", methods=["POST"])
@module_required(MODULE)
def contract_copy(contract_id):
    """Renewal: duplicate a contract with its whole price list into a new
    period, then adjust the prices on the copy."""
    from app.models import PayerContract

    from app.utils.pricing import next_contract_number

    old = db.get_or_404(PayerContract, contract_id)
    clone = old.copy_to(
        # Generated, exactly as a brand-new contract is. Renewal is the case
        # that most needs it: the number was typed beside last year's on the
        # same screen, so it is the one most likely to be typed identically —
        # and two contracts sharing a number is a data problem with no clean
        # fix afterwards.
        number=next_contract_number(old.payer),
        start_date=_parse_date_arg2(request.form.get("start_date")),
        end_date=_parse_date_arg2(request.form.get("end_date")))
    db.session.add(clone)
    db.session.flush()
    # «زوّد كل الأسعار كذا %» in the same step — the renewal's list starts
    # from last year's prices raised, and is fine-tuned on its own screen.
    raise_by = (request.form.get("raise_percent") or "").strip().replace(",", ".")
    if raise_by:
        from app.utils import contract_renewal as renewal

        try:
            percent = float(raise_by)
        except ValueError:
            percent = None
        if percent:
            services = _contract_services()
            step = request.form.get("step", type=int)
            renewal.apply(clone, services, renewal.raised(
                clone, services, [("all", "percent", percent)],
                step if step in renewal.ROUNDINGS else 1))
    db.session.commit()
    flash(t("contracts.copied").replace("{n}", str(len(clone.rates))), "success")
    return redirect(url_for("finance.contract_rates", contract_id=clone.id))


# ---------------------------------------------------------------------------
# A renewal's prices: a raise, or a sheet — previewed, then saved
# ---------------------------------------------------------------------------
def _contract_services():
    return Service.query.filter_by(is_active=True).order_by(Service.name).all()


def _preview(contract, services, proposal, source, unknown=(), bad=()):
    """What would change, and the one button that writes it — the whole
    proposed list posted to the contract's own save (`contract_rates`)."""
    from app.utils import contract_renewal as renewal

    before = renewal.current(contract, services)
    rows = renewal.diff(services, before, proposal)
    return render_template(
        "finance/contract_preview.html", contract=contract, payer=contract.payer,
        rows=rows, proposal=proposal, services=services, source=source,
        unknown=list(unknown), bad=list(bad),
        counts={k: sum(1 for r in rows if r["kind"] == k)
                for k in ("changed", "added", "removed")})


@finance_bp.route("/contract/<int:contract_id>/adjust", methods=["POST"])
@module_required(MODULE)
def contract_adjust(contract_id):
    """«هزود 20% على الكشف، 30% على كذا» — by service, category or
    everything; shown before anything is saved."""
    from app.models import PayerContract
    from app.models.service import SERVICE_CATEGORIES
    from app.utils import contract_renewal as renewal

    c = db.get_or_404(PayerContract, contract_id)
    services = _contract_services()
    rules = []
    for target, kind, raw in zip(request.form.getlist("target"),
                                 request.form.getlist("kind"),
                                 request.form.getlist("value")):
        raw = (raw or "").strip().replace(",", ".")
        if not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        ok = (target == "all"
              or (target.startswith("cat:") and target[4:] in SERVICE_CATEGORIES)
              or (target.startswith("svc:") and target[4:].isdigit()))
        if ok and kind in ("percent", "amount"):
            rules.append((target, kind, value))
    if not rules:
        flash(t("renewal.no_rules"), "warning")
        return redirect(url_for("finance.contract_rates", contract_id=c.id) + "#adjust")
    step = request.form.get("step", type=int)
    step = step if step in renewal.ROUNDINGS else 1
    return _preview(c, services, renewal.raised(c, services, rules, step), "adjust")


@finance_bp.route("/contract/<int:contract_id>/sheet")
@module_required(MODULE)
def contract_sheet(contract_id):
    """The contract's list as a sheet to edit in Excel."""
    from io import BytesIO

    from flask import send_file

    from app.models import PayerContract
    from app.utils import contract_renewal as renewal

    c = db.get_or_404(PayerContract, contract_id)
    book = renewal.export(c, _contract_services(), t, getattr(g, "lang", "ar"))
    buf = BytesIO()
    book.save(buf)
    buf.seek(0)
    return send_file(
        buf, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True, download_name=f"contract_{c.number or c.id}.xlsx")


@finance_bp.route("/contract/<int:contract_id>/sheet", methods=["POST"])
@module_required(MODULE)
def contract_sheet_upload(contract_id):
    """The sheet back, edited — shown as a list of changes before saving."""
    from app.models import PayerContract
    from app.utils import contract_renewal as renewal

    c = db.get_or_404(PayerContract, contract_id)
    upload = request.files.get("sheet")
    back = redirect(url_for("finance.contract_rates", contract_id=c.id) + "#adjust")
    if upload is None or not upload.filename:
        flash(t("renewal.no_file"), "warning")
        return back
    services = _contract_services()
    try:
        proposal, unknown, bad = renewal.read(c, services, upload.stream, t,
                                              getattr(g, "lang", "ar"))
    except Exception:  # noqa: BLE001 - not a workbook, or not one we can read
        flash(t("renewal.bad_file"), "danger")
        return back
    return _preview(c, services, proposal, "sheet", unknown, bad)


def _parse_date_arg2(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


@finance_bp.route("/invoices/<int:invoice_id>/payer", methods=["POST"])
@module_required(MODULE)
def invoice_set_payer(invoice_id):
    invoice = db.get_or_404(Invoice, invoice_id)
    invoice.payer_id = request.form.get("payer_id", type=int) or None
    db.session.commit()
    flash(t("claims.payer_set"), "success")
    return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))


@finance_bp.route("/claims")
@module_required(MODULE)
def claims():
    today = local_today()
    date_from = _parse_date_arg("date_from", today.replace(day=1))
    date_to = _parse_date_arg("date_to", today)

    rows = []
    for entity in PayerEntity.query.order_by(PayerEntity.name).all():
        q = Invoice.query.filter(Invoice.payer_id == entity.id)
        if date_from:
            q = q.filter(Invoice.invoice_date >= date_from)
        if date_to:
            q = q.filter(Invoice.invoice_date <= date_to)
        invs = q.all()
        claim = round(sum(i.payer_total for i in invs), 2)
        rows.append({"entity": entity, "count": len(invs), "claim": claim})
    claim_docs = Claim.query.order_by(Claim.id.desc()).limit(50).all()
    # The two things the agreement says and the screen could not: what is
    # about to become unclaimable, and what has been out too long. Both are
    # empty for a clinic that has typed no terms — see `utils/claim_clock`.
    from app.utils import claim_clock

    from app.utils import claims_desk

    return render_template("finance/claims.html", rows=rows,
                           claim_docs=claim_docs,
                           # Each payer's next batch, by its cycle day, and
                           # how its claims stand — the desk's first view.
                           board=claims_desk.payer_board(today),
                           desk=claims_desk,
                           closing=claim_clock.closing_soon(),
                           aging=claim_clock.aging(),
                           outstanding=claim_clock.outstanding(),
                           date_from=date_from, date_to=date_to)


@finance_bp.route("/payers/record")
@module_required(MODULE)
def payer_record():
    """Each payer's record — pays on time, refuses what, answers approvals
    how fast — worked out from the claims and the approvals
    (``utils/payer_record``, CONTRACTS_PLAN.md ع-٢)."""
    return _payer_record()


@finance_bp.route("/payers/record/ai", methods=["POST"])
@module_required(MODULE)
def payer_record_ai():
    """The same record, with the assistant's reading of it underneath. The
    period rides on the query string, so what is read is what is shown."""
    return _payer_record(asked=True)


def _payer_record(asked=False):
    from app.models import ActivityLog
    from app.utils import ai, board_ai, payer_record

    from app.utils.paging import paginate_list

    data = payer_record.board(request.args.get("months", type=int)
                              or payer_record.DEFAULT_MONTHS,
                              show=request.args.get("show", "all"),
                              q=request.args.get("q", ""))
    # A page at a time, like every long list; the assistant still reads the
    # whole filtered list, not the page on the screen.
    pagination = paginate_list(data["rows"])
    ai_reply = None
    if asked:
        if not board_ai.enabled():
            ai_reply = {"ok": False, "error": "boards_disabled"}
        elif not ai.is_ready():
            ai_reply = {"ok": False, "error": "not_configured"}
        else:
            ai_reply = payer_record.ask(data, request.form.get("question"),
                                        lang=getattr(g, "lang", "ar"))
        if ai_reply.get("ok"):
            ActivityLog.record("ai.board_payers", user_id=current_user.id,
                               ip_address=client_ip())
            db.session.commit()
        else:
            ai_reply["message"] = ai.error_sentence(ai_reply.get("error"))
    return render_template("finance/payer_record.html", data=data,
                           rows=pagination.items, pagination=pagination,
                           periods=payer_record.PERIODS, rec=payer_record,
                           ai_board=board_ai.ready(), ai_reply=ai_reply,
                           ai_endpoint="finance.payer_record_ai",
                           ai_words="payer_record")


def _claim_number():
    """Serial claim number: CLM-2026-000001 (per year)."""
    prefix = f"CLM-{datetime.utcnow().year}-"
    top = 0
    rows = (Claim.query.filter(Claim.claim_number.like(prefix + "%"))
            .with_entities(Claim.claim_number).all())
    for (num,) in rows:
        tail = num[len(prefix):]
        if tail.isdigit():
            top = max(top, int(tail))
    return f"{prefix}{top + 1:06d}"


def _claimable_invoices(payer_id, date_from, date_to):
    """Covered invoices of the period not already sitting on a live claim
    (draft/submitted/approved/paid) — a rejected claim releases its invoices."""
    taken = {ci.invoice_id for ci in
             (ClaimItem.query.join(Claim)
              .filter(Claim.payer_id == payer_id, Claim.status != "rejected")
              .all())}
    q = Invoice.query.filter(Invoice.payer_id == payer_id)
    if date_from:
        q = q.filter(Invoice.invoice_date >= date_from)
    if date_to:
        q = q.filter(Invoice.invoice_date <= date_to)
    # A bill with a line that needs the payer's approval and has none waits
    # out of the claim — sent without it, the line is refused (`approvals`).
    return [i for i in q.order_by(Invoice.invoice_date, Invoice.id).all()
            if i.payer_total > 0 and i.id not in taken
            and not i.waiting_approval]


@finance_bp.route("/claims/create", methods=["POST"])
@module_required(MODULE)
def claim_create():
    """Freeze the period's covered invoices into a numbered draft claim."""
    payer = db.get_or_404(PayerEntity, request.form.get("payer_id", type=int))

    def _form_date(name):
        raw = (request.form.get(name) or "").strip()
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date() if raw else None
        except ValueError:
            return None

    date_from = _form_date("date_from")
    date_to = _form_date("date_to")
    if not date_from or not date_to:
        flash(t("claims.need_period"), "danger")
        return redirect(url_for("finance.claims"))
    invoices = _claimable_invoices(payer.id, date_from, date_to)
    if not invoices:
        flash(t("claims.nothing_claimable"), "warning")
        return redirect(url_for("finance.claim_detail", payer_id=payer.id,
                                date_from=date_from, date_to=date_to))
    claim = Claim(claim_number=_claim_number(), payer_id=payer.id,
                  date_from=date_from, date_to=date_to,
                  created_by=current_user.id)
    for inv in invoices:
        claim.items.append(ClaimItem(invoice_id=inv.id, amount=inv.payer_total))
    claim.total_amount = round(sum(it.amount for it in claim.items), 2)
    db.session.add(claim)
    db.session.flush()
    # The payer answers by the line, so the claim carries its lines — each
    # with its department and its approval number (`utils/claims_desk`).
    from app.utils import claims_desk

    claims_desk.build_lines(claim)
    ActivityLog.record("claim.create", user_id=current_user.id, entity="claim",
                       detail=claim.claim_number, ip_address=client_ip())
    db.session.commit()
    flash(t("claims.created", number=claim.claim_number), "success")
    return redirect(url_for("finance.claim_view", claim_id=claim.id))


@finance_bp.route("/claim/<int:claim_id>")
@module_required(MODULE)
def claim_view(claim_id):
    from app.utils import claims_desk

    claim = db.get_or_404(Claim, claim_id)
    if claims_desk.ensure_lines(claim):
        db.session.commit()
    return render_template("finance/claim_view.html", claim=claim,
                           payment_methods=PAYMENT_METHODS,
                           sums=claims_desk.totals(claim),
                           followups=Claim.query.filter_by(resubmission_of_id=claim.id).all())


@finance_bp.route("/claim/<int:claim_id>/decide", methods=["POST"])
@module_required(MODULE)
def claim_decide(claim_id):
    """The payer's answer, line by line: accepted, part of it, or refused
    with the reason."""
    from app.utils import claims_desk

    claim = db.get_or_404(Claim, claim_id)
    answers = {ln.id: (request.form.get(f"accepted_{ln.id}"),
                       request.form.get(f"reason_{ln.id}")) for ln in claim.lines}
    try:
        claims_desk.decide(claim, answers, current_user)
    except claims_desk.DeskError as err:
        db.session.rollback()
        flash(t(f"claims_desk.err_{err}"), "danger")
        return redirect(url_for("finance.claim_view", claim_id=claim.id))
    ActivityLog.record("claim.decide", user_id=current_user.id, entity="claim",
                       detail=f"{claim.claim_number}:{claim.approved_amount}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("claims_desk.decided"), "success")
    return redirect(url_for("finance.claim_view", claim_id=claim.id))


@finance_bp.route("/claim/<int:claim_id>/refused", methods=["POST"])
@module_required(MODULE)
def claim_refused(claim_id):
    """What becomes of the refused lines ticked: sent again on a new claim,
    or let go."""
    from app.utils import claims_desk

    claim = db.get_or_404(Claim, claim_id)
    ids = [int(x) for x in request.form.getlist("line_id") if x.isdigit()]
    action = request.form.get("action")
    try:
        if action == "resubmit":
            again = claims_desk.resubmit(claim, ids, current_user)
            ActivityLog.record("claim.resubmit", user_id=current_user.id,
                               entity="claim", detail=f"{claim.claim_number}->{again.claim_number}",
                               ip_address=client_ip())
            db.session.commit()
            flash(t("claims_desk.resubmitted", number=again.claim_number), "success")
            return redirect(url_for("finance.claim_view", claim_id=again.id))
        if action == "write_off":
            n = claims_desk.write_off(claim, ids, current_user)
            ActivityLog.record("claim.write_off", user_id=current_user.id,
                               entity="claim", detail=f"{claim.claim_number}:{n}",
                               ip_address=client_ip())
            db.session.commit()
            flash(t("claims_desk.written_off", n=n), "info")
            return redirect(url_for("finance.claim_view", claim_id=claim.id))
    except claims_desk.DeskError as err:
        db.session.rollback()
        flash(t(f"claims_desk.err_{err}"), "warning")
    return redirect(url_for("finance.claim_view", claim_id=claim.id))


@finance_bp.route("/claim/<int:claim_id>/sheet")
@module_required(MODULE)
def claim_sheet(claim_id):
    """The claim as a sheet for the payer — one row per line."""
    from io import BytesIO

    from flask import send_file

    from app.utils import claims_desk

    claim = db.get_or_404(Claim, claim_id)
    book = claims_desk.export(claim, t, getattr(g, "lang", "ar"))
    db.session.commit()
    buf = BytesIO()
    book.save(buf)
    buf.seek(0)
    return send_file(
        buf, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True, download_name=f"{claim.claim_number}.xlsx")


@finance_bp.route("/claim/<int:claim_id>/action", methods=["POST"])
@module_required(MODULE)
def claim_action(claim_id):
    """Drive the claim lifecycle: submit → approve/reject → record payment.
    Deleting is draft-only; collection posts Dr cash-or-bank / Cr revenue."""
    claim = db.get_or_404(Claim, claim_id)
    action = (request.form.get("action") or "").strip()

    if action == "submit" and claim.status == "draft":
        claim.status = "submitted"
        claim.submitted_at = datetime.utcnow()
    elif action == "approve" and claim.status == "submitted":
        approved = request.form.get("approved_amount", type=float)
        claim.approved_amount = round(min(approved if approved is not None
                                          else claim.total_amount,
                                          claim.total_amount), 2)
        claim.status = "approved"
        claim.decided_at = datetime.utcnow()
    elif action == "reject" and claim.status == "submitted":
        claim.status = "rejected"
        claim.decided_at = datetime.utcnow()
        claim.notes = (request.form.get("notes") or "").strip() or claim.notes
    elif action == "pay" and claim.status == "approved":
        amount = request.form.get("paid_amount", type=float)
        base = claim.approved_amount if claim.approved_amount is not None \
            else claim.total_amount
        claim.paid_amount = round(min(amount if amount is not None else base,
                                      base), 2)
        method = (request.form.get("payment_method") or "transfer").strip()
        claim.payment_method = method if method in PAYMENT_METHODS else "transfer"
        claim.status = "paid"
        claim.paid_at = datetime.utcnow()
    elif action == "delete" and claim.status == "draft":
        number = claim.claim_number
        # A resubmission taken back: the lines it was sending again are
        # open refusals once more, not pointing at a claim that is gone.
        from app.models import ClaimLine

        (ClaimLine.query.filter(ClaimLine.resubmitted_in_id == claim.id)
         .update({ClaimLine.resubmitted_in_id: None}, synchronize_session=False))
        db.session.delete(claim)
        db.session.commit()
        flash(t("claims.deleted", number=number), "info")
        return redirect(url_for("finance.claims"))
    else:
        flash(t("claims.bad_action"), "warning")
        return redirect(url_for("finance.claim_view", claim_id=claim.id))

    ActivityLog.record(f"claim.{action}", user_id=current_user.id, entity="claim",
                       detail=claim.claim_number, ip_address=client_ip())
    db.session.commit()
    if action == "pay":
        # Payer collection: Dr cash/bank / Cr services revenue — best-effort.
        try:
            from app.utils import accounting as acct
            acct.post_claim_payment(claim, user_id=current_user.id)
        except Exception:  # noqa: BLE001
            db.session.rollback()
    flash(t(f"claims.done_{action}"), "success")
    return redirect(url_for("finance.claim_view", claim_id=claim.id))


@finance_bp.route("/claims/<int:payer_id>")
@module_required(MODULE)
def claim_detail(payer_id):
    entity = db.get_or_404(PayerEntity, payer_id)
    today = local_today()
    date_from = _parse_date_arg("date_from", today.replace(day=1))
    date_to = _parse_date_arg("date_to", today)

    q = Invoice.query.filter(Invoice.payer_id == entity.id)
    if date_from:
        q = q.filter(Invoice.invoice_date >= date_from)
    if date_to:
        q = q.filter(Invoice.invoice_date <= date_to)
    invoices = q.order_by(Invoice.invoice_date, Invoice.id).all()
    total_claim = round(sum(i.payer_total for i in invoices), 2)
    claimable = _claimable_invoices(entity.id, date_from, date_to)
    return render_template("finance/claim_detail.html", entity=entity,
                           invoices=invoices, total_claim=total_claim,
                           claimable_count=len(claimable),
                           claimable_total=round(sum(i.payer_total
                                                     for i in claimable), 2),
                           date_from=date_from, date_to=date_to)


# =======================================================================
# Doctor account statement
# =======================================================================
def _parse_date_arg(name, default=None):
    raw = (request.args.get(name) or "").strip()
    if not raw:
        return default
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return default


@finance_bp.route("/statements")
@module_required(MODULE)
def statements():
    today = local_today()
    date_from = _parse_date_arg("date_from", today.replace(day=1))
    date_to = _parse_date_arg("date_to", today)
    paid_only = request.args.get("paid_only") == "1"
    doctor_id = request.args.get("doctor_id", type=int)

    doctor = db.session.get(User, doctor_id) if doctor_id else None
    invoices, totals = [], None
    if doctor is not None:
        # Every invoice carrying a line that is **this doctor's**, which is no
        # longer the same set as "invoices with this doctor on them": a stay is
        # billed to the admitting doctor and carries the surgeon's operation
        # and the visiting consultant's round. Asking the invoice would have
        # left the surgeon's work off the surgeon's statement and put it on
        # somebody else's.
        from app.models import InvoiceItem

        q = (Invoice.query
             .filter(Invoice.id.in_(
                 db.session.query(InvoiceItem.invoice_id)
                 .join(Invoice, InvoiceItem.invoice_id == Invoice.id)
                 .filter(InvoiceItem.earned_by(doctor.id)))))
        if date_from:
            q = q.filter(Invoice.invoice_date >= date_from)
        if date_to:
            q = q.filter(Invoice.invoice_date <= date_to)
        if paid_only:
            q = q.filter(Invoice.status == "paid")
        invoices = q.order_by(Invoice.invoice_date, Invoice.id).all()
        # And the figures are their part of each bill, not the whole bill.
        billed = round(sum(i.net_for(doctor.id) for i in invoices), 2)
        share = round(sum(i.share_for(doctor.id) for i in invoices), 2)
        totals = {
            "count": len(invoices),
            "billed": billed,
            "collected": round(sum(i.collected_for(doctor.id)
                                   for i in invoices), 2),
            "doctor_share": share,
            "clinic_share": round(billed - share, 2),
        }

    # Imported history, on its own line and never added into the totals above.
    # Empty (batches=0) unless somebody ticked the box on an import preview,
    # which is the default — a decade replayed into these figures would count
    # ten years twice.
    from app.utils.history_money import totals as imported_totals

    imported = imported_totals(date_from, date_to,
                               doctor_id=doctor.id if doctor else None)
    return render_template(
        "finance/statements.html", doctors=_doctors_active(), doctor=doctor,
        invoices=invoices, totals=totals, paid_only=paid_only,
        date_from=date_from, date_to=date_to, imported=imported,
    )


# =======================================================================
# ETA e-invoicing
# =======================================================================
import time as _time
from app.utils.clock import local_today


@finance_bp.route("/einvoice")
@module_required(MODULE)
def einvoice():
    status = (request.args.get("status") or "").strip()
    q = EInvoiceDocument.query
    if status in ("queued", "submitted", "valid", "rejected", "cancelled"):
        q = q.filter_by(status=status)
    docs = q.order_by(EInvoiceDocument.id.desc()).limit(300).all()
    counts = {s: EInvoiceDocument.query.filter_by(status=s).count()
              for s in ("queued", "valid", "rejected")}
    return render_template("finance/einvoice.html", docs=docs, status=status,
                           cfg=eta.get_config(), counts=counts)


@finance_bp.route("/invoices/<int:invoice_id>/tax", methods=["POST"])
@module_required(MODULE)
def invoice_mark_tax(invoice_id):
    """Flag an invoice as a tax invoice and queue it for ETA submission."""
    invoice = db.get_or_404(Invoice, invoice_id)
    if request.form.get("unmark"):
        invoice.is_tax = False
        doc = EInvoiceDocument.query.filter_by(invoice_id=invoice.id).first()
        if doc and doc.status in ("queued", "rejected"):
            db.session.delete(doc)
        db.session.commit()
        flash(t("einvoice.unmarked"), "info")
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))

    # Refused while accounts still have the bill. The tax invoice is the
    # document that leaves the building with the hospital's name on it, and
    # «تصديق الفاتورة» means somebody reads it first — see
    # `app.utils.invoice_signoff`. A hospital that asks for no review never
    # reaches this branch.
    if eta.queue_for_invoice(invoice, user_id=current_user.id) is None:
        flash(t("invoice_signoff.not_signed_off"), "warning")
        return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))
    ActivityLog.record("einvoice.queue", user_id=current_user.id, entity="invoice",
                       detail=invoice.invoice_number, ip_address=client_ip())
    db.session.commit()
    flash(t("einvoice.queued"), "success")
    return redirect(url_for("finance.invoice_view", invoice_id=invoice.id))


@finance_bp.route("/einvoice/send", methods=["POST"])
@module_required(MODULE)
def einvoice_send():
    """Send queued documents in a batch, with a configurable time gap."""
    ids = request.form.getlist("doc_id", type=int)
    if ids:
        docs = EInvoiceDocument.query.filter(EInvoiceDocument.id.in_(ids)).all()
    else:
        docs = EInvoiceDocument.query.filter_by(status="queued").all()

    cfg = eta.get_config()
    try:
        gap = float(Setting.get("eta_send_gap", "0") or 0)
    except ValueError:
        gap = 0
    gap = max(0, min(gap, 5))  # keep request responsive

    sent = 0
    for i, doc in enumerate(docs):
        if doc.status not in ("queued", "rejected"):
            continue
        eta.submit(doc, user_id=current_user.id, cfg=cfg)
        sent += 1
        if gap and i < len(docs) - 1:
            _time.sleep(gap)
    db.session.commit()
    flash(t("einvoice.sent_n").replace("{n}", str(sent)), "success")
    return redirect(url_for("finance.einvoice"))


@finance_bp.route("/einvoice/<int:doc_id>")
@module_required(MODULE)
def einvoice_doc(doc_id):
    doc = db.get_or_404(EInvoiceDocument, doc_id)
    return render_template("finance/einvoice_doc.html", doc=doc)


# ======================================================== cost centres =====
@finance_bp.route("/cost-centres")
@admin_required
def cost_centre_list():
    """The parts of the clinic money is counted by. Made from what the clinic
    runs; renamed, switched off, or added to here."""
    cost_centres.ensure_all()
    db.session.commit()
    from app.models import CostCentre, JournalLine

    rows = CostCentre.query.order_by(CostCentre.sort_order, CostCentre.id).all()
    used = dict(db.session.query(JournalLine.cost_centre_id,
                                 db.func.count(JournalLine.id))
                .filter(JournalLine.cost_centre_id.isnot(None))
                .group_by(JournalLine.cost_centre_id).all())
    from app.models import User

    staff = User.query.filter_by(is_active=True).order_by(User.full_name).all()
    return render_template("finance/cost_centres.html", rows=rows, used=used, staff=staff)


@finance_bp.route("/cost-centres/new", methods=["POST"])
@admin_required
def cost_centre_new():
    name = (request.form.get("name_ar") or "").strip()
    if not name:
        flash(t("cost_centres.need_name"), "danger")
        return redirect(url_for("finance.cost_centre_list"))
    row = cost_centres.add_own(name[:80],
                               (request.form.get("name_en") or "").strip()[:80])
    ActivityLog.record("cost_centre.create", user_id=current_user.id,
                       entity="cost_centre", entity_id=row.id, detail=row.key,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("cost_centres.added"), "success")
    return redirect(url_for("finance.cost_centre_list"))


@finance_bp.route("/cost-centres/<int:centre_id>", methods=["POST"])
@admin_required
def cost_centre_save(centre_id):
    """Rename, or switch on and off. Never deleted: the journal points at it,
    and a report of a closed month must still be able to name it."""
    from app.models import CostCentre

    row = db.get_or_404(CostCentre, centre_id)
    name = (request.form.get("name_ar") or "").strip()
    if name:
        row.name_ar = name[:80]
    row.name_en = (request.form.get("name_en") or "").strip()[:80] or None
    row.is_active = bool(request.form.get("is_active"))
    if "head_id" in request.form:
        from app.models import User
        from app.utils import rca

        head = db.session.get(User, request.form.get("head_id", type=int) or 0)
        row.head_id = head.id if head is not None and head.is_active else None
        rca.forget_heads()
    ActivityLog.record("cost_centre.update", user_id=current_user.id,
                       entity="cost_centre", entity_id=row.id,
                       detail=f"{row.key} active={int(row.is_active)}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("cost_centres.saved"), "success")
    return redirect(url_for("finance.cost_centre_list"))


# ============================================================ expenses =====
def _month_bounds(year, month):
    """First and last date of a given month."""
    last = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last)


def _parse_month(arg):
    """Parse a 'YYYY-MM' arg, defaulting to the current month."""
    today = local_today()
    raw = (arg or "").strip()
    try:
        y, m = raw.split("-")
        return int(y), int(m)
    except (ValueError, AttributeError):
        return today.year, today.month


@finance_bp.route("/expenses")
@module_required(MODULE)
def expenses():
    year, month = _parse_month(request.args.get("month"))
    start, end = _month_bounds(year, month)

    one_off = (Expense.query
               .filter(Expense.is_recurring.is_(False))
               .filter(Expense.expense_date >= start, Expense.expense_date <= end)
               .order_by(Expense.expense_date.desc()).all())
    recurring = (Expense.query.filter(Expense.is_recurring.is_(True))
                 .order_by(Expense.category).all())
    # A recurring cost only counts in a month its active window covers; those
    # outside their window stay listed (to manage) but are flagged inactive.
    active_recur_ids = {e.id for e in recurring if e.active_in(start, end)}
    month_total = round(
        sum(e.amount for e in one_off)
        + sum(e.amount for e in recurring if e.id in active_recur_ids), 2)
    cost_centres.ensure_all()
    db.session.commit()
    return render_template(
        "finance/expenses.html", one_off=one_off, recurring=recurring,
        active_recur_ids=active_recur_ids,
        centres=cost_centres.listing(),
        categories=EXPENSE_CATEGORIES, methods=PAYMENT_METHODS,
        month=f"{year:04d}-{month:02d}", month_total=month_total,
    )


def _parse_date_opt(raw):
    try:
        return datetime.strptime((raw or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def _read_expense(form):
    cat = (form.get("category") or "other").strip()
    recurring = bool(form.get("is_recurring"))
    return {
        "category": cat if cat in EXPENSE_CATEGORIES else "other",
        "description": (form.get("description") or "").strip() or None,
        "amount": form.get("amount", type=float) or 0,
        "is_recurring": recurring,
        # Active window only applies to recurring costs; cleared otherwise.
        "recur_start": _parse_date_opt(form.get("recur_start")) if recurring else None,
        "recur_end": _parse_date_opt(form.get("recur_end")) if recurring else None,
        "vendor": (form.get("vendor") or "").strip() or None,
        "payment_method": (form.get("payment_method") or "").strip() or None,
        "notes": (form.get("notes") or "").strip() or None,
        # Money leaves a *particular* till. "Cash" in the abstract is what
        # made the drawer impossible to reconcile in the first place.
        "account_id": _out_of_till(form.get("account_id", type=int),
                                   form.get("payment_method")),
        # Only cash comes out of a drawer. A bank transfer leaves the shift's
        # count exactly where it was.
        "shift_id": (_current_shift_id()
                     if (form.get("payment_method") or "cash") == "cash"
                     else None),
        # The part of the clinic it belongs to; none is shared.
        "cost_centre_id": _cost_centre_arg(form.get("cost_centre_id", type=int)),
    }


def _cost_centre_arg(centre_id):
    """A cost centre from a form, when it is one that exists and is on."""
    from app.models import CostCentre

    if not centre_id:
        return None
    row = db.session.get(CostCentre, centre_id)
    return row.id if row is not None and row.is_active else None


@finance_bp.route("/expenses/new", methods=["POST"])
@module_required(MODULE)
def expense_new():
    data = _read_expense(request.form)
    if data["amount"] <= 0:
        flash(t("expenses.need_amount"), "danger")
        return redirect(url_for("finance.expenses", month=request.form.get("month")))
    exp = Expense(created_by=current_user.id, **data)
    exp.expense_date = parse_date_or_today(request.form.get("expense_date"))
    if _period_blocked(exp.expense_date):
        return redirect(url_for("finance.expenses", month=request.form.get("month")))
    db.session.add(exp)
    ActivityLog.record("expense.create", user_id=current_user.id, entity="expense",
                       detail=data["category"], ip_address=client_ip())
    db.session.commit()
    _post_journal_safe("expense", exp)
    flash(t("expenses.added"), "success")
    return redirect(url_for("finance.expenses", month=request.form.get("month")))


def _shift_closed(expense):
    """Whether this expense came out of a drawer whose shift is counted and
    closed. Changing it would change a count the cashier has signed — the
    same reason a closed month is closed for money."""
    if not expense.shift_id:
        return False
    shift = db.session.get(CashierShift, expense.shift_id)
    return shift is not None and shift.status == "closed"


@finance_bp.route("/expenses/<int:expense_id>/edit", methods=["POST"])
@module_required(MODULE)
def expense_edit(expense_id):
    """Change an expense — **and its entry in the ledger with it**.

    It used to change the row and leave the journal as it was, so the income
    statement kept the first amount for ever and the expenses screen and the
    profit-and-loss disagreed by the difference."""
    back = redirect(url_for("finance.expenses", month=request.form.get("month")))
    exp = db.get_or_404(Expense, expense_id)
    if _period_blocked(exp.expense_date):
        return back
    if _shift_closed(exp):
        flash(t("expenses.shift_closed"), "danger")
        return back
    for k, v in _read_expense(request.form).items():
        setattr(exp, k, v)
    exp.expense_date = parse_date_or_today(request.form.get("expense_date"), exp.expense_date)
    # Moved *into* a closed month is as much a change to that month as one
    # made from inside it.
    if _period_blocked(exp.expense_date):
        db.session.rollback()
        return back
    ActivityLog.record("expense.update", user_id=current_user.id, entity="expense",
                       entity_id=exp.id, detail=f"{exp.category} {exp.amount}",
                       ip_address=client_ip())
    db.session.commit()
    _post_journal_safe("expense_edited", exp)
    flash(t("expenses.updated"), "success")
    return back


@finance_bp.route("/expenses/<int:expense_id>/delete", methods=["POST"])
@module_required(MODULE)
def expense_delete(expense_id):
    """Delete an expense — **and take its entry out of the ledger**.

    Deleting the row alone left the journal entry behind: the expenses screen
    stopped showing the cost and the income statement went on counting it,
    with nothing on any screen saying why the two differed."""
    from app.utils import accounting as acct

    back = redirect(url_for("finance.expenses", month=request.form.get("month")))
    exp = db.get_or_404(Expense, expense_id)
    if _period_blocked(exp.expense_date):
        return back
    if _shift_closed(exp):
        flash(t("expenses.shift_closed"), "danger")
        return back
    removed = acct.unpost("expense", exp.id)
    ActivityLog.record("expense.delete", user_id=current_user.id, entity="expense",
                       entity_id=exp.id,
                       detail=f"{exp.category} {exp.amount} {exp.expense_date} "
                              f"entries={removed}",
                       ip_address=client_ip())
    db.session.delete(exp)
    db.session.commit()
    flash(t("expenses.deleted"), "info")
    return back


def parse_date_or_today(raw, default=None):
    try:
        return datetime.strptime((raw or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return default or local_today()


# ================================================================= P&L =====
@finance_bp.route("/pnl")
@module_required(MODULE)
def pnl():
    year, month = _parse_month(request.args.get("month"))
    start, end = _month_bounds(year, month)
    start_dt = datetime(year, month, 1)
    end_dt = datetime(end.year, end.month, end.day, 23, 59, 59)

    # Revenue = cash collected in the month (payments). Invoiced shown too.
    payments = (Payment.query
                .filter(Payment.paid_at >= start_dt, Payment.paid_at <= end_dt).all())
    collected = round(sum(p.amount or 0 for p in payments), 2)
    month_invoices = (Invoice.query
                      .filter(Invoice.invoice_date >= start, Invoice.invoice_date <= end).all())
    invoiced = round(sum(i.total for i in month_invoices), 2)

    # Expenses = one-off this month + fixed recurring; grouped by category.
    one_off = (Expense.query.filter(Expense.is_recurring.is_(False))
               .filter(Expense.expense_date >= start, Expense.expense_date <= end).all())
    recurring = [e for e in Expense.query.filter(Expense.is_recurring.is_(True)).all()
                 if e.active_in(start, end)]
    by_category = {c: 0.0 for c in EXPENSE_CATEGORIES}
    for e in one_off + recurring:
        by_category[e.category] = round(by_category.get(e.category, 0) + e.amount, 2)
    expenses_total = round(sum(by_category.values()), 2)

    net = round(collected - expenses_total, 2)
    margin = round((net / collected * 100), 1) if collected > 0 else 0
    cats = [(c, by_category[c]) for c in EXPENSE_CATEGORIES if by_category[c]]

    return render_template(
        "finance/pnl.html", month=f"{year:04d}-{month:02d}",
        collected=collected, invoiced=invoiced, expenses_total=expenses_total,
        net=net, margin=margin, cats=cats,
    )


# ============================================================ PAYABLES (AP) ==
@finance_bp.route("/tills")
@cashier_access
def tills():
    """Where the clinic's money is, right now.

    One row per till with its balance — the number somebody opens this screen
    for. Grouped underneath by how each would be verified, because "we hold
    40,000" means something different when 30,000 of it is card takings that
    have not landed yet.

    An accountant sees the whole treasury; reception sees the tills they work.
    """
    from app.models import CASH_MOVEMENT_KINDS
    from app.utils import treasury

    rows = treasury.overview()
    pending = treasury.pending_settlements()
    differences = treasury.open_differences()
    if not _sees_all_tills():
        rows = [r for r in rows if r["account"].may_be_used_by(current_user)]
        pending = [p for p in pending
                   if p["account"].may_be_used_by(current_user)]
        differences = [c for c in differences if c.account is not None
                       and c.account.may_be_used_by(current_user)]
    return render_template("finance/tills.html",
                           rows=rows, totals=treasury.total_by_kind(rows),
                           pending=pending,
                           tills=_till_choices(),
                           differences=differences,
                           can_adjust=current_user.can("treasury_adjust"),
                           kinds=CASH_MOVEMENT_KINDS,
                           can_move=current_user.can("treasury_move"),
                           can_add=current_user.role == "admin",
                           today=local_today())


@finance_bp.route("/tills/<int:account_id>")
@cashier_access
def till_statement(account_id):
    """One till's movements — what went in and out, and what it left behind."""
    from app.models import CashAccount
    from app.utils import bank_import, treasury

    account = db.get_or_404(CashAccount, account_id)
    if not (_sees_all_tills() or account.may_be_used_by(current_user)):
        abort(403, description=t("tills.not_your_till"))
    rows = treasury.movements(account)
    # Running balance, computed forwards from the opening figure so each line
    # shows what the till held after it.
    running = account.opening_balance or 0
    for row in rows:
        running = round(running + row["amount"], 2)
        row["running"] = running
    rows.reverse()                       # newest first on screen
    from app.models import ACCOUNT_KINDS, CashAccount, CashCount
    return render_template(
        "finance/till_statement.html", account=account, rows=rows,
        balance=running, kinds=ACCOUNT_KINDS, methods=PAYMENT_METHODS,
        others=[a for a in CashAccount.active() if a.id != account.id],
        counts=CashCount.query.filter_by(account_id=account.id)
                        .order_by(CashCount.counted_on.desc()).limit(10).all(),
        staff=User.query.filter_by(is_active=True)
                        .order_by(User.full_name).all(),
        assigned={u.id for u in account.users},
        waiting=treasury.settlement_age(account)
        if account.kind == "clearing" else None,
        can_reconcile=(account.kind in bank_import.RECONCILABLE_KINDS
                       and current_user.can("treasury_move")),
        can_edit=current_user.role == "admin")


@finance_bp.route("/tills/new", methods=["POST"])
@admin_required
def till_new():
    """Create a till: a second drawer, a branch's drawer, the safe.

    Until this existed a clinic had the five tills the installer made and no
    way to have a sixth. That is fine for a one-room clinic and wrong for
    every other shape: reception on two floors is two drawers, and a clinic
    that hands its takings to a safe at the end of the evening had nowhere to
    hand them to — the seeded "الخزنة الرئيسية" *is* the reception drawer.

    The code is allocated, not typed. It is the till's account in the chart of
    accounts, so a clinic choosing one by hand is being asked to know that
    1030 is patients and 1040 is stock, and a wrong answer posts their money
    into somebody else's account for as long as nobody notices.

    And the chart account is created with it, in the same transaction. A till
    without one moves money on every treasury screen and posts none of it to
    the ledger.
    """
    from app.models import ACCOUNT_KINDS, CashAccount
    from app.utils import accounting

    name = (request.form.get("name") or "").strip()
    if not name:
        flash(t("tills.err_no_name"), "danger")
        return redirect(url_for("finance.tills"))
    kind = (request.form.get("kind") or "cash").strip()
    till = CashAccount(
        code=accounting.next_till_code(), name=name,
        name_en=(request.form.get("name_en") or "").strip() or None,
        kind=kind if kind in ACCOUNT_KINDS else "cash",
        branch=(request.form.get("branch") or "").strip() or None,
        opening_balance=request.form.get("opening_balance", type=float) or 0,
        is_active=True,
        sort_order=(db.session.query(db.func.max(CashAccount.sort_order))
                    .scalar() or 0) + 1)
    db.session.add(till)
    db.session.flush()
    accounting.ensure_till_account(till)
    db.session.commit()
    ActivityLog.record("till.new", user_id=current_user.id, entity="till",
                       entity_id=till.id, detail=f"{till.code} {till.name}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("settings.saved"), "success")
    return redirect(url_for("finance.till_statement", account_id=till.id))


@finance_bp.route("/tills/<int:account_id>/save", methods=["POST"])
@admin_required
def till_save(account_id):
    """Edit one till: its name, limits, and what its processor keeps.

    Admin-only. The fee rate and the maximum are both money controls — one
    decides what the books say a settlement cost, the other decides when
    somebody is told to bank the drawer.
    """
    from app.models import ACCOUNT_KINDS, CashAccount

    till = db.get_or_404(CashAccount, account_id)
    till.name = (request.form.get("name") or "").strip() or till.name
    till.name_en = (request.form.get("name_en") or "").strip() or None
    kind = (request.form.get("kind") or "").strip()
    till.kind = kind if kind in ACCOUNT_KINDS else till.kind
    till.branch = (request.form.get("branch") or "").strip() or None
    till.owner_id = request.form.get("owner_id", type=int) or None
    till.opening_balance = request.form.get("opening_balance", type=float) or 0
    till.min_balance = request.form.get("min_balance", type=float)
    till.max_balance = request.form.get("max_balance", type=float)
    # A percentage, not a fraction: 2.5 means 2.5%. Clamped because a rate
    # over 100 would make every settlement a "fee swallows the amount" error
    # nobody could explain from the form they filled in.
    rate = request.form.get("fee_percent", type=float)
    till.fee_percent = min(max(rate, 0), 100) if rate is not None else None
    till.is_active = bool(request.form.get("is_active"))
    target = request.form.get("settles_into_id", type=int)
    till.settles_into_id = target if target and target != till.id else None
    # The safe this drawer is handed over to when a shift closes. A till that
    # sweeps into itself is the one answer that cannot mean anything, so it
    # reads as "nowhere" rather than being saved and refused every evening.
    safe = request.form.get("sweeps_into_id", type=int)
    till.sweeps_into_id = safe if safe and safe != till.id else None
    methods = [m.strip() for m in request.form.getlist("methods") if m.strip()]
    till.default_methods = ",".join(methods) or None
    # How long this machine's money normally takes to land. A window, not a
    # schedule: it decides when the screen says "late", never when the program
    # posts a settlement.
    window = request.form.get("settle_after_days", type=int)
    till.settle_after_days = window if window and window > 0 else None

    # Who may work this drawer. An empty list is meaningful — it means the till
    # is shared, which is what every till in an existing clinic already is.
    wanted = {i for i in request.form.getlist("users", type=int) if i}
    till.users = (User.query.filter(User.id.in_(wanted)).all()
                  if wanted else [])

    db.session.commit()
    ActivityLog.record("till.save", user_id=current_user.id, entity="till",
                       entity_id=till.id, detail=till.name,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("settings.saved"), "success")
    return redirect(url_for("finance.till_statement", account_id=till.id))


@finance_bp.route("/tills/<int:account_id>/count", methods=["POST"])
@cashier_access
def till_count(account_id):
    """Record a stocktake: what was counted against what the program expected.

    Open to whoever can work the till, on purpose: the person holding the
    drawer is reception, and a till they cannot open is a till they cannot
    count. Explaining a difference is a different act behind a much narrower
    permission.
    """
    from app.utils import treasury

    account = _my_till_or_403(account_id)
    try:
        count = treasury.record_count(
            account, request.form.get("counted", type=float),
            note=(request.form.get("note") or "").strip() or None,
            user_id=current_user.id,
            counted_on=parse_date_or_today(request.form.get("counted_on")))
    except treasury.MovementError as exc:
        flash(t(f"tills.err_{exc}"), "danger")
        return redirect(url_for("finance.till_statement", account_id=account_id))
    ActivityLog.record("till.count", user_id=current_user.id, entity="till",
                       entity_id=account.id, detail=f"{count.difference:+.2f}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("tills.counted_ok" if count.difference == 0 else "tills.counted_diff")
          .replace("{diff}", f"{count.difference:+.2f}"),
          "success" if count.difference == 0 else "warning")
    return redirect(url_for("finance.till_statement", account_id=account_id))


@finance_bp.route("/tills/count/<int:count_id>/explain", methods=["POST"])
@capability_required("treasury_adjust")
def till_count_explain(count_id):
    """Close out a counting difference — with a reason, by somebody allowed to.

    Behind the narrowest permission in the program. An adjustment line is
    exactly how a shortage disappears, so whoever counted the drawer must not
    be the one who erases what they were short.
    """
    from app.models import CashCount
    from app.utils import treasury

    count = db.get_or_404(CashCount, count_id)
    try:
        treasury.explain_count(
            count, request.form.get("reason"), user_id=current_user.id,
            write_off=bool(request.form.get("write_off")))
    except treasury.MovementError as exc:
        flash(t(f"tills.err_{exc}"), "danger")
        return redirect(url_for("finance.tills"))
    ActivityLog.record("till.explain", user_id=current_user.id, entity="till",
                       entity_id=count.account_id,
                       detail=f"{count.difference:+.2f} {count.status}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("tills.explained"), "success")
    return redirect(url_for("finance.tills"))


@finance_bp.route("/tills/move", methods=["POST"])
@capability_required("treasury_move")
def till_move():
    """Bank a drawer, draw from a till, transfer, or settle a card account.

    Behind its own capability: taking money from patients and moving the
    clinic's own money are different jobs, and whoever does the first is not
    automatically trusted with the second.
    """
    from app.models import CashAccount
    from app.utils import treasury

    def picked(field):
        # A deposit has no target, so the field is genuinely absent — asking
        # the session for row `None` is a different question from "no target".
        chosen = request.form.get(field, type=int)
        return db.session.get(CashAccount, chosen) if chosen else None

    kind = (request.form.get("kind") or "").strip()
    src = picked("account_id")
    dst = picked("to_account_id")
    # Only the source is checked. Money *arriving* somewhere you cannot work is
    # the normal case — banking your own drawer into a safe you have no access
    # to is exactly what the control is for.
    if src is not None and not src.may_be_used_by(current_user):
        abort(403, description=t("tills.not_your_till"))
    moved_on = parse_date_or_today(request.form.get("moved_on"))
    if _period_blocked(moved_on):
        return redirect(url_for("finance.tills"))
    try:
        treasury.record_movement(
            kind, src, request.form.get("amount", type=float),
            to_account=dst, fee=request.form.get("fee", type=float),
            moved_on=moved_on,
            reference=(request.form.get("reference") or "").strip() or None,
            notes=(request.form.get("notes") or "").strip() or None,
            user_id=current_user.id)
    except treasury.MovementError as exc:
        flash(t(f"tills.err_{exc}"), "danger")
        return redirect(url_for("finance.tills"))
    ActivityLog.record("till.move", user_id=current_user.id, entity="till",
                       entity_id=src.id if src else None,
                       detail=f"{kind}:{request.form.get('amount')}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("tills.moved"), "success")
    return redirect(url_for("finance.tills"))


# ------------------------------------------------ bank reconciliation ------
def _reconcilable_or_404(account_id):
    """A till there is an external record to check against.

    Behind ``treasury_move`` at the route, and narrowed here to the tills a
    statement can exist for. A cash drawer is excluded on purpose: it has a
    count, which is a different screen and a different act — somebody's hand in
    the drawer, not a file from a bank.
    """
    from app.models import CashAccount
    from app.utils.bank_import import RECONCILABLE_KINDS

    account = db.get_or_404(CashAccount, account_id)
    if account.kind not in RECONCILABLE_KINDS:
        abort(404)
    if not (_sees_all_tills() or account.may_be_used_by(current_user)):
        abort(403, description=t("tills.not_your_till"))
    return account


@finance_bp.route("/tills/<int:account_id>/reconcile")
@capability_required("treasury_move")
def till_reconcile(account_id):
    """The bank's version of this till against the program's.

    The screen exists for the lines that do *not* match. A statement line with
    no movement is money the bank knows about that the clinic never recorded; a
    movement with no statement line is money the clinic recorded that never
    arrived, which is the more alarming of the two.
    """
    from app.utils import bank_import

    account = _reconcilable_or_404(account_id)
    return render_template(
        "finance/till_reconcile.html", account=account,
        window=bank_import.DEFAULT_WINDOW_DAYS,
        **bank_import.reconciliation(account))


@finance_bp.route("/tills/<int:account_id>/reconcile/import", methods=["POST"])
@capability_required("treasury_move")
def till_statement_import(account_id):
    """Read an uploaded statement into stored lines.

    The statement is kept, not just read: an importer that matched what it
    could and dropped the rest would answer "did these balance?" and lose the
    only interesting question, which is which lines did not.
    """
    from app.utils import bank_import

    account = _reconcilable_or_404(account_id)
    upload = request.files.get("statement")
    if upload is None or not (upload.filename or "").strip():
        flash(t("recon.err_no_file"), "danger")
        return redirect(url_for("finance.till_reconcile", account_id=account.id))
    try:
        added, skipped, repeats = bank_import.import_lines(
            account, upload, user_id=current_user.id)
    except bank_import.StatementError as exc:
        flash(t(f"recon.err_{exc}"), "danger")
        return redirect(url_for("finance.till_reconcile", account_id=account.id))

    ActivityLog.record("bank.import", user_id=current_user.id, entity="till",
                       entity_id=account.id,
                       detail=f"+{added} ~{repeats} !{skipped}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("recon.imported").replace("{added}", str(added))
          .replace("{repeats}", str(repeats))
          .replace("{skipped}", str(skipped)), "success")
    return redirect(url_for("finance.till_reconcile", account_id=account.id))


@finance_bp.route("/tills/<int:account_id>/reconcile/auto", methods=["POST"])
@capability_required("treasury_move")
def till_statement_auto(account_id):
    """Match every line that has exactly one possible answer, and stop there."""
    from app.utils import bank_import

    account = _reconcilable_or_404(account_id)
    matched = bank_import.auto_match(account, user_id=current_user.id)
    ActivityLog.record("bank.auto_match", user_id=current_user.id,
                       entity="till", entity_id=account.id,
                       detail=str(matched), ip_address=client_ip())
    db.session.commit()
    flash(t("recon.auto_done").replace("{n}", str(matched)),
          "success" if matched else "info")
    return redirect(url_for("finance.till_reconcile", account_id=account.id))


@finance_bp.route("/bank-line/<int:line_id>/<action>", methods=["POST"])
@capability_required("treasury_move")
def bank_line_action(line_id, action):
    """Match a statement line, undo a match, or set the line aside with a reason."""
    from app.models import BankLine
    from app.utils import bank_import

    line = db.get_or_404(BankLine, line_id)
    _reconcilable_or_404(line.account_id)
    try:
        if action == "match":
            movement = (request.form.get("movement") or "").strip()
            kind, _, raw_id = movement.partition(":")
            bank_import.match(line, kind, int(raw_id) if raw_id.isdigit()
                              else None, user_id=current_user.id)
        elif action == "unmatch":
            bank_import.unmatch(line, user_id=current_user.id)
        elif action == "ignore":
            bank_import.ignore(line, request.form.get("note"),
                               user_id=current_user.id)
        else:
            abort(404)
    except bank_import.StatementError as exc:
        flash(t(f"recon.err_{exc}"), "danger")
        return redirect(url_for("finance.till_reconcile",
                                account_id=line.account_id))
    ActivityLog.record(f"bank.{action}", user_id=current_user.id,
                       entity="bank_line", entity_id=line.id,
                       detail=f"{line.amount:+.2f}", ip_address=client_ip())
    db.session.commit()
    flash(t(f"recon.{action}ed"), "success")
    return redirect(url_for("finance.till_reconcile",
                            account_id=line.account_id))


@finance_bp.route("/payables")
@module_required(MODULE)
def payables():
    """Accounts payable: suppliers we owe, with balances and aging."""
    from app.utils import payables as ap

    rows = ap.ap_summary()
    aging_rows, aging_totals, aging_grand = ap.ap_aging()
    totals = {
        "billed": round(sum(r["billed"] for r in rows), 2),
        "paid": round(sum(r["paid"] for r in rows), 2),
        "balance": round(sum(r["balance"] for r in rows), 2),
    }
    upcoming = ap.upcoming_installments(within_days=30)
    return render_template("finance/payables.html", rows=rows, totals=totals,
                           aging_rows=aging_rows, aging_totals=aging_totals,
                           aging_grand=aging_grand, upcoming=upcoming,
                           today=local_today(), buckets=ap.AP_AGING_BUCKETS)


@finance_bp.route("/payables/<int:supplier_id>")
@module_required(MODULE)
def supplier_statement(supplier_id):
    """One supplier's account: statement + record-payment + set terms."""
    from app.models import SUPPLIER_PAYMENT_METHODS, Supplier
    from app.utils import payables as ap

    supplier = db.get_or_404(Supplier, supplier_id)
    events = ap.supplier_statement(supplier_id)
    balance = ap.supplier_balance(supplier_id)
    # Open receipts (for attaching a payment / setting terms).
    open_docs = [e for e in events if e["kind"] == "grn"]
    # Instalment schedule per receipt (only credit receipts carry one).
    schedules = {e["doc_id"]: ap.installments_for(e["doc_id"])
                 for e in open_docs}
    return render_template(
        "finance/supplier_statement.html", supplier=supplier, events=events,
        balance=balance, billed=ap.supplier_billed(supplier_id),
        paid=ap.supplier_paid(supplier_id), open_docs=open_docs,
        schedules=schedules, methods=SUPPLIER_PAYMENT_METHODS,
        today=local_today())


@finance_bp.route("/payables/<int:supplier_id>/pay", methods=["POST"])
@module_required(MODULE)
def supplier_pay(supplier_id):
    from app.models import Supplier
    from app.utils import payables as ap

    supplier = db.get_or_404(Supplier, supplier_id)
    amount = request.form.get("amount", type=float) or 0
    if amount <= 0:
        flash(t("payables.need_amount"), "danger")
        return redirect(url_for("finance.supplier_statement", supplier_id=supplier_id))
    method = (request.form.get("method") or "cash").strip()
    doc_id = request.form.get("document_id", type=int) or None
    ap.record_payment(
        supplier.id, amount, method=method,
        account_id=_out_of_till(request.form.get("account_id", type=int), method),
        shift_id=_current_shift_id() if method == "cash" else None,
        paid_at=parse_date_or_today(request.form.get("paid_at")),
        reference=(request.form.get("reference") or "").strip() or None,
        notes=(request.form.get("notes") or "").strip() or None,
        document_id=doc_id, user_id=current_user.id)
    ActivityLog.record("supplier.pay", user_id=current_user.id, entity="supplier",
                       entity_id=supplier.id, detail=f"{amount:.2f}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("payables.paid"), "success")
    return redirect(url_for("finance.supplier_statement", supplier_id=supplier_id))


@finance_bp.route("/doctor-payouts")
@module_required(MODULE)
def doctor_payouts():
    """What each doctor has earned, been paid, and is still owed.

    The screen the doctor's own one could not have until now: earning and
    being paid were two different events and only the first was written down,
    so "what am I still owed" had no subtrahend.

    Earned is over all time, because a balance is. The list beside it is the
    payments themselves, newest first, because the question after "how much"
    is always "when, and out of which drawer".
    """
    from app.models import DOCTOR_PAYOUT_METHODS, CashAccount, DoctorPayout
    from app.utils import doctor_work
    from app.utils.appointments import list_doctors

    rows = []
    for doctor in list_doctors():
        standing = doctor_work.account(doctor.id)
        if standing["earned"] or standing["paid"]:
            rows.append(dict(standing, doctor=doctor))
    # Most owed first: the list is opened to answer "who is waiting".
    rows.sort(key=lambda r: -r["balance"])

    recent = (DoctorPayout.query
              .order_by(DoctorPayout.paid_on.desc(), DoctorPayout.id.desc())
              .limit(50).all())
    return render_template(
        "finance/doctor_payouts.html", rows=rows, recent=recent,
        tills=CashAccount.active(), methods=DOCTOR_PAYOUT_METHODS,
        totals={"earned": round(sum(r["earned"] for r in rows), 2),
                "paid": round(sum(r["paid"] for r in rows), 2),
                "balance": round(sum(r["balance"] for r in rows), 2),
                # What has actually come in against what was earned, and who
                # the rest is owed by. The screen hides these three entirely
                # when nothing is outstanding from anybody, so a cash clinic
                # sees exactly the screen it saw yesterday.
                "collected": round(sum(r["collected"] for r in rows), 2),
                "from_family": round(sum(r["from_family"] for r in rows), 2),
                "from_payer": round(sum(r["from_payer"] for r in rows), 2)})


@finance_bp.route("/doctor-payouts/pay", methods=["POST"])
@module_required(MODULE)
@once_per_form
def doctor_pay():
    """Record money handed to a doctor.

    It comes out of a till and belongs to a shift, for the reason an expense
    does: pay 2,000 from the reception drawer without saying so and the drawer
    is 2,000 short at close, with the variance on the cashier.

    It also posts — Dr doctor shares / Cr the till. Money that left the drawer
    and never reached the income statement makes a clinic's profit read higher
    than it is by exactly what it pays its doctors.
    """
    from app.models import DoctorPayout, User
    from app.utils.accounting import post_doctor_payout
    from app.utils.appointments import list_doctors

    doctor = db.get_or_404(User, request.form.get("doctor_id", type=int) or 0)
    # Checked against the list the screen was drawn from, not trusted. A payout
    # to somebody who is not a practitioner would leave the till and reach the
    # ledger, and then never appear on this screen again — money out of the
    # drawer with nowhere in the program that shows it.
    if doctor.id not in {d.id for d in list_doctors()}:
        flash(t("payouts.not_a_doctor"), "danger")
        return redirect(url_for("finance.doctor_payouts"))

    amount = round(request.form.get("amount", type=float) or 0, 2)
    if amount <= 0:
        flash(t("payouts.need_amount"), "danger")
        return redirect(url_for("finance.doctor_payouts"))

    method = (request.form.get("method") or "cash").strip()
    payout = DoctorPayout(
        doctor_id=doctor.id, amount=amount, method=method,
        account_id=_out_of_till(request.form.get("account_id", type=int), method),
        shift_id=_current_shift_id() if method == "cash" else None,
        paid_on=parse_date_or_today(request.form.get("paid_on")),
        reference=(request.form.get("reference") or "").strip() or None,
        notes=(request.form.get("notes") or "").strip() or None,
        created_by=current_user.id)
    db.session.add(payout)
    db.session.flush()
    post_doctor_payout(payout, user_id=current_user.id)
    # When the payment was made against an agreed month, say so on the paper.
    # The money leaving the till is the same act either way; this only answers
    # the question somebody asks in March about a payment made in January.
    settlement_id = request.form.get("settlement_id", type=int)
    if settlement_id:
        from app.models import Settlement
        from app.utils import settlement as settle

        statement = db.session.get(Settlement, settlement_id)
        if statement is not None and statement.doctor_id == doctor.id:
            settle.mark_paid(statement, payout)
    ActivityLog.record("doctor.pay", user_id=current_user.id, entity="user",
                       entity_id=doctor.id, detail=f"{amount:.2f}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("payouts.paid_ok"), "success")
    return redirect(_safe_next(request.form.get("next"))
                    or url_for("finance.doctor_payouts"))


# =======================================================================
# The month closed with a doctor
# =======================================================================

@finance_bp.route("/settlements")
@module_required(MODULE)
def settlements():
    """Every statement drawn, and the form that draws the next one."""
    from app.models import Settlement
    from app.utils.appointments import list_doctors

    doctor_id = request.args.get("doctor_id", type=int)
    query = Settlement.query
    if doctor_id:
        query = query.filter(Settlement.doctor_id == doctor_id)
    rows = query.order_by(Settlement.date_from.desc(),
                          Settlement.id.desc()).limit(100).all()

    today = local_today()
    first = today.replace(day=1)
    return render_template("finance/settlements.html", rows=rows,
                           doctors=list_doctors(), doctor_id=doctor_id,
                           month_from=first, month_to=today)


@finance_bp.route("/settlements/draw", methods=["POST"])
@module_required(MODULE)
def settlement_draw():
    """Open a draft statement for one doctor over one period."""
    from app.models import User
    from app.utils import settlement as settle
    from app.utils.appointments import list_doctors

    doctor = db.session.get(User, request.form.get("doctor_id", type=int) or 0)
    if doctor is None or doctor.id not in {d.id for d in list_doctors()}:
        flash(t("payouts.not_a_doctor"), "danger")
        return redirect(url_for("finance.settlements"))

    date_from = _parse_date_arg2(request.form.get("date_from"))
    date_to = _parse_date_arg2(request.form.get("date_to"))
    basis = (request.form.get("basis") or "").strip() or None
    try:
        statement = settle.draw(doctor, date_from, date_to,
                                user=current_user, basis=basis)
    except ValueError as why:
        # The overlap refusal said out loud. Silence here would leave somebody
        # pressing a button that does nothing, and the reason it does nothing
        # is the most useful sentence on the screen.
        db.session.rollback()
        flash(t("settle.already" if "settled" in str(why) else "settle.bad_period"),
              "danger")
        return redirect(url_for("finance.settlements"))

    db.session.commit()
    return redirect(url_for("finance.settlement_view",
                            settlement_id=statement.id))


@finance_bp.route("/settlement/<int:settlement_id>")
@module_required(MODULE)
def settlement_view(settlement_id):
    """One statement — a draft redraws itself, a closed one never moves."""
    from app.models import DOCTOR_PAYOUT_METHODS, CashAccount, Settlement
    from app.utils import settlement as settle

    statement = db.get_or_404(Settlement, settlement_id)
    settle.refresh(statement)
    db.session.commit()
    return render_template("finance/settlement.html", s=statement,
                           tills=CashAccount.active(),
                           methods=DOCTOR_PAYOUT_METHODS)


@finance_bp.route("/settlement/<int:settlement_id>/act", methods=["POST"])
@module_required(MODULE)
def settlement_act(settlement_id):
    """Agree it, or reopen it while the money has not gone."""
    from app.models import Settlement
    from app.utils import settlement as settle

    statement = db.get_or_404(Settlement, settlement_id)
    action = (request.form.get("action") or "").strip()
    if action == "close":
        settle.close(statement, user=current_user,
                     note=request.form.get("note"))
        flash(t("settle.closed"), "success")
    elif action == "reopen" and statement.status == "closed":
        settle.reopen(statement)
        flash(t("settle.reopened"), "info")
    elif action == "delete" and statement.status == "draft":
        db.session.delete(statement)
        db.session.commit()
        flash(t("settle.deleted"), "info")
        return redirect(url_for("finance.settlements"))
    else:
        flash(t("settle.bad_action"), "warning")
    db.session.commit()
    return redirect(url_for("finance.settlement_view",
                            settlement_id=statement.id))


@finance_bp.route("/documents/<int:doc_id>/terms", methods=["POST"])
@module_required(MODULE)
def document_terms(doc_id):
    """Set the purchase-invoice terms on a goods-receipt (supplier invoice no,
    due date, payment terms)."""
    from app.models import StoreDocument

    doc = db.get_or_404(StoreDocument, doc_id)
    doc.supplier_ref = (request.form.get("supplier_ref") or "").strip() or None
    doc.due_date = parse_date_or_today(request.form.get("due_date"), None) \
        if (request.form.get("due_date") or "").strip() else None
    terms = (request.form.get("payment_terms") or "").strip()
    doc.payment_terms = terms if terms in ("cash", "credit", "installments") else None
    db.session.commit()
    flash(t("payables.terms_saved"), "success")
    return redirect(_safe_next(request.form.get("next"))
                    or url_for("finance.payables"))


@finance_bp.route("/payables/<int:supplier_id>/print")
@module_required(MODULE)
def supplier_statement_print(supplier_id):
    """Printable supplier statement (كشف حساب مورد) with a per-print language
    choice (?lang=ar|en), mirroring the patient statement print."""
    from app.models import Supplier
    from app.utils import payables as ap

    lang = request.args.get("lang")
    if lang in ("ar", "en"):
        from app.i18n import get_direction
        g.lang = lang
        g.direction = get_direction(lang)

    supplier = db.get_or_404(Supplier, supplier_id)
    events = ap.supplier_statement(supplier_id)
    summary = {
        "billed": ap.supplier_billed(supplier_id),
        "paid": ap.supplier_paid(supplier_id),
        "balance": ap.supplier_balance(supplier_id),
    }
    return render_template(
        "finance/supplier_statement_print.html", supplier=supplier,
        events=events, summary=summary, today=local_today())


@finance_bp.route("/documents/<int:doc_id>/schedule", methods=["POST"])
@module_required(MODULE)
def document_schedule(doc_id):
    """Build an equal-instalment schedule for a credit goods-receipt."""
    from app.models import StoreDocument
    from app.utils import payables as ap

    doc = db.get_or_404(StoreDocument, doc_id)
    count = request.form.get("count", type=int) or 1
    every = request.form.get("every_days", type=int) or 30
    start = parse_date_or_today(request.form.get("start_date"))
    # A schedule implies credit terms.
    if doc.payment_terms != "installments":
        doc.payment_terms = "installments"
    ap.generate_schedule(doc, count, start, every_days=every)
    flash(t("installments.saved"), "success")
    return redirect(_safe_next(request.form.get("next"))
                    or url_for("finance.supplier_statement",
                               supplier_id=doc.supplier_id))


@finance_bp.route("/installments/<int:inst_id>/pay", methods=["POST"])
@module_required(MODULE)
def installment_pay(inst_id):
    from app.models import SupplierInstallment
    from app.utils import payables as ap

    inst = db.get_or_404(SupplierInstallment, inst_id)
    supplier_id = inst.document.supplier_id if inst.document else None
    ap.pay_installment(inst, method=(request.form.get("method") or "cash"),
                       user_id=current_user.id)
    ActivityLog.record("supplier.installment_pay", user_id=current_user.id,
                       entity="supplier", entity_id=supplier_id,
                       detail=f"{inst.amount:.2f}", ip_address=client_ip())
    db.session.commit()
    flash(t("installments.paid"), "success")
    return redirect(_safe_next(request.form.get("next"))
                    or url_for("finance.supplier_statement", supplier_id=supplier_id))
