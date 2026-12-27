"""Reports module: read-only financial / operational / inventory summaries,
plus analytical (research) and staff-performance dashboards with export."""
import csv
import io
from collections import Counter, defaultdict
from datetime import datetime

from flask import (Response, current_app, flash, g, redirect, render_template, request,
                   url_for)
from flask_login import current_user

from app.blueprints.reports import reports_bp
from app.models import (
    ActivityLog,
    Appointment,
    Diagnosis,
    Invoice,
    Patient,
    PatientVaccine,
    Payment,
    Service,
    User,
    VaccineBrand,
    Vaccine,
    Visit,
)
from app.extensions import db
from app.i18n import t
from app.utils.decorators import admin_required, capability_required, module_required
from app.utils.clock import local_today
from app.utils import money

MODULE = "reports"

AGE_BUCKETS = ["<1", "1-2", "2-5", "5-12", "12+"]


def _age_bucket(patient):
    years = patient.age_parts[0]
    if years < 1:
        return "<1"
    if years < 2:
        return "1-2"
    if years < 5:
        return "2-5"
    if years < 12:
        return "5-12"
    return "12+"


def _range():
    today = local_today()
    def parse(name, default):
        raw = (request.args.get(name) or "").strip()
        if not raw:
            return default
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            return default
    return parse("date_from", today.replace(day=1)), parse("date_to", today)


def _utc_window(date_from, date_to):
    """``(start, end)`` in stored UTC for a range of the clinic's own days.

    The dates a report is asked for are a person's — typed into the two boxes
    at the top, or `local_today()`. Columns like `Payment.paid_at` and
    `Patient.created_at` are naive UTC. Comparing the one against the other
    reads the clinic's midnight as UTC midnight, and everything recorded in the
    hours between the two lands in the wrong month's figures.

    Date columns — `invoice_date`, `visit_date`, `appt_date` — are already the
    clinic's own day and are compared directly. This is only for the moments.
    """
    from app.utils.clock import to_utc

    return (to_utc(datetime.combine(date_from, datetime.min.time())),
            to_utc(datetime.combine(date_to, datetime.max.time())))


@reports_bp.route("/")
@module_required(MODULE)
def index():
    """All reports, searchable, with the person's starred ones first
    (REPORTS_PLAN.md ت-١) — the reports screen's own and the departments'."""
    from app.utils import report_catalog as cat

    cards = cat.visible(current_user)
    mine = cat.stars(current_user)
    return render_template("reports/index.html", cards=cards, groups=cat.GROUPS,
                           starred=[c for ep in mine for c in cards if c["endpoint"] == ep],
                           star_set=set(mine),
                           builder_on=any(c["endpoint"] == "reports.builder" for c in cards))


@reports_bp.route("/star", methods=["POST"])
@module_required(MODULE)
def star():
    """Star or unstar a report for the person pressing it."""
    from app.utils import report_catalog as cat

    cat.toggle_star(current_user, (request.form.get("endpoint") or "").strip())
    db.session.commit()
    return redirect(url_for("reports.index"))


# ================================================ the report builder ========
def _builder_spec(args):
    from flask import abort

    from app.utils import report_builder as rb

    spec = rb.spec_from(args, current_user)
    if spec is None:
        abort(403)
    return spec


def _saved_reports():
    from app.models import SavedReport

    rows = (SavedReport.query
            .filter(db.or_(SavedReport.owner_id == current_user.id, SavedReport.shared.is_(True)))
            .order_by(SavedReport.name).all())
    return ([r for r in rows if r.owner_id == current_user.id],
            [r for r in rows if r.owner_id != current_user.id])


@reports_bp.route("/builder")
@module_required(MODULE)
def builder():
    """The report on your own terms (REPORTS_PLAN.md ت-٢): a source, a period,
    what to count or add up, a split, and a comparison — aggregates only."""
    return _builder_page(_builder_spec(request.args))


def _builder_page(spec, explained=None):
    from urllib.parse import urlencode

    from app.utils import report_ask, report_builder as rb

    table = rb.run(spec, getattr(g, "lang", "ar"))
    mine, shared = _saved_reports()
    return render_template("reports/builder.html", spec=spec, table=table,
                           src=rb.SOURCES[spec["src"]], sources=rb.SOURCES,
                           aggs=rb.AGGS, query=urlencode(rb.query_args(spec)),
                           mine=mine, shared=shared, ask_ready=report_ask.ready(),
                           explained=explained)


_ASK_ERRORS = ("ask_disabled", "empty_question", "no_sources", "not_understood",
               "cannot_answer")


def _ask_error(reply):
    from app.utils import ai

    key = reply.get("error")
    return t("ask.err_" + key) if key in _ASK_ERRORS else ai.error_sentence(key)


@reports_bp.route("/ask", methods=["POST"])
@module_required(MODULE)
def ask_reports():
    """A question in words → a builder report, shown with its settings to
    check and change (REPORTS_PLAN.md ت-٣). Only the question and the
    builder's own words leave the clinic."""
    from app.models import ActivityLog
    from app.utils import ai, report_ask
    from app.utils.decorators import client_ip

    if not report_ask.ready():
        flash(t("ask.err_ask_disabled") if not report_ask.enabled()
              else ai.error_sentence("not_configured"), "warning")
        return redirect(url_for("reports.builder"))
    reply = report_ask.ask(request.form.get("question"), current_user,
                           lang=getattr(g, "lang", "ar"))
    if not reply.get("ok"):
        message = _ask_error(reply)
        if reply.get("understood"):
            message += " — " + reply["understood"]
        flash(message, "warning")
        return redirect(url_for("reports.builder"))
    ActivityLog.record("ai.reports_ask", user_id=current_user.id, ip_address=client_ip())
    db.session.commit()
    flash(t("ask.understood", text=reply["understood"] or reply["question"]), "info")
    if reply["missing"]:
        flash(t("ask.missing", names="، ".join(reply["missing"])), "warning")
    return redirect(url_for("reports.builder") + "?" + reply["query"])


@reports_bp.route("/builder/explain", methods=["POST"])
@module_required(MODULE)
def builder_explain():
    """«Explain the result»: the table's totals, doctors as codes."""
    from urllib.parse import parse_qsl

    from werkzeug.datastructures import MultiDict

    from app.models import ActivityLog
    from app.utils import report_ask, report_builder as rb
    from app.utils.decorators import client_ip

    spec = _builder_spec(MultiDict(parse_qsl(request.form.get("query") or "")))
    if not report_ask.ready():
        reply = {"ok": False, "error": "ask_disabled"}
    else:
        table = rb.run(spec, getattr(g, "lang", "ar"))
        reply = report_ask.explain(spec, table, lang=getattr(g, "lang", "ar"))
    if reply.get("ok"):
        ActivityLog.record("ai.reports_explain", user_id=current_user.id, ip_address=client_ip())
        db.session.commit()
    else:
        reply["message"] = _ask_error(reply)
    return _builder_page(spec, explained=reply)


