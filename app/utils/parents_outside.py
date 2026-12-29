"""The parents' page outside the clinic — the program's side (PARENTS_ONLINE_PLAN).

Same idea as ``survey_outside.py``: the program stays on the clinic's own
network, and one small thing lives outside — here a Cloudflare Worker
(``outside/parents``) on the clinic's own Cloudflare account. **Nothing
comes into the clinic from outside**: the program uploads sealed pages and,
in later stages, pulls requests and ratings.

The keys are in ``clinic.env``, never in the database or the code:

    PARENTS_PAGE_URL=https://<name>.<account>.workers.dev
    PARENTS_SYNC_KEY=<the same long random key set on Cloudflare as UPLOAD_TOKEN>

Stage أ-٠ is the connection and a test page (``flask --app run parents-try``).
A failure outside is reported calmly, never as «the server is down»
(PARENTS_ONLINE_PLAN §8).
"""
import base64
import io
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.request
import zipfile

from app.utils import parents_crypto as pc

ENV_URL = "PARENTS_PAGE_URL"
ENV_KEY = "PARENTS_SYNC_KEY"
MIN_KEY = 24
TIMEOUT = 20
#: The Worker this program ships (``outside/parents/worker.js``: ``VERSION``).
WORKER_VERSION = "pp-20"

#: The made-up child of the test page: nobody's real data.
TRY_DOB = "2020-01-01"
TRY_PHONE = "01000001234"


def base_url():
    url = (os.environ.get(ENV_URL) or "").strip().rstrip("/")
    return url if url.startswith("https://") else None


def key():
    value = (os.environ.get(ENV_KEY) or "").strip()
    return value if len(value) >= MIN_KEY else None


def configured():
    return bool(base_url() and key())


class OutsideError(RuntimeError):
    """The page outside did not answer as expected; ``str()`` says what to fix."""


