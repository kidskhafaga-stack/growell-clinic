"""Appointments & smart scheduling (Phase 3).

Includes the doctor's "Today's Appointments" board, conflict-free booking,
the appointment status lifecycle, and per-doctor working-hours schedules.
"""
import re
from datetime import datetime, timedelta

from flask import (
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required

from app.blueprints.appointments import appointments_bp
from app.extensions import db
from app.i18n import t
from app.models import (
    ActivityLog,
    Appointment,
    DoctorSchedule,
    Patient,
    ScheduleException,
    Setting,
    BookingRequest,
    User,
    VaccineBrand,
    WaitlistEntry,
)
from app.models.booking_request import OPEN_STATUSES
from app.models.appointment import (
    ACTIVE_STATUSES,
    APPOINTMENT_TYPES,
    DEFAULT_APPT_TYPE,
    type_minutes,
)
from app.models.doctor_schedule import WEEKDAY_ORDER
from app.utils.appointments import (
    available_slots,
    consult_window_days,
    consultation_window,
    LOOKAHEAD_DAYS,
    first_available_doctor,
    hold_the_diary,
    list_doctors,
    next_available,
    parse_date_arg,
    slot_duration,
    taken_times,
)
from app.utils import appt_reminder as reminders
from app.utils import booking_requests
from app.utils import no_show
from app.utils import patient_flags as flags
from app.utils.clock import local_now, local_today
from app.utils.decorators import admin_required, cashier_access, client_ip, module_required
from app.utils.money import format_money
from app.utils.sequences import retry_on_number_clash

MODULE = "appointments"

#: A time as the slot list writes it — carried in a link, so checked.
_SLOT = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")


def _appt_type(value):
    """Validate a posted appointment-type key, falling back to the default."""
    from app.utils.visit_types import valid_key
    return value if valid_key(value) else DEFAULT_APPT_TYPE


def _vaccine_brands():
    """Active, in-production vaccine brands for the booking picker."""
    return (VaccineBrand.query
            .filter(VaccineBrand.is_discontinued.is_(False))
            .join(VaccineBrand.vaccine)
            .order_by(VaccineBrand.name).all())


# ----------------------------------------------- board (Today's screen) ----
@appointments_bp.route("/")
@module_required(MODULE)
def index():
    on_date = parse_date_arg(request.args.get("date"))
    doctors = list_doctors()

    # Default the doctor filter: the logged-in doctor sees their own board.
    # With the privacy policy on, a doctor is locked to it (no switching).
    from app.utils.privacy import doctor_locked_id
    locked = doctor_locked_id()
    doctor_id = locked or request.args.get("doctor_id", type=int)
    if doctor_id is None and current_user.role == "doctor":
        doctor_id = current_user.id

    # The board shows each child's name and their guardian's phone, so the
    # patient, their family **and the guardians** come along rather than one
    # query per row. The guardians were missing, and reading the phone
    # fetched them row by row — found by the load test (``tools/loadtest``).
    from sqlalchemy.orm import selectinload

    from app.models import Family as _Family

    query = (Appointment.query
             .options(selectinload(Appointment.patient)
                      .selectinload(Patient.family)
                      .selectinload(_Family.parents))
             .filter(Appointment.appt_date == on_date))
    if doctor_id:
        query = query.filter(Appointment.doctor_id == doctor_id)
    appointments = query.order_by(Appointment.appt_time).all()

    # Stat cards (per the reference design): total / done / waiting / no-show.
    stats = {
        "total": len(appointments),
        "completed": sum(1 for a in appointments if a.status == "completed"),
        "in_progress": sum(1 for a in appointments if a.status == "in_progress"),
        "waiting": sum(1 for a in appointments if a.status in ("waiting", "scheduled")),
        "no_show": sum(1 for a in appointments if a.status == "no_show"),
    }
    # What the nurse measured, read before the child's turn comes round.
    # The station already flags it; this is the same judgement on the screen
    # the *doctor* is looking at, because the nurse cannot always tell how
    # serious a number is and the doctor is the one who decides.
    flags = _red_flags(appointments)

    # Payment snapshot per appointment, so the doctor sees who paid / who's
    # still owing while the clinic is running.
    pay = _payment_status(appointments, on_date)
    stats["paid"] = sum(1 for a in appointments if pay.get(a.id, {}).get("state") == "paid")
    stats["unpaid"] = sum(
        1 for a in appointments if pay.get(a.id, {}).get("state") in ("unpaid", "partial")
    )
    # With one doctor in view, "the current patient" is a question with one
    # answer and the big card below is right. Looking at the whole clinic it
    # is not: ten doctors are examining ten children, and picking the first
    # row that happens to say `in_progress` puts somebody else's patient under
    # a heading that reads "المريض الحالي". So the clinic view gets a card per
    # عيادة instead, and the big card is kept for the doctor's own board.
    current = current_summary = None
    clinics = None
    if doctor_id:
        current = next((a for a in appointments if a.status == "in_progress"), None)
        current_summary = _current_summary(current.patient) if current else None
    else:
        clinics = _clinics_now(appointments, on_date, flags)

    # Collection + the doctor's own share, today and this month (invoice-based,
    # consistent with the doctor statement screen).
    fin = _finance_summary(doctor_id, on_date)

    # Visit-type breakdown (كشف/متابعة/تطعيم…) + new vs returning, day & month.
    breakdown = _visit_breakdown(doctor_id, on_date)

    # Active waiting-list entries (optionally filtered to the selected doctor).
    wl_query = WaitlistEntry.query.filter_by(status="active")
    if doctor_id:
        wl_query = wl_query.filter(
            db.or_(WaitlistEntry.doctor_id == doctor_id,
                   WaitlistEntry.doctor_id.is_(None))
        )
    waitlist = wl_query.order_by(WaitlistEntry.created_at).all()
    # Families who asked and are waiting for an answer — a count on the
    # board, because the board is where the desk already is.
    requests_waiting = len(booking_requests.pending(doctor_id))
    # Families moved by a doctor's apology, still to settle (utils/apology).
    from app.utils import apology as _apology
    rebook_open = sum(_apology.counts().values())
    from app.utils import doctor_note as _dnote
    dnotes_waiting = _dnote.count()

    # The booking that was just made, when the desk may collect and there is
    # something to collect. Read from the URL rather than the session so a
    # refresh does not resurrect a prompt somebody has already dealt with.
    just_booked = None
    asked = request.args.get("collect", type=int)
    if asked and current_user.can_collect:
        candidate = db.session.get(Appointment, asked)
        if candidate is not None and candidate.appt_date == on_date:
            just_booked = candidate

    services = _bookable_services()
    return render_template(
        "appointments/board.html",
        just_booked=just_booked,
        appointments=appointments,
        doctors=doctors,
        doctor_id=doctor_id,
        on_date=on_date,
        prev_date=(on_date - timedelta(days=1)).isoformat(),
        next_date=(on_date + timedelta(days=1)).isoformat(),
        today=local_today().isoformat(),
        stats=stats,
        current=current,
        current_summary=current_summary,
        clinics=clinics,
        waitlist=waitlist,
        requests_waiting=requests_waiting, rebook_open=rebook_open, dnotes_waiting=dnotes_waiting,
        appt_types=APPOINTMENT_TYPES,
        pay=pay,
        flags=flags,
        fin=fin,
        breakdown=breakdown,
        bookable_services=services,
        fix_services=_fix_services(services),
        doctor_marks=_doctor_marks(),
        doctor_locked=bool(locked),
        doctor_tags=_doctor_tags(doctors) if not doctor_id else {},
        # CONTRACTS_PLAN.md ع-١ — the family's card beside the name, for the
        # children who have one, in one query.
        cards=_cards_for(appointments, on_date),
    )


def _cards_for(appointments, on_date):
    from app.utils import coverage_card

    return coverage_card.states_for([a.patient_id for a in appointments], on_date)


def _fix_services(services):
    """The services as plain rows for the change-service search."""
    lang = getattr(g, "lang", "ar")
    return [{"id": s.id, "name": s.display_name(lang),
             "price": float(s.price) if s.price else 0} for s in services]


#: How many tones the doctor tags cycle through — see ``.doc-tag`` in the board.
DOCTOR_TONES = 6


def _doctor_tags(doctors):
    """``{doctor_id: {"name", "tone"}}`` for the whole-clinic board.

    «لما نجيب الكل يبقى واضح اسم الطبيب». Looking at everyone's day, a row
    with no doctor on it answers the wrong half of the question — so each row
    carries its doctor's name, in a tone that stays the same for that doctor
    all day (it follows the doctor's place in the list, not the row's), so
    the eye can follow one doctor down the table. Read from the list the
    board already loaded: no query per row.
    """
    lang = getattr(g, "lang", "ar")
    return {d.id: {"name": d.display_name(lang), "tone": i % DOCTOR_TONES}
            for i, d in enumerate(doctors)}


def _finance_summary(doctor_id, on_date):
    """Collection + doctor share for a doctor (or the whole clinic) — today and
    month-to-date. Invoice-date based, matching the doctor statement screen.

    The sums come from ``Invoice.paid_and_share_for`` — the properties'
    own arithmetic without loading the month's invoices, their lines and
    their payments as objects, which was a third of every board load.
    """
    from app.models import Invoice

    def window(first, last):
        ids = db.session.query(Invoice.id).filter(
            Invoice.invoice_date >= first, Invoice.invoice_date <= last)
        if doctor_id:
            ids = ids.filter(Invoice.doctor_id == doctor_id)
        totals = Invoice.paid_and_share_for(ids).values()
        return {
            "collection": round(sum(paid for paid, _ in totals), 2),
            "share": round(sum(share for _, share in totals), 2),
        }

    return {
        "today": window(on_date, on_date),
        "month": window(on_date.replace(day=1), on_date),
    }


# The live picture of the clinic — one card per عيادة, the red-flag map and
# the day's room assignments. Moved out to `app/utils/clinic_now` when the
# doctor's dashboard needed the same answer: it was private to this module,
# so the only other way to have it there was a second copy of it.
from app.utils.clinic_now import _clinics_now, _red_flags  # noqa: E402


def _visit_breakdown(doctor_id, on_date):
    """Visit-type breakdown for the board (doctor + reception): how many of each
    visit type (كشف / متابعة / تطعيم …) and how many new vs returning patients —
    today and month-to-date. Whole panel and its month/new-old parts are each
    show/hide-able from settings so the board never gets crowded."""
    if Setting.get("board_show_breakdown", "1") == "0":
        return {"enabled": False}

    from collections import Counter
    from flask import g
    from app.utils.visit_types import active_types, label as vt_label

    lang = getattr(g, "lang", "ar")
    show_month = Setting.get("board_breakdown_month", "1") != "0"
    show_newold = Setting.get("board_breakdown_newold", "1") != "0"
    month_start = on_date.replace(day=1)

    # Real visits only — a cancelled or no-show slot is not a patient seen.
    # Counted by the database: the month's appointments were being loaded
    # as objects only to be counted.
    real = [Appointment.status.notin_(("cancelled", "no_show"))]
    if doctor_id:
        real.append(Appointment.doctor_id == doctor_id)
    day_window = real + [Appointment.appt_date == on_date]
    month_window = real + [Appointment.appt_date >= month_start,
                           Appointment.appt_date <= on_date]

    def by_type(window):
        return Counter(dict(
            db.session.query(Appointment.appt_type, db.func.count())
            .filter(*window).group_by(Appointment.appt_type).all()))

    day_c = by_type(day_window)
    month_c = by_type(month_window)
    rows, seen = [], set()
    for vt in active_types():
        rows.append({"key": vt.key, "label": vt.display_name(lang),
                     "color": vt.color, "day": day_c.get(vt.key, 0),
                     "month": month_c.get(vt.key, 0)})
        seen.add(vt.key)
    for k in set(day_c) | set(month_c):
        if k not in seen:
            rows.append({"key": k, "label": vt_label(k, lang), "color": "blue",
                         "day": day_c.get(k, 0), "month": month_c.get(k, 0)})

    seen_before = db.aliased(Appointment)

    def _newold(window, start):
        """New = the patient's first-ever real visit (any doctor) falls inside
        the window; otherwise they are a returning patient.

        Asked as "has a real visit before the window starts" — the same
        thing, since every child counted has one inside it — and answered by
        the database. The children were being fetched and sent back as a list,
        which at a hospital is tens of thousands of numbers in one question,
        and SQLite will not take more than 32,766 of them."""
        kid = db.func.count(db.distinct(Appointment.patient_id))
        total = db.session.query(kid).filter(*window).scalar() or 0
        if not total:
            return {"new": 0, "old": 0, "total": 0}
        earlier = (db.session.query(seen_before.id)
                   .filter(seen_before.patient_id == Appointment.patient_id,
                           seen_before.status.notin_(("cancelled", "no_show")),
                           seen_before.appt_date < start)
                   .exists())
        new = db.session.query(kid).filter(*window, ~earlier).scalar() or 0
        return {"new": new, "old": total - new, "total": total}

    return {
        "enabled": True,
        "show_month": show_month,
        "show_newold": show_newold,
        "rows": rows,
        "total": {"day": sum(day_c.values()),
                  "month": sum(month_c.values())},
        "newold": {"day": _newold(day_window, on_date),
                   "month": _newold(month_window, month_start)},
    }


def _maybe_free(appt, base):
    """Could this booking possibly come to nothing? Cheap, and never wrong in
    the dangerous direction.

    A **necessary** condition, not the answer: no base charge means not priced
    (which is not free), a base that costs something cannot come to zero, and
    anything booked on top of it might cost money. It exists so the real check
    below runs on the handful of rows that could be free rather than on every
    row of a full morning — see the query-count guard in
    ``test_paid_on_thursday_for_saturday``, which is what caught this.
    """
    if base is None or appt.extra_service_ids or appt.vaccine_brand_id:
        return False
    price = (base.price_for(appt.doctor) if appt.doctor else base.price) or 0
    return price <= 0


#: "Nobody looked the base charge up" — kept apart from "looked, and there is
#: none". The board looks every type up once and hands the answer in, and a
#: type the clinic has not priced *is* an answer: reading ``None`` as "not
#: given" had every such row look it up again, one query per row. Found by the
#: load test (``tools/loadtest``).
_NOT_GIVEN = object()


def _costs_nothing(appt, base=_NOT_GIVEN):
    """True when this booking would come to exactly zero if billed now.

    Answered by the checkout's own line builder, through the till's
    ``booking_due`` — so "worth collecting" has one definition in this program
    and the board cannot disagree with the screen it sends people to. The
    cheap gate above only decides *whether to ask*; it never answers.
    """
    from app.blueprints.finance.routes import booking_due
    from app.utils.pricing import service_for_visit_type

    if base is _NOT_GIVEN:
        base = service_for_visit_type(appt.appt_type)
    if not _maybe_free(appt, base):
        return False
    due = booking_due(appt, getattr(g, "lang", "ar"))
    return due is not None and due <= 0


def _payment_status(appointments, on_date):
    """Map appointment.id -> payment snapshot from that patient's invoices on
    the date. State is one of: ``paid`` / ``partial`` / ``unpaid`` / ``none``
    (no invoice raised yet)."""
    from app.models import Invoice

    if not appointments:
        return {}
    patient_ids = {a.patient_id for a in appointments}
    from sqlalchemy.orm import selectinload

    invoices = (
        Invoice.query
        .options(selectinload(Invoice.items), selectinload(Invoice.payments))
        .filter(
            db.or_(
                # **The bill raised for this appointment, whatever day it was
                # paid on.** Asked first and answered exactly, because the two
                # rules below are guesses from a date and one of them was
                # wrong every time a family paid in advance: an appointment on
                # Saturday, settled on Thursday, showed "بدون فاتورة" with a
                # Collect button — and the collect screen it opened refused,
                # saying the charges were already on an invoice. See
                # `Invoice.appointment_id`.
                Invoice.appointment_id.in_([a.id for a in appointments]),
                db.and_(
                    Invoice.patient_id.in_(patient_ids),
                    # Today's invoices, plus any still-outstanding balance from
                    # any date — so a charge the doctor added after the patient
                    # paid (or a lingering due) shows up for the cashier
                    # instead of silently disappearing. Kept as the answer for
                    # every invoice raised before the link above existed.
                    db.or_(Invoice.invoice_date == on_date,
                           Invoice.status.in_(["unpaid", "partial"])),
                ),
            )
        ).all()
    )
    by_patient = {}
    linked = {}
    for inv in invoices:
        if inv.appointment_id:
            linked.setdefault(inv.appointment_id, []).append(inv)
        by_patient.setdefault(inv.patient_id, []).append(inv)

    # The base charge per visit type, resolved once for the types on the
    # board rather than once per row: a full morning is forty rows and six
    # types, and this is on the path of every board draw.
    from app.utils.pricing import service_for_visit_type

    bases = {kind: service_for_visit_type(kind)
             for kind in {a.appt_type for a in appointments}}

    out = {}
    for a in appointments:
        # An invoice that names this appointment answers on its own. Falling
        # back to the patient's other invoices here would put somebody else's
        # outstanding balance — last month's, another child's visit — onto a
        # row that is already settled.
        ivs = linked.get(a.id) or by_patient.get(a.patient_id)
        if not ivs:
            # **No invoice is not the same as money owed.** A visit type the
            # clinic prices at nothing — a free follow-up, a consultation this
            # doctor does not charge for — will never have an invoice, and the
            # board was showing "بدون فاتورة" beside a Collect button for every
            # one of them. Reported in those words: *"الاستشارة ليه معلمة إنها
            # ما تحصلتش مع إننا عالجنا الحتة دي للخدمات اللي سعرها صفر؟"*
            #
            # The answer is `booking_due`, which is what the **till** already
            # uses to keep free bookings off its chase list — the same reading
            # of the same question, not a second one. And `None` from it means
            # the price could not be worked out at all, which stays "no
            # invoice": not priced is not the same as free, and a clinic that
            # has not set its prices up should not see every row call itself
            # free of charge.
            free = _costs_nothing(a, bases.get(a.appt_type))
            out[a.id] = {"state": "free" if free else "none"}
            continue
        total = round(sum(i.total for i in ivs), 2)
        balance = round(sum(i.balance for i in ivs), 2)
        # The same rule as `Invoice.recalc_status`, and it used to carry the
        # same fault: a `total > 0` guard meant a bill that came to nothing —
        # a staff member's child on a 100% discount — could not reach "paid",
        # so the board showed a red **Unpaid** and a Collect button beside a
        # family who owed nothing and had nothing to hand over.
        #
        # Written out twice, in two files, and wrong in both. What decides it
        # is the balance: nothing left to collect is settled.
        if balance <= 0:
            state = "paid"
        elif balance < total:
            state = "partial"
        else:
            state = "unpaid"
        out[a.id] = {
            "state": state, "total": total, "balance": balance,
            # Settled with no money — see the badge on the invoice itself.
            "free": total <= 0 and balance <= 0,
            "invoice_id": ivs[0].id if len(ivs) == 1 else None,
            # **Money the clinic is holding for a visit that is not going to
            # happen.** Reported from a board showing "ملغي" and "مدفوع" on
            # one row, with no action beside them and nothing anywhere saying
            # the cash was still on the counter — cancelling has never once
            # looked at the invoice.
            #
            # Read here rather than asked for separately: the status is on the
            # row and the money is already loaded, so this costs no query and
            # cannot disagree with the badge printed next to it.
            "held": (a.status in ("cancelled", "no_show")
                     and round(sum(i.paid for i in ivs), 2) > 0),
        }
    return out


def _current_summary(patient):
    """Growth (latest measurement) + vaccination status for the live patient."""
    from app.models import GrowthRecord
    from app.utils.vaccines import patient_plan, plan_summary

    growth = (GrowthRecord.query.filter_by(patient_id=patient.id)
              .order_by(GrowthRecord.record_date.desc(), GrowthRecord.id.desc()).first())
    try:
        vac = plan_summary(patient_plan(patient))
    except Exception:  # noqa: BLE001
        vac = None
    return {"growth": growth, "vac": vac}


# -------------------------------------------------------- booking ----------
def booking_open():
    """Whether the clinic is accepting new bookings right now."""
    return Setting.get("clinic_booking_open", "1") != "0"


def _booking_blocked():
    """Whether *this* user may not create an appointment right now.

    One helper because the gate has to hold on **every** way in. It used to be
    written inline in ``create`` and nowhere else, so a paused clinic still took
    walk-ins: the doctor saw "booking paused" on their screen, reception carried
    on registering patients, and the setting was decoration. A guard that covers
    one of two doors is worse than none — it tells the person who flipped it
    that something is being enforced.

    An admin still gets through: the emergency in front of reception is real
    whatever the setting says, and the override is logged.
    """
    if booking_open() or current_user.is_admin:
        return False
    flash(t("appointments.booking_closed_msg"), "warning")
    return True


@appointments_bp.route("/toggle-booking", methods=["POST"])
@module_required(MODULE)
def toggle_booking():
    """Pause / resume accepting new bookings from the clinic (doctor's home).

    A simple clinic-wide gate the doctor flips when the day is full or they're
    stepping out; reception sees a clear banner and can't create appointments
    while it's paused (an admin can still override in an emergency)."""
    now_open = booking_open()
    Setting.set("clinic_booking_open", "0" if now_open else "1")
    ActivityLog.record(
        "appointment.booking_toggle", user_id=current_user.id,
        entity="setting", detail=("closed" if now_open else "open"),
        ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("appointments.booking_paused" if now_open else "appointments.booking_resumed"),
          "info" if now_open else "success")
    return redirect(request.referrer or url_for("main.dashboard"))


@appointments_bp.route("/new", methods=["GET", "POST"])
@module_required(MODULE)
def create():
    doctors = list_doctors()
    is_open = booking_open()

    if request.method == "POST":
        if _booking_blocked():
            return redirect(url_for("appointments.create"))
        patient_id = request.form.get("patient_id", type=int)
        doctor_id = request.form.get("doctor_id", type=int)
        on_date = parse_date_arg(request.form.get("appt_date"), default=None)
        slot = (request.form.get("appt_time") or "").strip()
        reason = (request.form.get("reason") or "").strip()
        appt_type = _appt_type((request.form.get("appt_type") or "").strip())

        # Held before the slot is asked about, so a desk booking the same
        # time in the same instant waits for this one and is told it is gone.
        hold_the_diary(doctor_id)
        error = _validate_booking(
            patient_id, doctor_id, on_date, slot,
            online=_is_online(_open_request(request.form.get("from_request", type=int))))
        # A quick registration has had its one service: what the clinic asks
        # for is filled in before the next — where the clinic switched that on
        # (`utils/patient_basics.needs_completion`). Never for a child in the
        # emergency department or a bed.
        from app.utils import patient_basics as _basics

        incomplete = (_basics.needs_completion(db.session.get(Patient, patient_id))
                      if not error and patient_id else [])
        if incomplete:
            error = t("basics.complete_first")
        # A payment block stops the booking unless somebody with financial
        # authority says otherwise on this booking, and that override is
        # recorded with their name — the point of the block is that a decision
        # gets made by a person who can make it, not that the family is turned
        # away by a screen.
        held = False
        if not error and flags.blocks_booking(patient_id):
            override = request.form.get("flag_override") == "1"
            if not (override and flags.can_clear(current_user)):
                error = t("flags.blocked_booking")
                held = True
            else:
                ActivityLog.record(
                    "appointment.flag_override", user_id=current_user.id,
                    entity="patient", entity_id=patient_id,
                    ip_address=client_ip())
        # A family's request whose doctor approves too is booked only after
        # that doctor's yes — and a yes from one doctor is not a yes to book
        # them with another. Checked here, on the booking itself, so it holds
        # however the desk reached this form.
        answering = _open_request(request.form.get("from_request", type=int))
        if (not error and answering is not None
                and booking_requests.needs_doctor(answering, doctor_id)):
            doctor = db.session.get(User, doctor_id)
            error = t("booking_requests.doctor_first",
                      doctor=doctor.display_name(getattr(g, "lang", "ar"))
                      if doctor else "")
        if error:
            # Let go of the diary before drawing the form again: nothing was
            # written, and every other desk is waiting on it.
            db.session.rollback()
            flash(error, "danger")
            chosen = db.session.get(Patient, patient_id) if patient_id else None
            from app.blueprints.basics.routes import window as _window

            return render_template(
                "appointments/form.html", doctors=doctors, form=request.form,
                **(_window(chosen, url_for("appointments.create"))
                   if incomplete else {}),
                today=local_today().isoformat(),
                selected_patient=_patient_brief(chosen) if chosen else None,
                appt_types=APPOINTMENT_TYPES, vaccine_brands=_vaccine_brands(),
                doctor_options=_doctor_options(doctors),
                services=_bookable_services(),
                doctor_marks=_doctor_marks(),
                vaccination_service_id=_vaccination_service_id(),
                booking_request=_open_request(
                    request.form.get("from_request", type=int)),
                # The hold stopped it: whoever may lift it is offered the box
                # that says «go ahead on this booking», recorded by name.
                flag_override_offered=held and flags.can_clear(current_user),
            )

        appt = Appointment(
            patient_id=patient_id,
            doctor_id=doctor_id,
            appt_date=on_date,
            appt_time=datetime.strptime(slot, "%H:%M").time(),
            duration_minutes=type_minutes(appt_type, slot_duration(doctor_id, on_date)),
            reason=reason,
            appt_type=appt_type,
            status="scheduled",
        )
        # Vaccination booking: remember the chosen vaccine + dose.
        if appt_type == "vaccination":
            appt.vaccine_brand_id = request.form.get("vaccine_brand_id", type=int) or None
            appt.vaccine_dose = request.form.get("vaccine_dose", type=int) or None
        appt.extra_service_ids = _extra_services_arg() or None
        db.session.add(appt)
        db.session.flush()
        ActivityLog.record(
            "appointment.create", user_id=current_user.id, entity="appointment",
            entity_id=appt.id, ip_address=client_ip(),
        )
        # If this booking came from a waiting-list entry, close it out.
        wl_id = request.form.get("from_waitlist", type=int)
        if wl_id:
            entry = db.session.get(WaitlistEntry, wl_id)
            if entry and entry.status == "active":
                entry.status = "booked"
                entry.appointment_id = appt.id
        # Or from a family's request: it is answered by this booking.
        req_id = request.form.get("from_request", type=int)
        if req_id:
            booking_requests.booked(db.session.get(BookingRequest, req_id),
                                    appt, current_user,
                                    ip_address=client_ip(),
                                    suggested=_suggestion_arg(
                                        request.form.get("suggested")))
        # Queue the day-before reminder. Declines quietly for every ordinary
        # reason (manual mode, type off, no phone, booked for later today) —
        # the reminder's settings card is where those are explained, not a
        # flash message on the booking screen.
        reminders.schedule(appt, user_id=current_user.id,
                           lang=getattr(g, "lang", "ar"))
        # They have rebooked, so the "we missed you — shall we book you in?"
        # waiting in the queue would now be asking for something already done.
        no_show.cancel_for_patient(appt.patient_id)
        # CONTRACTS_PLAN.md ع-٤ — a service on this booking the payer wants
        # an approval for: the request opens now, at the desk, not when the
        # bill finds it missing. Opening it sends nothing (ع-٥ is a press).
        from app.utils import payer_forms
        asked = []
        for service, open_ in payer_forms.asks_for(appt.patient, appointment=appt):
            if open_ is None:
                payer_forms.ask(appt.patient, service, current_user, appointment=appt)
            asked.append(service.name)
        db.session.commit()
        flash(t("appointments.created"), "success")
        if asked:
            flash(t("payer_form.booking_needs", services="، ".join(asked),
                    payer=appt.patient.active_coverage.payer.name), "warning")
        # Consultation follow-up window: warn reception if it's late / overdue.
        if appt_type == "consultation":
            info = consultation_window(patient_id, doctor_id, on_date)
            if info["status"] == "warn":
                flash(t("appointments.consult_warn",
                        days=info["days"], free=info["free_days"]), "warning")
            elif info["status"] == "exceeded":
                flash(t("appointments.consult_exceeded",
                        days=info["days"], max=info["max_days"]), "warning")
        # The desk's next question is always "do I take the money now?", and
        # it used to be answered by remembering to find the row again and
        # press collect. The board is told which booking was just made so it
        # can ask once, in place — and only when there is something to ask
        # about: a free consultation gets no prompt at all, because offering
        # to collect nothing is the step that teaches people to ignore
        # prompts.
        ask = None
        if current_user.can_collect:
            from app.blueprints.finance.routes import booking_due

            due = booking_due(appt, getattr(g, "lang", "ar"))
            if due is None or due > 0:
                ask = appt.id
        return redirect(url_for("appointments.index", date=on_date.isoformat(),
                                doctor_id=doctor_id, collect=ask))

    # Prefill from query params (patient profile or a waiting-list promotion).
    prefill = request.args.get("patient_id", type=int)
    chosen = db.session.get(Patient, prefill) if prefill else None
    form = {
        "doctor_id": request.args.get("doctor_id", ""),
        "appt_type": _appt_type(request.args.get("appt_type", "")),
        "from_waitlist": request.args.get("from_waitlist", ""),
        "from_request": request.args.get("from_request", ""),
        "suggested": (request.args.get("sug", "")
                      if _suggestion_arg(request.args.get("sug")) is not None
                      else ""),
        # Opens on today rather than empty. Almost every booking a desk makes
        # is for today or the next few days, and an empty date box means the
        # slot list below it can say nothing at all until somebody fills it —
        # so the screen's first state is one where its main control is inert
        # and does not say why. A date arriving in the query string wins: that
        # is somebody booking *from* a particular day on the board.
        "appt_date": (request.args.get("date")
                      or local_today().isoformat()),
        # A time chosen before the form — the request card's suggestion. The
        # slot list preselects it if it is still free, and says nothing if
        # it has gone; the booking itself checks again on save.
        "appt_time": (request.args.get("time", "")
                      if _SLOT.fullmatch(request.args.get("time", ""))
                      else ""),
    }
    return render_template(
        "appointments/form.html", doctors=doctors, form=form,
        today=local_today().isoformat(),
        selected_patient=_patient_brief(chosen) if chosen else None,
        appt_types=APPOINTMENT_TYPES, vaccine_brands=_vaccine_brands(),
        doctor_options=_doctor_options(doctors),
        services=_bookable_services(),
        doctor_marks=_doctor_marks(),
        vaccination_service_id=_vaccination_service_id(),
        booking_open=is_open,
        booking_request=_open_request(
            request.args.get("from_request", type=int)),
    )


def _suggestion_arg(value):
    """``"doctor|YYYY-MM-DD|HH:MM"`` as carried with the booking form →
    ``(doctor_id, date, "HH:MM")``; ``"none"`` (nothing was free) → ``()``;
    anything else → ``None``, which records nothing rather than a guess."""
    value = (value or "").strip()
    if value == "none":
        return ()
    parts = value.split("|")
    if len(parts) != 3 or not parts[0].isdigit() or not _SLOT.fullmatch(parts[2]):
        return None
    try:
        on_date = datetime.strptime(parts[1], "%Y-%m-%d").date()
    except ValueError:
        return None
    return (int(parts[0]), on_date, parts[2])


def _open_request(request_id):
    """The request this booking answers, while it is still waiting — shown
    above the form so the desk books what the family asked for."""
    if not request_id:
        return None
    row = db.session.get(BookingRequest, request_id)
    return row if row is not None and row.status in OPEN_STATUSES else None


def _doctor_options(doctors):
    """Doctors as plain dicts for the searchable picker on the booking form."""
    lang = getattr(g, "lang", "ar")
    return [{"id": d.id, "name": d.display_name(lang)} for d in doctors]


def _bookable_services():
    """Active services offered as optional extras at booking time.

    Narrowed to what the clinic can actually deliver. It used to be every
    active row, which is how a clinic with no incubators was offered
    ``حضّانة (يوم)`` at 1500 — and a ticked extra is not a display: it goes
    onto the collect screen as a priced line on the family's bill.

    The rule lives in ``app/utils/services.py`` beside the table it reads, so
    a service shipped for a new capability is covered without anybody
    remembering this function exists.
    """
    from app.models import Service
    from app.utils.services import deliverable

    return deliverable(
        Service.query.filter_by(is_active=True).order_by(Service.name).all())


def _doctor_marks():
    """Which services each doctor is marked as performing, for the browser.

    The doctor is chosen in the same form as the services here, so the list
    has to reorder as that choice changes — which a server-side split cannot
    do. A doctor with no marks is absent from the map, and the screen then
    behaves exactly as it did before.
    """
    from app.utils.doctor_services import marks_map

    return marks_map()


def _vaccination_service_id():
    """The (free) vaccination service id, so ticking it at booking opens the
    vaccine picker: the service itself costs nothing — the vaccine is what the
    parent pays for."""
    from app.blueprints.finance.routes import _vaccine_service

    try:
        svc = _vaccine_service()
        return svc.id if svc is not None else None
    except Exception:                                   # pragma: no cover
        return None


def _extra_services_arg():
    """Sanitise the extra_services[] checkboxes into a comma-separated id list."""
    ids = [s for s in request.form.getlist("extra_services") if s.strip().isdigit()]
    return ",".join(ids[:20])


@appointments_bp.route("/poll")
@module_required(MODULE)
def poll():
    """Cheap change fingerprint for the board's live refresh.

    Covers what the board actually shows: the queue, whether each patient has
    been billed, and what has been collected. Column-only queries over
    indexed columns; the page reloads only when the answer differs, so idle
    polling costs almost nothing and the screen stays current by itself.
    """
    from app.utils.live import board_fingerprint
    from app.utils.privacy import doctor_locked_id

    on_date = parse_date_arg(request.args.get("date"))
    doctor_id = doctor_locked_id() or request.args.get("doctor_id", type=int)
    # The desk's board polls all day: the clinic's mailbox is read on it,
    # after the answer (``utils/mail_channel``).
    from app.utils import heartbeat
    return heartbeat.after_response(
        jsonify({"fp": board_fingerprint(on_date, doctor_id)}))


@appointments_bp.route("/consult-check")
@module_required(MODULE)
def consult_check():
    """JSON: classify a consultation booking against the follow-up window so the
    booking form can warn reception before saving."""
    info = consultation_window(
        request.args.get("patient_id", type=int),
        request.args.get("doctor_id", type=int),
        parse_date_arg(request.args.get("date"), default=None),
    )
    msgs = {
        "no_exam": t("appointments.consult_no_exam"),
        "ok": t("appointments.consult_ok", days=info["days"] or 0),
        "warn": t("appointments.consult_warn",
                  days=info["days"] or 0, free=info["free_days"]),
        "exceeded": t("appointments.consult_exceeded",
                     days=info["days"] or 0, max=info["max_days"]),
    }
    info["message"] = msgs.get(info["status"], "")
    return jsonify(info)


@appointments_bp.route("/slots")
@module_required(MODULE)
def slots():
    """JSON: available slots for a doctor on a date (drives the booking form)."""
    doctor_id = request.args.get("doctor_id", type=int)
    on_date = parse_date_arg(request.args.get("date"), default=None)
    exclude_id = request.args.get("exclude_id", type=int)
    if not doctor_id or not on_date:
        return jsonify({"slots": []})
    online = _is_online(_open_request(request.args.get("from_request", type=int)))
    return jsonify({"slots": available_slots(doctor_id, on_date, exclude_id=exclude_id,
                                             online=online)})


def _is_online(booking_request):
    """A family's own online request may take the places kept for online."""
    from app.utils.appointments import ONLINE_SOURCES

    return bool(booking_request is not None and booking_request.source in ONLINE_SOURCES)


@appointments_bp.route("/next-available")
@module_required(MODULE)
def next_available_slot():
    """JSON: the soonest free slot for a doctor (from a date forward)."""
    doctor_id = request.args.get("doctor_id", type=int)
    from_date = parse_date_arg(request.args.get("date"))
    if not doctor_id:
        return jsonify({"found": False})
    result = next_available(doctor_id, from_date)
    return jsonify({"found": bool(result), **(result or {})})


@appointments_bp.route("/first-available")
@module_required(MODULE)
def first_available():
    """JSON: the soonest free slot across all doctors (from a date forward)."""
    from_date = parse_date_arg(request.args.get("date"))
    result = first_available_doctor(from_date)
    return jsonify({"found": bool(result), **(result or {})})


# -------------------------------------------------- reschedule / walk-in ---
@appointments_bp.route("/<int:appt_id>/reschedule", methods=["POST"])
@module_required(MODULE)
def reschedule(appt_id):
    """Move an appointment to a new date/time (and optionally doctor)."""
    appt = db.get_or_404(Appointment, appt_id)
    new_doctor = request.form.get("doctor_id", type=int) or appt.doctor_id
    new_date = parse_date_arg(request.form.get("appt_date"), default=None)
    new_slot = (request.form.get("appt_time") or "").strip()

    if new_date is None or not new_slot:
        flash(t("appointments.reschedule_need_slot"), "danger")
        return _back_to_board(appt)
    # Same rule as booking. Moving an appointment *backwards* past today is
    # the same slip wearing different clothes, and here it also destroys the
    # date it came from — `rescheduled_from` keeps one previous value.
    if new_date < local_today():
        flash(t("appointments.date_in_past"), "danger")
        return _back_to_board(appt)
    # The slot must be free (ignoring this appointment itself) — asked with
    # the new doctor's diary held, like a booking.
    hold_the_diary(new_doctor)
    if new_slot not in available_slots(new_doctor, new_date, exclude_id=appt.id):
        flash(t("appointments.slot_taken"), "danger")
        return _back_to_board(appt)

    appt.rescheduled_from = f"{appt.appt_date.isoformat()} {appt.time_label}"
    appt.doctor_id = new_doctor
    appt.appt_date = new_date
    appt.appt_time = datetime.strptime(new_slot, "%H:%M").time()
    if appt.status in ("no_show", "cancelled"):
        appt.status = "scheduled"
    reminders.resync(appt, user_id=current_user.id,
                     lang=getattr(g, "lang", "ar"))
    ActivityLog.record(
        "appointment.reschedule", user_id=current_user.id, entity="appointment",
        entity_id=appt.id, detail=appt.rescheduled_from, ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("appointments.rescheduled"), "success")
    return redirect(url_for("appointments.index", date=new_date.isoformat(),
                            doctor_id=new_doctor))


@appointments_bp.route("/walk-in", methods=["POST"])
@module_required(MODULE)
def walk_in():
    """Register a walk-in: book the next free slot today (overbook if full)."""
    # A walk-in is a new appointment, so the pause applies to it. This is the
    # door the gate was missing, and the one reception actually uses.
    if _booking_blocked():
        return redirect(url_for("appointments.index"))
    patient_id = request.form.get("patient_id", type=int)
    doctor_id = request.form.get("doctor_id", type=int)
    reason = (request.form.get("reason") or "").strip()
    appt_type = _appt_type((request.form.get("appt_type") or "").strip())

    if not patient_id or not db.session.get(Patient, patient_id) or not doctor_id:
        flash(t("appointments.walk_in_need"), "danger")
        return redirect(url_for("appointments.index"))

    # The clinic's day, not the server's: a walk-in taken after midnight
    # local time was being stamped with yesterday and never reached the
    # doctor's station, which asks for local_today().
    today = local_today()
    # Two walk-ins for one doctor at once were both given the same next
    # slot. Held first, the second is given the one after.
    hold_the_diary(doctor_id)
    spot = next_available(doctor_id, today, days=1)
    if spot:
        appt_time = datetime.strptime(spot["time"], "%H:%M").time()
    else:
        # Clinic full / outside hours: overbook at the current time — the
        # clinic's time. ``datetime.now()`` is the server's wall clock, so on
        # a UTC host a Cairo walk-in at 10:00 was written down as 07:00, and
        # sat on the board and in the reports at that hour.
        appt_time = local_now().time().replace(second=0, microsecond=0)

    appt = Appointment(
        patient_id=patient_id, doctor_id=doctor_id, appt_date=today,
        appt_time=appt_time, duration_minutes=type_minutes(appt_type),
        reason=reason or t("appointments.walk_in"), appt_type=appt_type,
        is_walk_in=True, status="waiting",
        extra_service_ids=_extra_services_arg() or None,
    )
    appt.apply_status("waiting")  # stamp check-in time
    db.session.add(appt)
    db.session.flush()
    ActivityLog.record(
        "appointment.walk_in", user_id=current_user.id, entity="appointment",
        entity_id=appt.id, ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("appointments.walk_in_added"), "success")
    return redirect(url_for("appointments.index", date=today.isoformat(),
                            doctor_id=doctor_id))


# ------------------------------------------------------------- waitlist ----
@appointments_bp.route("/waitlist", methods=["POST"])
@module_required(MODULE)
def waitlist_add():
    """Add a patient to the waiting list (used when no slot suits them)."""
    patient_id = request.form.get("patient_id", type=int)
    if not patient_id or not db.session.get(Patient, patient_id):
        flash(t("patients.quick_need_name"), "danger")
        return redirect(url_for("appointments.index"))

    entry = WaitlistEntry(
        patient_id=patient_id,
        doctor_id=request.form.get("doctor_id", type=int) or None,
        preferred_from=parse_date_arg(request.form.get("preferred_from"), default=None),
        preferred_to=parse_date_arg(request.form.get("preferred_to"), default=None),
        appt_type=_appt_type((request.form.get("appt_type") or "").strip()),
        reason=(request.form.get("reason") or "").strip() or None,
        note=(request.form.get("note") or "").strip() or None,
    )
    db.session.add(entry)
    db.session.commit()
    flash(t("appointments.waitlist_added"), "success")
    return redirect(request.referrer or url_for("appointments.index"))


@appointments_bp.route("/waitlist/<int:entry_id>/cancel", methods=["POST"])
@module_required(MODULE)
def waitlist_cancel(entry_id):
    entry = db.get_or_404(WaitlistEntry, entry_id)
    entry.status = "cancelled"
    db.session.commit()
    flash(t("appointments.waitlist_removed"), "info")
    return redirect(request.referrer or url_for("appointments.index"))


@appointments_bp.route("/waitlist/<int:entry_id>/book")
@module_required(MODULE)
def waitlist_book(entry_id):
    """Promote a waiting-list entry: open the booking form pre-filled."""
    entry = db.get_or_404(WaitlistEntry, entry_id)
    return redirect(url_for(
        "appointments.create", patient_id=entry.patient_id,
        doctor_id=entry.doctor_id or "", appt_type=entry.appt_type or "",
        from_waitlist=entry.id,
    ))


# ------------------------------------------------------------ requests ----
@appointments_bp.route("/requests")
@module_required(MODULE)
def requests_page():
    """Families who asked for an appointment and have not been given one.

    Oldest first, because the one who has waited longest is the one to
    answer first. Booking opens the ordinary booking screen with the request
    beside it; declining asks why. Nothing here writes to the family.
    """
    from app.utils import request_card
    from app.utils.triage import URGENT_WORDS

    doctor_id = request.args.get("doctor_id", type=int)
    waiting = booking_requests.pending(doctor_id)
    doctors = list_doctors()
    doctor_approves = {r.id: r.doctor_id is not None
                       and booking_requests.policy_for(r.doctor) == "both"
                       for r in waiting}
    # PARENTS_ONLINE_PLAN ي-٤ — the booking's deposit, from any source.
    from app.utils import booking_deposit, site_outside
    from app.utils.facility import module_enabled
    decided = booking_requests.recent_decisions()
    lang = getattr(g, "lang", "ar")
    deposit_on = module_enabled("finance") and booking_deposit.on()
    deposit = {"on": deposit_on, "amount": booking_deposit.amount() if deposit_on else 0,
               "methods": booking_deposit.METHODS,
               "paid": booking_deposit.paid_for([r.id for r in waiting] + [r.id for r in decided])
               if module_enabled("finance") else {},
               "give_back": booking_deposit.to_give_back(decided) if module_enabled("finance") else {},
               "wa": {r.id: booking_deposit.whatsapp(r, lang) for r in waiting} if deposit_on else {},
               # «دفعت» from the parents' page, waiting for «وصل» there — not
               # recorded a second time here.
               "claimed": booking_deposit.claimed_online([r.id for r in waiting]),
               # ي-٥ the website shows how to pay right after booking.
               "site": deposit_on and module_enabled("website") and site_outside.deposit() is not None}
    return render_template(
        "appointments/requests.html",
        pending=waiting,
        # The urgent first, and why: the word the family used, or who said.
        urgent={r.id: booking_requests.is_urgent(r) for r in waiting},
        urgent_words={r.id: booking_requests.urgent_word(r) for r in waiting},
        said={r.id: booking_requests.said_parts(
                  r.message, booking_requests.urgent_word(r))
              for r in waiting},
        urgent_list=list(URGENT_WORDS),
        steps={r.id: booking_requests.steps(r, doctor_approves[r.id])
               for r in waiting},
        # Stage two: beside each request, what the desk would otherwise open
        # three screens for — and the soonest free time, as a suggestion.
        cards=request_card.cards(waiting, getattr(g, "lang", "ar")),
        doctor_names={d.id: d.display_name(getattr(g, "lang", "ar"))
                      for d in doctors},
        lookahead_days=LOOKAHEAD_DAYS,
        decided=decided, deposit=deposit,
        # What the desk has sent *this* user to approve, when they are a
        # doctor — the same screen, with their part at the top.
        mine=booking_requests.awaiting(current_user.id),
        # Per request: does its doctor approve too? A request for "any
        # doctor" is asked of the doctor the desk sends it to.
        doctor_approves=doctor_approves,
        doctors=doctors, doctor_id=doctor_id,
        appt_types=APPOINTMENT_TYPES, today=local_today().isoformat())


@appointments_bp.route("/requests", methods=["POST"])
@module_required(MODULE)
def request_take():
    """Write down what a family asked for — by phone, at the desk, or from a
    WhatsApp conversation in the inbox, which it goes back to."""
    conversation = (request.form.get("conversation") or "").strip()[:64]
    back = (url_for("messages.inbox_thread", key=conversation)
            if conversation else url_for("appointments.requests_page"))
    try:
        booking_requests.take(
            current_user,
            patient_id=request.form.get("patient_id", type=int),
            contact_name=request.form.get("contact_name"),
            contact_phone=request.form.get("contact_phone"),
            doctor_id=request.form.get("doctor_id", type=int),
            wanted_date=parse_date_arg(request.form.get("wanted_date"),
                                       default=None),
            appt_type=(_appt_type((request.form.get("appt_type") or "").strip())
                       if (request.form.get("appt_type") or "").strip()
                       else None),
            message=request.form.get("message"),
            source=request.form.get("source") or "desk",
            conversation_key=conversation,
            ip_address=client_ip())
    except ValueError:
        flash(t("booking_requests.need_who"), "danger")
        return redirect(back)
    db.session.commit()
    flash(t("booking_requests.taken"), "success")
    return redirect(back)


@appointments_bp.route("/requests/measure")
@module_required(MODULE)
def suggestion_measure():
    """How often the desk kept the program's suggested time — the numbers
    stage five of the booking plan is to be decided by."""
    from app.utils import suggestion_measure as measure

    raw = request.args.get("days", "90")
    days = None if raw == "all" else (int(raw) if raw.isdigit() else 90)
    if days not in measure.PERIODS:
        days = 90
    return render_template("appointments/suggestion_measure.html",
                           report=measure.report(days),
                           periods=measure.PERIODS, changes=measure.CHANGES)


@appointments_bp.route("/requests/<int:request_id>/urgent", methods=["POST"])
@module_required(MODULE)
def request_urgent(request_id):
    """A person's word on whether a request is urgent — raising one the
    family's words did not, or saying one they did is not."""
    row = db.get_or_404(BookingRequest, request_id)
    if booking_requests.mark_urgent(
            row, current_user, request.form.get("urgent") == "yes",
            ip_address=client_ip()) is None:
        flash(t("booking_requests.already_decided"), "info")
    else:
        db.session.commit()
    return redirect(url_for("appointments.requests_page",
                            _anchor=f"request-{request_id}"))


@appointments_bp.route("/requests/<int:request_id>/book")
@module_required(MODULE)
def request_book(request_id):
    """Answer a request with a booking: the ordinary booking screen, filled
    in from what the family asked for."""
    row = db.get_or_404(BookingRequest, request_id)
    if row.status not in ("pending", "approved"):
        flash(t("booking_requests.already_decided"), "info")
        return redirect(url_for("appointments.requests_page"))
    # The card's suggested time arrives here: a request that names its
    # doctor is booked with that doctor, whatever the link says; one for
    # "any doctor" with the doctor the card found free.
    doctor_id = row.doctor_id or request.args.get("doctor_id", type=int)
    if booking_requests.needs_doctor(row, doctor_id):
        from app.models import User

        doctor = db.session.get(User, doctor_id)
        flash(t("booking_requests.doctor_first",
                doctor=doctor.display_name(getattr(g, "lang", "ar"))),
              "warning")
        return redirect(url_for("appointments.requests_page"))
    # Only a date the link carries: ``parse_date_arg`` answers an empty one
    # with today, which would overwrite the day the family asked for.
    on_date = (parse_date_arg(request.args.get("date"), default=None)
               if request.args.get("date") else None) or row.wanted_date
    slot = (request.args.get("time") or "").strip()
    # What the program suggests now, worked out here rather than read off
    # the link — whichever button opened the booking. Carried with the form
    # and kept with the request when it is booked (stage five's measure).
    from app.utils.request_card import suggest

    found = suggest(row)
    return redirect(url_for(
        "appointments.create", patient_id=row.patient_id or "",
        doctor_id=doctor_id or "", appt_type=row.appt_type or "",
        date=on_date.isoformat() if on_date else "",
        time=slot if _SLOT.fullmatch(slot) else "",
        sug=(f"{found.doctor_id}|{found.date}|{found.time}" if found
             else "none"),
        from_request=row.id))


@appointments_bp.route("/requests/<int:request_id>/deposit", methods=["POST"])
@module_required(MODULE)
@cashier_access
def request_deposit(request_id):
    """ي-٤ «سجّل العربون»: a deposit that arrived — by InstaPay, a wallet, or
    at the desk — for a booking asked on WhatsApp, the phone or the website.
    Into the family's account; the visit is paid from it at the till."""
    from app.models import CashAccount, CashierShift
    from app.utils import booking_deposit, patient_credit

    row = db.get_or_404(BookingRequest, request_id)
    method = request.form.get("method", "")
    till = CashAccount.for_method(method) if method in booking_deposit.METHODS else None
    shift = CashierShift.open_for(current_user.id) or CashierShift.any_open()
    if method == "cash" and shift is None:
        flash(t("shifts.gate_blocked"), "warning")
        return redirect(url_for("appointments.requests_page") + f"#request-{row.id}")
    try:
        credit = booking_deposit.take(row, request.form.get("amount"), method,
                                      request.form.get("ref"), current_user,
                                      shift_id=shift.id if shift else None,
                                      account_id=till.id if till else None)
    except booking_deposit.DepositError as err:
        db.session.rollback()
        flash(t(f"booking_deposit.err_{err}"), "warning")
        return redirect(url_for("appointments.requests_page") + f"#request-{row.id}")
    db.session.commit()
    patient_credit.post(credit, user_id=current_user.id)
    flash(t("booking_deposit.done", amount=format_money(credit.amount)), "success")
    return redirect(url_for("appointments.requests_page") + f"#request-{row.id}")


@appointments_bp.route("/requests/<int:request_id>/decline", methods=["POST"])
@module_required(MODULE)
def request_decline(request_id):
    row = db.get_or_404(BookingRequest, request_id)
    try:
        done = booking_requests.decline(row, current_user,
                                        request.form.get("reason"),
                                        ip_address=client_ip())
    except ValueError:
        flash(t("booking_requests.need_reason"), "danger")
        return redirect(url_for("appointments.requests_page"))
    if done is None:
        flash(t("booking_requests.already_decided"), "info")
    else:
        db.session.commit()
        flash(t("booking_requests.declined"), "info")
    return redirect(url_for("appointments.requests_page"))


@appointments_bp.route("/requests/<int:request_id>/forward", methods=["POST"])
@module_required(MODULE)
def request_forward(request_id):
    """The desk sends a request to its doctor to approve."""
    row = db.get_or_404(BookingRequest, request_id)
    try:
        done = booking_requests.forward(
            row, current_user, request.form.get("doctor_id", type=int),
            ip_address=client_ip())
    except ValueError:
        flash(t("booking_requests.need_doctor"), "danger")
        return redirect(url_for("appointments.requests_page"))
    if done is None:
        flash(t("booking_requests.already_decided"), "info")
    else:
        db.session.commit()
        flash(t("booking_requests.forwarded"), "success")
    return redirect(url_for("appointments.requests_page"))


@appointments_bp.route("/requests/<int:request_id>/approve", methods=["POST"])
@module_required(MODULE)
def request_approve(request_id):
    """The doctor it was sent to says yes. Nobody else can — not another
    doctor, and not the desk on the doctor's behalf."""
    row = db.get_or_404(BookingRequest, request_id)
    if row.doctor_id != current_user.id:
        abort(403)
    done = booking_requests.approve(row, current_user,
                                    request.form.get("note"),
                                    ip_address=client_ip())
    if done is None:
        flash(t("booking_requests.already_decided"), "info")
    else:
        db.session.commit()
        flash(t("booking_requests.approved"), "success")
    return redirect(url_for("appointments.requests_page"))


@appointments_bp.route("/approval/<int:doctor_id>", methods=["POST"])
@login_required
def approval_policy(doctor_id):
    """A doctor's own rule for requests: approve them too, leave them to the
    desk, or follow the clinic. Theirs to set, and the admin's."""
    doctor = db.get_or_404(User, doctor_id)
    if current_user.id != doctor.id and not current_user.is_admin:
        abort(403)
    chosen = (request.form.get("booking_approval") or "").strip()
    doctor.booking_approval = (chosen if chosen in booking_requests.POLICIES
                               else None)
    ActivityLog.record("booking_request.policy", user_id=current_user.id,
                       entity="user", entity_id=doctor.id,
                       detail=doctor.booking_approval or "clinic",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("booking_requests.policy_saved"), "success")
    return redirect(request.referrer or url_for("main.profile"))


@appointments_bp.route("/patient-search")
@module_required(MODULE)
def patient_search():
    """JSON: matching active patients for the booking search box (name/number)."""
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"patients": []})
    from sqlalchemy.orm import selectinload

    from app.models import Family as _F
    from app.utils import patient_basics as basics
    from app.utils.patients import apply_patient_search
    # The family and its guardians ride along: this runs on every keystroke
    # and `missing` reads both, so without it each row costs its own queries.
    rows = (
        apply_patient_search(Patient.query.filter(Patient.is_active.is_(True)), q)
        .options(selectinload(Patient.family).selectinload(_F.parents))
        .order_by(Patient.full_name)
        .limit(15)
        .all()
    )
    wanted = basics.required()
    return jsonify({"patients": [_patient_brief(p, wanted) for p in rows]})


