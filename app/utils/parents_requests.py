"""«اطلب من العيادة» — what a family asks for from its page outside
(PARENTS_ONLINE_PLAN.md أ-٥, §3-د).

* The clinic chooses, per kind, whether it is offered at all, free or a
  service from its own price list, and whether the paper waits for the
  payment. Nothing is offered until somebody switches it on: a clinic that
  updates sees no new button on its families' pages.
* The page carries the kinds on offer; the family's request reaches the
  Worker as its type only (and, on a family page, an opaque token for the
  child). :func:`pull` collects them, here every few minutes on the same
  heartbeat as the message queue.
* «إصدار» closes a certificate or a vaccination report and opens the paper.
  A medical report is written and approved by the doctor; the request
  closes on its own when the doctor issues one for that child.
* A paid request opens an ordinary unpaid invoice. Whether it was paid is
  what the cashier records — the program never assumes it.
"""
import hashlib
import hmac
import json
from datetime import datetime, timedelta

from app.extensions import db

KINDS = ("cert", "vrep", "med", "appt", "vax")
#: The papers — closed at this screen. «اطلب ميعاد» (أ-١٢) is not one: it
#: goes into «طلبات المواعيد» and is booked there.
PAPERS = ("cert", "vrep", "med")
#: The module each kind needs (``utils/facility.py``).
MODULE = {"cert": "vaccinations", "vrep": "vaccinations", "med": "visits",
          "appt": "appointments", "vax": "vaccinations"}
#: أ-٩: how many of the program's own suggestions the page shows.
VAX_MAX = 4
#: The campaign tag on the lead a vaccine question opens.
VAX_TAG = "parents-vax"
PAYS = ("free", "paid")
WHENS = ("before", "later")
TICK_KEY = "parents_requests_tick"
#: How long a closed request still shows on the family's page.
SHOW_DAYS = 30

LABELS = {
    "cert": ("شهادة تطعيمات", "Vaccination certificate"),
    "vrep": ("تقرير تطعيمات", "Vaccination report"),
    "med": ("تقرير طبي", "Medical report"),
    "appt": ("طلب ميعاد", "Ask for an appointment"),
    "vax": ("سؤال عن تطعيم", "Question about a vaccine"),
}


def _key(kind):
    return f"parents_req_{kind}"


def config(kind):
    """``{"on", "pay", "service_id", "when"}`` for ``kind`` — off until the
    clinic turns it on."""
    from app.models import Setting

    try:
        raw = json.loads(Setting.get(_key(kind)) or "{}")
    except (TypeError, ValueError):
        raw = {}
    pay = raw.get("pay") if raw.get("pay") in PAYS else "free"
    when = raw.get("when") if raw.get("when") in WHENS else "later"
    try:
        service_id = int(raw.get("service_id") or 0) or None
    except (TypeError, ValueError):
        service_id = None
    if kind == "vax":  # answered by a person; no money asked here
        return {"on": bool(raw.get("on")), "pay": "free", "service_id": None, "when": "later"}
    if kind == "appt":
        # ي-٤ — a booking may ask for a deposit: the consultation's price, or
        # a smaller amount typed beside it. Into the family's account.
        try:
            deposit = round(max(float(raw.get("deposit") or 0), 0), 2)
        except (TypeError, ValueError):
            deposit = 0.0
        return {"on": bool(raw.get("on")), "pay": pay if service_id else "free",
                "service_id": service_id, "when": "later", "deposit": deposit}
    return {"on": bool(raw.get("on")), "pay": pay if service_id else "free",
            "service_id": service_id, "when": when}


def save_config(kind, on, pay, service_id, when, deposit=None):
    from app.models import Setting

    try:
        service_id = int(service_id or 0) or None
    except (TypeError, ValueError):
        service_id = None
    value = {"on": bool(on), "pay": pay if pay in PAYS else "free",
             "service_id": service_id, "when": when if when in WHENS else "later"}
    if kind == "appt":
        try:
            value["deposit"] = round(max(float(str(deposit or 0).replace(",", ".")), 0), 2)
        except (TypeError, ValueError):
            value["deposit"] = 0.0
    Setting.set(_key(kind), json.dumps(value, sort_keys=True))
    return value


# ------------------------------------------- §3-ي «ادفع أونلاين» (إنستاباي ومحفظة)
PAY_ON_KEY = "parents_pay_on"
PAY_INSTAPAY_KEY = "parents_pay_instapay"
PAY_WALLET_KEY = "parents_pay_wallet"
PAY_NAME_KEY = "parents_pay_name"
PAY_METHODS = ("instapay", "wallet")
PAY_STATES = ("claimed", "ok", "no")


