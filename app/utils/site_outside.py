"""The clinic's website, from inside the clinic (``WEBSITE_PLAN.md``).

The program is the one that calls: it sends what the clinic wrote
(«انشر على الموقع») and collects the families' booking requests. Nothing on
the internet reaches the program.

**The keys are not in the program's database or its code.** ``clinic.env``
holds the Worker's address and the key it knows the program by::

    SITE_URL=https://<the Worker's address>
    SITE_SYNC_KEY=<the key the clinic's owner typed into `wrangler secret put`>

What goes out (``bundle``) holds nothing from a child's file: the clinic's
own details and items, and the families' reviews that they agreed to publish
**and** somebody here chose to show — under the first word of the name the
family typed, with the child's name, dates and phone numbers taken out of the
text.
"""
import base64
import json
import mimetypes
import os
import re
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlparse

from app.data_home import upload_dir
from app.utils.clock import local_date, local_today
from app.extensions import db

ENV_URL = "SITE_URL"
ENV_KEY = "SITE_SYNC_KEY"
VERSION = "site-1"
TIMEOUT = 20

#: The clinic's words for the site, kept as settings (the name, address and
#: phone are read from «بيانات العيادة», not written twice).
TEXT_KEYS = ("site_about_ar", "site_about_en", "site_hours_ar", "site_hours_en")
PUBLISHED_KEY = "site_published_at"
#: Who is calling, for the Worker's front door (see ``_call``).
USER_AGENT = "PediaPro"

#: A video is a link to one of these, over https — nothing else.
VIDEO_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be",
               "tiktok.com", "www.tiktok.com", "vm.tiktok.com",
               "facebook.com", "www.facebook.com", "m.facebook.com", "fb.watch"}
PHOTO_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
MAX_PHOTO = 600 * 1024
MAX_PHOTOS = 24
#: An article stays «جديد» on the website this many days after it was added.
NEW_DAYS = 14
MAX_REVIEWS = 30
MASK = "…"


