"""Meta-approved templates: the only thing that goes out after 24 hours.

WhatsApp lets a business write freely for 24 hours after the customer's last
message. After that a free-text message is refused — the only thing Meta will
deliver is a *template you registered with them in advance and they approved*.

Until now the program knew about the rule and warned about it, which left the
receptionist reading "the window is closed" with nothing to do about it. An old
conversation was a dead end: the result is ready, the mother wrote two days
ago, and there is no way to tell her from inside the program.

So the clinic registers the names of its approved templates here, one per
line, and the thread offers them when the window has shut.

    appointment_reminder | ar | تذكير: معاد {{1}} يوم {{2}}

* the **name** is Meta's own template name — lowercase, digits, underscores;
* the **language** is the code the template was approved under (``ar``);
* the **body** is a copy of the approved text, kept for two reasons: so the
  person sending can see what the family will read, and so the program knows
  how many parameters to ask for.

The body is a *copy*, and it can drift from what Meta holds. That is a real
limitation and the honest one: Meta is the authority on the text, we are only
showing our note of it. What we never do is invent a parameter count — it is
read from the ``{{1}}`` markers in the copy, so a mismatch shows up as a
rejected send rather than as a message the family receives half-empty.

Templates are a Cloud API concept. WaPilot drives an ordinary WhatsApp session
and has no template endpoint, so this path is offered for ``cloud_api`` only.
"""
import re

from app.models import Setting

SETTING_KEY = "wa_approved_templates"
DEFAULT_LANG = "ar"

# Meta's own rule for template names. A name with a space or a capital in it
# will be rejected at send time with a message nobody can act on, so it is
# rejected here instead, where the clinic can see the line it typed.
_NAME = re.compile(r"^[a-z0-9_]+$")
_PARAM = re.compile(r"\{\{\s*(\d+)\s*\}\}")


def parse(raw):
    """``name | lang | body`` lines → template dicts. Bad lines are dropped.

    Dropped rather than half-accepted: the settings screen shows what parsed,
    so a mistyped line visibly disappears instead of quietly becoming a
    template that fails on the one night somebody needs it.
    """
    out, seen = [], set()
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|", 2)]
        name = parts[0].lower()
        if not _NAME.match(name) or name in seen:
            continue
        seen.add(name)
        lang = (parts[1] if len(parts) > 1 and parts[1] else DEFAULT_LANG)
        body = parts[2] if len(parts) > 2 else ""
        out.append({"name": name, "lang": lang, "body": body,
                    "params": param_count(body)})
    return out


def param_count(body):
    """How many parameters the approved body takes.

    The highest marker wins, not the count of markers: a body using ``{{1}}``
    twice and ``{{3}}`` once still needs three parameters, and asking for two
    would produce a send Meta refuses.
    """
    numbers = [int(n) for n in _PARAM.findall(body or "")]
    return max(numbers) if numbers else 0


def approved():
    """The clinic's registered templates, as configured."""
    return parse(Setting.get(SETTING_KEY, ""))


def find(name):
    return next((tpl for tpl in approved() if tpl["name"] == name), None)


def fill(body, values):
    """Put the parameters into a copy of the approved body, for the log.

    What gets logged is what the family reads, so the thread shows the same
    sentence they saw. The wire format sends name + parameters; this is the
    human record of it.
    """
    def swap(match):
        idx = int(match.group(1)) - 1
        return values[idx] if 0 <= idx < len(values) else match.group(0)
    return _PARAM.sub(swap, body or "")


def available(provider=None):
    """Whether the approved-template path applies at all right now.

    Click-to-send has no window and needs no template; WaPilot has no template
    endpoint. Offering the button under either would be offering a button that
    cannot work.
    """
    from app.utils import whatsapp as wa

    provider = provider or wa.resolve_provider(wa.get_config())
    return provider == "cloud_api"


# ------------------------------------------------- the automatic messages
# CONNECTHUB_PLAN §13. The program's automatic messages (reminders, the
# survey after a visit, birthdays…) are business-initiated: on the Cloud API
# Meta refuses free text to anybody who has not written to the clinic in the
# last 24 hours, so without this almost every one of them came back failed.
# Each type the clinic got a template approved for is tied to it here, one
# line each:
#
#     appointment_reminder | clinic_appt_reminder | clinic, patient, date, time, doctor
#
# the type, the approved template's name (from the list above), and which of
# the type's own variables (``TEMPLATE_VARIABLES``) fill {{1}}, {{2}}… in
# order. A line whose template is not in the approved list, or whose count of
# variables is not the template's count of parameters, is not used — the
# screen shows why — so a mistake reads as «not linked», never as a message
# Meta refuses with a reason nobody can act on.
TYPE_KEY = "wa_type_templates"


def type_links(raw=None, templates=None):
    """``type | name | vars`` lines → {type: {"tpl", "vars", "ok", "why"}}."""
    from app.models import TEMPLATE_VARIABLES

    raw = Setting.get(TYPE_KEY, "") if raw is None else raw
    templates = approved() if templates is None else templates
    by_name = {tpl["name"]: tpl for tpl in templates}
    out = {}
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2:
            continue
        kind, name = parts[0].lower(), parts[1].lower()
        names = [v.strip().lower() for v in (parts[2] if len(parts) > 2 else "").split(",") if v.strip()]
        tpl = by_name.get(name)
        why = None
        if kind not in TEMPLATE_VARIABLES:
            why = "unknown_type"
        elif tpl is None:
            why = "not_approved"
        elif len(names) != tpl["params"]:
            why = "count"
        elif any(n not in TEMPLATE_VARIABLES[kind] for n in names):
            why = "unknown_variable"
        out[kind] = {"type": kind, "name": name, "tpl": tpl, "vars": names,
                     "ok": why is None, "why": why}
    return out


def for_type(kind):
    """The usable link for one automatic type, or None."""
    link = type_links().get((kind or "").lower())
    return link if link and link["ok"] else None


def param_text(value):
    """Meta refuses a parameter with a line break, a tab or more than four
    spaces in a row (error 132018), and an empty one."""
    text = re.sub(r"\s*[\r\n\t]+\s*", " — ", str(value if value is not None else "").strip())
    text = re.sub(r" {4,}", "   ", text)
    return text[:900] or "—"


def values_for(link, mapping):
    """The parameters for one message, or None when one is missing."""
    if not link or not isinstance(mapping, dict):
        return None
    out = []
    for name in link["vars"]:
        if name not in mapping:
            return None
        out.append(param_text(mapping[name]))
    return out