def _call(method, path, body=None, auth=True):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "PediaPro"}
    if auth:
        headers["Authorization"] = f"Bearer {key()}"
    req = urllib.request.Request(f"{base_url()}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 — https only, TLS verified
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8") or "{}")
        except ValueError:
            payload = {}
        return exc.code, payload


def ping(retries=3, wait=7):
    """``/api/ping``. A Worker just deployed can answer 404 for its first
    twenty seconds or so, so a 404 is tried again before it is believed."""
    last = None
    for attempt in range(retries):
        try:
            status, data = _call("GET", "/api/ping")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise OutsideError(f"no_answer: {exc}") from exc
        if status == 200 and data.get("ok"):
            if not data.get("kv"):
                raise OutsideError("kv_missing")
            return data
        last = status
        if status == 401:
            raise OutsideError("key_mismatch")
        if attempt + 1 < retries:
            time.sleep(wait)
    raise OutsideError(f"not_the_parents_worker ({last})")


def try_page(keep_days=1):
    """Upload a made-up child's page, open it back the way a phone would,
    and return its link — for the IT person to open on a phone. Nothing in
    it is anyone's real data."""
    info = ping()
    page_id, link_key = pc.new_page_id(), pc.new_link_key()
    payload = {"name": "طفل تجربة · Test child", "updated": time.strftime("%Y-%m-%d"),
               "cards": [{"label": "تجربة", "label_en": "Test", "value": "✓"}],
               "sections": [{"title": "صفحة تجربة", "title_en": "Test page",
                             "rows": [["الاتصال", "شغال"]], "rows_en": [["Connection", "working"]],
                             "note": "دي صفحة تجربة من البرنامج، ومفيهاش بيانات حد.",
                             "note_en": "A test page from the program, with nobody's data."}]}
    secret = pc.secret_for(TRY_DOB, TRY_PHONE)
    rec = pc.seal(page_id, link_key, payload, [secret], exp=int(time.time()) + 86400 * keep_days,
                  hints=[pc.hint_for(TRY_PHONE, "mother")])
    status, data = _call("PUT", f"/api/p/{page_id}", rec)
    if status != 200:
        raise OutsideError(f"upload_refused ({status} {data.get('error', '')})")
    status, meta = _call("GET", f"/api/p/{page_id}/meta", auth=False)
    if status != 200:
        raise OutsideError(f"meta ({status})")
    check = pc.check_for({**rec, **meta}, page_id, link_key, secret)
    status, opened = _call("POST", f"/api/p/{page_id}/open", {"check": check, "again": 1}, auth=False)
    if status != 200:
        raise OutsideError(f"open ({status} {opened.get('error', '')})")
    back = pc.unseal({**rec, **opened, "wraps": [{"check": check, "w": opened["w"]}]},
                     page_id, link_key, secret)
    if back != payload:
        raise OutsideError("round_trip_differs")
    return {"version": info.get("version"), "outdated": info.get("version") != WORKER_VERSION,
            "link": f"{base_url()}/p/{page_id}?s=try#{link_key}", "page_id": page_id,
            "dob": TRY_DOB, "last4": TRY_PHONE[-4:]}


# ----------------------------------------------------- أ-١: the screen's moves
#: What the clinic chooses on the screen (not secrets — those stay in clinic.env).
KEEP_KEY = "parents_keep_days"
ANNOUNCE_KEY, ANNOUNCE_EN_KEY = "parents_announce", "parents_announce_en"
HOURS_KEY, HOURS_EN_KEY = "parents_hours", "parents_hours_en"
MAP_KEY = "parents_map_url"
WHATSAPP_KEY = "parents_whatsapp"
KEEP_DEFAULT, KEEP_MIN, KEEP_MAX = 90, 7, 730
MAX_LOGO = 300 * 1024
# «احفظ على الموبايل» (أ-١٥): الاسم اللي تحت الأيقونة، والأيقونة نفسها.
SHORT_KEY, SHORT_EN_KEY = "parents_short_name", "parents_short_name_en"
SHORT_MAX = 20
ICON_SIZE, ICON_MIN = 384, 192
#: «أيقونة الموبايل» (صاحب العيادة، ٢٧ ديسمبر): a square icon the clinic had
#: drawn, used instead of the one made from the logo. The file sits next to
#: the logo; the setting holds its name.
ICON_KEY = "parents_app_icon"
ICON_TYPES = ("png", "jpg", "jpeg", "webp")

#: The files the IT person uploads — and only these: never the tests, never
#: the reference from the vaccination unit's program.
FILES = ("worker.js", "package.json", "wrangler.toml.template", "README.md", ".gitignore")


def keep_days():
    from app.models import Setting

    try:
        days = int(Setting.get(KEEP_KEY) or KEEP_DEFAULT)
    except (TypeError, ValueError):
        days = KEEP_DEFAULT
    return min(KEEP_MAX, max(KEEP_MIN, days))


#: أ-٤ — how a family opens its pages (plan §3-ج): the child's date of birth
#: and the last four digits of a registered number (the default), or a
#: six-digit code that goes in the clinic's WhatsApp message.
LOGIN_KEY = "parents_login"
LOGIN_MODES = ("dob_phone", "code")
#: Which children the family page carries: those whose own page is up (the
#: default), or every child of the family for a number of days.
FAMILY_KEY, FAMILY_DAYS_KEY = "parents_family_mode", "parents_family_days"
FAMILY_MODES = ("live", "days")
FAMILY_DAYS_DEFAULT, FAMILY_DAYS_MIN = 30, 1


def login_mode():
    from app.models import Setting

    m = (Setting.get(LOGIN_KEY) or "").strip()
    return m if m in LOGIN_MODES else LOGIN_MODES[0]


def family_mode():
    from app.models import Setting

    m = (Setting.get(FAMILY_KEY) or "").strip()
    return m if m in FAMILY_MODES else FAMILY_MODES[0]


def family_days():
    from app.models import Setting

    try:
        days = int(Setting.get(FAMILY_DAYS_KEY) or FAMILY_DAYS_DEFAULT)
    except (TypeError, ValueError):
        days = FAMILY_DAYS_DEFAULT
    return min(KEEP_MAX, max(FAMILY_DAYS_MIN, days))


def _lines(text):
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()][:14]


