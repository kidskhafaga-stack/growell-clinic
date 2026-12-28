"""The survey page outside the clinic, and the program's side of it.

Asked as: *«أرفع جزء التقييمات على Vercel وأعمل حفظ على داتا بيز خارجية وأعمل
سينك مع البرنامج — أحسن ما أخرّج كل البرنامج على النت»*. The program stays
on the clinic's own network; one small page (``outside/survey``) lives on the
internet, and this is the only thing that talks to it.

**What leaves the clinic, and nothing else:** the clinic's name, logo, colour
and thank-you words; and per survey its random code, the unit's name and the
questions. No child's name, no phone number, no doctor, no diagnosis.

**What comes back:** the family's answers, which are then judged here by the
same rules as the clinic's own page (``survey_flow.save``) — so the page
outside can never add what the rules refuse — and **deleted outside** once
they are in.

**The keys are not in the program's database or its code.** ``clinic.env``
holds the page's address and the key the page knows the program by:

    SURVEY_PAGE_URL=https://<the page>.vercel.app
    SURVEY_SYNC_KEY=<a long random key, the same one set on Vercel>

Everything here is best-effort and silent to families: a survey that could
not be sent out stays waiting and goes on the next try.

**Or on the clinic's own site (WEBSITE_PLAN.md م-٩).** Asked as: «لو انت عايز
تعملها ان هي تبقى على طول على الموقع ويفتح جزء من الموقع … يبقى زي الفل».
A clinic that runs «إدارة موقعك» can have the same page served by its site's
Worker (``outside/site``) at ``<SITE_URL>/rate/``: the same moves, the same
page, the keys it already has (``SITE_URL``, ``SITE_SYNC_KEY``) — no Vercel and
no Supabase. The clinic chooses which in the survey screen; the answers are
collected from both wherever a key is set, so a survey sent before a change
of mind is not lost.

**Or on the parents' page (PARENTS_ONLINE_PLAN.md أ-٦).** A clinic that runs
«الأهل أونلاين» has its Worker (``outside/parents``) serve the very same page
at ``<PARENTS_PAGE_URL>/rate/``, with the keys it already has, and the child's
page carries a «⭐ قيّم الزيارة» button for each survey still open — so the
family needs no link of its own. The answers come back the same way and are
judged by the same ``survey_flow.save``.
"""
import base64
import json
import mimetypes
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from app.data_home import upload_dir
from app.extensions import db

ENV_URL = "SURVEY_PAGE_URL"
ENV_KEY = "SURVEY_SYNC_KEY"
MIN_KEY = 24
TIMEOUT = 15
#: How long a family has to answer, on the page outside.
DAYS = 30
#: A logo bigger than this is not sent — the page shows the initial instead.
MAX_LOGO = 300 * 1024


#: The places the page can be: Vercel (``outside/survey``), the clinic's
#: own site (``outside/site``) or the parents' page (``outside/parents``) —
#: named as the survey screen names its delivery modes.
VERCEL, WEBSITE, PARENTS = "outside", "website", "parents"
WHERES = (VERCEL, WEBSITE, PARENTS)


def current():
    """The place new surveys go: the clinic's site or the parents' page when
    the survey screen says so, otherwise the page on Vercel."""
    from app.models import Setting

    mode = (Setting.get("survey_mode") or "").strip()
    return mode if mode in (WEBSITE, PARENTS) else VERCEL


def _site_ready():
    from app.utils import site_outside
    from app.utils.facility import module_enabled

    return module_enabled("website") and site_outside.configured()


def _parents_ready():
    from app.utils import parents_outside

    return parents_outside.configured()


def base_url(where=None):
    where = where or current()
    if where == WEBSITE:
        from app.utils import site_outside
        return site_outside.base_url() if _site_ready() else None
    if where == PARENTS:
        from app.utils import parents_outside
        return parents_outside.base_url() if _parents_ready() else None
    url = (os.environ.get(ENV_URL) or "").strip().rstrip("/")
    return url if url.startswith("https://") else None


def key(where=None):
    where = where or current()
    if where == WEBSITE:
        from app.utils import site_outside
        return site_outside.key() if _site_ready() else None
    if where == PARENTS:
        from app.utils import parents_outside
        return parents_outside.key() if _parents_ready() else None
    value = (os.environ.get(ENV_KEY) or "").strip()
    return value if len(value) >= MIN_KEY else None


