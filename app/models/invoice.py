"""Invoicing & payments (Finance core).

An ``Invoice`` groups charged ``InvoiceItem`` lines for a patient (optionally
tied to a visit and credited to a doctor). Each line snapshots its price,
discount and the doctor commission at the time of billing, so later changes to
service rates never rewrite history. ``Payment`` rows record (possibly partial)
collections; the invoice status is derived from paid-vs-total.
"""
from datetime import datetime

from app.extensions import db
from app.utils import money
from app.utils.clock import local_today

# "refunded" is terminal: every collection path refuses it, and it drops
# out of the "who still owes" filters on its own, which is right — nobody
# owes anything on an invoice whose money went back.
INVOICE_STATUSES = ["unpaid", "partial", "paid", "refunded"]

#: The two shapes a bill comes in. **Derived from the invoice, not stored on
#: it** — see :attr:`Invoice.kind`. Here so screens can offer the filter
#: without each one spelling the pair out.
INVOICE_KINDS = ["outpatient", "inpatient"]
PAYMENT_METHODS = ["cash", "card", "instapay", "transfer", "wallet"]
# RECEPTION_MONEY_PLAN.md ح-٣ — the methods that leave a number behind: the
# card machine's approval code, the InstaPay / transfer / wallet reference.
# Cash has none, and a field for it is a field nobody can fill honestly.
REFERENCE_METHODS = ("card", "instapay", "transfer", "wallet")
REFERENCE_MAX = 40