@reports_bp.route("/builder/export")
@module_required(MODULE)
def builder_export():
    from app.utils import report_builder as rb

    spec = _builder_spec(request.args)
    table = rb.run(spec, getattr(g, "lang", "ar"))
    head, body = rb.export_rows(spec, table)
    fname = f"report_{spec['src']}_{spec['from']}_{spec['to']}"
    if (request.args.get("fmt") or "").lower() == "xlsx":
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.title = "Report"
        ws.sheet_view.rightToLeft = getattr(g, "lang", "ar") == "ar"
        ws.append(head)
        for row in body:
            ws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        return Response(
            buf.getvalue(),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={fname}.xlsx"})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    w.writerows(body)
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={fname}.csv"})


@reports_bp.route("/builder/save", methods=["POST"])
@module_required(MODULE)
def builder_save():
    """Keep the question (not the numbers) under a name, for oneself or the
    team. It runs again on today's data with the opener's permissions."""
    from urllib.parse import parse_qsl, urlencode

    from werkzeug.datastructures import MultiDict

    from app.models import SavedReport
    from app.utils import report_builder as rb

    spec = _builder_spec(MultiDict(parse_qsl(request.form.get("query") or "")))
    query = urlencode(rb.query_args(spec))
    name = (request.form.get("name") or "").strip()[:120]
    if not name:
        flash(t("builder.err_name"), "warning")
        return redirect(url_for("reports.builder") + "?" + query)
    db.session.add(SavedReport(name=name, owner_id=current_user.id, args=query,
                               shared=bool(request.form.get("shared"))))
    db.session.commit()
    flash(t("builder.saved", name=name), "success")
    return redirect(url_for("reports.builder") + "?" + query)


def _own_saved(report_id):
    from flask import abort

    from app.models import SavedReport

    row = db.session.get(SavedReport, report_id)
    if row is None:
        abort(404)
    if row.owner_id != current_user.id and not current_user.is_admin:
        abort(403)
    return row


@reports_bp.route("/builder/<int:report_id>/schedule", methods=["POST"])
@module_required(MODULE)
def builder_schedule(report_id):
    """«ابعته لوحده» — every week or month, by mail or WhatsApp
    (REPORTS_PLAN.md ت-٤, ``utils/report_schedule``)."""
    from app.utils import report_schedule

    row = _own_saved(report_id)
    try:
        report_schedule.set_schedule(row, request.form)
    except report_schedule.ScheduleError as why:
        db.session.rollback()
        flash(t("rsched.err_" + str(why)), "warning")
        return redirect(url_for("reports.builder") + "#saved")
    db.session.commit()
    flash(t("rsched.saved_on" if row.send_every else "rsched.saved_off", name=row.name), "success")
    return redirect(url_for("reports.builder") + "#saved")


@reports_bp.route("/builder/<int:report_id>/send-now", methods=["POST"])
@module_required(MODULE)
def builder_send_now(report_id):
    """Send the last complete period now — to see what will arrive."""
    from app.utils import report_schedule

    row = _own_saved(report_id)
    if not row.send_every:
        flash(t("rsched.err_every"), "warning")
        return redirect(url_for("reports.builder") + "#saved")
    why = report_schedule.send(row, lang=getattr(g, "lang", "ar"))
    db.session.commit()
    if why:
        flash(t("rsched.why_" + why), "warning")
    else:
        flash(t("rsched.sent", to=row.send_to), "success")
    return redirect(url_for("reports.builder") + "#saved")


@reports_bp.route("/builder/<int:report_id>/delete", methods=["POST"])
@module_required(MODULE)
def builder_delete(report_id):
    from flask import abort

    from app.models import SavedReport

    row = db.session.get(SavedReport, report_id)
    if row is None:
        abort(404)
    if row.owner_id != current_user.id and not current_user.is_admin:
        abort(403)
    db.session.delete(row)
    db.session.commit()
    flash(t("builder.deleted", name=row.name), "info")
    return redirect(url_for("reports.builder"))


@reports_bp.route("/financial")
@module_required(MODULE)
def financial():
    date_from, date_to = _range()
    invoices = (
        Invoice.query.filter(Invoice.invoice_date >= date_from,
                             Invoice.invoice_date <= date_to)
        .order_by(Invoice.invoice_date).all()
    )
    billed = round(sum(i.total for i in invoices), 2)
    collected = round(sum(i.paid for i in invoices), 2)
    totals = {
        "count": len(invoices),
        "billed": billed,
        "collected": collected,
        "outstanding": round(billed - collected, 2),
        "discounts": round(sum(i.discount_total for i in invoices), 2),
        "doctor_share": round(sum(i.doctor_share_total for i in invoices), 2),
    }

    by_day = defaultdict(float)
    for i in invoices:
        by_day[i.invoice_date] += i.total
    by_day = sorted(by_day.items())

    # Payment methods (by payment date in range).
    by_method = defaultdict(float)
    paid_from, paid_to = _utc_window(date_from, date_to)
    payments = (
        Payment.query.filter(Payment.paid_at >= paid_from,
                             Payment.paid_at <= paid_to).all()
    )
    for p in payments:
        by_method[p.method] += (p.amount or 0)

    return render_template(
        "reports/financial.html", date_from=date_from, date_to=date_to,
        totals=totals, by_day=by_day,
        by_method=sorted(by_method.items(), key=lambda kv: -kv[1]),
    )


@reports_bp.route("/income")
@module_required(MODULE)
def income():
    """Income statement (F3): revenue vs expenses from the journal, per
    account, for a period — the first true P&L, powered by the auto entries."""
    from app.models import Account, JournalEntry, JournalLine
    from app.extensions import db
    from app.utils.accounting import ensure_seeded

    ensure_seeded()
    date_from, date_to = _range()
    rows = (
        db.session.query(Account, db.func.sum(JournalLine.debit),
                         db.func.sum(JournalLine.credit))
        .join(JournalLine, JournalLine.account_id == Account.id)
        .join(JournalEntry, JournalLine.entry_id == JournalEntry.id)
        .filter(JournalEntry.entry_date >= date_from,
                JournalEntry.entry_date <= date_to,
                Account.type.in_(["revenue", "expense"]))
        .group_by(Account.id).order_by(Account.code).all()
    )
    revenue, expenses = [], []
    for acc, total_d, total_c in rows:
        if acc.type == "revenue":
            amount = round((total_c or 0) - (total_d or 0), 2)
            if amount:
                revenue.append((acc, amount))
        else:
            amount = round((total_d or 0) - (total_c or 0), 2)
            if amount:
                expenses.append((acc, amount))
    total_rev = round(sum(a for _, a in revenue), 2)
    total_exp = round(sum(a for _, a in expenses), 2)
    return render_template(
        "reports/income.html", date_from=date_from, date_to=date_to,
        revenue=revenue, expenses=expenses, total_rev=total_rev,
        total_exp=total_exp, net=round(total_rev - total_exp, 2),
    )


@reports_bp.route("/cost-centres")
@module_required(MODULE)
def cost_centres():
    """Each part of the clinic: what it brought in, what it cost, and what
    is left — adding up to the income statement (``cost_centre_report``)."""
    from datetime import timedelta

    from app.utils import cost_centre_report
    from app.utils.accounting import ensure_seeded

    ensure_seeded()
    date_from, date_to = _range()
    today = local_today()
    first = today.replace(day=1)
    last_month_end = first - timedelta(days=1)
    presets = [
        ("this_month", first, today),
        ("last_month", last_month_end.replace(day=1), last_month_end),
        ("this_year", today.replace(month=1, day=1), today),
    ]
    return render_template(
        "reports/cost_centres.html",
        report=cost_centre_report.report(date_from, date_to),
        presets=presets, date_from=date_from, date_to=date_to)


AGING_BUCKETS = [(0, 30), (31, 60), (61, 90), (91, None)]


@reports_bp.route("/ar-aging")
@module_required(MODULE)
def ar_aging():
    """AR aging (أعمار الديون): every unpaid balance bucketed by how long it
    has been outstanding, grouped per patient — the collection to-do list."""
    today = local_today()
    open_invoices = [i for i in Invoice.query
                     .filter(Invoice.status.in_(["unpaid", "partial"])).all()
                     if i.balance > 0.009]
    per_patient = {}
    totals = [0.0] * len(AGING_BUCKETS)
    for inv in open_invoices:
        age = (today - inv.invoice_date).days if inv.invoice_date else 0
        idx = next(i for i, (lo, hi) in enumerate(AGING_BUCKETS)
                   if age >= lo and (hi is None or age <= hi))
        row = per_patient.setdefault(inv.patient_id, {
            "patient": inv.patient, "buckets": [0.0] * len(AGING_BUCKETS),
            "total": 0.0, "count": 0,
        })
        row["buckets"][idx] = round(row["buckets"][idx] + inv.balance, 2)
        row["total"] = round(row["total"] + inv.balance, 2)
        row["count"] += 1
        totals[idx] = round(totals[idx] + inv.balance, 2)
    rows = sorted(per_patient.values(), key=lambda r: -r["total"])
    return render_template(
        "reports/ar_aging.html", rows=rows, totals=totals,
        grand=round(sum(totals), 2), today=today,
    )


def _as_of():
    """Single ``?as_of=`` cut-off date for the cumulative statements
    (trial balance / balance sheet); defaults to today."""
    raw = (request.args.get("as_of") or "").strip()
    if raw:
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            pass
    return local_today()


def _ledger_movements(as_of):
    """Cumulative (debit_sum, credit_sum) per account up to and including
    ``as_of``, keyed by Account — the raw material for both statements."""
    from app.extensions import db
    from app.models import Account, JournalEntry, JournalLine
    from app.utils.accounting import ensure_seeded

    ensure_seeded()
    rows = (
        db.session.query(Account, db.func.sum(JournalLine.debit),
                         db.func.sum(JournalLine.credit))
        .join(JournalLine, JournalLine.account_id == Account.id)
        .join(JournalEntry, JournalLine.entry_id == JournalEntry.id)
        .filter(JournalEntry.entry_date <= as_of)
        .group_by(Account.id).order_by(Account.code).all()
    )
    return [(acc, round(d or 0, 2), round(c or 0, 2)) for acc, d, c in rows]


@reports_bp.route("/trial-balance")
@module_required(MODULE)
def trial_balance():
    """Trial balance (ميزان المراجعة): every account's net balance on its
    natural side as of a date. Total debits must equal total credits — the
    books' self-check, straight from the auto-posted journal."""
    as_of = _as_of()
    rows = []
    total_d = total_c = 0.0
    for acc, d, c in _ledger_movements(as_of):
        net = round(d - c, 2)
        if abs(net) < 0.005:
            continue
        # Placement is purely by the sign of net movement: a net debit
        # (net>0) sits in the debit column, a net credit in the credit column.
        on_debit = net > 0
        amount = abs(net)
        rows.append({"acc": acc,
                     "debit": amount if on_debit else 0.0,
                     "credit": amount if not on_debit else 0.0})
        total_d += amount if on_debit else 0.0
        total_c += amount if not on_debit else 0.0
    return render_template(
        "reports/trial_balance.html", rows=rows, as_of=as_of,
        total_debit=round(total_d, 2), total_credit=round(total_c, 2),
        balanced=abs(total_d - total_c) < 0.01,
    )


@reports_bp.route("/balance-sheet")
@module_required(MODULE)
def balance_sheet():
    """Balance sheet (الميزانية العمومية): assets vs liabilities + equity as
    of a date. Retained earnings for the period (revenue − expenses) is folded
    into equity so the sheet balances against the auto-posted journal."""
    as_of = _as_of()
    assets, liabilities, equity = [], [], []
    net_income = 0.0
    for acc, d, c in _ledger_movements(as_of):
        if acc.type == "asset":
            bal = round(d - c, 2)
            if abs(bal) >= 0.005:
                assets.append((acc, bal))
        elif acc.type == "liability":
            bal = round(c - d, 2)
            if abs(bal) >= 0.005:
                liabilities.append((acc, bal))
        elif acc.type == "equity":
            bal = round(c - d, 2)
            if abs(bal) >= 0.005:
                equity.append((acc, bal))
        elif acc.type == "revenue":
            net_income += round(c - d, 2)
        elif acc.type == "expense":
            net_income -= round(d - c, 2)
    net_income = round(net_income, 2)
    total_assets = round(sum(b for _, b in assets), 2)
    total_liab = round(sum(b for _, b in liabilities), 2)
    total_equity = round(sum(b for _, b in equity) + net_income, 2)
    total_le = round(total_liab + total_equity, 2)
    return render_template(
        "reports/balance_sheet.html", as_of=as_of,
        assets=assets, liabilities=liabilities, equity=equity,
        net_income=net_income, total_assets=total_assets,
        total_liab=total_liab, total_equity=total_equity, total_le=total_le,
        balanced=abs(total_assets - total_le) < 0.01,
    )


@reports_bp.route("/vat")
@module_required(MODULE)
def vat_summary():
    """Output-VAT summary (ملخص ض.ق.م): the tax collected on tax invoices in a
    period — the output side of the VAT return. Input VAT (on purchases) is not
    tracked yet, so VAT payable here equals output VAT."""
    from app.utils.einvoice import get_config as eta_config

    date_from, date_to = _range()
    cfg = eta_config()
    rate = cfg["vat_rate"]

    invoices = (Invoice.query
                .filter(Invoice.invoice_date >= date_from,
                        Invoice.invoice_date <= date_to)
                .order_by(Invoice.invoice_date).all())

    taxable_base = exempt_base = output_vat = 0.0
    tax_count = 0
    by_month = defaultdict(lambda: {"base": 0.0, "vat": 0.0, "count": 0})
    for inv in invoices:
        base = inv.total
        if inv.is_tax:
            vat = money.percent(base, rate)
            taxable_base += base
            output_vat += vat
            tax_count += 1
            key = inv.invoice_date.strftime("%Y-%m")
            by_month[key]["base"] = round(by_month[key]["base"] + base, 2)
            by_month[key]["vat"] = round(by_month[key]["vat"] + vat, 2)
            by_month[key]["count"] += 1
        else:
            exempt_base += base

    totals = {
        "taxable_base": round(taxable_base, 2),
        "exempt_base": round(exempt_base, 2),
        "output_vat": round(output_vat, 2),
        "gross": round(taxable_base + output_vat, 2),
        "tax_count": tax_count,
        "rate": rate,
    }
    months = sorted(by_month.items())
    return render_template(
        "reports/vat_summary.html", date_from=date_from, date_to=date_to,
        totals=totals, months=months,
    )


def _apply_print_lang():
    """Per-print language choice (?lang=ar|en) so a statement can be handed to
    the family in either language regardless of the staff UI language."""
    lang = request.args.get("lang")
    if lang in ("ar", "en"):
        from app.i18n import get_direction

        g.lang = lang
        g.direction = get_direction(lang)


def _delta(e):
    """Signed effect of an event on the running balance (owed by the patient).

    A cancellation takes the charge back off, which is what makes a fully
    refunded invoice settle at nothing instead of reading as a debt.
    """
    return e["amount"] if e["kind"] in ("invoice", "refund") else -e["amount"]


def _statement_range():
    """The optional ``?from=``/``?to=`` window a statement is printed for."""
    from datetime import date as _date

    def parse(name):
        raw = (request.args.get(name) or "").strip()
        try:
            return _date.fromisoformat(raw) if raw else None
        except ValueError:
            return None

    return parse("from"), parse("to")


def _statement_events(patient_ids):
    """Every billing event for these patients, oldest first.

    Pulled out of :func:`patient_statement` when the family sheet was added,
    and pulled out rather than copied on purpose. A statement is the paper a
    family argues with, and two functions building one would eventually
    disagree about the awkward row — the cancelled-and-refunded invoice below,
    which is exactly the case that had already been got wrong once.

    A family's sheet is the same events for more than one child, so the only
    difference is how many ids go in.
    """
    events = []
    for inv in Invoice.query.filter(Invoice.patient_id.in_(patient_ids)).all():
        # Carried on every row so the family sheet can say which child it
        # belongs to. The per-patient sheet ignores it — there is only one.
        who = inv.patient_id
        events.append({"date": inv.invoice_date, "kind": "invoice",
                       "ref": inv.invoice_number, "amount": inv.total,
                       "patient_id": who})
        # An invoice closed by a refund was cancelled, and the statement has
        # to say so or its own arithmetic demands the money back: charge 200,
        # pay 200, refund 200 adds to 200 owed, which is how a family came to
        # be handed a bill for a visit that was called off and repaid.
        #
        # Shown as its own line rather than by dropping the three rows above.
        # A statement is a history as well as a total — "this was billed,
        # paid, refunded and cancelled" is the thing the reader needs, and
        # silently removing it leaves them unable to see why.
        if inv.refunded_at is not None:
            events.append({
                "date": inv.refunded_at.date(), "kind": "cancelled",
                "ref": inv.invoice_number, "amount": inv.total,
                "patient_id": who})
        for pay in inv.payments:
            events.append({
                "date": pay.paid_at.date() if pay.paid_at else inv.invoice_date,
                "kind": "refund" if pay.kind == "refund" else "payment",
                "ref": inv.invoice_number, "amount": pay.amount or 0,
                "patient_id": who,
            })
    events.sort(key=lambda e: (e["date"] or local_today(), e["kind"]))
    return events


def _statement_totals(events, date_from, date_to):
    """The rows to print, the balance carried in, and the totals under them.

    ``opening`` is the net of everything strictly before the range start, so
    the in-range rows continue a running balance rather than starting one — a
    statement for March that opens at zero is a statement that quietly forgives
    February.
    """
    opening = 0.0
    if date_from:
        opening = round(sum(_delta(e) for e in events
                            if e["date"] and e["date"] < date_from), 2)
    shown = [e for e in events
             if (not date_from or (e["date"] and e["date"] >= date_from))
             and (not date_to or (e["date"] and e["date"] <= date_to))]

    balance = opening
    for e in shown:
        balance = round(balance + _delta(e), 2)
        e["balance"] = balance
    summary = {
        "billed": round(sum(e["amount"] for e in shown if e["kind"] == "invoice")
                        - sum(e["amount"] for e in shown
                              if e["kind"] == "cancelled"), 2),
        "paid": round(sum(e["amount"] for e in shown if e["kind"] == "payment"), 2),
        "refunded": round(sum(e["amount"] for e in shown if e["kind"] == "refund"), 2),
        "balance": balance,
    }
    return shown, opening, summary


@reports_bp.route("/statement/<int:patient_id>")
@module_required(MODULE)
def patient_statement(patient_id):
    """Printable patient statement (كشف حساب): invoices and payments in
    chronological order with a running balance. Supports an optional date range
    (?from=&to=) with a carried-forward opening balance, and a per-print
    language choice (?lang=)."""
    from app.extensions import db

    _apply_print_lang()
    patient = db.get_or_404(Patient, patient_id)
    date_from, date_to = _statement_range()
    shown, opening, summary = _statement_totals(
        _statement_events([patient.id]), date_from, date_to)
    return render_template("reports/statement.html", patient=patient,
                           events=shown, summary=summary,
                           opening=opening, date_from=date_from, date_to=date_to,
                           today=local_today())


@reports_bp.route("/family-statement/<int:family_id>")
@module_required(MODULE)
def family_statement(family_id):
    """One sheet for the whole family (كشف حساب الأسرة).

    Asked for because a clinic bills children and a **family** pays. Two
    siblings seen the same week are two statements, and the guardian standing
    at the desk wants one number — so the desk was adding them up by hand,
    which is where a sibling gets left out of the total nobody re-checked.

    The children's rows are merged into one chronological run, and each row
    says which child it belongs to. Not a total per child stacked up: a family
    argues with a statement line by line, and "which visit was this?" is
    unanswerable from a column of subtotals.

    **It computes nothing of its own.** The events, the running balance and the
    totals all come from the same two functions the per-patient sheet uses, so
    the family's arithmetic cannot drift from the child's — including the
    cancelled-and-refunded case that had already been got wrong once.
    """
    from app.extensions import db
    from app.models import Family

    _apply_print_lang()
    family = db.get_or_404(Family, family_id)
    # Ordered so the sheet reads the same way twice, and so a child with no
    # invoices still appears in the header — "nobody billed Yusuf" is a fact
    # the reader needs, and an empty statement is how they see it.
    children = sorted(family.patients or [], key=lambda p: p.id)
    by_id = {p.id: p for p in children}

    date_from, date_to = _statement_range()
    events = _statement_events(list(by_id)) if by_id else []
    for e in events:
        e["patient"] = by_id.get(e.get("patient_id"))
    shown, opening, summary = _statement_totals(events, date_from, date_to)
    # The number the desk would ring about this sheet: the primary contact if
    # somebody marked one, else any parent who left a phone.
    parents = sorted(family.parents or [],
                     key=lambda p: (not p.is_primary_contact, p.id))
    guardian_phone = next((p.phone for p in parents if p.phone), None)
    return render_template("reports/family_statement.html", family=family,
                           children=children, events=shown, summary=summary,
                           guardian_phone=guardian_phone,
                           opening=opening, date_from=date_from, date_to=date_to,
                           today=local_today())


@reports_bp.route("/operational")
@module_required(MODULE)
def operational():
    date_from, date_to = _range()

    appts = Appointment.query.filter(Appointment.appt_date >= date_from,
                                     Appointment.appt_date <= date_to).all()
    by_status = defaultdict(int)
    for a in appts:
        by_status[a.status] += 1

    joined_from, joined_to = _utc_window(date_from, date_to)
    new_patients = Patient.query.filter(
        Patient.created_at >= joined_from,
        Patient.created_at <= joined_to).count()
    visits = Visit.query.filter(Visit.visit_date >= date_from,
                                Visit.visit_date <= date_to).count()
    doses = PatientVaccine.query.filter(PatientVaccine.given_date >= date_from,
                                        PatientVaccine.given_date <= date_to).count()

    # --- GAHAR quality indicators ----------------------------------------
    total = len(appts)

    def _pct(n):
        return round(100.0 * n / total, 1) if total else 0.0

    def _avg_minutes(pairs):
        vals = [(b - a).total_seconds() / 60.0 for a, b in pairs
                if a and b and b >= a]
        return round(sum(vals) / len(vals), 1) if vals else None

    quality = {
        "completion_pct": _pct(by_status.get("completed", 0)),
        "cancellation_pct": _pct(by_status.get("cancelled", 0)),
        "no_show_pct": _pct(by_status.get("no_show", 0)),
        "avg_wait": _avg_minutes([(a.checked_in_at, a.started_at) for a in appts]),
        "avg_consult": _avg_minutes([(a.started_at, a.completed_at) for a in appts]),
    }
    # The same period, read properly: one "average wait" spans two queues with
    # two different owners — the front desk's and the doctor's door — and a
    # clinic cannot act on the sum of them. Medians, because one record left
    # open over lunch redraws a mean. The GAHAR averages above stay as they
    # are; that indicator set is defined as an average and changing what it
    # means under the same name would be worse than showing both.
    from app.utils.waiting import summarise
    timing = summarise(appts)
    invoices = Invoice.query.filter(Invoice.invoice_date >= date_from,
                                    Invoice.invoice_date <= date_to).all()
    unpaid = sum(1 for i in invoices if i.status in ("unpaid", "partial"))
    quality["unpaid_pct"] = round(100.0 * unpaid / len(invoices), 1) if invoices else 0.0

    return render_template(
        "reports/operational.html", date_from=date_from, date_to=date_to,
        by_status=sorted(by_status.items(), key=lambda kv: -kv[1]),
        appts_total=len(appts), new_patients=new_patients,
        visits=visits, doses=doses, quality=quality, timing=timing,
    )


@reports_bp.route("/inventory")
@module_required(MODULE)
def inventory():
    brands = (
        VaccineBrand.query.join(Vaccine).filter(Vaccine.is_mandatory.is_(False))
        .order_by(Vaccine.sort_order, VaccineBrand.name).all()
    )
    rows, total_units, total_value = [], 0, 0.0
    alerts = {"expired": 0, "near_expiry": 0, "low": 0, "out": 0}
    for b in brands:
        stock = b.stock
        cost = b.purchase_price or 0
        value = round(stock * cost, 2)
        total_units += stock
        total_value += value
        for batch in b.batches:
            s = batch.status
            if s in alerts:
                alerts[s] += 1
        rows.append({"brand": b, "stock": stock, "value": value})

    return render_template(
        "reports/inventory.html", rows=rows, alerts=alerts,
        total_units=total_units, total_value=round(total_value, 2),
    )


# ====================================================== analytics ==========
def _analytics_rows(date_from, date_to):
    """Case rows in range: (date, file/anon, age_label, age_bucket, gender,
    dx_type, code, title) joined diagnosis → visit → patient."""
    q = (Diagnosis.query.join(Visit, Diagnosis.visit_id == Visit.id)
         .filter(Visit.visit_date >= date_from, Visit.visit_date <= date_to)
         .order_by(Visit.visit_date))
    rows = []
    for dx in q.all():
        p = dx.visit.patient
        if p is None:
            continue
        years, months = p.age_parts
        rows.append({
            "date": dx.visit.visit_date.isoformat(),
            "file": p.patient_number,
            "age": f"{years}y {months}m" if years else f"{months}m",
            "bucket": _age_bucket(p),
            "gender": p.gender,
            "dx_type": dx.dx_type,
            "code": dx.code or "",
            "title": dx.title,
        })
    return rows


@reports_bp.route("/analytics")
@module_required(MODULE)
def analytics():
    date_from, date_to = _range()
    rows = _analytics_rows(date_from, date_to)
    top_dx = Counter(r["title"] for r in rows).most_common(15)
    by_gender = Counter(r["gender"] for r in rows)
    by_age = Counter(r["bucket"] for r in rows)
    age_rows = [(b, by_age.get(b, 0)) for b in AGE_BUCKETS]
    return render_template(
        "reports/analytics.html", date_from=date_from, date_to=date_to,
        total=len(rows), top_dx=top_dx,
        by_gender=sorted(by_gender.items()), age_rows=age_rows,
    )


@reports_bp.route("/analytics/export")
@module_required(MODULE)
def analytics_export():
    date_from, date_to = _range()
    rows = _analytics_rows(date_from, date_to)
    headers = ["date", "file", "age", "bucket", "gender", "dx_type", "code", "title"]
    fmt = (request.args.get("fmt") or "csv").lower()
    fname = f"analytics_{date_from}_{date_to}"

    if fmt == "xlsx":
        try:
            from openpyxl import Workbook
        except ImportError:
            fmt = "csv"  # fall back if openpyxl is unavailable
        else:
            wb = Workbook(); ws = wb.active; ws.title = "Cases"
            ws.append(headers)
            for r in rows:
                ws.append([r[h] for h in headers])
            buf = io.BytesIO(); wb.save(buf); buf.seek(0)
            return Response(
                buf.read(),
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": f"attachment; filename={fname}.xlsx"})

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=headers)
    w.writeheader()
    w.writerows(rows)
    return Response(
        "﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}.csv"})


