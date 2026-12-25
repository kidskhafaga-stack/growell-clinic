"""«قبل التشغيل» — is this clinic's parents' page ready to open?
(PARENTS_ONLINE_PLAN.md أ-١٤.)

The same parents' page goes to any doctor or centre, unchanged: their own
Cloudflare account, their own key, their own brand. What differs is what each
clinic has set, and a new clinic sets it in the wrong order over a week.

Like ``utils/readiness``, **a checklist that inspects, not a form that
asks**: every row is answered by looking at what is already written, so it is
right whether it was set here, on another screen, or by the IT person.

Each row is ``{"key", "state", "args", "href"}``. ``state`` is:

* ``ok`` — done;
* ``todo`` — needed before families are sent the link;
* ``choice`` — the clinic's own decision, either way is fine; the row says
  what is chosen now so nobody is surprised.

Nothing here reads the key itself — only whether one is written.
"""
from datetime import datetime

#: What a successful «جرّب الاتصال» leaves behind: the Worker's version and
#: when, as ``"pp-14 2026-12-24T18:00:00"``. Not a secret.
LAST_TRY_KEY = "parents_last_try"
#: When «حدّث صفحة العيادة» last went through.
BRAND_SENT_KEY = "parents_brand_sent"
#: The logo the phone icon needs (أ-١٥).
ICON_MIN = 192


def note_try(version):
    from app.models import Setting

    Setting.set(LAST_TRY_KEY, f"{version or '?'} {datetime.utcnow().isoformat(timespec='seconds')}")


def note_brand():
    from app.models import Setting

    Setting.set(BRAND_SENT_KEY, datetime.utcnow().isoformat(timespec="seconds"))


def last_try():
    """``(version, when)`` of the last successful test, or ``None``."""
    from app.models import Setting

    raw = (Setting.get(LAST_TRY_KEY) or "").split()
    if len(raw) != 2:
        return None
    try:
        return raw[0], datetime.fromisoformat(raw[1])
    except ValueError:
        return None


def _day(when):
    from app.utils.clock import local_date

    return local_date(when).isoformat() if when else ""


def _connection(url_for):
    from app.utils import parents_outside as po

    st = po.status()
    here = url_for("settings.parents_online")
    rows = [{"key": "address", "state": "ok" if st["url"] else "todo", "args": {}, "href": here},
            {"key": "key", "state": "ok" if st["key_written"] and not st["key_short"] else "todo",
             "args": {}, "href": here}]
    got = last_try()
    if got is None:
        rows.append({"key": "tried", "state": "todo", "args": {}, "href": here})
    else:
        version, when = got
        ok = version == po.WORKER_VERSION
        rows.append({"key": "tried" if ok else "tried_old", "state": "ok" if ok else "todo",
                     "args": {"theirs": version, "ours": po.WORKER_VERSION, "day": _day(when)},
                     "href": here})
    return rows


def _brand(url_for):
    from app.models import Setting
    from app.utils import parents_outside as po

    b = po.brand()
    size = po.logo_size()
    sent = (Setting.get(BRAND_SENT_KEY) or "").strip()
    missing = []
    if not b.get("name"):
        missing.append("name")
    if not size:
        missing.append("logo")
    elif min(size) < ICON_MIN:
        missing.append("logo_small")
    if missing:
        return {"key": "brand", "state": "todo", "args": {"missing": missing},
                "href": url_for("settings.index")}
    try:
        when = datetime.fromisoformat(sent) if sent else None
    except ValueError:
        when = None
    return {"key": "brand_sent" if when else "brand_unsent", "state": "ok" if when else "todo",
            "args": {"day": _day(when)}, "href": url_for("settings.parents_online")}


def _parts(url_for):
    """What families can do on the page — the clinic's choice, each way fine."""
    from app.utils import parents_questions as pq
    from app.utils import parents_readings as prd
    from app.utils import parents_requests as pr
    from app.utils import parents_uploads as pu

    here = url_for("settings.parents_online")
    reqs = [k for k in pr.KINDS if pr.config(k).get("on")]
    cfg = prd.config()
    reads = list(cfg.get("kinds") or []) if cfg.get("on") else []
    return [
        {"key": "requests", "state": "choice", "args": {"kinds": reqs}, "href": here + "#requests"},
        {"key": "readings", "state": "choice", "args": {"kinds": reads}, "href": here + "#readings"},
        {"key": "uploads", "state": "choice", "args": {"on": pu.on()}, "href": here + "#uploads"},
        {"key": "questions", "state": "choice", "args": {"on": pq.on()}, "href": here + "#questions"},
    ]


def _working_panels():
    """The panels an active doctor of this clinic works."""
    from app.models import User

    out = set()
    for u in User.query.filter(User.is_active.is_(True), User.specialty_panels.isnot(None)).all():
        out.update(p.strip() for p in (u.specialty_panels or "").split(",") if p.strip())
    return out


def _cards(url_for):
    """Each specialty card a doctor here could use: off is a choice; on
    without approved warning signs waits for that doctor."""
    from app.utils import parents_cards as pc
    from app.utils.facility import module_enabled

    if not module_enabled("panels"):
        return []
    panels = _working_panels()
    rows = []
    for key, c in pc.cards().items():
        if c.get("panel") not in panels:
            continue
        name = {"ar": c.get("title", key), "en": c.get("title_en") or c.get("title", key)}
        href = url_for("panels.parents_card", key=key)
        if not pc.on(key):
            rows.append({"key": "card_off", "state": "choice", "args": {"card": name}, "href": href})
        elif pc.approved(key) is None:
            rows.append({"key": "card_unapproved", "state": "todo", "args": {"card": name}, "href": href})
        else:
            rows.append({"key": "card_ready", "state": "ok", "args": {"card": name}, "href": href})
    return rows


def checklist(url_for):
    """The rows, in the order a new clinic does them. ``url_for`` is passed
    in so this stays a plain function the tests can call."""
    rows = _connection(url_for) + [_brand(url_for)] + _parts(url_for) + _cards(url_for)
    need = [r for r in rows if r["state"] != "choice"]
    return {"rows": rows, "done": sum(1 for r in need if r["state"] == "ok"), "of": len(need),
            "ready": all(r["state"] == "ok" for r in need)}