def _clean_line(raw, n):
    return " ".join(str(raw or "").replace("<", "").replace(">", "").split())[:n]


def pay_config():
    """Where the clinic takes money online: ``{"on", "instapay", "wallet",
    "name", "methods"}``. Off until the clinic turns it on and writes at least
    one of the two, and never without the finance part — the payment is
    recorded on a bill."""
    from app.models import Setting
    from app.utils.facility import module_enabled

    insta = _clean_line(Setting.get(PAY_INSTAPAY_KEY), 80)
    wallet = _clean_line(Setting.get(PAY_WALLET_KEY), 40)
    methods = [m for m, v in (("instapay", insta), ("wallet", wallet)) if v]
    on = Setting.get(PAY_ON_KEY) == "1" and bool(methods) and module_enabled("finance")
    return {"on": on, "instapay": insta, "wallet": wallet,
            "name": _clean_line(Setting.get(PAY_NAME_KEY), 60), "methods": methods,
            "wanted": Setting.get(PAY_ON_KEY) == "1"}


def save_pay_config(on, instapay, wallet, name):
    """Keep the four settings; returns the list of what changed."""
    from app.models import Setting

    fields = {PAY_ON_KEY: "1" if on else "0", PAY_INSTAPAY_KEY: _clean_line(instapay, 80),
              PAY_WALLET_KEY: _clean_line(wallet, 40), PAY_NAME_KEY: _clean_line(name, 60)}
    changed = []
    for k, v in fields.items():
        if (Setting.get(k) or "") != v:
            changed.append(f"{k}: {(Setting.get(k) or '')[:40]!r} → {v[:40]!r}")
            Setting.set(k, v)
    return changed


def pay_info():
    """What a family's page carries when the clinic takes money online —
    ``None`` otherwise."""
    c = pay_config()
    if not c["on"]:
        return None
    return {"instapay": c["instapay"], "wallet": c["wallet"], "name": c["name"], "methods": c["methods"]}


def req_token(req_id):
    """A request on the family's page, as the Worker sees it: twelve hex
    characters, never the row's number."""
    from flask import current_app

    secret = (current_app.config.get("SECRET_KEY") or "pediapro").encode()
    return hmac.new(secret, f"pp-req:{req_id}".encode(), hashlib.sha256).hexdigest()[:12]


def pay_code(req):
    """What the family writes in the transfer's note, so the desk can find
    it in the bank app: short, and the same on the page and the screen."""
    return f"R{req.id}"


def deposit_amount():
    """ي-٤ — the deposit a booking asks for: the amount typed beside «طلب
    ميعاد», at most the consultation's price, else that price. ``0`` when
    the clinic asks for none."""
    cfg = config("appt")
    svc = _service(cfg)
    if svc is None:
        return 0.0
    price = float(svc.price or 0)
    want = cfg.get("deposit") or 0
    return round(min(want, price) if 0 < want and price > 0 else (want or price), 2)


def price_of(req):
    """The request's price, from its bill when there is one, else from the
    service it is tied to; 0 when it is free. A booking's is its deposit —
    what the family said it paid, once it said so."""
    if req.kind == "appt":
        if req.pay_state in ("claimed", "ok") and req.pay_amount:
            return float(req.pay_amount)
        return deposit_amount()
    inv = req.invoice
    if inv is not None:
        return inv.balance if inv.status != "paid" else inv.total
    svc = _service(config(req.kind))
    return float(svc.price or 0) if svc is not None else 0.0


def _module_on(kind):
    from app.utils.facility import module_enabled

    return module_enabled(MODULE[kind])


def _service(cfg):
    from app.models import Service

    if cfg["pay"] != "paid" or not cfg["service_id"]:
        return None
    return db.session.get(Service, cfg["service_id"])


def offered():
    """The kinds the clinic offers right now, in order."""
    return [k for k in KINDS if config(k)["on"] and _module_on(k)]