class SiteError(Exception):
    """A calm reason the move did not happen (``reason`` names the message)."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# ------------------------------------------------------- the look (م-١٣)
#: «شكل الموقع» — the owner, 27 Dec 2026: the screen needs «معاينة الصفحة
#: وشكله والقوالب». The first of each is what a clinic that chose nothing
#: gets: "site" leaves the boxes to the clinic's own website, as before.
LOOKS = {
    "theme": ("site", "soft", "formal", "playful"),
    "motion": ("fade", "slide", "pop", "none"),
    "corners": ("round", "medium", "square"),
}
_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")


def look(overrides=None):
    """The look the boxes on the website take. ``overrides`` (the screen's
    live preview, before anything is saved) win over what is saved."""
    from app.models import Setting

    overrides = overrides or {}
    out = {}
    for name, allowed in LOOKS.items():
        v = (overrides.get(name) or Setting.get(f"site_look_{name}") or "").strip()
        out[name] = v if v in allowed else allowed[0]
    colour = (overrides.get("colour") if "colour" in overrides
              else Setting.get("site_look_colour")) or ""
    colour = colour.strip()
    out["colour"] = colour if _COLOUR.match(colour) else (
        (Setting.get("clinic_accent") or "").strip() if _COLOUR.match(
            (Setting.get("clinic_accent") or "").strip()) else "")
    return out


def save_look(form):
    from app.models import Setting

    for name, allowed in LOOKS.items():
        v = (form.get(name) or "").strip()
        Setting.set(f"site_look_{name}", v if v in allowed else allowed[0])
    colour = (form.get("colour") or "").strip()
    Setting.set("site_look_colour", colour if _COLOUR.match(colour) else "")


# ----------------------------------------------------- the seasons (م-١٤)
#: Each kind brings its own movement on the website: stars and a lantern for
#: Ramadan, confetti for the Eids, snow for winter and the new year, hearts
#: for Mother's Day, a little sparkle for anything else.
# The words a new season starts from, by kind — the families read them, in
# both languages at once, so they are content, not the screen's own words.
SEASON_PRESETS = {
    "ramadan": ("رمضان كريم | كل عام وأنتم بخير، مواعيد العيادة في رمضان في صفحة المواعيد",
                "Ramadan Kareem | Our Ramadan hours are on the hours section"),
    "eid_fitr": ("عيد فطر سعيد | كل عام وأطفالكم بصحة وسعادة",
                 "Happy Eid al-Fitr | Wishing your children health and joy"),
    "eid_adha": ("عيد أضحى مبارك | كل عام وأنتم بخير", "Eid al-Adha Mubarak | Best wishes to your family"),
    "newyear": ("عام جديد سعيد | نتمنى لأطفالكم عامًا مليئًا بالصحة",
                "Happy New Year | Wishing your children a healthy year"),
    "christmas": ("عيد ميلاد مجيد | كل عام وأنتم وأطفالكم بخير",
                  "Merry Christmas | Warm wishes to you and your children"),
    "winter": ("الشتاء بدأ | احجز تطعيم الإنفلونزا لطفلك الآن", "Winter is here | Book your child's flu vaccine now"),
    "mothers": ("كل عام وكل أم بخير | شكرًا لكل أم على رعايتها", "Happy Mother's Day | Thank you, every mother"),
    "back_to_school": ("عودة مدرسية آمنة | راجع تطعيمات طفلك قبل المدرسة",
                       "Safe back to school | Check your child's vaccines before school"),
}

SEASON_KINDS = ("ramadan", "eid_fitr", "eid_adha", "christmas", "newyear", "winter",
                "mothers", "back_to_school", "other")
SEASON_FX = {"ramadan": "stars", "eid_fitr": "confetti", "eid_adha": "confetti",
             "christmas": "snow", "newyear": "snow", "winter": "snow", "mothers": "hearts",
             "back_to_school": "confetti", "other": "sparkle"}
MAX_SEASONS = 12
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def seasons():
    """Every season the clinic wrote, as saved (oldest first)."""
    from app.models import Setting

    try:
        raw = json.loads(Setting.get("site_seasons") or "[]")
    except ValueError:
        raw = []
    out = []
    for x in raw if isinstance(raw, list) else []:
        if isinstance(x, dict) and x.get("kind") in SEASON_KINDS:
            out.append(_season(x))
    return out[:MAX_SEASONS]


def _season(x):
    kind = x.get("kind") if x.get("kind") in SEASON_KINDS else "other"
    day = lambda v: v if _DAY.match(str(v or "")) else ""  # noqa: E731
    fx = x.get("fx") if x.get("fx") in ("auto", "none") else "auto"
    return {"kind": kind, "on": bool(x.get("on", True)),
            "from": day(x.get("from")), "to": day(x.get("to")),
            "ar": str(x.get("ar") or "").strip()[:200],
            "en": str(x.get("en") or "").strip()[:200], "fx": fx,
            "logo": bool(x.get("logo", True))}


def save_seasons(form):
    """The seasons table of the screen: rows s-<i>-<field>."""
    from app.models import Setting

    rows = []
    for i in range(MAX_SEASONS):
        if f"s-{i}-kind" not in form or form.get(f"s-{i}-drop") == "1":
            continue
        row = _season({"kind": form.get(f"s-{i}-kind"), "on": form.get(f"s-{i}-on") == "1",
                       "from": form.get(f"s-{i}-from"), "to": form.get(f"s-{i}-to"),
                       "ar": form.get(f"s-{i}-ar"), "en": form.get(f"s-{i}-en"),
                       "fx": form.get(f"s-{i}-fx"), "logo": form.get(f"s-{i}-logo") == "1"})
        if row["ar"] or row["en"]:
            rows.append(row)
    if form.get("s-new-kind") and (form.get("s-new-ar") or form.get("s-new-en")) \
            and len(rows) < MAX_SEASONS:
        rows.append(_season({"kind": form.get("s-new-kind"), "on": True,
                             "from": form.get("s-new-from"), "to": form.get("s-new-to"),
                             "ar": form.get("s-new-ar"), "en": form.get("s-new-en"),
                             "fx": form.get("s-new-fx"),
                             "logo": ("s-new-logo" not in form
                                      or "1" in form.getlist("s-new-logo"))}))
    Setting.set("site_seasons", json.dumps(rows, ensure_ascii=False))
    return rows


def season_state(row, today=None):
    """"live", "soon", "past" or "off" — for the screen's badge."""
    today = (today or local_today()).isoformat()
    if not row["on"]:
        return "off"
    if row["to"] and row["to"] < today:
        return "past"
    if row["from"] and row["from"] > today:
        return "soon"
    return "live"


