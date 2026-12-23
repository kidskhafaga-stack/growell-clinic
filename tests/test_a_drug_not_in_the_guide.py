"""«دوا مش في الدليل يتضاف من الروشتة» — DOCTOR_EASE_PLAN.md ب-١٤.

The owner: «لو في دواء عايز يكتب وهو دور عليه مش موجود … يضيفه … الجريدينس
بتاعته ايه وتصنيفه ايه … ويدوس يجيب تصنيفه كل بياناته من على النت».

Held here:

* «يمكن قصدك» finds a name a letter off, which the plain search misses;
* «ضيفه للدليل» saves a product «محتاج مراجعة», tied to the reference only
  where the ingredient's name matches exactly, and logged;
* the clinic decides who may add (doctors and the manager by default);
* «هات بياناته» takes the register first; from the web, a field is kept only
  with a page the search really returned, and a provider that cannot search
  brings nothing; no dose is asked for or kept;
* the pharmacist or the manager reviews it; the doors are there.
"""
import json

from app.extensions import db


def _drug(clinic, name, **kw):
    from app.models import Drug
    with clinic["app"].app_context():
        d = Drug(trade_name=name, is_active=True, **kw)
        db.session.add(d)
        db.session.commit()
        return d.id


def _generic(clinic, en, ar):
    from app.models import GenericDrug
    with clinic["app"].app_context():
        g = GenericDrug(name_en=en, name_ar=ar)
        db.session.add(g)
        db.session.commit()
        return g.id


def _user(clinic, username, role):
    from app.models import User
    with clinic["app"].app_context():
        u = User(username=username, full_name=username, role=role, is_active=True)
        u.set_password("secret")
        db.session.add(u)
        db.session.commit()
    return clinic["sign_in"](username)


# ------------------------------------------------------------ near spelling
def test_did_you_mean_finds_a_name_a_letter_off(clinic):
    _drug(clinic, "Augmentin", strength="457 mg/5 ml")
    _drug(clinic, "Panadol")
    doc = clinic["sign_in"]("doc")
    # The plain search does not find it…
    assert all(r.get("latin") != "Augmentin" for r in doc.get("/prescriptions/drugs/search?q=Agmentin").get_json())
    near = doc.get("/prescriptions/drugs/near?q=Agmentin").get_json()
    assert [r["latin"] for r in near] == ["Augmentin"]
    assert doc.get("/prescriptions/drugs/near?q=ab").get_json() == []          # too short to guess


# ------------------------------------------------------------ add
def test_added_from_the_line_marked_for_review_and_linked_only_exactly(clinic):
    gid = _generic(clinic, "amoxicillin", "أموكسيسيلين")
    doc = clinic["sign_in"]("doc")
    r = doc.post("/prescriptions/drugs/quick-add", json={
        "trade_name": "Amoxinew", "generic_name": "Amoxicillin", "form": "suspension",
        "strength": "250 mg/5 ml", "manufacturer": "شركة", "drug_class": "Penicillin",
        "sources": json.dumps({"strength": "https://example.org/amoxinew", "form": "javascript:alert(1)"})})
    data = r.get_json()
    assert r.status_code == 200 and data["ok"] and data["drug"]["generic_id"] == gid
    assert data["drug"]["name"] == "Amoxinew 250 mg/5 ml"
    from app.models import ActivityLog, Drug
    with clinic["app"].app_context():
        d = Drug.query.filter_by(trade_name="Amoxinew").one()
        assert d.needs_review and d.added_by_id == clinic["ids"]["doctor"]
        assert [g.id for g in d.ingredients] == [gid]
        assert json.loads(d.details_source) == {"strength": "https://example.org/amoxinew"}   # a link only
        assert d.dose_per_kg is None and d.default_dose is None                  # never a dose
        assert ActivityLog.query.filter_by(action="drug.quick_add").count() == 1
    # A near name is not a match: no link, so no dose calculator.
    r = doc.post("/prescriptions/drugs/quick-add", json={"trade_name": "Amoxiclone", "generic_name": "amoxicilin"})
    assert r.get_json()["drug"]["generic_id"] == ""
    # The same name and strength again is the same product.
    again = doc.post("/prescriptions/drugs/quick-add", json={"trade_name": "amoxinew", "strength": "250 mg/5 ml"})
    assert again.get_json()["drug"]["id"] == data["drug"]["id"]
    assert doc.post("/prescriptions/drugs/quick-add", json={"trade_name": " "}).status_code == 400


