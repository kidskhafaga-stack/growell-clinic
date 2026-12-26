"""«💡 تطعيمات مناسبة للسن» و«اسأل العيادة» — PARENTS_ONLINE_PLAN.md أ-٩.

The owner: «يشوف موقف الطفل ويعرض عليه التطعيمات المناسبة لسنه، ويبقى فيه
زرار اسأل العيادة عن التطعيم».

Held here:

* off until the clinic turns it on, free (a person answers it);
* the page shows the program's own suggestions only (the same list the doctor
  sees), with what each protects from and the clinic's brands — never a score
  or a brother's name — and not a vaccine the child already started;
* «اسأل العيادة» reaches the Worker as the vaccine's number and nothing else;
  pulled, it becomes a customer-service lead with the vaccine and the child,
  and the lead has a WhatsApp reply with a ready message;
* nothing goes to the family on its own: the page says «اتبعت», then
  «اتردّ عليكم» once a person moved the lead, or «اتحجز» once it was booked.
"""
from datetime import timedelta

from tests.test_parents_ask_the_clinic import MOTHER, _check, _child_page, _offer  # noqa: F401
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture


def _rota(clinic):
    """A child two months old, and an optional vaccine whose first dose is due
    now. Returns (vaccine_id, the opening secret)."""
    from app.extensions import db
    from app.models import Patient, Setting, Vaccine, VaccineBrand, VaccineBrandDose
    from app.utils import parents_crypto as pc
    from app.utils.clock import local_today

    with clinic["app"].app_context():
        Setting.set("mod_enabled:messages", "1")
        rota = Vaccine(code="ROTA", name_ar="الروتا", name_en="Rotavirus", is_mandatory=False,
                       diseases_covered="نزلات البرد المعوية بفيروس الروتا")
        db.session.add(rota)
        db.session.flush()
        brand = VaccineBrand(vaccine_id=rota.id, name="روتاريكس", name_en="Rotarix", price=700)
        db.session.add(brand)
        db.session.flush()
        db.session.add(VaccineBrandDose(brand_id=brand.id, dose_number=1, age_months=2))
        kid = db.session.get(Patient, clinic["ids"]["child"])
        kid.date_of_birth = local_today() - timedelta(days=60)
        dob = kid.date_of_birth.isoformat()
        db.session.commit()
        return rota.id, pc.secret_for(dob, MOTHER)


def _payload(clinic):
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        return pp.payload(db.session.get(Patient, clinic["ids"]["child"]))


def _ask(po, page_id, check, **extra):
    return po._call("POST", f"/api/p/{page_id}/req", {"check": check, "t": "vax", "k": "", **extra}, auth=False)


def test_off_until_turned_on_and_only_the_programs_suggestions(clinic):
    _family(clinic)
    vid, _ = _rota(clinic)
    assert "vx" not in _payload(clinic)
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert 'data-req-kind="vax"' in page and "data-req-vax-hint" in page
    assert 'name="req_vax_pay"' not in page           # a question is not sold
    boss.post("/settings/parents-online", data={"action": "requests", "req_vax_on": "1",
                                                "req_vax_pay": "paid", "req_vax_service": "1"})
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert pr.config("vax") == {"on": True, "pay": "free", "service_id": None, "when": "later"}
    body = _payload(clinic)
    assert [x["v"] for x in body["vx"]] == [vid]       # not the PCV the child already started
    (x,) = body["vx"]
    assert x["n"] == "الروتا" and x["n_en"] == "Rotavirus"
    assert x["line"] == "بيحمي من: نزلات البرد المعوية بفيروس الروتا"
    assert x["brands"] == ["روتاريكس"] and x["brands_en"] == ["Rotarix"]
    assert set(x) == {"v", "n", "n_en", "line", "line_en", "brands", "brands_en"}   # no score, no sibling