# ------------------------------------------------------- the hours (م-١٥)
DAYS = ("sat", "sun", "mon", "tue", "wed", "thu", "fri")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def hours_table():
    """The week, day by day: {"sat": {"open": True, "from": "10:00", "to":
    "22:00", "from2": "", "to2": ""}, …}. Empty when never set — the site then
    shows the free text, as before."""
    from app.models import Setting

    try:
        raw = json.loads(Setting.get("site_hours_table") or "{}")
    except ValueError:
        raw = {}
    if not isinstance(raw, dict) or not raw:
        return {}
    out = {}
    for d in DAYS:
        x = raw.get(d) if isinstance(raw.get(d), dict) else {}
        t = lambda v: v if _TIME.match(str(v or "")) else ""  # noqa: E731
        row = {"open": bool(x.get("open")), "from": t(x.get("from")), "to": t(x.get("to")),
               "from2": t(x.get("from2")), "to2": t(x.get("to2"))}
        if row["open"] and not (row["from"] and row["to"]):
            row["open"] = False
        out[d] = row
    return out


#: The program's weekday numbers (Monday is 0), by the site's day names.
_WEEKDAY = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def hours_from_program():
    """The week as the doctors' schedules in the program have it — the same
    table ``hours_table`` returns, for «هات مواعيد الطبيب من البرنامج» (صاحب
    العيادة، ٢٧ ديسمبر: «هو مدخل انى ادخل المواعيد تانى»). Every active
    doctor's always-on windows, joined where they meet; a seasonal window
    (Ramadan) is left out, as the site's own Ramadan hours are. A day with
    three windows or more shows the first, then the rest as one span. Empty
    when no doctor has a schedule. Nothing is saved: the screen fills the
    table and the clinic presses «احفظ»."""
    from app.models import DoctorSchedule, User

    rows = (DoctorSchedule.query.join(User, User.id == DoctorSchedule.doctor_id)
            .filter(DoctorSchedule.is_active.is_(True), User.is_active.is_(True)).all())
    rows = [r for r in rows if not r.is_seasonal]
    if not rows:
        return {}
    hhmm = lambda v: v.strftime("%H:%M")  # noqa: E731
    out = {}
    for d in DAYS:
        joined = []
        for start, end in sorted((r.start_time, r.end_time) for r in rows
                                 if r.weekday == _WEEKDAY[d]):
            if joined and start <= joined[-1][1]:
                joined[-1][1] = max(joined[-1][1], end)
            else:
                joined.append([start, end])
        row = {"open": bool(joined), "from": "", "to": "", "from2": "", "to2": ""}
        if joined:
            row["from"], row["to"] = hhmm(joined[0][0]), hhmm(joined[0][1])
        if len(joined) > 1:
            row["from2"], row["to2"] = hhmm(joined[1][0]), hhmm(joined[-1][1])
        out[d] = row
    return out


def save_hours(form):
    from app.models import Setting

    if form.get("h-clear") == "1":
        Setting.set("site_hours_table", "")
        return {}
    table = {d: {"open": form.get(f"h-{d}-open") == "1",
                 "from": form.get(f"h-{d}-from") or "", "to": form.get(f"h-{d}-to") or "",
                 "from2": form.get(f"h-{d}-from2") or "", "to2": form.get(f"h-{d}-to2") or ""}
             for d in DAYS}
    Setting.set("site_hours_table", json.dumps(table))
    return hours_table()


