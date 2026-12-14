"""Parenteral nutrition: the arithmetic, and the order of work (TPN_PLAN.md ت-١).

**Arithmetic only.** The doctor writes the amounts per kilo; this works out
what they come to — never whether they are right. There is no target here, no
starting dose, no ceiling: the department writes those (ت-٢), after its
clinical pharmacist has read them. The bounds below are typo guards — they
stop «1500» typed for «15.0», and say nothing clinical.

What is worked out, from the order's own numbers:

* **lipid** — mL/kg/day = g/kg/day ÷ (emulsion % ÷ 100); mL/day and mL/h over
  the lipid hours;
* **the aqueous part** (dextrose, amino acids, electrolytes) — the total fluid
  less the lipid volume; mL/day and mL/h over the aqueous hours;
* **glucose** — g/kg/day = GIR (mg/kg/min) × 60 × aqueous hours ÷ 1000, since
  a GIR is the rate while the infusion runs; and the dextrose concentration of
  the aqueous part, g ÷ mL × 100;
* **amino acids** — the concentration of the aqueous part, g ÷ mL × 100;
* **electrolytes** — mmol/day = mmol/kg/day × weight;
* **non-protein energy**, kcal/kg/day — only from factors a published source
  states (``SOURCE_ENERGY``): dextrose 3.4 kcal/g hydrated or 4 kcal/g
  anhydrous, which the pharmacy says once for the product it stocks
  (``DEXTROSE_SETTING``); a 20% lipid emulsion 10 kcal per gram of fat. Until
  the pharmacy has said which dextrose, and for any other emulsion strength,
  that part is shown as not worked out rather than guessed.

Compatibility (calcium with phosphate), osmolarity and stability depend on the
products and are not worked out here: the pharmacy checks them (ت-٢/ت-٣).
"""
from datetime import datetime

from app.extensions import db
from app.models.tpn import TpnOrder

SOURCE_ENERGY = ("Berlana D. Parenteral Nutrition Overview. Nutrients "
                 "2022;14(21):4480 (PMC9659055, CC BY) — §4.2 dextrose 3.4 "
                 "kcal/g hydrated, 4 kcal/g non-hydrated; §4.3 each gram of fat "
                 "in a 20% emulsion ≈ 10 kcal.")
SOURCES = (
    "NICE NG154 Neonatal parenteral nutrition (2020)",
    "ASPEN Guidelines for parenteral nutrition in preterm infants, JPEN 2023 (PMID 37610837)",
    "ASPEN Parenteral nutrition safety consensus recommendations, JPEN 2014 (PMID 24280129)",
    "ESPGHAN/ESPEN/ESPR/CSPEN guidelines on pediatric parenteral nutrition, Clin Nutr 2018",
)

#: The pharmacy says once which dextrose it stocks.
DEXTROSE_SETTING = "tpn:dextrose_form"
DEXTROSE_KCAL = {"hydrated": 3.4, "anhydrous": 4.0}
LIPID_KCAL_PER_G = {20.0: 10.0}

#: Typo guards — the largest number that could be meant, not a clinical limit.
GUARDS = {
    "weight_kg": (0.2, 150.0), "fluid_ml_kg": (1.0, 400.0), "gir": (0.0, 30.0),
    "amino_g_kg": (0.0, 10.0), "lipid_g_kg": (0.0, 10.0), "lipid_pct": (1.0, 50.0),
    "aqueous_hours": (1.0, 24.0), "lipid_hours": (1.0, 24.0),
    "sodium": (0.0, 30.0), "potassium": (0.0, 30.0), "calcium": (0.0, 30.0),
    "phosphate": (0.0, 30.0), "magnesium": (0.0, 30.0),
}
ELECTROLYTES = ("sodium", "potassium", "calcium", "phosphate", "magnesium")
REQUIRED = ("weight_kg", "fluid_ml_kg", "gir", "aqueous_hours")


class TpnError(ValueError):
    """A refusal with a key (``tpn.err_<key>``)."""