def configured(where=None):
    return bool(base_url(where) and key(where))


#: Set once the survey screen has ever been saved on the parents' page —
#: from then on its answers are collected even after a change of mind.
PARENTS_USED = "survey_parents_used"


def ready_places():
    """Every place a key is set for — where answers may be waiting. The
    parents' page only once the clinic has sent surveys there: its keys are
    set for the child's page alone in most clinics, and a Worker older than
    pp-4 has no survey to give."""
    from app.models import Setting

    places = [w for w in WHERES if configured(w)]
    if PARENTS in places and current() != PARENTS and not Setting.get(PARENTS_USED):
        places.remove(PARENTS)
    return places


def link(token, where=None):
    where = where or current()
    if where in (WEBSITE, PARENTS):
        return f"{base_url(where)}/rate/?t={token}"
    return f"{base_url(where)}/?t={token}"


# ---------------------------------------------------------------- the wire
def _call(action, payload=None, where=None):
    """POST ``{action, ...}`` to the page's sync function. Returns the JSON
    reply, or raises. TLS is verified as it is everywhere else."""
    where = where or current()
    body = json.dumps({"action": action, **(payload or {})}).encode("utf-8")
    if where in (WEBSITE, PARENTS):
        url, headers = (f"{base_url(where)}/api/survey/sync",
                        {"Authorization": f"Bearer {key(where)}"})
    else:
        url, headers = f"{base_url(where)}/api/sync", {"x-clinic-key": key(where)}
    req = urllib.request.Request(
        url, data=body, method="POST",
        # A name of its own: Cloudflare turns Python's default one away with
        # «error code: 1010» before the Worker runs (site_outside._call).
        headers={"Content-Type": "application/json", "User-Agent": "PediaPro",
                 **headers})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8") or "{}")
    if not data.get("ok"):
        raise RuntimeError(f"{action}_refused")
    return data


# ------------------------------------------------------------- what leaves
#: «شكل الصفحة» — the owner, 19 Dec 2026: «ممكن نعمل زي تمبلت كده، 3 تمبلت
#: 4 تمبلت كده لشكل شاشة الاستبيان، والعيادة تقدر تعمل لها كاستمايز».
#: Each a name the page knows (outside/survey/index.html); the first of each
#: is what a clinic that chose nothing gets — the page as it was.
LOOKS = {
    "theme": ("soft", "formal", "plain", "playful"),
    "motion": ("fade", "slide", "pop", "none"),
    "corners": ("round", "medium", "square"),
}
_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")


def look(overrides=None):
    """The page's look: a template, a way of moving, corners and a colour.
    ``overrides`` (the builder's preview, before anything is saved) wins over
    what is saved; anything not one of the known names is the default."""
    from app.models import Setting

    overrides = overrides or {}
    out = {}
    for name, allowed in LOOKS.items():
        v = (overrides.get(name) or Setting.get(f"survey_{name}") or "").strip()
        out[name] = v if v in allowed else allowed[0]
    colour = (overrides.get("colour") if "colour" in overrides
              else Setting.get("survey_colour")) or ""
    colour = colour.strip()
    # No colour of its own: the website's, then the clinic's — so the page a
    # family opens after the visit looks like the clinic's site (صاحب
    # العيادة، ٢٧ ديسمبر: «لازم يكون واخد شكل العيادة»).
    if not _COLOUR.match(colour):
        colour = next((c for c in ((Setting.get("site_look_colour") or "").strip(),
                                   (Setting.get("clinic_accent") or "").strip())
                       if _COLOUR.match(c)), "")
    out["colour"] = colour
    return out


def brand(lang="ar", overrides=None):
    """The clinic as the page shows it."""
    from flask import current_app

    from app.models import Setting
    from app.utils.feedback import survey_config

    out = {"name": (Setting.get("clinic_name_ar") if lang == "ar" else None)
           or Setting.get("clinic_name") or "",
           "thanks": survey_config(lang)["thanks"],
           "review_url": (Setting.get("survey_review_url") or "").strip()}
    out.update(look(overrides))
    logo = Setting.get("clinic_logo") or ""
    if logo:
        path = os.path.join(upload_dir("clinic"), os.path.basename(logo))
        mime = mimetypes.guess_type(path)[0] or ""
        if (mime in ("image/png", "image/jpeg", "image/webp", "image/gif")
                and os.path.isfile(path) and os.path.getsize(path) <= MAX_LOGO):
            with open(path, "rb") as f:
                out["logo"] = f"data:{mime};base64," + base64.b64encode(f.read()).decode()
    return out