# ------------------------------------------------------------------ the keys
def base_url():
    url = (os.environ.get(ENV_URL) or "").strip().rstrip("/")
    return url if url.startswith("https://") else None


def key():
    return (os.environ.get(ENV_KEY) or "").strip() or None


def configured():
    return bool(base_url() and key())


def _call(method, path, payload=None):
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    req = urllib.request.Request(
        f"{base_url()}{path}", data=body, method=method,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key()}",
                 # Cloudflare answers Python's own name ("Python-urllib/3.x")
                 # with «error code: 1010» before the Worker sees anything,
                 # so «انشر على الموقع» read "the site does not answer" on
                 # Dr. Ahmed's copy, 27 Dec. parents_outside always sent one.
                 "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310
            return json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise SiteError("key_mismatch") from exc
        if exc.code == 413:
            raise SiteError("too_big") from exc
        raise SiteError("unreachable") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise SiteError("unreachable") from exc


# --------------------------------------------------------------- the checks
def video_ok(url):
    """An https link to YouTube, TikTok or Facebook."""
    try:
        parts = urlparse((url or "").strip())
    except ValueError:
        return False
    return parts.scheme == "https" and (parts.hostname or "").lower() in VIDEO_HOSTS


def save_photo(storage):
    """Keep an uploaded photo under ``upload_dir("site")``; its file name.
    Raises ``SiteError`` for a file that is not a small png/jpeg/webp."""
    if storage is None or not storage.filename:
        raise SiteError("photo_missing")
    data = storage.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise SiteError("photo_big")
    kind = _sniff(data)
    if kind is None:
        raise SiteError("photo_type")
    folder = upload_dir("site")
    os.makedirs(folder, exist_ok=True)
    name = uuid.uuid4().hex + PHOTO_TYPES[kind]
    with open(os.path.join(folder, name), "wb") as fh:
        fh.write(data)
    return name


def _sniff(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def photo_path(name):
    name = os.path.basename(name or "")
    path = os.path.join(upload_dir("site"), name)
    return path if name and os.path.isfile(path) else None


def article_extra(item, today=None):
    """An article's date, its «جديد» mark for ``NEW_DAYS`` days, and its
    picture when the consent tick was given."""
    added = local_date(item.created_at) if item.created_at else local_today()
    today = today or local_today()
    out = {"date": added.isoformat(), "new": (today - added).days < NEW_DAYS}
    if item.image and item.consent_ok:
        uri = _photo_uri(item.image)
        if uri:
            out["image"] = uri
    return out


def _photo_uri(name):
    path = photo_path(name)
    if path is None:
        return None
    mime = mimetypes.guess_type(path)[0] or ""
    if mime not in PHOTO_TYPES or os.path.getsize(path) > MAX_PHOTO:
        return None
    with open(path, "rb") as fh:
        return f"data:{mime};base64," + base64.b64encode(fh.read()).decode()


_DATE = re.compile(r"\b\d{1,4}\s*[/\-.]\s*\d{1,2}\s*[/\-.]\s*\d{1,4}\b")
_PHONE = re.compile(r"\+?\d[\d\s\-]{6,}\d")


def clean_text(text, patient=None):
    """The review's words with the child's name, dates and phone numbers
    taken out — what is said about the clinic stays."""
    out = (text or "").strip()
    out = _DATE.sub(MASK, out)
    out = _PHONE.sub(MASK, out)
    names = []
    if patient is not None:
        for field in ("full_name", "full_name_en", "name_en"):
            names += (getattr(patient, field, None) or "").split()
    for word in sorted({w for w in names if len(w) >= 2}, key=len, reverse=True):
        out = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", MASK, out,
                     flags=re.IGNORECASE)
    return out


def _stars(fb):
    for value in (fb.doctor_rating, fb.service_rating):
        if value:
            return max(1, min(5, int(value)))
    return None


# ------------------------------------------------------------- what leaves
def consented_reviews():
    """Every review the family agreed to publish, newest first — shown or
    not (the screen's list)."""
    from app.models import Feedback

    return (Feedback.query.filter(Feedback.publish_ok.is_(True),
                                  Feedback.comment.isnot(None),
                                  Feedback.status == "submitted")
            .order_by(Feedback.submitted_at.desc()).limit(200).all())


