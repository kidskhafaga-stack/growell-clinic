"""The doctor apologises: the booked families get the nearest time after it,
kept for them, and first place on the list if nobody answers.

«اعتذار يتبعت للحالات الحجزه اعتذار ونطلب منهم يحجزوا موعد اخر ولهم الاولوية
فى اقرب وقت نحدده يبقى متاح بعد تاريخ الاعتذار» (the owner, 28 Dec 2026), and
the way chosen of three: «ميعاد مقترح محجوز ليهم».

Until now a doctor's time off (``ScheduleException``) stopped new bookings and
left the old ones where they were: the families came to a closed door.

Now, when time off is saved and somebody is booked in it, the schedules screen
says so and offers «ابعت اعتذار واحجزلهم أقرب ميعاد». Pressed:

* each booking moves to the nearest free time **after** the time off, in the
  order they were booked, so the first booked keeps the first place — and the
  time is really taken, nobody else can book it;
* the family gets the clinic's «اعتذار الطبيب» message: the apology, the new
  time, «ردّ بكلمة أكّد، أو كلّمنا لو عايز ميعاد تاني»;
* a reply of «أكّد» (or «تمام», «موافق», «ok») confirms it; so can the desk;
* kept for ``hold_hours()`` (24 by default). Not answered by then, the time
  goes back to everybody, and the family stays first on «إعادة الحجز
  بأولوية» for the desk to call.

Nothing is sent before a person presses the button, and the message follows
the clinic's own WhatsApp settings (a link a person presses, or sent by
itself), its send window and the family's opt-out.
"""
import re
from datetime import datetime, timedelta

from app.extensions import db
from app.models import Appointment, AppointmentHold, Setting
from app.utils.clock import local_today

TYPE = "doctor_apology"
#: The other way of saying sorry: no time is kept, the family is asked to
#: book again and is first on the list (``STYLE_KEY`` = «rebook»).
REBOOK_TYPE = "doctor_apology_rebook"
HOURS_KEY = "apology_hold_hours"

#: «تبقى فيتشر مفتوحة ونقدر نتحكم فيها» (the owner, 28 Dec): off — time off
#: is saved and nothing else happens, as before; «ask» — the apology screen
#: opens and a person presses; «auto» — the apology goes out as soon as the
#: time off is saved.
MODE_KEY = "apology_mode"
MODES = ("off", "ask", "auto")
#: «hold» — the nearest free time after it is kept for the family; «rebook» —
#: the booking is let go, the family is asked to book again and is first on
#: «إعادة الحجز بأولوية».
STYLE_KEY = "apology_style"
STYLES = ("hold", "rebook")
DEFAULT_HOURS = 24
TICK_KEY = "apology_tick"
TICK_MINUTES = 5

#: What a family may write to keep the new time, compared after normalising.
YES = ("اكد", "اكيد", "تمام", "موافق", "موافقه", "ماشي", "اوكي", "اوك", "ok", "okay", "yes",
       "تم", "حاضر", "تمام شكرا", "تمام تمام", "confirm")
_MARKS = re.compile(r"[\u064B-\u065F\u0670\u0640]")


def _norm(text):
    s = _MARKS.sub("", (text or "").strip().lower())
    s = (s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
          .replace("ة", "ه").replace("ى", "ي"))
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_YES = {_norm(w) for w in YES}


def mode():
    m = (Setting.get(MODE_KEY) or "").strip()
    return m if m in MODES else "off"


def style():
    s = (Setting.get(STYLE_KEY) or "").strip()
    return s if s in STYLES else "hold"


def save_settings(form):
    Setting.set(MODE_KEY, form.get("apology_mode") if form.get("apology_mode") in MODES else "off")
    Setting.set(STYLE_KEY, form.get("apology_style") if form.get("apology_style") in STYLES else "hold")
    try:
        hours = int(form.get("apology_hours") or DEFAULT_HOURS)
    except ValueError:
        hours = DEFAULT_HOURS
    Setting.set(HOURS_KEY, str(max(2, min(hours, 96))))


def hold_hours():
    try:
        n = int(Setting.get(HOURS_KEY) or DEFAULT_HOURS)
    except ValueError:
        n = DEFAULT_HOURS
    return max(2, min(n, 96))


# ------------------------------------------------------------------ who is hit
def affected(doctor_id, first, last=None, start=None, end=None):
    """The bookings a time off lands on: still to come («scheduled»), on the
    days ``first``–``last``, and — for a few hours' break on one day — inside
    ``start``–``end``. Booked first, first."""
    last = last or first
    q = (Appointment.query
         .filter(Appointment.doctor_id == doctor_id, Appointment.status == "scheduled",
                 Appointment.appt_date >= first, Appointment.appt_date <= last,
                 Appointment.appt_date >= local_today()))
    out = []
    for a in q.order_by(Appointment.created_at, Appointment.id).all():
        if start is not None and end is not None and not (start <= a.appt_time < end):
            continue
        out.append(a)
    held = {h.appointment_id for h in AppointmentHold.query.filter(
        AppointmentHold.appointment_id.in_([a.id for a in out] or [0]),
        AppointmentHold.state == "waiting").all()}
    return [a for a in out if a.id not in held]


