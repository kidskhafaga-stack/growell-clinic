"""Money going back out: what it closes, who must agree, and whose share moves.

Written after a clinic looked at one invoice carrying seven movements —
collect, refund, collect, refund, collect — and asked, reasonably, *"أنا خلاص
عملت استرداد، ينفع يبقى فيه تحصيل تاني في ساعته؟"*

Three rules live here, in one module, because the refund is reachable from
three screens and each of them used to answer these questions for itself.

**A full refund closes the invoice.** The service was cancelled. Charging for
it again is a new decision, and a new decision belongs on a new invoice —
otherwise the patient's statement is a column of numbers nobody can read back
into events. Before this, a fully refunded invoice had ``paid == 0`` and so
read as *unpaid*: back in the "who still owes" list, offering a Collect
button, with the money already handed over the counter.

**A full refund waits for a manager; a small partial one does not.** Handing
back fifty pounds of a vaccine difference should not stop the queue while
somebody is found. Handing back the whole visit should not be one person's
decision. The line between them is a figure the clinic sets, so a clinic that
wants every refund approved sets it to zero and gets exactly the behaviour it
had before.

**And the doctor's share follows the money.** A refund of half an invoice
takes half the doctor's share of it. This is the half that had no
implementation at all: ``commission_amount`` is a snapshot written when the
line was billed, and nothing subtracted from it, so a clinic that refunded a
visit still owed the doctor their cut of money it no longer had.
"""
from app.extensions import db

# Below this, a partial refund does not wait for anybody. A clinic that wants
# every refund approved sets it to 0.
DEFAULT_NO_APPROVAL_UNDER = 100.0


# RECEPTION_MONEY_PLAN.md ر-١ — the reasons a family's money comes back, so the
# manager reads one word instead of guessing at a cashier's shorthand. «Other»
# needs the free text; the rest take it as a note. «changed» is the service
# change wizard's job when the clinic allows it — the form points there.
REASONS = ("cancelled", "wrong_price", "paid_twice", "changed", "other")


def reason_text(code, note, lines=()):
    """What is written on the refund: the reason's words, the cashier's note,
    and the lines being returned — cut to the 200 the column holds."""
    from app.i18n import t

    parts = []
    if code in REASONS and code != "other":
        parts.append(t("refunds.r_" + code))
    note = " ".join((note or "").split())
    if note:
        parts.append(note)
    if lines:
        parts.append(t("refunds.lines_said") + " " + "، ".join(lines))
    text = " — ".join(parts)
    return text[:200] or None


def original_method(invoice):
    """How the family paid this bill — the method of its biggest payment.

    A refund defaults to it: money that came by InstaPay going back over the
    counter as cash is a drawer that no longer adds up, and the family is
    usually better served by the same channel."""
    from app.models import PAYMENT_METHODS

    paid = [p for p in invoice.payments
            if p.kind == "payment" and p.method in PAYMENT_METHODS]
    if not paid:
        return "cash"
    return max(paid, key=lambda p: (round(p.amount or 0, 2), p.id or 0)).method


def family_this_month(invoice):
    """How many refunds this child's family had this month, and how much
    (ر-٣) — brothers and sisters count, it is the same parents at the desk.

    The manager deciding a request saw one bill. A family that gets money back
    every week looks exactly like one that got it back once, unless somebody
    puts the month beside the request. Counts refunds that went out, not
    requests, and the month is the clinic's own calendar month.
    """
    from datetime import datetime as _dt

    from app.models import Invoice, Patient, Payment
    from app.utils.clock import local_today, to_utc

    patient = invoice.patient if invoice is not None else None
    if patient is None:
        return {"count": 0, "total": 0.0}
    ids = [patient.id]
    if patient.family_id:
        ids = [r.id for r in Patient.query.with_entities(Patient.id)
               .filter(Patient.family_id == patient.family_id).all()] or ids
    first = local_today().replace(day=1)
    since = to_utc(_dt(first.year, first.month, 1))
    rows = (db.session.query(Payment.amount)
            .join(Invoice, Invoice.id == Payment.invoice_id)
            .filter(Invoice.patient_id.in_(ids), Payment.kind == "refund",
                    Payment.paid_at >= since).all())
    return {"count": len(rows), "total": round(sum(r[0] or 0 for r in rows), 2)}


def _same_thing(line):
    """What makes two lines «the same service»: the service, or the vaccine
    brand for a dose, and the same money. None for a typed line with neither —
    two free-text lines are not evidence of anything."""
    if line.service_id is not None:
        key = ("s", line.service_id)
    elif getattr(line, "vaccine_brand_id", None) is not None:
        key = ("v", line.vaccine_brand_id)
    else:
        return None
    return key + (round(line.net or 0, 2),)


