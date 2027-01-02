"""Outgoing message log (WhatsApp).

Every WhatsApp message the system prepares is recorded here — whether it was
sent through a provider API or rendered as a click-to-send ``wa.me`` link.
This gives a clear audit trail and lets the UI surface pending links.
"""
from datetime import datetime

from app.extensions import db

# link      = a wa.me click-to-send link was produced (WhatsApp Web)
# sent      = handed to a provider API successfully
# scheduled = queued for a future send time (dispatched by dispatch_due)
# skipped   = intentionally not sent (patient opted out)
# received  = an inbound message from a patient (direction=in)
# failed/queued = self-explanatory
# delivered = the provider says it reached the handset
# read      = the provider says it was opened
# "sent" only ever meant "the provider accepted it" — a dead number and a read
# message looked identical until these two arrived. See DELIVERY_RANK.
MESSAGE_STATUSES = ["queued", "scheduled", "link", "sent", "delivered",
                    "failed", "skipped", "received", "read"]

# Delivery receipts arrive out of order — Meta will hand you "delivered" after
# "read" often enough that treating them as a simple assignment loses the
# better fact. A status only ever moves *up* this ladder.
DELIVERY_RANK = {"queued": 0, "scheduled": 0, "link": 1, "sent": 2,
                 "delivered": 3, "read": 4}

# Message direction: outbound (we sent) vs inbound (patient replied).
MESSAGE_DIRECTIONS = ["out", "in"]

# Per-notification delivery preference (independent of the global CRM switch).
# auto   = when the clinic is in automatic mode, this type is sent via the API.
# manual = always produce a click-to-send link even in automatic mode.
SEND_MODES = ["manual", "auto"]

# Why a message was not sent. These are clinic states rather than provider
# errors — a file with no number, a family that asked not to be messaged, a
# notification type switched off — so they are shown in words. Anything else
# in ``MessageLog.error`` came from the provider and is shown as it arrived.
#: ``link_internal``: a survey whose link would open only inside the clinic
#: (WEBSITE_PLAN.md م-٩ — the owner, 19 Dec 2026: «وقّف اللينك الداخلي»).
SKIP_REASONS = ["missing_phone", "opted_out", "type_off", "link_internal"]

