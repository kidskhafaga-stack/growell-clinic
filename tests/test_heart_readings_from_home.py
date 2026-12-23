"""Home readings for a heart child — PARENTS_ONLINE_PLAN.md أ-١٢.

The owner: «طبيب القلب محتاج التنبيهات دي تبقى مع الاهل ويتواصل معاهم» and
«الأمراض المزمنة … محتاجة برضه متابعة».

Held here:

* nothing new is asked after an update; only the heart doctor turns a
  reading on (the administrator may turn one off, not on);
* the signs come from the heart panel's own ``sym_*`` list, and only a
  child with a defect on the heart panel is asked;
* the saturation is asked only of a child whose doctor wrote a target —
  no other family is asked to own an oximeter;
* the Worker takes only codes on that pattern, and no free text;
* nothing is the child's file until someone confirms: then each ticked sign
  is «نعم» on the heart panel on the day measured, a sign not ticked is not
  written («not asked» is not «no»), and the saturation goes in its own
  ``spo2_home`` field — never the clinic's ``spo2`` its alert reads;
* the person confirming sees the doctor's target beside the reading;
* a clinic that only asks for growth readings is unchanged.
"""
from datetime import datetime, timedelta

from tests.test_parents_ask_the_clinic import _check, _child_page, _secret
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_family_page_outside import _open
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture

URL = "/panels/parents-card/cardiology"


def _today(clinic):
    from app.utils.clock import local_today
    with clinic["app"].app_context():
        return local_today()