def _live_paid(invoice):
    return (invoice.status != "refunded" and (invoice.paid or 0) > 0.009)


def paid_twice_for(invoice):
    """Lines on this bill that the same child already paid for on another
    bill **the same day** (ر-٤) — the second bill is the one to refund.

    A suggestion, never a refund: the desk opens the refund form with the line
    ticked and «اتدفعت مرتين» chosen, and still presses the button — or says
    «مش مكرر» (``Invoice.twice_ok``). Only the later bill asks, so the pair is
    raised once and the first payment stays the real one. A line whose money
    already went back on this bill is not raised again.
    """
    from app.models import Invoice

    if (invoice is None or invoice.twice_ok or invoice.patient_id is None
            or not _live_paid(invoice)):
        return []
    mine = {}
    for it in invoice.items:
        key = _same_thing(it)
        if key is not None and key[-1] > 0:
            mine.setdefault(key, it)
    if not mine:
        return []
    earlier = (Invoice.query
               .filter(Invoice.patient_id == invoice.patient_id,
                       Invoice.invoice_date == invoice.invoice_date,
                       Invoice.id < invoice.id)
               .order_by(Invoice.id).all())
    out, room = [], round((invoice.paid or 0), 2)
    for other in earlier:
        if not _live_paid(other):
            continue
        for it in other.items:
            key = _same_thing(it)
            line = mine.pop(key, None) if key is not None else None
            if line is None:
                continue
            if room + 0.009 < (line.net or 0):
                continue          # the money on this bill is already short of it
            room -= line.net or 0
            out.append({"line_id": line.id, "desc": line.description,
                        "net": round(line.net or 0, 2),
                        "other_id": other.id, "other_no": other.invoice_number})
    return out


def paid_twice_on(day):
    """Every «paid twice» suggestion for bills dated ``day`` — the cashier's
    card. Each entry carries its bill; the same rules as ``paid_twice_for``."""
    from collections import Counter

    from app.models import Invoice

    bills = (Invoice.query.filter(Invoice.invoice_date == day,
                                  Invoice.patient_id.isnot(None))
             .order_by(Invoice.id).all())
    seen = Counter(b.patient_id for b in bills)
    out = []
    for bill in bills:
        if seen[bill.patient_id] < 2:
            continue
        for hit in paid_twice_for(bill):
            out.append(dict(hit, invoice=bill))
    return out


def approval_threshold():
    """The figure under which a partial refund goes through unapproved."""
    from app.models import Setting

    raw = Setting.get("refund_no_approval_under", str(DEFAULT_NO_APPROVAL_UNDER))
    try:
        return max(float(raw), 0.0)
    except (TypeError, ValueError):
        return DEFAULT_NO_APPROVAL_UNDER


def scope_of(invoice, amount):
    """``"full"`` or ``"partial"`` for refunding ``amount`` off ``invoice``.

    Full means nothing collected is left on it once this goes back: the
    cashier is handing back everything they hold against this bill, which is
    the act worth a manager's eye whatever the figure happens to be.

    **This is not the same question as whether the invoice closes.** A patient
    who paid 80 of a 200 bill and gets that 80 back has had a full refund of
    what they paid, and still owes 200 — see ``Invoice.fully_refunded``, which
    measures against the total. One decides who signs; the other decides
    whether the bill is finished.
    """
    return "full" if round((invoice.paid or 0) - (amount or 0), 2) <= 0 else "partial"


def needs_approval(invoice, amount, user):
    """Does this refund have to wait for a manager?

    An admin never waits — they *are* the approval. Everybody else waits for a
    full refund, and for a partial one at or above the clinic's threshold.

    The clinic can still turn the whole workflow off, which is the setting
    that was already here and is what a clinic without a manager on site needs.
    """
    from app.models import Setting

    if Setting.get("refund_approval_required", "1") == "0":
        return False
    if getattr(user, "is_admin", False):
        return False
    if scope_of(invoice, amount) == "full":
        return True
    return round(amount or 0, 2) >= approval_threshold()


def share_rule():
    """How ticked lines move the doctor's share — the clinic's choice.

    ``"lines"`` (the default): those lines' own commission. ``"proportional"``:
    the bill's share in proportion to the money, as every refund was taken
    before lines could be ticked. A typed figure with nothing ticked is always
    proportional — there is nothing else to go on.
    """
    from app.models import Setting

    return "proportional" if Setting.get("refund_share_rule") == "proportional" else "lines"