# System (automatic-trigger) template types + manual occasion types.
SYSTEM_TEMPLATE_TYPES = [
    "appointment_confirm", "doctor_schedule", "vaccine_given",
    "vaccine_due", "vaccine_seasonal", "vaccine_changed",
    # The vaccine the child is now old enough for, that nobody has promised
    # them. A different sentence from `vaccine_due` and deliberately so: that
    # one chases a dose this clinic committed to, and this one asks whether
    # the family would like to hear about something. Sent under the same
    # rules — the same opt-out, the same log — and never worded as a debt.
    "vaccine_suggested",
    # "It has arrived" — to the families who were told to come while the
    # shelf was empty. See app/utils/vaccine_back.py.
    "vaccine_back",
    # What to do at home after an operation, and when they are expected back.
    # Its own type because it is sent by a different person at a different
    # moment from everything else here — by whoever discharges the child, at
    # the door — and a clinic that silences appointment reminders has not
    # thereby said it wants to stop telling families how to look after a
    # wound. See app/utils/recovery.py.
    "post_op",
    # The prescription itself, sent to the family as a picture of the paper.
    "rx_copy",
    # The one message that reduces no-shows more than any other, and the one
    # this program did not have: a reminder *before* the appointment. The
    # confirmation goes out when the booking is made — often weeks earlier —
    # and by then it is a receipt, not a reminder.
    "appointment_reminder",
    # «قرّب دورك» — a few children before them at the doctor's door, so the
    # family can wait outside or set off in time. Off until the clinic turns
    # it on, once per booking (utils/queue_turns).
    "queue_near",
    # After the visit (DOCTOR_EASE_PLAN.md ب-٦): the doctor's own instructions
    # sent to the family, a reminder of the follow-up date while nothing is
    # booked, and «how is he doing?» a few days later. Each pressed or ticked
    # by a person on the visit screen — see app/utils/aftercare.py.
    "visit_instructions", "followup_due", "visit_checkin",
    # The heart follow-up coming up or gone by, with nothing booked
    # (CARDIOLOGY_FOLLOWUP_PLAN.md ق-٧). Off until a doctor who works the
    # heart panel switches the reminder on; pressed by a person from the
    # day's list — see app/utils/cardio_followup.py.
    "cardio_followup_due",
    # The child who did not come. A missed follow-up is the appointment most
    # worth one message and the one nothing here ever sent: ``no_show`` was a
    # terminal state that fed the reports and stopped.
    "no_show_followup",
    # The doctor apologised for a day (or a few hours) the child was booked
    # in: the booking moved to the nearest free time after it and is kept for
    # the family to confirm (app/utils/apology.py). Sent only when a person
    # presses «ابعت اعتذار» on the schedules screen.
    "doctor_apology",
    "doctor_apology_rebook",
    # The child who stopped coming. Unlike every other type here this is not a
    # reply to an event — nothing happened, which is the point — so it is the
    # one the clinic sends rather than the program.
    "patient_recall",
    # A complaint or a suggestion, written down: its number, and when to
    # expect a call. Then what was found and done, with the link that asks
    # whether that answered it. See app/utils/complaint_cases.py.
    "complaint_received",
    "complaint_answered",
    # A suggestion's decision, to whoever made it (COMPLAINTS_PLAN.md ش-٣):
    # it will be done and how, or it will not and why.
    "suggestion_decided",
    # The link a family opens to write it themselves, when they would
    # rather not say it to the person at the desk.
    "complaint_invite",
    # The family's insurance card running out (CONTRACTS_PLAN.md ع-١): sent
    # from the list of expiring cards, so the card is renewed before anybody
    # stands at the desk with it. See app/utils/coverage_card.py.
    "card_expiring",
    # The lab result, as a link (LAB_GLAB360_PLAN.md م-٤): to the family once
    # the doctor has seen it, and to the doctor who referred the child. Sent
    # by a person's press on the results screen — see app/utils/lab_share.py.
    "lab_result", "lab_result_doctor",
    # The same when the clinic cannot be reached from outside: the report
    # itself as a file, and to the doctor the numbers in the message too.
    "lab_result_file", "lab_result_doctor_file",
    # An approved assessment to the family (ASSESSMENTS_PLAN.md ت-٣): a link,
    # or the report as a file when the clinic is not online. Sent by a
    # person's press on the assessment — see app/utils/assessment_share.py.
    "assessment_report", "assessment_report_file",
    # A questionnaire for the parent or the teacher to fill (ت-٤): only the
    # link, sent by the specialist's press — see app/utils/questionnaires.py.
    "questionnaire_link",
]
# Notification types the clinic manages centrally (each has one canonical
# template with its own body/image/auto-or-manual toggle). Birthday is an
# automation-capable occasion, so it joins the managed set.
AUTOMATION_TYPES = SYSTEM_TEMPLATE_TYPES + ["birthday", "feedback"]
OCCASION_TYPES = SYSTEM_TEMPLATE_TYPES + ["birthday", "feedback", "seasonal", "greeting", "custom"]