# ================================================ staff performance =========
@reports_bp.route("/discounts")
@module_required(MODULE)
def discounts():
    """Who actually got a discount, how much, and who gave it.

    The discounts screen says what the clinic *offers*. This says what it
    **gave away** — a different question, and the one with money in it. A
    clinic can have four named discounts and no idea that one of them is
    costing it more than the other three together, or that most of what went
    out was not a named discount at all: it was typed line by line by
    whoever was on the till.

    That last distinction is the point of the split below. A rule the clinic
    decided on and a number somebody entered by hand are the same amount of
    money and completely different problems.
    """
    from app.models import Invoice, InvoiceItem, User

    date_from, date_to = _range()
    rows = (Invoice.query
            .filter(Invoice.invoice_date >= date_from,
                    Invoice.invoice_date <= date_to,
                    Invoice.status != "cancelled")
            .order_by(Invoice.invoice_date.desc(), Invoice.id.desc()).all())

    given, gross_total, by_rule, by_user = [], 0.0, {}, {}
    for invoice in rows:
        amount = invoice.discount_total
        if amount <= 0:
            continue
        gross_total += amount
        # Named or hand-typed. An invoice carries the rule it was billed
        # under; a line discounted without one was somebody's decision at the
        # counter, and that is worth being able to total on its own.
        label = invoice.discount_name or None
        slot = by_rule.setdefault(label or "", {"name": label, "total": 0.0,
                                                "count": 0})
        slot["total"] += amount
        slot["count"] += 1
        who = invoice.creator
        entry = by_user.setdefault(invoice.created_by or 0,
                                   {"user": who, "total": 0.0, "count": 0})
        entry["total"] += amount
        entry["count"] += 1
        given.append({"invoice": invoice, "amount": round(amount, 2),
                      "rule": label,
                      "gross": round(sum(i.gross for i in invoice.items), 2)})

    for slot in by_rule.values():
        slot["total"] = round(slot["total"], 2)
    for entry in by_user.values():
        entry["total"] = round(entry["total"], 2)

    billed = round(sum(sum(i.gross for i in inv.items) for inv in rows), 2)
    return render_template(
        "reports/discounts.html", rows=given,
        by_rule=sorted(by_rule.values(), key=lambda r: -r["total"]),
        by_user=sorted(by_user.values(), key=lambda r: -r["total"]),
        total=round(gross_total, 2), billed=billed,
        # What share of everything billed was given away. A number nobody can
        # put in context is a number nobody acts on.
        share=round(gross_total * 100.0 / billed, 1) if billed else 0,
        date_from=date_from, date_to=date_to)


