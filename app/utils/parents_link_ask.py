"""«بوابة الأهل» on WhatsApp — the family asks, the program answers
(PARENTS_ONLINE_PLAN.md أ-١٨).

A parent presses «اطلب رابط صفحتك» on the clinic's website (or just writes
«بوابة الأهل»). The message reaches the program like any other; this file
notices it and:

* «تلقائي» and the number is a parent's number on exactly one family's file:
  the family's page is sent at once to that same number, with how to open it
  and how to keep it on the phone like an app.
* «بموافقة», or the number is not on file, or anything else stands in the
  way: the ask waits on «طلبات الأهل» (and in the bell) for a person, and the
  family is told it arrived.

Off until the clinic turns it on. The link goes only to a number already on
the child's file, and a number is shown in a message by its first three
digits only: the last four open the page.
"""
import re
from datetime import datetime, timedelta

from app.extensions import db
from app.utils.whatsapp import normalize_phone

MODE_KEY = "parents_link_ask_mode"
MODES = ("off", "auto", "approve")

#: What a family may write. Compared after :func:`_norm`, so «بوابة الاهل»,
#: «بوابه الأهل 🙏» and «Parents portal» all count; a sentence that merely
#: contains the words does not, unless it also asks for the link (below).
WORDS = ("بوابة الأهل", "صفحة الأهل", "رابط صفحة الأهل", "رابط الصفحة", "لينك الصفحة",
         "parents portal", "parent portal", "portal")

#: One answer per number in this long — a second «بوابة الأهل» a minute
#: later is the same ask, not a new one.
QUIET = timedelta(minutes=30)

_MARKS = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")


def _norm(text):
    s = _MARKS.sub("", (text or "").strip().lower())
    s = (s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
          .replace("ة", "ه").replace("ى", "ي"))
    s = re.sub(r"[^\w\s]", " ", s)          # punctuation and emoji
    return re.sub(r"\s+", " ", s).strip()


_KEYS = {_norm(w) for w in WORDS}


#: The sentence the website's button writes for the family (the owner, 28
#: Dec: «ماتبقاش مكتوبة كلمة بوابة الأهل بس» — a polite message, not two words).
SITE_MESSAGE = {
    "ar": "السلام عليكم 🌷 من فضلكم ابعتولي رابط بوابة الأهل لملف طفلي على الرقم ده. شكراً",
    "en": "Hello 🌷 Please send me the link to my child's page on the parents' portal, to this number. Thank you",
}

#: A longer message counts when it names the portal *and* asks for it: «من
#: فضلكم ابعتولي رابط بوابة الأهل». «بوابة الأهل مش بتفتح معايا» names it and
#: asks for nothing — that one is for a person.
_PORTAL = tuple(_norm(w) for w in ("بوابة الأهل", "صفحة الأهل", "صفحة طفلي", "parents portal",
                                    "parents' portal", "child's page"))
_ASKING = tuple(_norm(w) for w in ("رابط", "لينك", "ابعت", "ابعتو", "ابعتولي", "ابعتلي", "ارسال",
                                    "ارسلو", "ارسل", "عايز", "عايزه", "محتاج", "محتاجه", "نرجو",
                                    "ممكن", "link", "send"))


def is_ask(text):
    if not text:
        return False
    norm = _norm(text)
    if len(text) <= 60 and norm in _KEYS:
        return True
    if len(text) > 200:
        return False
    words = set(norm.split())
    return (any(p in norm for p in _PORTAL)
            and any((w in words) if " " not in w else (w in norm) for w in _ASKING))


def mode():
    from app.models import Setting

    m = (Setting.get(MODE_KEY) or "").strip()
    return m if m in MODES else "off"


def save(value):
    from app.models import Setting

    Setting.set(MODE_KEY, value if value in MODES else "off")


