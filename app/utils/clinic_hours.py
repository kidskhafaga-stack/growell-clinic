"""The clinic's hours, kept in one place and read everywhere.

«مواعيد العيادة والعنوان موجودين فى الموقع لازم نعمل طريقه تبقى فى كله حته
يتعملها اب ديت كده بدل ما كل حته تبقى بوعد» (the owner, 28 Dec 2026).

The address already was one setting (``clinic_address`` / ``_en``, in
Settings) that the website, the parents' page, the forms and the messages all
read. The hours were not: the website had its table, the parents' page its
own lines of text, and the WhatsApp «outside our hours» reply its own days and
times — three places to change when the clinic changed its evening.

So the week the website's table holds (``site_hours_table`` — the key kept,
so nothing a clinic saved is lost) is now the clinic's week, edited from
Settings «مواعيد العيادة والعنوان» as well as from the website screen, and:

* the website shows it, as it did;
* the parents' page shows it, in place of its own lines (they stay as the
  fallback while the table is empty);
* the «outside our hours» reply follows it when the clinic ticks
  «نفس مواعيد العيادة» — a choice, because a desk may answer longer than the
  doctor sits, and a clinic that set its reply hours keeps them.
"""
from app.models import Setting

#: «رد واتساب خارج المواعيد» follows the clinic's week.
FOLLOW_KEY = "wa_hours_from_clinic"

DAYS = ("sat", "sun", "mon", "tue", "wed", "thu", "fri")
#: The program's weekday numbers (Monday is 0), by day name.
WEEKDAY = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def table():
    from app.utils import site_outside

    return site_outside.hours_table()


def _word(key, lang):
    from app.i18n import _load_translations, _lookup

    return (_lookup(_load_translations(), lang, key)
            or _lookup(_load_translations(), "en", key) or key)


_AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def clock(hhmm, lang="ar"):
    """``"14:30"`` → «٢:٣٠ م» / "2:30 PM"; ``"11:00"`` → «١١ ص» / "11 AM".
    The way a family says it, and no digits running backwards in Arabic."""
    try:
        hh, mm = (int(x) for x in hhmm.split(":"))
    except (ValueError, AttributeError):
        return hhmm or ""
    h12 = hh % 12 or 12
    text = f"{h12}" if mm == 0 else f"{h12}:{mm:02d}"
    if lang == "ar":
        return f"{text.translate(_AR_DIGITS)} {'ص' if hh < 12 else 'م'}"
    return f"{text} {'AM' if hh < 12 else 'PM'}"


def _span(frm, to, lang):
    # Words between the two times keep their order in Arabic, where a dash
    # between two numbers is read the other way round.
    if lang == "ar":
        return f"من {clock(frm, lang)} لحد {clock(to, lang)}"
    return f"{clock(frm, lang)} – {clock(to, lang)}"


def _times(row, lang):
    out = _span(row["from"], row["to"], lang)
    if row.get("from2") and row.get("to2"):
        out += f" {_word('site.h_and', lang)} {_span(row['from2'], row['to2'], lang)}"
    return out


def lines(lang="ar", week=None):
    """The week in a few lines, the days with the same hours run together:
    ``["السبت – الخميس: 10:00–14:00 و 17:00–22:00", "الجمعة: مقفول"]``.
    Empty when the clinic never filled the table."""
    week = week if week is not None else table()
    if not week:
        return []
    groups = []                    # [(label, [day, …])]
    for d in DAYS:
        row = week.get(d) or {}
        label = _times(row, lang) if row.get("open") else _word("clinic_hours.closed", lang)
        if groups and groups[-1][0] == label:
            groups[-1][1].append(d)
        else:
            groups.append((label, [d]))
    out = []
    for label, days in groups:
        first = _word(f"site.day_{days[0]}", lang)
        name = first if len(days) == 1 else f"{first} – {_word(f'site.day_{days[-1]}', lang)}"
        out.append(f"{name}: {label}")
    return out


def follows():
    return (Setting.get(FOLLOW_KEY) or "") == "1"


def for_desk(cfg):
    """The «outside our hours» settings (``service_desk.hours_config``) with
    the clinic's week put in, when the clinic chose that and filled it. One
    span a day — from the first opening to the last closing — because the
    reply's own settings know one span a day; a break at noon is the desk's
    to answer or not."""
    week = table() if follows() else {}
    if not week:
        return cfg
    days, per_day = [], {}
    for d in DAYS:
        row = week.get(d) or {}
        if not row.get("open"):
            continue
        n = WEEKDAY[d]
        days.append(n)
        per_day[n] = (row["from"], row["to2"] if row.get("from2") and row.get("to2") else row["to"])
    if not days:
        return cfg
    out = dict(cfg)
    first = per_day[days[0]]
    out.update({"days": days, "from": first[0], "to": first[1], "per_day": per_day,
                "from_clinic": True})
    return out
