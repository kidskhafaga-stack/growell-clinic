"""Lactose and gluten in a medicine, and the alert that reads them — the
owner's decision of 2 Dec 2026 (SPECIALTY_REVIEW_PLAN, «الجهاز الهضمي»):

    «أوصي بإضافتها، لكن لا نضع علامة عامة على الدواء دون مراجعة تركيبته» —
    contains lactose; contains gluten or documented wheat derivatives; free of
    both per the manufacturer's data; not known / not reviewed — «ويجب
    التفريق بين المادة الفعالة والمواد غير الفعالة (Excipients)».

So each product carries two answers, written by a person after reading its
composition, with the source they read beside them:

* empty — **not known / not reviewed** (the default; never read as free);
* ``free`` — free of it, per the manufacturer's data;
* ``excipient`` — in an inactive ingredient;
* ``active`` — the active substance itself.

Nothing is shipped and nothing is guessed from a name.

The owner's second decision (9 Dec 2026) — «فصل التنبيهين»: cow's milk
protein allergy is an immune reaction, not lactase deficiency, and
pharmaceutical lactose is usually refined free of milk protein. So:

* lactose intolerance        — a product containing lactose;
* congenital lactase deficiency (E73.0) — a product containing lactose,
  marked severe, on its own line;
* cow's milk protein allergy — **only** a product marked as containing cow's
  milk protein («ولا نُظهر تحذير CMPA لمجرد وجود اللاكتوز»);
* coeliac disease            — a product containing gluten.

Beside lactose the product also carries where its lactose comes from
(bovine / non-bovine / not known) and whether the maker confirmed the
composition (yes / no) — both written by a person, both shown on the line.

The alert («وُصف دواء يحتوي جلوتين/لاكتوز/بروتين لبن» on the digestive
panel) fires when the latest visit that prescribed anything wrote such a
product for such a child. It says which, and from where; what to do is the
doctor's.
"""
from app.extensions import db

STATUSES = ("free", "excipient", "active")
CONTAINS = ("excipient", "active")
KINDS = ("lactose", "gluten", "milk_protein")
LACTOSE_SOURCES = ("bovine", "non_bovine", "unknown")
VERIFIED = ("yes", "no")

#: How each condition is written on a child's file: words in the chronic
#: diseases or an open problem, or the ICD-10 code (``icd`` by its start,
#: ``icd_exact`` whole). The words are the catalogue's own condition names
#: (the digestive panel's ``conditions``) and their English, so the chip and
#: the problem list both match. Congenital lactase deficiency is read before
#: lactose intolerance, so E73.0 is never both.
CONDITIONS = {
    "coeliac": {"kind": "gluten", "words": ("سيلياك", "حساسية القمح", "coeliac", "celiac"),
                "icd": ("K90.0",)},
    "congenital_lactase": {"kind": "lactose", "severe": True,
                           "words": ("نقص اللاكتاز الخلقي", "نقص إنزيم اللاكتاز الخلقي",
                                     "congenital lactase"), "icd": ("E73.0",)},
    "lactose_intolerance": {"kind": "lactose", "words": ("عدم تحمل اللاكتوز", "عدم تحمّل اللاكتوز",
                                                          "lactose intolerance"),
                            "icd": ("E73.1", "E73.8", "E73.9"), "icd_exact": ("E73",)},
    "cmpa": {"kind": "milk_protein", "words": ("حساسية بروتين اللبن", "حساسية بروتين الحليب",
                                               "cow's milk", "cows milk", "cmpa"),
             "icd": ("Z91.011",)},
}


def status(drug, kind):
    value = getattr(drug, kind, None) if drug is not None else None
    return value if value in STATUSES else None


def clean(form):
    """``({kind: value, "lactose_source", "maker_verified"}, source, error)``
    from the drug form. A status other than «not known» needs the source it
    was read from."""
    out = {}
    for kind in KINDS:
        v = (form.get(kind) or "").strip()
        out[kind] = v if v in STATUSES else None
    marked = any(out.values())
    v = (form.get("lactose_source") or "").strip()
    out["lactose_source"] = v if v in LACTOSE_SOURCES else None
    v = (form.get("maker_verified") or "").strip()
    out["maker_verified"] = v if v in VERIFIED else None
    source = (form.get("excipient_source") or "").strip()[:160] or None
    if marked and not source:
        return out, source, "source"
    return out, source, None


