"""«رسائل الأطباء»: a doctor's own message, read as time off.

«الدكتور بعت تليفون العيادة انا معتذر يوم كذا ويوم كذا ويوم كذا، فهو
يستوعب الرسايل ويشوف الرقم الدكتور ده متسجل مع فلان فلان، فيبعت … معتذر»
(the owner, 28 Dec 2026).

When it is switched on (off by default), a message that reaches the clinic's
WhatsApp from the number of a doctor in the program, and that says they will
not be there, is read for its days and times:

1. by the program's own rules first — today / tomorrow / the day after, the
   names of the weekdays, «5/1», «5 يناير», «من … لحد …», «الساعة 5 لـ 8»;
2. only when the rules found no day, and the clinic has an AI set up, by the
   AI — which is given the message and today's date and nothing else.

What was read is a **suggestion** (``DoctorNote``). It goes to the bell and to
«رسائل الأطباء», where a person checks each day and presses save: that is
the ordinary time-off form, with everything the clinic set it to do after —
the apology to the booked families included (``utils/apology``). Nothing is
written into the schedule and nobody is told until then: the AI suggests, a
person confirms.
"""
import json
import re
from datetime import date, datetime, time, timedelta

from app.extensions import db
from app.models import DoctorNote, DoctorSchedule, Setting, User

MODE_KEY = "doctor_note_mode"
FEATURE = "doctor_note"
#: Days further ahead than this are not read: «يوم 5» is this month or the
#: next, not next year, and a slip of the AI cannot book off a whole season.
AHEAD_DAYS = 120

# ---------------------------------------------------------------- the words

_MARKS = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_EASTERN = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _norm(text):
    s = _MARKS.sub("", (text or "").lower()).translate(_EASTERN)
    s = (s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
          .replace("ة", "ه").replace("ى", "ي").replace("ـ", ""))
    s = re.sub(r"[،,؛;!?؟()\[\]\"«»]", " ", s)
    # «لـ8», «من5», «5م»: a letter against a number is two words.
    s = re.sub(r"([\u0600-\u06FF])(\d)", r"\1 \2", s)
    s = re.sub(r"(\d)([\u0600-\u06FF])", r"\1 \2", s)
    # «والاتنين», «وبكرة», «ويوم»: «و» stuck to a word is «and».
    s = re.sub(r"(?<![\u0600-\u06FF])و(?=(?:ال|يوم|بكر|بعد|من|لحد|النهارد))", "و ", s)
    # «للاتنين» is «ل الاتنين».
    s = re.sub(r"(?<![\u0600-\u06FF])لل(?=[\u0600-\u06FF]{3})", "ل ال", s)
    return re.sub(r"\s+", " ", s).strip()


#: Said by a doctor who will not be there. Written as the owner's staff write
#: them; compared after ``_norm``.
AWAY = (
    "معتذر", "معتذره", "اعتذر", "اعتذار", "بعتذر", "هعتذر",
    "مش هقدر", "مش هاقدر", "مش هينفع", "مش هاجي", "مش هجي", "مش جاي", "مش هكون",
    "مش هبقي", "مش موجود", "مش هتواجد", "مش هنزل", "مش هعرف اجي",
    "اجازه", "في اجازه", "مسافر", "مسافره", "الغي العياده", "الغوا", "الغاء العياده",
    "اقفلوا", "قفلوا العياده", "هتاخر", "هتأخر", "متاخر",
    "sorry", "cancel", "day off", "off tomorrow", "off today", "on leave", "not coming",
    "can't come", "cant come", "won't be", "wont be", "unavailable", "away",
)
_AWAY = tuple(_norm(w) for w in AWAY)

