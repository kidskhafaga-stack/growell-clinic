"""The child's page outside the clinic — PARENTS_ONLINE_PLAN.md أ-٢.

What goes on it is built from the child's file each time, sealed here with
``parents_crypto`` and sent by ``parents_outside``. The family opens it with
the child's date of birth and the last four digits of a number the clinic
has registered for them; the hint they see is the relation and the first
three digits, nothing more.

On it, in this stage: the vaccines the child had (as recorded — the brand
given, never a guess), what is left of the courses begun here, the next
dose, the latest weight with its date, the next appointment, and (أ-١٠) the
growth charts, drawn from the same numbers as the growth screen. The
child's own numbers only — whether to show any clinic-wide figures to
parents is still the owner's open question (plan §9).

A page is made only when a person presses «اعمل صفحة الأهل»: nothing about
a child leaves the clinic on its own.
"""
import hashlib
import json
import secrets
from datetime import datetime, timedelta

from app.extensions import db
from app.utils import parents_crypto as pc
from app.utils import parents_outside as po


class NoNumber(ValueError):
    """No registered number to open the page with."""


def _phones(patient):
    """``[(phone, relation)]`` — the numbers the clinic registered for the
    child's family, primary contact first, without repeats."""
    out, seen = [], set()
    fam = getattr(patient, "family", None)
    parents = sorted(list(getattr(fam, "parents", None) or []),
                     key=lambda p: (not p.is_primary_contact, p.id or 0))
    for p in parents:
        rel = p.relation if p.relation in pc.RELATIONS else "other"
        for ph in (p.phone, p.phone_alt):
            d = pc.digits(ph)
            if len(d) >= 7 and d not in seen:
                seen.add(d)
                out.append((d, rel))
    d = pc.digits(getattr(patient, "own_phone", None))
    if len(d) >= 7 and d not in seen:
        out.append((d, "self"))
    return out


def _vaccines(patient):
    from app.utils.vaccines import SHUT, patient_plan

    out = {}
    for lang in ("ar", "en"):
        plan = patient_plan(patient, lang)
        given, left = [], []
        nxt = None
        for item in plan:
            vname = item["vaccine"].display_name(lang)
            for d in item["doses"]:
                if d["status"] == "done" and d.get("given_date"):
                    given.append((d["given_date"], vname, d["dose_number"], d.get("brand_name") or ""))
                elif (item.get("started") and d["status"] not in SHUT
                      and d.get("event_type") != "refused" and d["status"] != "done"):
                    when = None if d.get("stale_date") else d.get("due_date")
                    left.append((when or "9999", vname, d["dose_number"], when or d.get("age_label") or ""))
        given.sort()
        left.sort()
        # The next dose is the earliest of what is left that has a date — a
        # course begun here, not a suggestion from the age.
        for when, vname, n, _ in left:
            if when != "9999":
                nxt = (when, vname, n)
                break
        out[lang] = {"given": given, "left": left, "next": nxt}
    return out


def _vax_plan(patient):
    """The vaccines as the new page draws them (PARENTS_ONLINE_PLAN ط-١).

    ``left`` is every dose of a course begun here that has a date, oldest
    first; the page splits it into missed / next / later by the phone's own
    day, so a page opened a week after it was sent still says the truth.
    ``given`` is one line per vaccine, newest first. Nothing here is a
    suggestion from the age: those stay in «💡 تطعيمات مناسبة للسن».
    """
    from app.utils.vaccines import SHUT, patient_plan

    plans = {lang: {item["vaccine"].id: item for item in patient_plan(patient, lang)}
             for lang in ("ar", "en")}
    left, given, years, doses = [], [], set(), 0
    for vid, item in plans["ar"].items():
        en = plans["en"].get(vid, item)
        names = {"n": item["vaccine"].display_name("ar"), "n_en": en["vaccine"].display_name("en")}
        total, done = len(item["doses"]), sum(1 for d in item["doses"] if d["status"] == "done")
        brands, last = [], None
        for d in item["doses"]:
            if d["status"] == "done" and d.get("given_date"):
                doses += 1
                years.add(str(d["given_date"])[:4])
                last = max(last or "", str(d["given_date"]))
                b = d.get("brand_name") or ""
                if b and b not in brands:
                    brands.append(b)
            elif (item.get("started") and d["status"] not in SHUT and d.get("event_type") != "refused"
                  and not d.get("stale_date") and d.get("due_date")):
                left.append(dict(names, at=str(d["due_date"]), d=d["dose_number"], of=total, done=done,
                                 br=(item["brand"].name if item.get("brand") is not None else "")))
        if last:
            given.append(dict(names, br=brands[:3], c=sum(1 for d in item["doses"] if d["status"] == "done"), last=last))
    left.sort(key=lambda x: x["at"])
    given.sort(key=lambda x: x["last"], reverse=True)
    return {"left": left[:12], "given": given[:30], "doses": doses, "years": len(years)}


