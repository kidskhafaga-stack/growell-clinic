"""The quick survey on WhatsApp: one question, three buttons (the owner,
28 Dec 2026: «يطلع لهم زراير وهم يدوسوا عليها … سؤالين أو ٣ بالكتير»).

1. After the visit the family gets the clinic's approved template
   ``feedback_quick`` (``wa_meta_templates``): «إزاي كانت زيارة …؟» with
   «ممتاز» / «كويس» / «مش كويس». One tap is the rating.
2. The tap opens WhatsApp's 24 hours, so the second question is free: what
   they liked most, or what to make better — three buttons again.
3. Then a thank-you. A family that said «ممتاز» is offered the clinic's
   Google page; the long survey is offered to whom the clinic chose (first
   visit only, by default); «مش كويس» goes to the inbox as a complaint
   (``complaints.raise_from_feedback``), the same as a low score on the page.
   «حاجة تانية» asks them to write it, and the next thing they write is kept
   as the survey's comment.

Off unless the clinic turns it on (``survey_quick``) and Meta approved the
template; until then the survey goes the way it always did.
"""
import json
from datetime import datetime, timedelta

from app.models import Feedback, Setting

SETTING = "survey_quick"          # "on" / "off"
LONG = "survey_quick_long"        # "first" / "all" / "never"
LONG_CHOICES = ("first", "all", "never")
KIND = "feedback_quick"
OPEN_DAYS = 2

BEST = (("fbq_doctor", "الدكتور 👨‍⚕️"), ("fbq_staff", "الاستقبال والتمريض"), ("fbq_place", "المكان والنضافة"))
BETTER = (("fbq_wait", "وقت الانتظار ⏱"), ("fbq_desk", "الاستقبال"), ("fbq_other", "حاجة تانية ✍️"))
# What a «make better» tap says in the survey's own words (``feedback.CONCERNS``).
CONCERN_OF = {"fbq_wait": "service:waiting", "fbq_desk": "service:reception"}


def long_choice():
    value = (Setting.get(LONG, "first") or "first").strip()
    return value if value in LONG_CHOICES else "first"


def active():
    """Whether the survey after a visit goes as the quick question."""
    from app.utils import wa_meta_templates as wmt
    from app.utils import whatsapp as wa

    if (Setting.get(SETTING, "off") or "off") != "on":
        return False
    if wa.resolve_provider(wa.get_config(), "feedback") != "cloud_api":
        return False
    return wmt.approved(KIND) is not None


def _answers(fb):
    from app.utils import survey_flow
    return survey_flow.answers_of(fb)


def _set_quick(fb, **values):
    data = _answers(fb)
    quick = dict(data.get("quick") or {})
    quick.update(values)
    data["quick"] = quick
    fb.answers = json.dumps(data, ensure_ascii=False)
    return quick


def _clinic():
    return (Setting.get("clinic_name_ar") or Setting.get("clinic_name") or "").strip()


def ask(fb, patient, doctor=None, user_id=None, lang="ar", scheduled_at=None):
    """Send the quick question for survey ``fb``. Returns the MessageLog."""
    from app.utils import wa_meta_templates as wmt
    from app.utils import whatsapp as wa

    body = wa.render(wmt.BUILT_IN[KIND], {
        "patient": patient.display_name(lang) if patient else "",
        "clinic": _clinic() or "العيادة",
    }).strip()
    _set_quick(fb, step="asked")
    return wa.send(body, patient.contact_phone, patient_id=patient.id, user_id=user_id,
                   template_type=KIND, scheduled_at=scheduled_at)


def _open_survey(pids, step):
    since = datetime.utcnow() - timedelta(days=OPEN_DAYS)
    rows = (Feedback.query
            .filter(Feedback.patient_id.in_(pids), Feedback.created_at >= since,
                    Feedback.answers.like('%"quick"%'))
            .order_by(Feedback.created_at.desc()).limit(5).all())
    for fb in rows:
        if (_answers(fb).get("quick") or {}).get("step") == step:
            return fb
    return None


