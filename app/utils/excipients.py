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

The alert («وُصف دواء يحتوي جلوتين/لاكتوز» on the digestive panel) fires
when the latest visit that prescribed anything wrote a product marked as
containing gluten for a child with coeliac disease on file, or lactose for a
child with lactose intolerance or cow's milk protein allergy on file. It says
which, and from where; what to do is the doctor's.
"""
from app.extensions import db

STATUSES = ("free", "excipient", "active")
CONTAINS = ("excipient", "active")
KINDS = ("lactose", "gluten")

#: How each condition is written on a child's file: words in the chronic
#: diseases or an open problem, or the ICD-10 code's start. The words are
#: the catalogue's own condition names (the digestive panel's ``conditions``)
#: and their English, so the chip and the problem list both match.
CONDITIONS = {
    "gluten": {"words": ("سيلياك", "حساسية القمح", "coeliac", "celiac"), "icd": ("K90.0",)},
    "lactose": {"words": ("حساسية بروتين اللبن", "cow's milk", "cmpa", "عدم تحمل اللاكتوز",
                          "lactose intolerance"), "icd": ("E73", "Z91.011")},
}


def status(drug, kind):
    value = getattr(drug, kind, None) if drug is not None else None
    return value if value in STATUSES else None


def clean(form):
    """``({kind: value}, source, error)`` from the drug form. A status other
    than «not known» needs the source it was read from."""
    out = {}
    for kind in KINDS:
        v = (form.get(kind) or "").strip()
        out[kind] = v if v in STATUSES else None
    source = (form.get("excipient_source") or "").strip()[:160] or None
    if any(out.values()) and not source:
        return out, source, "source"
    return out, source, None


def conditions_on_file(patient_id):
    """``{"gluten": label, "lactose": label}`` for what the file records."""
    from app.models import Patient, PatientProblem

    child = db.session.get(Patient, patient_id)
    texts = [(getattr(child, "chronic_diseases", None) or "", None)]
    for p in PatientProblem.query.filter_by(patient_id=patient_id).all():
        if p.status == "resolved":
            continue
        texts.append((f"{p.title or ''} {p.title_en or ''}", (p.icd_code or "").upper()))
    found = {}
    for kind, rule in CONDITIONS.items():
        for text, icd in texts:
            low = text.lower()
            word = next((w for w in rule["words"] if w.lower() in low), None)
            if word or (icd and any(icd.startswith(c) for c in rule["icd"])):
                found[kind] = word or icd
                break
    return found


def _drug_of(med):
    return med.drug


def lines(patient_id):
    """``{"date", "hits": [{"name", "kind", "where", "on_file"}]}`` or ``None``."""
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
        for kind in on_file:
            where = status(drug, kind)
            if where in CONTAINS:
                hits.append({"name": m.name, "kind": kind, "where": where, "on_file": on_file[kind],
                             "source": drug.excipient_source})
    return {"date": latest[0], "hits": hits} if hits else None