def _short_name(name):
    """First name and father's, with «عبد/أبو» kept on the word after them."""
    w, units, i = (name or "").split(), [], 0
    while i < len(w) and len(units) < 2:
        if w[i] in ("عبد", "أبو", "ابو", "Abd", "Abdel", "Abu") and i + 1 < len(w):
            units.append(w[i] + " " + w[i + 1])
            i += 2
        else:
            units.append(w[i])
            i += 1
    return " ".join(units)


#: The charts on the family's page (أ-١٠), in this order. BMI is left to the
#: clinic: it means little to a parent without the doctor beside it.
CHART_INDICATORS = (
    ("wfa", "⚖️ منحنى الوزن", "⚖️ Weight chart", "كجم", "kg"),
    ("hfa", "📏 منحنى الطول", "📏 Height chart", "سم", "cm"),
    ("hcfa", "🧠 منحنى محيط الرأس", "🧠 Head circumference chart", "سم", "cm"),
)
#: At most this many points of each reference line go on the page.
CHART_MAX_STEPS = 121


def _curve_window(curves, points):
    """The part of the reference worth drawing: from a little before the
    child's first reading to a little after the last, at least a year wide."""
    months = curves["months"]
    ages = [p["age_months"] for p in points]
    lo = max(min(ages) - 3, months[0])
    hi = min(max(max(ages) + 6, lo + 12), months[-1])
    idx = [i for i, m in enumerate(months) if lo <= m <= hi]
    if len(idx) > CHART_MAX_STEPS:
        step = -(-len(idx) // CHART_MAX_STEPS)
        idx = idx[::step] + ([idx[-1]] if (len(idx) - 1) % step else [])
    return idx


def _charts(patient):
    """The child's growth charts for the page: the same curves and points as
    the growth screen (``utils/growth_series``), cut to the child's ages.

    Nothing when the clinic does not run ``growth``, and a chart only for a
    measurement the child has readings of."""
    from app.utils.facility import module_enabled
    from app.utils import growth_series
    from app.utils.growth import PERCENTILE_LINES, reference_for

    if not module_enabled("growth"):
        return []
    rows = growth_series.records(patient)
    waiting = _waiting_readings(patient)
    if not rows and not patient.birth_weight_kg and not waiting:
        return []
    ref = reference_for(patient)
    out = []
    for ind, title, title_en, unit, unit_en in CHART_INDICATORS:
        s = growth_series.series(patient, ref, ind, rows)
        points, curves = s["points"], s["curves"]
        if not curves or not curves.get("months"):
            continue
        tmp = _waiting_points(patient, ind, waiting, curves["months"])
        # A chart for a measurement the child has readings of — the clinic's,
        # or the family's own still waiting.
        if not tmp and not any(p.get("source") != "birth" for p in points):
            continue
        idx = _curve_window(curves, points + [{"age_months": t[0]} for t in tmp])
        if len(idx) < 2:
            continue
        out.append({
            "ind": ind, "title": title, "title_en": title_en,
            "unit": unit, "unit_en": unit_en, "ref": ref,
            "x": [curves["months"][i] for i in idx],
            "lines": [[name, [curves[name][i] for i in idx]] for name, _ in PERCENTILE_LINES],
            # [age in months, value, date, where it came from]
            "pts": [[p["age_months"], p["value"], p.get("date") or "", p.get("source") or ""]
                    for p in points],
            "corrected": bool(s["corrected"]),
        })
        # أ-١١, at the owner's ask: what the family sent and the clinic has
        # not confirmed yet, drawn on *their* page only, in another colour and
        # apart from the child's line — a service to them while they wait.
        # The clinic's own chart shows nothing until someone confirms it.
        if tmp:
            out[-1]["tmp"] = tmp
    return out


def _waiting_readings(patient):
    """The family's readings still waiting for the clinic (أ-١١) — only
    while the page asks for readings."""
    from app.models import ParentReading
    from app.utils import parents_readings as prd

    if not prd.offered():
        return []
    return (ParentReading.query.filter_by(patient_id=patient.id, status="new")
            .order_by(ParentReading.measured_on).limit(12).all())


def _waiting_points(patient, ind, waiting, months):
    """``[[age in months, value, date]]`` for one chart, at the age the
    chart scores the child at, and only inside the reference's ages."""
    from app.utils import parents_readings as prd
    from app.utils.growth import age_for

    kind = next((k for k, i in prd.INDICATOR.items() if i == ind), None)
    if kind is None:
        return []
    out = []
    for r in waiting:
        v = getattr(r, prd.FIELD[kind])
        if v is None:
            continue
        m = age_for(patient, r.measured_on)["months"]
        if m is None or m < months[0] - 0.5 or m > months[-1] + 0.5:
            continue
        out.append([round(m, 4), v, r.measured_on.isoformat()])
    return out


#: The growth card's three readings, in the order a parent asks about them.
GROWTH_NOW = (("wfa", "الوزن", "Weight", "كجم", "kg"),
              ("hfa", "الطول", "Height", "سم", "cm"),
              ("hcfa", "محيط الرأس", "Head size", "سم", "cm"))


def _growth_now(patient):
    """The newest measurement, each reading placed against the child's age —
    the same numbers the prescription prints (``growth.summarise``), never
    worked out anywhere else. ``ok`` is the prescription's own «normal»: within
    two standard deviations of the reference."""
    pic = patient.growth_picture
    record, rows = pic["record"], {r["indicator"]: r for r in pic["rows"]}
    if record is None:
        return None
    out = []
    for ind, ar, en, unit, unit_en in GROWTH_NOW:
        r = rows.get(ind)
        if not r or r.get("z") is None:
            continue
        z = float(r["z"])
        pct = r.get("percentile")
        out.append({"t": ind, "label": ar, "label_en": en, "v": f"{r['value']:g}",
                    "u": unit, "u_en": unit_en, "z": round(max(-4.0, min(4.0, z)), 2),
                    "p": None if pct is None else int(round(float(pct))), "ok": abs(z) <= 2})
    if not out:
        return None
    return {"at": record.record_date.isoformat(), "rows": out,
            "corrected": bool(any(r.get("corrected") for r in pic["rows"]))}


def _alerts(patient):
    """What the clinic chose to put at the top: the allergies as written on
    the file, the problems still open. Nothing when the clinic did not tick
    it, and nothing once the problem is closed in the program."""
    from app.utils import parents_outside as po
    from app.utils.allergy import allergy_phrases

    out = {}
    if po.shows(po.ALLERGY_KEY):
        said = [p for p in allergy_phrases(patient) if p.strip().lower() not in _NOTHING][:6]
        if said:
            out["allergy"] = said
    if po.shows(po.PROBLEMS_KEY):
        probs = [p for p in getattr(patient, "problems", []) if p.status == "active"][:6]
        if probs:
            out["problems"] = [{"t": p.title, "t_en": p.title_en or p.title} for p in probs]
    return out or None


#: What reception types for «no allergy» — not something to warn a family about.
_NOTHING = {"لا", "لا يوجد", "لايوجد", "مفيش", "لا توجد", "none", "no", "nil", "nkda", "nka", "-", "—", "0"}


def payload(patient):
    """The page as the family's phone will draw it."""
    from app.models import Appointment
    from app.utils.dosing import latest_weight_record
    from app.utils.clock import local_today

    v = _vaccines(patient)
    ar, en = v["ar"], v["en"]
    # «vx_old»: the vaccine parts an older Worker draws. pp-16 and later draw
    # ``vax`` instead and leave these out (ط-١).
    cards = [{"label": "جرعات اتاخدت", "label_en": "Doses given", "value": str(len(ar["given"])), "vx_old": 1}]
    if ar["next"]:
        cards.append({"vx_old": 1, "label": "الجرعة الجاية", "label_en": "Next dose",
                      "value": f"{ar['next'][1]} ({ar['next'][2]}) · {ar['next'][0]}",
                      "value_en": f"{en['next'][1]} ({en['next'][2]}) · {en['next'][0]}"})
    growth = _growth_now(patient)
    w = latest_weight_record(patient)
    if w is not None and w.weight_kg:
        # «gr_old»: for a Worker older than pp-20, which has no growth card.
        cards.append({"label": "آخر وزن", "label_en": "Last weight",
                      "value": f"{w.weight_kg:g} كجم · {w.record_date.isoformat()}",
                      "value_en": f"{w.weight_kg:g} kg · {w.record_date.isoformat()}",
                      **({"gr_old": 1} if growth else {})})
    appt = (Appointment.query.filter(Appointment.patient_id == patient.id,
                                     Appointment.appt_date >= local_today(),
                                     Appointment.status == "scheduled")
            .order_by(Appointment.appt_date, Appointment.appt_time).first())
    if appt is not None:
        when = f"{appt.appt_date.isoformat()} {appt.appt_time.strftime('%H:%M')}"
        cards.append({"label": "الميعاد الجاي", "label_en": "Next appointment", "value": when})
    sections = [{
        "vx_old": 1,
        "title": "💉 التطعيمات اللي اتاخدت", "title_en": "💉 Vaccines given",
        "rows": [[d, f"{n} ({k})", b] for d, n, k, b in ar["given"]],
        "rows_en": [[d, f"{n} ({k})", b] for d, n, k, b in en["given"]],
        "note": "" if ar["given"] else "مفيش جرعات متسجّلة في العيادة لسه.",
        "note_en": "" if en["given"] else "No doses recorded at the clinic yet."}]
    if ar["left"]:
        sections.append({
            "vx_old": 1,
            "title": "📅 الباقي من التطعيمات اللي بدأت في العيادة",
            "title_en": "📅 What is left of the courses begun at the clinic",
            "rows": [[w2, f"{n} ({k})"] for _, n, k, w2 in ar["left"]],
            "rows_en": [[w2, f"{n} ({k})"] for _, n, k, w2 in en["left"]],
            "note": "المواعيد دي تقريبية، والعيادة هي اللي بتأكدها.",
            "note_en": "These dates are approximate; the clinic confirms them."})
    # أ-١٢ the specialty cards (the heart first): only for a child a card
    # applies to, once its doctor switched it on.
    from app.utils import parents_cards
    sections.extend(parents_cards.for_page(patient))
    for c in cards:
        c.setdefault("value_en", c["value"])
    from app.utils.certificates import age_text
    out = {"name": patient.full_name, "updated": local_today().isoformat(),
           "cards": cards, "sections": sections,
           # ط-١/ط-٣: what the new page leads with, and the child's card on a
           # family page (short name, age).
           "vax": _vax_plan(patient), "short": _short_name(patient.full_name),
           "age": age_text(patient, "ar"), "age_en": age_text(patient, "en")}
    if growth:
        out["growth"] = growth
    alerts = _alerts(patient)
    if alerts:
        out["alerts"] = alerts
    # أ-١٠ the growth charts: only when there is one to draw — a page with
    # none stays exactly as it was.
    charts = _charts(patient)
    if charts:
        out["charts"] = charts
    # أ-٥ «اطلب من العيادة»: only when the clinic offers something — a page
    # with nothing on offer stays exactly as it was.
    from app.utils import parents_requests as pr
    offered = pr.asks()
    if offered:
        out.update({"asks": offered, "k": pr.kid_token(patient.id), "reqs": pr.for_page(patient)})
        # §3-ي «ادفع أونلاين»: where the clinic takes money, when it does.
        pay = pr.pay_info()
        if pay:
            out["pay"] = pay
        # أ-٩ «💡 تطعيمات مناسبة للسن»: only when the clinic offers the
        # question, and only the program's own suggestions.
        if any(a["t"] == "vax" for a in offered):
            vx = pr.vax_for_page(patient)
            if vx:
                out["vx"] = vx
    # أ-١١ «📏 قياس من البيت»: only when the clinic asks for readings — a
    # page of a clinic that does not stays exactly as it was.
    from app.utils import parents_readings as prd
    if prd.wants(patient):  # the clinic's growth kinds, and the heart check (أ-١٢)
        out["reads"] = prd.for_page(patient)
        out.setdefault("k", pr.kid_token(patient.id))
    # أ-٨ «📎 مطلوب للطفل»: what the doctor asked for outside, with a button
    # to send the report — only when the clinic turned it on and the child
    # has such an order.
    from app.utils import parents_uploads as pu
    if pu.offered():
        ups = pu.for_page(patient)
        if ups:
            out["ups"] = ups
            out.setdefault("k", pr.kid_token(patient.id))
    # أ-١٣ «💬 اسأل الدكتور»: only when the clinic offers it or the child has
    # a question to show — otherwise the page stays exactly as it was.
    from app.utils import parents_questions as pq
    qa = pq.for_page(patient)
    if qa:
        out["qa"] = qa
        out.setdefault("k", pr.kid_token(patient.id))
    # أ-٦ «⭐ قيّم الزيارة»: only when the clinic sends its survey through
    # this page — a page of a clinic that surveys some other way is as it was.
    rate = open_surveys(patient)
    if rate:
        out["rate"] = rate
    # ن-٤ «🎁 نقاطنا»: only when the clinic runs points and shows them to
    # families — otherwise the page stays exactly as it was.
    from app.utils import loyalty
    pts = loyalty.for_page(patient)
    if pts:
        out["pts"] = pts
    return out


#: Rate buttons on one child's page, at most.
MAX_RATE = 6


def open_surveys(patient):
    """The child's surveys still waiting for an answer, newest first, for
    the «⭐ قيّم الزيارة» buttons (PARENTS_ONLINE_PLAN.md أ-٦). Only the
    survey's random code, the day and the part of the clinic go on the page
    — and the page itself is sealed."""
    from app.i18n import _load_translations, _lookup
    from app.models import Feedback
    from app.utils import survey_outside
    from app.utils.clock import local_date
    from app.utils.feedback import survey_delivery

    if survey_delivery()[0] != survey_outside.PARENTS:
        return []
    since = datetime.utcnow() - timedelta(days=survey_outside.DAYS)
    rows = (Feedback.query.filter(Feedback.patient_id == patient.id,
                                  Feedback.status == "sent",
                                  Feedback.created_at >= since)
            .order_by(Feedback.id.desc()).limit(MAX_RATE).all())
    words = _load_translations()
    out = []
    for fb in rows:
        unit = fb.cost_centre
        out.append({"t": fb.token,
                    "d": local_date(fb.created_at).isoformat() if fb.created_at else "",
                    "u": (unit.display_name("ar") if unit is not None
                          else _lookup(words, "ar", "board_cs.outpatient") or ""),
                    "u_en": (unit.display_name("en") if unit is not None
                             else _lookup(words, "en", "board_cs.outpatient") or "")})
    return out


def refresh_for_rating(patient):
    """A survey was just sent: the child's page — and the family's, if it has
    one — goes up again with its «⭐ قيّم الزيارة» button. Best-effort: a page
    that is not live is left alone, and nothing here stops the survey."""
    from flask import current_app

    if not po.configured():
        return
    try:
        page = page_for(patient)
        if page is not None and page.live:
            publish(patient)
        family = patient.family
        if family is not None:
            fpage = family_page(family)
            if fpage is not None and fpage.live:
                publish_family(family)
    except Exception:  # noqa: BLE001 — the survey went; the page catches up next time
        db.session.rollback()
        current_app.logger.exception("parents page after a survey was sent")


def page_for(patient, kind="p", ref_id=None, ref_kind=None):
    from app.models import ParentPage

    return (ParentPage.query.filter_by(patient_id=patient.id, kind=kind, ref_id=ref_id,
                                       ref_kind=ref_kind, stopped_at=None)
            .order_by(ParentPage.id.desc()).first())


def link(page, source=None):
    """The page's link; ``source`` (``qr-rx``, ``wa`` …) goes before the
    ``#`` so the Worker can count where it was opened from (plan §3-ز) — it
    is never part of the key."""
    base = po.base_url()
    if not base:
        return None
    tag = f"?s={source}" if source else ""
    return f"{base}/{page.kind}/{page.page_id}{tag}#{page.link_key}"


def new_code():
    return f"{secrets.randbelow(10 ** 6):06d}"


def _send(page, body, dob_list, phones, user=None, force=False, days=None, log_id=None):
    """Seal ``body`` and put it at ``page``: one wrap per (date of birth,
    number), or — when the clinic opens pages with a code (أ-٤) — one wrap
    for the page's code. Unchanged content is not sent again until half its
    time is gone, unless ``force``."""
    from app.models import ActivityLog

    days = days or po.keep_days()
    mode = po.login_mode()
    if mode == "code" and not page.code:
        page.code = new_code()
    digest = hashlib.sha256(json.dumps([body, dob_list, phones, days, mode,
                                        page.code if mode == "code" else None],
                                       ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    now = datetime.utcnow()
    if (not force and page.digest == digest and page.expires_at
            and page.expires_at - now > timedelta(days=days / 2)):
        return page
    exp = now + timedelta(days=days)
    if mode == "code":
        wanted, hints = [pc.code_secret(page.code)], []
    else:
        wanted = list(dict.fromkeys(pc.secret_for(dob, ph) for ph, _ in phones for dob in dob_list))
        # The primary contact's numbers come first, so a family too big for
        # the page keeps them (``pc.MAX_WRAPS``).
        wanted = wanted[:pc.MAX_WRAPS]
        hints = [pc.hint_for(ph, rel) for ph, rel in phones]
    rec = pc.seal(page.page_id, page.link_key, body, wanted, exp=int(exp.timestamp()),
                  hints=hints, mode=mode)
    # The kinds a family may ask for (أ-٥) — only the type names, so the
    # Worker can refuse one the clinic does not offer.
    if page.kind in ("p", "f") and body.get("asks"):
        rec["asks"] = [a["t"] for a in body["asks"]]
        # §3-ي — the Worker takes «دفعت» only from a page that offers it.
        if body.get("pay") or any(k.get("pay") for k in (body.get("kids") or [])):
            rec["pay"] = 1
    # And the readings it asks for (أ-١١), so the Worker takes only those.
    if page.kind in ("p", "f"):
        # Per child since the heart check (أ-١٢): every kind any child on
        # the page is asked for.
        kinds = []
        for part in [body] + list(body.get("kids") or []):
            for x in ((part.get("reads") or {}).get("kinds") or []):
                if x.get("t") and x["t"] not in kinds:
                    kinds.append(x["t"])
        if kinds:
            rec["reads"] = kinds
        # And the orders a file may be sent for (أ-٨) — tokens of the open
        # ones only, so the Worker refuses a file for anything else.
        tokens = [o["o"] for part in ([body] + list(body.get("kids") or []))
                  for o in ((part.get("ups") or {}).get("orders") or []) if o.get("open")]
        if tokens:
            rec["ups"] = tokens[:40]
        # And the children who may ask the doctor now (أ-١٣): their tokens,
        # only while their box is open, so the Worker refuses the rest.
        askers = [part["qa"]["t"] for part in ([body] + list(body.get("kids") or []))
                  if (part.get("qa") or {}).get("open")]
        if askers:
            rec["qa"] = askers[:40]
    status, data = po._call("PUT", f"/api/{page.kind}/{page.page_id}", rec)
    if status == 401:
        raise po.OutsideError("key_mismatch")
    if status != 200:
        raise po.OutsideError(f"upload_refused ({status} {data.get('error', '')})")
    if page.digest is not None and page.digest != digest:
        page.changed_at = now          # sent again with something new on it
    page.digest, page.uploaded_at, page.expires_at = digest, now, exp
    page.offers = offers_of(body) if page.kind in ("p", "f") else None
    ActivityLog.record("parents_page.publish", user_id=getattr(user, "id", None),
                       entity="family" if page.kind == "f" else "patient",
                       entity_id=log_id if log_id is not None else page.patient_id,
                       detail=f"{page.kind}:{page.page_id}")
    db.session.commit()
    return page


def offers_of(body):
    """The actions a sealed page offers its family (أ-٧ «اتعرض»), named as
    the follow-up screen names them. Read off the body that is sent, the
    child's and every child's on a family page, so it is what the family saw
    and not what the clinic meant to offer."""
    parts = [body] + list(body.get("kids") or [])
    asks = [a.get("t") for a in (body.get("asks") or [])]
    found = []
    if any(t != "vax" for t in asks):
        found.append("requests")
    if any(p.get("vx") for p in parts):
        found.append("vax")
    if any((p.get("qa") or {}).get("open") for p in parts):
        found.append("questions")
    if any(((p.get("reads") or {}).get("kinds")) for p in parts):
        found.append("readings")
    if any(o.get("open") for p in parts for o in ((p.get("ups") or {}).get("orders") or [])):
        found.append("uploads")
    if any(p.get("rate") for p in parts):
        found.append("ratings")
    return ",".join(found) or None


def _put(patient, kind, ref_id, body, user=None, force=False, ref_kind=None):
    """Seal ``body`` for the family's numbers and put it at the page for
    (``kind``, ``ref_id``), made the first time. Returns the ParentPage."""
    from app.models import ParentPage

    phones = _phones(patient)
    if not phones:
        raise NoNumber()
    page = page_for(patient, kind, ref_id, ref_kind)
    if page is None:
        page = ParentPage(patient_id=patient.id, kind=kind, ref_id=ref_id, ref_kind=ref_kind,
                          page_id=pc.new_page_id(), link_key=pc.new_link_key(),
                          created_by=getattr(user, "id", None))
        db.session.add(page)
    return _send(page, body, [patient.date_of_birth.isoformat()], phones, user, force)


def publish(patient, user=None, force=False):
    """Make or update the child's page; returns the ParentPage. Raises
    ``NoNumber`` or ``parents_outside.OutsideError``."""
    if not _phones(patient):
        raise NoNumber()
    return _put(patient, "p", None, payload(patient), user, force)


def stop(patient, user=None, kind="p", ref_id=None, ref_kind=None):
    from app.models import ActivityLog

    page = page_for(patient, kind, ref_id, ref_kind)
    if page is None:
        return False
    status, _ = po._call("DELETE", f"/api/{page.kind}/{page.page_id}")
    if status == 401:
        raise po.OutsideError("key_mismatch")
    page.stopped_at, page.stopped_by = datetime.utcnow(), getattr(user, "id", None)
    ActivityLog.record("parents_page.stop", user_id=getattr(user, "id", None), entity="patient",
                       entity_id=patient.id, detail=f"{page.kind}:{page.page_id}")
    db.session.commit()
    return True


# ------------------------------------------------------ the family page (أ-٤)
class NoChildren(ValueError):
    """No child to put on the family page."""


def family_phones(family):
    """The parents' numbers only — a teenager's own number opens their own
    page, not their brothers' and sisters'."""
    out, seen = [], set()
    parents = sorted(list(getattr(family, "parents", None) or []),
                     key=lambda p: (not p.is_primary_contact, p.id or 0))
    for p in parents:
        rel = p.relation if p.relation in pc.RELATIONS else "other"
        for ph in (p.phone, p.phone_alt):
            d = pc.digits(ph)
            if len(d) >= 7 and d not in seen:
                seen.add(d)
                out.append((d, rel))
    return out


def family_page(family):
    from app.models import ParentPage

    return (ParentPage.query.filter_by(kind="f", family_id=family.id, stopped_at=None)
            .order_by(ParentPage.id.desc()).first())


def family_children(family):
    """``[(child, why)]`` for every child of the family, oldest first —
    ``why`` is ``None`` when the child goes on the page, otherwise the reason
    it does not: ``left_out`` (the reception took it off), ``no_page`` (the
    clinic shows only children whose own page is up, and this one's is not)
    or ``inactive``."""
    page = family_page(family)
    out_ids = page.left_out_ids if page is not None else set()
    mode = po.family_mode()
    kids = sorted((k for k in (family.patients or []) if k.date_of_birth),
                  key=lambda k: (k.date_of_birth, k.id))
    rows = []
    for k in kids:
        if k.id in out_ids:
            why = "left_out"
        elif not getattr(k, "is_active", True):
            why = "inactive"
        elif mode == "live" and not ((pg := page_for(k)) is not None and pg.live):
            why = "no_page"
        else:
            why = None
        rows.append((k, why))
    return rows


def family_payload(family, kids):
    from app.utils.clock import local_today

    from app.utils import parents_requests as pr

    out = {"name": family.display_name("ar"), "updated": local_today().isoformat(),
           "kids": [payload(k) for k in kids]}
    offered = pr.asks()
    if offered:
        out["asks"] = offered
        pay = pr.pay_info()
        if pay:
            out["pay"] = pay
    return out


def publish_family(family, user=None, force=False):
    """Make or update the family's one page with every child on it (plan
    §3-ج). Raises ``NoNumber``, ``NoChildren`` or ``OutsideError``."""
    from app.models import ParentPage

    phones = family_phones(family)
    if not phones:
        raise NoNumber()
    kids = [k for k, why in family_children(family) if why is None]
    if not kids:
        raise NoChildren()
    page = family_page(family)
    if page is None:
        page = ParentPage(patient_id=kids[0].id, kind="f", family_id=family.id,
                          page_id=pc.new_page_id(), link_key=pc.new_link_key(),
                          created_by=getattr(user, "id", None))
        db.session.add(page)
    days = po.family_days() if po.family_mode() == "days" else po.keep_days()
    return _send(page, family_payload(family, kids), [k.date_of_birth.isoformat() for k in kids],
                 phones, user, force, days=days, log_id=family.id)


def set_left_out(family, child_id, out, user=None):
    """Take a child off the family page, or put it back. Saved on the page
    itself; the caller sends the page again."""
    page = family_page(family)
    if page is None:
        return None
    ids = page.left_out_ids
    (ids.add if out else ids.discard)(int(child_id))
    page.left_out = ",".join(str(i) for i in sorted(ids)) or None
    db.session.commit()
    return page


def stop_family(family, user=None):
    from app.models import ActivityLog

    page = family_page(family)
    if page is None:
        return False
    status, _ = po._call("DELETE", f"/api/f/{page.page_id}")
    if status == 401:
        raise po.OutsideError("key_mismatch")
    page.stopped_at, page.stopped_by = datetime.utcnow(), getattr(user, "id", None)
    ActivityLog.record("parents_page.stop", user_id=getattr(user, "id", None), entity="family",
                       entity_id=family.id, detail=f"f:{page.page_id}")
    db.session.commit()
    return True


def new_family_code(family, user=None):
    """A new code for the family page (the old one stops opening it)."""
    page = family_page(family)
    if page is None:
        return None
    page.code = new_code()
    return publish_family(family, user, force=True)


def family_whatsapp_text(family, page, lang="ar"):
    from app.models import Setting

    clinic = (Setting.get("clinic_name_ar") if lang == "ar" else None) or Setting.get("clinic_name") or ""
    name = family.display_name(lang)
    code_mode = po.login_mode() == "code" and page.code
    if lang == "ar":
        how = (f"الكود: {page.code}" if code_mode else
               "افتحوها بتاريخ ميلاد أي طفل من أولادكم وآخر ٤ أرقام من رقم الموبايل المسجّل في العيادة.")
        return f"صفحة أولاد {name} في {clinic}: {link(page, 'wa')}\n{how}"
    how = (f"Code: {page.code}" if code_mode else
           "Open it with any of your children's date of birth and the last 4 digits of the mobile registered at the clinic.")
    return f"The {name} children's page at {clinic}: {link(page, 'wa')}\n{how}"


def numbers_changed(family, before, user=None):
    """أي تعديل في أرقام الأهل يعيد رفع الصفحة بالأغلفة الجديدة (plan §3-ج).

    Called after a parent's number was added, changed or removed, with the
    numbers as they were (``before``, a set of digits). Every page that is
    up for the family's children is sealed again for the numbers as they are
    now. A report page (``r``) is not rebuilt here — what was on it is not
    kept — so when a number was taken away it is taken down instead: a
    removed number must stop opening anything. Quiet when the site is not
    set up; a failure outside is logged, never raised."""
    import logging

    from app.models import ParentPage, Prescription

    if family is None or not po.configured():
        return
    log = logging.getLogger(__name__)
    after = {ph for ph, _ in family_phones(family)}
    removed = bool(set(before or ()) - after)
    kid_ids = [k.id for k in (family.patients or [])]
    if not kid_ids and family_page(family) is None:
        return
    pages = (ParentPage.query.filter(ParentPage.patient_id.in_(kid_ids or [-1]),
                                     ParentPage.stopped_at.is_(None), ParentPage.kind != "f").all())
    for pg in pages:
        if not pg.live:
            continue
        try:
            if pg.kind == "p":
                publish(pg.patient, user, force=True)
            elif pg.kind == "rx":
                rx = db.session.get(Prescription, pg.ref_id)
                if rx is not None:
                    publish_rx(rx, user, force=True)
            elif removed:
                stop(pg.patient, user, pg.kind, pg.ref_id, pg.ref_kind)
        except (NoNumber, po.OutsideError) as exc:
            log.info("parents page after a number changed: %s", exc)
            if isinstance(exc, NoNumber):
                try:
                    stop(pg.patient, user, pg.kind, pg.ref_id, pg.ref_kind)
                except po.OutsideError as exc2:
                    log.info("parents page stop: %s", exc2)
    fp = family_page(family)
    if fp is not None and fp.live:
        try:
            publish_family(family, user, force=True)
        except (NoNumber, NoChildren):
            try:
                stop_family(family, user)
            except po.OutsideError as exc:
                log.info("family page stop: %s", exc)
        except po.OutsideError as exc:
            log.info("family page after a number changed: %s", exc)


# ---------------------------------------------------- one prescription (أ-٣)
def _rx_line(item, lang):
    parts = [item.dose, item.frequency, item.duration]
    line = " · ".join(p.strip() for p in parts if p and p.strip())
    if item.prn_reason:
        line = f"{line} · {'عند اللزوم' if lang == 'ar' else 'as needed'}: {item.prn_reason}".strip(" ·")
    if item.instructions:
        line = f"{line} — {item.instructions}" if line else item.instructions
    return line


def rx_payload(rx):
    """The prescription as written — the lines that print, in the doctor's
    own words; nothing worked out or added here."""
    from app.utils.clock import local_today

    printed = [it for it in rx.items if it.printed]
    doctor_ar = rx.doctor.doctor_print_name("ar") if rx.doctor else ""
    doctor_en = rx.doctor.doctor_print_name("en") if rx.doctor else doctor_ar
    cards = [{"label": "تاريخ الروشتة", "label_en": "Date", "value": rx.rx_date.isoformat()}]
    if doctor_ar:
        cards.append({"label": "الدكتور", "label_en": "Doctor", "value": doctor_ar,
                      "value_en": doctor_en})
    if rx.diagnosis:
        cards.append({"label": "التشخيص", "label_en": "Diagnosis", "value": rx.diagnosis})
    for c in cards:
        c.setdefault("value_en", c["value"])
    sections = [{
        "title": "💊 الأدوية", "title_en": "💊 Medicines",
        "rows": [[it.drug_name, _rx_line(it, "ar")] for it in printed],
        "rows_en": [[it.drug_name, _rx_line(it, "en")] for it in printed],
        "note": "" if printed else "مفيش أدوية في الروشتة دي.",
        "note_en": "" if printed else "No medicines on this prescription."}]
    if rx.notes:
        sections.append({"title": "📝 ملاحظات الدكتور", "title_en": "📝 Doctor's notes",
                         "rows": [[rx.notes]], "rows_en": [[rx.notes]], "note": "", "note_en": ""})
    return {"name": rx.patient.full_name, "updated": local_today().isoformat(),
            "cards": cards, "sections": sections}


def publish_rx(rx, user=None, force=False):
    """The prescription's own page (``rx``). Raises ``NoNumber`` or
    ``parents_outside.OutsideError``."""
    if not _phones(rx.patient):
        raise NoNumber()
    return _put(rx.patient, "rx", rx.id, rx_payload(rx), user, force)


def whatsapp_text(patient, page, lang="ar"):
    """The message that carries the link — and never the secret."""
    from app.models import Setting

    clinic = (Setting.get("clinic_name_ar") if lang == "ar" else None) or Setting.get("clinic_name") or ""
    code_mode = po.login_mode() == "code" and page.code
    if lang == "ar":
        how = (f"الكود: {page.code}" if code_mode else
               "افتحوها بتاريخ ميلاد الطفل وآخر ٤ أرقام من رقم الموبايل المسجّل في العيادة.")
        return f"صفحة {patient.full_name} في {clinic}: {link(page, 'wa')}\n{how}"
    how = (f"Code: {page.code}" if code_mode else
           "Open it with the child's date of birth and the last 4 digits of the mobile registered at the clinic.")
    return f"{patient.full_name}'s page at {clinic}: {link(page, 'wa')}\n{how}"


# ------------------------------------------- a report or results (أ-٣ب)
def publish_doc(patient, ref_kind, ref_id, title, doc_ar, doc_en=None, user=None):
    """A report the clinic already makes as a page of its own (an approved
    assessment, lab results the doctor has seen) put on the parents' site as
    ``r``: shown inside the family's page in a sandboxed frame. Raises
    ``NoNumber`` or ``parents_outside.OutsideError``."""
    from app.utils.clock import local_today

    if not _phones(patient):
        raise NoNumber()
    body = {"name": title, "updated": local_today().isoformat(), "cards": [],
            "sections": [], "doc": doc_ar, "doc_en": doc_en or doc_ar}
    return _put(patient, "r", ref_id, body, user, force=True, ref_kind=ref_kind)


def station_link(patient, ref_kind, ref_id, title, make_docs, user=None):
    """The family's link to the report on the parents' site — or None when
    the site is not set up, the family has no number, or it did not answer;
    the caller then sends the way it did before. ``make_docs`` returns
    ``(doc_ar, doc_en)`` and is only called when the site is set up."""
    import logging

    if not po.configured() or patient is None or not _phones(patient):
        return None
    try:
        doc_ar, doc_en = make_docs()
        return link(publish_doc(patient, ref_kind, ref_id, title, doc_ar, doc_en, user), "wa")
    except po.OutsideError as exc:
        logging.getLogger(__name__).info("parents report page: %s", exc)
        return None