def _first_visit(patient_id):
    from app.models import Visit
    return Visit.query.filter_by(patient_id=patient_id).count() <= 1


def on_reply(patients, item):
    """Take a family's tap (or the comment after «حاجة تانية»). Returns True
    when the message was an answer to the quick survey."""
    from app.utils import whatsapp as wa

    if not patients:
        return False
    pids = [p.id for p in patients]
    button = (item.get("button_id") or "").strip()
    phone = item.get("from_phone")
    if button.startswith("rate_"):
        fb = _open_survey(pids, "asked")
        try:
            rating = int(button[5:])
        except ValueError:
            return False
        if fb is None or not 1 <= rating <= 5:
            return False
        fb.service_rating = fb.doctor_rating = rating
        fb.status, fb.submitted_at = "submitted", datetime.utcnow()
        _set_quick(fb, step="q2", overall=rating)
        if rating >= 5:
            text, buttons = "يسعدنا جداً 🌟 إيه أكتر حاجة عجبتك؟", BEST
        else:
            text, buttons = "شكراً لصراحتك 🙏 إيه أكتر حاجة نحسّنها؟", BETTER
        wa.send_buttons(text, phone, buttons, patient_id=fb.patient_id, template_type="feedback_reply")
        if rating <= 2:
            _raise(fb)
        return True
    if button.startswith("fbq_"):
        fb = _open_survey(pids, "q2")
        if fb is None:
            return False
        quick = _set_quick(fb, q2=button, step="comment" if button == "fbq_other" else "done")
        if button in CONCERN_OF:
            have = [c for c in (fb.concerns or "").split(",") if c]
            if CONCERN_OF[button] not in have:
                have.append(CONCERN_OF[button])
            fb.concerns = ",".join(have)[:255]
        if button == "fbq_other":
            wa.send("اكتبلنا في رسالة إيه اللي حصل، وهنقراها بنفسنا 💚", phone,
                    patient_id=fb.patient_id, template_type="feedback_reply", ignore_window=True)
            return True
        wa.send(_thanks(fb, quick), phone, patient_id=fb.patient_id, template_type="feedback_reply", ignore_window=True)
        return True
    text = (item.get("text") or "").strip()
    if text and not item.get("button_id"):
        fb = _open_survey(pids, "comment")
        if fb is None:
            return False
        fb.comment = text[:1000]
        quick = _set_quick(fb, step="done")
        wa.send(_thanks(fb, quick), phone, patient_id=fb.patient_id, template_type="feedback_reply", ignore_window=True)
        if (quick.get("overall") or 5) <= 2:
            _raise(fb)
        return True
    return False


def _thanks(fb, quick):
    """The last message: thanks, and what the clinic offers next."""
    from app.utils.feedback import survey_link

    lines = ["شكراً ليك 💚 رأيك وصل للدكتور والفريق."]
    overall = quick.get("overall") or 0
    review = (Setting.get("survey_review_url") or "").strip()
    if overall >= 5 and review:
        lines.append(f"ولو عندك ثانية، قيّمنا على جوجل ⭐\n{review}")
    choice = long_choice()
    if choice == "all" or (choice == "first" and fb.patient_id and _first_visit(fb.patient_id)):
        link = survey_link(fb, fb.patient, for_message=False)
        if link:
            _set_quick(fb, long=True)
            lines.append(f"ولو حابب تقولنا أكتر، الاستبيان الكامل (دقيقتين):\n{link}")
    if overall and overall <= 2:
        lines.append("وهنتواصل معاك نعرف إيه اللي ضايقك.")
    return "\n\n".join(lines)


def _raise(fb):
    """«مش كويس» into the inbox as a complaint — once per survey: the comment
    written after it arrives in the same conversation by itself."""
    if (_answers(fb).get("quick") or {}).get("raised"):
        return
    _set_quick(fb, raised=True)
    try:
        from app.utils.complaints import raise_from_feedback
        raise_from_feedback(fb, "ar")
    except Exception:  # noqa: BLE001 — a complaint never breaks the reply
        pass