def _next_free(doctor_id, after):
    from app.utils.appointments import hold_the_diary, next_available

    hold_the_diary(doctor_id)
    return next_available(doctor_id, from_date=after + timedelta(days=1))


def proposals(doctor_id, appts, after=None):
    """What «ابعت» would do, without doing it: ``[(appointment, date|None,
    "HH:MM"|None)]`` in the order they were booked, each taking the next free
    time after the one before took its own."""
    from app.utils.appointments import LOOKAHEAD_DAYS, available_slots

    if not appts:
        return []
    after = after or max(a.appt_date for a in appts)
    picked, out, day, i = set(), [], after + timedelta(days=1), 0
    pending = list(appts)
    while pending and i < LOOKAHEAD_DAYS:
        for slot in available_slots(doctor_id, day):
            if not pending:
                break
            if (day, slot) in picked:
                continue
            picked.add((day, slot))
            out.append((pending.pop(0), day, slot))
        day += timedelta(days=1)
        i += 1
    out.extend((a, None, None) for a in pending)
    return out


def on_time_off(doctor_id, first, last, start=None, end=None, user=None):
    """Called when time off is saved. ``None`` when the clinic has this off or
    nobody is booked in it; ``"ask"`` when the apology screen should open;
    the holds when it went out by itself («auto»)."""
    if mode() == "off":
        return None
    hit = affected(doctor_id, first, last, start, end)
    if not hit:
        return None
    if mode() == "ask":
        return "ask"
    return apply(doctor_id, [a.id for a in hit], user=user)


def untold(doctor_id=None):
    """Time off still to come that lands on bookings nobody apologised for:
    ``[(exception-like dict, [appointments])]`` — the line that stays on the
    schedules screen until somebody acts."""
    from app.models import ScheduleException

    if mode() == "off":
        return []
    q = ScheduleException.query.filter(ScheduleException.exc_date >= local_today())
    if doctor_id:
        q = q.filter(ScheduleException.doctor_id == doctor_id)
    out = []
    for e in q.order_by(ScheduleException.exc_date).all():
        hit = affected(e.doctor_id, e.exc_date, e.exc_date,
                       None if e.is_full_day else e.start_time, None if e.is_full_day else e.end_time)
        if hit:
            out.append((e, hit))
    return out


# ------------------------------------------------------------------ the message
def render(hold, lang="ar", kind=TYPE):
    from app.utils import whatsapp as wa

    a, p = hold.appointment, hold.patient
    return wa.render(wa.template_body(kind), {
        "patient": p.display_name(lang) if p else "",
        "first_name": (p.display_name(lang) or "").split(" ")[0] if p else "",
        "clinic": Setting.get("clinic_name_ar") or Setting.get("clinic_name") or "",
        "doctor": hold.doctor.display_name(lang) if hold.doctor else "",
        "old_date": hold.old_date.strftime("%Y-%m-%d"),
        "date": hold.new_date.strftime("%Y-%m-%d") if hold.new_date else "",
        "time": hold.new_time.strftime("%H:%M") if hold.new_time else "",
        "hours": str(hold_hours()),
    })


def _send(hold, user_id=None, kind=TYPE):
    from app.utils import whatsapp as wa

    if wa.type_is_off(kind):
        return None
    phone = hold.patient.contact_phone if hold.patient else None
    if not phone:
        return None
    log = wa.send(render(hold, kind=kind), phone, patient_id=hold.patient_id,
                  appointment_id=hold.appointment_id, user_id=user_id,
                  template_type=kind, image_url=wa.template_image(kind))
    hold.message_id = getattr(log, "id", None)
    return log


# ------------------------------------------------------------------ the press
def apply(doctor_id, appointment_ids, reason=None, user=None, how=None):
    """Move these bookings to the nearest free times after their time off,
    keep each for the family, and send the apology. Returns the holds.

    ``how`` = «rebook» (or the clinic's ``style()``): nothing is kept — each
    booking is let go, the family is asked to book again, and is first on
    the list."""
    from app.utils import appt_reminder

    how = how if how in STYLES else style()
    user_id = getattr(user, "id", None)
    appts = (Appointment.query.filter(Appointment.id.in_(appointment_ids or [0]),
                                      Appointment.doctor_id == doctor_id,
                                      Appointment.status == "scheduled")
             .order_by(Appointment.created_at, Appointment.id).all())
    if not appts:
        return []
    after = max(a.appt_date for a in appts)
    until = datetime.utcnow() + timedelta(hours=hold_hours())
    holds = []
    for a in appts:
        hold = AppointmentHold(appointment_id=a.id, patient_id=a.patient_id, doctor_id=doctor_id,
                               old_date=a.appt_date, old_time=a.appt_time,
                               reason=(reason or "")[:200] or None, created_by=user_id)
        free = _next_free(doctor_id, after) if how == "hold" else None
        if how == "rebook":
            a.status, a.cancel_reason = "cancelled", "doctor_apology"
            hold.state = "released"
            db.session.add(hold)
            db.session.flush()
            appt_reminder.cancel(a.id)
            _send(hold, user_id, kind=REBOOK_TYPE)
        elif free:
            a.rescheduled_from = f"{a.appt_date.isoformat()} {a.time_label}"[:120]
            a.appt_date = datetime.strptime(free["date"], "%Y-%m-%d").date()
            a.appt_time = datetime.strptime(free["time"], "%H:%M").time()
            hold.new_date, hold.new_time, hold.held_until = a.appt_date, a.appt_time, until
            db.session.add(hold)
            db.session.flush()        # the next family must see this time taken
            appt_reminder.cancel(a.id)
            _send(hold, user_id)
        else:
            # Nothing free in the whole lookahead: straight on the list.
            a.status, a.cancel_reason = "cancelled", "doctor_apology"
            hold.state = "released"
            db.session.add(hold)
            db.session.flush()
        holds.append(hold)
    db.session.commit()
    _bell()
    return holds