def asks():
    """What the family's page shows: a button per kind on offer, with the
    price line when there is one."""
    out = []
    for k in offered():
        cfg = config(k)
        ar, en = LABELS[k]
        svc = _service(cfg)
        if k == "appt":
            note = "طلب ميعاد: الاستقبال هيكلمكم يأكد الميعاد."
            note_en = "Appointment: the reception will call you to confirm the time."
            dep = deposit_amount() if pay_info() is not None else 0
            if dep > 0:
                note += f" تقدروا تدفعوا عربون {dep:g} ج.م أونلاين بعد الطلب، وبيتخصم من الكشف."
                note_en += f" You can pay a {dep:g} EGP deposit online after asking; it comes off the visit."
        elif k == "vax":
            # Not a button of its own: the page puts one beside each vaccine
            # suggested for the child (``vax_for_page``).
            note, note_en = "", ""
        elif svc is not None and (svc.price or 0) > 0:
            price = f"{svc.price:g}"
            if cfg["when"] == "before":
                note = f"{ar}: {price} ج.م — تتدفع في الاستقبال قبل الاستلام"
                note_en = f"{en}: {price} EGP — paid at the reception before collecting"
            else:
                note = f"{ar}: {price} ج.م — تتدفع في الاستقبال"
                note_en = f"{en}: {price} EGP — paid at the reception"
        else:
            note, note_en = "", ""
        out.append({"t": k, "label": ar, "label_en": en, "note": note, "note_en": note_en})
    return out


def kid_token(patient_id):
    """The child on a family page, as the Worker sees it: sixteen hex
    characters nobody outside can turn back into the child."""
    from flask import current_app

    secret = (current_app.config.get("SECRET_KEY") or "pediapro").encode()
    return hmac.new(secret, f"pp-kid:{patient_id}".encode(), hashlib.sha256).hexdigest()[:16]


def for_page(patient):
    """The child's requests as the page shows them: what is waiting, and
    what was closed in the last :data:`SHOW_DAYS` days."""
    from app.models import ParentRequest

    since = datetime.utcnow() - timedelta(days=SHOW_DAYS)
    rows = (ParentRequest.query.filter(ParentRequest.patient_id == patient.id,
                                       ParentRequest.status != "cancelled",
                                       db.or_(ParentRequest.status == "new",
                                              ParentRequest.done_at >= since))
            .order_by(ParentRequest.asked_at.desc()).limit(12).all())
    return [_row(r) for r in rows]


def _row(r):
    out = {"t": r.kind, "label": LABELS[r.kind][0], "label_en": LABELS[r.kind][1],
           "at": r.asked_at.date().isoformat(), "state": "done" if r.status == "done" else "new"}
    if r.kind == "appt":
        out.update(_appt_state(r))
        # ي-٤ — the deposit, while the booking stands (or once it was paid).
        if r.status == "new" and (out.get("state") != "call" or r.pay_state == "ok"):
            out.update(_pay_state(r))
    elif r.kind == "vax":
        out.update(_vax_state(r))
    elif r.status == "new" and r.kind in PAPERS:
        out.update(_pay_state(r))
    return out


def _pay_state(r):
    """§3-ي — a paid request still open: its price, its code, and whether it
    can be paid online, waits for the desk, or was not found."""
    price = price_of(r)
    if price <= 0:
        return {}
    if paid(r) or r.pay_state == "ok":
        return {"pay": "ok", "price": round(price, 2)}
    if pay_info() is None:
        return {}
    return {"pay": {"claimed": "wait", "no": "no"}.get(r.pay_state, ""), "price": round(price, 2),
            "rq": req_token(r.id), "code": pay_code(r)}


def _vax_state(r):
    """A vaccine question, for the family: which vaccine, and whether the
    clinic got back to them — read from the lead a person works."""
    v = r.vaccine
    out = {"v": r.vaccine_id}
    if v is not None:
        out["label"] = f"{LABELS['vax'][0]}: {v.name_ar}"
        out["label_en"] = f"{LABELS['vax'][1]}: {v.name_en or v.name_ar}"
    lead = r.lead
    if r.status == "done" or (lead is not None and lead.stage not in ("new",)):
        out["state"] = "booked" if lead is not None and lead.stage == "converted" else "answered"
    return out