@reports_bp.route("/loyalty")
@module_required(MODULE)
def loyalty():
    """«🎁 تقرير نقاط الولاء» (LOYALTY_PLAN.md ن-٥): points earned and taken
    in the period, what the discounts taken were worth, and what the clinic
    owes families today if every point went on the best discount."""
    from app.utils import loyalty as ly

    date_from, date_to = _range()
    return render_template("reports/loyalty.html", rep=ly.report(date_from, date_to),
                           date_from=date_from, date_to=date_to)


@reports_bp.route("/staff")
@module_required(MODULE)
def staff():
    date_from, date_to = _range()
    doctors = User.query.filter_by(role="doctor").order_by(User.full_name).all()
    rows = []
    for doc in doctors:
        visits = Visit.query.filter(
            Visit.doctor_id == doc.id,
            Visit.visit_date >= date_from, Visit.visit_date <= date_to).count()
        invs = Invoice.query.filter(
            Invoice.doctor_id == doc.id,
            Invoice.invoice_date >= date_from, Invoice.invoice_date <= date_to).all()
        billed = round(sum(i.total for i in invs), 2)
        collected = round(sum(i.paid for i in invs), 2)
        commission = round(sum(i.doctor_share_total for i in invs), 2)
        rows.append({
            "doctor": doc, "visits": visits, "invoices": len(invs),
            "billed": billed, "collected": collected, "commission": commission,
        })
    rows.sort(key=lambda r: -r["collected"])
    totals = {
        "visits": sum(r["visits"] for r in rows),
        "billed": round(sum(r["billed"] for r in rows), 2),
        "collected": round(sum(r["collected"] for r in rows), 2),
        "commission": round(sum(r["commission"] for r in rows), 2),
    }
    return render_template(
        "reports/staff.html", date_from=date_from, date_to=date_to,
        rows=rows, totals=totals)


