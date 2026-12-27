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
from datetime import datetime
from urllib.parse import urlparse

from app.data_home import upload_dir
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
MAX_REVIEWS = 30
MASK = "…"


class SiteError(Exception):
    """A calm reason the move did not happen (``reason`` names the message)."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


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
    for fb in consented_reviews():
        if fb.site_shown and len(out["reviews"]) < MAX_REVIEWS:
            out["reviews"].append(review_out(fb))
    dep = deposit()
    if dep:
        out["deposit"] = dep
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
            take(None, contact_name=item.get("name"), contact_phone=item.get("phone"),
                 wanted_date=wanted, message=item.get("message"), source="website",
                 ip_address=ip_address)
            made += 1
        except ValueError:
            continue
    db.session.commit()
    if taken:
        _call("POST", "/api/bookings/done", {"ids": taken})
    return made