def test_the_clinic_decides_who_may_add(clinic):
    from app.models import Setting
    from app.utils import drug_quickadd as dq
    doc = clinic["sign_in"]("doc")
    boss = clinic["sign_in"]("boss")
    boss.post("/prescriptions/drugs/to-review", data={"action": "who", "who": "admins"})
    with clinic["app"].app_context():
        assert dq.who() == "admins" and Setting.get(dq.KEY) == "admins"
    assert doc.post("/prescriptions/drugs/quick-add", json={"trade_name": "X1"}).status_code == 403
    assert "data-rx-quick-add" not in doc.get(f"/prescriptions/new?patient_id={clinic['ids']['child']}").get_data(as_text=True)
    assert boss.post("/prescriptions/drugs/quick-add", json={"trade_name": "X1"}).status_code == 200
    boss.post("/prescriptions/drugs/to-review", data={"action": "who", "who": "off"})
    assert boss.post("/prescriptions/drugs/quick-add", json={"trade_name": "X2"}).status_code == 403
    # A doctor cannot change it.
    doc.post("/prescriptions/drugs/to-review", data={"action": "who", "who": "doctors"})
    with clinic["app"].app_context():
        assert dq.who() == "off"


# ------------------------------------------------------------ «هات بياناته»
def test_details_come_from_the_register_first(clinic):
    _drug(clinic, "Ketofan", generic_name="ketoprofen", form="syrup", strength="25 mg/5 ml", manufacturer="Amriya")
    doc = clinic["sign_in"]("doc")
    out = doc.post("/prescriptions/drugs/lookup", json={"q": "ketofan"}).get_json()
    assert out["ok"] and out["from"] == "register"
    assert out["fields"]["generic_name"] == "ketoprofen" and out["fields"]["strength"] == "25 mg/5 ml"


def test_from_the_web_only_fields_with_a_page_the_search_opened(clinic, monkeypatch):
    from app.utils import ai
    monkeypatch.setattr(ai, "is_ready", lambda: True)
    seen = {}

    def fake_chat(messages, system=None, config=None, feature=None, web=False):
        seen.update(web=web, system=system, feature=feature)
        reply = {"fields": {"trade_name": "Zyrox", "generic_name": "azithromycin", "form": "suspension",
                            "strength": "200 mg/5 ml", "manufacturer": "Pharco", "drug_class": "Macrolide"},
                 "sources": {"trade_name": "https://www.drugeye.example/zyrox", "generic_name": "https://www.drugeye.example/zyrox",
                             "strength": "https://made-up.example/zyrox", "form": "https://drugeye.example/other",
                             "manufacturer": "https://pharco.example/zyrox"}}
        return {"ok": True, "text": "```json\n" + json.dumps(reply) + "\n```", "web": True,
                "sources": ["https://www.drugeye.example/zyrox", "https://pharco.example/zyrox"]}
    monkeypatch.setattr(ai, "chat", fake_chat)
    doc = clinic["sign_in"]("doc")
    out = doc.post("/prescriptions/drugs/lookup", json={"q": "Zyrox"}).get_json()
    assert seen["web"] is True and seen["feature"] == "rx_lookup"
    assert "Never give a dose" in seen["system"]
    assert out["ok"] and out["from"] == "web"
    # The made-up page is dropped, the class had no page at all; a page on a
    # site the search opened stands.
    assert set(out["fields"]) == {"trade_name", "generic_name", "form", "manufacturer"}
    assert out["sources"]["manufacturer"] == "https://pharco.example/zyrox"
    assert "strength" not in out["fields"] and "drug_class" not in out["fields"]