def review_out(fb, lang="ar"):
    from app.i18n import t

    return {"name": (fb.publish_name or "").split()[0][:30] if fb.publish_name
            else t("site.anon_parent"),
            "text": clean_text(fb.comment, fb.patient)[:1200],
            "stars": _stars(fb),
            "month": fb.submitted_at.strftime("%Y-%m") if fb.submitted_at else None}


def bundle():
    """What «انشر على الموقع» sends — and the preview shows."""
    from app.models import Setting, SiteItem

    def setting(name):
        return (Setting.get(name) or "").strip()

    clinic = {
        "name_ar": setting("clinic_name_ar") or setting("clinic_name"),
        "name_en": setting("clinic_name_en") or setting("clinic_name"),
        "address_ar": setting("clinic_address"),
        "address_en": setting("clinic_address_en") or setting("clinic_address"),
        "phone": setting("clinic_phone"),
        "about_ar": setting("site_about_ar"), "about_en": setting("site_about_en"),
        "hours_ar": setting("site_hours_ar"), "hours_en": setting("site_hours_en"),
    }
    out = {"version": VERSION, "updated": datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"),
           "clinic": clinic, "services": [], "articles": [], "videos": [],
           "photos": [], "reviews": []}
    items = (SiteItem.query.filter_by(shown=True)
             .order_by(SiteItem.sort, SiteItem.id).all())
    for item in items:
        words = {"title_ar": item.title_ar or "", "title_en": item.title_en or ""}
        if item.kind in ("service", "article"):
            words.update(body_ar=item.body_ar or "", body_en=item.body_en or "")
            if item.kind == "article":
                words.update(article_extra(item))
            out[item.kind + "s"].append(words)
        elif item.kind == "video" and video_ok(item.url):
            words["url"] = item.url.strip()
            out["videos"].append(words)
        elif (item.kind == "photo" and item.consent_ok
              and len(out["photos"]) < MAX_PHOTOS):
            uri = _photo_uri(item.image)
            if uri:
                words["image"] = uri
                out["photos"].append(words)
    # The newest article first, so a new one is the first a family sees.
    out["articles"].sort(key=lambda x: x.get("date") or "", reverse=True)
    for fb in consented_reviews():
        if fb.site_shown and len(out["reviews"]) < MAX_REVIEWS:
            out["reviews"].append(review_out(fb))
    dep = deposit()
    if dep:
        out["deposit"] = dep
    out["look"] = look()
    # The clinic's logo, for the season greeting (as on the vaccination
    # program's parents' page). The same size limit as the parents' page.
    from app.utils.parents_outside import _logo_path
    path = _logo_path()
    if path:
        with open(path, "rb") as fh:
            out["logo"] = (f"data:{mimetypes.guess_type(path)[0]};base64,"
                           + base64.b64encode(fh.read()).decode())
    # A season that is over stays on the screen, not on the website.
    today = local_today()
    out["seasons"] = [dict(x, fx=SEASON_FX[x["kind"]] if x["fx"] == "auto" else "none")
                      for x in seasons() if season_state(x, today) in ("live", "soon")]
    table = hours_table()
    if table:
        out["hours_table"] = table
    if free_on():
        out["availability"] = availability()
    return out


def deposit():
    """ي-٥ — how a family pays the booking deposit, shown on the site right
    after it books: only when the clinic chose «بعربون أونلاين» for bookings
    and takes money online. These are details the clinic receives money on
    (the same the parents' page and the WhatsApp message show), not secrets.
    The family writes its phone number in the transfer note — the site does
    not know the booking's code until the program collects it."""
    from app.utils import parents_requests as pr

    pay = pr.pay_info()
    pounds = pr.deposit_amount()
    if pay is None or pounds <= 0 or pr.config("appt")["pay"] != "paid":
        return None
    return {"amount": pounds, "instapay": pay["instapay"], "wallet": pay["wallet"], "name": pay["name"]}


