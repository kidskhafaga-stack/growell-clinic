"""Typed sugar readings from home — PARENTS_ONLINE_PLAN.md أ-١٦ (step ٢).

The owner: «او يسحب قياسات السكر فى الفترات إلى عيبعتها».

Held here:

* nothing after an update; only the diabetes doctor asks, from the diabetes
  card, and only a child the card applies to is asked;
* the page offers the five times of day in mg/dL; the Worker takes only
  those, in range, and nothing that was not asked;
* nothing counts until someone in the clinic confirms; then the visit's
  «من البيت» card shows, by time of day, how many, the last, the lowest and
  the highest as typed — and nothing is written into the panel, and no
  average or «time in range» is worked out;
* the heart's and the growth readings are unchanged.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.test_parents_ask_the_clinic import _check, _child_page  # noqa: E402
from tests.test_the_family_page_outside import _open  # noqa: E402
from tests.test_the_parents_page_outside import local_worker  # noqa: E402,F401
from tests.test_the_sugar_report_from_home import CARD, _secret, endo  # noqa: E402,F401
from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_childs_page_outside import no_outside  # noqa: E402,F401

SLOTS = ["gf", "gl", "gd", "gb", "gn"]


def _ask(c, kinds=("bg",), who="doc"):
    return c["sign_in"](who).post(CARD, data={"action": "reads", "reads": list(kinds)})


def _kinds(c):
    from app.models import Patient
    from app.utils import parents_pages as pp
    with c["app"].app_context():
        body = pp.payload(c["db"].session.get(Patient, c["ids"]["child"]))
    return [k["t"] for k in (body.get("reads") or {}).get("kinds", [])]


def _today(c):
    from app.utils.clock import local_today
    with c["app"].app_context():
        return local_today()


def _send(po, page_id, check, **vals):
    return po._call("POST", f"/api/p/{page_id}/read", {"check": check, "k": "", **vals}, auth=False)


def _record(c):
    return c["sign_in"]("doc").get(f"/visits/{c['ids']['visit']}/record").get_data(as_text=True)


# ------------------------------------------------------------ who asks
def test_nothing_after_an_update_and_only_the_diabetes_doctor_asks(endo):
    assert _kinds(endo) == []
    page = endo["sign_in"]("boss").get(CARD).get_data(as_text=True)
    assert 'data-read-kind="bg"' in page
    # The administrator may turn it off, not on.
    assert _ask(endo, who="boss").status_code == 403
    assert _kinds(endo) == []
    _ask(endo)
    assert _kinds(endo) == SLOTS
    # The device report's switch is separate: asking for one leaves the other.
    from app.utils import parents_cards as pc
    with endo["app"].app_context():
        assert pc.reads_config("diabetes") == ["bg"]


def test_a_child_the_card_does_not_apply_to_is_not_asked(endo):
    from app.models import PatientProblem
    _ask(endo)
    with endo["app"].app_context():
        PatientProblem.query.filter_by(patient_id=endo["ids"]["child"]).delete()
        endo["db"].session.commit()
    assert _kinds(endo) == []


# ------------------------------------------------------------ the road
def test_typed_confirmed_and_shown_in_the_visit_as_typed(endo, local_worker):  # noqa: F811
    po, _ = local_worker
    _ask(endo)
    page_id, key = _child_page(endo, po)
    secret = _secret(endo)
    opened = _open(po, "p", page_id, key, secret)
    kinds = opened["reads"]["kinds"]
    assert [x["t"] for x in kinds] == SLOTS
    assert kinds[0]["unit"] == "mg/dL" and (kinds[0]["min"], kinds[0]["max"]) == (20, 600)
    check = _check(po, "p", page_id, key, secret)
    day = (_today(endo) - timedelta(days=2)).isoformat()
    day2 = (_today(endo) - timedelta(days=1)).isoformat()

    assert _send(po, page_id, check, d=day, w=20)[0] == 400       # weight not asked
    assert _send(po, page_id, check, d=day, gf=9)[0] == 400       # a slip, not a reading
    assert _send(po, page_id, check, d=day, sp=95)[0] == 400      # the heart's, not asked here
    assert _send(po, page_id, check, d=day, gf=112, gb=210)[0] == 200
    assert _send(po, page_id, check, d=day2, gf=64)[0] == 200

    from app.models import Measurement, ParentReading
    from app.utils import parents_readings as prd
    with endo["app"].app_context():
        assert prd.pull() == {"new": 2, "dropped": 0}
        rows = ParentReading.query.order_by(ParentReading.measured_on).all()
        assert [r.glucose for r in rows] == ["gf:112,gb:210", "gf:64"]
        assert prd.glucose_of(rows[0]) == [("gf", 112), ("gb", 210)]
        ids = [r.id for r in rows]

    # Waiting: counted on the visit, nothing shown as confirmed yet.
    rec = _record(endo)
    assert 'data-home-waiting="2"' in rec and "data-home-sugar" not in rec

    doc = endo["sign_in"]("doc")
    inbox = doc.get("/growth/parents-readings").get_data(as_text=True)
    assert 'data-kind="bg"' in inbox and 'data-bg-kind="gb"' in inbox and "210" in inbox
    for rid in ids:
        doc.post("/growth/parents-readings", data={"action": "accept", "reading_id": rid})

    rec = _record(endo)
    assert "data-home-sugar" in rec and 'data-home-sugar-kind="gf"' in rec and 'data-home-sugar-kind="gb"' in rec
    assert 'data-home-sugar-kind="gl"' not in rec                   # nothing typed there
    from app.utils import parents_cards as pc
    from app.models import Visit
    with endo["app"].app_context():
        summary = pc.visit_summary(endo["db"].session.get(Visit, endo["ids"]["visit"]))
        gf = next(g for g in summary["sugar"] if g["kind"] == "gf")
        assert (gf["n"], gf["last"][1], gf["low"][1], gf["high"][1]) == (2, 64, 64, 112)
        assert set(gf) == {"kind", "ar", "en", "n", "last", "low", "high"}   # no average, no «in range»
        # Nothing went into the panel.
        assert Measurement.query.filter_by(patient_id=endo["ids"]["child"]).filter(
            Measurement.code.in_(["in_range_pct", "hypo_episodes"])).count() == 0
        assert ParentReading.query.filter_by(status="accepted").count() == 2
    mine = _kinds(endo)
    assert mine == SLOTS


def test_the_heart_and_growth_readings_are_unchanged(endo):
    from app.utils import parents_readings as prd
    with endo["app"].app_context():
        prd.save_config(True, ["w"])
        endo["db"].session.commit()
    assert _kinds(endo) == ["w"]
    _ask(endo)
    assert _kinds(endo) == ["w"] + SLOTS


def test_the_worker_and_the_program_agree_on_the_times():
    from app.utils import parents_readings as prd
    src = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert "const SUGAR_TYPES = ['gf', 'gl', 'gd', 'gb', 'gn']" in src
    assert list(prd.SUGAR) == SLOTS and prd.SUGAR_RANGE == (20, 600)
    assert "gf: [20, 600]" in src and "hm_note_sugar" in src