def _number(raw, key, required=False):
    text = ("" if raw is None else str(raw)).strip().replace(",", ".")
    if not text:
        if required:
            raise TpnError("missing_" + key)
        return None
    try:
        value = float(text)
    except ValueError:
        raise TpnError("number_" + key)
    low, high = GUARDS[key]
    if not (low <= value <= high):
        raise TpnError("range_" + key)
    return value


def read(form):
    """The order's numbers from a form, or a :class:`TpnError`."""
    out = {key: _number(form.get(key), key, key in REQUIRED) for key in GUARDS}
    out["amino_g_kg"] = out["amino_g_kg"] or 0.0
    out["lipid_g_kg"] = out["lipid_g_kg"] or 0.0
    if out["lipid_g_kg"]:
        if not out["lipid_pct"]:
            raise TpnError("missing_lipid_pct")
        if not out["lipid_hours"]:
            raise TpnError("missing_lipid_hours")
    else:
        out["lipid_pct"] = out["lipid_hours"] = None
    work(out)          # an order whose arithmetic does not close is refused
    out["note"] = (form.get("note") or "").strip()[:1000] or None
    return out


def dextrose_form():
    from app.models import Setting

    value = (Setting.get(DEXTROSE_SETTING) or "").strip()
    return value if value in DEXTROSE_KCAL else None


def set_dextrose_form(value):
    from app.models import Setting

    if value not in DEXTROSE_KCAL:
        raise TpnError("dextrose_form")
    Setting.set(DEXTROSE_SETTING, value)


def _r(value, places=1):
    return None if value is None else round(value, places)


def work(o, dextrose=None):
    """What an order comes to. ``o`` is a :class:`TpnOrder` or a dict of its
    numbers. Raises ``TpnError('no_aqueous')`` when the lipid alone uses the
    whole fluid — there is nothing left to carry the dextrose."""
    get = (lambda k: o.get(k)) if isinstance(o, dict) else (lambda k: getattr(o, k))
    w = get("weight_kg")
    fluid = get("fluid_ml_kg")
    lipid_g = get("lipid_g_kg") or 0.0
    pct = get("lipid_pct")
    lipid_ml_kg = (lipid_g / (pct / 100.0)) if lipid_g and pct else 0.0
    aq_ml_kg = fluid - lipid_ml_kg
    if aq_ml_kg <= 0:
        raise TpnError("no_aqueous")
    aq_hours = get("aqueous_hours")
    glucose_g_kg = get("gir") * 60.0 * aq_hours / 1000.0
    amino = get("amino_g_kg") or 0.0
    out = {
        "weight_kg": w,
        "fluid_ml_day": _r(fluid * w),
        "lipid_ml_kg": _r(lipid_ml_kg),
        "lipid_ml_day": _r(lipid_ml_kg * w),
        "lipid_rate": (_r(lipid_ml_kg * w / get("lipid_hours"), 2)
                       if lipid_ml_kg else None),
        "aq_ml_kg": _r(aq_ml_kg),
        "aq_ml_day": _r(aq_ml_kg * w),
        "aq_rate": _r(aq_ml_kg * w / aq_hours, 2),
        "glucose_g_kg": _r(glucose_g_kg, 2),
        "glucose_g_day": _r(glucose_g_kg * w, 2),
        "dextrose_pct": _r(glucose_g_kg / aq_ml_kg * 100.0, 1),
        "amino_g_day": _r(amino * w, 2),
        "amino_pct": _r(amino / aq_ml_kg * 100.0, 2),
        "electrolytes": [(k, get(k), _r(get(k) * w, 2)) for k in ELECTROLYTES
                         if get(k) is not None],
    }
    form = dextrose if dextrose is not None else dextrose_form()
    glucose_kcal = glucose_g_kg * DEXTROSE_KCAL[form] if form else None
    lipid_kcal = None
    if not lipid_g:
        lipid_kcal = 0.0
    elif pct is not None and float(pct) in LIPID_KCAL_PER_G:
        lipid_kcal = lipid_g * LIPID_KCAL_PER_G[float(pct)]
    out.update(
        dextrose_form=form,
        glucose_kcal=_r(glucose_kcal),
        lipid_kcal=_r(lipid_kcal),
        npe_kcal=(_r(glucose_kcal + lipid_kcal)
                  if glucose_kcal is not None and lipid_kcal is not None else None),
    )
    return out