# ------------------------------------------------ the free places (م-١٧)
#: On («1») the site's booking offers only what is still free.
FREE_KEY = "site_free_slots"
#: How many days ahead the site offers.
FREE_DAYS_KEY = "site_free_days"
FREE_DAYS, FREE_DAYS_MAX = 14, 60
#: How often the program brings in the site's requests and sends what is
#: free again, from the screens' heartbeat (``utils/heartbeat``).
SYNC_MINUTES = 3


def free_on():
    from app.models import Setting

    return (Setting.get(FREE_KEY) or "") == "1"


def free_days():
    from app.models import Setting

    try:
        n = int(Setting.get(FREE_DAYS_KEY) or FREE_DAYS)
    except (TypeError, ValueError):
        n = FREE_DAYS
    return min(max(n, 1), FREE_DAYS_MAX)


def save_free(form):
    from app.models import Setting

    Setting.set(FREE_KEY, "1" if form.get("free_on") == "1" else "")
    try:
        n = int(form.get("free_days") or FREE_DAYS)
    except ValueError:
        n = FREE_DAYS
    Setting.set(FREE_DAYS_KEY, str(min(max(n, 1), FREE_DAYS_MAX)))


def availability(today=None):
    """What a family booking online may still choose, day by day (WEBSITE_PLAN
    م-١٧) — from the same rule the desk books by (``appointments``): each
    doctor's schedule that day, the time off, what is booked, the daily cap
    and the share kept for online (``day_is_full``).

    The clinic's «ترتيب الكشف» (``queue_turns.mode``) decides what is shown:
    by time, the times still free — less the times families already asked for
    online and the clinic has not booked yet; by number, how many places are
    left that day. Online starts where the doctor opened it in each window
    («الأونلاين يبدأ من»: a time, or a turn number). A day with no cap
    anywhere is just «open». ::

        {"mode": "time", "at": "…Z", "days": [{"d": "2026-12-28", "slots": ["15:00", …]}, …]}
        {"mode": "number", "at": "…Z", "days": [{"d": "…", "left": 7}, {"d": "…", "open": true}]}
    """
    from app.models import BookingRequest, DoctorSchedule, User
    from app.models.booking_request import OPEN_STATUSES
    from app.utils import appointments as ap
    from app.utils import queue_turns

    today = today or ap.local_today()
    how = queue_turns.mode()
    doctor_ids = [d for (d,) in (db.session.query(DoctorSchedule.doctor_id)
                                 .join(User, User.id == DoctorSchedule.doctor_id)
                                 .filter(DoctorSchedule.is_active.is_(True),
                                         User.is_active.is_(True)).distinct())]
    asked = {}
    for r in (BookingRequest.query
              .filter(BookingRequest.source.in_(ap.ONLINE_SOURCES),
                      BookingRequest.status.in_(OPEN_STATUSES),
                      BookingRequest.wanted_date >= today).all()):
        asked.setdefault(r.wanted_date, []).append(r.wanted_time or "")
    days = []
    for n in range(free_days()):
        day = today + timedelta(days=n)
        waiting = asked.get(day, [])
        open_doctors, slots, left, share_left, unlimited = 0, set(), 0, None, False
        for doc in doctor_ids:
            windows = ap.schedules_for(doc, day)
            if not windows or any(e.is_full_day for e in ap.day_exceptions(doc, day)):
                continue
            open_doctors += 1
            free = ap.available_slots(doc, day, online=True)
            slots.update(free)
            cap = ap.day_capacity(windows)
            share = ap.online_capacity(windows)
            if share is not None:
                share_left = (share_left or 0) + max(share - ap.online_count(doc, day), 0)
            # The doctor's own count left; with «الأونلاين يبدأ من» set, no
            # more than the places still free from that number or time on.
            mine = None if cap is None else max(cap - ap.active_count(doc, day), 0)
            if any(w.online_start() is not None for w in windows):
                mine = len(free) if mine is None else min(mine, len(free))
            if mine is None:
                unlimited = True
            else:
                left += mine
        if not open_doctors:
            continue
        if share_left is not None:
            share_left = max(share_left - len(waiting), 0)
        if how == "time":
            free = sorted(slots - set(waiting))
            if share_left is not None and share_left <= 0:
                free = []
            days.append({"d": day.isoformat(), "slots": free})
        else:
            counts = [x for x in (None if unlimited else max(left - len(waiting), 0),
                                  share_left) if x is not None]
            days.append({"d": day.isoformat(), "left": min(counts)} if counts
                        else {"d": day.isoformat(), "open": True})
    return {"mode": how, "at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "days": days}


def push_availability():
    """Send ``availability()`` alone — lighter than the whole site."""
    if not configured():
        raise SiteError("not_configured")
    _call("PUT", "/api/availability", availability() if free_on() else {"off": True})


def maybe_sync(min_gap_minutes=SYNC_MINUTES):
    """From the screens' heartbeat: every few minutes, bring in the site's new
    requests and send what is free again — so a place booked at the desk, or
    online, is gone from the site within minutes. Only with «المواعيد الفاضية
    بس» on and the site connected; the turn is taken with ``Setting.swap``, as
    the WhatsApp queue's is. Never raises."""
    from app.models import Setting

    if not (free_on() and configured()):
        return None
    try:
        now = datetime.utcnow()
        last = Setting._read("site_free_last_sync")
        if last:
            try:
                if now - datetime.fromisoformat(last) < timedelta(minutes=min_gap_minutes):
                    return None
            except ValueError:
                pass
        if not Setting.swap("site_free_last_sync", last, now.isoformat()):
            db.session.rollback()
            return None
        db.session.commit()
        made = pull_bookings()
        push_availability()
        return made
    except Exception:  # noqa: BLE001 — a heartbeat never breaks a screen
        db.session.rollback()
        return None


# -------------------------------------------------------------- the moves
def publish(user=None, ip_address=None):
    """Send ``bundle()`` to the site. Raises ``SiteError``."""
    from app.models import ActivityLog, Setting

    if not configured():
        raise SiteError("not_configured")
    sent = bundle()
    _call("PUT", "/api/site", sent)
    Setting.set(PUBLISHED_KEY, sent["updated"])
    ActivityLog.record("site.publish", user_id=getattr(user, "id", None),
                       entity="site", detail=json.dumps(
                           {k: len(sent[k]) for k in ("services", "articles", "videos",
                                                      "photos", "reviews")}),
                       ip_address=ip_address)
    db.session.commit()
    return sent


def pull_bookings(user=None, ip_address=None):
    """The families' requests from the site, into «طلبات المواعيد» (source
    «الموقع»); kept here first, only then deleted there. Returns how many."""
    from app.utils.booking_requests import take

    if not configured():
        raise SiteError("not_configured")
    waiting = _call("GET", "/api/bookings").get("bookings") or []
    taken, made = [], 0
    for item in waiting:
        bid = str(item.get("id") or "")
        if not re.fullmatch(r"[0-9a-f]{24}", bid):
            continue
        taken.append(bid)
        wanted = None
        try:
            wanted = datetime.strptime(item.get("wanted_date") or "", "%Y-%m-%d").date()
        except ValueError:
            pass
        try:
            at = str(item.get("wanted_time") or "")
            take(None, contact_name=item.get("name"), contact_phone=item.get("phone"),
                 wanted_date=wanted, message=item.get("message"), source="website",
                 ip_address=ip_address,
                 wanted_time=at if wanted and _TIME.match(at) else None)
            made += 1
        except ValueError:
            continue
    db.session.commit()
    if taken:
        _call("POST", "/api/bookings/done", {"ids": taken})
    return made


# ------------------------------------------------- the live preview (م-١٦)
_SITE_JS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))), "outside", "site", "site.js")