@reports_bp.route("/staff/<int:doctor_id>")
@module_required(MODULE)
def staff_statement(doctor_id):
    """Printable account statement for one doctor: case counts + doctor share
    broken down by service (how many exams / consultations / etc.)."""
    from app.extensions import db

    doctor = db.get_or_404(User, doctor_id)
    date_from, date_to = _range()

    # The same calculation the doctor's own screen reads. It was written out
    # here first; keeping a second copy of it would be two answers to "what am
    # I owed", which is the one number a program must never be vague about.
    from app.utils import doctor_work
    from flask import g

    work = doctor_work.summary(doctor_id, date_from, date_to,
                               getattr(g, "lang", "ar"))
    breakdown = [{"label": r["label"], "count": r["count"],
                  "gross": r["gross"], "doctor": r["share"]}
                 for r in work["services"]]
    totals = {
        "visits": Visit.query.filter(
            Visit.doctor_id == doctor_id,
            Visit.visit_date >= date_from,
            Visit.visit_date <= date_to).count(),
        "cases": work["cases"],
        "billed": work["money"]["billed"],
        "collected": work["money"]["collected"],
        "commission": work["money"]["share"],
    }
    return render_template(
        "reports/staff_statement.html", doctor=doctor,
        date_from=date_from, date_to=date_to,
        breakdown=breakdown, totals=totals)


