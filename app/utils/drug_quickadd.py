"""A drug that is not in the guide, added from the prescription line (ب-١٤).

The owner (22 Dec 2026): «لو في دواء عايز يكتب وهو دور عليه مش موجود … يضيفه،
يطلع له الحتة دي إن هو يضيفه ويبقى موجود … الجريدينس بتاعته ايه وتصنيفه ايه
… ويدوس يجيب تصنيفه كل بياناته من على النت».

A line typed as free text prints, and nothing can check it: no ingredient, so
no allergy, interaction or dose check. So when the search finds nothing:

1. **«يمكن قصدك»** — names close in spelling (a typo, the other script) from
   the guide, which already holds the Egyptian register. Most «missing» drugs
   are here.
2. **«ضيفه للدليل»** — the trade name, the ingredient, the form, the strength
   and the maker, saved as a product marked «محتاج مراجعة». The ingredient is
   tied to the reference only where its name matches one exactly, never by
   guess, so a dose calculator appears only where the reference has one.
3. **«🔎 هات بياناته»** — a proposal for those fields: from the register when a
   near name is there, else from the AI **with web search**, each field with
   the page it came from. A field the search did not back with a page it
   really opened is not filled. A person reads it and saves; nothing here
   saves by itself, and **no dose ever comes from here**.
4. The pharmacist or the manager reviews it (``reviewed``) on the drug guide.
"""
import difflib
import json
import re
from datetime import datetime

from sqlalchemy import func, or_

from app.extensions import db

KEY = "rx_quick_add"            # who may add from the prescription: doctors | admins | off
WHO = ("doctors", "admins", "off")
FIELDS = ("trade_name", "trade_name_ar", "generic_name", "form", "strength", "manufacturer", "drug_class")
NEAR_MAX = 8


# ------------------------------------------------------------ who
def who():
    from app.models import Setting
    v = (Setting.get(KEY) or "").strip()
    return v if v in WHO else "doctors"


def may_add(user):
    if not getattr(user, "is_authenticated", False):
        return False
    mode = who()
    if mode == "off":
        return False
    is_admin = user.role == "admin" or getattr(user, "is_owner", False)
    if mode == "admins":
        return is_admin
    return is_admin or user.role == "doctor"


def may_review(user):
    """The pharmacist or the manager."""
    return bool(getattr(user, "is_authenticated", False)
                and (user.role in ("admin", "pharmacy") or getattr(user, "is_owner", False)))


# ------------------------------------------------------------ near spelling
def _norm(text):
    """Lower case, Arabic letters folded (أ إ آ → ا, ة → ه, ى → ي), and no
    spaces or punctuation: «بروفين ٤٠٠» and «Brufen400» compare letter by letter."""
    t = (text or "").lower()
    t = re.sub("[أإآ]", "ا", t).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"[\W_]+", "", t)


def near(q, limit=NEAR_MAX):
    """Products in the guide whose name is close to ``q`` in spelling — what
    the plain «contains» search misses: a letter wrong, swapped or missing."""
    from app.models import Drug

    needle = _norm(q)
    if len(needle) < 3:
        return []
    # A typo rarely spares both the first two letters and the last two, so
    # the candidates are names that share either end — then ranked properly.
    heads = {needle[:2], needle[-2:]}
    conds = []
    for h in heads:
        conds += [func.lower(Drug.trade_name).like(f"%{h}%"), Drug.trade_name_ar.like(f"%{h}%")]
    rows = (Drug.query.filter(Drug.is_active.is_(True)).filter(or_(*conds))
            .limit(4000).all())
    scored = []
    for d in rows:
        best = max(difflib.SequenceMatcher(None, needle, _norm(n)[:len(needle) + 3]).ratio()
                   for n in (d.trade_name, d.trade_name_ar) if n)
        if best >= 0.72:
            scored.append((best, d))
    scored.sort(key=lambda x: (-x[0], (x[1].trade_name or "").lower()))
    return [d for _, d in scored[:limit]]


# ------------------------------------------------------------ the ingredient
def generic_for(name):
    """The reference's ingredient whose name matches exactly — or ``None``.
    Never a near guess: a dose calculator follows this link."""
    from app.models import GenericDrug

    n = (name or "").strip()
    if not n:
        return None
    low = n.lower()
    return (GenericDrug.query.filter(or_(func.lower(GenericDrug.name_en) == low,
                                         GenericDrug.name_ar == n)).first())


# ------------------------------------------------------------ add
def add(form, user):
    """Save the product from the prescription line. Returns ``(drug, error)``."""
    from app.models import ActivityLog, Drug
    from app.models.prescription import DRUG_FORMS

    vals = {k: (form.get(k) or "").strip()[:160] or None for k in FIELDS}
    if not vals["trade_name"] and vals["trade_name_ar"]:
        vals["trade_name"] = vals["trade_name_ar"]
    if not vals["trade_name"]:
        return None, "name"
    if vals["form"] and vals["form"] not in DRUG_FORMS:
        vals["form"] = None
    vals["strength"] = (vals["strength"] or "")[:60] or None
    vals["drug_class"] = (vals["drug_class"] or "")[:80] or None
    vals["manufacturer"] = (vals["manufacturer"] or "")[:120] or None
    # The same name and strength already in the guide is that product.
    same = (Drug.query.filter(func.lower(Drug.trade_name) == vals["trade_name"].lower())
            .filter(Drug.strength.is_(None) if not vals["strength"] else Drug.strength == vals["strength"])
            .first())
    if same is not None:
        return same, None
    g = generic_for(vals["generic_name"])
    sources = {}
    try:
        raw = json.loads(form.get("sources") or "{}")
        if isinstance(raw, dict):
            sources = {k: str(v)[:300] for k, v in raw.items()
                       if k in FIELDS and isinstance(v, str) and re.match(r"^https?://", v)}
    except ValueError:
        sources = {}
    d = Drug(trade_name=vals["trade_name"], trade_name_ar=vals["trade_name_ar"],
             generic_name=vals["generic_name"], generic_id=g.id if g else None,
             form=vals["form"], strength=vals["strength"], manufacturer=vals["manufacturer"],
             drug_class=vals["drug_class"], is_active=True,
             needs_review=True, added_by_id=user.id,
             details_source=json.dumps(sources, ensure_ascii=False) if sources else None)
    if g is not None:
        d.ingredients = [g]
    db.session.add(d)
    db.session.flush()
    ActivityLog.record("drug.quick_add", user_id=user.id, entity="drug", entity_id=d.id,
                       detail=f"{d.trade_name} | {d.generic_name or '-'} | linked={'yes' if g else 'no'}")
    return d, None