_LIVE = """<!doctype html>
<html lang="{lang}" dir="{dir}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{title}</title>
<style>
body{{margin:0;font-family:"Cairo","Segoe UI",Tahoma,sans-serif;background:#f8fafc;color:#0f172a;line-height:1.7}}
header.demo{{padding:22px 18px 18px;background:#fff;border-bottom:1px solid #e2e8f0}}
header.demo h1{{margin:0;font-size:1.45rem}} header.demo p{{margin:2px 0 0;color:#64748b}}
main{{max-width:980px;margin:0 auto;padding:12px 16px 40px}}
section{{margin:22px 0}} section h2{{font-size:1.15rem;margin:0 0 10px}}
form.demo{{display:grid;gap:8px;max-width:460px}} form.demo input,form.demo textarea{{font:inherit;padding:9px 11px;border:1px solid #cbd5e1;border-radius:10px}}
form.demo button{{font:inherit;padding:10px;border:0;border-radius:10px;background:{accent};color:#fff;font-weight:700;cursor:pointer}}
.empty{{color:#94a3b8;font-size:.9rem}}
</style></head><body>
<header class="demo"><h1>{name}</h1><p>{address}</p></header>
<main>
<div data-pp="season"></div>
<section><h2>{h_about}</h2><div data-pp="about"></div></section>
<section><h2>{h_hours}</h2><div data-pp="hours"></div></section>
<section><h2>{h_services}</h2><div data-pp="services"></div></section>
<section><h2>{h_articles}</h2><div data-pp="articles"></div></section>
<section><h2>{h_videos}</h2><div data-pp="videos"></div></section>
<section><h2>{h_photos}</h2><div data-pp="photos"></div></section>
<section><h2>{h_reviews}</h2><div data-pp="reviews"></div></section>
<section><h2>{h_book}</h2>
<form class="demo" data-pp-booking>
<input name="name" placeholder="{f_name}"><input name="phone" placeholder="{f_phone}" dir="ltr">
<input name="wanted_date" type="date"><textarea name="message" rows="2" placeholder="{f_msg}"></textarea>
<button type="submit">{f_send}</button></form></section>
</main>
<script>window.PP_PREVIEW = {data};{force}</script>
<script>
{js}
</script>
</body></html>"""