@reports_bp.route("/vaccines")
@module_required(MODULE)
def vaccines():
    """Vaccine profit/loss: per brand, doses given in range with revenue, cost,
    doctor fees and the clinic's margin — so the clinic sees if it profits."""
    date_from, date_to = _range()
    given = PatientVaccine.query.filter(
        PatientVaccine.event_type == "given",
        PatientVaccine.given_outside.is_(False),
        PatientVaccine.given_date >= date_from,
        PatientVaccine.given_date <= date_to).all()

    grouped = {}
    for pv in given:
        b = pv.brand
        if b is None:
            continue
        grouped.setdefault(b.id, {"brand": b, "count": 0})["count"] += 1

    rows = []
    for g in grouped.values():
        b, n = g["brand"], g["count"]
        rows.append({
            "brand": b, "count": n,
            "revenue": round((b.price or 0) * n, 2),
            "cost": round((b.purchase_price or 0) * n, 2),
            "doctor": round((b.doctor_fee or 0) * n, 2),
            "margin": round(b.clinic_margin * n, 2),
        })
    rows.sort(key=lambda r: -r["margin"])
    totals = {k: round(sum(r[k] for r in rows), 2)
              for k in ("revenue", "cost", "doctor", "margin")}
    totals["count"] = sum(r["count"] for r in rows)
    return render_template(
        "reports/vaccines.html", date_from=date_from, date_to=date_to,
        rows=rows, totals=totals)


# ------------------------------------------- the parents' page — أ-٧ ----
@reports_bp.route("/parents-online", methods=["GET", "POST"])
@module_required(MODULE)
@admin_required
def parents_online():
    """«📈 الأهل أونلاين — المتابعة» (PARENTS_ONLINE_PLAN.md أ-٧): pages made
    and opened, the channel, country, device and hour they were opened from,
    wrong tries with the child's file one press away, and what families did
    from the page. «حدّث الأرقام» copies the Worker's counts here first."""
    from app.utils import parents_outside as po
    from app.utils import parents_stats as ps

    if request.method == "POST":
        if not po.configured():
            flash(t("parents_online.not_configured"), "warning")
        else:
            try:
                n = ps.pull()
                flash(t("parents_stats.pulled", n=n), "success")
            except po.OutsideError as exc:
                current_app.logger.info("parents stats: %s", exc)
                flash(t("parents_stats.pull_failed"), "danger")
        return redirect(url_for("reports.parents_online", **request.args))
    date_from, date_to = _range()
    rep = ps.report(date_from, date_to)
    lang = getattr(g, "lang", "ar")
    resend = {p.id: ps.resend(p, lang) for p in rep["reach"]["never"]}
    return render_template("reports/parents_online.html", date_from=date_from, date_to=date_to,
                           rep=rep, resend=resend, configured=po.configured())


@reports_bp.route("/parents-online/vax-money", methods=["POST"])
@module_required(MODULE)
@admin_required
def parents_vax_money():
    """The money next to «اتطعّم»: the dose alone, or the whole visit. Kept,
    so the screen and the Excel file both open on the choice."""
    from app.models import Setting
    from app.utils import parents_stats as ps

    mode = request.form.get("mode")
    if mode in ps.MONEY_MODES:
        Setting.set(ps.MONEY_KEY, mode)
        db.session.commit()
    back = {k: v for k, v in request.form.items() if k in ("date_from", "date_to", "from", "to")}
    return redirect(url_for("reports.parents_online", **back) + "#vax-money")


@reports_bp.route("/parents-online/export.xlsx")
@module_required(MODULE)
@admin_required
def parents_online_export():
    """The follow-up screen as an Excel file (أ-٧ §5)."""
    from app.utils import parents_stats as ps

    date_from, date_to = _range()
    return Response(ps.workbook(date_from, date_to, getattr(g, "lang", "ar")),
                    mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition":
                             f"attachment; filename=parents_online_{date_from}_{date_to}.xlsx"})


# ------------------------------------------- the medical record review ----
# GAHAR IMT.09. It lives under reports because evidence 3 is *"the hospital
# leaders are reported on the medical record review's findings"* — this is
# that report, and the leaders are already standing here.


@reports_bp.route("/record-review")
@module_required(MODULE)
@admin_required
def record_review():
    """Every round so far, and whether the next one is owed."""
    from app.utils import record_review as review

    return render_template(
        "reports/record_review.html", rounds=review.rounds(),
        # «at least quarterly» (f). ``None`` for a clinic that has never run
        # one — which is not "overdue since the beginning of time", and the
        # screen says so in those words instead.
        due=review.next_due(), overdue=review.overdue(),
        percent=review.SAMPLE_PERCENT, today=local_today())


@reports_bp.route("/record-review/run", methods=["POST"])
@module_required(MODULE)
@admin_required
def record_review_run():
    """Draw a sample and read it. Nothing is judged — findings are counted."""
    from app.utils import record_review as review

    row = review.run(start=_a_date(request.form.get("start")),
                     end=_a_date(request.form.get("end")),
                     user=current_user)
    db.session.commit()
    if not row.sampled:
        # An empty period is not a review of a clean quarter. Said plainly,
        # because a round of nought files that looked like a pass would be
        # the worst evidence this screen could produce.
        flash(t("record_review.drew_nothing"), "warning")
    return redirect(url_for("reports.record_review_round", review_id=row.id))