@appointments_bp.route("/patient-quick", methods=["POST"])
@module_required(MODULE)
@retry_on_number_clash
def patient_quick():
    """Create a minimal patient inline during booking and return it as JSON.

    The three fields, and what counts as each, live in
    :func:`app.utils.patients.quick_create` — the theatre booking screen has
    the same door, and two copies of a rule about what a patient record must
    contain is how two screens end up disagreeing about it.
    """
    from app.utils.patients import QUICK_REASONS, quick_create

    data = request.get_json(silent=True) or {}
    patient, why = quick_create(data.get("full_name"), data.get("gender"),
                                data.get("date_of_birth"))
    if patient is None:
        return jsonify({"ok": False, "error": t(QUICK_REASONS[why])}), 400

    ActivityLog.record(
        "patient.create", user_id=current_user.id, entity="patient",
        entity_id=patient.id, detail=patient.patient_number, ip_address=client_ip(),
    )
    db.session.commit()
    return jsonify({"ok": True, "patient": _patient_brief(patient)})


def _patient_brief(p, wanted=None):
    """Compact patient dict for the booking search/quick-create widgets."""
    from app.utils import patient_basics as basics

    years, months = p.age_parts
    return {
        "id": p.id,
        "name": p.display_name(),
        "number": p.patient_number,
        "age": f"{years}y {months}m" if years else f"{months}m",
        "phone": p.contact_phone or "",
        # Which of the clinic's basics this file still has not got. Here
        # rather than on each screen, because this one dict feeds the search,
        # the quick-create and the already-chosen patient — so the badge
        # lights up in all three from one place.
        "missing": basics.missing(p, keys=wanted),
        # Two children of one name told apart: born, mother, phone.
        "hint": _hint(p),
        # CONTRACTS_PLAN.md ع-١ — the family's card, said while booking.
        "card": _card_brief(p),
    }


