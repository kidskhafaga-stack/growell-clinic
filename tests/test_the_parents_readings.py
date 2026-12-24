"""«قراءات من الأهل» — PARENTS_ONLINE_PLAN.md أ-١١ (§3-ح-٢).

The plan: «الأم تكتب الوزن … من صفحة الطفل. القراءة بتوصل البرنامج في
«قراءات من الأهل»، وما بتدخلش ملف الطفل لوحدها: الممرضة أو الدكتور يأكدها أو
يرفضها … بتتسجّل بمصدرها «قياس في البيت»، وبتظهر على المنحنى بشكل مختلف …
الافتراضي الوزن بس».

Held here:

* nothing is asked until the clinic turns it on, and weight only by default;
* the Worker takes only the kinds asked for, a number a person could have
  measured and a recent day, with the page's own secret — and no name;
* the reading is not the child's file until a doctor or a nurse confirms it;
  then it is a growth record marked ``home`` and a square on the page's chart;
* turned down keeps the reason, and the page tells the family either way;
* while it waits, the family's own page draws it as a temporary orange mark,
  apart from the clinic's points — the clinic's chart shows nothing yet;
* the red mark is WHO's limit of the impossible, never the program's own;
* the doors are there, and a clinic without the growth module sees none.
"""
from datetime import timedelta

from tests.test_parents_ask_the_clinic import MOTHER, _check, _child_page, _secret
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_family_page_outside import _open, _set, _sibling
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture


def _today(clinic):
    from app.utils.clock import local_today
    with clinic["app"].app_context():
        return local_today()


def _turn_on(clinic, kinds=("w",)):
    from app.extensions import db
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        prd.save_config(True, list(kinds))
        db.session.commit()


def _send(po, kind, page_id, check, k="", **vals):
    return po._call("POST", f"/api/{kind}/{page_id}/read", {"check": check, "k": k, **vals}, auth=False)


def _nurse(clinic):
    from app.extensions import db
    from app.models import User
    with clinic["app"].app_context():
        u = User(username="nurse", full_name="الممرضة", role="nursing", is_active=True)
        u.set_password("secret")
        db.session.add(u)
        db.session.commit()
    return clinic["sign_in"]("nurse")


# ---------------------------------------------------------------- off
def test_nothing_is_asked_until_the_clinic_turns_it_on(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        assert "reads" not in pp.payload(db.session.get(Patient, clinic["ids"]["child"]))
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, _secret(clinic))
    status, data = _send(po, "p", page_id, check, d=_today(clinic).isoformat(), w=11.2)
    assert status == 400 and data["error"] == "not offered"
    client = clinic["sign_in"]("doc")
    assert "data-parents-readings-door" not in client.get("/patients/").get_data(as_text=True)
    assert "data-none-offered" in client.get("/growth/parents-readings").get_data(as_text=True)


def test_the_manager_turns_it_on_weight_only_by_default(clinic):
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-readings-settings" in page and 'data-read-kind="hc"' in page
    boss.post("/settings/parents-online", data={"action": "readings", "read_on": "1"})
    from app.models import ActivityLog
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        assert prd.config() == {"on": True, "kinds": ["w"]}
        assert prd.offered() == ["w"]
        assert ActivityLog.query.filter_by(action="parents_online.readings").count() == 1
    boss.post("/settings/parents-online", data={"action": "readings", "read_on": "1",
                                                "read_kind": ["w", "h", "nonsense"]})
    with clinic["app"].app_context():
        assert prd.offered() == ["w", "h"]
    assert "data-parents-readings-door" in clinic["sign_in"]("doc").get("/patients/").get_data(as_text=True)