@reports_bp.route("/record-review/<int:review_id>")
@module_required(MODULE)
@admin_required
def record_review_round(review_id):
    """One round: what was drawn, what was found, who took part."""
    from app.models.record_review import RecordReview
    from app.utils import record_review as review

    row = RecordReview.query.get_or_404(review_id)
    return render_template(
        "reports/record_review_round.html", round=row,
        summary=review.summarise(row), clean=review.clean_files(row),
        standard_of=review.STANDARD_OF,
        doctors=User.query.filter(User.is_active.is_(True))
        .order_by(User.full_name).all())


@reports_bp.route("/record-review/<int:review_id>/member", methods=["POST"])
@module_required(MODULE)
@admin_required
def record_review_member(review_id):
    """Who took part — IMT.09 (d)."""
    from app.models.record_review import RecordReview
    from app.utils import record_review as review

    row = RecordReview.query.get_or_404(review_id)
    who = User.query.get(request.form.get("user_id", type=int))
    if review.add_member(row, who,
                         discipline=request.form.get("discipline")) is None:
        flash(t("record_review.already_a_member"), "warning")
        return redirect(url_for("reports.record_review_round", review_id=row.id))
    db.session.commit()
    flash(t("common.saved"), "success")
    return redirect(url_for("reports.record_review_round", review_id=row.id))


@reports_bp.route("/record-review/<int:review_id>/reported", methods=["POST"])
@module_required(MODULE)
@admin_required
def record_review_reported(review_id):
    """Evidence 3 — the leaders have been told."""
    from app.models.record_review import RecordReview
    from app.utils import record_review as review

    row = RecordReview.query.get_or_404(review_id)
    if review.report_to_leaders(row, user=current_user) is None:
        flash(t("record_review.already_reported"), "warning")
        return redirect(url_for("reports.record_review_round", review_id=row.id))
    db.session.commit()
    flash(t("record_review.reported"), "success")
    return redirect(url_for("reports.record_review_round", review_id=row.id))


@reports_bp.route("/record-review/<int:review_id>/action", methods=["POST"])
@module_required(MODULE)
@admin_required
def record_review_action(review_id):
    """Evidence 4 — what was done about it, and the legibility judgement (e)."""
    from app.models.record_review import RecordReview
    from app.utils import record_review as review

    row = RecordReview.query.get_or_404(review_id)
    # (e)'s second half is a person's, so it is saved whatever else happens —
    # including on its own.
    row.legibility_note = (request.form.get("legibility") or "").strip() or None
    if review.record_action(row, request.form.get("action"),
                            user=current_user) is None:
        db.session.commit()
        flash(t("record_review.action_needs_words"), "warning")
        return redirect(url_for("reports.record_review_round", review_id=row.id))
    db.session.commit()
    flash(t("common.saved"), "success")
    return redirect(url_for("reports.record_review_round", review_id=row.id))


def _a_date(raw):
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


# ==================================================== the medical board =====
def _board_window():
    from app.utils import med_board

    return med_board.window(request.args.get("from"), request.args.get("to"),
                            request.args.get("preset"))


@reports_bp.route("/medical")
@module_required(MODULE)
def medical_board():
    """Counts and illnesses from one date to another, beside the same stretch
    just before — see ``utils/med_board``. Names only reach whoever may open
    a child's file; everybody else sees how many."""
    return _medical_board()


@reports_bp.route("/medical/ai", methods=["POST"])
@module_required(MODULE)
def medical_board_ai():
    """The same board, with the assistant's reading of it underneath —
    ``utils/board_ai``. The window and the filters ride on the query string,
    so the board read is the board on the screen."""
    return _medical_board(asked=True)


def _board_ai_reply(kind, facts_of):
    """Ask the assistant about a board, log that it was asked, keep nothing
    of the answer. ``facts_of`` builds the figures only when it is asked."""
    from app.models import ActivityLog
    from app.utils import ai, board_ai
    from app.utils.decorators import client_ip

    if not board_ai.enabled():
        reply = {"ok": False, "error": "boards_disabled"}
    elif not ai.is_ready():
        reply = {"ok": False, "error": "not_configured"}
    else:
        facts, codes = facts_of()
        reply = board_ai.ask(facts, codes, request.form.get("question"),
                             lang=getattr(g, "lang", "ar"))
    if reply.get("ok"):
        ActivityLog.record(f"ai.board_{kind}", user_id=current_user.id,
                           ip_address=client_ip())
        db.session.commit()
    else:
        reply["message"] = ai.error_sentence(reply.get("error"))
    return reply


def _medical_board(asked=False):
    from app.utils import board_ai, med_board

    w = _board_window()
    on = med_board.parts()
    now = med_board.counts(w["from"], w["to"], on)
    before = med_board.counts(w["prev_from"], w["prev_to"], on)
    dx = med_board.diagnoses(w["from"], w["to"])
    dx_before = med_board.diagnoses(w["prev_from"], w["prev_to"])
    med_board.with_before(dx["coded"], dx_before["coded"])
    med_board.with_before(dx["free"], dx_before["free"])
    show_all = request.args.get("all") == "1"

    detail = None
    key = (request.args.get("dx") or "").strip()
    if key:
        split = med_board.breakdown(w["from"], w["to"], key)
        if split is not None:
            detail = {"key": key, "split": split, "cases": [], "total": split["total"],
                      "page": max(1, request.args.get("page", 1, type=int)),
                      "per_page": med_board.CASES_PER_PAGE}
            if current_user.can("patient_medical"):
                detail["cases"], detail["total"] = med_board.cases(
                    w["from"], w["to"], key, detail["page"])

    place = (request.args.get("place") or "").strip()
    choices = med_board.places(on)
    if place not in {k for k, _ in choices}:
        place = ""
    roster = request.args.get("ages") == "all"
    ages = med_board.ages(w["from"], w["to"], roster=roster)
    wards = med_board.wards(w["from"], w["to"]) if on["beds"] else []
    er = med_board.emergency(w["from"], w["to"]) if on["emergency"] else None
    doctors = med_board.doctors(w["from"], w["to"], place or None, on)
    ai_reply = None
    if asked:
        ai_reply = _board_ai_reply("medical", lambda: board_ai.medical_facts(
            w, on, now, before, dx, ages, wards, er, doctors))
    return render_template(
        "reports/medical_board.html", w=w, on=on, now=now, before=before,
        change=med_board.change, dx=dx, show_all=show_all,
        rising=med_board.rising(dx["coded"] + dx["free"]), detail=detail,
        ages=ages, wards=wards, er=er, doctors=doctors,
        place=place, places=choices, presets=med_board.PRESETS,
        ages_roster=roster,
        ai_board=board_ai.ready(), ai_reply=ai_reply,
        ai_endpoint="reports.medical_board_ai")


@reports_bp.route("/hospital")
@module_required(MODULE)
def hospital_board():
    """The hospital's indicators (HOSPITAL_PLAN.md ٥‑د, REPORTS_PLAN.md ت-٦):
    each section only with its department switched on, and none of it for a
    clinic that runs none of them — ``utils/hospital_kpis``."""
    from flask import abort

    from app.utils import hospital_kpis, med_board

    on = hospital_kpis.parts()
    if not any(on.values()):
        abort(404)
    # ٧هـ: the money of a bed day — with the beds, and only for the finance
    # rights (the same rule as «الأداء»).
    on["money"] = on["safety"] and current_user.can("finance_manage")
    w = _board_window()
    return render_template(
        "reports/hospital_board.html", w=w, on=on,
        now=hospital_kpis.board(w["from"], w["to"], on),
        before=hospital_kpis.board(w["prev_from"], w["prev_to"], on),
        presets=med_board.PRESETS, place=None)