def mask(phone):
    """«010•••••••» — the first three digits only. The last four are what
    opens the page, so they never appear in a message."""
    from app.utils import parents_crypto as pc

    d = pc.digits(phone)
    if d.startswith("20") and len(d) == 12:     # 2010… → 010…
        d = "0" + d[2:]
    if len(d) < 7:
        return "•" * len(d)
    return "\u2066" + d[:3] + "•" * (len(d) - 3) + "\u2069"


def families_for(phone):
    """The families whose parents have this number (main or second)."""
    from app.models import Family, Parent

    target = normalize_phone(phone)
    if not target:
        return []
    ids = set()
    for p in Parent.query.filter(db.or_(Parent.phone.isnot(None), Parent.phone_alt.isnot(None))).all():
        if p.family_id and target in (normalize_phone(p.phone or ""), normalize_phone(p.phone_alt or "")):
            ids.add(p.family_id)
    return Family.query.filter(Family.id.in_(ids)).order_by(Family.id).all() if ids else []


def _lang(text):
    return "ar" if re.search("[\u0600-\u06ff]", text or "") else "en"


def _clinic(lang):
    from app.models import Setting

    return ((Setting.get("clinic_name_ar") if lang == "ar" else None)
            or Setting.get("clinic_name") or "")


SAVE_STEPS = {
    "ar": ("📲 احفظوها على الموبايل زي التطبيق:\n"
           "• آيفون: افتحوها من Safari ← زرار المشاركة ⬆ ← «إضافة إلى الشاشة الرئيسية».\n"
           "• أندرويد: افتحوها من Chrome ← ⋮ ← «تثبيت التطبيق» أو «إضافة إلى الشاشة الرئيسية»."),
    "en": ("📲 Keep it on your phone like an app:\n"
           "• iPhone: open it in Safari → Share ⬆ → «Add to Home Screen».\n"
           "• Android: open it in Chrome → ⋮ → «Install app» or «Add to Home screen»."),
}


def link_message(family, page, phone, lang="ar"):
    """The family page's own message (link and how to open it), then whose
    number it went to — masked — and how to keep it on the phone."""
    from app.utils import parents_pages as pp

    head = pp.family_whatsapp_text(family, page, lang)
    to = (f"اتبعت على رقمكم المسجّل عندنا {mask(phone)}." if lang == "ar"
          else f"Sent to your number on file {mask(phone)}.")
    return f"{head}\n{to}\n\n{SAVE_STEPS[lang]}"


def ack_message(on_file, lang="ar"):
    clinic = _clinic(lang)
    if lang == "ar":
        if on_file:
            return (f"وصل طلبكم لصفحة الأهل في {clinic} 👍\n"
                    "هنبعتلكم الرابط على رقمكم المسجّل عندنا بعد مراجعة العيادة.")
        return (f"وصل طلبكم لصفحة الأهل في {clinic}.\n"
                "الرقم ده مش مسجّل في ملف أي طفل عندنا. ابعتولنا اسم الطفل وتاريخ ميلاده، "
                "والاستقبال هيراجع ويبعت الرابط على الرقم المسجّل في ملفه.")
    if on_file:
        return (f"Your request for the parents' page at {clinic} arrived 👍\n"
                "We will send the link to your number on file once the clinic has checked it.")
    return (f"Your request for the parents' page at {clinic} arrived.\n"
            "This number is not on any child's file here. Send us the child's name and date of birth, "
            "and reception will send the link to the number on the file.")


def _send(body, phone, patient_id=None, user_id=None):
    from app.utils import whatsapp as wa

    return wa.send(body, phone, patient_id=patient_id, user_id=user_id,
                   template_type="parents_link", ignore_window=True)


def _can_answer():
    """An answer nobody has to press: automatic WhatsApp sending. In manual
    mode every message is a link a person clicks — nobody is there."""
    from app.utils import whatsapp as wa

    return wa.resolve_provider(wa.get_config(), "parents_link") != "web"


class AskError(ValueError):
    """Why a link could not be sent (an i18n key's last part)."""