# ------------------------------------------------------- أ-٩ the vaccines
def vax_for_page(patient):
    """The optional vaccines the program itself suggests for this child now
    (``vaccine_suggest.for_patient``, the same list the doctor sees), each
    with its neutral line — what it protects from — and the clinic's brands.
    Nothing is said about a brother or sister and no score is shown: the
    page is the family's, and the order is the only trace of the ranking."""
    from app.models import VaccineBrand
    from app.models.vaccine_plan import VaccinePlanItem
    from app.utils import vaccine_suggest
    from app.utils.clock import local_today
    from app.utils.vaccines import patient_plan

    if patient.date_of_birth is None:
        return []
    plan = patient_plan(patient, "ar")
    on_plan = {row.vaccine_id for row in VaccinePlanItem.query.filter_by(patient_id=patient.id)}
    picks = [(v, True) for v in season_due(patient)]
    seen = {v.id for v, _ in picks}
    picks += [(s["vaccine"], False) for s in vaccine_suggest.for_patient(patient, plan, on_plan)
              if s["vaccine"].id not in seen]
    year = local_today().year
    out = []
    for v, season in picks[:VAX_MAX]:
        brands = [b for b in VaccineBrand.query.filter_by(vaccine_id=v.id)
                  .order_by(VaccineBrand.is_default.desc(), VaccineBrand.name)
                  if not b.is_discontinued][:3]
        covers = (v.diseases_covered or "").strip()
        if season:
            line = f"🍂 تذكير موسمي: جه وقت {v.name_ar} لموسم \u2066{year}\u2069، وبيتكرر كل سنة."
            line_en = f"🍂 Seasonal reminder: time for {v.name_en or v.name_ar} for the {year} season; it is repeated every year."
        else:
            line = f"بيحمي من: {covers}" if covers else ""
            line_en = f"Protects against: {covers}" if covers else ""
        out.append({"v": v.id, "n": v.name_ar, "n_en": v.name_en or v.name_ar,
                    "line": line, "line_en": line_en,
                    "brands": [b.name for b in brands],
                    "brands_en": [b.name_en or b.name for b in brands]})
    return out


def season_on():
    """«دعوة الموسم»: the clinic keeps the seasonal-vaccine message switched
    on (الرسائل ← المناسبات ← «تطعيم موسمي»). The parents' page asks about
    the season only while it is."""
    from app.models import MessageTemplate

    return MessageTemplate.query.filter_by(is_system=True, occasion="vaccine_seasonal",
                                           is_active=True).first() is not None


def season_due(patient):
    """The seasonal vaccines this child is owed this season, from the same
    reminders the clinic sends (``patient_due_reminders``): a course the
    clinic took on whose annual recall came round, or whose second dose this
    season is due. Nothing for a child who never had it — the suggestions
    already speak for those — and nothing while «دعوة الموسم» is off."""
    from app.utils.vaccines import patient_due_reminders

    if patient.date_of_birth is None or not season_on():
        return []
    out = []
    for r in patient_due_reminders(patient, "ar"):
        v = r["vaccine"]
        if v.is_seasonal and r["status"] in ("seasonal", "due", "overdue") and v not in out:
            out.append(v)
    return out


def _vax_lead(patient, vaccine):
    """Write the question down where customer service works (``utils/leads``)
    — only when the clinic runs the messages module. ``None`` when there is
    nobody to get back to or no such screen; the request is kept either way."""
    from app.utils import leads
    from app.utils.facility import module_enabled

    if not module_enabled("messages"):
        return None
    phone = getattr(patient, "contact_phone", None)
    child = patient.display_name("ar")
    try:
        lead, _ = leads.open_lead(None, "", {"phone": phone} if phone else {}, "parents_page",
                                  source_kind="message", campaign=VAX_TAG,
                                  interest=f"استفسار عن تطعيم: {vaccine.name_ar} — {child}"[:200],
                                  message=f"💬 {vaccine.name_ar} — من صفحة الأهل ({child})",
                                  patient=patient)
    except ValueError:
        return None
    return lead


def vax_whatsapp(lead, lang="ar"):
    """The ready reply for a vaccine question — for a person to read, change
    and send. ``None`` when there is no number."""
    from app.models import ParentRequest, Setting
    from app.utils.whatsapp import first_name_of, normalize_phone, wa_link

    row = ParentRequest.query.filter_by(lead_id=lead.id, kind="vax").order_by(ParentRequest.id.desc()).first()
    if row is None or row.patient is None or row.vaccine is None:
        return None
    phone = row.patient.contact_phone
    phone = normalize_phone(phone) if phone else None
    if not phone:
        return None
    clinic = (Setting.get("clinic_name_ar") or Setting.get("clinic_name") or "").strip()
    child = first_name_of(row.patient.display_name(lang))
    if lang == "en":
        text = (f"Hello, about your question on the {row.vaccine.name_en or row.vaccine.name_ar} vaccine for {child}: "
                f"we are happy to explain it and book a time that suits you.\n{clinic}")
    else:
        text = (f"أهلاً بحضرتك، بخصوص سؤالكم عن تطعيم {row.vaccine.name_ar} لـ {child}: "
                f"يسعدنا نشرحلكم ونحجزلكم ميعاد يناسبكم.\n{clinic}")
    return wa_link(phone, text.strip())