# --- the order of work ------------------------------------------------------

def current(admission):
    """The open order of a stay, newest first — at most one is open."""
    return (TpnOrder.query.filter_by(admission_id=admission.id)
            .filter(TpnOrder.stopped_at.is_(None))
            .order_by(TpnOrder.written_at.desc()).first())


def history(admission, limit=10):
    return (TpnOrder.query.filter_by(admission_id=admission.id)
            .order_by(TpnOrder.written_at.desc()).limit(limit).all())


def write(admission, form, user=None, now=None):
    """A new order. The open one, if any, is stopped as replaced."""
    if not admission.is_open:
        raise TpnError("closed")
    numbers = read(form)
    now = now or datetime.utcnow()
    old = current(admission)
    if old is not None:
        _stop(old, user, "replaced", now)
    row = TpnOrder(admission_id=admission.id, patient_id=admission.patient_id,
                   written_at=now, written_by=getattr(user, "id", None),
                   **numbers)
    db.session.add(row)
    db.session.flush()
    return row


def _stop(row, user, reason, now):
    row.stopped_at = now
    row.stopped_by = getattr(user, "id", None)
    row.stop_reason = reason


def stop(row, user=None, reason=None, now=None):
    if not row.is_open:
        raise TpnError("stopped")
    _stop(row, user, (reason or "").strip()[:200] or "stopped",
          now or datetime.utcnow())
    return row


def verify(row, user=None, now=None):
    """A pharmacist read it. Not the doctor who wrote it — a second pair of
    eyes that is the first pair is not a check."""
    if not row.is_open:
        raise TpnError("stopped")
    if row.verified_at:
        raise TpnError("already_verified")
    if user is not None and row.written_by == getattr(user, "id", None):
        raise TpnError("own_order")
    row.verified_at = now or datetime.utcnow()
    row.verified_by = getattr(user, "id", None)
    return row


def prepare(row, user=None, batch=None, use_by=None, now=None):
    """The pharmacy made the bag up. Only after it was verified."""
    if not row.is_open:
        raise TpnError("stopped")
    if not row.verified_at:
        raise TpnError("not_verified")
    if row.prepared_at:
        raise TpnError("already_prepared")
    now = now or datetime.utcnow()
    if use_by is not None and use_by <= now:
        raise TpnError("use_by_past")
    row.prepared_at = now
    row.prepared_by = getattr(user, "id", None)
    row.batch = (batch or "").strip()[:80] or None
    row.use_by = use_by
    return row


def hang(row, user=None, now=None):
    """A nurse hung the bag — refused until the pharmacy has prepared it
    (the owner, 13 Dec 2026), and refused once its use-by time has passed."""
    if not row.is_open:
        raise TpnError("stopped")
    if not row.prepared_at:
        raise TpnError("not_prepared")
    if row.hung_at:
        raise TpnError("already_hung")
    now = now or datetime.utcnow()
    if row.use_by is not None and row.use_by <= now:
        raise TpnError("expired")
    row.hung_at = now
    row.hung_by = getattr(user, "id", None)
    return row


def pharmacy_queue():
    """Open orders waiting on the pharmacy: to verify, then to prepare."""
    from app.models import Admission

    rows = (TpnOrder.query.join(Admission, Admission.id == TpnOrder.admission_id)
            .filter(TpnOrder.stopped_at.is_(None), TpnOrder.prepared_at.is_(None),
                    Admission.discharged_at.is_(None))
            .order_by(TpnOrder.written_at).all())
    return ([r for r in rows if not r.verified_at],
            [r for r in rows if r.verified_at])