def test_the_question_becomes_a_lead_with_a_ready_reply(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    vid, secret = _rota(clinic)
    _offer(clinic, vax={})
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, secret)
    assert _ask(po, page_id, check)[0] == 400                    # a question names its vaccine
    assert _ask(po, page_id, check, v="x1")[0] == 400
    assert _ask(po, page_id, check, v=vid) == (200, {"ok": True})
    assert _ask(po, page_id, check, v=vid) == (200, {"ok": True, "dup": 1})
    status, data = po._call("GET", "/api/reqs")
    (raw,) = data["reqs"]
    assert set(raw) == {"key", "kind", "id", "t", "k", "at", "v"} and raw["v"] == vid   # the number only

    from app.models import ParentRequest
    from app.models.crm import Lead
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert pr.pull() == {"new": 1, "dropped": 0}
        req = ParentRequest.query.one()
        lead = Lead.query.one()
        assert (req.kind, req.vaccine_id, req.lead_id) == ("vax", vid, lead.id)
        assert lead.campaign == pr.VAX_TAG and lead.channel == "parents_page" and lead.stage == "new"
        assert "الروتا" in lead.interest and lead.contact.patient_id == clinic["ids"]["child"]
        assert pr.waiting_count() == 0                           # not a paper
        lead_id = lead.id
    (r,) = _payload(clinic)["reqs"]
    assert (r["t"], r["state"], r["v"]) == ("vax", "new", vid) and r["label"] == "سؤال عن تطعيم: الروتا"

    desk = clinic["sign_in"]("desk")
    page = desk.get(f"/messages/leads/{lead_id}").get_data(as_text=True)
    assert "data-vax-reply" in page and "wa.me/" in page
    assert "%D8%A7%D9%84%D8%B1%D9%88%D8%AA%D8%A7" in page     # «الروتا» in the ready message
    papers = desk.get("/patients/parents-requests?show=all").get_data(as_text=True)
    assert f'data-req="{req.id}"' not in papers

    # A person answered → «اتردّ عليكم»; booked → «اتحجز».
    from app.extensions import db
    with clinic["app"].app_context():
        db.session.get(Lead, lead_id).stage = "contacted"
        db.session.commit()
    assert _payload(clinic)["reqs"][0]["state"] == "answered"
    with clinic["app"].app_context():
        db.session.get(Lead, lead_id).stage = "converted"
        db.session.commit()
    assert _payload(clinic)["reqs"][0]["state"] == "booked"


def test_a_vaccine_not_on_file_is_dropped_and_no_lead_without_messages(clinic, local_worker, monkeypatch):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    vid, secret = _rota(clinic)
    _offer(clinic, vax={})
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, secret)
    assert _ask(po, page_id, check, v=999999)[0] == 200
    from app.models import ParentRequest
    from app.models.crm import Lead
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        assert pr.pull() == {"new": 0, "dropped": 1}
    # A clinic that does not run the messages module: the request is kept,
    # and no lead is written for a screen it does not have.
    from app.utils import facility
    real = facility.module_enabled
    monkeypatch.setattr(facility, "module_enabled", lambda m: m != "messages" and real(m))
    assert _ask(po, page_id, check, v=vid)[0] == 200
    with clinic["app"].app_context():
        assert pr.pull() == {"new": 1, "dropped": 0}
        assert ParentRequest.query.one().lead_id is None and Lead.query.count() == 0