def _appt_state(r):
    """Where a booking request stands, for the family: booked (with the day
    and time), «call the clinic» when the desk said no, else waiting. The
    reason the desk gave stays inside the clinic."""
    from app.models.appointment import ACTIVE_STATUSES

    b = r.booking_request
    if b is None or b.status not in ("booked", "declined"):
        return {"state": "new"}
    if b.status == "declined":
        return {"state": "call"}
    a = b.appointment
    if a is None:
        return {"state": "booked"}
    if a.status not in ACTIVE_STATUSES:
        return {"state": "call"}
    when = a.appt_date.isoformat() + " · " + a.appt_time.strftime("%H:%M")
    return {"state": "booked", "note": "\u2066" + when + "\u2069", "note_en": when}


# ------------------------------------------------------------- pulling
def pull():
    """Collect the families' requests from the Worker and keep them.
    Returns ``{"new": n, "dropped": n}``. Raises
    ``parents_outside.OutsideError`` when the Worker does not answer."""
    from app.models import Family, ParentPage, ParentRequest
    from app.utils import notifications
    from app.utils import parents_outside as po

    status, data = po._call("GET", "/api/reqs")
    if status == 401:
        raise po.OutsideError("key_mismatch")
    if status != 200:
        raise po.OutsideError(f"pull_refused ({status})")
    taken, new, dropped = [], 0, 0
    claims, touched = [], []
    for r in data.get("reqs") or []:
        key = str(r.get("key") or "")
        if not key.startswith("q:"):
            continue
        taken.append(key)
        kind = r.get("t")
        if kind == "pay":          # §3-ي — after the requests it may name
            claims.append(r)
            continue
        page = ParentPage.query.filter_by(kind=r.get("kind"), page_id=r.get("id")).first()
        vaccine = None
        if kind == "vax":
            from app.models import Vaccine
            try:
                vaccine = db.session.get(Vaccine, int(r.get("v")))
            except (TypeError, ValueError):
                vaccine = None
        if kind not in KINDS or page is None or ParentRequest.query.filter_by(remote_key=key).first():
            dropped += 1
            continue
        patient, family_id = None, None
        if page.kind == "p":
            patient = page.patient
            family_id = getattr(patient, "family_id", None)
        elif page.kind == "f" and page.family_id:
            family = db.session.get(Family, page.family_id)
            family_id = page.family_id
            patient = next((k for k in (family.patients if family else [])
                            if kid_token(k.id) == r.get("k")), None)
        if patient is None or (kind == "vax" and vaccine is None):
            dropped += 1
            continue
        if kind == "vax" and ParentRequest.query.filter_by(
                patient_id=patient.id, kind="vax", vaccine_id=vaccine.id, status="new").first():
            dropped += 1          # the same question, still waiting
            continue
        try:
            asked = datetime.utcfromtimestamp(int(r.get("at")))
        except (TypeError, ValueError, OverflowError):
            asked = datetime.utcnow()
        row = ParentRequest(patient_id=patient.id, family_id=family_id, kind=kind,
                            page_kind=page.kind, page_id=page.page_id,
                            remote_key=key, asked_at=asked)
        if kind == "appt":
            row.booking_request = _booking_for(patient)
        elif kind == "vax":
            row.vaccine_id = vaccine.id
            lead = _vax_lead(patient, vaccine)
            row.lead_id = lead.id if lead is not None else None
        db.session.add(row)
        new += 1
        if kind in PAPERS:
            touched.append(row)
    db.session.flush()
    paid_claims = 0
    for r in claims:
        got = _take_claim(r)
        if got is not None:
            paid_claims += 1
            touched.append(got)
        else:
            dropped += 1
    db.session.commit()
    if taken:
        po._call("DELETE", "/api/reqs", {"keys": taken})
    if new or paid_claims:
        notifications.invalidate()
    # §3-ي — a paid request just in, or a «دفعت» just taken: the page is
    # sealed again so it offers the payment, or says it waits for the desk.
    if pay_info() is not None:
        seen = set()
        for req in touched:
            if req.patient_id not in seen and (req.pay_state == "claimed" or price_of(req) > 0):
                seen.add(req.patient_id)
                republish(req)
    out = {"new": new, "dropped": dropped}
    if paid_claims:
        out["pay"] = paid_claims
    return out