def _card_brief(p):
    from app.utils import coverage_card

    st = coverage_card.state(p)
    if st["state"] == coverage_card.NONE:
        return None
    label = (t("card.st_soon", n=st["days_left"]) if st["state"] == coverage_card.SOON
             else t("card.st_" + st["state"]))
    payer = st["card"].payer.display_name(getattr(g, "lang", "ar")) if st["card"].payer else ""
    return {"state": st["state"], "label": label, "payer": payer}


def _hint(patient):
    from app.utils.patients import patient_hint

    return patient_hint(patient, getattr(g, "lang", "ar"))


# ---------------------------------------- the visit that changed shape -----
#
# Booked and charged at the desk, decided in the room. What the program owes
# reception here is **the answer**, not the arithmetic: which way the money
# goes and how much. See ``app/utils/service_settlement``.


def _service_proposal(appt_id, service_id):
    """The proposal, the booking and the service — or an error to show."""
    from app.models import Service
    from app.utils import service_settlement as settle

    appt = db.get_or_404(Appointment, appt_id)
    service = db.session.get(Service, service_id) if service_id else None
    if service_id and service is None:
        return appt, None, None, t("svcfix.no_such_service")
    proposal = (settle.propose_cancellation(appt) if service is None
                else settle.propose_service_change(appt, service))
    if proposal.verdict == "unbilled":
        return appt, service, proposal, t("svcfix.nothing_billed")
    return appt, service, proposal, None