class Invoice(db.Model):
    __tablename__ = "invoices"
    # One doctor's day or month of bills — the collection card on their
    # board. See ``Appointment``'s index of the same shape.
    __table_args__ = (
        db.Index("ix_invoices_doctor_date", "doctor_id", "invoice_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(40), unique=True, nullable=False, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True, index=True)
    visit_id = db.Column(db.Integer, db.ForeignKey("visits.id"), nullable=True)
    # **Which appointment this bill was raised for.**
    #
    # Reported from the desk: an appointment booked for Saturday, paid for on
    # Thursday when the family were standing there, and the Saturday board
    # still showing "بدون فاتورة" with a Collect button beside it — while the
    # collect screen, opened from that very button, answered *"كل اللي الزيارة
    # دي بتحصّله موجود فعلاً على فاتورة INV-2026-0020"* and refused to write
    # anything.
    #
    # Two screens, two rules, and neither of them wrong on its own terms: the
    # board matched invoices **by date**, and the invoice carried the day the
    # money was taken, not the day of the appointment. Nothing recorded that
    # the two were the same encounter, so the board was guessing from a date
    # and guessing badly whenever a family pays in advance.
    #
    # Nullable, and it always will be: money is taken without an appointment
    # every day — a walk-in, a vaccine, a bill settled a week later.
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id"),
                               nullable=True, index=True)
    # **Which stay this bill belongs to.** A stay runs across days and its
    # nights all belong to one account: without this the daily bed charge
    # would either raise an invoice a night — eleven bills for eleven days —
    # or fall back to the one-invoice-per-day rule and land on whichever bill
    # the desk happened to open that morning.
    #
    # Nullable for ever, like `appointment_id`: most invoices in this program
    # are raised for somebody who walked in and walked out.
    admission_id = db.Column(db.Integer, db.ForeignKey("admissions.id"),
                             nullable=True, index=True)
    payer_id = db.Column(db.Integer, db.ForeignKey("payer_entities.id"), nullable=True, index=True)
    # The year's deductible this bill carried — what the family paid of the
    # first so much a contract leaves to it each year (`utils/contract_terms`).
    # Empty on every bill with no such term.
    deductible_taken = db.Column(db.Float)
    coverage_card = db.Column(db.String(60))   # snapshot: membership/card no.
    coverage_expiry = db.Column(db.Date)        # snapshot: card expiry
    # CONTRACTS_PLAN.md ع-١ — the family's card had run out and somebody
    # decided this bill is cash, rather than the bill turning cash by itself.
    coverage_decision = db.Column(db.String(12))
    coverage_decided_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    coverage_decided_at = db.Column(db.DateTime)
    # Named discount applied to this invoice (snapshot of the rule's name).
    discount_id = db.Column(db.Integer, db.ForeignKey("named_discounts.id"), nullable=True)
    discount_name = db.Column(db.String(120))
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    # Indexed: the day board's collection card and every report by date ask
    # for a day's or a month's invoices, and a hospital has a year of them.
    invoice_date = db.Column(db.Date, default=local_today, nullable=False,
                             index=True)
    status = db.Column(db.String(10), default="unpaid", nullable=False)

    # ---- and whether accounts have signed it off ------------------------
    #
    # Asked for in these words: *«فواتير الداخلي والعمليات بتبقى محتاجة مراجعة
    # من الحسابات للتدقيق وتصديق الفاتورة، علشان المنصرف على المريض مع
    # التمريض»*.
    #
    # **Not a fifth `status`.** `status` answers "has the money arrived" —
    # unpaid, partial, paid, refunded. This answers "has anybody checked what
    # is on it", and the two are independent in both directions: a stay's bill
    # can be audited and signed off on Tuesday and settled the following
    # month, and a family can pay a bill at the desk that nobody in accounts
    # has ever read. One column holding both would be unable to say either.
    #
    # A fortnight's inpatient bill is assembled by five different hands —
    # nights from the bed, doses from the round, tests from the bench, a
    # theatre from the list, consumables from the nurse at the bedside — and
    # none of them sees the whole. That is what there is to audit, and it is
    # why a clinic bill for one afternoon does not need this at all.
    #
    # NULL is «draft», which is what every invoice already raised carries and
    # what every invoice in a clinic that never turns this on will carry for
    # ever. See `app.utils.invoice_signoff`.
    #
    # **«Sign-off» and not «review»**, because this module already had one:
    # `test_invoice_review` is the trail of what was *changed* on a bill and
    # by whom, which an accountant reads when a figure moved. Two different
    # things under one word in the same money module is how somebody ends up
    # reading the wrong screen and saying the bill was checked.
    review_state = db.Column(db.String(10), index=True)
    review_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    review_at = db.Column(db.DateTime)
    # Why it went back. **The sentence is the point** — «مرفوضة» is not a
    # finding anybody downstream can act on, and the ward has to know which
    # line accounts is asking about. Same reasoning as the pharmacist's query
    # on a prescription line.
    review_note = db.Column(db.String(255))
    is_tax = db.Column(db.Boolean, default=False, nullable=False)  # ETA tax invoice
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    patient = db.relationship("Patient")
    doctor = db.relationship("User", foreign_keys=[doctor_id])
    creator = db.relationship("User", foreign_keys=[created_by])
    reviewer = db.relationship("User", foreign_keys=[review_by])
    visit = db.relationship("Visit")
    payer = db.relationship("PayerEntity", back_populates="invoices")
    items = db.relationship("InvoiceItem", back_populates="invoice",
                            cascade="all, delete-orphan")
    payments = db.relationship("Payment", back_populates="invoice",
                               cascade="all, delete-orphan")

    # --- what kind of bill this is --------------------------------------
    @property
    def kind(self):
        """``inpatient`` or ``outpatient`` — **derived, never stored.**

        Asked for as *«احنا لازم نفرق بين الفواتير الداخلية والفواتير
        الخارجية بتاعت العيادات والخدمات والجلسات النفسية»*, and the
        distinction is real: the two are read by different people, printed
        differently, and answer different questions. A stay's bill is a
        statement of a fortnight — nights, doses, rounds, a theatre — and a
        clinic bill is a receipt for an afternoon.

        **A column would have been the wrong way to hold it.** The invoice
        already carries ``admission_id``, and that *is* the answer: a bill
        raised against a stay is the stay's bill. A second column saying the
        same thing could disagree with the first — and would be empty on
        every invoice this clinic has already raised, which is the empty
        value standing for two facts that this program keeps being bitten by.

        So it is a display axis and nothing more: **no second money path.**
        Both kinds are raised, discounted, collected and refunded by exactly
        the same code, and always were.
        """
        return "inpatient" if self.admission_id else "outpatient"

    # --- money ---------------------------------------------------------
    # Every figure below is added up in whole piastres (`utils/money`,
    # MONEY_SAFETY_PLAN.md ف-٤) and handed back as an exact two-place float.
    @property
    def subtotal(self):
        return money.pounds(sum(i.gross_piastres for i in self.items))

    @property
    def discount_total(self):
        return money.pounds(sum(i.discount_piastres for i in self.items))

    @property
    def waiting_approval(self):
        """The lines that need the payer's approval and have none yet."""
        return [i for i in self.items if i.approval_needed]

    @property
    def payer_total(self):
        """What the payer is claimed for on this bill.

        The cover written per line (`InvoiceItem.payer_amount`) — never a
        cashier's discount. An invoice billed before cover was kept apart has
        no figure on any line and reads as it always did, the discount total,
        so nothing already claimed changes.
        """
        if not self.payer_id:
            return 0.0
        kept = [i for i in self.items if i.payer_amount is not None]
        if not kept:
            return self.discount_total or 0.0
        return money.pounds(sum(min(money.piastres(i.payer_amount), i.gross_piastres)
                                for i in kept))

    @property
    def total_piastres(self):
        return sum(i.net_piastres for i in self.items)

    @property
    def total(self):
        return money.pounds(self.total_piastres)

    # When the whole of this invoice's money went back. Set once, by the
    # refund that empties it; it is what makes `recalc_status` say "refunded"
    # instead of "unpaid" for ever afterwards.
    refunded_at = db.Column(db.DateTime)
    # ر-٤ — somebody at the desk looked at «paid twice today?» for this bill
    # and said it was not: the same service twice on purpose (two nebuliser
    # sessions, a second dressing). The suggestion stays quiet afterwards.
    twice_ok = db.Column(db.Boolean, default=False)

    @property
    def fully_refunded(self):
        """The whole of this invoice's money has gone back — not merely all of
        what happened to be collected so far.

        **Measured against the total, and the difference is a real case.** A
        patient who paid 80 of a 200 bill and had that 80 returned has an
        invoice with nothing collected on it and 200 still owed. Closing that
        would wipe a debt the clinic is owed, on the strength of a returned
        deposit. Caught by the test that refunds more than was collected.

        So closing means the invoice was made whole: everything it charged has
        gone back. Read off the payments rather than the flag, so it is still
        true of an invoice refunded before the flag existed.
        """
        total = self.total_piastres
        return total > 0 and self.refunded_piastres >= total

    @property
    def paid_piastres(self):
        """Net collected = payments − refunds, in whole piastres."""
        return sum(p.signed_piastres for p in self.payments)

    @property
    def paid(self):
        """Net collected = payments − refunds."""
        return money.pounds(self.paid_piastres)

    @property
    def refunded_piastres(self):
        return sum(money.piastres(p.amount) for p in self.payments if p.kind == "refund")

    @property
    def refunded(self):
        return money.pounds(self.refunded_piastres)

    @property
    def tendered(self):
        """Cash actually handed over by the patient (≥ ``paid`` when they paid
        with a bigger note). Used on the receipt so the review can see that the
        patient gave 200 for a 127.50 bill."""
        return money.total(p.handed_over for p in self.payments
                           if p.kind != "refund")

    @property
    def change_given(self):
        """Change the cashier had to give back (tendered − applied)."""
        return money.total(p.change_due for p in self.payments)

    @property
    def balance(self):
        """What is still owed on this invoice.

        **Zero once the invoice is closed by a refund**, and that is not a
        rounding detail. A cancelled visit that was paid for and refunded has
        ``total`` 200 and ``paid`` 0, so the subtraction says the patient owes
        200 — for a service they did not receive and money the clinic already
        handed back. The invoice's own status said "refunded" while this said
        "owes 200", on the same row, and every screen that adds balances up
        believed this one: the profile card, the appointment board, the
        exports, and the statement printed for the family.

        The status filters got it right by accident — they ask for `unpaid`
        or `partial` and a closed invoice is neither. Anything that reached
        for the number itself got the wrong answer.
        """
        if self.refunded_at is not None:
            return 0.0
        return money.pounds(self.total_piastres - self.paid_piastres)

    @property
    def doctor_share_total(self):
        return money.total(i.commission_amount for i in self.items)

    @property
    def clinic_share_total(self):
        return round(self.total - self.doctor_share_total, 2)

    @classmethod
    def paid_and_share_for(cls, invoice_ids):
        """``{invoice_id: (paid, doctor_share_total)}`` for many invoices, in
        two queries and without loading a single invoice.

        The same two numbers as the properties above, worked out the same
        way — each invoice's payments (refunds negative) and each line's
        commission, summed in the same order and rounded per invoice — so a
        month's totals from here and from the loaded invoices cannot
        disagree. The day board asked for them by loading every invoice of
        the month with its lines and payments, several thousand objects, on
        a screen the wall asks for every ten seconds.

        ``invoice_ids`` may be a query of ids; an invoice with neither lines
        nor payments is simply absent (both its numbers are nought).
        """
        paid, share = {}, {}
        for invoice_id, kind, amount in (
                db.session.query(Payment.invoice_id, Payment.kind,
                                 Payment.amount)
                .filter(Payment.invoice_id.in_(invoice_ids))
                .order_by(Payment.invoice_id, Payment.id)):
            paid.setdefault(invoice_id, []).append(
                -(amount or 0) if kind == "refund" else (amount or 0))
        for invoice_id, commission in (
                db.session.query(InvoiceItem.invoice_id,
                                 InvoiceItem.commission_amount)
                .filter(InvoiceItem.invoice_id.in_(invoice_ids))
                .order_by(InvoiceItem.invoice_id, InvoiceItem.id)):
            share.setdefault(invoice_id, []).append(commission or 0)
        return {invoice_id: (round(sum(paid.get(invoice_id, [])), 2),
                             round(sum(share.get(invoice_id, [])), 2))
                for invoice_id in set(paid) | set(share)}

    # --- one doctor's part of a bill several doctors worked on --------------
    #
    # An invoice used to belong to one doctor and these three questions had
    # one answer each. A stay does not: the bill carries the ward's daily
    # charge, the surgeon's operation and a visiting consultant's round, and a
    # statement that showed each of them the whole invoice would show three
    # people the same money.

    def net_for(self, doctor_id):
        """What this doctor's own lines on the bill came to."""
        return round(sum(i.net for i in self.items
                         if i.earner_id == doctor_id), 2)

    def share_for(self, doctor_id):
        """This doctor's cut of the bill — their lines only."""
        return round(sum(i.commission_amount or 0 for i in self.items
                         if i.earner_id == doctor_id), 2)

    def collected_for(self, doctor_id):
        """Their proportional part of what has actually been collected.

        Money is paid against an invoice, never against a line, so there is no
        record of which doctor's work the cash in the drawer settled. Split it
        in proportion — the same rule ``refunds.doctor_share_of`` already uses
        going the other way, and one rule read in both directions is the only
        way a refund cannot take back more than a payment brought in.
        """
        total = round(self.total or 0, 2)
        if total <= 0:
            return 0.0
        return round((self.paid or 0) * self.net_for(doctor_id) / total, 2)

    @property
    def no_charge(self):
        """Settled because there was nothing to charge, not because money came.

        A 100% staff discount and a service priced at zero both produce an
        invoice that is closed the moment it exists. Calling that "paid" is
        true about the *collection* — there is nothing left to collect — and
        misleading about the money, because none moved. The status stays
        "paid" so every filter, report and query keeps working; only the word
        on the screen changes.
        """
        return self.total <= 0 and self.paid == 0

    @property
    def status_label(self):
        """The wording key for this invoice's state.

        One place, because two screens render this badge and a third renders
        the same idea on the appointment board. Written out three times it
        would be right in two of them.
        """
        return "invoices.st_free" if self.no_charge else f"invoices.st_{self.status}"

    def recalc_status(self):
        """Settled, part-paid, or owing — from what is actually left.

        The ``total > 0`` guard this used to open with meant a bill that came
        to nothing was never settled. A staff member's child on a 100%
        discount produced an invoice of 0.00 with 0.00 paid, which is not
        "unpaid" — nobody owes anything on it — and it sat in the till's *who
        still owes* list for ever, offering a Collect button that answered
        "already fully settled" when pressed.

        The same was true of an invoice whose last line had been deleted.

        So the question is simply whether anything is left to collect. Nothing
        left is settled, whether that is because the money came in or because
        there was never any to come.
        """
        # Settled by a refund is a different sentence from never paid, and the
        # program used to say the second one. A fully refunded invoice has
        # `paid == 0`, so it read as **unpaid** — back in the "who still owes"
        # list, offering a Collect button, with the money already handed back
        # over the counter. That is how one invoice ends up carrying a
        # collection, a refund, a collection, a refund.
        #
        # The service was cancelled. Charging for it again is a new decision
        # and belongs on a new invoice.
        if self.refunded_at is not None:
            self.status = "refunded"
            return self.status
        paid, total = self.paid, self.total
        if paid >= total:
            self.status = "paid"
        elif paid > 0:
            self.status = "partial"
        else:
            self.status = "unpaid"
        return self.status

    def __repr__(self):
        return f"<Invoice {self.invoice_number}>"


def settle_what_has_nothing_left_to_collect():
    """Repair invoices whose stored status outlived the rule that set it.

    ``recalc_status`` only runs when something happens to an invoice, so
    fixing it does nothing for the rows already written — a clinic upgrading
    would still find last month's fully-discounted visits sitting in the till.
    This is the same shape as the About page's carried-over supervisor: a
    one-time data repair that runs from ``apply_schema``, is idempotent, and
    can be run again without effect.

    The candidates are narrowed in SQL and decided in Python. Deciding it in
    SQL would mean writing the discount arithmetic a second time, in a second
    language, where it could disagree with :meth:`InvoiceItem.net` — and an
    invoice quietly marked settled by a formula that rounds differently is a
    worse bug than the one being fixed. So the rows are loaded and asked.

    Returns the number of invoices corrected.
    """
    from sqlalchemy.orm import selectinload

    open_ones = (Invoice.query
                 .options(selectinload(Invoice.items),
                          selectinload(Invoice.payments))
                 .filter(Invoice.status.in_(["unpaid", "partial"])).all())
    fixed = 0
    for invoice in open_ones:
        before = invoice.status
        if invoice.recalc_status() != before:
            fixed += 1
    return fixed


class InvoiceItem(db.Model):
    __tablename__ = "invoice_items"

    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=False, index=True)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id"), nullable=True)

    description = db.Column(db.String(200), nullable=False)  # snapshot name
    # Set on lines that charge a vaccine product, so a dose the doctor later
    # refuses or swaps can be settled against the exact line that billed it.
    vaccine_brand_id = db.Column(db.Integer, db.ForeignKey("vaccine_brands.id"),
                                 nullable=True, index=True)
    # Which dose of that course was paid for. Set when a vaccine is sold
    # *forward* — the family pays at reception and the nurse gives it after —
    # so the choice made on the till screen is a fact the record can be
    # settled against. Without it, "which dose" would be asked, answered, and
    # thrown away, which is worse than not asking.
    vaccine_dose_number = db.Column(db.Integer)
    # **The day the work was done**, when that is not the day of the bill.
    #
    # An eleven-night stay is one invoice, and until this column the only
    # place a line's own date lived was inside its description text — good
    # enough to read, useless to group by, and absent entirely from the lines
    # written by everything except the bed. So a bill nobody could break down
    # by day was the one bill that most needed it: *«عايز أشوف الفواتير
    # الداخلية بنودها هتبقى ايه»*.
    #
    # Nullable, and NULL means **nobody recorded it**, not "the day of the
    # bill" — every line written before this column has that answer, and
    # inventing a date for them would put a fact in the record that nobody
    # ever established. :attr:`on_date` is where the fallback is applied, for
    # display and ordering only.
    service_date = db.Column(db.Date, index=True)
    # **Which care rule wrote this line**, when one did.
    #
    # The only derived line in the program: nursing and medical care are a
    # function of the rest of the bill, so a stay posted again on its fifth
    # night has to *correct* this line to five days rather than add a second
    # line of four. Without this column the correction has nothing to find,
    # and the alternative — matching on the service — breaks the moment two
    # rules bill as the same service.
    care_charge_id = db.Column(db.Integer, db.ForeignKey("care_charges.id"),
                               nullable=True, index=True)
    unit_price = db.Column(db.Float, default=0, nullable=False)
    quantity = db.Column(db.Integer, default=1, nullable=False)
    discount_value = db.Column(db.Float, default=0)          # raw input
    discount_is_percent = db.Column(db.Boolean, default=False)
    commission_amount = db.Column(db.Float, default=0)        # doctor cut snapshot
    # **Whose line this is, when it is not the invoice's own doctor.**
    #
    # An invoice belongs to one doctor, which was true for as long as an
    # invoice was one outpatient visit. A hospital stay broke it: the bill for
    # three days belongs to the admitting doctor, and the operation on the
    # second day was done by a surgeon who is neither of them. Reading the
    # share off the invoice's doctor priced the surgeon's work at the wrong
    # rate — silently, because both numbers look plausible.
    #
    # Nullable, and null means "the invoice's doctor" — so every line ever
    # written before this column behaves exactly as it did.
    doctor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True,
                          index=True)
    # **Which part of the clinic earned this line**, set the first time the
    # bill is posted to the books (``cost_centres.for_item``) or by whatever
    # wrote the line when it knows better — the theatre, the drug round.
    # Kept once set, so the answer does not move when the rules do.
    cost_centre_id = db.Column(db.Integer, db.ForeignKey("cost_centres.id"),
                               nullable=True, index=True)
    # **What the payer pays on this line, kept apart from every other
    # discount.** Cover was stored only as the line's discount, and the claim
    # was the invoice's discount total — so a cashier's own discount on
    # another line went to the insurer too (a 200 cover and a 30 courtesy
    # discount claimed as 230). Written by `billing.apply_coverage` on every
    # line it looks at, 0 where the payer pays nothing; empty on every line
    # billed before it existed, which keep reading as they did.
    payer_amount = db.Column(db.Float)
    # The payer's prior approval this line is covered under, and — when the
    # contract asks for one and none is on file — a flag that holds the bill
    # out of the claim until it arrives (`utils/approvals.py`).
    approval_id = db.Column(db.Integer, db.ForeignKey("insurance_approvals.id"))
    approval_needed = db.Column(db.Boolean)
    # **Why the family pays what it pays on this line** — `not_covered`,
    # `excluded`, `deductible`, `copay`, `room_ceiling`, `over_ceiling` —
    # and how much the contract's terms took off the cover
    # (`utils/contract_terms`). Empty where the payer covers what its rule
    # says, and on every line billed before this existed.
    cover_note = db.Column(db.String(16))
    cover_cut = db.Column(db.Float)
    # **Which of the contract's groups decided this line** (ع-٦), and the
    # family's discount its rule gave on the family's own share — kept apart
    # from the cover so the claim reads the cover alone, and so the line's
    # discount is known to be the contract's and recomputed with it.
    contract_group_id = db.Column(db.Integer,
                                  db.ForeignKey("payer_contract_groups.id"))
    group_discount = db.Column(db.Float)

    invoice = db.relationship("Invoice", back_populates="items")
    approval = db.relationship("InsuranceApproval")
    contract_group = db.relationship("PayerContractGroup")
    service = db.relationship("Service")
    doctor = db.relationship("User", foreign_keys=[doctor_id])
    cost_centre = db.relationship("CostCentre")

    @property
    def on_date(self):
        """The day this line belongs to, for grouping and display.

        Its own date when one was recorded, and the invoice's otherwise —
        stated as a derivation here rather than written into the column, so
        "nobody recorded it" stays a different answer from "it happened on
        the day of the bill".
        """
        if self.service_date:
            return self.service_date
        return self.invoice.invoice_date if self.invoice is not None else None

    # In whole piastres, then as the program's float (`utils/money`, ف-٤):
    # a percentage discount is rounded half up, never by the float's whim.
    @property
    def gross_piastres(self):
        return money.times_piastres(money.piastres(self.unit_price),
                                    self.quantity or 1)

    @property
    def discount_piastres(self):
        gross = self.gross_piastres
        # As before the piastre rule: a fixed discount stops at the line's
        # price; a percentage is taken as written, so a 150% discount still
        # nets a line below zero (posted as one line, as it always was).
        if self.discount_is_percent:
            return money.percent_piastres(gross, self.discount_value or 0)
        return min(money.piastres(self.discount_value), gross)

    @property
    def net_piastres(self):
        return self.gross_piastres - self.discount_piastres

    @property
    def gross(self):
        return money.pounds(self.gross_piastres)

    @property
    def discount_amount(self):
        return money.pounds(self.discount_piastres)

    @property
    def net(self):
        return money.pounds(self.net_piastres)

    @property
    def earner_id(self):
        """**Whose money this line is** — and the only place that is decided.

        ``doctor_id`` on the line, and the invoice's doctor when the line does
        not name one. Every screen that asks "what has this doctor earned"
        must ask it here: the answer used to be read straight off the invoice,
        which paid the surgeon at the admitting doctor's rate and paid the
        round to whoever the bill happened to belong to. Two readings of one
        question is how a doctor's statement and the doctor's own screen come
        to disagree about their pay.
        """
        if self.doctor_id:
            return self.doctor_id
        return self.invoice.doctor_id if self.invoice is not None else None

    @classmethod
    def earned_by(cls, doctor_id):
        """The same question as SQL, for queries that must not load the rows.

        Returns a filter expression, so **the query it goes into has to join
        ``Invoice``** — the fallback is a column on the invoice and there is no
        honest way to answer without it.
        """
        return db.func.coalesce(cls.doctor_id, Invoice.doctor_id) == doctor_id

    def __repr__(self):
        return f"<InvoiceItem {self.description}>"


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=False, index=True)
    amount = db.Column(db.Float, default=0, nullable=False)
    method = db.Column(db.String(12), default="cash", nullable=False)
    # "payment" = money in; "refund" = money out (e.g. exam re-billed as consult).
    kind = db.Column(db.String(10), default="payment", nullable=False)
    received_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    # The cashier shift (وردية) this money was taken in, so each till session
    # reconciles independently. Null for payments recorded outside any shift.
    shift_id = db.Column(db.Integer, db.ForeignKey("cashier_shifts.id"), nullable=True, index=True)
    # Which till this money landed in. The method says how the family paid;
    # this says where it came to rest — two different facts, and a clinic with
    # reception on two floors has both of them taking cash.
    account_id = db.Column(db.Integer, db.ForeignKey("cash_accounts.id"),
                           nullable=True, index=True)
    paid_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    notes = db.Column(db.String(200))
    # What the patient actually handed over, when it is more than the amount
    # applied to the invoice (a 200 note for a 127.50 bill). Only ``amount``
    # enters the drawer/ledger; the difference is change given back on the
    # spot. Null = the patient paid the exact amount.
    tendered = db.Column(db.Float)
    # ح-٣ — «رقم العملية»: what the bank or the machine calls this payment,
    # so a transfer the clinic cannot find in its statement can be traced
    # back to the family who said they sent it. Only for REFERENCE_METHODS.
    reference = db.Column(db.String(REFERENCE_MAX))

    account = db.relationship("CashAccount")

    @staticmethod
    def clean_reference(method, raw):
        """The reference as stored: trimmed, cut to the column, and nothing
        at all for a method that has none."""
        if method not in REFERENCE_METHODS:
            return None
        text = " ".join((raw or "").split())[:REFERENCE_MAX]
        return text or None

    @property
    def handed_over(self):
        """Cash put on the counter for this payment (= amount when exact)."""
        return money.pounds(money.piastres(
            self.tendered if self.tendered is not None else self.amount))

    @property
    def change_due(self):
        """Change the cashier owes the patient for this payment."""
        if self.kind == "refund" or self.tendered is None:
            return 0.0
        return money.pounds(max(0, money.piastres(self.tendered)
                                - money.piastres(self.amount)))

    @property
    def signed_piastres(self):
        """+ for a payment, − for a refund, in whole piastres."""
        whole = money.piastres(self.amount)
        return -whole if self.kind == "refund" else whole

    @property
    def signed_amount(self):
        """+ for a payment, − for a refund (drawer/paid maths)."""
        return money.pounds(self.signed_piastres)

    invoice = db.relationship("Invoice", back_populates="payments")
    receiver = db.relationship("User")
    shift = db.relationship("CashierShift", back_populates="payments")

    def __repr__(self):
        return f"<Payment {self.amount} for inv={self.invoice_id}>"