def live_page(lang="ar", overrides=None, season_index=None, draft=None):
    """The website's boxes exactly as site.js draws them, on a plain page,
    with the look chosen on the screen before it is saved. ``season_index``
    shows that season now, whatever its dates. Nothing is sent anywhere."""
    from html import escape

    from app.i18n import _load_translations, _lookup

    words = _load_translations()
    with open(_SITE_JS, encoding="utf-8") as fh:
        js = fh.read()
    site = bundle()
    site["look"] = look(overrides)
    if draft is not None:
        site["seasons"] = draft
    else:
        today = local_today()
        site["seasons"] = [dict(x, fx=SEASON_FX[x["kind"]] if x["fx"] == "auto" else "none")
                           for x in seasons()]
        if season_index is None:
            site["seasons"] = [x for x in site["seasons"]
                               if season_state(x, today) in ("live", "soon")]
    data = json.dumps(site, ensure_ascii=False)
    # Inside a <script>: nothing in the data or the script may close it.
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    js = js.replace("</", "<\\/")
    force = ""
    if season_index is not None:
        force = f" window.PP_PREVIEW_SEASON = {int(season_index)};"

    def w(key):
        return escape(_lookup(words, lang, f"site.live_{key}")
                      or _lookup(words, "en", f"site.live_{key}") or key)

    clinic = site["clinic"]
    name = clinic.get(f"name_{lang}") or clinic.get("name_ar") or ""
    address = clinic.get(f"address_{lang}") or clinic.get("address_ar") or ""
    return _LIVE.format(
        lang=lang, dir="ltr" if lang == "en" else "rtl", title=escape(name),
        name=escape(name), address=escape(address),
        accent=site["look"]["colour"] or "#0ea5e9",
        h_about=w("about"), h_hours=w("hours"), h_services=w("services"),
        h_articles=w("articles"), h_videos=w("videos"), h_photos=w("photos"),
        h_reviews=w("reviews"), h_book=w("book"), f_name=w("f_name"),
        f_phone=w("f_phone"), f_msg=w("f_msg"), f_send=w("f_send"),
        data=data, force=force, js=js)