def _heart_child(clinic, target=None):
    from app.extensions import db
    from app.models import Measurement, Setting, User
    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        Setting.set("parents_card_on_cardiology", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "cardiology"
        db.session.add(Measurement(patient_id=clinic["ids"]["child"], code="defect_kind", panel="cardiology",
                                   value_text="VSD", recorded_at=datetime.utcnow() - timedelta(days=5)))
        if target is not None:
            db.session.add(Measurement(patient_id=clinic["ids"]["child"], code="spo2_target",
                                       panel="cardiology", value_num=target, unit="%",
                                       recorded_at=datetime.utcnow() - timedelta(days=5)))
        db.session.commit()


def _reads(clinic):
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        return pp.payload(db.session.get(Patient, clinic["ids"]["child"])).get("reads")


def _send(po, page_id, check, **vals):
    return po._call("POST", f"/api/p/{page_id}/read", {"check": check, "k": "", **vals}, auth=False)


def _panel(clinic, code):
    from app.models import Measurement
    with clinic["app"].app_context():
        return [(m.value_text, m.value_num, m.recorded_at.date())
                for m in Measurement.query.filter_by(patient_id=clinic["ids"]["child"], code=code)]


# ---------------------------------------------------------------- the switch
def test_nothing_is_asked_until_the_heart_doctor_asks(clinic):
    _heart_child(clinic, target=85)
    assert _reads(clinic) is None
    boss = clinic["sign_in"]("boss")
    page = boss.get(URL).get_data(as_text=True)
    assert "data-parents-card-reads" in page and 'data-read-kind="sp"' in page
    assert boss.post(URL, data={"action": "reads", "reads": ["sx"]}).status_code == 403
    doc = clinic["sign_in"]("doc")
    doc.post(URL, data={"action": "reads", "reads": ["sx", "sp", "nonsense"]})
    from app.models import ActivityLog
    from app.utils import parents_cards as pc
    with clinic["app"].app_context():
        assert pc.reads_config("cardiology") == ["sx", "sp"]
        assert ActivityLog.query.filter_by(action="parents_card_reads").count() == 1
    body = _reads(clinic)
    kinds = {k["t"]: k for k in body["kinds"]}
    assert set(kinds) == {"sx", "sp"}
    assert [i["c"] for i in kinds["sx"]["items"]][:2] == ["sym_breathless", "sym_feed_sweat"]
    assert (kinds["sp"]["min"], kinds["sp"]["max"]) == (50, 100)
    # The administrator may ask for less.
    boss.post(URL, data={"action": "reads", "reads": ["sx"]})
    with clinic["app"].app_context():
        assert pc.reads_config("cardiology") == ["sx"]


def test_every_sign_is_on_the_heart_panel():
    import json
    import os
    root = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app", "data")
    panels = json.load(open(os.path.join(root, "specialty_panels.json"), encoding="utf-8"))
    panels = panels.get("panels", panels)
    fields = {f["code"]: f for f in panels["cardiology"]["fields"]}
    cards = json.load(open(os.path.join(root, "parents_cards.json"), encoding="utf-8"))
    for s in cards["cardiology"]["home_symptoms"]:
        assert fields[s["code"]]["type"] == "flag" and s["ar"] and s["en"]
    assert fields["spo2_home"]["type"] == "number" and fields["spo2_home"]["unit"] == "%"


def test_the_saturation_only_for_a_child_with_a_target(clinic):
    _heart_child(clinic)
    doc = clinic["sign_in"]("doc")
    doc.post(URL, data={"action": "reads", "reads": ["sx", "sp"]})
    assert [k["t"] for k in _reads(clinic)["kinds"]] == ["sx"]
    from app.extensions import db
    from app.models import Measurement
    with clinic["app"].app_context():
        db.session.add(Measurement(patient_id=clinic["ids"]["child"], code="spo2_target", panel="cardiology",
                                   value_num=80, recorded_at=datetime.utcnow()))
        db.session.commit()
    assert [k["t"] for k in _reads(clinic)["kinds"]] == ["sx", "sp"]


def test_a_child_without_a_defect_is_not_asked(clinic):
    from app.extensions import db
    from app.models import Setting, User
    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        Setting.set("parents_card_on_cardiology", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "cardiology"
        Setting.set("parents_card_reads_cardiology", "sx,sp")
        db.session.commit()
    assert _reads(clinic) is None


# ------------------------------------------------------- the whole road
def test_sent_pulled_and_confirmed_onto_the_heart_panel(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _heart_child(clinic, target=85)
    clinic["sign_in"]("doc").post(URL, data={"action": "reads", "reads": ["sx", "sp"]})
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    opened = _open(po, "p", page_id, key, secret)
    assert [x["t"] for x in opened["reads"]["kinds"]] == ["sx", "sp"]
    check = _check(po, "p", page_id, key, secret)
    day = (_today(clinic) - timedelta(days=1)).isoformat()

    assert _send(po, page_id, check, d=day, w=11)[0] == 400                      # weight not asked
    assert _send(po, page_id, check, d=day, sx=["<script>"])[0] == 400           # not a sign code
    assert _send(po, page_id, check, d=day, sp=30)[0] == 400                     # out of range
    assert _send(po, page_id, check, d=day, sp=88,
                 sx=["sym_breathless", "sym_feed_sweat", "sym_breathless"]) == (200, {"ok": True})
    status, data = po._call("GET", "/api/reads")
    assert status == 200 and len(data["reads"]) == 1
    assert data["reads"][0]["sx"] == ["sym_breathless", "sym_feed_sweat"] and data["reads"][0]["sp"] == 88

    from app.models import ParentReading
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        assert prd.pull() == {"new": 1, "dropped": 0}
        r = ParentReading.query.one()
        assert (r.spo2, r.symptoms, r.weight_kg) == (88, "sym_breathless,sym_feed_sweat", None)
        rid = r.id
    # Nothing on the heart panel yet; the page says it waits.
    assert _panel(clinic, "sym_breathless") == [] and _panel(clinic, "spo2_home") == []
    mine = _reads(clinic)["mine"]
    assert mine[0]["state"] == "new" and mine[0]["v"] == [["sp", 88]]
    assert mine[0]["sx"][0].startswith("نهجان")

    doc = clinic["sign_in"]("doc")
    inbox = doc.get("/growth/parents-readings").get_data(as_text=True)
    assert 'data-kind="sp"' in inbox and "data-spo2-target" in inbox and 'data-kind="sx"' in inbox
    assert "نهجان" in inbox and "data-none-offered" not in inbox
    doc.post("/growth/parents-readings", data={"action": "accept", "reading_id": rid})

    d = _today(clinic) - timedelta(days=1)
    assert _panel(clinic, "sym_breathless") == [("نعم", None, d)]
    assert _panel(clinic, "sym_feed_sweat") == [("نعم", None, d)]
    assert _panel(clinic, "sym_cyanosis") == []                                   # not ticked ≠ «no»
    assert _panel(clinic, "spo2_home") == [(None, 88.0, d)]
    assert _panel(clinic, "spo2") == []                                           # never the clinic's own
    from app.models import GrowthRecord
    with clinic["app"].app_context():
        assert GrowthRecord.query.filter_by(source="home").count() == 0
        assert ParentReading.query.one().status == "accepted"


def test_the_growth_readings_alone_are_unchanged(clinic):
    from app.extensions import db
    from app.utils import parents_readings as prd
    with clinic["app"].app_context():
        prd.save_config(True, ["w"])
        db.session.commit()
    assert [k["t"] for k in _reads(clinic)["kinds"]] == ["w"]


def test_the_worker_knows_the_heart_check():
    import os
    src = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert "const READ_TYPES = ['w', 'h', 'hc', 'sp']" in src
    assert "const SX_RE = /^sym_[a-z_]{2,30}$/" in src and "hm_sx_warn" in src