class RefundRequest(db.Model):
    """A refund awaiting a manager's decision (F4 approval workflow).

    Non-admin staff can't take money out of the drawer directly: their refund
    becomes a pending request; an admin approves (which posts the real refund
    Payment + journal entry) or rejects it. Admins refund directly as before.
    """

    __tablename__ = "refund_requests"

    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"),
                           nullable=False, index=True)
    amount = db.Column(db.Float, nullable=False)
    method = db.Column(db.String(12), default="cash", nullable=False)
    reason = db.Column(db.String(200))
    status = db.Column(db.String(10), default="pending", nullable=False,
                       index=True)  # pending / approved / rejected
    requested_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # ر-١ — the invoice lines the cashier ticked, "12,15". Kept until the
    # manager decides, so the doctor's share that goes with the money is
    # those lines' share and not the whole bill's.
    line_ids = db.Column(db.String(200))
    # ر-٣ — the refund the approval posted, and when the desk said the money
    # was in the family's hand. Approved-and-not-handed is what rings the
    # requester's bell: the manager pressed «وافق» in an office, and the
    # family is still standing at the counter.
    payment_id = db.Column(db.Integer, db.ForeignKey("payments.id"), nullable=True)
    handed_at = db.Column(db.DateTime)
    handed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    invoice = db.relationship("Invoice")
    requester = db.relationship("User", foreign_keys=[requested_by])
    decider = db.relationship("User", foreign_keys=[decided_by])
    hander = db.relationship("User", foreign_keys=[handed_by])

    @classmethod
    def to_hand_over(cls, user_id=None):
        """Approved refunds whose money has not been handed over yet — all of
        them, or only the ones this person asked for."""
        q = cls.query.filter(cls.status == "approved", cls.handed_at.is_(None),
                             cls.payment_id.isnot(None))
        if user_id is not None:
            q = q.filter(cls.requested_by == user_id)
        return q.order_by(cls.decided_at).all()

    @property
    def lines(self):
        """The ticked lines still on the invoice, in its order."""
        wanted = {int(x) for x in (self.line_ids or "").split(",") if x.strip().isdigit()}
        if not wanted or self.invoice is None:
            return []
        return [it for it in self.invoice.items if it.id in wanted]

    def __repr__(self):
        return f"<RefundRequest {self.amount} inv={self.invoice_id} {self.status}>"