@reports_bp.route("/performance")
@module_required(MODULE)
def performance_board():
    """«الأداء» (REPORTS_PLAN.md ت-٨): the clinic's visits by their type, the
    time they took against the time booked, the day's work and its gaps,
    today's finish time — and a tab for each department this copy runs
    (``utils/perf_board``). Money only with the finance rights."""
    from app.utils import med_board, perf_board

    w = _board_window()
    tabs = perf_board.parts()
    tab = request.args.get("tab") or "clinic"
    if tab != "clinic" and tab not in {k for k, _ in tabs}:
        tab = "clinic"
    doctor_id = request.args.get("doctor", type=int) or None
    money = current_user.can("finance_manage")
    data = before = part = None
    if tab == "clinic":
        data = perf_board.clinic(w["from"], w["to"], doctor_id, money)
        before = perf_board.clinic(w["prev_from"], w["prev_to"], doctor_id, False)["all"]
    else:
        part = perf_board.part(tab, w["from"], w["to"])
    return render_template(
        "reports/performance_board.html", w=w, presets=med_board.PRESETS, place=None,
        tab=tab, tabs=tabs, data=data, before=before, part=part, money=money,
        doctor_id=doctor_id, doctors=perf_board.doctors_in(w["from"], w["to"]),
        finish=perf_board.finish_today(doctor_id) if tab == "clinic" else [],
        board_extra={k: v for k, v in (("tab", tab if tab != "clinic" else None),
                                       ("doctor", doctor_id)) if v})


@reports_bp.route("/performance/targets", methods=["POST"])
@module_required(MODULE)
def performance_targets():
    """The clinic's own targets for the vaccination indicators
    (SMART_PATTERNS ج-٢) — the administrator's."""
    from flask import abort

    from app.models import ActivityLog
    from app.utils import vaccine_kpis

    if not current_user.is_admin:
        abort(403)
    for key in vaccine_kpis.TARGETS:
        raw = request.form.get(f"t_{key}")
        if raw not in (None, ""):
            vaccine_kpis.set_target(key, raw)
    ActivityLog.record("reports.kpi_targets", user_id=current_user.id, entity="settings")
    db.session.commit()
    flash(t("vkpi.targets_saved"), "success")
    return redirect(url_for("reports.performance_board", tab="vaccines"))


@reports_bp.route("/medical/diagnoses.csv")
@module_required(MODULE)
def medical_board_diagnoses():
    """Every diagnosis row of the period with its count — no names in it."""
    from app.utils import med_board

    w = _board_window()
    dx = med_board.diagnoses(w["from"], w["to"])
    before = med_board.diagnoses(w["prev_from"], w["prev_to"])
    med_board.with_before(dx["coded"], before["coded"])
    med_board.with_before(dx["free"], before["free"])
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["icd_version", "code", "title", "cases", "cases_before"])
    for row in dx["coded"]:
        out.writerow([row["version"], row["code"], row["title"], row["n"], row["p"]])
    for row in dx["free"]:
        out.writerow(["", "", row["title"], row["n"], row["p"]])
    name = f"diagnoses_{w['from']}_{w['to']}.csv"
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


@reports_bp.route("/medical/cases.csv")
@module_required(MODULE)
@capability_required("patient_medical")
def medical_board_cases():
    """The visits behind one diagnosis row, for whoever may open the files."""
    from app.utils import med_board

    w = _board_window()
    key = (request.args.get("dx") or "").strip()
    buf = io.StringIO()
    out = csv.writer(buf)
    out.writerow(["date", "file", "patient", "gender", "doctor", "visit_id"])
    for visit in med_board.all_cases(w["from"], w["to"], key):
        p = visit.patient
        out.writerow([visit.visit_date.isoformat(), p.patient_number if p else "",
                      p.display_name(getattr(g, "lang", "ar")) if p else "",
                      (p.gender if p else "") or "",
                      visit.doctor.full_name if visit.doctor else "", visit.id])
    ActivityLog.record("report.cases_export", user_id=current_user.id,
                       entity="report", detail=f"{key} {w['from']}..{w['to']}")
    db.session.commit()
    name = f"cases_{w['from']}_{w['to']}.csv"
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={name}"})


# ================================================= the consumption board ====
@reports_bp.route("/consumption")
@module_required(MODULE)
def consumption_board():
    """What was used and what it cost, over any stretch of time beside the
    stretch before — the store, the medicines, the laboratory's consumables
    and the assistant (``utils/consumption``). Each part behind the module
    it reports on."""
    from flask import abort

    from app.models import CostCentre, Warehouse
    from app.utils import consumption, lookups, med_board

    allowed = consumption.parts_for(current_user)
    if not allowed:
        abort(403, description=t("auth.no_permission"))
    part = request.args.get("part")
    part = part if part in allowed else allowed[0]
    w = _board_window()
    lang = getattr(g, "lang", "ar")
    filters = {}
    if part in ("store", "drugs"):
        filters = {"centre": request.args.get("centre", type=int) or None,
                   "warehouse": request.args.get("warehouse", type=int) or None,
                   "type": (request.args.get("type") or "").strip()[:40] or None}
    if part == "store":
        data = consumption.store(w, item_type=filters["type"],
                                 centre_id=filters["centre"],
                                 warehouse_id=filters["warehouse"])
    elif part == "drugs":
        data = consumption.store(w, item_type="drug", centre_id=filters["centre"],
                                 warehouse_id=filters["warehouse"])
    elif part == "lab":
        data = consumption.lab(w)
    else:
        data = consumption.ai(w)
    return render_template(
        "reports/consumption_board.html", w=w, presets=med_board.PRESETS,
        part=part, allowed=allowed, data=data, filters=filters,
        change=consumption.change,
        centres=(CostCentre.query.filter_by(is_active=True)
                 .order_by(CostCentre.sort_order, CostCentre.id).all()
                 if part in ("store", "drugs") else []),
        warehouses=(Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name).all()
                    if part in ("store", "drugs") else []),
        item_types=(_item_type_choices(lang) if part == "store" else []),
        type_label=lambda k: (dict(_item_type_choices(lang)).get(k, k) if k
                              else t("consumption.no_type")))


def _item_type_choices(lang):
    """The store's item types: the clinic's own list, or the built-in one
    where the clinic has not saved its own yet."""
    from app.utils import lookups

    rows = [(o.key, o.display_name(lang)) for o in lookups.options("item_type")]
    if rows:
        return rows
    return [(k, en if lang == "en" else ar) for k, ar, en in lookups.BUILT_IN["item_type"]]


# ================================================= the management board =====
@reports_bp.route("/management")
@module_required(MODULE)
@capability_required("finance_manage")
def management_board():
    """The money and the work of each part of the clinic — see
    ``utils/admin_board``. Behind the finance capability: it is the P&L."""
    return _management_board()


@reports_bp.route("/management/ai", methods=["POST"])
@module_required(MODULE)
@capability_required("finance_manage")
def management_board_ai():
    return _management_board(asked=True)


def _management_board(asked=False):
    from app.utils import admin_board, board_ai, med_board

    w = _board_window()
    data = admin_board.board(w)
    ai_reply = None
    if asked:
        ai_reply = _board_ai_reply("management",
                                   lambda: board_ai.management_facts(w, data))
    return render_template("reports/management_board.html", w=w,
                           presets=med_board.PRESETS,
                           open_centre=request.args.get("centre", type=int),
                           ai_board=board_ai.ready(), ai_reply=ai_reply,
                           ai_endpoint="reports.management_board_ai",
                           **data)