def brand():
    """The clinic as the parents' page shows it. Nothing here is a secret or
    anyone's data: it is what the clinic would print on its door."""
    from app.models import Setting

    get = lambda k: (Setting.get(k) or "").strip()  # noqa: E731
    out = {"name": get("clinic_name_ar") or get("clinic_name"),
           "name_en": get("clinic_name_en") or get("clinic_name"),
           "tagline": get("clinic_tagline"),
           "address": get("clinic_address"), "address_en": get("clinic_address_en"),
           "phones": [p for p in [get("clinic_phone")] if p],
           "whatsapp": get(WHATSAPP_KEY) or get("clinic_phone"),
           "hours": _lines(Setting.get(HOURS_KEY)), "hours_en": _lines(Setting.get(HOURS_EN_KEY)),
           "announce": get(ANNOUNCE_KEY), "announce_en": get(ANNOUNCE_EN_KEY)}
    # The website's own colour first (صاحب العيادة، ٢٧ ديسمبر: «مش عايز صفحة
    # الأهل تبقى الناس حاسه انها داخله موقع مختلف»), then the clinic's accent;
    # with neither, the page keeps its own default.
    for key in ("site_look_colour", "clinic_accent"):
        colour = get(key)
        if re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
            out["color"] = colour
            break
    map_url = get(MAP_KEY)
    if map_url.startswith("https://"):
        out["map"] = map_url
    out["short"] = get(SHORT_KEY)[:SHORT_MAX]
    out["short_en"] = get(SHORT_EN_KEY)[:SHORT_MAX]
    # The website's hours and seasons too (pp-20, صاحب العيادة، ٢٩ ديسمبر: «نفس
    # النمط ونفس العين … والمواعيد ظاهرة»): the week from «إدارة موقعك» when
    # the parents' page has no hours of its own, and the seasons, whose dates
    # the page's band and snow follow — so the two never disagree.
    if not out["hours"]:
        out["hours"], out["hours_en"] = _site_hours()
    out["seasons"] = _site_seasons()
    path = _logo_path()
    if path:
        mime = mimetypes.guess_type(path)[0] or ""
        with open(path, "rb") as fh:
            out["logo"] = f"data:{mime};base64," + base64.b64encode(fh.read()).decode()
    icon = app_icon()
    if icon:
        out["icon"] = "data:image/png;base64," + base64.b64encode(icon).decode()
    return {k: v for k, v in out.items() if v}


_DAY_NAMES = {"sat": ("السبت", "Saturday"), "sun": ("الأحد", "Sunday"), "mon": ("الإثنين", "Monday"),
              "tue": ("الثلاثاء", "Tuesday"), "wed": ("الأربعاء", "Wednesday"),
              "thu": ("الخميس", "Thursday"), "fri": ("الجمعة", "Friday")}


def _clock(hhmm, en):
    h, m = (int(x) for x in hhmm.split(":"))
    mark = ("PM" if en else "م") if h >= 12 else ("AM" if en else "ص")
    return f"{(h % 12) or 12}:{m:02d} {mark}"


def _site_hours():
    """The website's week (``site_outside.hours_table``) as the page's lines,
    in both languages: «السبت: 3:00 م – 6:00 م», a closed day as «إجازة»."""
    from app.utils import site_outside

    table = site_outside.hours_table()
    if not any(row.get("open") for row in table.values()):
        return [], []
    ar, en = [], []
    for day in site_outside.DAYS:
        row = table.get(day) or {}
        name_ar, name_en = _DAY_NAMES[day]
        if not row.get("open"):
            ar.append(f"{name_ar}: إجازة")
            en.append(f"{name_en}: Closed")
            continue
        spans_ar = [f"{_clock(row['from'], False)} – {_clock(row['to'], False)}"]
        spans_en = [f"{_clock(row['from'], True)} – {_clock(row['to'], True)}"]
        if row.get("from2") and row.get("to2"):
            spans_ar.append(f"{_clock(row['from2'], False)} – {_clock(row['to2'], False)}")
            spans_en.append(f"{_clock(row['from2'], True)} – {_clock(row['to2'], True)}")
        ar.append(f"{name_ar}: " + " و ".join(spans_ar))
        en.append(f"{name_en}: " + " and ".join(spans_en))
    return ar, en


def _site_seasons():
    """The seasons written in «إدارة موقعك» that are on and dated: the kind,
    the days and the greeting («العنوان | السطر الصغير»), nothing else."""
    from app.utils import site_outside

    return [{"kind": x["kind"], "from": x["from"], "to": x["to"] or x["from"],
             "ar": x["ar"], "en": x["en"]}
            for x in site_outside.seasons() if x.get("on") and x.get("from")]


def _logo_path():
    """The clinic's stored logo, if it is one the parents' page can show."""
    from app.data_home import upload_dir
    from app.models import Setting

    logo = Setting.get("clinic_logo") or ""
    if not logo:
        return ""
    path = os.path.join(upload_dir("clinic"), os.path.basename(logo))
    mime = mimetypes.guess_type(path)[0] or ""
    if (mime in ("image/png", "image/jpeg", "image/webp", "image/gif")
            and os.path.isfile(path) and os.path.getsize(path) <= MAX_LOGO):
        return path
    return ""


def logo_size():
    """(width, height) of the logo, or None when there is none or it can't be read."""
    path = _logo_path()
    if not path:
        return None
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:  # noqa: BLE001 — a logo the program can't read is «no logo» here
        return None