_WEEKDAYS = {  # Python's weekday(): Monday = 0
    "الاتنين": 0, "الاثنين": 0, "monday": 0,
    "التلات": 1, "الثلاثاء": 1, "الثلاثا": 1, "التلاتاء": 1, "tuesday": 1,
    "الاربع": 2, "الاربعاء": 2, "الاربعا": 2, "wednesday": 2,
    "الخميس": 3, "thursday": 3,
    "الجمعه": 4, "friday": 4,
    "السبت": 5, "saturday": 5,
    "الاحد": 6, "الحد": 6, "sunday": 6,
}
_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "ابريل": 4, "مايو": 5, "يونيو": 6, "يونيه": 6,
    "يوليو": 7, "يوليه": 7, "اغسطس": 8, "سبتمبر": 9, "اكتوبر": 10, "نوفمبر": 11,
    "ديسمبر": 12, "january": 1, "february": 2, "march": 3, "april": 4, "may": 5,
    "june": 6, "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_PM = ("م", "مساء", "مساءا", "بالليل", "باليل", "المغرب", "العصر", "الضهر", "الظهر", "pm", "p.m")
_AM = ("ص", "صباحا", "الصبح", "بالصبح", "am", "a.m")
_TO = r"(?:لحد|لغايه|الي|حتي|ل|to|till|until|through|-|–)"
_MARK = r"(?:\s*(" + "|".join(sorted((re.escape(w) for w in _PM + _AM), key=len, reverse=True)) + r")\b)?"
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DAYNAME = "|".join(sorted(_WEEKDAYS, key=len, reverse=True))
_NEXT = r"(?:\s+(?:الجاي|الجايه|اللي جاي|اللي جايه|next|ده|دي|this))?"


def looks_away(text):
    """Do the words say the doctor will not be there? A short word has to
    stand alone («off», «away»); a longer one may carry an ending
    («معتذرين», «اجازتي» is not in the list on purpose — too common)."""
    s = f" {_norm(text)} "
    return any((f" {w} " in s) if len(w) <= 4 else (f" {w}" in s) for w in _AWAY)


# ------------------------------------------------------------------ days

def _in_range(d, today):
    return d is not None and today <= d <= today + timedelta(days=AHEAD_DAYS)


def _on(day_, month, year, today):
    """A day and month as the doctor wrote them: this year, or next year when
    that day has already gone by («5/1» written on 28 December)."""
    try:
        if year:
            year = int(year)
            year = year + 2000 if year < 100 else year
            d = date(year, int(month), int(day_))
            return d if _in_range(d, today) else None
        d = date(today.year, int(month), int(day_))
        if d < today:
            d = date(today.year + 1, int(month), int(day_))
        return d if _in_range(d, today) else None
    except ValueError:
        return None


def _day_of_month(n, today):
    """«يوم 5»: the 5th of this month, or of next month once it has passed."""
    try:
        d = date(today.year, today.month, int(n))
    except ValueError:
        d = None
    if d is None or d < today:
        y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
        try:
            d = date(y, m, int(n))
        except ValueError:
            return None
    return d if _in_range(d, today) else None


def _weekday(name, this, today):
    """«السبت» is the coming Saturday. Said on a Saturday it is next week's —
    a doctor away today says «النهارده» — unless they wrote «السبت ده»."""
    wd = _WEEKDAYS[name]
    delta = (wd - today.weekday()) % 7
    if delta == 0 and not this:
        delta = 7
    return today + timedelta(days=delta)


_PATTERNS = (
    # «من 5 لـ 8 يناير»
    ("mrange", re.compile(r"(?:من\s*)?\b(\d{1,2})\s*" + _TO + r"\s*(\d{1,2})\s*(?:من\s*)?(" + _MONTH + r")\b")),
    # «5 يناير», «5 من يناير»
    ("month", re.compile(r"\b(\d{1,2})\s*(?:من\s*)?(" + _MONTH + r")\b(?:\s*(\d{4}))?")),
    # «5/1», «5-1-2027», «5.1»
    ("num", re.compile(r"\b(\d{1,2})\s*[/.\-]\s*(\d{1,2})(?:\s*[/.\-]\s*(\d{2,4}))?\b")),
    # «يوم 5»
    ("dom", re.compile(r"(?:يوم|day)\s+(\d{1,2})\b(?!\s*[/.:\-])")),
    ("after2", re.compile(r"بعد\s+بكر[ها]|day after tomorrow")),
    ("tomorrow", re.compile(r"\bبكر[ها]\b|\bغدا\b|\btomorrow\b")),
    # «اليوم» but not «كل اليوم» / «طول اليوم» (the whole day).
    ("today", re.compile(r"\bالنهارده\b|\bالنهاردا\b|\bانهارده\b|(?<!كل )(?<!طول )\bاليوم\b|\btoday\b|\btonight\b")),
    ("wday", re.compile(r"\b(" + _DAYNAME + r")\b" + _NEXT)),
)


