"""Messaging module (WhatsApp).

Prepares patient appointment confirmations (and logs them). Depending on the
configured provider the message is either sent through an API or surfaced as a
click-to-send wa.me link for the front desk.
"""
import os
import re
import uuid
from datetime import datetime, timedelta

from flask import (Response, abort, current_app, flash, g, jsonify, redirect,
                   render_template, request, url_for)
from flask_login import current_user
from werkzeug.utils import secure_filename

from app.data_home import upload_dir
from app.blueprints.messages import messages_bp
from app.extensions import db
from app.i18n import t
from app.models import (
    ACTIVE_STATUSES,
    AUTOMATION_TYPES,
    MESSAGE_STATUSES,
    OCCASION_TYPES,
    SEND_MODES,
    SKIP_REASONS,
    TEMPLATE_VARIABLES,
    Appointment,
    MessageLog,
    MessageTemplate,
    Patient,
    Setting,
    User,
)
from app.utils import whatsapp as wa
from app.utils.decorators import (admin_required, capability_required,
                                  module_required)
from app.utils.paging import paginate
from app.utils.resend import retryable
from app.utils.triage import TOPICS as TRIAGE_TOPICS
from app.utils.clock import local_today

MODULE = "messages"
ALLOWED_IMG = {"png", "jpg", "jpeg", "webp", "gif"}
WA_CONFIG_KEYS = [
    "crm_mode", "wa_provider", "wa_country_code",
    "wa_cloud_token", "wa_cloud_phone_id",
    "wa_wapilot_key", "wa_wapilot_instance", "wa_wapilot_endpoint",
    "wa_public_base_url", "wa_send_from", "wa_send_to", "wa_daily_cap",
    # How far ahead of an appointment its reminder goes out. It lives with the
    # window and the cap rather than on the template, because the template's
    # own delay columns mean "after the trigger" for every other type and a
    # column that means "before" for one row is a bug factory.
    "wa_reminder_hours",
    # How long without a visit before a family is worth a message. The clinic
    # decides; it has to stay under the archiving window.
    "recall_after_months",
    "wa_meta_verify_token", "wa_meta_app_secret",
    "wa_approved_templates", "wa_type_templates",
    # §13 — the number on the phone app too: Meta's ids, none of them secret.
    "wa_meta_app_id", "wa_signup_config_id", "wa_waba_id",
]
WA_TOGGLE_KEYS = ["wa_inbound_enabled"]


def _crm_img_dir():
    return upload_dir("crm")


def _save_crm_image(file):
    """Store an uploaded template image, returning its static-relative path."""
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_IMG:
        flash(t("crm.bad_image"), "warning")
        return None
    name = f"{uuid.uuid4().hex}.{ext}"
    os.makedirs(_crm_img_dir(), exist_ok=True)
    file.save(os.path.join(_crm_img_dir(), secure_filename(name)))
    return f"static/uploads/crm/{name}"


def _remove_crm_image(rel_path):
    if not rel_path or not rel_path.startswith("static/uploads/crm/"):
        return
    from app.data_home import stored_path

    path = stored_path(rel_path)
    if path and os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _day_appointments(doctor_id, on_date):
    """A doctor's active bookings for a day, ordered by time (queue order)."""
    return (
        Appointment.query
        .filter(Appointment.doctor_id == doctor_id)
        .filter(Appointment.appt_date == on_date)
        .filter(Appointment.status.in_(ACTIVE_STATUSES))
        .order_by(Appointment.appt_time, Appointment.id)
        .all()
    )


def queue_position(appointment):
    """1-based position among the doctor's same-day active bookings."""
    day = _day_appointments(appointment.doctor_id, appointment.appt_date)
    for idx, appt in enumerate(day, start=1):
        if appt.id == appointment.id:
            return idx
    return len(day) + 1


def _appt_confirm_body(appt, lang, queue=None):
    """Render the patient appointment-confirmation message."""
    if queue is None:
        mode = Setting.get("queue_mode", "number")
        queue = queue_position(appt) if mode == "number" else appt.time_label
    return wa.render(wa.template_body("appointment_confirm"), {
        "patient": appt.patient.display_name(lang) if appt.patient else "",
        "clinic": Setting.get("clinic_name_ar") or Setting.get("clinic_name") or "",
        "date": appt.appt_date.strftime("%Y-%m-%d"),
        "time": appt.time_label,
        "doctor": appt.doctor.display_name(lang) if appt.doctor else "",
        "queue": queue,
    })


@messages_bp.route("/")
@module_required(MODULE)
def index():
    """Send dashboard: delivery stats, status filter, scheduled queue, log."""
    status = (request.args.get("status") or "").strip()

    q = MessageLog.query
    if status in MESSAGE_STATUSES:
        q = q.filter(MessageLog.status == status)
    pagination = paginate(q.order_by(MessageLog.created_at.desc()))

    counts = {s: 0 for s in MESSAGE_STATUSES}
    for st, n in (db.session.query(MessageLog.status, db.func.count())
                  .group_by(MessageLog.status).all()):
        counts[st] = n
    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    sent_today = (MessageLog.query
                  .filter(MessageLog.status == "sent",
                          MessageLog.sent_at >= today).count())
    due_now = (MessageLog.query
               .filter(MessageLog.status == "scheduled",
                       MessageLog.scheduled_at <= datetime.utcnow()).count())
    return render_template(
        "messages/index.html", pagination=pagination, logs=pagination.items,
        counts=counts, status=status, statuses=MESSAGE_STATUSES,
        sent_today=sent_today, due_now=due_now,
        by_type=_delivery_by_type(), failures=_recent_failures(),
        retryable=len(retryable()),
        skip_reasons=SKIP_REASONS,
        daily_cap=Setting.get("wa_daily_cap", "") or "0",
    )


# How far back the delivery board looks. Older than this is history, not a
# problem anyone is going to act on this morning.
BOARD_DAYS = 30


def _delivery_by_type(days=BOARD_DAYS):
    """Sent vs failed per notification type — the shape of the problem.

    A single "12 failed" tells you nothing worth acting on. "Every vaccine
    reminder failed and nothing else did" tells you exactly where to look.

    ``sent`` and ``arrived`` are counted apart on purpose. "Sent" only ever
    meant the provider accepted the message; ``delivered``/``read`` are the
    provider coming back to say it reached the handset. A board that adds them
    together tells a clinic every reminder landed while a dead number quietly
    swallows one a week — which is exactly what this program did before the
    delivery receipts were read.
    """
    from datetime import timedelta

    since = datetime.utcnow() - timedelta(days=days)
    rows = (db.session.query(MessageLog.template_type, MessageLog.status,
                             db.func.count())
            .filter(MessageLog.created_at >= since,
                    MessageLog.direction == "out")
            .group_by(MessageLog.template_type, MessageLog.status).all())
    board = {}
    for kind, status, count in rows:
        entry = board.setdefault(kind or "other",
                                 {"type": kind or "other", "total": 0,
                                  "sent": 0, "failed": 0, "link": 0,
                                  "scheduled": 0, "skipped": 0,
                                  "delivered": 0, "read": 0})
        entry["total"] += count
        if status in entry:
            entry[status] += count
    for entry in board.values():
        entry["arrived"] = entry["delivered"] + entry["read"]
        # Accepted by the provider, and never heard of again. On a clinic whose
        # provider sends receipts this is the number worth looking at: it is
        # the messages nobody can say arrived.
        entry["unconfirmed"] = entry["sent"]
        done = entry["sent"] + entry["arrived"] + entry["failed"]
        entry["fail_rate"] = round(entry["failed"] * 100.0 / done, 1) if done else 0
    return sorted(board.values(), key=lambda e: (-e["failed"], -e["total"]))


def _recent_failures(limit=20, days=BOARD_DAYS):
    """The ones that didn't go, with the reason — a list you can act on.

    Skipped counts as didn't go. A clinic reported the post-visit and
    post-vaccination messages "not being generated": they were being skipped —
    no number on the file, or the type switched off — and a skip that appears
    on no screen is the same thing as a bug to whoever is waiting for the
    message.
    """
    from datetime import timedelta

    since = datetime.utcnow() - timedelta(days=days)
    return (MessageLog.query
            .filter(MessageLog.status.in_(("failed", "skipped")),
                    MessageLog.created_at >= since)
            .order_by(MessageLog.created_at.desc()).limit(limit).all())


def _worklist_counts():
    """The day's list, counted. Never raises: it is one panel on a dashboard."""
    from app.utils import worklist

    try:
        return worklist.counts()
    except Exception:  # noqa: BLE001 - a count must not take the desk down
        return {"total": 0}


@messages_bp.route("/desk")
@module_required(MODULE)
def desk():
    """The customer-service desk: what is waiting, and who to send to today.

    This module used to open on ``occasions`` — the hub where the WhatsApp
    connection and the message templates are configured. So somebody whose job
    is answering people all day arrived, every morning, in a settings screen.
    Reported as: the customer-service tab is almost all settings.

    Nothing here is new work. Every block is a question that already had an
    answer somewhere in this blueprint; they were spread across five screens
    with no front door between them. The desk is the front door: it says what
    is waiting and hands over the one action for each thing.

    Deliberately read-only in itself. Every row links to the screen that owns
    the doing, because a summary that also edits is a second place for the
    same bug to live.
    """
    from app.utils import inbox as ibx

    today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

    # Who is waiting. The whole point of a desk is that this is the first
    # thing on it, and that it is sorted by who has waited longest rather than
    # by who wrote last — a queue read newest-first is not a queue.
    waiting = [c for c in ibx.conversations(only_open=True) if c["open"]]
    # Closing-soon first, then longest-waiting. Not longest-waiting alone:
    # ``inbox`` already works out how long the clinic may still answer for
    # free, and a thread with forty minutes left on that window is more urgent
    # than one that has waited two days with a day still in hand. After it
    # shuts, the reply costs money and can only go out as an approved
    # template — so the order here is the order of what is about to become
    # impossible, not of what has been slowest.
    waiting.sort(key=lambda c: (not c.get("closing"),
                                -(c.get("waiting_hours") or 0)))

    # Today's sending, in the three numbers somebody acts on.
    sent_today = (MessageLog.query
                  .filter(MessageLog.status == "sent",
                          MessageLog.sent_at >= today).count())
    failed_today = (MessageLog.query
                    .filter(MessageLog.status == "failed",
                            MessageLog.created_at >= today).count())
    due_now = (MessageLog.query
               .filter(MessageLog.status == "scheduled",
                       MessageLog.scheduled_at <= datetime.utcnow()).count())

    # Today's clinic, per doctor, so the desk can tell a caller what is left.
    doctors = (User.query.filter_by(role="doctor", is_active=True)
               .order_by(User.full_name).all())
    on_date = local_today()
    clinic_today = [{"doctor": d, "appointments": _day_appointments(d.id, on_date)}
                    for d in doctors]

    return render_template(
        "messages/desk.html",
        waiting=waiting,
        waiting_label=waiting_label,
        response=ibx.response_stats(),
        sent_today=sent_today, failed_today=failed_today, due_now=due_now,
        retryable=len(retryable()),
        failures=_recent_failures(limit=5),
        birthdays=_upcoming_birthdays(),
        worklist_counts=_worklist_counts(),
        clinic_today=clinic_today,
        on_date=on_date,
        can_setup=current_user.can("messages_setup"),
    )


@messages_bp.route("/today")
@module_required(MODULE)
def today_worklist():
    """One list of everybody the clinic has a reason to write to today.

    The reasons each had a screen of their own — birthdays, recall, vaccine
    reminders — which is three times somebody has to remember to look, and the
    one nobody opens is the one that stops happening.

    The assembling lives in ``utils.worklist`` rather than here, because the
    hard part is not joining three lists: it is that all three have to pass the
    same gate, and an opt-out lost in one of them is the one mistake on this
    screen that cannot be taken back.
    """
    from app.utils import worklist

    kind = (request.args.get("kind") or "").strip()
    rows = worklist.today_list()
    shown = rows if kind not in worklist.TEMPLATE_TYPES else [
        r for r in rows if r["kind"] == kind]
    counts = {k: sum(1 for r in rows if r["kind"] == k)
              for k in worklist.TEMPLATE_TYPES}
    counts["total"] = len(rows)
    return render_template("messages/today.html", rows=shown, counts=counts,
                           kind=kind, kinds=worklist.kinds())