def review(drug, user):
    from app.models import ActivityLog

    drug.needs_review = False
    drug.reviewed_by_id = user.id
    drug.reviewed_at = datetime.utcnow()
    ActivityLog.record("drug.reviewed", user_id=user.id, entity="drug", entity_id=drug.id,
                       detail=drug.trade_name)


def waiting_count():
    from app.models import Drug
    return Drug.query.filter(Drug.needs_review.is_(True)).count()


# ------------------------------------------------------------ «هات بياناته»
def _from_register(q):
    """A product already in the guide with nearly this name: its own data,
    the guide (the Egyptian register) being the source."""
    rows = near(q, limit=1)
    if not rows:
        return None
    d = rows[0]
    if difflib.SequenceMatcher(None, _norm(q), _norm(d.trade_name)).ratio() < 0.85 and \
            difflib.SequenceMatcher(None, _norm(q), _norm(d.trade_name_ar)).ratio() < 0.85:
        return None
    vals = {"trade_name": d.trade_name, "trade_name_ar": d.trade_name_ar or "",
            "generic_name": d.generic_name or "", "form": d.form or "",
            "strength": d.strength or "", "manufacturer": d.manufacturer or "",
            "drug_class": d.drug_class or ""}
    return {"from": "register", "drug_id": d.id, "fields": {k: v for k, v in vals.items() if v},
            "sources": {}}


SYSTEM = (
    "You look up a medicine sold in Egypt for a clinic's drug guide. Search the web. "
    "Reply ONLY with compact JSON: {\"fields\": {\"trade_name\": \"...\", \"trade_name_ar\": \"...\", "
    "\"generic_name\": \"...\", \"form\": \"...\", \"strength\": \"...\", \"manufacturer\": \"...\", "
    "\"drug_class\": \"...\"}, \"sources\": {\"<field>\": \"<the URL of the page that says it>\"}}. "
    "generic_name is the active ingredient(s) in English, joined with ' + '. form is one of: "
    "{forms}. strength is what is printed on the pack (e.g. '250 mg/5 ml'). drug_class is a short "
    "pharmacological class in English. Leave out any field you did not read on a page you opened, "
    "and give for every field the URL of that page. Never give a dose, a frequency or an indication. "
    "If you cannot find the medicine, reply {\"fields\": {}, \"sources\": {}}."
)


def _host(url):
    from urllib.parse import urlparse
    h = (urlparse(url).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def lookup(q):
    """A proposal for the fields — never saved here. ``{"ok", "from",
    "fields", "sources"}``; a field without a page behind it is dropped."""
    from app.models.prescription import DRUG_FORMS
    from app.utils import ai as ai_utils

    q = (q or "").strip()[:120]
    if len(q) < 2:
        return {"ok": False, "error": "no_query"}
    found = _from_register(q)
    if found:
        return dict(found, ok=True)
    if not ai_utils.is_ready():
        return {"ok": False, "error": "ai_not_ready"}
    result = ai_utils.chat([{"role": "user", "content": q}],
                           system=SYSTEM.replace("{forms}", ", ".join(DRUG_FORMS)),
                           feature="rx_lookup", web=True)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error") or "ai_failed"}
    if not result.get("web"):
        # The provider cannot search: a name from its memory is not a source.
        return {"ok": False, "error": "no_web"}
    text = result.get("text") or ""
    try:
        start, end = text.find("{"), text.rfind("}")
        parsed = json.loads(text[start:end + 1]) if start >= 0 and end > start else {}
    except ValueError:
        parsed = {}
    fields = parsed.get("fields") if isinstance(parsed, dict) else None
    sources = parsed.get("sources") if isinstance(parsed, dict) else None
    fields = fields if isinstance(fields, dict) else {}
    sources = sources if isinstance(sources, dict) else {}
    opened = set(result.get("sources") or [])
    hosts = set(result.get("source_hosts") or [])
    for u in opened:
        hosts.add(_host(u))
    out, cites = {}, {}
    for k in FIELDS:
        v, src = fields.get(k), sources.get(k)
        if not isinstance(v, str) or not v.strip() or not isinstance(src, str):
            continue
        # Only a page the search really returned — a URL the model wrote
        # from memory is not a source.
        if src not in opened and _host(src) not in hosts:
            continue
        if k == "form" and v.strip().lower() not in DRUG_FORMS:
            continue
        out[k] = v.strip()[:160]
        cites[k] = src
    return {"ok": True, "from": "web", "fields": out, "sources": cites}
