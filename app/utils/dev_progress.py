"""«الدرجة ما اتحسنتش بعد جلستين» — the clinic's own table for the
developmental panel (the owner's decision of 10 Dec 2026, SPECIALTY_REVIEW_PLAN).

The owner's rule, word for word: the alert is kept, «لكن نجعله تنبيهاً ذكياً
وليس قاعدة ثابتة لكل الأطفال … لا نفعّل التنبيه إلا بعد تحديد مقياس التقييم
المستخدم، واتجاه التحسن، والحد الأدنى للتحسن ذي الدلالة … ويكون التنبيه قابلاً
للضبط حسب نوع برنامج التأهيل».

**The program ships no row.** Each row is the clinic's:

* the scale — one number box of the developmental panel (the general
  «درجة تقييم الجلسة», M-CHAT, the Vanderbilt counts …);
* which way is better — a lower score or a higher one. A score going down
  is not an improvement until somebody says so;
* the smallest change that means something, in the scale's own points;
* after how many sessions (2 unless the clinic writes another);
* the programme it is for — empty means every programme.

**How a child is read.** The baseline is the newest reading of that scale on
or before «تاريخ بداية الجلسات». Each visit after the start with a reading is
one session. Once there are as many as the row asks, the newest is compared
with the baseline; a change smaller than the clinic's number, in the
clinic's direction, fires. No start date, no baseline, too few sessions or
no row for the child's programme: silent — the program never guesses one.

For every scale, a row written for the child's own programme wins over a
general one (no programme), wherever it sits; among the same kind the first
row wins.
"""
import json

SETTING = "dev_progress_rules"
DIRECTIONS = ("lower", "higher")
PROGRAMME_FIELD, START_FIELD = "rehab_programme", "rehab_start"
DEFAULT_SESSIONS = 2


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v and v >= 0 else None


def _panel():
    """The panel that carries «تاريخ بداية الجلسات» — found by its box, not
    by its name: the program does not know what a specialty is
    (tests/test_the_rest_of_the_specialties.py)."""
    from app.utils import panels

    for meta in panels.all_panels().values():
        if any(f.get("code") == START_FIELD for f in meta.get("fields", [])):
            return meta
    return None


def scales():
    """The developmental panel's number boxes a row may name, in panel
    order: ``[(code, label_ar)]``. Retired boxes are left out."""
    meta = _panel()
    return [(f["code"], f.get("label_ar") or f["code"]) for f in (meta or {}).get("fields", [])
            if f.get("type") == "number" and not f.get("retired")]


def rows():
    from app.models import Setting

    try:
        got = json.loads(Setting.get(SETTING) or "[]")
    except (TypeError, ValueError):
        return []
    return [r for r in got if isinstance(r, dict) and clean(r)]


def clean(row):
    """One row as kept, or ``None`` when it is missing the scale, the
    direction or the smallest change (all three are the owner's condition)."""
    known = {c for c, _ in scales()}
    scale = (row.get("scale") or "").strip()
    better = row.get("better")
    change = _num(row.get("min_change"))
    if scale not in known or better not in DIRECTIONS or not change:
        return None
    sessions = _num(row.get("sessions"))
    sessions = int(sessions) if sessions and sessions >= 1 else DEFAULT_SESSIONS
    out = {"scale": scale, "better": better, "min_change": change,
           "sessions": min(sessions, 50)}
    programme = (row.get("programme") or "").strip()[:80]
    if programme:
        out["programme"] = programme
    return out


def set_rows(new):
    from app.models import Setting

    kept = [c for c in (clean(r) for r in new) if c]
    Setting.set(SETTING, json.dumps(kept, ensure_ascii=False))
    return kept


def _same(a, b):
    return " ".join((a or "").split()).casefold() == " ".join((b or "").split()).casefold()


def facts(patient_id):
    """The programme and the start date as the file holds them."""
    from app.utils import jadas, panel_alerts

    return {"programme": jadas.latest_text(patient_id, PROGRAMME_FIELD),
            "start": panel_alerts._panel_date(patient_id, START_FIELD)}


def readings(patient_id, scale):
    """``[(day, value)]`` oldest first, one per visit (the newest of that
    visit). The day is the visit's own date; a reading with no visit falls
    on the clinic's local day it was written, and those of one day count as
    one session (the newest of the day)."""
    from app.extensions import db
    from app.models import Measurement, Visit
    from app.utils.clock import local_date

    got = (db.session.query(Measurement, Visit.visit_date)
           .outerjoin(Visit, Visit.id == Measurement.visit_id)
           .filter(Measurement.patient_id == patient_id, Measurement.code == scale,
                   Measurement.value_num.isnot(None))
           .order_by(Measurement.recorded_at, Measurement.id).all())
    by_visit = {}
    for m, visit_day in got:
        day = visit_day or local_date(m.recorded_at)
        by_visit[m.visit_id or ("day", day)] = (day, m.value_num)
    return sorted(by_visit.values(), key=lambda r: r[0])


def row_for(scale, programme, table=None):
    """``(row number from 1, row)`` for this scale — the first row written
    for the child's own programme, else the first general row (no
    programme) — or ``(None, None)``. A programme's row is meant for it
    wherever it sits in the table."""
    general = None
    for i, row in enumerate(table if table is not None else rows(), start=1):
        if row["scale"] != scale:
            continue
        if row.get("programme"):
            if programme and _same(row["programme"], programme):
                return i, row
        elif general is None:
            general = (i, row)
    return general or (None, None)


def check(patient_id):
    """What fires for this child: ``None``, or the first scale whose sessions
    did not move far enough — ``{scale, label, better, min_change, sessions,
    base, base_on, now, now_on, change, row, programme, start}``."""
    table = rows()
    if not table:
        return None
    f = facts(patient_id)
    if f["start"] is None:
        return None
    labels = dict(scales())
    done = set()
    for row in table:
        scale = row["scale"]
        if scale in done:
            continue
        done.add(scale)
        n, chosen = row_for(scale, f["programme"], table)
        if chosen is None:
            continue
        seen = readings(patient_id, scale)
        before = [r for r in seen if r[0] <= f["start"]]
        after = [r for r in seen if r[0] > f["start"]]
        if not before or len(after) < chosen["sessions"]:
            continue
        (base_on, base), (now_on, now) = before[-1], after[-1]
        change = (base - now) if chosen["better"] == "lower" else (now - base)
        if change < chosen["min_change"]:
            return {"scale": scale, "label": labels.get(scale, scale), "better": chosen["better"],
                    "min_change": chosen["min_change"], "sessions": len(after),
                    "base": base, "base_on": base_on, "now": now, "now_on": now_on,
                    "change": round(change, 2), "row": n,
                    "programme": chosen.get("programme"), "start": f["start"]}
    return None