# ------------------------------------------------------- the whole road
def test_sent_from_the_page_pulled_confirmed_and_drawn(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _turn_on(clinic, ("w", "h"))
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    opened = _open(po, "p", page_id, key, secret)
    assert [x["t"] for x in opened["reads"]["kinds"]] == ["w", "h"] and opened["reads"]["mine"] == []
    check = _check(po, "p", page_id, key, secret)
    day = (_today(clinic) - timedelta(days=2)).isoformat()

    assert _send(po, "p", page_id, check, d=day, w=11.2, h=84.5) == (200, {"ok": True})
    assert _send(po, "p", page_id, check, d=day, hc=47)[0] == 400              # not asked for
    assert _send(po, "p", page_id, check, d=day, w=1120)[0] == 400             # a typing slip
    assert _send(po, "p", page_id, "0" * 64, d=day, w=11)[0] == 401            # the wrong secret
    future = (_today(clinic) + timedelta(days=5)).isoformat()
    assert _send(po, "p", page_id, check, d=future, w=11)[0] == 400
    # Only the numbers, the day and the time reached the Worker — no name.
    status, data = po._call("GET", "/api/reads")
    assert status == 200 and len(data["reads"]) == 1
    assert set(data["reads"][0]) == {"key", "kind", "id", "d", "w", "h", "k", "at"}

    from app.models import GrowthRecord, ParentReading
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        assert prd.pull() == {"new": 1, "dropped": 0}
        assert prd.pull() == {"new": 0, "dropped": 0}                          # taken off the Worker
        r = ParentReading.query.one()
        assert (r.status, r.weight_kg, r.height_cm, r.head_circ_cm) == ("new", 11.2, 84.5, None)
        assert r.measured_on.isoformat() == day
        # Not the child's file yet.
        assert GrowthRecord.query.filter_by(patient_id=clinic["ids"]["child"]).count() == 0
        rid = r.id

    client = clinic["sign_in"]("doc")
    chart = client.get(f"/growth/{clinic['ids']['child']}").get_data(as_text=True)
    assert "data-home-waiting" in chart
    screen = client.get("/growth/parents-readings").get_data(as_text=True)
    assert f'data-reading="{rid}"' in screen and "data-accept" in screen and "data-flag" not in screen
    assert "data-parents-readings-door" in client.get("/patients/").get_data(as_text=True)
    # The page says it is waiting, and draws it on the family's chart for
    # now, apart from the clinic's points (the owner: «مؤشر مؤقت … بلون مختلف»).
    waiting = _open(po, "p", page_id, key, secret)
    assert waiting["reads"]["mine"] == [{"d": day, "v": [["w", 11.2], ["h", 84.5]], "state": "new"}]
    charts = {c["ind"]: c for c in waiting["charts"]}
    assert [p[1:] for p in charts["wfa"]["tmp"]] == [[11.2, day]]
    assert [p[1:] for p in charts["hfa"]["tmp"]] == [[84.5, day]]
    assert all(p[3] != "home" for p in charts["wfa"]["pts"])

    client.post("/growth/parents-readings", data={"action": "accept", "reading_id": rid})
    with clinic["app"].app_context():
        r = ParentReading.query.one()
        rec = GrowthRecord.query.filter_by(patient_id=clinic["ids"]["child"]).one()
        assert r.status == "accepted" and r.growth_record_id == rec.id and r.done_by is not None
        assert (rec.source, rec.weight_kg, rec.height_cm, rec.record_date.isoformat()) == ("home", 11.2, 84.5, day)
        assert rec.bmi == round(11.2 / 0.845 ** 2, 1)
    # Decided once.
    client.post("/growth/parents-readings", data={"action": "accept", "reading_id": rid})
    with clinic["app"].app_context():
        assert GrowthRecord.query.filter_by(patient_id=clinic["ids"]["child"]).count() == 1
    # The page was sealed again: confirmed, and a square on its chart.
    again = _open(po, "p", page_id, key, secret)
    assert again["reads"]["mine"][0]["state"] == "accepted"
    weight = next(c for c in again["charts"] if c["ind"] == "wfa")
    assert weight["pts"][-1][3] == "home" and "tmp" not in weight
    # The growth screen's point says so too; the table marks the row.
    data = client.get(f"/growth/{clinic['ids']['child']}/data?ref=WHO&indicator=wfa").get_json()
    assert data["points"][-1]["source"] == "home"
    assert "data-home-row" in client.get(f"/growth/{clinic['ids']['child']}").get_data(as_text=True)


def test_turned_down_keeps_the_reason_and_the_page_says_so(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _turn_on(clinic)
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    check = _check(po, "p", page_id, key, secret)
    _send(po, "p", page_id, check, d=_today(clinic).isoformat(), w=11.4)
    from app.models import GrowthRecord, ParentReading
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        prd.pull()
        rid = ParentReading.query.one().id
    nurse = _nurse(clinic)
    nurse.post("/growth/parents-readings", data={"action": "reject", "reading_id": rid,
                                                 "reason": "ميزان البيت بالهدوم"})
    with clinic["app"].app_context():
        r = ParentReading.query.one()
        assert (r.status, r.reject_reason) == ("rejected", "ميزان البيت بالهدوم")
        assert GrowthRecord.query.count() == 0
    after = _open(po, "p", page_id, key, secret)
    assert after["reads"]["mine"][0]["state"] == "rejected"
    assert all("tmp" not in c for c in after.get("charts", []))


def test_only_a_doctor_or_a_nurse_decides(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _turn_on(clinic)
    page_id, key = _child_page(clinic, po)
    _send(po, "p", page_id, _check(po, "p", page_id, key, _secret(clinic)),
          d=_today(clinic).isoformat(), w=11.4)
    from app.models import ParentReading
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        prd.pull()
        rid = ParentReading.query.one().id
    desk = clinic["sign_in"]("desk")
    page = desk.get("/growth/parents-readings")
    if page.status_code == 200:
        body = page.get_data(as_text=True)
        assert "data-view-only" in body and "data-accept" not in body
    assert desk.post("/growth/parents-readings", data={"action": "accept", "reading_id": rid}).status_code == 403
    with clinic["app"].app_context():
        assert ParentReading.query.one().status == "new"
    # The nurse's answer goes back to the same list and its filter — never
    # to an address in the form (CodeQL on #687: «/\\evil.com» passed the old
    # check, and browsers read the backslash as a slash).
    nurse = clinic["sign_in"]("doc")
    pid = clinic["ids"]["child"]
    res = nurse.post(f"/growth/parents-readings?show=all&patient_id={pid}",
                     data={"action": "reject", "reading_id": rid, "reason": "x",
                           "back": "/\\evil.example/"})
    where = res.headers["Location"]
    assert "evil" not in where and "/growth/parents-readings" in where
    assert "show=all" in where and f"patient_id={pid}" in where


# ------------------------------------------------------- limits and flags
def test_four_a_day_and_a_flag_only_by_whos_limits(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _turn_on(clinic)
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, _secret(clinic))
    day = _today(clinic).isoformat()
    # 11 kg is ordinary for a child of two; 45 kg is beyond WHO's +5.
    for w in (11.0, 11.3, 45.0, 11.1):
        assert _send(po, "p", page_id, check, d=day, w=w)[0] == 200
    status, data = _send(po, "p", page_id, check, d=day, w=11.2)
    assert status == 429 and data["error"] == "too_many_today"
    from app.models import ParentReading
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        prd.pull()
        flagged = {r.weight_kg: prd.flags(r) for r in ParentReading.query.all()}
    assert flagged == {11.0: [], 11.3: [], 45.0: ["w"], 11.1: []}
    screen = clinic["sign_in"]("doc").get("/growth/parents-readings").get_data(as_text=True)
    assert screen.count('data-flag="w"') == 1


def test_the_limits_are_whos(clinic):
    from app.utils import parents_readings as prd
    assert prd.IMPLAUSIBLE == {"wfa": (-6.0, 5.0), "hfa": (-6.0, 6.0), "hcfa": (-5.0, 5.0)}


def test_the_family_page_names_the_child_by_a_token(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic, (("mother", MOTHER),))
    sid, fid = _sibling(clinic)
    _set(clinic, parents_family_mode="days")
    _turn_on(clinic)
    clinic["sign_in"]("doc").post(f"/vaccinations/family/{fid}/parents-page", data={"action": "publish"})
    from app.models import ParentPage, ParentReading
    from app.utils import parents_crypto as pc
    from app.utils import parents_readings as prd
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        page = ParentPage.query.filter_by(kind="f", stopped_at=None).one()
        page_id, key = page.page_id, page.link_key
        token = pr.kid_token(sid)
    secret = pc.secret_for("2022-06-06", MOTHER)
    opened = _open(po, "f", page_id, key, secret)
    assert all(k["reads"]["kinds"][0]["t"] == "w" for k in opened["kids"])
    check = _check(po, "f", page_id, key, secret)
    day = _today(clinic).isoformat()
    assert _send(po, "f", page_id, check, d=day, w=15)[0] == 400                # which child?
    assert _send(po, "f", page_id, check, token, d=day, w=15.2)[0] == 200
    assert _send(po, "f", page_id, check, "f" * 16, d=day, w=15)[0] == 200      # a token for nobody
    with clinic["app"].app_context():
        assert prd.pull() == {"new": 1, "dropped": 1}
        assert ParentReading.query.one().patient_id == sid


def test_no_door_and_nothing_asked_without_the_growth_module(clinic, monkeypatch):
    _turn_on(clinic)
    from app.utils import facility
    real = facility.module_enabled
    monkeypatch.setattr(facility, "module_enabled", lambda m: m != "growth" and real(m))
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        assert prd.offered() == []
    assert "data-parents-readings-door" not in clinic["sign_in"]("doc").get("/patients/").get_data(as_text=True)


def test_the_worker_knows_readings_and_says_so_in_its_version():
    import os
    import re

    from app.utils import parents_outside as po
    src = open(os.path.join(os.path.dirname(__file__), "..", "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert re.search(r"export const VERSION = '([^']+)'", src).group(1) == po.WORKER_VERSION and int(po.WORKER_VERSION.split("-")[1]) >= 6
    assert "function reads(k)" in src and "/api/reads" in src
    body = src.split("function reads(k)")[1].split("\n  }\n")[0]
    assert "innerHTML" not in body
    # The Worker's ranges are the program's.
    from app.utils.parents_readings import RANGE
    for k, (lo, hi) in RANGE.items():
        assert re.search(rf"{k}: \[{lo:g}, {hi:g}\]", src), k