class DiscountRequest(db.Model):
    """A discount the desk wrote that waits for a manager («موافق / لا»).

    Asked for as the refund's twin: a discount bigger than the clinic lets the
    desk give alone is not put on the line; the line keeps its full price and
    this row waits for a manager in the bell. Approving puts the discount on
    the line as it was written; rejecting leaves the line as it is. Off unless
    the clinic switches it on (``utils/discount_approval``).
    """
    __tablename__ = "discount_requests"

    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"),
                           nullable=False, index=True)
    # The line it is for. A line deleted meanwhile leaves the request with
    # nothing to put the discount on, and approving it then does nothing.
    item_id = db.Column(db.Integer, db.ForeignKey("invoice_items.id",
                                                  ondelete="SET NULL"),
                        nullable=True, index=True)
    # As the desk wrote it — a percentage or a fixed figure — and what that
    # came to in pounds when it was asked, which is what the manager reads.
    value = db.Column(db.Float, nullable=False, default=0)
    is_percent = db.Column(db.Boolean, nullable=False, default=False)
    amount = db.Column(db.Float, nullable=False, default=0)
    line_gross = db.Column(db.Float, nullable=False, default=0)
    reason = db.Column(db.String(200))
    # A named discount (the automatic one, or one picked from the list) that
    # waits instead of a line's own discount: the whole rule goes on the bill
    # when approved, as it would have without the wait. ``item_id`` is empty.
    discount_id = db.Column(db.Integer, db.ForeignKey("named_discounts.id",
                                                      ondelete="SET NULL"),
                            nullable=True)
    status = db.Column(db.String(10), default="pending", nullable=False,
                       index=True)  # pending | approved | rejected
    requested_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    decided_at = db.Column(db.DateTime)
    # When the person who asked saw the answer — until then it is in their bell.
    seen_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    invoice = db.relationship("Invoice")
    item = db.relationship("InvoiceItem")
    discount = db.relationship("NamedDiscount")
    requester = db.relationship("User", foreign_keys=[requested_by])
    decider = db.relationship("User", foreign_keys=[decided_by])

    @property
    def percent(self):
        """The discount as a share of the line, for the manager to judge."""
        if not self.line_gross:
            return 0.0
        return round(100.0 * (self.amount or 0) / self.line_gross, 1)