@appointments_bp.route("/<int:appt_id>/service-proposal")
@module_required(MODULE)
@cashier_access
def service_proposal(appt_id):
    """What would happen — asked before anything is changed.

    A separate read so the desk sees the figure and *then* agrees to it. The
    same call decides the wording, so the number on the confirmation and the
    number that gets applied cannot be two different readings.
    """
    service_id = request.args.get("service_id", type=int)
    _, service, proposal, problem = _service_proposal(appt_id, service_id)
    if problem:
        return jsonify({"ok": False, "message": problem})
    return jsonify({
        "ok": True,
        "verdict": proposal.verdict,
        "amount": proposal.amount,
        "was": proposal.was,
        "becomes": proposal.becomes,
        "service": service.name if service is not None else None,
        # Formatted here, not in the template: the same sentence goes to the
        # confirmation dialog and to the flash after it, and a figure written
        # two ways is a figure two people read differently.
        "says": t("svcfix.says_" + proposal.verdict,
                  v=format_money(proposal.amount)),
    })


@appointments_bp.route("/<int:appt_id>/change-service", methods=["POST"])
@module_required(MODULE)
@cashier_access
def change_service(appt_id):
    """Take the board's choice to the service-change wizard.

    **Nothing is changed here** (MONEY_SAFETY_PLAN.md ف-٨). The board asks
    and shows the sentence; the change itself — the reason, the refund or the
    collection, and the numbered voucher — is the wizard's, behind the
    ``service_change`` capability, the same from the board as from the bill.
    """
    service_id = request.form.get("service_id", type=int)
    appt, service, proposal, problem = _service_proposal(appt_id, service_id)
    if problem:
        flash(problem, "warning")
        return _back_to_board(appt)
    if not (current_user.is_admin or current_user.can("service_change")):
        flash(t("svcfix.no_permission"), "warning")
        return _back_to_board(appt)
    item = proposal.item
    return redirect(url_for("finance.service_change_wizard",
                            invoice_id=item.invoice_id, item_id=item.id,
                            service_id=service.id if service else None,
                            appt=appt.id))