def send_link(ask, user=None):
    """Put the family's page up (or refresh it) and send it to the number
    that asked. Returns the MessageLog. Raises :class:`AskError`."""
    from app.models import ActivityLog
    from app.utils import parents_outside as po
    from app.utils import parents_pages as pp

    if ask.family is None:
        raise AskError("not_on_file")
    if normalize_phone(ask.phone) not in {normalize_phone(d) for d, _ in pp.family_phones(ask.family)}:
        raise AskError("not_on_file")             # the number left the file since
    try:
        # The clinic may show on the family page only children whose own page
        # is up (``family_mode`` «live»): the parent asked, so those pages go
        # up now — never a child reception took off the page.
        for kid, why in pp.family_children(ask.family):
            if why == "no_page":
                pp.publish(kid, user)
        page = pp.publish_family(ask.family, user)
    except pp.NoChildren:
        raise AskError("no_children") from None
    except (pp.NoNumber, po.OutsideError):
        raise AskError("outside") from None
    log = _send(link_message(ask.family, page, ask.phone, ask.lang), ask.phone,
                patient_id=ask.patient_id, user_id=getattr(user, "id", None))
    ask.status, ask.done_at = "sent", datetime.utcnow()
    ask.done_by = getattr(user, "id", None)
    ask.auto = user is None
    ask.message_log_id = getattr(log, "id", None)
    ActivityLog.record("parents_link.sent", user_id=getattr(user, "id", None), entity="family",
                       entity_id=ask.family_id, detail=f"ask {ask.id} {'auto' if user is None else 'by hand'}")
    return log


def close(ask, user):
    from app.models import ActivityLog

    ask.status, ask.done_at, ask.done_by = "closed", datetime.utcnow(), user.id
    ActivityLog.record("parents_link.closed", user_id=user.id, entity="parent_link_ask", entity_id=ask.id)


def rematch(ask):
    """Look the number up again — after reception put it on a file."""
    fams = families_for(ask.phone)
    ask.family_id = fams[0].id if len(fams) == 1 else None
    ask.why = None if len(fams) == 1 else ("two_families" if fams else "not_on_file")
    return ask


def handle(log):
    """Called for every message that arrives. ``None`` when it is not an ask
    (or the clinic has this off); otherwise the :class:`ParentLinkAsk`. The
    caller does not send the away reply when this answered. Never raises."""
    from app.models import ParentLinkAsk
    from app.utils import parents_outside as po

    try:
        if log is None or not is_ask(log.body) or mode() == "off" or not po.configured():
            return None
        recent = (ParentLinkAsk.query.filter(ParentLinkAsk.phone == log.to_phone,
                                             ParentLinkAsk.asked_at > datetime.utcnow() - QUIET)
                  .first())
        if recent is not None:
            return recent
        fams = families_for(log.to_phone)
        ask = ParentLinkAsk(phone=log.to_phone, patient_id=log.patient_id, lang=_lang(log.body),
                            family_id=fams[0].id if len(fams) == 1 else None)
        db.session.add(ask)
        db.session.flush()
        answer = _can_answer()
        if len(fams) != 1:
            ask.why = "two_families" if fams else "not_on_file"
        elif mode() != "auto":
            ask.why = "approve"
        elif not answer:
            ask.why = "manual"
        else:
            try:
                send_link(ask)
                return ask
            except AskError as err:
                ask.why = str(err)
        if answer:
            try:
                _send(ack_message(bool(fams), ask.lang), log.to_phone, patient_id=log.patient_id)
            except Exception:  # noqa: BLE001 — the ask is kept; the answer is a courtesy
                pass
        return ask
    except Exception:  # noqa: BLE001 — never cost the clinic the message itself
        import logging
        logging.getLogger(__name__).exception("parents link ask")
        return None


def waiting():
    from app.models import ParentLinkAsk

    return (ParentLinkAsk.query.filter_by(status="new")
            .order_by(ParentLinkAsk.asked_at.desc()).limit(200).all())


def waiting_count():
    from app.models import ParentLinkAsk

    return ParentLinkAsk.query.filter_by(status="new").count()