def test_a_provider_that_cannot_search_brings_nothing(clinic, monkeypatch):
    from app.utils import ai
    monkeypatch.setattr(ai, "is_ready", lambda: True)
    monkeypatch.setattr(ai, "chat", lambda *a, **k: {"ok": True, "text": '{"fields": {"generic_name": "x"}}'})
    doc = clinic["sign_in"]("doc")
    r = doc.post("/prescriptions/drugs/lookup", json={"q": "Nowhere"})
    assert r.status_code == 400 and r.get_json()["error"] == "no_web"
    monkeypatch.setattr(ai, "is_ready", lambda: False)
    assert doc.post("/prescriptions/drugs/lookup", json={"q": "Nowhere"}).get_json()["error"] == "ai_not_ready"


def test_claude_is_asked_to_search_and_its_pages_are_kept(monkeypatch):
    from app.utils import ai

    class Resp:
        ok = True
        def json(self):
            return {"content": [
                {"type": "server_tool_use", "name": "web_search"},
                {"type": "web_search_tool_result", "content": [{"type": "web_search_result", "url": "https://a.example/1"}]},
                {"type": "text", "text": "{}", "citations": [{"url": "https://b.example/2"}]}],
                "usage": {"input_tokens": 5, "output_tokens": 3}}
    sent = {}

    class Req:
        @staticmethod
        def post(url, headers=None, json=None, timeout=None):
            sent.update(json)
            return Resp()
    out = ai._chat_anthropic(Req, {"model": "m", "base_url": "u", "api_key": "k"},
                             [{"role": "user", "content": "q"}], None, web=True)
    assert sent["tools"][0]["type"].startswith("web_search")
    assert out["web"] and out["sources"] == ["https://a.example/1", "https://b.example/2"]
    out = ai._chat_anthropic(Req, {"model": "m", "base_url": "u", "api_key": "k"},
                             [{"role": "user", "content": "q"}], None)
    assert "web" not in out


# ------------------------------------------------------------ review and doors
def test_the_pharmacist_or_the_manager_reviews_it(clinic):
    doc = clinic["sign_in"]("doc")
    did = doc.post("/prescriptions/drugs/quick-add", json={"trade_name": "Newdrug"}).get_json()["drug"]["id"]
    assert doc.get("/prescriptions/drugs/to-review").status_code == 403
    boss = clinic["sign_in"]("boss")
    page = boss.get("/prescriptions/drugs").get_data(as_text=True)
    assert "data-to-qa-review" in page and "data-qa-waiting" in page
    page = boss.get("/prescriptions/drugs/to-review").get_data(as_text=True)
    assert f'data-qa-drug="{did}"' in page and "data-qa-unlinked" in page and "data-qa-who" in page
    pharm = _user(clinic, "pharm", "pharmacy")
    page = pharm.get("/prescriptions/drugs/to-review").get_data(as_text=True)
    assert f'data-qa-drug="{did}"' in page and "data-qa-who" not in page
    pharm.post("/prescriptions/drugs/to-review", data={"action": "reviewed", "drug_id": did})
    from app.models import ActivityLog, Drug
    with clinic["app"].app_context():
        d = db.session.get(Drug, did)
        assert not d.needs_review and d.reviewed_at is not None
        assert ActivityLog.query.filter_by(action="drug.reviewed").count() == 1
    assert "data-no-qa-review" in boss.get("/prescriptions/drugs/to-review").get_data(as_text=True)


def test_the_box_is_under_the_drug_field_in_the_prescription_and_the_visit(clinic):
    doc = clinic["sign_in"]("doc")
    page = doc.get(f"/prescriptions/new?patient_id={clinic['ids']['child']}").get_data(as_text=True)
    assert "data-rx-quick-add" in page and "window.gcQA" in page and "/prescriptions/drugs/lookup" in page
    page = doc.get(f"/visits/{clinic['ids']['visit']}/record").get_data(as_text=True)
    assert "data-rx-quick-add" in page and "window.gcQA" in page