def _matches(rule, text, icd):
    low = text.lower()
    word = next((w for w in rule["words"] if w.lower() in low), None)
    if word:
        return word
    if icd and (any(icd.startswith(c) for c in rule["icd"]) or icd in rule.get("icd_exact", ())):
        return icd
    return None


def conditions_on_file(patient_id):
    """``{condition: label}`` for what the file records."""
    from app.models import Patient, PatientProblem

    child = db.session.get(Patient, patient_id)
    texts = [(getattr(child, "chronic_diseases", None) or "", None)]
    for p in PatientProblem.query.filter_by(patient_id=patient_id).all():
        if p.status == "resolved":
            continue
        texts.append((f"{p.title or ''} {p.title_en or ''}", (p.icd_code or "").upper()))
    found = {}
    for cond, rule in CONDITIONS.items():
        for text, icd in texts:
            label = _matches(rule, text, icd)
            if label:
                found[cond] = label
                break
    if "congenital_lactase" in found and found.get("lactose_intolerance") == found["congenital_lactase"]:
        found.pop("lactose_intolerance")
    return found


SEVERE_CMPA = "شديدة"


def _severe_cmpa(patient_id):
    from app.utils.panel_alerts import _latest_panel_reading

    value, _ = _latest_panel_reading(patient_id, "cmpa_severity")
    return value == SEVERE_CMPA


def _drug_of(med):
    return med.drug


def lines(patient_id):
    """``{"date", "hits": [{"name", "kind", "where", "condition", "severe",
    "on_file", "source", "lactose_source", "maker_verified"}]}`` or ``None``.
    Congenital lactase deficiency comes first."""
    from app.models import Visit, VisitMedication

    on_file = conditions_on_file(patient_id)
    if not on_file:
        return None
    latest = (db.session.query(Visit.visit_date)
              .join(VisitMedication, VisitMedication.visit_id == Visit.id)
              .filter(VisitMedication.patient_id == patient_id)
              .order_by(Visit.visit_date.desc()).first())
    if latest is None:
        return None
    rows = (VisitMedication.query.join(Visit, VisitMedication.visit_id == Visit.id)
            .filter(VisitMedication.patient_id == patient_id, Visit.visit_date == latest[0]).all())
    hits = []
    for m in rows:
        drug = _drug_of(m)
        for cond, label in on_file.items():
            rule = CONDITIONS[cond]
            if cond == "lactose_intolerance" and "congenital_lactase" in on_file:
                continue
            where = status(drug, rule["kind"])
            if where in CONTAINS:
                hits.append({"name": m.name, "kind": rule["kind"], "where": where,
                             "condition": cond, "severe": bool(rule.get("severe")),
                             "on_file": label, "source": drug.excipient_source,
                             "lactose_source": getattr(drug, "lactose_source", None)
                             if rule["kind"] == "lactose" else None,
                             "maker_verified": getattr(drug, "maker_verified", None)})
    # Severe cow's milk protein allergy (the owner, 9 Dec): «يجب مراجعة مصدر
    # اللاكتوز واحتمال التلوث ببقايا البروتين وفق معلومات الشركة المصنعة» —
    # so a product with lactose not marked non-bovine gets a «review» line.
    # Severity is the doctor's choice on the digestive panel; nothing guessed.
    if "cmpa" in on_file and _severe_cmpa(patient_id):
        for m in rows:
            drug = _drug_of(m)
            where = status(drug, "lactose")
            if where in CONTAINS and getattr(drug, "lactose_source", None) != "non_bovine" \
                    and not any(h["name"] == m.name and h["kind"] == "milk_protein" for h in hits):
                hits.append({"name": m.name, "kind": "lactose", "where": where, "condition": "cmpa_severe",
                             "severe": False, "review": True, "on_file": on_file["cmpa"],
                             "source": drug.excipient_source,
                             "lactose_source": getattr(drug, "lactose_source", None) or "unknown",
                             "maker_verified": getattr(drug, "maker_verified", None)})
    hits.sort(key=lambda h: not h["severe"])
    return {"date": latest[0], "hits": hits, "severe": any(h["severe"] for h in hits)} if hits else None
