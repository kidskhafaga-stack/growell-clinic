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

What the program never does is change the clinic's sentence to get it past
Meta. Meta refuses a body that starts or ends on a variable; the clinic's name
is added after one that ends on one (as a signature line, it is a fixed word),
and one that starts on one is shown as «ابدأ الرسالة بكلمة» for the clinic to
fix in its own template.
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
    "followup_due", "patient_recall", "visit_instructions", "vaccine_due",
    "vaccine_given", "lab_result", "rx_copy", "assessment_report", "feedback",
    "birthday",
)
# Meta's own two kinds: a message about something the family has going on
# with the clinic is UTILITY; a greeting is MARKETING (and Meta would move it
# there anyway, after a rejection).
MARKETING = {"birthday", "patient_recall"}

_TOKEN = re.compile(r"\{([a-z_]+)\}")


def _state():
    try:
        out = json.loads(Setting.get(STATE_KEY, "") or "{}")
    except (TypeError, ValueError):
        out = {}
    return out if isinstance(out, dict) else {}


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
    problem = None
    if not text:
        problem = "empty"
    elif re.match(r"^\s*\{\{\d+\}\}", body):
        problem = "starts_with_param"
    elif _TOKEN.search(body):
        problem = "unknown_word"
    elif re.search(r"\{\{\d+\}\}\s*$", body):
        clinic = _clinic_name()
        if clinic:
            body = body.rstrip() + "\n— " + clinic
        else:
            problem = "ends_with_param"
    if len(body) > 1024:
        problem = problem or "too_long"
    samples = wa_preview.samples(_clinic_name() or None)
    example = [str(samples.get(name) or name) for name in order]
    entry = _state().get(kind) or {}
    return {"kind": kind, "name": entry.get("name") or PREFIX + kind, "lang": "ar",
            "category": "MARKETING" if kind in MARKETING else "UTILITY",
            "body": body, "vars": order, "example": example, "problem": problem}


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
        if wa.type_is_off(kind):
            continue
        row = draft(kind)
        row.update(state.get(kind) or {})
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
    payload = {"name": name, "language": row["lang"], "category": row["category"],
               "components": [component]}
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
