"""The automatic messages' templates, sent to Meta from the program.

On the Cloud API, a message the clinic starts (a reminder, the survey after a
visit, a birthday) only leaves on a template Meta approved in advance
(``wa_templates``). Until now the clinic had to write each one again in
Meta's dashboard, copy its name back, and tie it to its type by hand: three
screens and one typo away from «not linked».

Here the program drafts each template from the clinic's **own wording** for
that type (``whatsapp.template_body``): ``{patient}`` becomes ``{{1}}``,
``{date}`` ``{{2}}``…, the same variable the same number. A person presses
«ابعت لـ Meta»; nothing is sent to Meta on its own. «حدّث الحالة» reads the
answers back, and a template Meta approved is added to the approved list and
tied to its type, so the type starts leaving by itself.

Meta's rules are kept in the copy that goes to Meta, and the screen says
what was changed: a body that starts on a variable gets «أهلاً،» before it, one
that ends on a variable is signed with the clinic's name, more than one blank
line in a row becomes one. The clinic's own template is not touched.

A template can carry a picture on top (Meta's IMAGE header): the type's own
image if the clinic attached one (the birthday card), else the clinic's logo.
The picture is uploaded to Meta as the template's example, and every message
on that template carries it.

The survey after a visit (``feedback``) carries three quick-reply buttons
(«ممتاز» / «كويس» / «مش كويس»): one tap is a rating (``inbound``), for the
family that will not open the whole survey.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from app.models import Setting

STATE_KEY = "wa_meta_templates"
PREFIX = "pp_"

# The types worth a template: the ones the program sends by itself. A type
# a clinic never uses costs nothing — it is drafted, not sent.
KINDS = (
    "appointment_confirm", "appointment_reminder", "queue_near", "no_show_followup",
    "doctor_apology",
    "doctor_apology_rebook",
    "followup_due", "patient_recall", "visit_instructions", "vaccine_due",
    "vaccine_given", "lab_result", "rx_copy", "assessment_report", "feedback",
    "birthday", "feedback_quick",
)
# Kinds whose wording is the program's own (no clinic template behind them).
BUILT_IN = {
    "feedback_quick": ("أهلاً 👋 إزاي كانت زيارة {patient} النهاردة في {clinic}؟\n"
                       "دوسة واحدة على زرار من تحت تفرق معانا كتير 💚"),
}
BUILT_IN_VARS = {"feedback_quick": ["patient", "clinic"]}
# Meta's own two kinds: a message about something the family has going on
# with the clinic is UTILITY; a greeting is MARKETING (and Meta would move it
# there anyway, after a rejection).
MARKETING = {"birthday", "patient_recall"}

_TOKEN = re.compile(r"\{([a-z_]+)\}")
# Meta's reviewers read the example values: one that is the variable's own
# name («ahead») reads as a broken template.
EXTRA_SAMPLES = {
    "ahead": "2", "months": "6", "days": "7", "followup": "المتابعة يوم 2027-01-20",
    "instructions": "اشرب سوائل كتير وكمّل العلاج ٥ أيام", "assessment": "تقييم النمو",
    "questionnaire": "استبيان النوم", "procedure": "الختان", "about": "بيحمي من الإسهال الشديد",
    "age": "شهرين", "payer": "شركة التأمين", "expiry_date": "2027-03-01", "numbers": "Hb 11.2",
    "old_date": "2027-01-10", "hours": "24",
}
# The quick replies on the survey: (Arabic, English, rating). The tap comes
# back as the button's payload, ``rate_<n>`` (``inbound._extract_rating``).
# Plain words only: Meta refuses a template button with an emoji, a newline,
# a variable or formatting in it (its answer to the first try, 2026-12-28).
FEEDBACK_BUTTONS = (("ممتاز", "Excellent", 5), ("كويس", "Good", 4), ("مش كويس", "Not good", 2))
IMAGE_TYPES = ("image/jpeg", "image/png")
MAX_IMAGE = 5 * 1024 * 1024


def _state():
    try:
        out = json.loads(Setting.get(STATE_KEY, "") or "{}")
    except (TypeError, ValueError):
        out = {}
    return out if isinstance(out, dict) else {}


def rows_state():
    """What Meta said about each kind, as stored."""
    return _state()


def _save_state(state):
    Setting.set(STATE_KEY, json.dumps(state, ensure_ascii=False, sort_keys=True))


def _clinic_name():
    return (Setting.get("clinic_name_ar", "") or Setting.get("clinic_name", "") or "").strip()


def draft(kind):
    """The template the program would send to Meta for ``kind``:
    ``{"kind", "name", "lang", "category", "body", "vars", "example", "problem"}``.
    ``problem`` is None when Meta can take it as it is."""
    from app.models import TEMPLATE_VARIABLES
    from app.utils import wa_preview
    from app.utils import whatsapp as wa

    if kind in BUILT_IN:
        allowed, text = BUILT_IN_VARS[kind], BUILT_IN[kind]
    else:
        allowed = TEMPLATE_VARIABLES.get(kind, [])
        text = (wa.template_body(kind) or "").strip()
    order = []

    def number(match):
        name = match.group(1)
        if name not in allowed:
            return match.group(0)
        if name not in order:
            order.append(name)
        return "{{%d}}" % (order.index(name) + 1)

    body = _TOKEN.sub(number, text)
    # Meta's rules, kept in the copy that goes to Meta (the screen lists them).
    body = "\n".join(line.rstrip() for line in body.replace("\r\n", "\n").replace("\r", "\n").split("\n"))
    fixes = []
    squeezed = re.sub(r"\n{3,}", "\n\n", body).strip()
    if squeezed != body.strip():
        fixes.append("blank_lines")
    body = squeezed
    problem = None
    if not text:
        problem = "empty"
    elif _TOKEN.search(body):
        problem = "unknown_word"
    else:
        if re.match(r"^\{\{\d+\}\}", body):
            body = "أهلاً، " + body
            fixes.append("prefixed")
        if re.search(r"\{\{\d+\}\}[\s.،!؟?]*$", body):
            body = body + "\n— " + (_clinic_name() or "مع تحيات العيادة")
            fixes.append("signed")
    if len(body) > 1024:
        problem = problem or "too_long"
    samples = dict(EXTRA_SAMPLES, **wa_preview.samples(_clinic_name() or None))
    example = [str(samples.get(name) or name) for name in order]
    entry = _state().get(kind) or {}
    image = image_for(kind)
    return {"kind": kind, "name": entry.get("name") or PREFIX + kind, "lang": "ar",
            "category": "MARKETING" if kind in MARKETING else "UTILITY",
            "body": body, "vars": order, "example": example, "problem": problem,
            "fixes": fixes, "image": image,
            "buttons": [b[0] for b in FEEDBACK_BUTTONS] if kind == "feedback_quick" else []}


def extras(name):
    """What a message on approved template ``name`` must carry besides its
    words: ``{"image": path or None, "ratings": [5, 4, 2] or []}``. Empty for
    a template the program did not send to Meta itself."""
    for kind, entry in _state().items():
        if entry.get("name") == name and entry.get("status") == "APPROVED":
            image = image_for(kind) if entry.get("image") else None
            return {"image": image["path"] if image else None,
                    "ratings": [b[2] for b in FEEDBACK_BUTTONS] if entry.get("buttons") else []}
    return {}


def approved(kind):
    """The approved entry for ``kind`` as ``{"name", "lang", "body"}``, or None."""
    entry = _state().get(kind) or {}
    if entry.get("status") == "APPROVED" and entry.get("name"):
        return {"name": entry["name"], "lang": entry.get("lang") or "ar", "body": entry.get("body") or ""}
    return None


def image_for(kind):
    """``{"path", "url", "source"}`` of the picture a template of ``kind`` would
    carry — the type's own image, else the clinic's logo — or None."""
    import mimetypes
    import os

    from app.data_home import stored_path, upload_dir
    from app.utils import whatsapp as wa

    if kind == "feedback_quick":
        return None     # a question, read in a second: no picture on top
    candidates = []
    own = wa.template_image(kind) if kind not in BUILT_IN else None
    if own and not own.startswith(("http://", "https://")):
        candidates.append((stored_path(own), "/" + own.lstrip("/"), "own"))
    logo = Setting.get("clinic_logo", "") or ""
    if logo:
        name = os.path.basename(logo)
        candidates.append((os.path.join(upload_dir("clinic"), name),
                           "/static/uploads/clinic/" + name, "logo"))
    for path, url, source in candidates:
        if not path or not os.path.isfile(path):
            continue
        if mimetypes.guess_type(path)[0] in IMAGE_TYPES and os.path.getsize(path) <= MAX_IMAGE:
            return {"path": path, "url": url, "source": source}
    return None


def ready():
    """(ok, why): whether the program can talk to the clinic's WhatsApp account."""
    from app.utils import whatsapp as wa

    if not re.fullmatch(r"\d{5,25}", (Setting.get("wa_waba_id", "") or "").strip()):
        return False, "no_waba"
    if not wa.get_config().get("cloud_token"):
        return False, "no_token"
    return True, None