# -------------------------------------------------- status lifecycle -------
@appointments_bp.route("/<int:appt_id>/status", methods=["POST"])
@module_required(MODULE)
def change_status(appt_id):
    appt = db.get_or_404(Appointment, appt_id)
    new_status = (request.form.get("status") or "").strip()

    if not Appointment.valid_status(new_status) or not appt.can_transition_to(new_status):
        flash(t("appointments.invalid_transition"), "warning")
        return _back_to_board(appt)

    # Bringing back a cancelled or missed booking puts it in its old time
    # again — and the time may have been given to somebody else since. Only
    # a clash stops it: the hour having gone by does not, because the usual
    # case is a family marked absent at nine who walks in at ten.
    if new_status == "scheduled" and appt.status in ("cancelled", "no_show"):
        hold_the_diary(appt.doctor_id)
        clash = appt.time_label in taken_times(
            appt.doctor_id, appt.appt_date, exclude_id=appt.id)
        if clash:
            db.session.rollback()
            flash(t("appointments.reopen_slot_taken"), "danger")
            return _back_to_board(appt)

    # Capture an optional reason when cancelling or marking a no-show.
    if new_status in ("cancelled", "no_show"):
        reason = (request.form.get("cancel_reason") or "").strip()
        if reason:
            appt.cancel_reason = reason

    appt.apply_status(new_status)
    # A reminder for a cancelled visit is the clinic telling a family to come
    # to something that is not happening.
    reminders.resync(appt, user_id=current_user.id,
                     lang=getattr(g, "lang", "ar"))
    # Somebody left the line (missed, cancelled, went in): the families behind
    # them moved up, and «قرّب دورك» may now be due (utils/queue_turns).
    from app.utils import queue_turns
    queue_turns.after_change(appt, user_id=current_user.id,
                             lang=getattr(g, "lang", "ar"))
    if new_status == "no_show":
        # The most important patient of the day, and the one the program used
        # to do nothing at all about.
        no_show.schedule(appt, user_id=current_user.id,
                         lang=getattr(g, "lang", "ar"))
    ActivityLog.record(
        "appointment.status", user_id=current_user.id, entity="appointment",
        entity_id=appt.id, detail=new_status, ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("appointments.status_changed", status=t("statuses." + new_status)), "success")
    return _back_to_board(appt)