# Variables each template type understands. Surfaced in the templates UI so
# staff can compose messages without guessing the tokens.
#
# `patient` is the full name and `first_name` is the one a greeting uses — a
# birthday card addressed to a child by all four of their names reads like a
# summons, and a prescription heading wants every one of them. Both, so the
# clinic picks per template rather than the program picking for it.
TEMPLATE_VARIABLES = {
    # `instructions` is the surgeon's own text for *this* procedure, kept on
    # the service — the template is the wrapper a clinic writes once, and the
    # clinical words are not the wrapper's to invent.
    "post_op": ["patient", "first_name", "procedure", "instructions",
                "followup", "clinic"],
    # The doctor's words are `instructions`; `followup` is the date line,
    # empty when no date was set.
    "visit_instructions": ["patient", "first_name", "doctor", "instructions", "followup", "clinic"],
    "followup_due": ["patient", "first_name", "doctor", "date", "clinic"],
    "cardio_followup_due": ["patient", "first_name", "date", "clinic"],
    "visit_checkin": ["patient", "first_name", "doctor", "clinic"],
    "appointment_confirm": ["patient", "first_name", "clinic", "date", "time", "doctor", "queue"],
    "appointment_reminder": ["patient", "first_name", "clinic", "date", "time", "doctor"],
    "queue_near": ["patient", "first_name", "doctor", "queue", "ahead", "clinic"],
    "no_show_followup": ["patient", "first_name", "clinic", "date", "doctor"],
    "doctor_apology": ["patient", "first_name", "clinic", "doctor", "old_date", "date", "time", "hours"],
    "doctor_apology_rebook": ["patient", "first_name", "clinic", "doctor", "old_date"],
    "patient_recall": ["patient", "first_name", "clinic", "date", "months"],
    "doctor_schedule": ["doctor", "date", "count", "list"],
    "vaccine_given": ["patient", "first_name", "vaccine", "dose", "next_date", "clinic"],
    "vaccine_due": ["patient", "first_name", "vaccine", "dose", "due_date", "clinic"],
    # `age` is what makes this message say something the family did not
    # already know, and `about` is the vaccine's own one-line explanation, so
    # the text is not the clinic's opinion of it.
    "vaccine_suggested": ["patient", "first_name", "vaccine", "age", "about", "clinic"],
    "vaccine_seasonal": ["patient", "first_name", "vaccine", "year", "clinic"],
    "vaccine_changed": ["patient", "first_name", "old_vaccine", "new_vaccine", "clinic"],
    "vaccine_back": ["patient", "first_name", "vaccine", "clinic"],
    "card_expiring": ["patient", "first_name", "payer", "expiry_date", "clinic"],
    "rx_copy": ["patient", "first_name", "doctor", "clinic", "link"],
    # No result in it, ever — only the link, and how long it works.
    "lab_result": ["patient", "first_name", "clinic", "link", "days"],
    "lab_result_doctor": ["patient", "first_name", "doctor", "clinic", "link", "days"],
    "lab_result_file": ["patient", "first_name", "clinic"],
    # `numbers` is the laboratory's values as written, ↑/↓ by its own flag.
    "lab_result_doctor_file": ["patient", "first_name", "doctor", "clinic", "numbers"],
    # No score in it — only which assessment, the link, and how long it works.
    "assessment_report": ["patient", "first_name", "assessment", "clinic", "link", "days"],
    "assessment_report_file": ["patient", "first_name", "assessment", "clinic"],
    "questionnaire_link": ["patient", "first_name", "questionnaire", "clinic", "link", "days"],
    "birthday": ["patient", "first_name", "clinic"],
    "feedback": ["patient", "first_name", "clinic", "doctor", "link"],
    # The quick survey's own question (``utils/quick_survey``): the program's
    # wording, sent on the template Meta approved for it.
    "feedback_quick": ["patient", "first_name", "clinic"],
    "complaint_received": ["patient", "first_name", "clinic", "number", "hours"],
    "complaint_answered": ["patient", "first_name", "clinic", "number",
                           "answer", "link"],
    "complaint_invite": ["patient", "first_name", "clinic", "link"],
    "suggestion_decided": ["patient", "first_name", "clinic", "number", "answer"],
    "seasonal": ["patient", "first_name", "clinic"],
    "greeting": ["patient", "first_name", "clinic"],
    "custom": ["patient", "first_name", "clinic"],
}