def _labels(lang):
    from app.i18n import t

    from app.utils.facility import module_enabled

    keys = ("next", "back", "yes", "no", "why_q", "nps_low", "nps_high",
            "thanks_title", "privacy", "care", "review", "review_ask", "review_copy",
            "review_copied")
    # «انشروا رأيي على الموقع» only for a clinic that runs «إدارة موقعك»:
    # without the labels the outside page draws no tick (survey.js).
    if module_enabled("website"):
        keys += ("publish_ok", "publish_name_ph", "publish_hint")
    out = {k: t(f"feedback.{k}") for k in keys}
    out.update(send=t("feedback.submit"), sending=t("survey_out.sending"),
               failed=t("survey_out.failed"), already=t("survey_out.already"),
               missing=t("feedback.invalid"))
    return out


def config(fb=None, lang="ar"):
    """One survey as the page needs it — and nothing about the family."""
    from app.i18n import t
    from app.utils import survey_flow
    from app.utils.feedback import CONCERNS, survey_config

    steps = []
    for s in survey_flow.steps(fb, lang):
        step = {k: s[k] for k in ("key", "kind", "builtin", "label", "options",
                                  "branch_only", "jumps")}
        if s["builtin"] and s["key"] in CONCERNS:
            step["concerns"] = [{"value": f"{s['key']}:{c}",
                                 "label": t(f"feedback.c_{c}")}
                                for c in CONCERNS[s["key"]]]
        steps.append(step)
    unit = (fb.cost_centre.display_name(lang)
            if fb is not None and fb.cost_centre is not None
            else t("board_cs.outpatient"))
    return {"intro": survey_config(lang)["intro"], "unit": unit, "lang": lang,
            "dir": "rtl" if lang == "ar" else "ltr", "steps": steps,
            "labels": _labels(lang)}


# -------------------------------------------------------------- the moves
def push(rows=None, lang="ar", where=None):
    """Send the waiting surveys (and the clinic's brand) out. Returns how
    many went. A survey that did not go stays waiting."""
    from app.models import Feedback

    where = where or current()
    if not configured(where):
        return 0
    if rows is None:
        since = datetime.utcnow() - timedelta(days=DAYS)
        rows = (Feedback.query.filter(Feedback.outside_state == "pending",
                                      Feedback.status == "sent",
                                      Feedback.created_at >= since)
                .order_by(Feedback.id).limit(200).all())
    if not rows:
        return 0
    reply = _call("push", {"brand": brand(lang), "surveys": [
        {"token": fb.token, "config": config(fb, lang), "days": DAYS}
        for fb in rows]}, where)
    went = set(reply.get("pushed") or [])
    for fb in rows:
        if fb.token in went:
            fb.outside_state = "out"
    return len(went)


def refresh(lang="ar"):
    """The questions or the survey's words changed: every survey that is out
    and not answered yet goes up again with them, now — so a question added,
    taken out or hidden is what the next family who opens their link sees
    (the owner, 19 Dec 2026: «ويترفع التغيير على الصفحة على طول … عايز ازود
    سؤال، عايز انقص سؤال»). Returns how many went; a survey that could not go
    stays waiting for the next sync, as any other."""
    from app.models import Feedback

    if not configured():
        return 0
    since = datetime.utcnow() - timedelta(days=DAYS)
    out = 0
    for fb in (Feedback.query.filter(Feedback.outside_state == "out",
                                     Feedback.status == "sent",
                                     Feedback.created_at >= since).all()):
        fb.outside_state = "pending"
        out += 1
    db.session.commit()
    try:
        went = push(lang=lang)
        if not out and not went:
            # Nothing out to carry it: the look and the clinic's words go up
            # alone, so the next link sent opens on the new look too.
            _call("push", {"brand": brand(lang), "surveys": []})
    except (urllib.error.URLError, OSError, ValueError, RuntimeError):
        db.session.rollback()
        return 0
    db.session.commit()
    return went