def test_the_follow_up_screen_counts_asked_booked_and_vaccinated(clinic):
    """أ-٩ الجزء التاني: «اتسأل ← اتردّ ← اتحجز ← اتطعّم» على شاشة المتابعة.
    «اتطعّم» is a dose of the same vaccine, given here, within 30 days of the
    question — a dose given elsewhere, or of another vaccine, is not."""
    from datetime import datetime

    from app.extensions import db
    from app.models import Patient, PatientVaccine, ParentRequest, Vaccine, VaccineBrand
    from app.utils import parents_requests as pr
    from app.utils import parents_stats as ps
    from app.utils.clock import local_today

    _family(clinic)
    vid, _ = _rota(clinic)
    kid_id = clinic["ids"]["child"]
    now = datetime.utcnow()
    with clinic["app"].app_context():
        kid = db.session.get(Patient, kid_id)
        rota = db.session.get(Vaccine, vid)
        brand = VaccineBrand.query.filter_by(vaccine_id=vid).first()
        lead = pr._vax_lead(kid, rota)
        db.session.add_all([
            ParentRequest(patient_id=kid_id, kind="vax", status="new", asked_at=now, vaccine_id=vid,
                          lead_id=lead.id),
            # without the messages screen there is no lead: still asked, still waiting
            ParentRequest(patient_id=kid_id, kind="vax", status="new", asked_at=now, vaccine_id=vid),
            ParentRequest(patient_id=kid_id, kind="cert", status="done", asked_at=now, done_at=now)])
        db.session.commit()
        today = local_today()

        def vax():
            return {a["key"]: a for a in ps.report(today, today)["actions"]}["vax"]

        assert vax()["came"] == {"answered": 0, "booked": 0, "vaccinated": 0, "waiting": 2}
        lead.stage = "contacted"
        db.session.commit()
        assert vax()["came"] == {"answered": 1, "booked": 0, "vaccinated": 0, "waiting": 1}
        lead.stage = "converted"
        db.session.add(PatientVaccine(patient_id=kid_id, vaccine_id=vid, brand_id=brand.id, dose_number=1,
                                      given_date=today))
        db.session.commit()
        got = {a["key"]: a for a in ps.report(today, today)["actions"]}
        child = ps.for_child(kid)
    assert got["vax"]["did"] == 2
    # both questions were for the vaccine the child then had here
    assert got["vax"]["came"] == {"answered": 1, "booked": 1, "vaccinated": 2, "waiting": 1}
    assert [(v.id, k) for v, k in got["vax"]["top"]] == [(vid, 2)]
    assert got["requests"]["did"] == 1                 # the questions are not counted twice
    assert child["did"]["vax"] == 2 and child["did"]["requests"] == 1

    with clinic["app"].app_context():                  # given elsewhere: not «اتطعّم»
        PatientVaccine.query.filter_by(patient_id=kid_id, vaccine_id=vid).update({"given_outside": True})
        db.session.commit()
        assert {a["key"]: a for a in ps.report(today, today)["actions"]}["vax"]["came"]["vaccinated"] == 0

    page = clinic["sign_in"]("boss").get("/reports/parents-online").get_data(as_text=True)
    assert 'data-ps-action="vax"' in page and "data-ps-vax-top" in page
    assert "اتحجز" in page and "الروتا" in page


def test_the_flu_season_rides_the_same_button_while_the_season_message_is_on(clinic):
    """أ-٩: «ونفس الزرار لموسم الأنفلونزا لو العيادة مفعّلة دعوة الموسم».
    A child who had the seasonal vaccine here last winter gets it at the top
    of «💡 تطعيمات مناسبة» with a seasonal line and the same «اسأل العيادة»
    — only while the clinic keeps the seasonal-vaccine message switched on."""
    from datetime import date

    from app.extensions import db
    from app.models import MessageTemplate, Patient, PatientVaccine, Vaccine, VaccineBrand, VaccineBrandDose
    from app.utils import parents_requests as pr
    from app.utils.clock import local_today
    from app.utils.whatsapp import seed_system_templates

    _family(clinic)
    _rota(clinic)
    kid_id = clinic["ids"]["child"]
    with clinic["app"].app_context():
        pr.save_config("vax", True, "free", None, "later")
        flu = Vaccine(code="FLUX", name_ar="الإنفلونزا الموسمية", name_en="Seasonal influenza",
                      is_mandatory=False, is_seasonal=True)
        db.session.add(flu)
        db.session.flush()
        brand = VaccineBrand(vaccine_id=flu.id, name="فاكسيجريب", name_en="Vaxigrip", price=500)
        db.session.add(brand)
        db.session.flush()
        db.session.add(VaccineBrandDose(brand_id=brand.id, dose_number=1, age_months=6))
        kid = db.session.get(Patient, kid_id)
        kid.date_of_birth = date(local_today().year - 4, 1, 15)
        db.session.add(PatientVaccine(patient_id=kid_id, vaccine_id=flu.id, brand_id=brand.id, dose_number=1,
                                      given_date=local_today() - timedelta(days=400)))
        seed_system_templates()
        db.session.commit()
        flu_id = flu.id
        assert pr.season_on()
        assert [v.id for v in pr.season_due(kid)] == [flu_id]
    body = _payload(clinic)
    first = body["vx"][0]
    assert first["v"] == flu_id and first["n"] == "الإنفلونزا الموسمية"
    assert first["line"].startswith("🍂 تذكير موسمي") and f"\u2066{local_today().year}\u2069" in first["line"]
    assert first["brands"] == ["فاكسيجريب"]
    assert flu_id not in [x["v"] for x in body["vx"][1:]]       # once, not twice

    with clinic["app"].app_context():                            # «دعوة الموسم» off
        MessageTemplate.query.filter_by(is_system=True, occasion="vaccine_seasonal").update({"is_active": False})
        db.session.commit()
        assert not pr.season_on()
    assert all(not x["line"].startswith("🍂") for x in _payload(clinic).get("vx", []))