# Built-in defaults used to seed the registry / fall back when none exists.
TEMPLATE_DEFAULTS = {
    # After the visit (ب-٦). Wrappers only: the one clinical sentence is the
    # doctor's own `{instructions}`; none of these gives advice of its own.
    "visit_instructions": (
        "تعليمات {doctor} لـ{patient} بعد الكشف:\n\n{instructions}\n\n{followup}\n"
        "لو عندكم أي سؤال ردّوا على الرسالة."
    ),
    "followup_due": (
        "تذكير من {clinic}: {doctor} طلب متابعة {patient} يوم {date}.\n"
        "لو لسه ما حجزتوش، ردّوا على الرسالة وهنحجزلكم."
    ),
    # A wrapper only: the date is the one the heart card shows, nothing more.
    "cardio_followup_due": (
        "تذكير من {clinic}: ميعاد متابعة القلب لـ{patient} يوم {date}.\n"
        "لو لسه ما حجزتوش، ردّوا على الرسالة وهنحجزلكم."
    ),
    "visit_checkin": (
        "اطمنّا على {patient} 🌿\n"
        "عامل إيه دلوقتي بعد الكشف في {clinic}؟ ردّوا علينا بكلمتين، "
        "ولو فيه أي حاجة جديدة قولولنا."
    ),
    # Deliberately a wrapper and nothing else: the sentence that matters is
    # `{instructions}`, which the surgeon wrote against the procedure. A
    # default that offered clinical advice of its own would be this program
    # inventing a clinical instruction, which it never does.
    "post_op": (
        "سلامته يارب 🌿\n{patient} خرج بعد {procedure}.\n\n"
        "{instructions}\n\n"
        "لو ظهر أي عرض مقلق كلّمنا فوراً على نفس الرقم."
    ),
    "appointment_confirm": (
        "مرحباً {patient}،\nتم تأكيد موعدك في {clinic} يوم {date} الساعة {time} "
        "مع {doctor}.\nدورك رقم: {queue}\nنتمنى لكم الصحة والعافية."
    ),
    # Deliberately shorter than the confirmation, and it asks something. The
    # confirmation is a record; this is the message that has to make somebody
    # either come or call — so it names the time, and it says what to do if
    # the time no longer suits them, which is the whole point of sending it a
    # day early rather than an hour.
    "appointment_reminder": (
        "تذكير من {clinic}: عند {patient} موعد يوم {date} الساعة {time} "
        "مع {doctor}.\nلو الموعد مش مناسب، برجاء إبلاغنا بالرد على الرسالة."
    ),
    # The doctor's apology (utils/apology).
    # Sorry first, then the new time, then the two ways to answer — and how
    # long it is kept, so «ماردّوش» is nobody's surprise.
    "doctor_apology": (
        "نعتذر جداً 🙏 {doctor} مش هيكون موجود يوم {old_date}، وكان عندكم ميعاد لـ {first_name}.\n"
        "حجزنالكم أقرب ميعاد بعدها: {date} الساعة {time}.\n"
        "ردّوا بكلمة «أكّد» علشان نثبّته، أو كلّمونا لو عايزين ميعاد تاني. "
        "الميعاد محجوز ليكم {hours} ساعة.\n{clinic}"
    ),
    "doctor_apology_rebook": (
        "نعتذر جداً 🙏 {doctor} مش هيكون موجود يوم {old_date}، وكان عندكم ميعاد لـ {first_name}.\n"
        "ياريت تحجزوا ميعاد تاني في الوقت اللي يناسبكم، وليكم الأولوية في أقرب ميعاد فاضي — "
        "ردّوا على الرسالة دي أو كلّمونا.\n{clinic}"
    ),
    # Written to be easy to answer and impossible to read as a reprimand. A
    # family misses an appointment because a child got worse, or better, or
    # because the day fell apart — none of which the clinic knows. So it says
    # the clinic noticed, offers the only thing it can offer, and stops.
    "no_show_followup": (
        "اطمنّا على {patient} 🌱\n"
        "ماشُفناكوش في موعد {date}. لو لسه محتاجين متابعة، ردّوا على الرسالة "
        "وهنحجزلكم في أقرب وقت مناسب."
    ),
    # No urgency and no guilt. A family that stopped coming may have moved, or
    # changed doctor, or simply have a well child — and the clinic does not
    # know which. It says the door is open and gets out of the way.
    "patient_recall": (
        "اطمنّا على {patient} 🌱\n"
        "آخر زيارة كانت {date}. لو حابين متابعة أو استشارة، إحنا في "
        "{clinic} تحت أمركم — ردّوا على الرسالة وهنحجزلكم."
    ),
    "doctor_schedule": "د. {doctor}، جدول حجوزات اليوم {date} ({count} حجز):\n{list}",
    # Says where they are in the line and nothing else: no promise of a time,
    # because the clinic cannot keep one.
    "queue_near": (
        "{clinic}: دور {patient} عند {doctor} قرّب — رقم {queue}، "
        "وفاضل قبلكم {ahead}.\nياريت تكونوا في العيادة."
    ),
    "vaccine_given": (
        "تم بحمد الله تطعيم {patient} — {vaccine} ({dose}).\n"
        "الجرعة القادمة بتاريخ: {next_date}\nمع تحيات {clinic}."
    ),
    "vaccine_due": (
        "تذكير من {clinic}: تطعيم {patient} — {vaccine} ({dose}) "
        "مستحق بتاريخ {due_date}.\nبرجاء الحجز في الموعد المناسب."
    ),
    "vaccine_suggested": (
        "من {clinic}: {patient} بقى في السن المناسب لتطعيم {vaccine}.\n"
        "{about}\n"
        "التطعيم ده اختياري ومش ضمن الجدول الحكومي — لو حابين تعرفوا "
        "أكتر أو تسألوا عنه، إحنا موجودين."
    ),
    "vaccine_seasonal": (
        "تذكير موسمي من {clinic}: حان وقت تطعيم {vaccine} لـ{patient} "
        "لموسم {year}.\nيُكرَّر سنوياً للوقاية."
    ),
    "vaccine_changed": (
        "إشعار من {clinic}: تطعيم {old_vaccine} لم يعد متاحاً، "
        "وتم استبداله بـ{new_vaccine} لـ{patient}.\nبرجاء التواصل لمتابعة الجدول."
    ),
    "card_expiring": (
        "تذكير من {clinic}: كارت {payer} الخاص بـ{patient} تاريخ انتهائه {expiry_date}.\n"
        "ياريت تجددوه وتبعتولنا صورة الكارت الجديد — علشان الزيارة الجاية "
        "تتحسب على الشركة من غير ما تدفعوا كاش."
    ),
    "vaccine_back": (
        "خبر كويس من {clinic}: تطعيم {vaccine} بقى متوفر.\n"
        "تقدروا تجيبوا {patient} في أي وقت خلال مواعيد العيادة — "
        "ومعلش على التأخير."
    ),
    "lab_result": (
        "نتيجة تحاليل {patient} من {clinic} جاهزة.\n"
        "تقدروا تفتحوها من هنا: {link}\n"
        "هيطلب منكم تاريخ ميلاد الطفل، واللينك شغال {days} يوم."
    ),
    "lab_result_file": (
        "نتيجة تحاليل {patient} من {clinic} جاهزة.\n"
        "التقرير في الملف المرفق — بيتفتح على الموبايل وتقدروا تطبعوه."
    ),
    "lab_result_doctor_file": (
        "{doctor}، نتيجة تحاليل {patient} من {clinic}:\n"
        "{numbers}\n"
        "والتقرير كامل في الملف المرفق."
    ),
    "assessment_report": (
        "تقرير {assessment} لـ{patient} من {clinic} جاهز بعد ما الدكتور اعتمده.\n"
        "تقدروا تفتحوه من هنا: {link}\n"
        "هيطلب منكم تاريخ ميلاد الطفل، واللينك شغال {days} يوم."
    ),
    "assessment_report_file": (
        "تقرير {assessment} لـ{patient} من {clinic} جاهز بعد ما الدكتور اعتمده.\n"
        "التقرير في الملف المرفق — بيتفتح على الموبايل وتقدروا تطبعوه."
    ),
    "questionnaire_link": (
        "{clinic} بتطلب منكم تملوا استبيان «{questionnaire}» عن {first_name}.\n"
        "اللينك: {link}\n"
        "بيتملى مرة واحدة، وشغال {days} يوم. شكراً لوقتكم."
    ),
    "lab_result_doctor": (
        "{doctor}، نتيجة تحاليل {patient} من {clinic} جاهزة.\n"
        "اللينك: {link}\n"
        "هيطلب تاريخ ميلاد الطفل، وشغال {days} يوم."
    ),
    "rx_copy": (
        # No "د." in front of {doctor}: the name already arrives with its
        # title, and the two together read "د. Dr. منى حسن".
        "روشتة {patient} من {clinic} — {doctor}.\n"
        "تقدروا تفتحوها وتطبعوها من هنا: {link}\n"
        "سلامته وعافيته."
    ),
    "birthday": (
        "كل سنة و{patient} طيب! 🎉\n"
        "عيلة {clinic} بتتمنالكم يوم سعيد وصحة دايمة. 🎂"
    ),
    # The number is the point: it is what the family quotes when they call,
    # and what tells them this was written down rather than heard.
    "complaint_received": (
        "أهلاً {first_name}،\nكلامكم وصل لخدمة العملاء في {clinic} "
        "واتسجّل برقم {number}.\n"
        "هنتواصل معاكم خلال {hours} ساعة — ولو حبيتوا تسألوا، اذكروا الرقم ده."
    ),
    # The answer is customer service's own words about this case; the
    # wrapper only says which case and asks whether it settled it.
    "complaint_answered": (
        "بخصوص رقم {number} في {clinic}:\n{answer}\n\n"
        "يهمّنا نعرف: الرد ده حلّ اللي كان مضايقكم؟ قولولنا من هنا: {link}"
    ),
    "suggestion_decided": (
        "أهلاً {first_name}،\nشكراً على اقتراحكم لـ{clinic} (رقم {number}).\n{answer}"
    ),
    "complaint_invite": (
        "أهلاً {first_name}،\nلو عندكم شكوى أو اقتراح لـ{clinic}، تقدروا "
        "تكتبوه بنفسكم من هنا وهيوصل لخدمة العملاء على طول:\n{link}"
    ),
    "feedback": (
        "شكراً لزيارتكم {clinic} 🌟\n"
        "رأيكم يهمنا — قيّموا خدمتنا والدكتور {doctor} في أقل من دقيقة:\n{link}"
    ),
}