@messages_bp.route("/recall")
@module_required(MODULE)
def recall():
    """The families who have stopped coming — as a list to read, not a sweep.

    This is the only message the clinic sends to people who are not currently
    talking to it, so nothing here is scheduled or automatic: somebody looks at
    the list and presses.
    """
    from app.utils import recall as rc
    from app.utils.archiving import inactive_years

    rows = rc.candidates()
    return render_template(
        "messages/recall.html", rows=rows, months=rc.after_months(),
        cutoff=rc.cutoff(), archive_years=inactive_years(),
        archive_conflict=rc.archive_conflict(),
        daily_cap=Setting.get("wa_daily_cap", "") or "0")


@messages_bp.route("/recall/send", methods=["POST"])
@module_required(MODULE)
def recall_send():
    """Send one family's recall, or everybody currently on the list."""
    from app.utils import recall as rc

    lang = getattr(g, "lang", "ar")
    patient_id = request.form.get("patient_id", type=int)
    if patient_id:
        patient = db.session.get(Patient, patient_id)
        last = next((d for p, d in rc.candidates() if p.id == patient_id), None)
        log = rc.send_to(patient, last, user_id=current_user.id, lang=lang)
        db.session.commit()
        flash(t("crm.recall_sent_one") if log is not None
              else t("crm.recall_none"), "success" if log else "info")
    else:
        result = rc.send_all(user_id=current_user.id, lang=lang)
        flash(t("crm.recall_sent_n", n=result["sent"]) if result["sent"]
              else t("crm.recall_none"),
              "success" if result["sent"] else "info")
    return redirect(url_for("messages.recall"))


@messages_bp.route("/resend-failed", methods=["POST"])
@module_required(MODULE)
def resend_failed():
    """Send the recent failures again — the ones still worth sending.

    The board has counted failures since it was built and offered nothing to
    do about them; the only remedy was to find each one and send it by hand,
    which nobody does twelve times.
    """
    from app.utils.resend import resend_all

    result = resend_all(user_id=current_user.id)
    if result["resent"]:
        flash(t("crm.resent_n", n=result["resent"]), "success")
    else:
        flash(t("crm.resend_none"), "info")
    return redirect(request.referrer or url_for("messages.index"))


@messages_bp.route("/service")
@module_required(MODULE)
def service_board():
    """Whether this clinic answers people, and how fast.

    The send screen counts messages by status, which says how the *provider*
    is doing. This says how the clinic is doing — which is the question
    somebody running one actually has.
    """
    from app.utils.service_stats import summary

    days = request.args.get("days", 30, type=int)
    days = days if days in (7, 30, 90) else 30
    return render_template("messages/service.html",
                           stats=summary(days=days), days=days)


@messages_bp.route("/outcomes")
@module_required(MODULE)
def outcomes():
    """Whether any of the sending brings anybody back.

    The other two boards look at what arrives: the send log counts what left
    the building by status, the service board counts how fast the clinic
    answers. Neither says whether the birthday, the recall and the overdue
    dose are worth the breath — which is the whole question about outbound,
    and the one that had no screen.

    Work, not setup: it reports on what the desk did and names no
    credentials, so it sits with the rest of the desk's screens rather than
    behind ``messages_setup``.
    """
    from app.utils.outcomes import delivery_health, reach_report

    days = request.args.get("days", 30, type=int)
    days = days if days in (7, 30, 90) else 30
    return render_template("messages/outcomes.html",
                           report=reach_report(days=days),
                           health=delivery_health(days=days), days=days)


@messages_bp.route("/inbox")
@module_required(MODULE)
def inbox():
    """WhatsApp conversations: one row per patient/phone with the last message.

    Defaults to the ones still waiting for an answer — a customer-service
    inbox that opens on "who is waiting" is the difference between a log and
    a work list."""
    from app.utils import inbox as ibx

    from app.utils import routing

    # Stragglers and escalations, at most once a minute (``routing.sweep``).
    if routing.sweep()["assigned"] or routing.config()["mode"] == "auto":
        db.session.commit()
    search = (request.args.get("q") or "").strip()
    view = request.args.get("view") or "open"
    mine = view == "mine"
    convs = ibx.conversations(search=search, only_open=(view == "open"),
                              assignee=current_user.id if mine else None)
    # The counters must not depend on the filter the user is looking through.
    every = ibx.conversations(search=search)
    mine_count = sum(1 for c in every
                     if c["record"] is not None
                     and c["record"].assigned_to == current_user.id)
    return render_template(
        "messages/inbox.html", conversations=convs, search=search, view=view,
        total=len(every), open_count=sum(1 for c in every if c["open"]),
        mine_count=mine_count, stats=ibx.response_stats(),
        staff=_desk_staff(), waiting_label=waiting_label,
        routing=routing.config(), me_away=routing.is_away(current_user),
        may_route=_may_route(current_user))