def _take_claim(r):
    """«دفعت» from the page: kept on the request it names, waiting for a
    person; returns that request, or ``None`` when refused — the request is
    not this page's, is closed, is already paid, or the method is not one the
    clinic takes."""
    from app.models import Family, ParentPage, ParentRequest, Payment

    page = ParentPage.query.filter_by(kind=r.get("kind"), page_id=r.get("id")).first()
    cfg = pay_config()
    method = r.get("m")
    ref = Payment.clean_reference(method, r.get("ref")) if method in cfg["methods"] else None
    if page is None or not cfg["on"] or not ref or len(ref) < 3:
        return None
    if page.kind == "p":
        kids = [page.patient] if page.patient is not None else []
    else:
        family = db.session.get(Family, page.family_id) if page.family_id else None
        kids = [k for k in (family.patients if family else []) if kid_token(k.id) == r.get("k")]
    rq = str(r.get("rq") or "")
    for kid in kids:
        for req in ParentRequest.query.filter_by(patient_id=kid.id, status="new").all():
            if req_token(req.id) != rq:
                continue
            if req.kind not in PAPERS and not (req.kind == "appt" and _deposit_open(req)):
                return None
            if paid(req) or req.pay_state in ("claimed", "ok") or price_of(req) <= 0:
                return None
            try:
                at = datetime.utcfromtimestamp(int(r.get("at")))
            except (TypeError, ValueError, OverflowError):
                at = datetime.utcnow()
            req.pay_state, req.pay_method, req.pay_ref, req.pay_at = "claimed", method, ref, at
            req.pay_amount, req.pay_by, req.pay_decided_at = round(price_of(req), 2), None, None
            return req
    return None


def _booking_for(patient):
    """«اطلب ميعاد» into «طلبات المواعيد», as a request: a person books it,
    with every check the booking screen makes. A child whose heart review a
    doctor dated (أ-١٢) asks for that day; the desk can change it."""
    from app.utils import booking_requests, parents_cards

    wanted, words = None, "طلب ميعاد من صفحة الأهل."
    win = parents_cards.heart_window(patient)
    if win is not None:
        due, due_to = win
        if due_to and due_to > due:
            # «من… لحد…»: the window's first day, or today once it is open.
            from app.utils.clock import local_today
            today = local_today()
            wanted = today if due <= today <= due_to else due
            words = f"طلب ميعاد من صفحة الأهل — مراجعة القلب (من {due.isoformat()} لحد {due_to.isoformat()})."
        else:
            wanted, words = due, f"طلب ميعاد من صفحة الأهل — مراجعة القلب ({due.isoformat()})."
    return booking_requests.take(None, patient_id=patient.id, wanted_date=wanted,
                                 message=words, source="parents")


def maybe_pull(min_gap_minutes=5):
    """The heartbeat: at most every five minutes, one process at a time,
    and never an error on the screen that happened to call it."""
    from app.models import Setting
    from app.utils import parents_outside as po

    if not po.configured() or not offered():
        return None
    try:
        now = datetime.utcnow()
        last = Setting._read(TICK_KEY)
        if last:
            try:
                if now - datetime.fromisoformat(last) < timedelta(minutes=min_gap_minutes):
                    return None
            except ValueError:
                pass
        if not Setting.swap(TICK_KEY, last, now.isoformat()):
            db.session.rollback()
            return None
        db.session.commit()
        return pull()
    except Exception:  # noqa: BLE001 — a heartbeat never breaks a screen
        db.session.rollback()
        return None


def any_on():
    """Is any kind turned on? Read off the every-page settings — no query."""
    return any(config(k)["on"] for k in KINDS)


def waiting_count():
    from app.models import ParentRequest

    return (ParentRequest.query.filter(ParentRequest.status == "new",
                                       ParentRequest.kind.in_(PAPERS)).count())


# ------------------------------------------------------------- closing
class RequestError(ValueError):
    """Why a request could not be closed (an i18n key's last part)."""


def bill(req, user):
    """The request's unpaid invoice, made the first time. ``None`` when the
    kind is free or the clinic has no finance."""
    from app.models import Invoice, InvoiceItem
    from app.utils.facility import module_enabled
    from app.utils.finance import generate_invoice_number
    from app.utils.sequences import claim

    if req.invoice_id:
        return req.invoice
    svc = _service(config(req.kind))
    if svc is None or not module_enabled("finance"):
        return None
    invoice = Invoice(patient_id=req.patient_id, created_by=getattr(user, "id", None))
    claim(invoice, "invoice_number", generate_invoice_number)
    db.session.add(InvoiceItem(invoice_id=invoice.id, service_id=svc.id,
                               description=(svc.name or LABELS[req.kind][0])[:200],
                               unit_price=svc.price or 0, quantity=1))
    db.session.flush()
    invoice.recalc_status()
    req.invoice_id = invoice.id
    return invoice