# ------------------------------------------------------------ the preview
def _page_files():
    """outside/survey/index.html and survey.js, from the program's folder."""
    from flask import current_app

    here = os.path.join(os.path.dirname(current_app.root_path), "outside", "survey")
    with open(os.path.join(here, "index.html"), encoding="utf-8") as f:
        html = f.read()
    with open(os.path.join(here, "survey.js"), encoding="utf-8") as f:
        js = f.read()
    return html, js


def preview_page(lang="ar", overrides=None):
    """The family's page itself — the same file the outside page serves —
    with the clinic's questions put in, so the builder shows exactly what
    the family will see. Nothing is sent: «ابعت» shows the thank-you."""
    html, js = _page_files()
    tag = '<script src="survey.js"></script>'
    if html.count(tag) != 1 or "</script" in js:
        raise RuntimeError("the survey page changed shape")
    data = json.dumps({"brand": brand(lang, overrides), "survey": config(None, lang)},
                      ensure_ascii=False)
    # Inside a <script>: no "</" can close it early.
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    page = ("<script>window.SURVEY_PREVIEW = " + data + ";</script>\n"
            "<script>\n" + js + "</script>")
    return html.replace(tag, page, 1)


def _form(payload):
    """The page's answers as the form the clinic's own page would send."""
    from werkzeug.datastructures import MultiDict

    pairs = []
    for field, values in (payload or {}).items():
        for value in values if isinstance(values, list) else [values]:
            pairs.append((str(field), str(value)))
    return MultiDict(pairs)


def pull(lang="ar", where=None):
    """Collect the answers waiting outside, judge them here, and have them
    deleted outside. Returns how many surveys were answered. Without
    ``where``, from every place a key is set for."""
    if where is None:
        return sum(pull(lang, w) for w in ready_places())
    return _pull(lang, where)


def _pull(lang, where):
    from app.models import Feedback
    from app.utils import survey_flow
    from app.utils.complaints import raise_from_feedback

    if not configured(where):
        return 0
    waiting = _call("pull", None, where).get("answers") or []
    taken, answered = [], 0
    for item in waiting:
        token = str(item.get("token") or "")
        taken.append(token)
        fb = Feedback.query.filter_by(token=token).first()
        from app.utils.feedback import long_open
        if fb is None or (fb.status == "submitted" and not long_open(fb)):
            continue
        survey_flow.save(fb, _form(item.get("payload")), lang)
        fb.status = "submitted"
        fb.submitted_at = datetime.utcnow()
        fb.outside_state = "answered"
        db.session.flush()
        raise_from_feedback(fb, lang)
        answered += 1
    # Kept here first; only then deleted there — a failure in between means
    # the same answers come again, and a survey already answered is skipped.
    db.session.commit()
    if taken:
        _call("done", {"tokens": taken}, where)
    return answered


def sync(lang="ar"):
    """Push, then pull. Records when and whether it worked. Runs from a
    screen's heartbeat or from the command line — where there is no request,
    and the words the page is sent still have to be translated."""
    from contextlib import nullcontext

    from flask import current_app, has_request_context

    with (nullcontext() if has_request_context()
          else current_app.test_request_context()):
        return _sync(lang)


def _sync(lang):
    from app.models import Setting

    result = {"pushed": 0, "answered": 0, "error": None}
    try:
        result["pushed"] = push(lang=lang)
        db.session.commit()
        result["answered"] = pull(lang)
    except (urllib.error.URLError, OSError, ValueError, RuntimeError) as exc:
        db.session.rollback()
        result["error"] = type(exc).__name__
    Setting.set("survey_outside_last", datetime.utcnow().isoformat(timespec="seconds"))
    Setting.set("survey_outside_error", result["error"] or "")
    db.session.commit()
    return result


def maybe_sync(min_gap_minutes=10):
    """The same heartbeat that drains the message queue: at most every ten
    minutes, one process at a time, and never an error on the screen that
    happened to call it."""
    from app.models import Setting

    if not ready_places():
        return None
    try:
        now = datetime.utcnow()
        last = Setting._read("survey_outside_tick")
        if last:
            try:
                if now - datetime.fromisoformat(last) < timedelta(minutes=min_gap_minutes):
                    return None
            except ValueError:
                pass
        if not Setting.swap("survey_outside_tick", last, now.isoformat()):
            db.session.rollback()
            return None
        db.session.commit()
        return sync()
    except Exception:  # noqa: BLE001 — a heartbeat never breaks a screen
        db.session.rollback()
        return None
