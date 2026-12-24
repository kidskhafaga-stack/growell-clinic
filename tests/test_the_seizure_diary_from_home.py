"""The seizure card and diary on the parents' page — PARENTS_ONLINE_PLAN.md أ-١٧.

The owner: «كل الأمراض المزمنة اللي هتبقى معانا ككروت في البرنامج هتبقى
محتاجة برضه متابعة».

Held here:

* nothing after an update; only a doctor of the neurology panel turns the
  card or the diary on — the administrator may turn them off, not on;
* only a child with epilepsy or recurrent febrile seizures, active on the
  problem list, gets the section or the diary;
* the warning signs reach no family before the doctor approves them, and
  the draft is CDC's first-aid page line by line, with its address;
* the Worker takes only the count, the longest and the rescue tick, in
  range; no seizure type, no free text;
* confirmed entries show day by day in the visit's «من البيت» card, as
  written; nothing goes into the panel and nothing is worked out.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_parents_ask_the_clinic import _check, _child_page  # noqa: E402
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: E402,F401
from tests.test_the_family_page_outside import _open  # noqa: E402
from tests.test_the_parents_page_outside import local_worker  # noqa: E402,F401
from tests.test_the_sugar_report_from_home import _secret  # noqa: E402

CARD = "/panels/parents-card/seizures"
KINDS = ["zc", "zm", "zr"]


@pytest.fixture()
def neuro(specialty):  # noqa: F811
    from app.extensions import db
    from app.models import PatientProblem, User

    _family(specialty)
    with specialty["app"].app_context():
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "neurology"
        db.session.add(PatientProblem(patient_id=specialty["ids"]["child"], title="الصرع", status="active"))
        db.session.commit()
    return specialty


def _page(c):
    from app.models import Patient
    from app.utils import parents_pages as pp
    with c["app"].app_context():
        return pp.payload(c["db"].session.get(Patient, c["ids"]["child"]))


def _kinds(c):
    return [k["t"] for k in (_page(c).get("reads") or {}).get("kinds", [])]


def _section(c):
    from app.models import Patient
    from app.utils import parents_cards as pc
    with c["app"].app_context():
        return pc.for_page(c["db"].session.get(Patient, c["ids"]["child"]))


def _on(c, who="doc"):
    return c["sign_in"](who).post(CARD, data={"action": "on"})


def _ask(c, who="doc"):
    return c["sign_in"](who).post(CARD, data={"action": "reads", "reads": "sz"})


def _today(c):
    from app.utils.clock import local_today
    with c["app"].app_context():
        return local_today()


def _send(po, page_id, check, **vals):
    return po._call("POST", f"/api/p/{page_id}/read", {"check": check, "k": "", **vals}, auth=False)


# ------------------------------------------------------------ who
def test_nothing_after_an_update_and_only_the_neurology_doctor_turns_it_on(neuro):
    assert _section(neuro) == [] and _kinds(neuro) == []
    page = neuro["sign_in"]("boss").get(CARD).get_data(as_text=True)
    assert 'data-read-kind="sz"' in page and 'data-card-condition="epilepsy"' in page
    assert 'data-card-condition="febrile"' in page
    assert _on(neuro, "boss").status_code == 403 and _ask(neuro, "boss").status_code == 403
    assert _section(neuro) == [] and _kinds(neuro) == []
    _on(neuro)
    _ask(neuro)
    assert _kinds(neuro) == KINDS
    # The administrator may turn it off.
    neuro["sign_in"]("boss").post(CARD, data={"action": "reads"})
    assert _kinds(neuro) == []


def test_the_door_beside_the_neurology_panel(neuro):
    from app.models import User
    from app.utils import parents_cards as pc
    with neuro["app"].app_context():
        doc = neuro["db"].session.get(User, neuro["ids"]["doctor"])
        assert pc.doors_for(doc).get("neurology") == "seizures"


def test_only_a_child_with_the_condition(neuro):
    from app.models import PatientProblem
    _on(neuro)
    _ask(neuro)
    assert _section(neuro)[0]["title"] == "🧠 متابعة النوبات"
    with neuro["app"].app_context():
        PatientProblem.query.filter_by(patient_id=neuro["ids"]["child"]).update({"status": "resolved"})
        neuro["db"].session.commit()
    assert _section(neuro) == [] and _kinds(neuro) == []


def test_the_section_shows_the_clinics_last_seizure_and_the_signs_only_once_approved(neuro):
    from app.models import Measurement
    from app.utils import parents_cards as pc
    _on(neuro)
    with neuro["app"].app_context():
        neuro["db"].session.add(Measurement(patient_id=neuro["ids"]["child"], code="last_seizure_date",
                                            panel="neurology", value_text="2026-11-30",
                                            recorded_at=datetime.utcnow() - timedelta(days=3)))
        neuro["db"].session.commit()
    sec = _section(neuro)
    assert len(sec) == 1                                                       # no signs yet
    assert ["آخر نوبة متسجلة في العيادة", "\u20662026-11-30\u2069"] in sec[0]["rows"]
    # The draft is CDC's page, every line with its address.
    draft = pc.card("seizures")["draft"]
    assert draft and all(x["url"] == "https://www.cdc.gov/epilepsy/first-aid-for-seizures/index.html" for x in draft)
    assert draft[0]["en"] == "The seizure lasts longer than 5 minutes"
    doc = neuro["sign_in"]("doc")
    form = {"action": "draft", "n": len(draft)}
    for i, x in enumerate(draft):
        form.update({f"ar_{i}": x["ar"], f"en_{i}": x["en"], f"source_{i}": x["source"], f"url_{i}": x["url"]})
    doc.post(CARD, data=form)
    with neuro["app"].app_context():
        rid = pc.draft("seizures").id
    doc.post(CARD, data={"action": "approve", "id": rid, "checked": "1"})
    sec = _section(neuro)
    assert len(sec) == 2
    assert sec[1]["title"] == pc.card("seizures")["warn_title"]
    assert sec[1]["rows"][0] == [draft[0]["ar"]] and len(sec[1]["rows"]) == len(draft)


# ------------------------------------------------------------ the road
def test_recorded_confirmed_and_shown_day_by_day_as_written(neuro, local_worker):  # noqa: F811
    po, _ = local_worker
    _on(neuro)
    _ask(neuro)
    page_id, key = _child_page(neuro, po)
    secret = _secret(neuro)
    opened = _open(po, "p", page_id, key, secret)
    kinds = opened["reads"]["kinds"]
    assert [x["t"] for x in kinds] == KINDS and kinds[2].get("tick") is True
    check = _check(po, "p", page_id, key, secret)
    d1 = (_today(neuro) - timedelta(days=3)).isoformat()
    d2 = (_today(neuro) - timedelta(days=1)).isoformat()

    assert _send(po, page_id, check, d=d1, zc=0)[0] == 400                     # not a count
    assert _send(po, page_id, check, d=d1, zc=2, zr=2)[0] == 400               # the tick is 1
    assert _send(po, page_id, check, d=d1, zm=500)[0] == 400                   # a slip
    assert _send(po, page_id, check, d=d1, gf=100)[0] == 400                   # not asked here
    assert _send(po, page_id, check, d=d1, zc=2, zm=3.5, zr=1)[0] == 200
    assert _send(po, page_id, check, d=d2, zc=1)[0] == 200

    from app.models import Measurement, ParentReading
    from app.utils import parents_readings as prd
    with neuro["app"].app_context():
        assert prd.pull() == {"new": 2, "dropped": 0}
        rows = ParentReading.query.order_by(ParentReading.measured_on).all()
        assert [r.seizures for r in rows] == ["zc:2,zm:3.5,zr:1", "zc:1"]
        ids = [r.id for r in rows]
    assert _page(neuro)["reads"]["mine"][0]["state"] == "new"

    url = f"/visits/{neuro['ids']['visit']}/record"
    doc = neuro["sign_in"]("doc")
    rec = doc.get(url).get_data(as_text=True)
    assert 'data-home-waiting="2"' in rec and "data-home-seizures" not in rec
    inbox = doc.get("/growth/parents-readings").get_data(as_text=True)
    assert 'data-kind="sz"' in inbox and 'data-sz-kind="zr"' in inbox and "3.5" in inbox
    for rid in ids:
        doc.post("/growth/parents-readings", data={"action": "accept", "reading_id": rid})

    rec = doc.get(url).get_data(as_text=True)
    assert f'data-home-seizure-day="{d1}"' in rec and f'data-home-seizure-day="{d2}"' in rec
    assert rec.index(f'data-home-seizure-day="{d2}"') < rec.index(f'data-home-seizure-day="{d1}"')   # newest first
    assert rec.count("data-home-seizure-rescue") == 1
    with neuro["app"].app_context():
        # Nothing went into the panel.
        assert Measurement.query.filter(Measurement.patient_id == neuro["ids"]["child"],
                                        Measurement.code.in_(["last_seizure_date", "seizures_per_month",
                                                              "seizure_duration_min"])).count() == 0


def test_the_worker_and_the_program_agree():
    from app.utils import parents_readings as prd
    src = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert "const SEIZURE_TYPES = ['zc', 'zm', 'zr']" in src
    assert list(prd.SEIZURE) == KINDS
    assert prd.SEIZURE_RANGE == {"zc": (1, 30), "zm": (0.1, 120), "zr": (1, 1)}
    assert "zc: [1, 30], zm: [0.1, 120], zr: [1, 1]" in src and "hm_note_sz" in src
