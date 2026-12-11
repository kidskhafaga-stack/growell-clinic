"""What is in each vaccine **product** — its antigens, as data.

The owner, 10 Dec 2026: *«كل مستحضر يكون له مكوناته المناعية الخاصة، وليس
مجرد اسم لقاح عام … المكونات قابلة للإضافة والتعديل من لوحة الإدارة … لا
نفترض التكافؤ بين المستحضرات لمجرد اشتراكها في المكونات»*.

On the product (``VaccineBrand``), not the vaccine, because that is where it
differs: the government pentavalent carries whole-cell pertussis and hepatitis
B and no IPV, Pentaxim acellular pertussis and IPV and no hepatitis B — both
«pentavalent».

Where a product's antigens come from, first answer wins:

1. ``brand``  — the list the clinic ticked and saved for this product;
2. ``vaccine`` — the vaccine's own «مكونات اللقاح» (measles, mumps, rubella,
   varicella; ``utils/vaccine_components``), ticked by the clinic;
3. ``text``   — read from the product's composition text in the catalogue
   («6-valent DTaP-IPV-HepB-Hib»), combination antigens only;
4. ``code``   — read from the vaccine's own name (``by_code`` in the file).

Only (1) and (2) are somebody's decision; (3) and (4) are shown as «مقروء»
so the person who owns the catalogue can confirm them. Nothing here changes a
schedule, a due date or a certificate: it answers «what is in this vial», and
the cards that count a disease (polio, measles–mumps–rubella–varicella) and
the CDC table for immunodeficiency ask it.
"""
import json
import os
import re
from functools import lru_cache

_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data",
                     "vaccine_antigens.json")

SOURCES = ("brand", "vaccine", "text", "code")


class AntigenError(ValueError):
    """A list that cannot be saved; ``str()`` is the i18n key."""


@lru_cache(maxsize=1)
def data():
    with open(_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def order():
    return list(data()["order"])


def name(key, lang="ar"):
    names = data()["antigens"].get(key) or {}
    return names.get("en" if lang == "en" else "ar", key)


def short(key):
    return (data()["antigens"].get(key) or {}).get("short", key)


def parse(text):
    """A saved list («diphtheria,tetanus,…») read back: unknown words
    dropped, duplicates gone, in the file's order."""
    words = {w.strip().lower() for w in (text or "").split(",")}
    return [k for k in order() if k in words]


def read_text(text):
    """The combination antigens a composition text names, by whole word."""
    tokens = data()["text_tokens"]
    found = set()
    for word in re.split(r"[^0-9A-Za-z]+", text or ""):
        found.update(tokens.get(word.lower(), ()))
    return [k for k in order() if k in found]


def by_code(vaccine):
    if vaccine is None:
        return []
    return list(data()["by_code"].get((vaccine.code or "").upper(), []))


def read(vaccine, brand=None):
    """``{"keys": [...], "source": one of SOURCES or None}`` for a product;
    with no product, for the vaccine's preferred one (else the vaccine)."""
    if brand is None and vaccine is not None:
        brands = list(getattr(vaccine, "brands", None) or [])
        brand = next((b for b in brands if b.is_default),
                     brands[0] if brands else None)
    if vaccine is None and brand is not None:
        vaccine = brand.vaccine
    own = parse(getattr(brand, "antigens", None)) if brand is not None else []
    if own:
        return {"keys": own, "source": "brand"}
    if vaccine is not None:
        from app.utils.vaccine_components import parse as parse_components

        mine = parse_components(getattr(vaccine, "components", None))
        if mine:
            return {"keys": mine, "source": "vaccine"}
    if brand is not None:
        text = read_text(getattr(brand, "valency", None))
        if text:
            return {"keys": text, "source": "text"}
    code = by_code(vaccine)
    if code:
        return {"keys": code, "source": "code"}
    return {"keys": [], "source": None}


def antigens_of(vaccine, brand=None):
    return read(vaccine, brand)["keys"]


def has(vaccine, brand, key):
    return key in antigens_of(vaccine, brand)


def pertussis_kind(keys):
    """``"ap"``, ``"wp"``, ``"unknown"`` or ``None`` (no pertussis)."""
    keys = set(keys or ())
    if "pertussis_ap" in keys:
        return "ap"
    if "pertussis_wp" in keys:
        return "wp"
    if "pertussis" in keys:
        return "unknown"
    return None


def save(brand, form, user=None):
    """The clinic's list for one product. An empty list goes back to reading
    (text, then the vaccine's name). Logs before → after."""
    from app.extensions import db
    from app.models import ActivityLog

    keys = parse(",".join(form.getlist("antigens")))
    kinds = [k for k in keys if k in data()["pertussis_kinds"]]
    if len(kinds) > 1:
        raise AntigenError("vantigen.err_two_pertussis")
    before = brand.antigens or ""
    brand.antigens = ",".join(keys) or None
    after = brand.antigens or ""
    if before != after:
        ActivityLog.record(
            "vaccine.brand_antigens",
            user_id=getattr(user, "id", None),
            entity="vaccine_brand", entity_id=brand.id,
            detail=f"{brand.name}: {before or '—'} → {after or '—'}"[:500])
    db.session.flush()
    return before != after