@appointments_bp.route("/<int:appt_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete(appt_id):
    appt = db.get_or_404(Appointment, appt_id)
    target = _back_to_board(appt)
    # Before the row goes: a queued reminder outlives the appointment it points
    # at, and would still go out — to a family whose booking no longer exists.
    reminders.cancel(appt.id)
    db.session.delete(appt)
    ActivityLog.record(
        "appointment.delete", user_id=current_user.id, entity="appointment",
        entity_id=appt_id, ip_address=client_ip(),
    )
    db.session.commit()
    flash(t("appointments.deleted"), "info")
    return target


# ----------------------------------------------- doctor schedules ----------
@appointments_bp.route("/schedules", methods=["GET", "POST"])
@module_required(MODULE)
def schedules():
    doctors = list_doctors()
    selected = request.args.get("doctor_id", type=int)
    if selected is None and current_user.role == "doctor":
        selected = current_user.id
    elif selected is None and doctors:
        selected = doctors[0].id

    if request.method == "POST":
        doctor_id = request.form.get("doctor_id", type=int)
        weekday = request.form.get("weekday", type=int)
        start_raw = request.form.get("start_time") or ""
        end_raw = request.form.get("end_time") or ""
        slot_minutes = request.form.get("slot_minutes", type=int) or 15
        max_patients = request.form.get("max_patients", type=int)
        # «منهم أونلاين»: never more than the window's own cap.
        online_patients = request.form.get("online_patients", type=int)
        if online_patients is not None:
            online_patients = max(online_patients, 0)
            if max_patients is not None:
                online_patients = min(online_patients, max_patients)

        error = _validate_schedule(doctor_id, weekday, start_raw, end_raw)
        if error:
            flash(error, "danger")
            return redirect(url_for("appointments.schedules", doctor_id=doctor_id or selected))

        def _opt_date(name):
            raw = (request.form.get(name) or "").strip()
            try:
                return datetime.strptime(raw, "%Y-%m-%d").date() if raw else None
            except ValueError:
                return None

        db.session.add(DoctorSchedule(
            doctor_id=doctor_id,
            weekday=weekday,
            start_time=datetime.strptime(start_raw, "%H:%M").time(),
            end_time=datetime.strptime(end_raw, "%H:%M").time(),
            slot_minutes=slot_minutes,
            max_patients=max_patients,
            online_patients=online_patients,
            online_from=_online_from(request.form.get("online_from")),
            start_date=_opt_date("start_date"),
            end_date=_opt_date("end_date"),
            season_label=(request.form.get("season_label") or "").strip() or None,
        ))
        db.session.commit()
        flash(t("appointments.schedule_added"), "success")
        return redirect(url_for("appointments.schedules", doctor_id=doctor_id))

    schedule_rows = []
    exceptions = []
    if selected:
        rows = DoctorSchedule.query.filter_by(doctor_id=selected).all()
        by_day = {wd: [] for wd in WEEKDAY_ORDER}
        for r in rows:
            by_day.setdefault(r.weekday, []).append(r)
        for wd in WEEKDAY_ORDER:
            schedule_rows.append((wd, sorted(by_day.get(wd, []), key=lambda s: s.start_time)))
        # Upcoming time off / breaks only (past ones are irrelevant).
        exceptions = (
            ScheduleException.query.filter_by(doctor_id=selected)
            .filter(ScheduleException.exc_date >= local_today())
            .order_by(ScheduleException.exc_date)
            .all()
        )

    free_days, max_days = consult_window_days()
    return render_template(
        "appointments/schedules.html",
        doctors=doctors, selected=selected, schedule_rows=schedule_rows,
        weekday_order=WEEKDAY_ORDER, exceptions=exceptions,
        consult_free_days=free_days, consult_max_days=max_days,
        queue_mode=_queue_mode_now(),
        untold=_untold(selected), apology_mode=_apology_mode(),
    )


def _apology_mode():
    from app.utils import apology
    return apology.mode()


def _untold(doctor_id):
    from app.utils import apology

    return apology.untold(doctor_id) if doctor_id else []


def _queue_mode_now():
    from app.utils import queue_turns

    return queue_turns.mode()


def _online_from(raw):
    """«الأونلاين يبدأ من»: a time («HH:MM») or a turn number (1–999)."""
    raw = (raw or "").strip()
    if raw.isdigit() and 1 <= int(raw) <= 999:
        return str(int(raw))
    try:
        return datetime.strptime(raw, "%H:%M").strftime("%H:%M") if raw else None
    except ValueError:
        return None


@appointments_bp.route("/consult-settings", methods=["POST"])
@module_required(MODULE)
def consult_settings():
    """Save the consultation follow-up window (free / max days)."""
    free = max(request.form.get("consult_free_days", type=int) or 0, 0)
    mx = max(request.form.get("consult_max_days", type=int) or 0, free)
    Setting.set("consult_free_days", str(free))
    Setting.set("consult_max_days", str(mx))
    db.session.commit()
    flash(t("appointments.consult_window_saved"), "success")
    return redirect(url_for("appointments.schedules"))


@appointments_bp.route("/schedules/<int:schedule_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_schedule(schedule_id):
    sched = db.get_or_404(DoctorSchedule, schedule_id)
    doctor_id = sched.doctor_id
    db.session.delete(sched)
    db.session.commit()
    flash(t("appointments.schedule_removed"), "info")
    return redirect(url_for("appointments.schedules", doctor_id=doctor_id))


@appointments_bp.route("/schedules/exception", methods=["POST"])
@module_required(MODULE)
def add_exception():
    """Register a doctor's time off: a full day, a date *range* (vacation from
    date X to date Y — one row per day), or a timed break within one day."""
    from datetime import timedelta

    doctor_id = request.form.get("doctor_id", type=int)
    exc_date = parse_date_arg(request.form.get("exc_date"), default=None)
    exc_date_to = parse_date_arg(request.form.get("exc_date_to"), default=None)
    full_day = bool(request.form.get("is_full_day"))
    if not doctor_id or exc_date is None:
        flash(t("appointments.exc_need"), "danger")
        return redirect(url_for("appointments.schedules", doctor_id=doctor_id))

    start_t = end_t = None
    if not full_day:
        exc_date_to = None  # a timed break applies to a single day
        try:
            start_t = datetime.strptime(request.form.get("start_time") or "", "%H:%M").time()
            end_t = datetime.strptime(request.form.get("end_time") or "", "%H:%M").time()
        except ValueError:
            flash(t("appointments.invalid_time"), "danger")
            return redirect(url_for("appointments.schedules", doctor_id=doctor_id))
        if start_t >= end_t:
            flash(t("appointments.bad_window"), "danger")
            return redirect(url_for("appointments.schedules", doctor_id=doctor_id))

    # Expand a vacation range into one row per day (capped at 60 days),
    # skipping days that already have a full-day exception.
    last = exc_date_to if (exc_date_to and exc_date_to > exc_date) else exc_date
    if (last - exc_date).days > 60:
        last = exc_date + timedelta(days=60)
    reason = (request.form.get("reason") or "").strip() or None
    existing = {e.exc_date for e in ScheduleException.query.filter(
        ScheduleException.doctor_id == doctor_id,
        ScheduleException.exc_date >= exc_date,
        ScheduleException.exc_date <= last,
        ScheduleException.is_full_day.is_(True)).all()}
    added = 0
    day = exc_date
    while day <= last:
        if not (full_day and day in existing):
            db.session.add(ScheduleException(
                doctor_id=doctor_id, exc_date=day, is_full_day=full_day,
                start_time=start_t, end_time=end_t, reason=reason))
            added += 1
        day += timedelta(days=1)
    # Saved from «رسائل الأطباء»: that day of the doctor's message is done.
    note = None
    if request.form.get("note_id", type=int):
        from app.models import DoctorNote
        from app.utils import doctor_note
        note = db.session.get(DoctorNote, request.form.get("note_id", type=int))
        if note is not None and note.doctor_id == doctor_id:
            doctor_note.saved(note, request.form.get("note_period", type=int, default=-1), current_user)
        else:
            note = None
    db.session.commit()
    flash(t("appointments.exc_added_n").replace("{n}", str(added))
          if added > 1 else t("appointments.exc_added"), "success")
    # Families booked inside it (utils/apology), as the clinic chose: nothing
    # («off»), the apology screen for a person to press («ask»), or sent
    # straight away («auto»), so nobody comes to a closed door.
    from app.utils import apology
    told = apology.on_time_off(doctor_id, exc_date, last, start_t, end_t, user=current_user)
    if isinstance(told, list) and told:
        ActivityLog.record("appointments.apology", user_id=current_user.id, entity="doctor",
                           entity_id=doctor_id, detail=f"auto {len(told)}")
        flash(t("apology.done", n=len(told)), "success")
        return redirect(url_for("appointments.rebook"))
    if told == "ask":
        args = {"doctor_id": doctor_id, "first": exc_date.isoformat(), "last": last.isoformat()}
        if start_t and end_t:
            args.update(start=start_t.strftime("%H:%M"), end=end_t.strftime("%H:%M"))
        return redirect(url_for("appointments.apology_page", **args))
    if note is not None:
        return redirect(url_for("appointments.doctor_notes"))
    return redirect(url_for("appointments.schedules", doctor_id=doctor_id))


@appointments_bp.route("/doctor-notes", methods=["GET", "POST"])
@module_required(MODULE)
def doctor_notes():
    """«رسائل الأطباء» — what a doctor wrote to the clinic's WhatsApp about
    not being there, and the days the program read from it, for a person to
    check and save as time off (utils/doctor_note). Nothing is saved, and no
    family told, until they do."""
    from app.models import DoctorNote
    from app.utils import apology, doctor_note

    if request.method == "POST":
        note = db.get_or_404(DoctorNote, request.form.get("note", type=int) or 0)
        if doctor_note.dismiss(note, current_user):
            ActivityLog.record("appointments.doctor_note_dismissed", user_id=current_user.id,
                               entity="doctor", entity_id=note.doctor_id, ip_address=client_ip())
            db.session.commit()
            flash(t("dnote.dismissed"), "info")
        return redirect(url_for("appointments.doctor_notes"))
    cards = []
    for note in doctor_note.waiting():
        rows = []
        for p in doctor_note.periods_of(note):
            hit = [] if p["done"] else apology.affected(note.doctor_id, p["first"], p["last"],
                                                        p["start"], p["end"])
            rows.append(dict(p, booked=len(hit)))
        cards.append({"note": note, "rows": rows})
    return render_template("appointments/doctor_notes.html", cards=cards,
                           recent=doctor_note.recent(), on=doctor_note.enabled())


@appointments_bp.route("/schedules/exception/<int:exc_id>/delete", methods=["POST"])
@module_required(MODULE)
def delete_exception(exc_id):
    exc = db.get_or_404(ScheduleException, exc_id)
    doctor_id = exc.doctor_id
    db.session.delete(exc)
    db.session.commit()
    flash(t("appointments.exc_removed"), "info")
    return redirect(url_for("appointments.schedules", doctor_id=doctor_id))


# --------------------------------------------------------------- helpers ---
def _back_to_board(appt):
    return redirect(url_for("appointments.index", date=appt.appt_date.isoformat(),
                            doctor_id=appt.doctor_id))


def _validate_booking(patient_id, doctor_id, on_date, slot, online=False):
    if not patient_id or not db.session.get(Patient, patient_id):
        return t("common.required") + ": " + t("appointments.patient")
    if not doctor_id:
        return t("common.required") + ": " + t("appointments.doctor")
    if on_date is None:
        return t("common.required") + ": " + t("appointments.date")
    # A booking in the past, which nothing stopped. Found by accident:
    # *"لاقيت نفسي ممكن احجز بتاريخ قبل اليوم — هل احنا عاملينه عن قصد؟"* — no.
    #
    # It is a slip, essentially always: a year typed as 2025, or a month
    # picked one column left. And it is a slip that hides, because the booking
    # lands on a day nobody is going to open again — the family is expected on
    # a date that has been and gone, and the first anybody hears of it is when
    # they do not arrive.
    #
    # Today itself stays bookable. A slot that has already gone by today is
    # refused a step further down, by `available_slots`, which has been doing
    # that all along — so this check is only about the whole day, and it is
    # the only part that was missing.
    if on_date < local_today():
        return t("appointments.date_in_past")
    if not slot:
        return t("common.required") + ": " + t("appointments.time")
    try:
        slot_time = datetime.strptime(slot, "%H:%M").time()
    except ValueError:
        return t("appointments.invalid_time")
    # Conflict prevention: re-check the slot is genuinely free server-side.
    if slot not in available_slots(doctor_id, on_date, online=online):
        return t("appointments.slot_taken")
    return None


def _validate_schedule(doctor_id, weekday, start_raw, end_raw):
    if not doctor_id:
        return t("common.required") + ": " + t("appointments.doctor")
    if weekday is None or weekday < 0 or weekday > 6:
        return t("common.required") + ": " + t("appointments.weekday")
    try:
        start = datetime.strptime(start_raw, "%H:%M").time()
        end = datetime.strptime(end_raw, "%H:%M").time()
    except ValueError:
        return t("appointments.invalid_time")
    if start >= end:
        return t("appointments.bad_window")
    return None


# --------------------------------------------------------- عيادات ----------
@appointments_bp.route("/clinics")
@module_required(MODULE)
def clinics():
    """The عيادات, and who is working in each one on a chosen day.

    Deliberately a *daily* screen rather than a settings page. A doctor is not
    in the same عيادة every day — shifts swap, somebody is on leave, one
    عيادة has the nebuliser this week — so the thing reception actually does
    is set today's arrangement each morning, and the thing a manager actually
    asks is who was where last Tuesday. Both are the same screen with a
    different date.
    """
    from app.models import ClinicRoom, RoomAssignment

    on_date = parse_date_arg(request.args.get("date"))
    rooms = (ClinicRoom.query.order_by(ClinicRoom.sort_order, ClinicRoom.code)
             .all())
    assigned = {row.doctor_id: row for row in
                RoomAssignment.query.filter_by(on_date=on_date).all()}
    # Yesterday's arrangement, offered as the starting point — most days are
    # the same as the day before, and retyping the whole clinic every morning
    # is how a feature stops being used by the second week.
    previous = _previous_assignment(on_date)
    return render_template(
        "appointments/clinics.html", rooms=rooms, doctors=list_doctors(),
        assigned=assigned, previous=previous, on_date=on_date,
        today=local_today().isoformat(),
        prev_date=(on_date - timedelta(days=1)).isoformat(),
        next_date=(on_date + timedelta(days=1)).isoformat(),
    )


def _previous_assignment(on_date):
    """``{doctor_id: room_id}`` from the most recent day that had any."""
    from app.models import RoomAssignment

    last = (RoomAssignment.query.filter(RoomAssignment.on_date < on_date)
            .order_by(RoomAssignment.on_date.desc()).first())
    if last is None:
        return {}
    rows = RoomAssignment.query.filter_by(on_date=last.on_date).all()
    return {row.doctor_id: row.room_id for row in rows}


@appointments_bp.route("/clinics/add", methods=["POST"])
@module_required(MODULE)
def clinic_add():
    """Add a عيادة. The number generates itself — the clinic's own rule for
    everything the program creates."""
    from app.models import ClinicRoom

    room = ClinicRoom(
        code=ClinicRoom.next_code(),
        name_ar=(request.form.get("name_ar") or "").strip() or None,
        name_en=(request.form.get("name_en") or "").strip() or None,
    )
    db.session.add(room)
    ActivityLog.record("clinic_room.create", user_id=current_user.id,
                       entity="clinic_room", detail=str(room.code),
                       ip_address=client_ip())
    db.session.commit()
    flash(t("rooms.added"), "success")
    return redirect(url_for("appointments.clinics",
                            date=request.form.get("date") or None))


@appointments_bp.route("/clinics/<int:room_id>/edit", methods=["POST"])
@module_required(MODULE)
def clinic_edit(room_id):
    from app.models import ClinicRoom

    room = db.get_or_404(ClinicRoom, room_id)
    room.name_ar = (request.form.get("name_ar") or "").strip() or None
    room.name_en = (request.form.get("name_en") or "").strip() or None
    room.is_active = bool(request.form.get("is_active"))
    ActivityLog.record("clinic_room.update", user_id=current_user.id,
                       entity="clinic_room", entity_id=room.id,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("rooms.saved"), "success")
    return redirect(url_for("appointments.clinics",
                            date=request.form.get("date") or None))


@appointments_bp.route("/clinics/<int:room_id>/delete", methods=["POST"])
@module_required(MODULE)
def clinic_delete(room_id):
    """Remove a عيادة — but never one that days of history point at.

    Deleting it would take its assignments with it (cascade), and "who was in
    عيادة ٢ that Tuesday" would quietly become unanswerable. A عيادة that has
    been used gets switched off instead, which keeps the past readable and
    still takes it off tomorrow's list.
    """
    from app.models import ClinicRoom

    room = db.get_or_404(ClinicRoom, room_id)
    if room.assignments:
        room.is_active = False
        flash(t("rooms.deactivated_instead"), "warning")
    else:
        db.session.delete(room)
        flash(t("rooms.deleted"), "success")
    ActivityLog.record("clinic_room.delete", user_id=current_user.id,
                       entity="clinic_room", entity_id=room_id,
                       ip_address=client_ip())
    db.session.commit()
    return redirect(url_for("appointments.clinics",
                            date=request.form.get("date") or None))


@appointments_bp.route("/stations")
@module_required(MODULE)
def stations():
    """Nursing stations, and which عيادات each one covers.

    A settings screen rather than a daily one, which is the opposite of the
    عيادات screen next door and for the same reason: a doctor is in a
    different room on different days, and a nursing station is a fixed place
    beside fixed doors. What changes daily is the rota, and the station reads
    that rather than storing it.
    """
    from app.models import ClinicRoom, NursingStation

    rooms = (ClinicRoom.query.filter_by(is_active=True)
             .order_by(ClinicRoom.sort_order, ClinicRoom.code).all())
    stations = (NursingStation.query
                .order_by(NursingStation.sort_order, NursingStation.id).all())
    # Who each station covers *today*, so the screen shows the consequence of
    # the setting rather than only the setting.
    today = local_today()
    covers = {st.id: st.doctor_ids_on(today) for st in stations}
    doctors = {u.id: u for u in list_doctors()}
    return render_template("appointments/stations.html", rooms=rooms,
                           stations=stations, covers=covers, doctors=doctors,
                           today=today)


@appointments_bp.route("/stations/add", methods=["POST"])
@module_required(MODULE)
def station_add():
    from app.models import ClinicRoom, NursingStation

    name = (request.form.get("name_ar") or "").strip()
    if not name:
        flash(t("station.name_required"), "warning")
        return redirect(url_for("appointments.stations"))
    station = NursingStation(
        name_ar=name,
        name_en=(request.form.get("name_en") or "").strip() or None,
        sort_order=request.form.get("sort_order", type=int) or 0,
    )
    station.rooms = _picked_rooms(ClinicRoom)
    db.session.add(station)
    ActivityLog.record("nursing_station.create", user_id=current_user.id,
                       entity="nursing_station", detail=name,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("station.added"), "success")
    return redirect(url_for("appointments.stations"))


def _picked_rooms(room_model):
    """The عيادات ticked on the form, as rows."""
    ids = [i for i in request.form.getlist("rooms", type=int) if i]
    if not ids:
        return []
    return room_model.query.filter(room_model.id.in_(ids)).all()


@appointments_bp.route("/stations/<int:station_id>/edit", methods=["POST"])
@module_required(MODULE)
def station_edit(station_id):
    from app.models import ClinicRoom, NursingStation

    station = db.get_or_404(NursingStation, station_id)
    station.name_ar = (request.form.get("name_ar") or station.name_ar).strip()
    station.name_en = (request.form.get("name_en") or "").strip() or None
    station.sort_order = request.form.get("sort_order", type=int) or 0
    station.is_active = bool(request.form.get("is_active"))
    station.rooms = _picked_rooms(ClinicRoom)
    db.session.commit()
    flash(t("station.updated"), "success")
    return redirect(url_for("appointments.stations"))


@appointments_bp.route("/stations/<int:station_id>/delete", methods=["POST"])
@module_required(MODULE)
def station_delete(station_id):
    """Deleting one is safe: a station owns no history.

    It is a view over the rota, so removing it loses nothing that was
    recorded — unlike a عيادة, which days of assignments point at. The people
    who were standing at it keep their `nursing_station_id`, which resolves to
    nothing and falls back to the whole clinic rather than to an error.
    """
    from app.models import NursingStation, User

    station = db.get_or_404(NursingStation, station_id)
    name = station.name_ar
    User.query.filter_by(nursing_station_id=station.id).update(
        {"nursing_station_id": None})
    db.session.delete(station)
    ActivityLog.record("nursing_station.delete", user_id=current_user.id,
                       entity="nursing_station", detail=name,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("station.deleted"), "info")
    return redirect(url_for("appointments.stations"))


@appointments_bp.route("/clinics/assign", methods=["POST"])
@module_required(MODULE)
def clinic_assign():
    """Set (or clear) which عيادة each doctor is in on one day."""
    from app.models import ClinicRoom, RoomAssignment

    on_date = parse_date_arg(request.form.get("date"))
    valid = {r.id for r in ClinicRoom.query.all()}
    existing = {row.doctor_id: row for row in
                RoomAssignment.query.filter_by(on_date=on_date).all()}

    for doctor in list_doctors():
        room_id = request.form.get(f"room_{doctor.id}", type=int)
        row = existing.get(doctor.id)
        if room_id in valid:
            if row is None:
                db.session.add(RoomAssignment(on_date=on_date,
                                              doctor_id=doctor.id,
                                              room_id=room_id))
            else:
                row.room_id = room_id
        elif row is not None:
            db.session.delete(row)      # "— " means not working here today

    ActivityLog.record("clinic_room.assign", user_id=current_user.id,
                       entity="clinic_room", detail=on_date.isoformat(),
                       ip_address=client_ip())
    db.session.commit()
    flash(t("rooms.assigned"), "success")
    return redirect(url_for("appointments.clinics", date=on_date.isoformat()))


# ---------------------------------------------------------------------------
# The queue at each doctor's door — the reception screen, «اللي بعده», and
# «قرّب دورك» to the family (utils/queue_turns).
# ---------------------------------------------------------------------------
@appointments_bp.route("/queue")
@module_required(MODULE)
def queue():
    """Today's queue per doctor: who is in, who is next, and the button that
    calls them. A doctor sees their own first; reception sees everyone."""
    from app.models import Setting
    from app.utils import queue_turns

    day = local_today()
    doctor_id = request.args.get("doctor_id", type=int)
    if doctor_id is None and current_user.role == "doctor" \
            and request.args.get("all") is None:
        doctor_id = current_user.id
    rows = queue_turns.board(day, doctor_id)
    if doctor_id and not rows:
        doctor_id, rows = None, queue_turns.board(day)
    return render_template(
        "appointments/queue.html", rows=rows, doctor_id=doctor_id, day=day,
        how=queue_turns.mode(), notify=queue_turns.notify_on(),
        ahead=queue_turns.ahead_limit(),
        # «قرّب دورك» goes by itself only when WhatsApp sends by itself; in
        # manual mode it waits in the list for somebody to press it.
        wa_auto=(Setting.get("crm_mode", "manual") == "automatic"))


@appointments_bp.route("/queue/<int:doctor_id>/next", methods=["POST"])
@module_required(MODULE)
def queue_next(doctor_id):
    """«اللي بعده» — call the next child who has arrived to the door."""
    from app.utils import queue_turns

    day = local_today()
    appt = queue_turns.call_next(doctor_id, day)
    if appt is None:
        flash(t("queue.nobody_waiting"), "warning")
    else:
        ActivityLog.record("appointment.called", user_id=current_user.id,
                           entity="appointment", entity_id=appt.id,
                           ip_address=client_ip())
        queue_turns.after_change(appt, user_id=current_user.id,
                                 lang=getattr(g, "lang", "ar"))
        now = queue_turns.state(doctor_id, day)["now"]
        flash(t("queue.called", n=now[0] if now else ""), "success")
    db.session.commit()
    from app.utils.safe_redirect import same_site_path

    back = same_site_path(request.form.get("back"))
    if back:
        return redirect(back)
    return redirect(url_for("appointments.queue", doctor_id=doctor_id))


@appointments_bp.route("/queue/settings", methods=["POST"])
@module_required(MODULE)
def queue_settings():
    """«قرّب دورك» — on or off, and how close. (The queue's order itself is
    a clinic setting: Settings → the clinic tab.)"""
    from app.models import Setting
    from app.utils import queue_turns

    if not current_user.is_admin:
        abort(403)
    Setting.set(queue_turns.NOTIFY, "1" if request.form.get("notify") else "0")
    try:
        ahead = max(0, min(int(request.form.get("ahead") or queue_turns.DEFAULT_AHEAD), 10))
    except ValueError:
        ahead = queue_turns.DEFAULT_AHEAD
    Setting.set(queue_turns.AHEAD, str(ahead))
    ActivityLog.record("settings.queue", user_id=current_user.id,
                       ip_address=client_ip())
    db.session.commit()
    flash(t("queue.saved"), "success")
    return redirect(url_for("appointments.queue", all=1))


@appointments_bp.route("/queue/screen")
@module_required(MODULE)
def queue_screen():
    """The screen in the waiting room: per doctor, the number called in and
    the next ones. No names — a waiting room is public. Refreshes itself."""
    from app.utils import queue_turns

    return render_template("appointments/queue_screen.html",
                           rows=queue_turns.board(local_today()),
                           how=queue_turns.mode())


# ------------------------------------------------- the doctor's apology ----
def _apology_args():
    src = request.values
    doctor_id = src.get("doctor_id", type=int)
    first = parse_date_arg(src.get("first"), default=None)
    last = parse_date_arg(src.get("last"), default=None) or first
    start = end = None
    try:
        if src.get("start") and src.get("end"):
            start = datetime.strptime(src.get("start"), "%H:%M").time()
            end = datetime.strptime(src.get("end"), "%H:%M").time()
    except ValueError:
        start = end = None
    return doctor_id, first, last, start, end


@appointments_bp.route("/apology", methods=["GET", "POST"])
@module_required(MODULE)
def apology_page():
    """«اعتذار الطبيب» — who is booked in the time off, the nearest time after
    it for each, and one press that keeps those times and tells the families
    (utils/apology; the owner, 28 Dec 2026)."""
    from app.models import User
    from app.utils import apology

    doctor_id, first, last, start, end = _apology_args()
    doctor = db.session.get(User, doctor_id) if doctor_id else None
    if doctor is None or first is None:
        flash(t("apology.need"), "danger")
        return redirect(url_for("appointments.schedules"))
    hit = apology.affected(doctor_id, first, last, start, end)
    if request.method == "POST":
        ids = [int(x) for x in request.form.getlist("appt") if x.isdigit()]
        chosen = [a.id for a in hit if a.id in ids]
        if not chosen:
            flash(t("apology.none_chosen"), "warning")
            back = {"doctor_id": doctor_id, "first": first.isoformat(), "last": last.isoformat()}
            if start and end:
                back.update(start=start.strftime("%H:%M"), end=end.strftime("%H:%M"))
            return redirect(url_for("appointments.apology_page", **back))
        holds = apology.apply(doctor_id, chosen, reason=request.form.get("reason"), user=current_user,
                              how=request.form.get("how"))
        ActivityLog.record("appointments.apology", user_id=current_user.id, entity="doctor",
                           entity_id=doctor_id, detail=f"{first}..{last} n={len(holds)}",
                           ip_address=client_ip())
        db.session.commit()
        flash(t("apology.done", n=len(holds)), "success")
        return redirect(url_for("appointments.rebook"))
    return render_template("appointments/apology.html", doctor=doctor, first=first, last=last,
                           start=start, end=end, rows=apology.proposals(doctor_id, hit, last),
                           hours=apology.hold_hours(), how=apology.style(), mode=apology.mode())


@appointments_bp.route("/rebook", methods=["GET", "POST"])
@module_required(MODULE)
def rebook():
    """«إعادة الحجز بأولوية» — the families moved by an apology: still waiting
    for their answer, then those whose kept time ran out, oldest first."""
    from app.models import AppointmentHold
    from app.utils import apology

    apology.expire()
    if request.method == "POST":
        hold = db.get_or_404(AppointmentHold, request.form.get("hold", type=int) or 0)
        action = request.form.get("action")
        ok = {"confirm": apology.confirm, "cancel": apology.cancel,
              "settled": apology.settled}.get(action, lambda *_: False)(hold, current_user)
        flash(t(f"apology.{action}_ok") if ok else t("apology.not_open"), "success" if ok else "warning")
        return redirect(url_for("appointments.rebook"))
    return render_template("appointments/rebook.html", holds=apology.open_holds(),
                           counts=apology.counts(), now=datetime.utcnow(),
                           hours=apology.hold_hours(), mode=apology.mode(), how=apology.style(),
                           dnote_on=_dnote_on())


def _dnote_on():
    from app.utils import doctor_note
    return doctor_note.enabled()


@appointments_bp.route("/apology/settings", methods=["POST"])
@admin_required
def apology_settings():
    """The clinic decides: off, ask before sending, or send by itself; keep a
    time for each family or ask them to book again (utils/apology)."""
    from app.utils import apology

    from app.utils import doctor_note

    apology.save_settings(request.form)
    doctor_note.save_settings(request.form)
    ActivityLog.record("settings.apology", user_id=current_user.id, entity="setting",
                       detail=f"{apology.mode()} {apology.style()} {apology.hold_hours()} "
                              f"notes={'on' if doctor_note.enabled() else 'off'}")
    db.session.commit()
    flash(t("apology.settings_saved"), "success")
    return redirect(url_for("appointments.rebook") + "#settings")
