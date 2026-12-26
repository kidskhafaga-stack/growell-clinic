"""«📈 الأهل أونلاين — المتابعة» (PARENTS_ONLINE_PLAN.md أ-٧, §3-ز).

Two sources, kept apart on purpose:

* **Outside** — what the Worker counted for each page: openings, the
  approximate country and city, the kind of device, the channel (the mark
  before ``#``: ``qr-rx``, ``qr-f``, ``wa``; none is «direct»), the hour,
  and wrong tries. ``pull`` copies them into ``ParentPageStat``, because the
  Worker deletes them with the page.
* **Here** — what families did and what the clinic did with it: requests,
  questions, home readings, uploads and ratings, all already rows in the
  program.

A period counts the pages **made** in it, and the openings of those pages
whenever they came — the Worker keeps totals per page, not a diary — so a
page sent on the 30th and opened on the 2nd counts in the month it was sent.
"""
import json
from collections import Counter
from datetime import datetime, timedelta

#: Wrong tries shown at most, and pages never opened.
LIST_MAX = 50
TOP = 8
#: The channels the program puts on its links; anything else is shown as is.
KNOWN_CHANNELS = ("wa", "qr-rx", "qr-f", "direct")
KIND_ORDER = ("p", "f", "rx", "r")


def _stamp(text):
    """The Worker's ``"YYYY-MM-DD HH:MM"`` (UTC) as a datetime, or ``None``."""
    try:
        return datetime.strptime(str(text or "")[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        return None


# -------------------------------------------------------------- pulling
def pull():
    """Copy the Worker's counts for the program's own pages. Returns how many
    pages were updated. Raises ``parents_outside.OutsideError``."""
    from app.extensions import db
    from app.models import ParentPage, ParentPageStat
    from app.utils import parents_outside as po

    status, data = po._call("GET", "/api/stats")
    if status == 401:
        raise po.OutsideError("key_mismatch")
    if status != 200:
        raise po.OutsideError(f"pull_refused ({status})")
    ours = {(k, p) for k, p in db.session.query(ParentPage.kind, ParentPage.page_id)}
    now, n = datetime.utcnow(), 0
    for key, s in (data.get("stats") or {}).items():
        kind, _, page_id = str(key).partition(":")
        if (kind, page_id) not in ours or not isinstance(s, dict):
            continue                      # the IT person's test pages, or not ours
        row = ParentPageStat.query.filter_by(page_id=page_id).first()
        if row is None:
            row = ParentPageStat(kind=kind, page_id=page_id)
            db.session.add(row)
        # Totals only grow; a Worker that lost a page's counts does not
        # take ours back down.
        row.opens = max(row.opens or 0, int(s.get("n") or 0))
        row.bad = max(row.bad or 0, int(s.get("bad") or 0))
        row.first_at = row.first_at or _stamp(s.get("first"))
        row.last_at = _stamp(s.get("last")) or row.last_at
        row.bad_last = _stamp(s.get("bad_last")) or row.bad_last
        row.counts = json.dumps({f: {str(k)[:60]: int(v) for k, v in (s.get(f) or {}).items()
                                     if isinstance(v, (int, float))}
                                 for f in ParentPageStat.FIELDS}, ensure_ascii=False)
        row.pulled_at = now
        n += 1
    _pull_app(now)
    db.session.commit()
    return n


APP_KEY = "parents_app_stats"


def _pull_app(now):
    """The icon and fingerprint counters (أ-١٥) come along with «حدّث
    الأرقام», so the follow-up screen shows them without another press. A
    Worker that does not answer them leaves the last numbers as they were."""
    from app.models import Setting
    from app.utils import parents_outside as po

    got = po.app_stats()
    if got is not None:
        Setting.set(APP_KEY, json.dumps({**got, "at": now.isoformat(timespec="minutes")}))


def app_numbers():
    """The last counters pulled, totals since the page could be saved — not
    for the period. None before the first pull that brought them."""
    from app.models import Setting

    try:
        d = json.loads(Setting.get(APP_KEY) or "null")
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    return {k: int(d.get(k) or 0) for k in ("install", "app", "bio")}


def last_pulled():
    from app.extensions import db
    from app.models import ParentPageStat

    return db.session.query(db.func.max(ParentPageStat.pulled_at)).scalar()


# -------------------------------------------------------------- the period
def _window(date_from, date_to):
    from app.utils.clock import to_utc

    return (to_utc(datetime.combine(date_from, datetime.min.time())),
            to_utc(datetime.combine(date_to, datetime.max.time())))


def _hour_shift():
    """Hours to add to a UTC hour to get the clinic's."""
    from app.utils.clock import clinic_tz

    tz = clinic_tz()
    if tz is None:
        return 0
    off = datetime.now(tz).utcoffset()
    return int(off.total_seconds() // 3600) if off else 0


def _reach(date_from, date_to):
    """Pages made in the period and how they were opened."""
    from app.models import ParentPage, ParentPageStat

    start, end = _window(date_from, date_to)
    pages = (ParentPage.query.filter(ParentPage.created_at >= start, ParentPage.created_at <= end)
             .order_by(ParentPage.created_at.desc()).all())
    stats = {s.page_id: s for s in ParentPageStat.query.filter(
        ParentPageStat.page_id.in_([p.page_id for p in pages] or [""])).all()}
    by_kind = {k: {"made": 0, "opened": 0} for k in KIND_ORDER}
    tallies = {f: Counter() for f in ParentPageStat.FIELDS}
    opened, opens, never = 0, 0, []
    for p in pages:
        s = stats.get(p.page_id)
        k = by_kind.setdefault(p.kind, {"made": 0, "opened": 0})
        k["made"] += 1
        if s is not None and s.opens:
            opened += 1
            opens += s.opens
            k["opened"] += 1
            for f in ParentPageStat.FIELDS:
                tallies[f].update(s.tally(f))
        elif p.live:
            never.append(p)
    shift = _hour_shift()
    hours = Counter()
    for h, n in tallies["hr"].items():
        if str(h).isdigit():
            hours[(int(h) + shift) % 24] += n
    tallies["cc"].pop("?", None)
    tallies["ci"].pop("", None)
    tallies["ch"].pop("try", None)
    return {"made": len(pages), "opened": opened, "opens": opens,
            "rate": round(100 * opened / len(pages)) if pages else 0,
            "by_kind": by_kind, "never": never[:LIST_MAX], "never_more": max(0, len(never) - LIST_MAX),
            "channels": tallies["ch"].most_common(), "countries": tallies["cc"].most_common(TOP),
            "cities": tallies["ci"].most_common(TOP), "devices": tallies["dv"].most_common(),
            "langs": tallies["lg"].most_common(),
            "hours": [hours.get(h, 0) for h in range(24)]}


def _wrong_tries(date_from, date_to):
    """Pages with wrong tries whose last one fell in the period — a family
    that cannot open its page, most often a number the file has wrong."""
    from app.models import ParentPage, ParentPageStat

    start, end = _window(date_from, date_to)
    rows = (ParentPageStat.query.filter(ParentPageStat.bad > 0, ParentPageStat.bad_last >= start,
                                        ParentPageStat.bad_last <= end)
            .order_by(ParentPageStat.bad.desc()).limit(LIST_MAX).all())
    pages = {p.page_id: p for p in ParentPage.query.filter(
        ParentPage.page_id.in_([r.page_id for r in rows] or [""])).all()}
    return [{"stat": r, "page": pages[r.page_id]} for r in rows if r.page_id in pages]


def _avg_hours(rows, start_attr, end_attr):
    spans = [(getattr(r, end_attr) - getattr(r, start_attr)).total_seconds() / 3600
             for r in rows if getattr(r, end_attr) and getattr(r, start_attr)]
    if not spans:
        return None
    avg = round(sum(spans) / len(spans), 1)
    return int(avg) if avg == int(avg) else avg


def _actions(date_from, date_to):
    """What families did from the page, and what came of it here."""
    from app.models import Feedback, ParentQuestion, ParentReading, ParentRequest, PatientAttachment
    from app.utils import parents_uploads as pu

    start, end = _window(date_from, date_to)

    def within(model, col):
        c = getattr(model, col)
        return model.query.filter(c >= start, c <= end).all()

    asked = within(ParentRequest, "asked_at")
    reqs = [r for r in asked if r.kind != "vax"]
    vax = [r for r in asked if r.kind == "vax"]
    qs = within(ParentQuestion, "asked_at")
    reads = within(ParentReading, "sent_at")
    ups = [a for a in within(PatientAttachment, "created_at") if a.source in (pu.SOURCE, "whatsapp")]
    rates = within(Feedback, "created_at")
    answered = [f for f in rates if f.submitted_at]
    stars = [f.doctor_rating for f in answered if f.doctor_rating]
    page_ups = [a for a in ups if a.source == pu.SOURCE]
    return [
        {"key": "requests", "did": len(reqs),
         "came": {"done": sum(r.status == "done" for r in reqs),
                  "cancelled": sum(r.status == "cancelled" for r in reqs),
                  "waiting": sum(r.status == "new" for r in reqs)},
         "hours": _avg_hours([r for r in reqs if r.status == "done"], "asked_at", "done_at")},
        _vax_row(vax),
        {"key": "questions", "did": len(qs),
         "came": {"answered": sum(q.status in ("answered", "see") for q in qs),
                  "closed": sum(q.status == "closed" for q in qs),
                  "waiting": sum(q.status == "new" for q in qs)},
         "hours": _avg_hours([q for q in qs if q.done_at], "asked_at", "done_at")},
        {"key": "readings", "did": len(reads),
         "came": {"accepted": sum(r.status == "accepted" for r in reads),
                  "rejected": sum(r.status == "rejected" for r in reads),
                  "waiting": sum(r.status == "new" for r in reads)},
         "hours": _avg_hours([r for r in reads if r.done_at], "sent_at", "done_at")},
        {"key": "uploads", "did": len(page_ups),
         "came": {"linked": sum(1 for a in page_ups if a.linked_at),
                  "by_whatsapp": len(ups) - len(page_ups)},
         "hours": _avg_hours([a for a in page_ups if a.linked_at], "created_at", "linked_at")},
        {"key": "ratings", "did": len(answered),
         "came": {"sent": len(rates), "not_rated": len(rates) - len(answered),
                  "low": sum(1 for f in answered if (f.doctor_rating or 5) <= 2 or (f.service_rating or 5) <= 2)},
         "stars": round(sum(stars) / len(stars), 1) if stars else None, "hours": None},
    ]


#: How long after the question a dose of that vaccine still counts as «اتطعّم».
VAX_DAYS = 30
#: The money next to «اتطعّم»: the dose alone, or the whole visit with every
#: service on its bill — the owner's choice, kept (صاحب العيادة ٢٦ ديسمبر:
#: «فى المستشفيات ممكن يعمل كذا خدمة وانا اختار ايه الي يظهر»).
MONEY_KEY = "parents_vax_money"
MONEY_MODES = ("dose", "visit")


def money_mode():
    from app.models import Setting

    mode = Setting.get(MONEY_KEY, "dose") or "dose"
    return mode if mode in MONEY_MODES else "dose"


def _vax_money(doses):
    """``{"dose", "visit", "unbilled"}`` in pounds for the doses counted as
    «اتطعّم». The dose is its own line on its bill (the brand given, or else a
    brand of the same vaccine); the visit is the whole bill less what went
    back. A bill counts once however many of its doses are here, a bill
    refunded whole counts nothing, and a dose with no bill is counted apart —
    never priced from the list."""
    from app.models import Invoice, VaccineBrand
    from app.utils import money

    dose = visit = 0
    unbilled = 0
    seen_items, seen_bills = set(), set()
    brands = {}
    for pv in doses:
        inv = Invoice.query.get(pv.invoice_id) if pv.invoice_id else None
        if inv is None:
            unbilled += 1
            continue
        if inv.status == "refunded":
            continue
        lines = [i for i in inv.items if i.vaccine_brand_id == pv.brand_id and i.id not in seen_items]
        if not lines:
            for i in inv.items:
                if i.vaccine_brand_id and i.id not in seen_items:
                    if i.vaccine_brand_id not in brands:
                        b = VaccineBrand.query.get(i.vaccine_brand_id)
                        brands[i.vaccine_brand_id] = b.vaccine_id if b else None
                    if brands[i.vaccine_brand_id] == pv.vaccine_id:
                        lines.append(i)
        for i in lines[:1]:
            seen_items.add(i.id)
            dose += i.net_piastres
        if inv.id not in seen_bills:
            seen_bills.add(inv.id)
            visit += max(0, inv.total_piastres - inv.refunded_piastres)
    return {"dose": money.pounds(dose), "visit": money.pounds(visit), "unbilled": unbilled}


def _vax_row(rows):
    """أ-٩: «💬 اسأل العيادة عن تطعيم» — asked, answered (a person moved the
    lead), booked (the lead became a booking), and vaccinated: a dose of the
    same vaccine given to the same child within :data:`VAX_DAYS` days of the
    question. Counted, never assumed: a child vaccinated elsewhere is not."""
    from app.models import PatientVaccine

    vaccinated = 0
    doses = []
    for r in rows:
        if r.vaccine_id is None:
            continue
        day = r.asked_at.date()
        pv = PatientVaccine.query.filter(
                PatientVaccine.patient_id == r.patient_id, PatientVaccine.vaccine_id == r.vaccine_id,
                PatientVaccine.event_type == "given", PatientVaccine.given_outside.is_(False),
                PatientVaccine.given_date >= day,
                PatientVaccine.given_date <= day + timedelta(days=VAX_DAYS)
            ).order_by(PatientVaccine.given_date).first()
        if pv is not None:
            vaccinated += 1
            if pv not in doses:
                doses.append(pv)
    leads = [r.lead for r in rows if r.lead is not None]
    top = Counter(r.vaccine for r in rows if r.vaccine is not None).most_common(3)
    contacted = [x for x in leads if x.first_contact_at]
    return {"key": "vax", "did": len(rows),
            "came": {"answered": sum(1 for x in leads if x.stage != "new"),
                     "booked": sum(1 for x in leads if x.stage == "converted"),
                     "vaccinated": vaccinated,
                     "waiting": sum(1 for r in rows if r.lead is None or r.lead.stage == "new")},
            "top": [(v, k) for v, k in top],
            "money": dict(_vax_money(doses), mode=money_mode()) if doses else None,
            "hours": _avg_hours(contacted, "created_at", "first_contact_at")}


def _with_shown(actions, shown):
    for a in actions:
        if "shown" not in a:
            a["shown"] = shown.get(a["key"], 0) if shown else None
    return actions


def _reopen_row(date_from, date_to):
    """أ-٧ «🔄 فتح تاني بعد التحديث»: of the pages sent again with something
    new on them during the period (a dose, a result), how many the family
    opened after that. From the last open the Worker reported at the last
    «حدّث الأرقام» — so a page opened since then is not counted yet."""
    from app.models import ParentPage, ParentPageStat

    start, end = _window(date_from, date_to)
    pages = ParentPage.query.filter(ParentPage.kind.in_(("p", "f")), ParentPage.changed_at.isnot(None),
                                    ParentPage.changed_at >= start, ParentPage.changed_at <= end).all()
    last = {s.page_id: s.last_at for s in
            ParentPageStat.query.filter(ParentPageStat.page_id.in_([p.page_id for p in pages]))} if pages else {}
    back = sum(1 for p in pages if last.get(p.page_id) and last[p.page_id] > p.changed_at)
    return {"key": "reopen", "did": back, "shown": len(pages),
            "came": {"not_opened": len(pages) - back}, "hours": None}


def _shown(date_from, date_to):
    """أ-٧ «اتعرض»: for each action, how many pages offered it while they
    were up during the period (sent before its end, not expired or stopped
    before its start). ``None`` for every action when no such page recorded
    what it offered — pages sent before this was counted — rather than a
    zero that would read as «nobody saw it»."""
    from app.extensions import db
    from app.models import ParentPage

    start, end = _window(date_from, date_to)
    pages = ParentPage.query.filter(ParentPage.kind.in_(("p", "f")),
                                    ParentPage.uploaded_at.isnot(None), ParentPage.uploaded_at <= end,
                                    db.or_(ParentPage.expires_at.is_(None), ParentPage.expires_at >= start),
                                    db.or_(ParentPage.stopped_at.is_(None), ParentPage.stopped_at >= start)).all()
    if not pages:
        return {"pages": 0}             # nothing was up: nobody was shown anything
    known = [p for p in pages if p.offers is not None]
    if not known:
        return {}
    count = Counter(k for p in known for k in p.offers.split(",") if k)
    return {"pages": len(known), **count}


def report(date_from, date_to):
    """Everything the screen shows for the period, with the same-length
    period before it to compare against."""
    days = (date_to - date_from).days + 1
    prev_to = date_from - timedelta(days=1)
    prev_from = prev_to - timedelta(days=days - 1)
    now, before = _reach(date_from, date_to), _reach(prev_from, prev_to)
    return {"reach": now, "prev": {k: before[k] for k in ("made", "opened", "opens", "rate")},
            "prev_from": prev_from, "prev_to": prev_to,
            "wrong": _wrong_tries(date_from, date_to), "actions": _with_shown(_actions(date_from, date_to) + [_reopen_row(date_from, date_to)],
                                                                              _shown(date_from, date_to)),
            "pulled": last_pulled(), "app": app_numbers()}


def resend(page, lang="ar"):
    """``wa.me`` link for a page never opened: the same message, to the
    family's first registered number. ``None`` when there is no number."""
    from app.models import Family
    from app.extensions import db
    from app.utils import parents_pages as pp
    from app.utils.whatsapp import normalize_phone, wa_link

    patient = page.patient
    if page.kind == "f" and page.family_id:
        family = db.session.get(Family, page.family_id)
        text = pp.family_whatsapp_text(family, page, lang) if family else None
    elif page.kind == "p" and patient is not None:
        text = pp.whatsapp_text(patient, page, lang)
    else:
        text = pp.link(page, "wa")
    phones = pp._phones(patient) if patient is not None else []
    if not text or not phones:
        return None
    number = normalize_phone(phones[0][0])
    return wa_link(number, text) if number else None


# ------------------------------------------------------- one child (§4)
def for_child(patient):
    """The child's own line: how often their pages were opened (the child's
    page, prescriptions, reports, and the family page), last when, from where
    and on what, and what the family did from them. ``None`` when no page
    of theirs was ever opened and they did nothing from one."""
    from app.models import Feedback, ParentPage, ParentPageStat, ParentQuestion, ParentReading, ParentRequest, PatientAttachment
    from app.utils import parents_uploads as pu

    q = ParentPage.query.filter(ParentPage.patient_id == patient.id)
    pages = q.all()
    if patient.family_id:
        pages += ParentPage.query.filter(ParentPage.kind == "f", ParentPage.family_id == patient.family_id,
                                         ParentPage.patient_id != patient.id).all()
    stats = ParentPageStat.query.filter(ParentPageStat.page_id.in_([p.page_id for p in pages] or [""])).all()
    tallies = {f: Counter() for f in ParentPageStat.FIELDS}
    for s in stats:
        for f in ParentPageStat.FIELDS:
            tallies[f].update(s.tally(f))
    tallies["cc"].pop("?", None)
    tallies["ch"].pop("try", None)
    did = {"requests": ParentRequest.query.filter(ParentRequest.patient_id == patient.id,
                                                  ParentRequest.kind != "vax").count(),
           "vax": ParentRequest.query.filter_by(patient_id=patient.id, kind="vax").count(),
           "questions": ParentQuestion.query.filter_by(patient_id=patient.id).count(),
           "readings": ParentReading.query.filter_by(patient_id=patient.id).count(),
           "uploads": PatientAttachment.query.filter_by(patient_id=patient.id, source=pu.SOURCE).count(),
           "ratings": Feedback.query.filter(Feedback.patient_id == patient.id,
                                            Feedback.submitted_at.isnot(None)).count()}
    opens = sum(s.opens or 0 for s in stats)
    if not opens and not any(did.values()) and not any(s.bad for s in stats):
        return None
    lasts = [s.last_at for s in stats if s.last_at]
    return {"opens": opens, "last": max(lasts) if lasts else None,
            "bad": sum(s.bad or 0 for s in stats),
            "countries": [k for k, _ in tallies["cc"].most_common(3)],
            "devices": [k for k, _ in tallies["dv"].most_common(3)],
            "channels": tallies["ch"].most_common(), "did": did, "pulled": last_pulled()}


# ------------------------------------------------------------ Excel (§5)
def workbook(date_from, date_to, lang="ar"):
    """The screen as an Excel file: a sheet per box, and one row per page."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    from app.i18n import t
    from app.models import ParentPageStat, ParentPage
    from app.utils.clock import stamp

    rep = report(date_from, date_to)
    r = rep["reach"]
    wb = Workbook()

    def sheet(title, header, rows, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title[:31]
        ws.sheet_view.rightToLeft = lang == "ar"
        ws.append(header)
        for c in ws[1]:
            c.font = Font(bold=True)
        for row in rows:
            ws.append(list(row))
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = max(12, min(40, max(len(str(c.value or "")) for c in col) + 2))
        return ws

    T = lambda k: t("parents_stats." + k)  # noqa: E731
    label = lambda prefix, k: (T(prefix + k) if T(prefix + k) != "parents_stats." + prefix + k else k)  # noqa: E731
    sheet(T("x_summary"), [T("x_what"), T("x_now"), T("x_before")], [
        (T("made"), r["made"], rep["prev"]["made"]),
        (T("opened"), r["opened"], rep["prev"]["opened"]),
        (T("x_rate"), r["rate"], rep["prev"]["rate"]),
        (T("opens"), r["opens"], rep["prev"]["opens"]),
        (T("wrong_pages"), len(rep["wrong"]), ""),
        (T("x_period"), f"{date_from} → {date_to}", f"{rep['prev_from']} → {rep['prev_to']}")]
        + ([(t("parents_app.n_" + k) + " (" + T("app_total") + ")", v, "") for k, v in rep["app"].items()]
           if rep["app"] else []), first=True)
    sheet(T("channels"), [T("channels"), T("opens")], [(label("ch_", k), v) for k, v in r["channels"]])
    sheet(T("devices"), [T("devices"), T("opens")], [(label("dv_", k), v) for k, v in r["devices"]])
    sheet(T("countries"), [T("countries"), T("opens")], r["countries"])
    sheet(T("cities"), [T("cities"), T("opens")], r["cities"])
    sheet(T("x_hours"), [T("x_hour"), T("opens")], [(h, v) for h, v in enumerate(r["hours"])])
    sheet(T("by_kind"), [T("kind"), T("made"), T("opened")],
          [(T("k_" + k), v["made"], v["opened"]) for k, v in r["by_kind"].items()])
    sheet(T("x_actions"), [T("action"), T("shown"), T("did")] + [T("came")] + [T("avg_time")],
          [(T("a_" + a["key"]), a["shown"] if a["shown"] is not None else "", a["did"],
            ("، " if lang == "ar" else ", ").join(
                [f"{T('c_' + k)} {v}" for k, v in a["came"].items()]
                + ([f"{T('money_' + a['money']['mode'])} {a['money'][a['money']['mode']]:.2f}"]
                   if a.get("money") else [])),
            a["hours"] if a["hours"] is not None else "") for a in rep["actions"]])
    sheet(T("x_wrong"), [T("child"), T("kind"), T("tries"), T("last")],
          [(w["page"].patient.display_name(lang) if w["page"].patient else "", T("k_" + w["page"].kind), w["stat"].bad,
            stamp(w["stat"].bad_last) if w["stat"].bad_last else "") for w in rep["wrong"]])
    # One row per page made in the period, opened or not.
    start, end = _window(date_from, date_to)
    pages = (ParentPage.query.filter(ParentPage.created_at >= start, ParentPage.created_at <= end)
             .order_by(ParentPage.created_at).all())
    stats = {s.page_id: s for s in ParentPageStat.query.filter(
        ParentPageStat.page_id.in_([p.page_id for p in pages] or [""])).all()}
    sheet(T("x_pages"), [T("child"), T("kind"), T("sent"), T("opens"), T("x_last_open"), T("tries")],
          [(p.patient.display_name(lang) if p.patient else "", T("k_" + p.kind), stamp(p.created_at),
            (stats.get(p.page_id).opens if stats.get(p.page_id) else 0),
            (stamp(stats[p.page_id].last_at) if p.page_id in stats and stats[p.page_id].last_at else ""),
            (stats.get(p.page_id).bad if stats.get(p.page_id) else 0)) for p in pages])
    import io
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