def _days_in(s, today):
    """``[(start, end, first, last)]`` in the order they are written."""
    found, taken = [], []

    def free(a, b):
        return all(b <= x or a >= y for x, y in taken)

    for kind, rx in _PATTERNS:
        for m in rx.finditer(s):
            a, b = m.span()
            if not free(a, b):
                continue
            first = last = None
            tag = kind
            if kind == "mrange":
                month = _MONTHS[m.group(3)]
                first, last = _on(m.group(1), month, None, today), _on(m.group(2), month, None, today)
                if first and last and last < first:
                    first = last = None
            elif kind == "month":
                first = _on(m.group(1), _MONTHS[m.group(2)], m.group(3), today)
            elif kind == "num":
                # «الساعة 5-8» is hours, not the 5th of August.
                if "الساعه" in s[max(0, a - 12):a] or re.match(r"\s*(?:" + "|".join(map(re.escape, _PM + _AM)) + r")\b", s[b:]):
                    continue
                first = _on(m.group(1), m.group(2), m.group(3), today)
            elif kind == "dom":
                first = _day_of_month(m.group(1), today)
            elif kind == "after2":
                first = today + timedelta(days=2)
            elif kind == "tomorrow":
                first = today + timedelta(days=1)
            elif kind == "today":
                first = today
            elif kind == "wday":
                tail = m.group(0)[len(m.group(1)):].strip()
                this = tail in ("ده", "دي", "this")
                first = _weekday(m.group(1), this, today)
                if this:
                    tag = "wday_this"
            if first is None:
                continue
            taken.append((a, b))
            found.append((a, b, first, last or first, tag))
    found.sort()
    # Weekdays written together are read in order: «معتذر السبت والاتنين»
    # sent on a Saturday is next Saturday and the Monday after it, not this
    # Monday before it (the screenshot, 2 Jan 2027). Each plain weekday falls
    # after the weekday before it in the same message.
    prev = None
    for n, (a, b, f, la, kind) in enumerate(found):
        if kind == "wday" and prev is not None and f <= prev:
            f = la = f + timedelta(days=7 * ((prev - f).days // 7 + 1))
            found[n] = (a, b, f, la, kind)
        prev = f if kind in ("wday", "wday_this") else prev
    found = [x[:4] for x in found]
    # «من الأحد لحد الخميس», «من بكرة لـ السبت»: two days joined by «لحد» are
    # one stretch.
    out, i = [], 0
    while i < len(found):
        a, b, f, la = found[i]
        if i + 1 < len(found):
            a2, b2, f2, l2 = found[i + 1]
            between = re.sub(r"\b(?:يوم|ال)\b", " ", s[b:a2]).strip()
            if re.fullmatch(_TO, between) and l2 >= f:
                out.append((a, b2, f, l2))
                i += 2
                continue
        out.append((a, b, f, la))
        i += 1
    return out


# ------------------------------------------------------------------ times

_RANGE_T = re.compile(
    r"(?:من\s*)?(?:(الساعه)\s*)?\b(\d{1,2})(?::(\d{2}))?" + _MARK + r"\s*" + _TO
    + r"\s*(?:الساعه\s*)?\b(\d{1,2})(?::(\d{2}))?" + _MARK)
_AFTER_T = re.compile(r"(?:بعد|من بعد|after|from)\s+(?:الساعه\s*)?\b(\d{1,2})(?::(\d{2}))?" + _MARK)
_UNTIL_T = re.compile(r"(?:لحد|لغايه|حتي|قبل|until|till|before)\s+(?:الساعه\s*)?\b(\d{1,2})(?::(\d{2}))?" + _MARK)


def _windows(doctor_id, day):
    rows = DoctorSchedule.query.filter_by(doctor_id=doctor_id, weekday=day.weekday(),
                                          is_active=True).all()
    return [(r.start_time, r.end_time) for r in rows
            if (r.start_date is None or r.start_date <= day) and (r.end_date is None or r.end_date >= day)]


def _clock(h, mm, mark, doctor_id, day):
    """An hour as the doctor wrote it. «5» alone is whichever of 5:00 and
    17:00 falls inside their hours that day; evening when neither does."""
    h, mm = int(h), int(mm or 0)
    if h > 23 or mm > 59:
        return None
    if mark in _PM and h < 12:
        h += 12
    elif mark in _AM and h == 12:
        h = 0
    elif not mark and h < 12:
        wins = _windows(doctor_id, day)

        def inside(x):
            return any(s <= time(x % 24, mm) <= e for s, e in wins)
        if not inside(h) and (inside(h + 12) or not wins):
            h += 12 if h + 12 < 24 else 0
    return time(h % 24, mm)


def _times(s, doctor_id, day):
    """``(start, end)`` for part of a day, or ``(None, None)`` for all of it.
    A number counts as an hour only beside «الساعة», «ص/م», «:» or «بعد/لحد»,
    so «من 5 لـ 8 يناير» stays days."""
    m = _RANGE_T.search(s)
    if m and (m.group(1) or m.group(3) or m.group(4) or m.group(6) or m.group(7)):
        a = _clock(m.group(2), m.group(3), m.group(4) or m.group(7), doctor_id, day)
        b = _clock(m.group(5), m.group(6), m.group(7) or m.group(4), doctor_id, day)
        if a and b and a < b:
            return a, b
    wins = _windows(doctor_id, day)
    if not wins:
        return None, None
    start, end = min(w[0] for w in wins), max(w[1] for w in wins)
    m = _AFTER_T.search(s)
    if m:
        a = _clock(m.group(1), m.group(2), m.group(3), doctor_id, day)
        if a and start < a < end:
            return a, end
    m = _UNTIL_T.search(s)
    if m and ("الساعه" in m.group(0) or m.group(2) or m.group(3) or "هتاخر" in s or "متاخر" in s):
        b = _clock(m.group(1), m.group(2), m.group(3), doctor_id, day)
        if b and start < b < end:
            return start, b
    return None, None


# ---------------------------------------------------------------- reading

def _period(first, last, start=None, end=None):
    return {"first": first.isoformat(), "last": last.isoformat(),
            "start": start.strftime("%H:%M") if start else None,
            "end": end.strftime("%H:%M") if end else None, "done": False}


def read(text, doctor_id, today=None):
    """The days (and hours) a message names, by the program's own rules:
    ``[{"first", "last", "start", "end", "done"}]``."""
    from app.utils.clock import local_today
    today = today or local_today()
    s = _norm(text)
    spans = _days_in(s, today)
    out = []
    for _a, _b, first, last in spans:
        start = end = None
        if first == last or len(spans) == 1:
            start, end = _times(s, doctor_id, first)
        if start and end and last != first:
            # Part of a day is one day at a time (the time-off form says so).
            d = first
            while d <= last:
                out.append(_period(d, d, start, end))
                d += timedelta(days=1)
            continue
        out.append(_period(first, last, start, end))
    return out


_PROMPT = (
    "You read one WhatsApp message a doctor sent to their clinic, saying they "
    "will not be there. Today is {today} ({weekday}). Answer ONLY with JSON: "
    '{{"periods": [{{"first": "YYYY-MM-DD", "last": "YYYY-MM-DD", "start": "HH:MM" or null, '
    '"end": "HH:MM" or null}}]}}. One item per stretch of days; start/end only when the '
    "message gives hours (24-hour clock), otherwise null for the whole day. If the message "
    "names no day you are sure of, answer {{\"periods\": []}}. Never guess a day."
)


def read_with_ai(text, today=None):
    """The AI's reading, checked: days between today and ``AHEAD_DAYS`` on,
    last not before first, hours only as a pair in order. ``[]`` when the AI
    is not set up, fails, or is not sure."""
    from app.utils import ai
    from app.utils.clock import local_today
    today = today or local_today()
    if not ai.is_ready():
        return []
    res = ai.chat([{"role": "user", "content": text[:1500]}],
                  system=_PROMPT.format(today=today.isoformat(), weekday=today.strftime("%A")),
                  feature=FEATURE)
    if not res.get("ok"):
        return []
    raw = res.get("text") or ""
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        items = json.loads(m.group(0)).get("periods") if m else []
    except (ValueError, AttributeError):
        return []
    out = []
    for it in (items or [])[:10]:
        try:
            first = date.fromisoformat(str(it.get("first")))
            last = date.fromisoformat(str(it.get("last") or it.get("first")))
        except (TypeError, ValueError, AttributeError):
            continue
        if not (_in_range(first, today) and _in_range(last, today)) or last < first:
            continue
        start = end = None
        try:
            if it.get("start") and it.get("end"):
                start = datetime.strptime(str(it["start"]), "%H:%M").time()
                end = datetime.strptime(str(it["end"]), "%H:%M").time()
                if start >= end or first != last:
                    start = end = None
        except ValueError:
            start = end = None
        out.append(_period(first, last, start, end))
    return out


# ------------------------------------------------------------ the messages

def enabled():
    return (Setting.get(MODE_KEY) or "").strip() == "on"


def save_settings(form):
    Setting.set(MODE_KEY, "on" if form.get(MODE_KEY) == "on" else "off")


def _doctor_for(phone):
    """The doctor in the program whose own number wrote. Numbers are compared
    as WhatsApp writes them (international, digits only)."""
    from app.utils.whatsapp import normalize_phone
    if not phone:
        return None
    for u in User.query.filter(User.is_active.is_(True), User.phone.isnot(None)).all():
        if not User.sees_patients(u.role, getattr(u, "is_practitioner", False)):
            continue
        if normalize_phone(u.phone) == phone:
            return u
    return None


def on_message(log):
    """Called for every message the clinic receives. ``None`` unless it is
    switched on, the number is a doctor's, and the words say they will not be
    there; then the suggestion, waiting for a person."""
    if not enabled() or log is None or log.direction != "in":
        return None
    doctor = _doctor_for(log.to_phone)
    if doctor is None or not looks_away(log.body):
        return None
    periods = read(log.body, doctor.id)
    how = "rules"
    if not periods:
        periods = read_with_ai(log.body)
        how = "ai" if periods else "none"
    note = DoctorNote(message_id=log.id, doctor_id=doctor.id, text=(log.body or "")[:4000],
                      periods=json.dumps(periods), read_by=how)
    db.session.add(note)
    _bell()
    return note


def periods_of(note):
    try:
        items = json.loads(note.periods or "[]")
    except ValueError:
        return []
    out = []
    for i, p in enumerate(items):
        try:
            first = date.fromisoformat(p["first"])
            last = date.fromisoformat(p.get("last") or p["first"])
        except (KeyError, TypeError, ValueError):
            continue
        start = end = None
        if p.get("start") and p.get("end"):
            try:
                start = datetime.strptime(p["start"], "%H:%M").time()
                end = datetime.strptime(p["end"], "%H:%M").time()
            except ValueError:
                start = end = None
        out.append({"i": i, "first": first, "last": last, "start": start, "end": end,
                    "done": bool(p.get("done"))})
    return out


def waiting():
    return DoctorNote.query.filter_by(state="new").order_by(DoctorNote.created_at.desc()).all()


def recent(limit=8):
    return (DoctorNote.query.filter(DoctorNote.state != "new")
            .order_by(DoctorNote.id.desc())
            .limit(limit).all())


def count():
    return DoctorNote.query.filter_by(state="new").count()


def _close(note, state, user):
    note.state = state
    note.closed_at = datetime.utcnow()
    note.closed_by = getattr(user, "id", None)
    _bell()


def saved(note, index, user=None):
    """One of its days was saved as time off (``index`` -1: a day the person
    typed in). The note is done when every day it read is."""
    if note is None or note.state != "new":
        return
    items = json.loads(note.periods or "[]")
    if 0 <= index < len(items):
        items[index]["done"] = True
        note.periods = json.dumps(items)
    if index < 0 or all(p.get("done") for p in items):
        _close(note, "applied", user)


def dismiss(note, user=None):
    if note is None or note.state != "new":
        return False
    _close(note, "dismissed", user)
    return True


def _bell():
    try:
        from app.utils import notifications
        notifications.invalidate()
    except Exception:  # noqa: BLE001
        pass