def rows():
    """Every kind with its draft and what Meta said about it, for the screen."""
    from app.utils import whatsapp as wa

    state = _state()
    out = []
    for kind in KINDS:
        if kind == "feedback_quick":
            if wa.type_is_off("feedback"):
                continue
        elif wa.type_is_off(kind):
            continue
        row = draft(kind)
        # What Meta said, over the draft — but not the two flags the entry
        # keeps (``image`` / ``buttons`` are True/False there; the row's are
        # the picture and the button titles the screen draws).
        saved = {k: v for k, v in (state.get(kind) or {}).items() if k not in ("image", "buttons")}
        row.update(saved)
        row.setdefault("status", "")
        out.append(row)
    return out


def _graph(method, path, payload=None, query=None):
    """(status, json) from the Graph API with the clinic's own token."""
    from app.utils import whatsapp as wa

    url = f"https://graph.facebook.com/{wa.GRAPH_VERSION}/{path}"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    headers = {"Authorization": f"Bearer {wa.get_config().get('cloud_token')}",
               "Content-Type": "application/json"}
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 — TLS verified
            return resp.status, json.loads(resp.read().decode("utf-8", "replace") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8", "replace") or "{}")
        except ValueError:
            return exc.code, {}


def _upload_example(path):
    """The handle Meta wants for a template's example picture (its resumable
    upload: a session on the clinic's app, then the bytes), or None — a
    template whose picture did not go up is sent without it rather than not
    at all."""
    import mimetypes
    import os

    from app.utils import whatsapp as wa

    app_id = (Setting.get("wa_meta_app_id", "") or "").strip()
    if not re.fullmatch(r"\d{5,25}", app_id) or not os.path.isfile(path):
        return None
    mime = mimetypes.guess_type(path)[0] or "image/jpeg"
    with open(path, "rb") as fh:
        data = fh.read()
    status, answer = _graph("POST", f"{app_id}/uploads",
                            query={"file_length": len(data), "file_type": mime,
                                   "file_name": os.path.basename(path)})
    session = (answer or {}).get("id") if 200 <= status < 300 else None
    if not session:
        return None
    req = urllib.request.Request(
        f"https://graph.facebook.com/{wa.GRAPH_VERSION}/{session}", data=data, method="POST",
        headers={"Authorization": f"OAuth {wa.get_config().get('cloud_token')}", "file_offset": "0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 — TLS verified
            return (json.loads(resp.read().decode("utf-8", "replace") or "{}") or {}).get("h")
    except (urllib.error.URLError, ValueError, OSError):
        return None


def _meta_words(answer):
    """Meta's own sentence about a refusal, short — for the person who pressed."""
    err = (answer or {}).get("error") or {}
    words = err.get("error_user_msg") or err.get("message") or ""
    return re.sub(r"\s+", " ", str(words))[:300]


class SubmitError(Exception):
    """Why a template did not go to Meta (``str`` is a key under ``wa_meta.err_``)."""


def submit(kind, user=None):
    """Send ``kind``'s draft to Meta for approval. Returns the stored entry."""
    from app.extensions import db
    from app.models import ActivityLog

    if kind not in KINDS:
        raise SubmitError("unknown")
    ok, why = ready()
    if not ok:
        raise SubmitError(why)
    row = draft(kind)
    if row["problem"]:
        raise SubmitError(row["problem"])
    state = _state()
    entry = state.get(kind) or {}
    name = entry.get("name") or row["name"]
    if entry.get("status") in ("PENDING", "APPROVED"):
        raise SubmitError("already")
    if entry.get("status") in ("REJECTED", "FAILED", "PAUSED", "DISABLED") or entry.get("id"):
        # A name Meta saw stays taken: the next try goes under a new one.
        tries = int(entry.get("tries") or 1) + 1
        name = f"{PREFIX}{kind}_v{tries}"
        entry["tries"] = tries
    component = {"type": "BODY", "text": row["body"]}
    if row["example"]:
        component["example"] = {"body_text": [row["example"]]}
    components = [component]
    if row["image"]:
        handle = _upload_example(row["image"]["path"])
        if handle:
            components.insert(0, {"type": "HEADER", "format": "IMAGE",
                                  "example": {"header_handle": [handle]}})
    if row["buttons"]:
        components.append({"type": "BUTTONS", "buttons": [
            {"type": "QUICK_REPLY", "text": title} for title in row["buttons"]]})
    payload = {"name": name, "language": row["lang"], "category": row["category"],
               "components": components}
    entry["image"] = any(c.get("format") == "IMAGE" for c in components)
    entry["buttons"] = bool(row["buttons"])
    waba = Setting.get("wa_waba_id", "").strip()
    status, answer = _graph("POST", f"{waba}/message_templates", payload)
    entry.update({"name": name, "lang": row["lang"], "body": row["body"],
                  "vars": row["vars"], "at": datetime.utcnow().strftime("%Y-%m-%d %H:%M")})
    if 200 <= status < 300 and answer.get("id"):
        entry.update({"id": str(answer["id"]), "status": answer.get("status") or "PENDING",
                      "reason": ""})
    else:
        entry.update({"status": "FAILED", "reason": _meta_words(answer) or f"http_{status}"})
    state[kind] = entry
    _save_state(state)
    ActivityLog.record("wa_meta.submit", user_id=getattr(user, "id", None),
                       entity="message_template", entity_id=None,
                       detail=f"{kind} → {name}: {entry['status']} {entry.get('reason') or ''}".strip())
    db.session.flush()
    return entry


def refresh(user=None):
    """Read Meta's answers back. An approved template joins the approved list
    and is tied to its type (unless the clinic tied that type already).
    Returns ``{"approved": n, "rejected": n, "pending": n}``."""
    from app.extensions import db
    from app.models import ActivityLog
    from app.utils import wa_templates

    ok, why = ready()
    if not ok:
        raise SubmitError(why)
    state = _state()
    if not state:
        return {"approved": 0, "rejected": 0, "pending": 0}
    waba = Setting.get("wa_waba_id", "").strip()
    found, after = {}, None
    for _page in range(5):
        query = {"fields": "name,status,language,rejected_reason", "limit": 200}
        if after:
            query["after"] = after
        status, answer = _graph("GET", f"{waba}/message_templates", query=query)
        if not 200 <= status < 300:
            raise SubmitError("meta_refused")
        for item in answer.get("data") or []:
            found[(item.get("name"), item.get("language"))] = item
        after = ((answer.get("paging") or {}).get("cursors") or {}).get("after")
        if not after or not (answer.get("paging") or {}).get("next"):
            break
    approved_raw = Setting.get(wa_templates.SETTING_KEY, "") or ""
    links_raw = Setting.get(wa_templates.TYPE_KEY, "") or ""
    known = {tpl["name"] for tpl in wa_templates.parse(approved_raw)}
    linked = {k for k, ln in wa_templates.type_links(links_raw, wa_templates.parse(approved_raw)).items() if ln["ok"]}
    counts = {"approved": 0, "rejected": 0, "pending": 0}
    for kind, entry in state.items():
        item = found.get((entry.get("name"), entry.get("lang") or "ar"))
        if not item:
            continue
        entry["status"] = item.get("status") or entry.get("status")
        reason = item.get("rejected_reason")
        entry["reason"] = "" if reason in (None, "NONE") else str(reason)[:120]
        if entry["status"] == "APPROVED":
            counts["approved"] += 1
            body = (entry.get("body") or "").replace("\n", " ")
            if entry["name"] not in known:
                approved_raw = (approved_raw.rstrip() + "\n" if approved_raw.strip() else "") + \
                    f"{entry['name']} | {entry.get('lang') or 'ar'} | {body}"
                known.add(entry["name"])
            if kind not in linked:
                links_raw = (links_raw.rstrip() + "\n" if links_raw.strip() else "") + \
                    f"{kind} | {entry['name']} | {', '.join(entry.get('vars') or [])}"
                linked.add(kind)
        elif entry["status"] == "REJECTED":
            counts["rejected"] += 1
        elif entry["status"] in ("PENDING", "IN_APPEAL"):
            counts["pending"] += 1
    Setting.set(wa_templates.SETTING_KEY, approved_raw)
    Setting.set(wa_templates.TYPE_KEY, links_raw)
    _save_state(state)
    ActivityLog.record("wa_meta.refresh", user_id=getattr(user, "id", None),
                       entity="message_template", entity_id=None,
                       detail="approved={approved} rejected={rejected} pending={pending}".format(**counts))
    db.session.flush()
    return counts


# ------------------------------------------------------ following Meta up --
# «قوالب الرسائل هل اتبعتت لميتا … وياريت تتابع الموضوع ده» (the owner,
# 28 Dec). Meta answers in minutes or in days, and nobody presses «حدّث
# الحالة» every hour. So while anything waits, the heartbeat asks — a read,
# never a send: nothing goes TO Meta on its own — at most every
# FOLLOW_MINUTES, by one server process; and what changed is put in the bell.
FOLLOW_MINUTES = 30
TICK_KEY = "wa_meta_follow_tick"
NEWS_KEY = "wa_meta_news"
WAITING = ("PENDING", "IN_APPEAL")


def waiting_kinds():
    return sorted(k for k, e in _state().items() if e.get("status") in WAITING)


def news():
    """``{"approved": [kind…], "rejected": [kind…]}`` not yet looked at."""
    try:
        out = json.loads(Setting.get(NEWS_KEY, "") or "{}")
    except ValueError:
        out = {}
    return {"approved": list(out.get("approved") or []),
            "rejected": list(out.get("rejected") or [])}


def seen():
    """The clinic opened the card: the bell's line has done its job."""
    if Setting.get(NEWS_KEY, ""):
        from app.extensions import db

        Setting.set(NEWS_KEY, "")
        db.session.commit()      # a plain look at the page: saved here
        try:
            from app.utils import notifications
            notifications.invalidate()
        except Exception:  # noqa: BLE001
            pass


def maybe_follow(now=None):
    """From the heartbeat. Returns the kinds that changed, or ``None`` when it
    was not this call's turn (nothing waiting, not connected, or too soon)."""
    from datetime import timedelta

    from app.extensions import db

    if not waiting_kinds() or not ready()[0]:
        return None
    now = now or datetime.utcnow()
    last = Setting._read(TICK_KEY)
    if last:
        try:
            if now - datetime.fromisoformat(last) < timedelta(minutes=FOLLOW_MINUTES):
                return None
        except ValueError:
            pass
    if not Setting.swap(TICK_KEY, last, now.isoformat()):
        db.session.rollback()
        return None
    db.session.commit()
    before = {k: e.get("status") for k, e in _state().items()}
    try:
        refresh(None)
    except SubmitError:
        db.session.rollback()
        return None
    changed = {"approved": [], "rejected": []}
    for kind, entry in _state().items():
        if before.get(kind) not in WAITING:
            continue
        if entry.get("status") == "APPROVED":
            changed["approved"].append(kind)
        elif entry.get("status") == "REJECTED":
            changed["rejected"].append(kind)
    if changed["approved"] or changed["rejected"]:
        old = news()
        for side in ("approved", "rejected"):
            old[side] = sorted(set(old[side]) | set(changed[side]))
        Setting.set(NEWS_KEY, json.dumps(old, sort_keys=True))
        try:
            from app.utils import notifications
            notifications.invalidate()
        except Exception:  # noqa: BLE001
            pass
    db.session.commit()
    return changed