def waiting_label(hours):
    """How long they've been waiting, in words a person reads at a glance.

    "waiting" is a state; "waiting since Tuesday" is a problem — and only the
    second one gets anybody to open the thread."""
    hours = hours or 0
    if hours < 1:
        return t("inbox.wait_minutes", n=max(int(hours * 60), 1))
    if hours < 24:
        return t("inbox.wait_hours", n=int(hours))
    return t("inbox.wait_days", n=int(hours // 24))


def _desk_staff():
    """Who can be handed a conversation: whoever can reach this module."""
    rows = User.query.filter_by(is_active=True).order_by(User.full_name).all()
    return [u for u in rows if u.can_access(MODULE)]


@messages_bp.route("/inbox/<key>/assign", methods=["POST"])
@module_required(MODULE)
def inbox_assign(key):
    """Hand a conversation to someone by name.

    On a desk with three people, "someone will answer it" is exactly how a
    message goes unanswered for two days."""
    from app.utils.inbox import conversation_for

    record = conversation_for(key)
    user_id = request.form.get("assigned_to", type=int)
    user = db.session.get(User, user_id) if user_id else None
    record.assigned_to = user.id if user is not None else None
    record.assigned_at = datetime.utcnow() if user is not None else None
    # A person's hand-over replaces whatever the rules suggested or did.
    record.assigned_by = None
    record.suggested_to = None
    db.session.commit()
    flash(t("inbox.assigned", name=user.display_name(getattr(g, "lang", "ar")))
          if user is not None else t("inbox.unassigned"), "success")
    return redirect(url_for("messages.inbox_thread", key=key))


@messages_bp.route("/inbox/<key>/take", methods=["POST"])
@module_required(MODULE)
def inbox_take_suggestion(key):
    """Accept the person the clinic's rules suggested (CONNECTHUB_PLAN.md م٥)."""
    from app.utils.inbox import conversation_for

    record = conversation_for(key)
    if record.suggested_to:
        record.assigned_to, record.assigned_at = record.suggested_to, datetime.utcnow()
        record.assigned_by = "suggested"
        record.suggested_to = None
        db.session.commit()
        flash(t("routing.taken"), "success")
    return redirect(request.referrer or url_for("messages.inbox_thread", key=key))


@messages_bp.route("/inbox/away", methods=["POST"])
@module_required(MODULE)
def inbox_away():
    """«I'm not taking conversations now» — and back again."""
    from app.utils import routing

    away = routing.set_away(current_user, request.form.get("away") == "1")
    db.session.commit()
    flash(t("routing.away_on" if away else "routing.away_off"), "success")
    return redirect(request.referrer or url_for("messages.inbox"))


def _may_route(user):
    from app.utils import routing

    return user.is_admin or user.id in routing.config()["supervisors"]


@messages_bp.route("/inbox/routing", methods=["GET", "POST"])
@module_required(MODULE)
def inbox_routing():
    """Who answers which conversation — off, suggested or automatic, and every
    rule the clinic's to edit. See ``utils/routing``."""
    from app.utils import routing
    from app.utils.triage import TOPICS

    if not _may_route(current_user):
        abort(403)
    if request.method == "POST":
        routing.save_settings(request.form, current_user)
        routing.forget()
        db.session.commit()
        flash(t("routing.saved"), "success")
        return redirect(url_for("messages.inbox_routing"))
    staff = routing.desk_staff()
    cfg = routing.config()
    return render_template("messages/routing.html", cfg=cfg, staff=staff, topics=TOPICS,
                           channels=routing.channels(), modes=routing.MODES,
                           load=routing.open_load([u.id for u in staff]))


@messages_bp.route("/inbox/<key>/topic", methods=["POST"])
@module_required(MODULE)
def inbox_topic(key):
    """Say what a conversation is about — and whether it cannot wait.

    The program guesses from what the family wrote, and shows the guess as a
    guess. This is a person disagreeing, or confirming, in one click; from
    then on the guess stops being made for this thread.
    """
    from app.utils.inbox import conversation_for
    from app.utils.triage import TOPICS

    record = conversation_for(key)
    topic = (request.form.get("topic") or "").strip()
    record.topic = topic if topic in TOPICS else None
    db.session.commit()
    flash(t("triage.saved"), "success")
    return redirect(request.referrer or url_for("messages.inbox_thread", key=key))


@messages_bp.route("/inbox/<key>/note", methods=["POST"])
@module_required(MODULE)
def inbox_note(key):
    """A line for the next person who opens this thread.

    "اتصلت بيهم وما ردوش" belongs with the conversation, not in someone's
    head — and it must never be sent to the patient by accident, so it lives
    on the record and not in the message box."""
    from app.utils.inbox import conversation_for

    record = conversation_for(key)
    record.note = (request.form.get("note") or "").strip()[:255] or None
    db.session.commit()
    flash(t("inbox.note_saved"), "success")
    return redirect(url_for("messages.inbox_thread", key=key))


@messages_bp.route("/inbox/<key>/resolve", methods=["POST"])
@module_required(MODULE)
def inbox_resolve(key):
    """Declare a conversation answered — or put it back on the list.

    Stamped with the time rather than a flag, so the next message from the
    patient re-opens it without anyone remembering to."""
    from app.utils.inbox import conversation_for

    # Siblings shown as one conversation are answered as one.
    keys = [key]
    if key.startswith("p") and key[1:].isdigit():
        from app.utils.inbox import siblings_on_number
        child = db.session.get(Patient, int(key[1:]))
        phone, _ = _thread_phone(key)
        keys += [f"p{i}" for i in siblings_on_number(child, phone) if f"p{i}" != key]
    for one in keys:
        record = conversation_for(one)
        if request.form.get("reopen"):
            record.resolved_at = record.resolved_by = None
        else:
            record.resolved_at = datetime.utcnow()
            record.resolved_by = current_user.id
    flash(t("inbox.reopened") if request.form.get("reopen") else t("inbox.resolved"),
          "info" if request.form.get("reopen") else "success")
    db.session.commit()
    return redirect(url_for("messages.inbox_thread", key=key))


def _thread_query(key):
    from app.utils.inbox import thread_query

    return thread_query(key)


@messages_bp.route("/inbox/<key>")
@module_required(MODULE)
def inbox_thread(key):
    """One conversation as a chat: bubbles in/out + a reply box."""
    msgs = _thread_query(key).order_by(MessageLog.created_at).all()
    if not msgs:
        flash(t("inbox.empty_thread"), "warning")
        return redirect(url_for("messages.inbox"))
    # A mother writing about two children from one number is one
    # conversation: her brothers' and sisters' threads on that number are
    # shown here with each child named (``inbox.siblings_on_number``).
    from app.utils.inbox import family_query, siblings_on_number
    siblings = []
    first_patient = next((m.patient for m in msgs if m.patient), None)
    family_phone = next((m.to_phone for m in reversed(msgs) if m.to_phone), None)
    ids = siblings_on_number(first_patient, family_phone) if key.startswith("p") else []
    if ids:
        msgs = (family_query(first_patient.id, ids, family_phone)
                .order_by(MessageLog.created_at).all())
        siblings = Patient.query.filter(Patient.id.in_(ids)).order_by(Patient.id).all()
    # Opening the thread marks its inbound messages as read.
    changed = False
    for m in msgs:
        if m.direction == "in" and m.status != "read":
            m.status = "read"
            changed = True
    if changed:
        db.session.commit()
    patient = next((m.patient for m in msgs if m.patient), None)
    phone = next((m.to_phone for m in reversed(msgs) if m.to_phone), None)
    # How long the family waited for each answer, shown beside the bubbles —
    # the only way anyone notices a two-day reply.
    waits, pending = _reply_waits(msgs)
    from app.utils.service_desk import (ai_available, quick_replies,
                                        render_reply)
    lang = getattr(g, "lang", "ar")
    canned = [{"title": q.title, "body": render_reply(q.body, patient, lang)}
              for q in quick_replies()]
    from app.utils.inbox import (conversation_for, last_inbound_at,
                                 session_window)
    record = conversation_for(key, create=False)
    resolved = (record is not None
                and record.is_resolved_for(last_inbound_at(key)))
    db.session.commit()
    from app.utils.inbox import reply_channel
    channel = reply_channel(key)
    window = session_window(key, channel=channel)
    contact = next((m.contact for m in reversed(msgs) if m.contact), None)
    return render_template(
        "messages/thread.html", msgs=msgs, key=key, patient=patient,
        phone=phone, waits=waits, pending=pending,
        record=record, resolved=resolved, staff=_desk_staff(),
        window=window,
        # Approved templates are WhatsApp's; another channel has none.
        approved=(_approved_for(window) if channel == "whatsapp"
                  else {"available": False, "list": []}),
        channel=channel, contact=contact,
        social=_social_state(key, channel, msgs),
        opted_out=bool(patient is not None and patient.wa_opt_out),
        canned=canned, ai_ready=ai_available(),
        topics=TRIAGE_TOPICS,
        conv_lead=_lead_for(key),
        siblings=siblings,
        desk=_desk_actions(patient, siblings, msgs, lang),
        fill=(request.args.get("fill") or "")[:1000],
        # «مين صاحب الحساب ده؟» — every account that wrote in this thread.
        thread_contacts=_thread_contacts(msgs),
        relations=_who_relations(),
        **_booking_from_thread(key, patient, phone, msgs, lang))


def _thread_contacts(msgs):
    """The Messenger / Instagram / Telegram accounts that wrote in this
    thread, each once, with their channel — for «مين صاحب الحساب ده؟»."""
    from app.utils import who_wrote

    seen, out = set(), []
    for m in msgs:
        c = m.contact
        if c is None or c.id in seen:
            continue
        seen.add(c.id)
        label, icon = who_wrote.channel_label(who_wrote.contact_channel(c))
        out.append({"contact": c, "label": label, "icon": icon,
                    "relation": (c.parent.relation if c.parent is not None
                                 else (c.relation or ""))})
    return out


def _who_relations():
    from app.utils.who_wrote import RELATIONS

    return [(r, t(f"relations.{r}")) for r in RELATIONS]


def _family_asked(msgs):
    """The family's words since the desk last wrote — what they are asking
    now, not the whole history."""
    asked = []
    for m in reversed(msgs):
        if m.direction != "in":
            if asked:
                break
            continue
        if m.body:
            asked.append(m.body.strip())
    return "\n".join(reversed(asked))


def _desk_actions(patient, siblings, msgs, lang):
    """What the person on this conversation can do about what the family
    asked — with their own permissions (``utils/desk_actions``)."""
    from app.utils import desk_actions

    children = list(siblings) or ([patient] if patient is not None else [])
    if not children:
        return None
    return desk_actions.panel(current_user, children, _family_asked(msgs),
                              lang)


@messages_bp.route("/inbox/<key>/cancel/<int:appt_id>", methods=["POST"])
@module_required(MODULE)
def inbox_cancel(key, appt_id):
    """The family asked on the conversation to cancel; the person on it
    confirms, here. Only a booking of a child on this conversation, and only
    for somebody who could cancel it on the board."""
    from flask import abort

    from app.models import ActivityLog, Appointment
    from app.utils import desk_actions
    from app.utils.decorators import client_ip

    if not desk_actions.may_book(current_user):
        abort(403)
    appt = db.get_or_404(Appointment, appt_id)
    msgs = _thread_query(key).order_by(MessageLog.created_at).all()
    patient = next((m.patient for m in msgs if m.patient), None)
    phone = next((m.to_phone for m in reversed(msgs) if m.to_phone), None)
    from app.utils.inbox import siblings_on_number

    ids = {p for p in (siblings_on_number(patient, phone) if patient else [])}
    if patient is not None:
        ids.add(patient.id)
    # A posted id is a number anybody types: only this family's booking.
    if appt.patient_id not in ids:
        abort(404)
    lang = getattr(g, "lang", "ar")
    reason = (request.form.get("reason") or "").strip() \
        or t("desk_act.reason_default")
    if not desk_actions.cancel(appt, current_user, reason=reason, lang=lang):
        db.session.rollback()
        flash(t("appointments.invalid_transition"), "warning")
        return redirect(url_for("messages.inbox_thread", key=key))
    ActivityLog.record("appointment.status", user_id=current_user.id,
                       entity="appointment", entity_id=appt.id,
                       detail=f"cancelled from conversation {key}",
                       ip_address=client_ip())
    db.session.commit()
    flash(t("desk_act.cancelled"), "success")
    # The reply is the person's to send: the sentence is put in the box.
    words = t("desk_act.d_cancelled", date=appt.appt_date.isoformat(),
              time=appt.time_label)
    return redirect(url_for("messages.inbox_thread", key=key, fill=words))


def _social_state(key, channel, msgs):
    """What a reply on this channel may be right now (``utils/social_outbound``)."""
    from app.utils.social_outbound import reply_state

    return reply_state(channel, msgs)


def _social_reply(key, channel, body):
    """Send a person's reply on Messenger, Instagram, Telegram or TikTok and
    say how it went. The rules are ``utils/social_outbound``'s."""
    from app.utils.social_outbound import reply

    log, refused = reply(key, channel, body, user_id=current_user.id)
    if refused:
        flash(t("social.refused_" + refused) if refused != "no_contact"
              else t("inbox.no_phone"), "danger")
        return redirect(url_for("messages.inbox_thread", key=key))
    db.session.commit()
    ok = log.status == "sent"
    flash(t("inbox.sent") if ok else t("social.failed", err=log.error or "—"),
          "success" if ok else "danger")
    return redirect(url_for("messages.inbox_thread", key=key))


def _lead_for(key):
    """The newest lead taken from this conversation, if any."""
    from app.models import Lead

    return (Lead.query.filter_by(conversation_key=key)
            .order_by(Lead.id.desc()).first())


def _booking_from_thread(key, patient, phone, msgs, lang):
    """What the thread needs to take a booking request from the chat — only
    for somebody who can take one — and where its requests stand."""
    if not current_user.can_access("appointments"):
        return {"can_request": False}
    from app.models.appointment import APPOINTMENT_TYPES
    from app.utils import booking_requests as br
    from app.utils.appointments import list_doctors
    from app.utils.clock import local_today
    from app.utils.triage import URGENT_WORDS

    taken = br.for_conversation(key, patient.id if patient else None, phone)
    return {
        "can_request": True,
        "conv_requests": [
            (r, br.steps(r, r.doctor_id is not None
                         and br.policy_for(r.doctor) == "both"),
             br.is_urgent(r)) for r in taken],
        "request_doctors": list_doctors(),
        "request_types": APPOINTMENT_TYPES,
        # The family's words since the desk last wrote — the same reading
        # the actions card takes (``_family_asked``). Edited before saving.
        "request_message": _family_asked(msgs)[:1000],
        "request_today": local_today(),
        "request_tomorrow": local_today().fromordinal(
            local_today().toordinal() + 1),
        "urgent_list": list(URGENT_WORDS),
    }


def _approved_for(window):
    """``{available, list}`` — the approved templates to offer, if any.

    Only when the free window has actually shut. While it is open, free text is
    what the family should get: a template is stiffer, costs money, and
    offering both invites sending the wrong one.

    ``available`` and an empty list are different situations and the screen
    says so — the clinic is on the Cloud API and has registered nothing, which
    is a settings link, not a shrug.
    """
    from app.utils import wa_templates

    if window is None or window.get("open") or not wa_templates.available():
        return {"available": False, "list": []}
    return {"available": True, "list": wa_templates.approved()}


def _reply_waits(msgs):
    """``({inbound_id: "answered in …"}, unanswered)`` for one conversation."""
    waits = {}
    pending = False
    for i, m in enumerate(msgs):
        if m.direction != "in":
            continue
        reply = next((r for r in msgs[i + 1:] if r.direction == "out"), None)
        if reply is None:
            pending = True
            continue
        gap = (reply.created_at - m.created_at).total_seconds() / 60.0
        waits[m.id] = wait_label(max(gap, 0))
    return waits, pending


def wait_label(minutes):
    """A waiting time a human reads at a glance: minutes, hours, then days."""
    if minutes is None:
        return ""
    minutes = int(minutes)
    if minutes < 60:
        return t("inbox.in_minutes", n=minutes)
    if minutes < 60 * 24:
        return t("inbox.in_hours", n=round(minutes / 60.0, 1))
    return t("inbox.in_days", n=round(minutes / 1440.0, 1))


@messages_bp.route("/inbox/<key>/ai-suggest", methods=["POST"])
@module_required(MODULE)
def inbox_ai_suggest(key):
    """Draft a reply with the clinic's configured AI — into the box, not out.

    The suggestion lands in the reply field for a human to read, change and
    send. A clinic answering a worried parent is not a place for a machine
    with a send button."""
    from app.utils.service_desk import draft_reply

    msgs = _thread_query(key).order_by(MessageLog.created_at).all()
    patient = next((m.patient for m in msgs if m.patient), None)
    result = draft_reply(msgs, patient, getattr(g, "lang", "ar"),
                         user=current_user)
    if not result.get("ok"):
        # This screen's own wording where the inbox has one — "there is
        # nothing here to answer" is about a thread, not about a provider —
        # and the assistant's sentence for everything else, so a clinic out of
        # credit is told that rather than "the assistant failed".
        from app.utils.ai import error_sentence

        reason = result.get("error") or "failed"
        known = {"not_configured", "nothing_to_answer", "disabled", "empty"}
        return {"ok": False,
                "error": t("inbox.ai_" + reason) if reason in known
                else error_sentence(reason),
                "detail": str(reason)[:200]}, 200
    return {"ok": True, "text": result["text"],
            # The message asked the model to change its behaviour. The draft is
            # still shown — the person about to press send is the control that
            # actually holds — but they are told what they're looking at.
            "warn": (t("inbox.ai_suspicious") if result.get("suspicious")
                     else "")}


@messages_bp.route("/quick-replies", methods=["GET", "POST"])
@module_required(MODULE)
def quick_replies():
    """The canned answers, edited from inside the program."""
    from app.models import QuickReply
    from app.utils.service_desk import (DEFAULT_AWAY_BODY, hours_config,
                                        seed_quick_replies)

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        body = (request.form.get("body") or "").strip()
        if not title or not body:
            flash(t("common.required"), "warning")
            return redirect(url_for("messages.quick_replies"))
        db.session.add(QuickReply(
            title=title, body=body, is_active=True,
            sort_order=request.form.get("sort_order", type=int) or 100))
        db.session.commit()
        flash(t("quick.added"), "success")
        return redirect(url_for("messages.quick_replies"))

    if seed_quick_replies():
        db.session.commit()
    return render_template(
        "messages/quick_replies.html",
        replies=QuickReply.query.order_by(QuickReply.sort_order,
                                          QuickReply.id).all(),
        hours=hours_config(), default_away=DEFAULT_AWAY_BODY,
        weekdays=list(range(7)))


@messages_bp.route("/quick-replies/<int:reply_id>/edit", methods=["POST"])
@module_required(MODULE)
def quick_reply_edit(reply_id):
    from app.models import QuickReply

    row = db.get_or_404(QuickReply, reply_id)
    row.title = (request.form.get("title") or row.title).strip()
    row.body = (request.form.get("body") or row.body).strip()
    row.sort_order = request.form.get("sort_order", type=int) or row.sort_order
    row.is_active = bool(request.form.get("is_active"))
    db.session.commit()
    flash(t("quick.updated"), "success")
    return redirect(url_for("messages.quick_replies"))


@messages_bp.route("/quick-replies/<int:reply_id>/delete", methods=["POST"])
@module_required(MODULE)
def quick_reply_delete(reply_id):
    from app.models import QuickReply

    db.session.delete(db.get_or_404(QuickReply, reply_id))
    db.session.commit()
    flash(t("quick.deleted"), "info")
    return redirect(url_for("messages.quick_replies"))


@messages_bp.route("/away-hours", methods=["POST"])
@module_required(MODULE)
@capability_required("messages_setup")
def away_hours():
    """When the clinic answers, and what it says when it doesn't."""
    from app.utils.service_desk import (DEFAULT_OPEN_FROM, DEFAULT_OPEN_TO,
                                        DEFAULT_AWAY_BODY)

    days = [d for d in request.form.getlist("open_days") if d.isdigit()]
    Setting.set("wa_away_enabled", "1" if request.form.get("wa_away_enabled") else "0")
    Setting.set("wa_open_days", ",".join(days))
    Setting.set("wa_open_from",
                (request.form.get("open_from") or "").strip() or DEFAULT_OPEN_FROM)
    Setting.set("wa_open_to",
                (request.form.get("open_to") or "").strip() or DEFAULT_OPEN_TO)
    # A day with its own hours: both times filled, else the ordinary hours.
    import json

    from app.utils.service_desk import PER_DAY_KEY, parse_per_day
    own = {}
    for d in range(7):
        frm = (request.form.get(f"day_from_{d}") or "").strip()
        to = (request.form.get(f"day_to_{d}") or "").strip()
        if frm and to and str(d) in days:
            own[str(d)] = [frm, to]
    Setting.set(PER_DAY_KEY, json.dumps({str(k): list(v) for k, v in
                                         parse_per_day(json.dumps(own)).items()}))
    Setting.set("wa_away_body",
                (request.form.get("away_body") or "").strip() or DEFAULT_AWAY_BODY)
    db.session.commit()
    flash(t("settings.saved"), "success")
    return redirect(url_for("messages.quick_replies"))


@messages_bp.route("/inbox/<key>/link", methods=["POST"])
@module_required(MODULE)
def inbox_link(key):
    """Say who an unknown number belongs to.

    A number the system couldn't match is a person reception usually knows on
    sight — a grandmother, a driver, a second line. Naming them once moves the
    whole conversation onto the patient's file and keeps every later message
    there too."""
    from app.utils.inbox import link_phone_to_patient

    patient = db.session.get(Patient, request.form.get("patient_id", type=int))
    if patient is None:
        flash(t("inbox.link_pick"), "warning")
        return redirect(url_for("messages.inbox_thread", key=key))
    if key.startswith("c") and key[1:].isdigit():
        from app.models import Contact
        from app.utils import who_wrote
        from app.utils.inbox import link_contact_to_patient
        moved = link_contact_to_patient(int(key[1:]), patient, current_user)
        # «ده أكونت الأم» — said with the link, when it was.
        contact = db.session.get(Contact, int(key[1:]))
        if moved and contact is not None and request.form.get("relation"):
            who_wrote.set_relation(contact, request.form.get("relation"), patient)
    else:
        moved = link_phone_to_patient(key, patient)
    if not moved:
        flash(t("inbox.link_none"), "warning")
        return redirect(url_for("messages.inbox_thread", key=key))
    db.session.commit()
    flash(t("inbox.linked", name=patient.display_name(getattr(g, "lang", "ar")),
            n=moved), "success")
    return redirect(url_for("messages.inbox_thread", key=f"p{patient.id}"))


@messages_bp.route("/inbox/<key>/who", methods=["POST"])
@module_required(MODULE)
def inbox_who(key):
    """«مين صاحب الحساب ده؟» — the mother's, the uncle's… Ties the account
    to that parent on the file when there is one, so the notice says
    «الأم · سارة» and the child's file lists it beside her."""
    from app.models import ActivityLog, Contact
    from app.utils import who_wrote

    contact = db.session.get(Contact, request.form.get("contact_id", type=int) or 0)
    if contact is None:
        abort(404)
    who_wrote.set_relation(contact, (request.form.get("relation") or "").strip())
    ActivityLog.record("inbox.who", user_id=current_user.id, entity="crm_contact",
                       entity_id=contact.id, detail=contact.relation or "-")
    db.session.commit()
    flash(t("who.saved"), "success")
    return redirect(url_for("messages.inbox_thread", key=key) + "#who")


@messages_bp.route("/inbox/<key>/send", methods=["POST"])
@module_required(MODULE)
def inbox_send(key):
    """Reply inside a conversation via the active provider."""
    body = (request.form.get("body") or "").strip()
    if not body:
        return redirect(url_for("messages.inbox_thread", key=key))
    from app.utils.inbox import reply_channel
    from app.utils.social import SOCIAL_CHANNELS
    channel = reply_channel(key)
    if channel in SOCIAL_CHANNELS:
        return _social_reply(key, channel, body)
    phone, patient_id = _thread_phone(key)
    if not phone:
        flash(t("inbox.no_phone"), "danger")
        return redirect(url_for("messages.inbox_thread", key=key))
    log = wa.send(body, phone, patient_id=patient_id, user_id=current_user.id)
    db.session.commit()
    if log.link:  # web provider: open the wa.me link for the user to hit send
        return redirect(log.link)
    flash(t("inbox.sent"), "success")
    return redirect(url_for("messages.inbox_thread", key=key))


_FILE_MIME = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg",
              "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}


@messages_bp.route("/inbox/<key>/send-file", methods=["POST"])
@module_required(MODULE)
def inbox_send_file(key):
    """Reply with a picture or a PDF (SERVICE_DESK_PLAN «بعد كده»): the
    result, the prescription, the clinic's map. On WhatsApp — the channel
    the program can attach a file on. Sent by the program on the Cloud API;
    on click-to-send the chat opens and the person attaches the file they
    just chose. On a child's conversation it is also kept on the file."""
    import os

    from app.models import PatientAttachment
    from app.utils.inbox import reply_channel
    from app.utils.uploads import docs_dir, save_document

    back = url_for("messages.inbox_thread", key=key)
    channel = reply_channel(key)
    if channel != "whatsapp":
        flash(t("inbox.file_whatsapp_only"), "warning")
        return redirect(back)
    phone, patient_id = _thread_phone(key)
    if not phone:
        flash(t("inbox.no_phone"), "danger")
        return redirect(back)
    upload = request.files.get("file")
    stored = save_document(upload)
    if not stored:
        flash(t("visits.att_bad_type"), "warning")
        return redirect(back)
    with open(os.path.join(docs_dir(), stored), "rb") as fh:
        data = fh.read()
    name = upload.filename or stored
    caption = (request.form.get("caption") or "").strip()[:1000]
    log = wa.send_document(caption or f"📎 {name}", phone, data, name,
                           mime=_FILE_MIME.get(stored.rsplit(".", 1)[-1], "application/octet-stream"),
                           patient_id=patient_id, user_id=current_user.id)
    if patient_id:
        db.session.add(PatientAttachment(
            patient_id=patient_id, filename=stored, original_name=name,
            kind="other", label=t("inbox.file_sent_label")[:160],
            uploaded_by=current_user.id))
    else:
        from app.utils.uploads import remove_document
        remove_document(stored)
    db.session.commit()
    if log.status == "link" or (log.status == "failed" and log.link):
        flash(t("inbox.file_attach_by_hand", name=name), "warning")
        return redirect(log.link)
    if log.status == "sent":
        flash(t("inbox.sent"), "success")
    else:
        flash(t("social.failed", err=log.error or "—"), "danger")
    return redirect(back)


def _thread_phone(key):
    """The number this conversation reaches, and the patient it belongs to."""
    last = _thread_query(key).order_by(MessageLog.created_at.desc()).first()
    if last is not None:
        return (last.to_phone or (last.patient.contact_phone if last.patient
                                  else None)), last.patient_id
    # A conversation the clinic is starting: no messages yet, so the number
    # comes from the patient's own file.
    if key.startswith("p") and key[1:].isdigit():
        patient = db.session.get(Patient, int(key[1:]))
        if patient is not None:
            return patient.contact_phone, patient.id
    return None, None


@messages_bp.route("/inbox/<key>/template-send", methods=["POST"])
@module_required(MODULE)
def inbox_template_send(key):
    """Reply with a Meta-approved template once the free window has shut.

    After 24 hours WhatsApp refuses free text. Before this, an old conversation
    was a dead end — the result is ready, the mother wrote two days ago, and
    the program had nothing to offer but a warning.
    """
    from app.utils import wa_templates
    from app.utils.inbox import reply_channel

    if reply_channel(key) != "whatsapp":
        flash(t("inbox.tpl_unknown"), "warning")
        return redirect(url_for("messages.inbox_thread", key=key))
    tpl = wa_templates.find((request.form.get("name") or "").strip().lower())
    if tpl is None:
        flash(t("inbox.tpl_unknown"), "warning")
        return redirect(url_for("messages.inbox_thread", key=key))
    values = [(request.form.get(f"p{i}") or "").strip()
              for i in range(1, tpl["params"] + 1)]
    # Meta rejects a template with a blank parameter, and a family reading
    # "نتيجة  جاهزة" would be worse than the rejection. Catch it here, where
    # there is still a form to fix it in.
    if any(not v for v in values):
        flash(t("inbox.tpl_missing_param"), "warning")
        return redirect(url_for("messages.inbox_thread", key=key))

    phone, patient_id = _thread_phone(key)
    if not phone:
        flash(t("inbox.no_phone"), "danger")
        return redirect(url_for("messages.inbox_thread", key=key))
    log = wa.send_approved(tpl, values, phone, patient_id=patient_id,
                           user_id=current_user.id)
    db.session.commit()
    if log.status == "sent":
        flash(t("inbox.tpl_sent"), "success")
    else:
        flash(t("inbox.tpl_failed").replace("{err}", log.error or "—"), "danger")
    return redirect(url_for("messages.inbox_thread", key=key))


@messages_bp.route("/inbox/start/<int:patient_id>")
@module_required(MODULE)
def inbox_start(patient_id):
    """Open a conversation with a patient who hasn't written to us.

    The inbox could only ever show threads the patient started, so reaching a
    family first meant leaving the program. This opens their thread — empty if
    they've never written — with the reply box ready."""
    patient = db.get_or_404(Patient, patient_id)
    key = f"p{patient.id}"
    if _thread_query(key).first() is not None:
        return redirect(url_for("messages.inbox_thread", key=key))
    if not patient.contact_phone:
        flash(t("inbox.no_phone"), "danger")
        return redirect(url_for("patients.view", patient_id=patient.id))
    from app.utils.inbox import conversation_for, session_window
    conversation_for(key)
    db.session.commit()
    window = session_window(key)
    return render_template(
        "messages/thread.html", msgs=[], key=key, patient=patient,
        phone=patient.contact_phone, waits={}, pending=False,
        record=None, resolved=False, staff=_desk_staff(),
        # They have never written, so there is no open reply window — say so
        # before someone types a paragraph that can't be delivered.
        window=window, opted_out=bool(patient.wa_opt_out),
        approved=_approved_for(window),
        canned=[{"title": q.title,
                 "body": _render_canned(q.body, patient)} for q in _canned()],
        ai_ready=False)


def _canned():
    from app.utils.service_desk import quick_replies

    return quick_replies()


def _render_canned(body, patient):
    from app.utils.service_desk import render_reply

    return render_reply(body, patient, getattr(g, "lang", "ar"))


@messages_bp.route("/satisfaction")
@module_required(MODULE)
def satisfaction():
    """The customer-service board: ratings for a period against the one
    before, per unit and per doctor, why families left against advice — and,
    for whoever handles them, the complaints book. See ``utils/cs_board``."""
    from app.utils import cost_centres, cs_board

    start, end = cs_board.period(request.args.get("from"), request.args.get("to"))
    centre_id = request.args.get("centre", type=int)
    from app.utils import service_types
    service = (request.args.get("service") or "").strip() or None
    if service and not service_types.valid_key(service):
        service = None
    cs_board.only_service(service)
    tab = request.args.get("tab") or "all"
    from app.utils.facility import module_enabled

    can_complaints = (current_user.can("complaints_manage")
                      and module_enabled("complaints"))
    if tab not in ("all", "units", "complaints") or (
            tab == "complaints" and not can_complaints):
        tab = "all"
    first, last = cs_board.dates(start, end)
    ctx = {"start": first, "last": last,
           "prev": list(cs_board.dates(*cs_board.previous(start, end))),
           "centre_id": centre_id, "tab": tab, "can_complaints": can_complaints,
           "service": service, "service_kinds": service_types.active_types(),
           "service_label": lambda k: service_types.label(k, getattr(g, "lang", "ar")),
           "centres": cost_centres.listing(), "colour": cs_board.colour,
           "min_colour": cs_board.MIN_TO_COLOUR,
           "min_doctor": cs_board.MIN_FOR_DOCTOR}
    if tab == "all":
        from app.utils import leave_reasons
        ctx.update(o=cs_board.overview(start, end, centre_id),
                   trend=cs_board.trend(start, end, centre_id),
                   concerns=cs_board.concerns(start, end, centre_id)[:10],
                   left=cs_board.leave_reasons(start, end, centre_id),
                   leave_label=leave_reasons.label,
                   comments=cs_board.comments(start, end, centre_id),
                   own=cs_board.own_questions(start, end, centre_id,
                                              getattr(g, "lang", "ar")))
    elif tab == "units":
        ctx.update(units=cs_board.by_centre(start, end),
                   services=cs_board.by_service(start, end, centre_id,
                                                getattr(g, "lang", "ar")),
                   doctors=cs_board.by_doctor(start, end, centre_id))
    else:
        ctx.update(c=cs_board.complaints(start, end, centre_id))
    if can_complaints:
        from app.utils.complaint_cases import open_counts
        ctx["open_complaints"] = open_counts()["attention"]
    return render_template("messages/cs_board.html", **ctx)


@messages_bp.route("/satisfaction/answers")
@module_required(MODULE)
def satisfaction_answers():
    """The families behind a number on the board — paged, and as CSV."""
    from app.utils import cs_board, rating_bell

    # Opened: the bell's «تقييم جديد» starts again from now for this person.
    try:
        rating_bell.mark_seen(current_user)
    except Exception:  # noqa: BLE001 — the answers open whatever the bell says
        db.session.rollback()

    start, end = cs_board.period(request.args.get("from"), request.args.get("to"))
    side = request.args.get("side")
    q = cs_board.responses(start, end,
                           centre_id=request.args.get("centre", type=int),
                           side=side, low=bool(request.args.get("low")),
                           concern=(request.args.get("concern") or "").strip() or None,
                           doctor_id=request.args.get("doctor", type=int),
                           service=(request.args.get("service") or "").strip() or None)
    lang = getattr(g, "lang", "ar")
    if request.args.get("format") == "csv":
        import csv
        import io
        from flask import Response

        buf = io.StringIO()
        out = csv.writer(buf)
        out.writerow([t("board_cs.col_date"), t("board_cs.col_patient"),
                      t("board_cs.col_unit"), t("board_cs.col_doctor"),
                      t("board_cs.medical"), t("board_cs.service"),
                      t("board_cs.finance"), "NPS", t("board_cs.col_concerns"),
                      t("board_cs.col_comment")])
        for fb in q.limit(20000).all():
            out.writerow([
                fb.submitted_at.strftime("%Y-%m-%d") if fb.submitted_at else "",
                fb.patient.display_name(lang) if fb.patient else "",
                fb.cost_centre.display_name(lang) if fb.cost_centre else t("board_cs.outpatient"),
                fb.doctor.display_name(lang) if fb.doctor else "",
                fb.doctor_rating or "", fb.service_rating or "",
                fb.finance_rating or "", "" if fb.nps is None else fb.nps,
                fb.concerns or "", (fb.comment or "").replace("\n", " ")])
        return Response("\ufeff" + buf.getvalue(),
                        mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition":
                                 "attachment; filename=ratings.csv"})
    return render_template("messages/cs_answers.html", page=paginate(q),
                           start=cs_board.dates(start, end)[0],
                           last=cs_board.dates(start, end)[1])


@messages_bp.route("/survey", methods=["GET", "POST"])
@admin_required
def survey_builder():
    """Customise the public satisfaction survey: reword or hide each built-in
    question and edit the intro / thank-you text, per language. Stored in
    Settings; the data columns stay fixed so analytics are unaffected."""
    from app.utils.feedback import SURVEY_QUESTIONS

    langs = ("ar", "en")
    if request.method == "POST":
        for q in SURVEY_QUESTIONS:
            Setting.set(f"survey_show_{q}", "1" if request.form.get(f"show_{q}") else "0")
            for lang in langs:
                Setting.set(f"survey_q_{q}_{lang}",
                            (request.form.get(f"q_{q}_{lang}") or "").strip())
        for base in ("survey_intro", "survey_thanks"):
            for lang in langs:
                Setting.set(f"{base}_{lang}",
                            (request.form.get(f"{base}_{lang}") or "").strip())
        # Delivery: built-in page link / external form (Google Form) / inline
        # questions answered by replying on WhatsApp.
        mode = (request.form.get("survey_mode") or "link").strip()
        Setting.set("survey_mode",
                    mode if mode in ("link", "external", "inline", "outside", "website", "parents")
                    else "link")
        if mode == "parents":
            # أ-٦: its answers are collected from now on, even after a change of mind.
            from app.utils.survey_outside import PARENTS_USED
            Setting.set(PARENTS_USED, "1")
        Setting.set("survey_external_url",
                    (request.form.get("survey_external_url") or "").strip())
        # The quick survey with buttons (``utils/quick_survey``).
        from app.utils import quick_survey
        Setting.set(quick_survey.SETTING, "on" if request.form.get("survey_quick") else "off")
        long_pick = (request.form.get("survey_quick_long") or "first").strip()
        Setting.set(quick_survey.LONG, long_pick if long_pick in quick_survey.LONG_CHOICES else "first")
        # Where a delighted family is invited to say so publicly — offered on
        # the thank-you screen only to those who scored us 9 or 10.
        review = (request.form.get("survey_review_url") or "").strip()[:500]
        Setting.set("survey_review_url",
                    review if review.startswith(("https://", "http://")) else "")
        # «شكل الصفحة»: a template, a way of moving, corners, a colour.
        from app.utils.survey_outside import LOOKS, look
        chosen = look({k: request.form.get(f"look_{k}") or "" for k in LOOKS}
                      | {"colour": request.form.get("look_colour") or ""})
        for name in LOOKS:
            Setting.set(f"survey_{name}", chosen[name])
        colour = (request.form.get("look_colour") or "").strip()
        Setting.set("survey_colour", colour if re.match(r"^#[0-9a-fA-F]{6}$", colour) else "")
        db.session.commit()
        _survey_changed()
        flash(t("survey.saved"), "success")
        return redirect(url_for("messages.survey_builder"))

    from app.utils import site_outside, survey_outside
    from app.utils.facility import module_enabled
    from app.utils.feedback import link_reach, survey_config
    return render_template(
        "messages/survey_builder.html",
        reach=link_reach(),
        site={"on": module_enabled("website"),
              "configured": survey_outside.configured(survey_outside.WEBSITE),
              "env": site_outside.configured(),
              "url": (survey_outside.base_url(survey_outside.WEBSITE) or "") + "/rate/"},
        parents={"configured": survey_outside.configured(survey_outside.PARENTS),
                 "url": (survey_outside.base_url(survey_outside.PARENTS) or "") + "/rate/"},
        outside={"configured": survey_outside.configured(survey_outside.VERCEL),
                 "url": survey_outside.base_url(survey_outside.VERCEL),
                 "last": Setting.get("survey_outside_last") or "",
                 "error": Setting.get("survey_outside_error") or ""},
        cfg={lang: survey_config(lang) for lang in langs},
        looks=survey_outside.LOOKS, look=survey_outside.look(),
        clinic_colour=(Setting.get("clinic_accent") or "").strip(),
        quick=_quick_survey_ctx(),
        questions=SURVEY_QUESTIONS,
        values={s.key: s.value for s in Setting.query.filter(
            Setting.key.like("survey_%")).all()})


def _quick_survey_ctx():
    """Where the quick survey stands, for its card on the builder."""
    from app.utils import quick_survey
    from app.utils import wa_meta_templates as wmt
    from app.utils import whatsapp as wa
    entry = wmt.rows_state().get(quick_survey.KIND) or {}
    return {"on": (Setting.get(quick_survey.SETTING, "off") or "off") == "on",
            "long": quick_survey.long_choice(), "active": quick_survey.active(),
            "cloud": wa.resolve_provider(wa.get_config(), "feedback") == "cloud_api",
            "status": entry.get("status") or ""}


@messages_bp.route("/survey/look-preview")
@admin_required
def survey_look_preview():
    """«معاينة» of «شكل صفحة التقييم» — the outside family's page, as it will look, with the look chosen on
    the builder before it is saved (``?theme=…&motion=…``). Nothing is sent."""
    from app.utils import survey_outside

    lang = request.args.get("lang") if request.args.get("lang") in ("ar", "en") else "ar"
    overrides = {k: request.args.get(k) or "" for k in survey_outside.LOOKS}
    if "colour" in request.args:
        overrides["colour"] = request.args.get("colour") or ""
    try:
        html = survey_outside.preview_page(lang, overrides)
    except (OSError, RuntimeError):
        abort(404)
    return Response(html, mimetype="text/html",
                    headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


# --------------------------------------------------- the survey's own questions
def _survey_changed():
    """After any change to the questions or the survey's words: the surveys
    already out go up again with them (``survey_outside.refresh``). Never an
    error on the screen — a page that cannot be reached gets them on the next
    sync."""
    from app.utils import survey_outside
    try:
        survey_outside.refresh(getattr(g, "lang", "ar"))
    except Exception:  # noqa: BLE001
        db.session.rollback()


def _labels_for(row, lang):
    """The answer groups of a question, in words, for the jump editor."""
    if row.kind == "single":
        return [(f"o{i}", o) for i, o in enumerate(row.options(lang))]
    return [(b, t(f"survey.bucket_{row.kind}_{b}")) for b in row.buckets()]


@messages_bp.route("/survey/sync", methods=["POST"])
@admin_required
def survey_sync():
    """Send waiting surveys out and collect the answers, now."""
    from app.utils import survey_outside

    if not survey_outside.ready_places():
        flash(t("survey_out.not_configured"), "warning")
        return redirect(url_for("messages.survey_builder"))
    res = survey_outside.sync(getattr(g, "lang", "ar"))
    if res["error"]:
        flash(t("survey_out.sync_failed"), "danger")
    else:
        flash(t("survey_out.synced", pushed=res["pushed"],
                answered=res["answered"]), "success")
    return redirect(url_for("messages.survey_builder"))


@messages_bp.route("/survey/questions")
@admin_required
def survey_questions():
    """The questions in order, the clinic's own among the built-in ones, and
    where each answer leads. See ``utils/survey_flow``."""
    from app.utils import cost_centres, service_types, survey_flow, survey_services
    from app.models.survey_question import KINDS

    lang = getattr(g, "lang", "ar")
    all_rows = survey_flow.rows(active_only=False)
    db.session.commit()
    from app.utils.feedback import survey_config
    cfg = survey_config(lang)["questions"]
    return render_template(
        "messages/survey_questions.html", rows=all_rows, kinds=KINDS,
        labels={r.key: (cfg[r.key]["label"] if r.builtin and r.key in cfg
                        else r.text(lang)) for r in all_rows},
        groups={r.key: _labels_for(r, lang) for r in all_rows},
        problems=survey_flow.problems(lang),
        happy=survey_flow.plain_path_length(lang),
        centres=cost_centres.listing(),
        service_kinds=service_types.active_types(),
        service_label=lambda k: service_types.label(k, lang),
        presets=survey_services.presets_left(lang))


@messages_bp.route("/survey/questions/preset", methods=["POST"])
@admin_required
def survey_question_preset():
    """One of the ready-made questions (WEBSITE_PLAN م-٢٢), added with its
    services already chosen; edited afterwards like any of the clinic's own."""
    from app.utils import survey_services

    row = survey_services.add_preset((request.form.get("preset") or "").strip())
    if row is None:
        flash(t("survey.preset_none"), "warning")
        return redirect(url_for("messages.survey_questions"))
    db.session.commit()
    _survey_changed()
    flash(t("survey.q_added"), "success")
    return redirect(url_for("messages.survey_questions", _anchor=f"q-{row.key}"))


def _jumps_from(form, row):
    """The jump rules a form sends, kept only where they point forward on
    this survey, or to the end."""
    import json
    from app.utils import survey_flow
    from app.models.survey_question import END

    order = [r.key for r in survey_flow.rows(active_only=False)]
    here = order.index(row.key) if row.key in order else -1
    later = set(order[here + 1:])
    out = {}
    for group in row.buckets():
        to = (form.get(f"jump_{group}") or "").strip()
        if to == END or to in later:
            out[group] = to
    return json.dumps(out) if out else None


def _question_from(form, row):
    from app.models.survey_question import KINDS

    if not row.builtin:
        kind = form.get("kind")
        row.kind = kind if kind in KINDS else row.kind
        row.text_ar = (form.get("text_ar") or "").strip()[:255] or None
        row.text_en = (form.get("text_en") or "").strip()[:255] or None
        row.options_ar = (form.get("options_ar") or "").strip()[:4000] or None
        row.options_en = (form.get("options_en") or "").strip()[:4000] or None
        row.branch_only = bool(form.get("branch_only"))
        keys = [k for k in form.getlist("centres") if k]
        row.centre_keys = ",".join(keys)[:255] or None
        from app.utils import service_types
        kinds = [k for k in form.getlist("services") if k and service_types.valid_key(k)]
        row.service_keys = ",".join(dict.fromkeys(kinds))[:255] or None


@messages_bp.route("/survey/questions/new", methods=["POST"])
@admin_required
def survey_question_new():
    from app.models.survey_question import SurveyQuestion
    from app.utils import survey_flow

    rows = survey_flow.rows(active_only=False)
    row = SurveyQuestion(key=survey_flow.next_key(), builtin=False,
                         sort_order=(max((r.sort_order for r in rows), default=0) + 10))
    _question_from(request.form, row)
    if not row.text_ar and not row.text_en:
        flash(t("survey.need_text"), "danger")
        return redirect(url_for("messages.survey_questions"))
    # A new question goes in just before the last one — the free-text "anything
    # else?" stays last unless the clinic moves it.
    last = rows[-1] if rows else None
    if last is not None:
        row.sort_order = last.sort_order
        last.sort_order += 10
    db.session.add(row)
    db.session.commit()
    _survey_changed()
    flash(t("survey.q_added"), "success")
    return redirect(url_for("messages.survey_questions", _anchor=f"q-{row.key}"))


@messages_bp.route("/survey/questions/<int:qid>", methods=["POST"])
@admin_required
def survey_question_save(qid):
    from app.models.survey_question import SurveyQuestion

    row = db.get_or_404(SurveyQuestion, qid)
    _question_from(request.form, row)
    if not row.builtin:
        row.is_active = bool(request.form.get("is_active"))
    row.jumps = _jumps_from(request.form, row)
    db.session.commit()
    _survey_changed()
    flash(t("common.saved"), "success")
    return redirect(url_for("messages.survey_questions", _anchor=f"q-{row.key}"))


@messages_bp.route("/survey/questions/<int:qid>/move", methods=["POST"])
@admin_required
def survey_question_move(qid):
    """One place up or down. A jump that now points backwards is dropped —
    a survey never loops — and the builder says so."""
    import json
    from app.models.survey_question import END, SurveyQuestion
    from app.utils import survey_flow

    row = db.get_or_404(SurveyQuestion, qid)
    rows = survey_flow.rows(active_only=False)
    i = [r.id for r in rows].index(row.id)
    j = i - 1 if request.form.get("dir") == "up" else i + 1
    if 0 <= j < len(rows):
        rows[i].sort_order, rows[j].sort_order = rows[j].sort_order, rows[i].sort_order
        if rows[i].sort_order == rows[j].sort_order:
            rows[j].sort_order += 1 if j > i else -1
        rows = sorted(rows, key=lambda r: (r.sort_order, r.id))
        order = {r.key: n for n, r in enumerate(rows)}
        for n, r in enumerate(rows):
            kept = {g_: to for g_, to in r.jump_map().items()
                    if to == END or order.get(to, -1) > n}
            r.jumps = json.dumps(kept) if kept else None
        db.session.commit()
        _survey_changed()
    return redirect(url_for("messages.survey_questions", _anchor=f"q-{row.key}"))


@messages_bp.route("/survey/questions/<int:qid>/delete", methods=["POST"])
@admin_required
def survey_question_delete(qid):
    """A question nobody has answered is deleted; one that has answers is
    switched off instead, so what families said stays readable."""
    from app.models import Feedback
    from app.models.survey_question import SurveyQuestion
    from app.utils import survey_flow

    row = db.get_or_404(SurveyQuestion, qid)
    if row.builtin:
        abort(400)
    answered = Feedback.query.filter(
        Feedback.answers.like(f'%"{row.key}"%')).first() is not None
    for other in survey_flow.rows(active_only=False):
        jumps = other.jump_map()
        if row.key in jumps.values():
            import json
            kept = {g_: to for g_, to in jumps.items() if to != row.key}
            other.jumps = json.dumps(kept) if kept else None
    if answered:
        row.is_active = False
        flash(t("survey.q_switched_off"), "info")
    else:
        db.session.delete(row)
        flash(t("survey.q_deleted"), "success")
    db.session.commit()
    _survey_changed()
    return redirect(url_for("messages.survey_questions"))


@messages_bp.route("/survey/preview")
@admin_required
def survey_preview():
    """The survey as a family will see it, answering nothing."""
    from app.models import Feedback
    from app.utils import survey_flow
    from app.utils.feedback import CONCERNS, survey_config

    lang = getattr(g, "lang", "ar")
    fb = Feedback(token="preview", status="sent")
    return render_template(
        "feedback/rate.html", fb=fb, clinic=Setting.get("clinic_name_ar")
        or Setting.get("clinic_name") or "", concerns=CONCERNS, about=None,
        steps=survey_flow.steps(None, lang), answers={}, low=False,
        review_url="", done=False, survey=survey_config(lang), preview=True,
        clinic_brand={"logo_url": None}, doctor_name=None, patient_name=None)


@messages_bp.route("/send-due", methods=["POST"])
@module_required(MODULE)
def send_due():
    """Dispatch every scheduled message whose time has come."""
    res = wa.dispatch_due()
    if res["sent"] or res["skipped"]:
        flash(t("crm.dispatched", n=res["sent"], skipped=res["skipped"]), "success")
    else:
        flash(t("crm.nothing_due"), "info")
    return redirect(request.referrer or url_for("messages.index"))


@messages_bp.route("/patient/<int:patient_id>/opt-toggle", methods=["POST"])
@module_required(MODULE)
def opt_toggle(patient_id):
    """Flip a patient's WhatsApp opt-out preference."""
    patient = db.get_or_404(Patient, patient_id)
    patient.wa_opt_out = not patient.wa_opt_out
    db.session.commit()
    flash(t("crm.opted_out") if patient.wa_opt_out else t("crm.opted_in"), "info")
    return redirect(request.referrer or url_for("messages.index"))


@messages_bp.route("/appointment/<int:appt_id>/confirm")
@module_required(MODULE)
def confirm_appointment(appt_id):
    appt = db.get_or_404(Appointment, appt_id)
    patient = appt.patient
    phone = patient.contact_phone if patient else None
    if not phone:
        flash(t("messages_mod.no_phone"), "warning")
        return redirect(request.referrer or url_for("appointments.index"))

    lang = getattr(g, "lang", "ar")
    body = _appt_confirm_body(appt, lang)
    log = wa.send(body, phone, patient_id=patient.id, appointment_id=appt.id,
                  user_id=current_user.id, template_type="appointment_confirm",
                  image_url=wa.template_image("appointment_confirm"))
    db.session.commit()
    return render_template("messages/sent.html", log=log, appt=appt)


def _parse_day():
    raw = (request.args.get("date") or request.form.get("date") or "").strip()
    if raw:
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            pass
    return local_today()


@messages_bp.route("/roster")
@module_required(MODULE)
def roster():
    on_date = _parse_day()
    doctor_id = request.args.get("doctor_id", type=int)
    doctors = User.query.filter_by(role="doctor", is_active=True).order_by(User.full_name).all()
    doctor = db.session.get(User, doctor_id) if doctor_id else None

    rows = []
    if doctor is not None:
        for idx, appt in enumerate(_day_appointments(doctor.id, on_date), start=1):
            rows.append({"appt": appt, "queue": idx,
                         "phone": appt.patient.contact_phone if appt.patient else None})
    return render_template(
        "messages/roster.html", doctors=doctors, doctor=doctor,
        on_date=on_date, rows=rows,
        queue_mode=Setting.get("queue_mode", "number"),
    )


@messages_bp.route("/roster/doctor", methods=["POST"])
@module_required(MODULE)
def roster_doctor():
    on_date = _parse_day()
    doctor = db.get_or_404(User, request.form.get("doctor_id", type=int))
    if not doctor.phone:
        flash(t("messages_mod.no_doctor_phone"), "warning")
        return redirect(url_for("messages.roster", doctor_id=doctor.id, date=on_date))

    lang = getattr(g, "lang", "ar")
    appts = _day_appointments(doctor.id, on_date)
    lines = "\n".join(
        f"{i}) {a.time_label} - {a.patient.display_name(lang) if a.patient else ''}"
        for i, a in enumerate(appts, start=1)
    )
    body = wa.render(wa.template_body("doctor_schedule"), {
        "doctor": doctor.display_name(lang),
        "date": on_date.strftime("%Y-%m-%d"),
        "count": len(appts),
        "list": lines,
    })
    log = wa.send(body, doctor.phone, user_id=current_user.id,
                  template_type="doctor_schedule",
                  image_url=wa.template_image("doctor_schedule"))
    db.session.commit()
    return render_template("messages/sent.html", log=log, appt=None)


def _parse_schedule():
    """Optional ``schedule_at`` datetime-local from the form (future only)."""
    raw = (request.form.get("schedule_at") or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            when = datetime.strptime(raw, fmt)
            return when if when > datetime.utcnow() else None
        except ValueError:
            continue
    return None


@messages_bp.route("/roster/notify", methods=["POST"])
@module_required(MODULE)
def roster_notify():
    on_date = _parse_day()
    doctor = db.get_or_404(User, request.form.get("doctor_id", type=int))
    lang = getattr(g, "lang", "ar")
    schedule_at = _parse_schedule()

    results = []
    for idx, appt in enumerate(_day_appointments(doctor.id, on_date), start=1):
        phone = appt.patient.contact_phone if appt.patient else None
        if not phone:
            results.append({"appt": appt, "log": None})
            continue
        mode = Setting.get("queue_mode", "number")
        queue = idx if mode == "number" else appt.time_label
        body = _appt_confirm_body(appt, lang, queue=queue)
        log = wa.send(body, phone, patient_id=appt.patient_id,
                      appointment_id=appt.id, user_id=current_user.id,
                      template_type="appointment_confirm",
                      image_url=wa.template_image("appointment_confirm"),
                      scheduled_at=schedule_at)
        results.append({"appt": appt, "log": log})
    db.session.commit()
    return render_template("messages/notify_result.html", results=results,
                           doctor=doctor, on_date=on_date, scheduled=schedule_at)


# =======================================================================
# CRM — occasions & birthdays
# =======================================================================
def _parse_form_date(name):
    raw = (request.form.get(name) or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def _upcoming_birthdays(days=7):
    """Active patients whose birthday falls within the next ``days`` days.

    Asked for up to three times while one desk page is built — the card, the
    work-list counts, the bell — so the answer is remembered for the length of
    the request. Nothing here survives the response, so there is no staleness
    to reason about.

    The window is turned into the handful of (month, day) pairs it covers and
    the filtering happens in SQL. It used to read **every active patient** and
    decide in Python: fine on a laptop with fifty files, and three full scans
    of ten thousand records per page view on a clinic that has been open a few
    years — for a card that shows about five rows.
    """
    from app.utils.request_cache import remember

    return remember(f"upcoming_birthdays:{days}", lambda: _birthdays_within(days))


def _birthdays_within(days):
    """The rows for the desk's card.

    The *selecting* is `worklist.birthday_candidates` — the same query the work
    list uses, rather than a second copy of it here. This function is only the
    shaping: the age, the day, and the number to send to.
    """
    from app.utils.worklist import birthday_candidates

    today = local_today()
    rows = []
    for p in birthday_candidates(today, days):
        dob = p.date_of_birth
        # This year's birthday (handle Feb 29 -> Feb 28).
        try:
            nb = dob.replace(year=today.year)
        except ValueError:
            nb = dob.replace(year=today.year, day=28)
        if nb < today:
            try:
                nb = dob.replace(year=today.year + 1)
            except ValueError:
                nb = dob.replace(year=today.year + 1, day=28)
        delta = (nb - today).days
        if 0 <= delta <= days:
            rows.append({"patient": p, "in_days": delta, "date": nb,
                         "turning": nb.year - dob.year,
                         "phone": p.contact_phone})
    return sorted(rows, key=lambda r: r["in_days"])


@messages_bp.route("/occasions")
@module_required(MODULE)
@capability_required("messages_setup")
def occasions():
    """The unified Patient Customer Service (CRM) hub.

    Three tabs: the canonical per-type notification templates (body + image +
    auto/manual), the free-form occasion templates, and the WhatsApp
    connection.

    Birthdays were a fourth section here and are not any more — they are the
    desk's work, and `messages.desk` shows them to the people who act on them.
    This screen needs `messages_setup`, which reception does not have, so the
    copy here was a to-do list shown only to whoever was not going to do it.
    """
    # Make sure the canonical rows exist even before an upgrade-db has run.
    wa.seed_system_templates()

    system_rows = {
        r.occasion: r for r in
        MessageTemplate.query.filter_by(is_system=True).all()
    }
    system_templates = [system_rows[tp] for tp in AUTOMATION_TYPES
                        if tp in system_rows]
    custom_templates = (MessageTemplate.query
                        .filter_by(is_system=False)
                        .order_by(MessageTemplate.occasion, MessageTemplate.name)
                        .all())
    values = {row.key: row.value for row in Setting.query.all()}
    # Campaign roll-up per dated template (sent / pending / over how many days).
    from app.utils.occasions import campaign_report
    campaigns = {tpl.id: campaign_report(tpl)
                 for tpl in custom_templates if tpl.occasion_date or tpl.last_enqueued_on}
    from app.utils import wa_connect, wa_preview, wa_templates
    clinic = values.get("clinic_name_ar") or values.get("clinic_name") or ""
    return render_template(
        "messages/occasions.html",
        wa_samples=wa_preview.samples(clinic),
        relay_meta_url=_relay_meta_url(),
        relay_connect_url=_relay_connect_url(values),
        meta_templates=_meta_templates_ctx(),
        approved_templates=wa_templates.parse(
            values.get("wa_approved_templates", "")),
        type_links=wa_templates.type_links(
            values.get("wa_type_templates", ""),
            wa_templates.parse(values.get("wa_approved_templates", ""))),
        system_templates=system_templates,
        custom_templates=custom_templates,
        occasion_types=OCCASION_TYPES,
        template_variables=TEMPLATE_VARIABLES,
        send_modes=SEND_MODES,
        values=values,
        campaigns=campaigns,
        today=local_today(),
        crm_mode=values.get("crm_mode", "manual"),
        # One line per verdict the check can reach, built from the checker's
        # own list rather than typed into the template — a verdict the screen
        # has no wording for would otherwise render as a blank line exactly
        # where a warning belongs.
        probe_wording={v: t("crm.probe_" + v) for v in wa_connect.VERDICTS},
        sms_presets=_sms_presets(),
    )


def _meta_templates_ctx():
    """The «قوالب Meta» card: every automatic message's draft and what Meta
    said, and whether the program can reach the clinic's account."""
    from app.utils import wa_meta_templates as wmt

    ok, why = wmt.ready()
    told = wmt.news()
    wmt.seen()       # the bell's «Meta وافقت / رفضت» has done its job
    return {"ready": ok, "why": why, "rows": wmt.rows(), "news": told,
            "waiting": wmt.waiting_kinds(), "follow_minutes": wmt.FOLLOW_MINUTES}


def _sms_presets():
    from app.utils import sms

    return sms.PRESETS


@messages_bp.route("/occasions/template/<int:tpl_id>/enqueue", methods=["POST"])
@module_required(MODULE)
def occasion_enqueue_now(tpl_id):
    """Queue this occasion's campaign now (same throttled pipeline — the daily
    cap still paces the actual sending over the coming days)."""
    tpl = db.get_or_404(MessageTemplate, tpl_id)
    tpl.last_enqueued_on = None                 # force a fresh campaign run
    from app.utils.occasions import enqueue_occasion
    n = enqueue_occasion(tpl, user_id=current_user.id, on_date=local_today())
    db.session.commit()
    flash(t("occasions.campaign_queued").replace("{n}", str(n)), "success")
    return redirect(url_for("messages.occasions") + "#custom")


@messages_bp.route("/connection", methods=["POST"])
@admin_required
def connection_save():
    """Save the WhatsApp connection / delivery configuration from the hub."""
    import secrets

    for key in WA_CONFIG_KEYS:
        Setting.set(key, (request.form.get(key) or "").strip())
    for key in WA_TOGGLE_KEYS:
        Setting.set(key, "1" if request.form.get(key) else "0")
    # Regenerate or first-time-create the inbound webhook secret on demand.
    if request.form.get("regen_secret") or not Setting.get("wa_webhook_secret", ""):
        Setting.set("wa_webhook_secret", secrets.token_urlsafe(24))
    db.session.commit()
    flash(t("settings.saved"), "success")
    return redirect(url_for("messages.occasions") + "#connection")


@messages_bp.route("/connection/meta-templates", methods=["POST"])
@admin_required
def connection_meta_templates():
    """CONNECTHUB_PLAN §13 — send one automatic message's template to Meta for
    approval («ابعت لـ Meta»), or read Meta's answers back («حدّث الحالة»).
    A person presses «ابعت»; nothing goes to Meta on its own. Reading the
    answers back also happens by itself while any waits (``maybe_follow``)."""
    from app.utils import wa_meta_templates as wmt

    back = redirect(url_for("messages.occasions") + "#meta-templates")
    try:
        if request.form.get("action") == "refresh":
            counts = wmt.refresh(current_user)
            db.session.commit()
            flash(t("wa_meta.refreshed", **counts), "success")
            return back
        entry = wmt.submit((request.form.get("kind") or "").strip(), current_user)
        db.session.commit()
    except wmt.SubmitError as exc:
        db.session.rollback()
        flash(t("wa_meta.err_" + str(exc)), "danger")
        return back
    if entry["status"] == "FAILED":
        flash(t("wa_meta.refused"), "danger")
    else:
        flash(t("wa_meta.sent", name=entry["name"]), "success")
    return back


@messages_bp.route("/connection/coexist", methods=["POST"])
@admin_required
def connection_coexist():
    """§13 — the number on the phone app and in the program: tie the app to
    the WhatsApp account, and ask Meta once for the phone's contacts and its
    old chats (Meta allows each once, within 24 hours of linking)."""
    from app.models import ActivityLog
    from app.utils import wa_coexist

    action = request.form.get("action", "")
    if action == "subscribe":
        ok, why = wa_coexist.subscribe_app(Setting.get("wa_waba_id", ""))
    elif action in ("smb_app_state_sync", "history"):
        ok, why = wa_coexist.sync(action)
    else:
        abort(400)
    ActivityLog.record("wa.coexist." + action, user_id=current_user.id, entity="whatsapp",
                       detail="ok" if ok else (why or "")[:120], ip_address=request.remote_addr)
    db.session.commit()
    flash(t("crm.coexist_ok_" + action) if ok else t("crm.coexist_failed", why=why or ""),
          "success" if ok else "danger")
    return redirect(url_for("messages.occasions") + "#coexist")


@messages_bp.route("/connection/coexist/finish", methods=["POST"])
@admin_required
def connection_coexist_finish():
    """§13 — the QR code was scanned: the linking page handed Meta's answer
    back to this window, and the program finishes on its own (the key, the
    WhatsApp messages in, the app tied to the account, the contacts and the
    old chats asked for). JSON for the screen that pressed «اربط»."""
    from app.models import ActivityLog
    from app.utils import wa_coexist

    out = wa_coexist.finish_link(request.form.get("code"), request.form.get("waba_id"),
                                 request.form.get("phone_number_id"))
    ActivityLog.record("wa.coexist.linked" if out.get("ok") else "wa.coexist.link_failed",
                       user_id=current_user.id, entity="whatsapp",
                       detail="ok" if out.get("ok") else str(out.get("why") or "")[:120],
                       ip_address=request.remote_addr)
    db.session.commit()
    # The screen gets a fixed reason only; Meta's or the network's own words
    # stay in the activity log above (CodeQL: no error text to the browser).
    answer = {"ok": bool(out.get("ok"))}
    for key in ("subscribed", "smb_app_state_sync", "history"):
        if key in out:
            answer[key] = bool(out[key])
    if not answer["ok"]:
        answer["why"] = {"bad_answer": "bad_answer",
                         "no_app_secret": "no_app_secret"}.get(out.get("why"), "link_failed")
    return jsonify(answer)


@messages_bp.route("/costs", methods=["GET", "POST"])
@module_required(MODULE)
@capability_required("messages_setup")
def costs():
    """«تكلفة واتساب» (CONNECTHUB_PLAN §14): what this month's messages through
    Meta cost — counted from what the program sent, priced with the clinic's
    own dollar prices, rate and bank fee — next to Meta's own figure when
    somebody asks for it, with a monthly budget that warns in the bell."""
    from app.models import ActivityLog
    from app.utils import wa_costs

    if request.method == "POST":
        if not current_user.is_admin:
            abort(403)
        if request.form.get("action") == "meta":
            bill = wa_costs.meta_bill(_cost_month())
            if bill.get("error"):
                flash(t("wa_costs.meta_err_" + bill["error"]) if bill["error"] in (
                    "not_connected", "network") else t("wa_costs.meta_err", why=bill["error"]), "danger")
            else:
                flash(t("wa_costs.meta_said", usd=f"{bill['usd']:.2f}", count=bill["count"],
                        egp=_money(wa_costs.pounds(wa_costs.config(), bill["usd"]))), "info")
            return redirect(url_for("messages.costs", m=request.form.get("m") or None))
        cfg = wa_costs.save(request.form)
        ActivityLog.record("settings.wa_cost", user_id=current_user.id,
                           detail=f"marketing={cfg['marketing']} utility={cfg['utility']} rate={cfg['rate']} "
                                  f"fee={cfg['fee']} budget={cfg['budget']} notify={cfg['notify']} pause={cfg['pause']}")
        db.session.commit()
        from app.utils import notifications
        notifications.invalidate()
        flash(t("wa_costs.saved"), "success")
        return redirect(url_for("messages.costs"))
    month = _cost_month()
    data = wa_costs.report(month)
    prev = (data["start"] - timedelta(days=1)).replace(day=1)
    nxt = data["end"] if data["end"] <= wa_costs.month_start() else None
    return render_template("messages/costs.html", data=data, cfg=wa_costs.config(),
                           prev=prev, nxt=nxt, money=_money, pricing_url=wa_costs.PRICING_URL,
                           cloud=wa.get_config().get("provider") == "cloud_api")


def _cost_month():
    raw = (request.values.get("m") or "").strip()
    try:
        return datetime.strptime(raw, "%Y-%m")
    except ValueError:
        return None


def _money(value):
    if value is None:
        return "—"
    return f"{value:,.2f}"


@messages_bp.route("/connection/test", methods=["POST"])
@admin_required
def connection_test():
    """Call the clinic's own public webhook from outside and report back.

    Admin-only and POST-only for the same reason the save above is: it makes
    the clinic's server open an outbound connection, and that is not
    something a link in an email gets to do on somebody's behalf.
    """
    from app.utils import wa_connect

    out = wa_connect.check()
    from app.utils import wa_relay
    out["relay"] = wa_relay.status()
    return jsonify(out)


def _relay_meta_url():
    from app.utils import wa_relay

    return wa_relay.meta_url()


def _relay_connect_url(values):
    """«اربط رقم العيادة» on the relay, with Meta's two ids, when all are set."""
    import re

    from app.utils import wa_relay

    app_id = (values.get("wa_meta_app_id") or "").strip()
    config = (values.get("wa_signup_config_id") or "").strip()
    if not (wa_relay.configured() and re.fullmatch(r"\d{5,25}", app_id)
            and re.fullmatch(r"\d{5,25}", config)):
        return None
    return f"{wa_relay.base_url()}/connect?app={app_id}&config={config}"


@messages_bp.route("/sms", methods=["POST"])
@admin_required
def sms_save():
    """Save the SMS channel: off until switched on, and nothing assumed about
    the company — the clinic writes what its documentation says."""
    import secrets

    from app.utils import sms

    for key in ("sms_endpoint", "sms_auth_header", "sms_sender", "sms_payload",
                "sms_id_field", "sms_ok_text", "sms_ok_field", "sms_username",
                "sms_lang_plain", "sms_lang_unicode", "sms_dlr_id_field",
                "sms_dlr_status_field", "sms_dlr_delivered", "sms_dlr_failed"):
        Setting.set(key, (request.form.get(key) or "").strip()[:2000])
    method = request.form.get("sms_method")
    Setting.set("sms_method", method if method in sms.METHODS else "json")
    fmt = request.form.get("sms_phone_format")
    Setting.set("sms_phone_format", fmt if fmt in sms.PHONE_FORMATS else "intl")
    # A blank key box keeps the saved key: it is shown as dots, not echoed.
    key_value = (request.form.get("sms_auth_value") or "").strip()
    if key_value or request.form.get("sms_auth_clear"):
        Setting.set("sms_auth_value", key_value)
    Setting.set("sms_enabled", "1" if request.form.get("sms_enabled") else "0")
    Setting.set("sms_fallback", "1" if request.form.get("sms_fallback") else "0")
    known = set(AUTOMATION_TYPES)
    Setting.set("sms_types", ",".join(t for t in request.form.getlist("sms_types") if t in known))
    if request.form.get("sms_payload") and request.form.get("sms_method", "json") == "json":
        try:
            sms.build_request(sms.config(), "201000000000", "test")
        except ValueError:
            flash(t("sms.payload_invalid"), "warning")
    if request.form.get("regen_sms_secret") or not Setting.get("sms_webhook_secret", ""):
        Setting.set("sms_webhook_secret", secrets.token_urlsafe(24))
    db.session.commit()
    flash(t("settings.saved"), "success")
    return redirect(url_for("messages.occasions") + "#sms")


@messages_bp.route("/sms/test", methods=["POST"])
@admin_required
def sms_test():
    """One SMS to one number, now — before any family gets one."""
    from app.utils import sms

    phone = (request.form.get("phone") or "").strip()
    if not phone:
        flash(t("crm.test_no_phone"), "warning")
        return redirect(url_for("messages.occasions") + "#sms")
    clinic = Setting.get("clinic_name_ar") or Setting.get("clinic_name") or ""
    body = (request.form.get("text") or "").strip() or t("sms.test_text", clinic=clinic)
    log = sms.send(body, phone, user_id=current_user.id, template_type="test",
                   ignore_window=True)
    db.session.commit()
    if log.status == "sent":
        flash(t("sms.test_sent", phone=log.to_phone or phone), "success")
    else:
        flash(t("crm.test_failed").replace("{err}", log.error or "—"), "danger")
    return redirect(url_for("messages.occasions") + "#sms")


@messages_bp.route("/type/<int:tpl_id>/save", methods=["POST"])
@module_required(MODULE)
@capability_required("messages_setup")
def system_template_save(tpl_id):
    """Edit a canonical notification type: body, image, auto/manual, on/off."""
    tpl = db.get_or_404(MessageTemplate, tpl_id)
    tpl.body = (request.form.get("body") or "").strip()
    # Blank clears it: an empty second box means "one wording is enough here",
    # which is the ordinary answer and has to be sayable.
    tpl.body_female = (request.form.get("body_female") or "").strip() or None
    mode = (request.form.get("send_mode") or tpl.send_mode).strip()
    tpl.send_mode = mode if mode in SEND_MODES else tpl.send_mode
    tpl.is_active = bool(request.form.get("is_active"))
    # Per-template scheduling: delay after the trigger + fixed hour of day.
    tpl.delay_days = max(0, request.form.get("delay_days", type=int) or 0)
    tpl.delay_hours = max(0, request.form.get("delay_hours", type=int) or 0)
    sh = request.form.get("send_hour", type=int)
    tpl.send_hour = max(0, min(23, sh)) if sh is not None else None

    if request.form.get("remove_image"):
        _remove_crm_image(tpl.image_url)
        tpl.image_url = None
    new_img = _save_crm_image(request.files.get("image"))
    if new_img:
        _remove_crm_image(tpl.image_url)
        tpl.image_url = new_img

    db.session.commit()
    flash(t("crm.type_saved"), "success")
    return redirect(url_for("messages.occasions") + "#types")


@messages_bp.route("/type/<int:tpl_id>/test-send", methods=["POST"])
@module_required(MODULE)
@capability_required("messages_setup")
def template_test_send(tpl_id):
    """Send this template to one number before it goes to everybody.

    The automatic replies go out unread — a template with a mistake in it
    reaches fifty families before anyone notices, and every one of those is a
    message the clinic cannot take back. One send to the receptionist's own
    phone catches it while it still costs nothing.

    What is sent is the body **as it stands in the editor**, not the saved one:
    testing the previous version and then saving a different one is exactly the
    mistake this is meant to prevent. The image, though, is the saved one — an
    unpicked file has never left the browser.
    """
    from app.utils import wa_preview

    tpl = db.get_or_404(MessageTemplate, tpl_id)
    phone = (request.form.get("phone") or "").strip()
    if not phone:
        flash(t("crm.test_no_phone"), "warning")
        return redirect(url_for("messages.occasions") + "#types")

    body = (request.form.get("body") or "").strip() or tpl.body
    clinic = Setting.get("clinic_name_ar") or Setting.get("clinic_name") or ""
    filled = wa_preview.fill(body, wa_preview.samples(clinic))
    # Tagged "test" rather than with the type's own name, which does two
    # things: the delivery report doesn't count it as a birthday greeting that
    # reached a family, and the send goes by whatever the clinic has actually
    # configured instead of the type's auto/manual preference. A test that
    # quietly becomes a link because the type is set to manual has tested
    # nothing.
    log = wa.send(filled, phone, user_id=current_user.id,
                  image_url=tpl.image_url, template_type="test",
                  ignore_window=True)
    db.session.commit()
    if log.link:  # click-to-send: hand the staff member the ready message
        return redirect(log.link)
    if log.status == "sent":
        flash(t("crm.test_sent").replace("{phone}", log.to_phone or phone),
              "success")
    else:
        flash(t("crm.test_failed").replace("{err}", log.error or "—"), "danger")
    return redirect(url_for("messages.occasions") + "#types")


@messages_bp.route("/occasions/birthday/<int:patient_id>")
@module_required(MODULE)
def send_birthday(patient_id):
    patient = db.get_or_404(Patient, patient_id)
    phone = patient.contact_phone
    if not phone:
        flash(t("messages_mod.no_phone"), "warning")
        return redirect(url_for("messages.occasions"))

    lang = getattr(g, "lang", "ar")
    body = wa.render(wa.template_body("birthday", patient.gender), {
        "patient": patient.display_name(lang),
        "clinic": Setting.get("clinic_name_ar") or Setting.get("clinic_name") or "",
    })
    from app.models.message import _template_schedule
    btpl = wa.template_for("birthday")
    schedule_at = _template_schedule(btpl) if btpl is not None else None
    log = wa.send(body, phone, patient_id=patient.id, user_id=current_user.id,
                  template_type="birthday", scheduled_at=schedule_at,
                  image_url=wa.template_image("birthday"))
    db.session.commit()
    return render_template("messages/sent.html", log=log, appt=None)


@messages_bp.route("/cardio-followup/<int:patient_id>")
@module_required(MODULE)
def send_cardio_followup(patient_id):
    """The heart follow-up reminder to one family, from the day's list
    (CARDIOLOGY_FOLLOWUP_PLAN.md ق-٧). Every question is asked again in
    ``cardio_followup.remind`` — switched on, the date near or gone, nothing
    booked, not reminded inside the guard — so pressing twice, or a stale
    list, sends nothing twice."""
    from app.utils import cardio_followup as sched

    patient = db.get_or_404(Patient, patient_id)
    got = sched.remind(patient, user_id=current_user.id, lang=getattr(g, "lang", "ar"))
    if isinstance(got, str):
        flash(t("cardio_remind.not_sent_" + got), "warning")
        return redirect(url_for("messages.today_worklist", kind="cardio"))
    db.session.commit()
    return render_template("messages/sent.html", log=got, appt=None)


@messages_bp.route("/occasions/template/new", methods=["POST"])
@module_required(MODULE)
@capability_required("messages_setup")
def occasion_template_new():
    name = (request.form.get("name") or "").strip()
    body = (request.form.get("body") or "").strip()
    if not name or not body:
        flash(t("common.required") + ": " + t("occasions.name"), "danger")
        return redirect(url_for("messages.occasions"))
    occ = (request.form.get("occasion") or "custom").strip()
    repeat = (request.form.get("repeat_rule") or "once").strip()
    db.session.add(MessageTemplate(
        name=name, body=body,
        body_female=(request.form.get("body_female") or "").strip() or None,
        occasion=occ if occ in OCCASION_TYPES else "custom",
        occasion_date=_parse_form_date("occasion_date"),
        repeat_rule=repeat if repeat in ("once", "yearly") else "once",
        image_url=_save_crm_image(request.files.get("image")),
    ))
    db.session.commit()
    flash(t("occasions.tpl_added"), "success")
    return redirect(url_for("messages.occasions") + "#custom")


@messages_bp.route("/occasions/template/<int:tpl_id>/edit", methods=["POST"])
@module_required(MODULE)
@capability_required("messages_setup")
def occasion_template_edit(tpl_id):
    tpl = db.get_or_404(MessageTemplate, tpl_id)
    tpl.name = (request.form.get("name") or tpl.name).strip()
    tpl.body = (request.form.get("body") or tpl.body).strip()
    # Blank clears it: an empty second box means "one wording is enough here",
    # which is the ordinary answer and has to be sayable.
    tpl.body_female = (request.form.get("body_female") or "").strip() or None
    occ = (request.form.get("occasion") or tpl.occasion).strip()
    tpl.occasion = occ if occ in OCCASION_TYPES else tpl.occasion
    new_date = _parse_form_date("occasion_date")
    if new_date != tpl.occasion_date:
        tpl.occasion_date = new_date
        tpl.last_enqueued_on = None   # a new date is a new campaign
    repeat = (request.form.get("repeat_rule") or tpl.repeat_rule).strip()
    tpl.repeat_rule = repeat if repeat in ("once", "yearly") else tpl.repeat_rule
    tpl.is_active = bool(request.form.get("is_active"))
    if request.form.get("remove_image"):
        _remove_crm_image(tpl.image_url)
        tpl.image_url = None
    new_img = _save_crm_image(request.files.get("image"))
    if new_img:
        _remove_crm_image(tpl.image_url)
        tpl.image_url = new_img
    db.session.commit()
    flash(t("occasions.tpl_updated"), "success")
    return redirect(url_for("messages.occasions") + "#custom")


@messages_bp.route("/occasions/template/<int:tpl_id>/delete", methods=["POST"])
@module_required(MODULE)
@capability_required("messages_setup")
def occasion_template_delete(tpl_id):
    tpl = db.get_or_404(MessageTemplate, tpl_id)
    if tpl.is_system:  # canonical rows are managed, never deleted
        flash(t("crm.cant_delete_system"), "warning")
        return redirect(url_for("messages.occasions") + "#types")
    _remove_crm_image(tpl.image_url)
    db.session.delete(tpl)
    db.session.commit()
    flash(t("occasions.tpl_deleted"), "info")
    return redirect(url_for("messages.occasions") + "#custom")