def sees_doctor_share(user):
    """Whether the refund form shows the doctor's share (ر-١).

    The manager and the finance office; not the desk. What a doctor earns is
    not reception's business, and the figure changes nothing they do."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return bool(getattr(user, "is_admin", False)
                or (hasattr(user, "can_access") and user.can_access("finance")))


def doctor_share_of(invoice, amount, doctor_id=None, lines=None):
    """What refunding ``amount`` takes off a doctor's share of ``invoice``.

    Proportional, because that is the only split that holds together when an
    invoice carries several lines at different commission rates and the refund
    is not against any one of them. Refund a third of the money and a third of
    the doctor's share goes with it.

    ``doctor_id`` narrows it to that doctor's own lines. Without it the answer
    is the whole bill's commission, which is what the clinic's books want and
    what a single-doctor invoice has always meant.

    Zero when there is no share, or the invoice came to nothing — a share of
    nothing is nothing, and dividing by it is how this sort of helper
    announces itself in production.
    """
    if lines and share_rule() == "lines":
        return _share_of_lines(invoice, amount, doctor_id, lines)
    total = round(invoice.total or 0, 2)
    if doctor_id is None:
        share = round(invoice.doctor_share_total or 0, 2)
    else:
        share = invoice.share_for(doctor_id)
    if total <= 0 or share <= 0 or not amount:
        return 0.0
    return round(share * min(round(amount, 2), total) / total, 2)


def _share_of_lines(invoice, amount, doctor_id, lines):
    """ر-١ — the share that goes back when the cashier said *which* lines.

    Those lines' own commission, and nobody else's: handing back a nebuliser
    session with no commission on it took a third of the doctor's exam share
    under the proportional rule, for work that was never refunded. Scaled
    down when less than the lines' worth goes back (a bill paid in part), and
    never more than the doctor's whole share of the bill.
    """
    picked_net = round(sum(it.net or 0 for it in lines), 2)
    if picked_net <= 0 or not amount:
        return 0.0
    mine = [it for it in lines if doctor_id is None or it.earner_id == doctor_id]
    share = round(sum(it.commission_amount or 0 for it in mine), 2)
    if share <= 0:
        return 0.0
    moved = share * min(round(amount, 2), picked_net) / picked_net
    whole = (round(invoice.doctor_share_total or 0, 2) if doctor_id is None
             else invoice.share_for(doctor_id))
    return round(min(moved, whole), 2)


def refunded_share(invoice):
    """The doctor's share of everything already refunded on this invoice."""
    return doctor_share_of(invoice, invoice.refunded)


def close_if_emptied(invoice):
    """Stamp the invoice closed when the last of its money has gone back.

    Called after the refund is on the invoice. Returns whether it closed, so
    the caller can say so — a cashier who has just refunded the whole visit
    needs to know the invoice will not take another payment, at the moment
    they do it and not when they next press Collect.
    """
    from datetime import datetime

    if invoice.refunded_at is not None:
        return False
    if not invoice.fully_refunded:
        return False
    invoice.refunded_at = datetime.utcnow()
    invoice.recalc_status()
    # LOYALTY_PLAN.md ن-٣ — a bill that went back whole gives back the
    # points its discount spent; the row stays, crossed out.
    from app.utils import loyalty

    for row in loyalty.return_for_invoice(invoice):
        from app.models import ActivityLog
        ActivityLog.record("loyalty.returned", entity="patient", entity_id=row.patient_id,
                           detail=f"#{row.id} {row.points} ← {invoice.invoice_number}"[:400])
    return True


def notify_doctor(invoice, payment, amount, *, scope, reason=None, user_id=None,
                  lines=None):
    """Write a copy of this refund for **every doctor whose share moved**.

    Returns the notices, newest call first — a list, because one bill can be
    several doctors' work. A stay carries the ward's charge, the surgeon's
    operation and a visiting consultant's round; refunding it takes something
    off each of them, and one notice to the invoice's doctor would have taken
    the surgeon's money out of the admitting doctor's account. The earnings
    side reads each line's own doctor (``InvoiceItem.earner_id``), so the
    refund side has to read the same column or the two never balance.

    Empty when there is nobody to tell — a bill with no doctor anywhere on it,
    a dressing done by the nurse. That is still a refund; it simply has no
    share to move and nobody whose account moved. Doctors whose lines carry no
    commission get no notice either, for the same reason.
    """
    from app.models import RefundNotice

    notices = []
    for doctor_id in sorted({i.earner_id for i in invoice.items
                             if i.earner_id is not None}):
        moved = doctor_share_of(invoice, amount, doctor_id=doctor_id, lines=lines)
        if not moved:
            continue
        notice = RefundNotice(
            invoice_id=invoice.id,
            payment_id=payment.id if payment is not None else None,
            doctor_id=doctor_id,
            amount=round(amount or 0, 2),
            doctor_amount=moved,
            scope=scope if scope in ("full", "partial") else "partial",
            reason=(reason or "").strip()[:200] or None,
            refunded_by=user_id,
        )
        db.session.add(notice)
        notices.append(notice)
    return notices