# ------------------------------------------------------------------ outcomes
def _close(hold, state, user=None):
    hold.state = state
    hold.closed_at = datetime.utcnow()
    hold.closed_by = getattr(user, "id", None)


def confirm(hold, user=None):
    """The family keeps the new time."""
    if hold.state != "waiting":
        return False
    from app.utils import appt_reminder

    _close(hold, "confirmed", user)
    if hold.appointment is not None:
        appt_reminder.schedule(hold.appointment, user_id=getattr(user, "id", None))
    db.session.commit()
    _bell()
    return True


def cancel(hold, user=None):
    """The family does not want another time: the booking is let go."""
    if not hold.is_open:
        return False
    a = hold.appointment
    if a is not None and a.status == "scheduled":
        a.status, a.cancel_reason = "cancelled", "doctor_apology"
        from app.utils import appt_reminder
        appt_reminder.cancel(a.id)
    _close(hold, "cancelled", user)
    db.session.commit()
    _bell()
    return True


def settled(hold, user=None):
    """The desk called a family on the list and booked them (or moved the
    held time to another one): off the list."""
    if not hold.is_open:
        return False
    _close(hold, "moved" if hold.state == "waiting" else "done", user)
    db.session.commit()
    _bell()
    return True


def release(hold):
    a = hold.appointment
    if a is not None and a.status == "scheduled":
        a.status, a.cancel_reason = "cancelled", "apology_unanswered"
        from app.utils import appt_reminder
        appt_reminder.cancel(a.id)
    hold.state = "released"


def expire(now=None):
    """Times kept past their hour go back to everybody; their families stay on
    the list. Returns how many."""
    now = now or datetime.utcnow()
    late = (AppointmentHold.query.filter(AppointmentHold.state == "waiting",
                                         AppointmentHold.held_until.isnot(None),
                                         AppointmentHold.held_until < now).all())
    for h in late:
        release(h)
    if late:
        db.session.commit()
        _bell()
    return len(late)


def maybe_expire(now=None):
    """From the heartbeat: at most once every few minutes, and only when
    something is kept."""
    now = now or datetime.utcnow()
    if not AppointmentHold.query.filter_by(state="waiting").first():
        return None
    last = Setting._read(TICK_KEY)
    try:
        if last and now - datetime.fromisoformat(last) < timedelta(minutes=TICK_MINUTES):
            return None
    except ValueError:
        pass
    if not Setting.swap(TICK_KEY, last, now.isoformat()):
        return None
    return expire(now)


def on_reply(log):
    """A family's «أكّد» on WhatsApp keeps the time. ``None`` when the message
    is not that, or nothing of theirs is kept. Never raises."""
    try:
        if log is None or _norm(log.body) not in _YES:
            return None
        from app.utils.whatsapp import normalize_phone

        target = normalize_phone(log.to_phone or "")
        if not target:
            return None
        for h in AppointmentHold.query.filter_by(state="waiting").order_by(AppointmentHold.id).all():
            phone = h.patient.contact_phone if h.patient else None
            if phone and normalize_phone(phone) == target:
                confirm(h)
                return h
    except Exception:  # noqa: BLE001 — a reply must never break receiving messages
        db.session.rollback()
    return None


# ------------------------------------------------------------------ the list
def open_holds():
    """«إعادة الحجز بأولوية»: still waiting first (soonest to run out first),
    then the released ones in the order they were booked."""
    rows = AppointmentHold.query.filter(AppointmentHold.state.in_(("waiting", "released"))).all()
    return sorted(rows, key=lambda h: (h.state != "waiting",
                                       h.held_until or datetime.max, h.created_at, h.id))


def released_count():
    """The families whose kept time ran out — what the bell says, one read."""
    return AppointmentHold.query.filter_by(state="released").count()


def counts():
    q = AppointmentHold.query
    return {"waiting": q.filter_by(state="waiting").count(),
            "released": q.filter_by(state="released").count()}


def _bell():
    try:
        from app.utils import notifications
        notifications.invalidate()
    except Exception:  # noqa: BLE001
        pass