class CashDrawerDay(db.Model):
    """The cashier's drawer for one day: the opening change float reception is
    handed at the start of the day. Expected cash = float + cash collected −
    cash refunds, reconciled against the counted amount at close.
    """
    __tablename__ = "cash_drawer_days"

    id = db.Column(db.Integer, primary_key=True)
    drawer_date = db.Column(db.Date, unique=True, nullable=False, index=True)
    opening_float = db.Column(db.Float, default=0, nullable=False)
    opened_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    opened_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    # Close-of-day reconciliation (optional).
    # The till this shift is a session on. One shift = one person + one
    # drawer + a window of time; two cash drawers open at once are two shifts,
    # because two people are each short on their own.
    account_id = db.Column(db.Integer, db.ForeignKey("cash_accounts.id"),
                           nullable=True, index=True)
    counted_cash = db.Column(db.Float)
    closed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    closed_at = db.Column(db.DateTime)
    notes = db.Column(db.String(255))

    account = db.relationship("CashAccount")
    opener = db.relationship("User", foreign_keys=[opened_by])
    closer = db.relationship("User", foreign_keys=[closed_by])

    def __repr__(self):
        return f"<CashDrawerDay {self.drawer_date} float={self.opening_float}>"


class CashierShift(db.Model):
    """A cashier's till session (وردية). A cashier opens a shift with a change
    float, collects money against it, then closes it against the counted cash.
    Every ``Payment`` taken while the shift is open is tagged to it, so each
    session reconciles on its own (X/Z report) instead of one big daily bucket.
    """
    __tablename__ = "cashier_shifts"

    id = db.Column(db.Integer, primary_key=True)
    # Serial audit number (SHIFT-2026-000001) — the shift's identity on
    # reviews and the end-of-day report.
    shift_number = db.Column(db.String(40), unique=True, index=True)
    label = db.Column(db.String(60))                 # optional name (صباحي/مسائي)
    status = db.Column(db.String(10), default="open", nullable=False)  # open|closed
    opening_float = db.Column(db.Float, default=0, nullable=False)
    opened_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    opened_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    # Close-of-shift reconciliation.
    # The till this shift is a session on. One shift = one person + one
    # drawer + a window of time; two cash drawers open at once are two shifts,
    # because two people are each short on their own.
    account_id = db.Column(db.Integer, db.ForeignKey("cash_accounts.id"),
                           nullable=True, index=True)
    counted_cash = db.Column(db.Float)
    closed_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    closed_at = db.Column(db.DateTime)
    notes = db.Column(db.String(255))
    # The handover to the safe this close produced, when the drawer has a safe
    # to hand over to. Null covers three different situations on purpose —
    # the till sweeps nowhere, the drawer held only its float, or the transfer
    # could not be posted — because all three mean the same thing to anybody
    # reading it: the money is still in the drawer.
    handover_id = db.Column(db.Integer, db.ForeignKey("cash_movements.id"),
                            nullable=True)

    account = db.relationship("CashAccount")
    opener = db.relationship("User", foreign_keys=[opened_by])
    closer = db.relationship("User", foreign_keys=[closed_by])
    payments = db.relationship("Payment", back_populates="shift")
    handover = db.relationship("CashMovement")

    # --- lookups -------------------------------------------------------
    @classmethod
    def open_for(cls, user_id):
        """The user's currently-open shift, if any."""
        return (cls.query.filter_by(opened_by=user_id, status="open")
                .order_by(cls.opened_at.desc()).first())

    @classmethod
    def any_open(cls):
        return cls.query.filter_by(status="open").order_by(cls.opened_at.desc()).first()

    # --- money ---------------------------------------------------------
    @property
    def by_method(self):
        """Net collected per method (payments − refunds)."""
        out = {}
        for p in self.payments:
            out[p.method] = round(out.get(p.method, 0) + p.signed_amount, 2)
        return out

    @property
    def collected(self):
        """Net money in over the shift (payments − refunds)."""
        return round(sum(p.signed_amount for p in self.payments), 2)

    @property
    def refunds(self):
        return round(sum(p.amount or 0 for p in self.payments if p.kind == "refund"), 2)

    @property
    def cash_collected(self):
        return round(sum(p.signed_amount for p in self.payments if p.method == "cash"), 2)

    @property
    def cash_paid_out(self):
        """Cash that left this drawer during the shift.

        The cashier pays a supplier 175 out of the till. Until this existed
        the shift still expected those 175 to be there, so the count came up
        short and the variance landed on the cashier — for doing their job.

        Matched by ``shift_id`` rather than by a date window, because an
        expense carries a date and a shift carries a time: two shifts on the
        same day would each have been charged the other's payments.
        """
        return self.paid_out_for([self.id]).get(self.id, 0.0)

    @classmethod
    def paid_out_for(cls, shift_ids):
        """``{shift_id: cash out}`` for many shifts in two queries.

        The property above used to do its own two queries, which is fine for
        one shift and is sixty shifts × two on a month's summary. Batched here
        and called with a single id from the property, so there is one
        definition of "cash that left this drawer" rather than a fast copy
        beside a slow one — a rollup that disagreed with the shift report it
        totals would be worse than a slow rollup.
        """
        from app.models.doctor_payout import DoctorPayout
        from app.models.expense import Expense
        from app.models.payable import SupplierPayment

        ids = [i for i in (shift_ids or []) if i]
        if not ids:
            return {}
        out = {i: 0.0 for i in ids}
        # A doctor paid out of the drawer is cash that left the drawer. Leave
        # it out and the shift expects money that is not there, and the cashier
        # is short by exactly what the clinic told them to hand over.
        for model in (Expense, SupplierPayment, DoctorPayout):
            for shift_id, total in (
                    db.session.query(model.shift_id,
                                     db.func.sum(model.amount))
                    .filter(model.shift_id.in_(ids))
                    .group_by(model.shift_id).all()):
                out[shift_id] = round(out.get(shift_id, 0.0) + (total or 0), 2)
        return out

    @property
    def credit_cash(self):
        """Cash the patient account moved through this drawer — deposits
        taken in, less balances handed back (`app/utils/patient_credit`).
        Not a payment on any bill, and in the drawer all the same."""
        from app.utils.patient_credit import cash_by_shift

        return cash_by_shift([self.id]).get(self.id, 0.0)

    @property
    def expected_cash(self):
        """What the drawer should hold: float + cash in − cash out."""
        return round((self.opening_float or 0) + self.cash_collected
                     + self.credit_cash - self.cash_paid_out, 2)

    @property
    def variance(self):
        """Counted − expected (over/short). None until the shift is closed."""
        if self.counted_cash is None:
            return None
        return round(self.counted_cash - self.expected_cash, 2)

    @property
    def handed_over(self):
        """What went to the safe when this shift closed. 0 when nothing did."""
        return round(self.handover.amount, 2) if self.handover else 0.0

    @property
    def left_in_drawer(self):
        """What stayed behind for the next session — the change float.

        Counted minus handed over, rather than the float that was typed in:
        the two are the same figure when everything goes to plan, and when
        they are not, the drawer holds what it holds. This is the number the
        next shift is offered as its opening float, so reading it off the
        count is the difference between offering what is really there and
        offering what somebody meant to leave.
        """
        if self.counted_cash is None:
            return None
        return round(self.counted_cash - self.handed_over, 2)

    @property
    def duration_minutes(self):
        end = self.closed_at or datetime.utcnow()
        return int((end - self.opened_at).total_seconds() // 60)

    def __repr__(self):
        return f"<CashierShift {self.id} {self.status} float={self.opening_float}>"