# Used when no active birthday template is configured.
DEFAULT_BIRTHDAY_BODY = (
    "كل سنة و{patient} طيب! 🎉\n"
    "عيلة {clinic} بتتمنالكم يوم سعيد وصحة دايمة. 🎂"
)


def _template_schedule(tpl, base=None):
    """Compute when a template's message should go out, from its delay + fixed
    hour settings. Returns a future datetime, or None for 'as soon as due'."""
    from datetime import datetime as _dt, timedelta as _td
    now = _dt.utcnow()
    at = base or now
    delay = (tpl.delay_days or 0, tpl.delay_hours or 0)
    if delay != (0, 0):
        at = at + _td(days=tpl.delay_days or 0, hours=tpl.delay_hours or 0)
    if tpl.send_hour is not None:
        at = at.replace(hour=max(0, min(23, tpl.send_hour)), minute=0,
                        second=0, microsecond=0)
        # If a fixed hour with no delay has already passed today, push to it
        # anyway (dispatch_due will pick it up); keep it simple and forward-only.
        if delay == (0, 0) and at < now:
            at = at + _td(days=1)
    return at if at > now else None


class MessageTemplate(db.Model):
    """Reusable CRM message template for occasions (birthdays, greetings…).

    Also holds the single canonical template for each managed notification
    type — the one place staff edit body/image and choose auto vs manual.
    ``is_system`` marks those canonical rows (seeded, one per type).
    """
    __tablename__ = "message_templates"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    occasion = db.Column(db.String(20), default="custom", nullable=False)
    body = db.Column(db.Text, nullable=False)
    # The same message written for a girl. Optional, and blank is the ordinary
    # answer — most templates need no second version. Arabic has no
    # gender-neutral second person, so one body forces either wrong grammar for
    # half the register or "طيب/طيبة" in the middle of a greeting. A second
    # column is the idiom this program already uses for `name`/`name_en` and
    # `title`/`title_en`, and it falls back the same way.
    body_female = db.Column(db.Text)
    image_url = db.Column(db.String(300))          # optional attached image
    send_mode = db.Column(db.String(10), default="manual", nullable=False)
    # Occasion campaigns (عيد الفطر، عيد الأم، ذكرى العيادة…): the date the
    # campaign fires, whether it recurs every year on the same Gregorian day
    # ("yearly") or is set by hand each time ("once" — Hijri events move ~11
    # days back a year, so their next date is entered manually), and the last
    # occasion date already queued (so a campaign is enqueued exactly once).
    occasion_date = db.Column(db.Date)
    repeat_rule = db.Column(db.String(10), default="once", nullable=False)
    last_enqueued_on = db.Column(db.Date)
    # Scheduling: delay after the trigger event (e.g. feedback N days/hours after
    # the visit) and/or a fixed hour-of-day to send (e.g. birthday at 10:00).
    delay_days = db.Column(db.Integer, default=0)
    delay_hours = db.Column(db.Integer, default=0)
    send_hour = db.Column(db.Integer)          # 0–23, or NULL for "as soon as due"
    is_system = db.Column(db.Boolean, default=False, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def body_for(self, gender=None):
        """The wording to send this patient.

        Falls back to ``body`` whenever the feminine version is blank, which
        is what lets the second box stay empty on every template that does not
        need one. A clinic that writes only the first keeps exactly the
        behaviour it had before this column existed.
        """
        if (gender or "").strip().lower() in ("female", "f", "أنثى"):
            alt = (self.body_female or "").strip()
            if alt:
                return alt
        return self.body

    def __repr__(self):
        return f"<MessageTemplate {self.name}>"


class MessageLog(db.Model):
    __tablename__ = "message_logs"

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=True, index=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id"), nullable=True)
    # The visit an after-care message belongs to (ب-٦), so the follow-up
    # reminder can read the follow-up again when it is due to go.
    visit_id = db.Column(db.Integer, db.ForeignKey("visits.id"), nullable=True, index=True)
    to_phone = db.Column(db.String(30))
    body = db.Column(db.Text, nullable=False)
    image_url = db.Column(db.String(300))
    provider = db.Column(db.String(20))
    # The provider's own id for this message ("wamid.…" on Meta). Without it a
    # delivery receipt cannot be matched to the row it belongs to, which is why
    # every message here was stuck at "the provider accepted it".
    provider_msg_id = db.Column(db.String(120), index=True)
    # The failed message this one is a second attempt at. A retry is a new
    # message rather than a rewritten one: flipping the old row back to
    # "scheduled" would erase the failure, and the failure is the record of
    # what happened. It also makes "already retried" a fact in the data rather
    # than something a button has to remember.
    retry_of = db.Column(db.Integer, db.ForeignKey("message_logs.id"),
                         nullable=True, index=True)
    direction = db.Column(db.String(3), default="out", nullable=False, index=True)
    status = db.Column(db.String(12), default="queued", nullable=False)
    link = db.Column(db.Text)
    error = db.Column(db.String(200))
    template_type = db.Column(db.String(30))          # which notification type
    # The values the message was made of (JSON), so on the Cloud API an
    # automatic one can leave as its type's approved template (§13).
    template_params = db.Column(db.Text)
    # How Meta bills it, stamped as it leaves through the Cloud API:
    # marketing / utility / utility_free / service (``utils/wa_costs``).
    billing = db.Column(db.String(14))
    # Which vaccine item a reminder was about. Without it the program can send
    # "your dose is due" and then have no way to answer "who did we tell?" when
    # the stock finally arrives — which is the whole of the call-back feature.
    vaccine_brand_id = db.Column(db.Integer, db.ForeignKey("vaccine_brands.id"),
                                 nullable=True, index=True)
    # The campaign template this message belongs to (occasion blasts) — lets
    # the campaign report count sent/pending/days per occasion.
    template_id = db.Column(db.Integer, db.ForeignKey("message_templates.id"),
                            nullable=True, index=True)
    scheduled_at = db.Column(db.DateTime, index=True)  # future send time (queued)
    sent_at = db.Column(db.DateTime)                    # when actually dispatched
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    # ``CONNECTHUB_PLAN.md`` stage two — the same log for every channel.
    # Empty is WhatsApp: every row written before other channels existed.
    channel = db.Column(db.String(16), index=True)
    # Who wrote, on a channel that gives no phone number (Messenger,
    # Instagram, Telegram): the thread is theirs (``c<id>``) until a person
    # links them to a child's file.
    contact_id = db.Column(db.Integer, db.ForeignKey("crm_contacts.id"),
                           nullable=True, index=True)
    # What kind of event this was when it is not an ordinary message: a
    # ``comment`` on a post (answered once, privately), the ``private_reply``
    # to one, or an ``echo`` — a reply the clinic typed in the platform's own
    # inbox, kept so the thread shows it.
    event = db.Column(db.String(16))
    # The comment a private reply answered.
    reply_to = db.Column(db.String(120), index=True)

    patient = db.relationship("Patient")
    creator = db.relationship("User")
    vaccine_brand = db.relationship("VaccineBrand")
    contact = db.relationship("Contact")

    @property
    def channel_key(self):
        return self.channel or "whatsapp"

    def __repr__(self):
        return f"<MessageLog to={self.to_phone} {self.status}>"


class QuickReply(db.Model):
    """A canned answer the front desk sends with one tap.

    Reception answers the same five questions all day — the address, the
    working hours, what a visit costs, when the next vaccine is due. Typing
    them out again each time is how replies get slow and inconsistent, and how
    a wrong price reaches a parent. These are written once, edited from inside
    the program, and inserted into the reply box (never sent behind the user's
    back — the words are still theirs to change before they go).
    """
    __tablename__ = "quick_replies"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(80), nullable=False)
    body = db.Column(db.Text, nullable=False)
    # Same {patient} / {clinic} tokens as every other template.
    sort_order = db.Column(db.Integer, default=100, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_system = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<QuickReply {self.title}>"


# Suggested starting set — created once on install, then the clinic's own.
DEFAULT_QUICK_REPLIES = [
    ("مواعيد العيادة",
     "أهلاً بحضرتك 👋\nمواعيد {clinic}: من السبت للخميس، ٤ م – ١٠ م.\nتحب نحجزلك إمتى؟", 10),
    ("تأكيد الحجز",
     "تمام، حجزنا لـ{patient} ✅\nلو حصل أي تغيير كلّمنا على نفس الرقم ده.", 20),
    ("سعر الكشف",
     "سعر الكشف في {clinic} هو … جنيه، والاستشارة خلال أسبوعين مجانية.\nتحب نحجزلك؟", 30),
    ("عنوان العيادة",
     "عنوان {clinic}: …\nلو تحب نبعتلك اللوكيشن على الخريطة قول لنا.", 40),
    ("موعد التطعيم",
     "تطعيم {patient} الجاي موعده …\nيُفضّل الحجز قبلها بيوم عشان نضمن التوفر.", 50),
    ("تعليمات بعد الزيارة",
     "سلامته يارب 🌿\nلو الحرارة زادت عن ٣٨٫٥ أو ظهر أي عرض جديد، كلّمنا فوراً.", 60),
]


class Conversation(db.Model):
    """Who owns a WhatsApp thread, and whether it still needs an answer.

    "Waiting" is read from the messages themselves — the patient spoke last —
    and that is right almost always. Almost: a thread whose last message is
    "شكراً" would sit in the work list forever. So a conversation can be marked
    done, with the time it was done, and a message arriving after that time
    re-opens it on its own. Nobody has to remember to un-close anything.

    Assignment is the other half: on a desk with three people, "someone will
    answer it" is how a message goes unanswered for two days.
    """
    __tablename__ = "conversations"

    id = db.Column(db.Integer, primary_key=True)
    # The same key the inbox groups by: "p<patient_id>", or the bare number.
    thread_key = db.Column(db.String(40), nullable=False, unique=True, index=True)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id"), nullable=True)
    phone = db.Column(db.String(30))

    assigned_to = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True,
                            index=True)
    assigned_at = db.Column(db.DateTime)
    # When the thread was last declared answered. Compared against the newest
    # inbound message rather than cleared, so it re-opens by itself.
    resolved_at = db.Column(db.DateTime, index=True)
    resolved_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    note = db.Column(db.String(255))
    # What the thread is about, when somebody has said so. "urgent" is the
    # one that changes the order of the list rather than only labelling it.
    topic = db.Column(db.String(16), index=True)
    # Who takes it (CONNECTHUB_PLAN.md م٥, ``utils/routing``): the person the
    # clinic's rules name when it only suggests; how the current holder got
    # it — "auto", "escalated", or nothing when a person handed it over; and
    # when it was last escalated, so one wait escalates once.
    suggested_to = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    assigned_by = db.Column(db.String(10))
    escalated_at = db.Column(db.DateTime)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow,
                           onupdate=datetime.utcnow, nullable=False)

    patient = db.relationship("Patient")
    assignee = db.relationship("User", foreign_keys=[assigned_to])
    suggested = db.relationship("User", foreign_keys=[suggested_to])
    resolver = db.relationship("User", foreign_keys=[resolved_by])

    def is_resolved_for(self, last_inbound_at):
        """Done, unless the patient has written since."""
        if self.resolved_at is None:
            return False
        return last_inbound_at is None or self.resolved_at >= last_inbound_at

    def __repr__(self):
        return f"<Conversation {self.thread_key}>"