def custom_icon_path():
    """The icon the clinic uploaded («أيقونة الموبايل»), if there is one."""
    from app.data_home import upload_dir
    from app.models import Setting

    name = os.path.basename(Setting.get(ICON_KEY) or "")
    if not name or name.rsplit(".", 1)[-1].lower() not in ICON_TYPES:
        return None
    path = os.path.join(upload_dir("clinic"), name)
    return path if os.path.isfile(path) else None


def _square_icon(path):
    """An uploaded icon as the phone wants it: square (the middle, if it is
    not), ICON_SIZE, and no see-through corners (an iPhone turns them black)."""
    from PIL import Image
    with Image.open(path) as im:
        im = im.convert("RGBA")
        side = min(im.size)
        left, top = (im.width - side) // 2, (im.height - side) // 2
        im = im.crop((left, top, left + side, top + side)).resize((ICON_SIZE, ICON_SIZE), Image.LANCZOS)
        tile = Image.new("RGB", (ICON_SIZE, ICON_SIZE), (255, 255, 255))
        tile.paste(im, (0, 0), im)
        buf = io.BytesIO()
        tile.save(buf, "PNG", optimize=True)
        return buf.getvalue()


def app_icon(path=None):
    """The phone icon: the clinic's own uploaded icon when there is one;
    otherwise the logo, whole, on a white square of ICON_SIZE.

    White, because an iPhone turns a see-through corner black; whole, with a
    margin, because Android cuts round icons out of the middle.
    """
    custom = None if path else custom_icon_path()
    if custom:
        try:
            return _square_icon(custom)
        except Exception:  # noqa: BLE001 — a file that can't be read falls back to the logo
            pass
    path = path or _logo_path()
    if not path:
        return b""
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGBA")
            box = int(ICON_SIZE * 0.76)
            im.thumbnail((box, box), Image.LANCZOS)
            tile = Image.new("RGB", (ICON_SIZE, ICON_SIZE), (255, 255, 255))
            tile.paste(im, ((ICON_SIZE - im.width) // 2, (ICON_SIZE - im.height) // 2), im)
            buf = io.BytesIO()
            tile.save(buf, "PNG", optimize=True)
            return buf.getvalue()
    except Exception:  # noqa: BLE001
        return b""


#: What the Worker counts beside each number (pp-20): the approximate country
#: and city, the phone kind, its system, its browser, its model when the
#: browser tells it, and the day — for all pages together.
BY_FIELDS = ("cc", "ci", "dv", "os", "br", "md", "days")


def _clean_by(raw):
    out = {}
    for e in ("install", "app", "bio"):
        x = raw.get(e) if isinstance(raw, dict) else None
        if not isinstance(x, dict):
            continue
        row = {"n": int(x.get("n") or 0) if str(x.get("n") or "0").isdigit() else 0,
               "since": str(x.get("since") or "")[:10]}
        for f in BY_FIELDS:
            v = x.get(f)
            row[f] = {str(k)[:60]: int(c) for k, c in (v.items() if isinstance(v, dict) else [])
                      if isinstance(c, (int, float))}
        out[e] = row
    return out


def app_stats(with_by=False):
    """How many phones saved the page, opened it from the icon, turned on the
    fingerprint — counts only, nothing about anybody. None when not reachable.
    ``with_by`` adds where and on which phones (``by``), when the Worker has it."""
    if not configured():
        return None
    try:
        status, data = _call("GET", "/api/appstats")
    except Exception:  # noqa: BLE001 — outside not answering is «no numbers», never an error page
        return None
    if status != 200 or not data.get("ok"):
        return None
    out = {k: int(data.get(k) or 0) for k in ("install", "app", "bio")}
    if with_by:
        out["by"] = _clean_by(data.get("by"))
    return out


def push_brand():
    status, data = _call("PUT", "/api/brand", brand())
    if status == 401:
        raise OutsideError("key_mismatch")
    if status != 200:
        raise OutsideError(f"upload_refused ({status} {data.get('error', '')})")
    return True


def files_dir():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "outside", "parents")


def files_zip():
    """The Cloudflare files as one zip for the IT person, with the guide."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in FILES:
            path = os.path.join(files_dir(), name)
            if os.path.isfile(path):
                zf.write(path, f"clinic-parents/{name}")
    return buf.getvalue()


def status():
    """What the screen says before anyone presses anything — read from
    clinic.env only, and never the key itself."""
    raw = (os.environ.get(ENV_URL) or "").strip()
    return {"url": base_url(), "url_written": bool(raw), "url_not_https": bool(raw) and not base_url(),
            "key_written": bool((os.environ.get(ENV_KEY) or "").strip()),
            "key_short": bool(os.environ.get(ENV_KEY)) and len(key() or "") < MIN_KEY,
            "configured": configured(), "version": WORKER_VERSION}