def _deposit_open(req):
    """ي-٤ — a booking request whose deposit can still be paid: the clinic
    asks for one and the booking was not declined or cancelled."""
    from app.utils import booking_deposit

    if deposit_amount() <= 0:
        return False
    b = req.booking_request
    return b is None or not booking_deposit.is_closed(b)


def paid(req):
    inv = req.invoice
    return inv is not None and inv.status == "paid"


def confirm_pay(req, user):
    """«وصل»: somebody looked in the bank or wallet app and saw the money.
    The request's bill is made if it is not yet, and the payment recorded on
    it with the method and the transaction number — the same way the till
    records one. Raises :class:`RequestError`."""
    from app.models import ActivityLog, CashAccount, CashierShift, Payment
    from app.utils import money

    if req.status != "new":
        raise RequestError("not_open")
    if req.pay_state != "claimed":
        raise RequestError("no_claim")
    if req.kind == "appt":
        return _confirm_deposit(req, user)
    invoice = bill(req, user)
    if invoice is None:
        raise RequestError("no_bill")
    invoice.recalc_status()
    owed = invoice.balance
    if owed > 0:
        till = CashAccount.for_method(req.pay_method)
        shift = CashierShift.open_for(user.id) or CashierShift.any_open()
        invoice.payments.append(Payment(
            amount=money.pounds(money.piastres(owed)), method=req.pay_method,
            reference=Payment.clean_reference(req.pay_method, req.pay_ref),
            notes=f"أونلاين من صفحة الأهل · {pay_code(req)}"[:200],
            received_by=user.id, shift_id=shift.id if shift else None,
            account_id=till.id if till else None))
        invoice.recalc_status()
    req.pay_state, req.pay_by, req.pay_decided_at = "ok", user.id, datetime.utcnow()
    ActivityLog.record("parents_request.pay_ok", user_id=user.id, entity="patient",
                       entity_id=req.patient_id,
                       detail=f"{req.kind}:{req.id} {req.pay_method} {req.pay_ref} {owed:g} → {invoice.invoice_number}")
    db.session.commit()
    republish(req)
    return invoice


def _confirm_deposit(req, user):
    """ي-٤ — «وصل» on a booking's deposit: into the family's account, tied to
    the booking, so the visit is paid from it at the till. Returns ``None``
    (there is no bill)."""
    from app.models import ActivityLog, CashAccount, CashierShift
    from app.utils import booking_deposit, patient_credit

    b = req.booking_request
    till = CashAccount.for_method(req.pay_method)
    shift = CashierShift.open_for(user.id) or CashierShift.any_open()
    pounds = round(req.pay_amount or price_of(req), 2)
    if b is not None and b.patient is not None:
        try:
            row = booking_deposit.take(b, pounds, req.pay_method, req.pay_ref, user,
                                       shift_id=shift.id if shift else None,
                                       account_id=till.id if till else None,
                                       note_extra=f"صفحة الأهل {pay_code(req)}")
        except booking_deposit.DepositError as err:
            raise RequestError("deposit_" + str(err)) from err
    else:
        try:
            row = patient_credit.take(req.patient, pounds, method=req.pay_method, user=user,
                                      shift_id=shift.id if shift else None,
                                      account_id=till.id if till else None,
                                      note=f"عربون حجز من صفحة الأهل · {pay_code(req)} · {req.pay_ref}")
        except patient_credit.CreditError as err:
            raise RequestError("deposit_" + str(err)) from err
    req.pay_state, req.pay_by, req.pay_decided_at = "ok", user.id, datetime.utcnow()
    ActivityLog.record("parents_request.pay_ok", user_id=user.id, entity="patient",
                       entity_id=req.patient_id,
                       detail=f"appt:{req.id} {req.pay_method} {req.pay_ref} {pounds:g} → account")
    db.session.commit()
    patient_credit.post(row, user_id=user.id)
    republish(req)
    return None


