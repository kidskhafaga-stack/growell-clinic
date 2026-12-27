"""A booking's deposit (``PARENTS_ONLINE_PLAN.md`` ي-٤).

Asked as *«وكمان هيتعمل في الحجز اون لاين … يبقي عندنا الواتس اب وعندنا
الموقع الثنين متاحين»*: a family that books from the parents' page, the
clinic's website, WhatsApp or the phone can pay ahead with InstaPay or a
wallet.

**Where the money goes.** Into the patient's own account
(``models/patient_credit``), not a bill of its own. The visit is billed the
usual way when it happens, and the cashier pays it from the account
(«اخصم من رصيد العيلة») — so the deposit is never charged twice. If the
booking is declined or the appointment cancelled, what is left is handed back
from the same account, the way any credit is.

**Nobody's money is taken on a word.** On the parents' page the family says
«دفعت» and a person checks the bank or wallet app (``parents_requests.
confirm_pay``). From WhatsApp, the phone or the website, a person records the
deposit here after seeing it arrive.
"""
from app.extensions import db

#: What a family writes in the transfer's note for a booking: short, and the
#: same in the WhatsApp message and on the booking requests screen.
CODE_PREFIX = "B"

#: The methods a deposit can come in. Cash and card are there too: a family
#: that passes by the desk to pay ahead is the same deposit.
METHODS = ("instapay", "wallet", "cash", "card", "transfer")


class DepositError(ValueError):
    """Why a deposit could not be recorded (an i18n key's last part)."""


def code(booking):
    return f"{CODE_PREFIX}{booking.id}"


def amount():
    """The deposit the clinic asks for, from «طلب ميعاد» in the parents'
    page settings: the amount typed there, else the consultation's price.
    ``0`` when the clinic asks for none."""
    from app.utils import parents_requests as pr

    return pr.deposit_amount()


def on():
    return amount() > 0


def paid_for(booking_ids):
    """``{booking_id: pounds}`` paid as deposits, in one query."""
    from app.models import PatientCredit

    ids = [i for i in set(booking_ids or []) if i]
    if not ids:
        return {}
    rows = (db.session.query(PatientCredit.booking_request_id, db.func.sum(PatientCredit.amount))
            .filter(PatientCredit.booking_request_id.in_(ids), PatientCredit.kind == "in")
            .group_by(PatientCredit.booking_request_id).all())
    return {bid: round(total or 0, 2) for bid, total in rows if total}


def claimed_online(booking_ids):
    """The bookings whose family said «دفعت» on the parents' page and wait
    for «وصل» on «طلبات الأهل»."""
    from app.models import ParentRequest

    ids = [i for i in set(booking_ids or []) if i]
    if not ids:
        return set()
    rows = (ParentRequest.query.with_entities(ParentRequest.booking_request_id)
            .filter(ParentRequest.booking_request_id.in_(ids), ParentRequest.pay_state == "claimed").all())
    return {r[0] for r in rows}


def is_closed(booking):
    """Declined, or booked and the appointment cancelled since: a deposit
    is not taken for it, and one taken waits to be handed back."""
    from app.models.appointment import ACTIVE_STATUSES

    if booking.status == "declined":
        return True
    if booking.status == "booked" and booking.appointment is not None:
        return booking.appointment.status not in ACTIVE_STATUSES
    return False


def to_give_back(bookings):
    """``{booking_id: pounds}`` for closed bookings whose deposit is still in
    the family's account — at most what the account holds."""
    from app.utils import patient_credit

    closed = [b for b in bookings if b.patient_id and is_closed(b)]
    paid = paid_for([b.id for b in closed])
    held = patient_credit.balances([b.patient_id for b in closed if b.id in paid])
    out = {}
    for b in closed:
        left = min(paid.get(b.id, 0), held.get(b.patient_id, 0))
        if left > 0.009:
            out[b.id] = round(left, 2)
    return out


def take(booking, pounds, method, ref, user, shift_id=None, account_id=None, note_extra=""):
    """Record a deposit that arrived. Returns the account row. Raises
    :class:`DepositError`."""
    from app.models import ActivityLog, Payment
    from app.utils import patient_credit

    if booking is None or booking.patient is None:
        raise DepositError("no_patient")
    if is_closed(booking):
        raise DepositError("closed")
    if method not in METHODS:
        raise DepositError("bad_method")
    ref = Payment.clean_reference(method, ref) if ref else None
    words = " · ".join(x for x in (f"عربون حجز {code(booking)}", ref, note_extra) if x)
    try:
        row = patient_credit.take(booking.patient, pounds, method=method, user=user,
                                  shift_id=shift_id, account_id=account_id, note=words)
    except patient_credit.CreditError as err:
        raise DepositError(str(err)) from err
    row.booking_request_id = booking.id
    ActivityLog.record("booking_request.deposit", user_id=getattr(user, "id", None),
                       entity="booking_request", entity_id=booking.id,
                       detail=f"{row.amount:g} {method} {ref or ''}".strip())
    db.session.flush()
    return row


def whatsapp(booking, lang="ar"):
    """The ready message with how to pay — for a person to read and send.
    ``None`` when there is no number, no deposit, or no way to pay online."""
    from app.models import Setting
    from app.utils import parents_requests as pr
    from app.utils.whatsapp import normalize_phone, wa_link

    pay = pr.pay_info()
    pounds = amount()
    phone = booking.contact_phone or (booking.patient.contact_phone if booking.patient else None)
    phone = normalize_phone(phone) if phone else None
    if not phone or pay is None or pounds <= 0:
        return None
    clinic = (Setting.get("clinic_name_ar") or Setting.get("clinic_name") or "").strip()
    lines = []
    if lang == "en":
        lines.append(f"Hello, to confirm the booking please pay a deposit of {pounds:g} EGP. "
                     "It comes off the visit.")
        if pay.get("instapay"):
            lines.append(f"InstaPay: {pay['instapay']}")
        if pay.get("wallet"):
            lines.append(f"Wallet: {pay['wallet']}")
        if pay.get("name"):
            lines.append(f"In the name of: {pay['name']}")
        lines.append(f"Please write {code(booking)} in the transfer note and send us the transaction number.")
    else:
        lines.append(f"أهلاً بحضرتك، علشان نأكد الحجز ياريت تدفعوا عربون {pounds:g} ج.م، "
                     "وبيتخصم من الكشف.")
        if pay.get("instapay"):
            lines.append(f"إنستاباي: {pay['instapay']}")
        if pay.get("wallet"):
            lines.append(f"محفظة: {pay['wallet']}")
        if pay.get("name"):
            lines.append(f"باسم: {pay['name']}")
        lines.append(f"اكتبوا {code(booking)} في ملاحظة التحويل، وابعتولنا رقم العملية.")
    if clinic:
        lines.append(clinic)
    return wa_link(phone, "\n".join(lines))