def reject_pay(req, user):
    """«ماوصلش»: the money is not in the app. The page says so and offers
    the payment again; nothing is recorded on any bill."""
    from app.models import ActivityLog

    if req.pay_state != "claimed":
        raise RequestError("no_claim")
    req.pay_state, req.pay_by, req.pay_decided_at = "no", user.id, datetime.utcnow()
    ActivityLog.record("parents_request.pay_no", user_id=user.id, entity="patient",
                       entity_id=req.patient_id, detail=f"{req.kind}:{req.id} {req.pay_method} {req.pay_ref}")
    db.session.commit()
    republish(req)


def pay_waiting_count():
    from app.models import ParentRequest

    return ParentRequest.query.filter_by(status="new", pay_state="claimed").count()


def issue(req, user):
    """«إصدار» on a certificate or a vaccination report: closes it (billing
    it first when it is paid later) and returns the paper's address. A paid
    request that waits for the payment is refused until the cashier has
    recorded it. A medical report is the doctor's: this returns the visit's
    form for it and leaves the request open."""
    from flask import url_for

    from app.models import ActivityLog, Visit

    if req.status != "new":
        raise RequestError("not_open")
    cfg = config(req.kind)
    if req.kind == "med":
        visit = (Visit.query.filter_by(patient_id=req.patient_id)
                 .order_by(Visit.id.desc()).first())
        if visit is None:
            raise RequestError("no_visit")
        return url_for("visits.cert_new", visit_id=visit.id, kind="visit_report")
    invoice = bill(req, user)
    if invoice is not None and cfg["when"] == "before" and not paid(req):
        db.session.commit()
        raise RequestError("not_paid")
    _close(req, user)
    ActivityLog.record("parents_request.issue", user_id=getattr(user, "id", None),
                       entity="patient", entity_id=req.patient_id, detail=f"{req.kind}:{req.id}")
    db.session.commit()
    republish(req)
    args = {"patient_id": req.patient_id}
    if req.kind == "vrep":
        args["schedule"] = "1"
    return url_for("vaccinations.certificate", **args)


def _close(req, user, certificate_id=None):
    req.status, req.done_at = "done", datetime.utcnow()
    req.done_by = getattr(user, "id", None)
    if certificate_id:
        req.certificate_id = certificate_id


def cancel(req, user, reason=""):
    from app.models import ActivityLog

    if req.status != "new":
        raise RequestError("not_open")
    req.status, req.done_at = "cancelled", datetime.utcnow()
    req.done_by = getattr(user, "id", None)
    req.cancel_reason = (reason or "").strip()[:160] or None
    ActivityLog.record("parents_request.cancel", user_id=getattr(user, "id", None),
                       entity="patient", entity_id=req.patient_id, detail=f"{req.kind}:{req.id}")
    db.session.commit()
    republish(req)


def closed_by_certificate(cert, user=None):
    """The doctor issued a medical report: the child's open «تقرير طبي»
    requests asked before it are answered by it."""
    from app.models import ParentRequest

    if getattr(cert, "kind", None) != "visit_report":
        return 0
    rows = ParentRequest.query.filter(ParentRequest.patient_id == cert.patient_id,
                                      ParentRequest.kind == "med",
                                      ParentRequest.status == "new",
                                      ParentRequest.asked_at <= cert.issued_at).all()
    for r in rows:
        _close(r, user, certificate_id=cert.id)
    if rows:
        db.session.commit()
        republish(rows[0])
    return len(rows)


def republish(req):
    """Seal the child's page (and the family's) again so it says «جاهز ✅».
    Best effort: the page outside not answering never undoes the request."""
    import logging

    from app.utils import parents_outside as po
    from app.utils import parents_pages as pp

    if not po.configured():
        return
    patient = req.patient
    try:
        page = pp.page_for(patient)
        if page is not None and page.live:
            pp.publish(patient)
        family = getattr(patient, "family", None)
        fpage = pp.family_page(family) if family is not None else None
        if fpage is not None and fpage.live:
            pp.publish_family(family)
    except (po.OutsideError, pp.NoNumber, pp.NoChildren) as exc:
        logging.getLogger(__name__).info("parents request republish: %s", exc)


def whatsapp_text(req, lang="ar"):
    from app.utils import parents_outside as po

    name = req.patient.display_name(lang) if hasattr(req.patient, "display_name") else req.patient.full_name
    clinic = po.brand().get("name_en" if lang == "en" else "name") or po.brand().get("name") or ""
    ar, en = LABELS[req.kind]
    if lang == "en":
        return f"{en} for {name} is ready at {clinic}. You can collect it from the reception."
    return f"{ar} لـ {name} جاهز في {clinic}. تقدروا تستلموه من الاستقبال."
