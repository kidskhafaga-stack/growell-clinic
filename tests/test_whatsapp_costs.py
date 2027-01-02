"""«تكلفة واتساب» (CONNECTHUB_PLAN §14): what the messages through Meta cost,
in dollars turned into pounds with the bank's fee, the monthly budget that
warns in the bell, and the hold on occasion messages once it is spent.

Meta is a fake here: nothing leaves the test.
"""
import json
from datetime import datetime, timedelta

import pytest

PHONE = "201000000001"


@pytest.fixture
def wire(monkeypatch):
    from app.utils import whatsapp as wa
    sent = []

    def post(url, payload, headers, timeout=12):
        sent.append(payload)
        return 200, json.dumps({"messages": [{"id": f"wamid.{len(sent)}"}]})

    monkeypatch.setattr(wa, "_post_json", post)
    monkeypatch.setattr(wa, "_in_window", lambda cfg, when: True)
    monkeypatch.setattr(wa, "_cap_reached", lambda cfg, when: False)
    return sent


def _cloud(clinic):
    from app.models import Setting
    from app.utils import wa_templates
    with clinic["app"].app_context():
        for key, value in (("crm_mode", "automatic"), ("wa_provider", "cloud_api"),
                           ("wa_cloud_token", "TOKEN"), ("wa_cloud_phone_id", "555"),
                           ("wa_waba_id", "1234567890")):
            Setting.set(key, value)
        Setting.set(wa_templates.SETTING_KEY, "pp_birthday | ar | أهلاً، عيد ميلاد سعيد يا {{1}}\n"
                                              "pp_appointment_reminder | ar | أهلاً، تذكير بميعاد {{1}}")
        Setting.set(wa_templates.TYPE_KEY, "birthday | pp_birthday | first_name\n"
                                           "appointment_reminder | pp_appointment_reminder | patient")
        from app.extensions import db
        db.session.commit()


def _prices(clinic, **extra):
    boss = clinic["sign_in"]("boss")
    form = {"marketing": "0.05", "utility": "0.01", "rate": "50", "fee": "15"}
    form.update(extra)
    return boss, boss.post("/messages/costs", data=form)


def _log(clinic, kind, billing, n=1, status="sent", when=None):
    from app.extensions import db
    from app.models import MessageLog
    with clinic["app"].app_context():
        for _ in range(n):
            db.session.add(MessageLog(to_phone=PHONE, body="x", provider="cloud_api", status=status,
                                      template_type=kind, billing=billing,
                                      sent_at=when or datetime.utcnow()))
        db.session.commit()


def test_dollars_become_pounds_with_the_bank_fee(clinic):
    _prices(clinic)
    _log(clinic, "birthday", "marketing", n=10)          # 10 × 0.05 = 0.50 $
    _log(clinic, "appointment_reminder", "utility", n=20)  # 20 × 0.01 = 0.20 $
    _log(clinic, "appointment_reminder", "utility_free", n=5)
    _log(clinic, "feedback_reply", "service", n=7)
    _log(clinic, "birthday", "marketing", n=3, status="failed")   # never billed
    from app.utils import wa_costs
    with clinic["app"].app_context():
        r = wa_costs.report()
    # 0.70 $ × 50 × 1.15
    assert r["total"]["usd"] == pytest.approx(0.70)
    assert r["total"]["egp"] == pytest.approx(40.25)
    assert (r["total"]["charged"], r["total"]["free"], r["total"]["count"]) == (30, 12, 42)
    first = r["rows"][0]
    assert first["kind"] == "birthday" and first["marketing"] and first["share"] == 71
    assert r["heavy"] == "birthday"


def test_last_month_is_not_this_month(clinic):
    _prices(clinic)
    _log(clinic, "birthday", "marketing", n=4, when=datetime.utcnow().replace(day=1) - timedelta(days=3))
    from app.utils import wa_costs
    with clinic["app"].app_context():
        assert wa_costs.report()["total"]["count"] == 0
        last = (datetime.utcnow().replace(day=1) - timedelta(days=3))
        assert wa_costs.report(last)["total"]["charged"] == 4


def test_without_prices_it_counts_and_asks(clinic):
    _log(clinic, "birthday", "marketing", n=2)
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/costs").get_data(as_text=True)
    assert "data-cost-unpriced" in page and 'data-cost-row="birthday"' in page
    assert "data-cost-form" in page


def test_a_template_is_stamped_as_it_leaves(clinic, wire):
    _cloud(clinic)
    from app.extensions import db
    from app.models import MessageLog
    from app.utils import whatsapp as wa
    with clinic["app"].app_context():
        a = wa.send(wa.render("أهلاً، عيد ميلاد سعيد يا {first_name}", {"first_name": "سارة"}), PHONE,
                    template_type="birthday")
        db.session.commit()
        b_id = a.id
        # the family wrote this morning: a utility template is free now…
        db.session.add(MessageLog(direction="in", to_phone=PHONE, body="شكراً", provider="cloud_api",
                                  status="received"))
        db.session.commit()
        r = wa.send(wa.render("أهلاً، تذكير بميعاد {patient}", {"patient": "سارة"}), PHONE,
                    template_type="appointment_reminder")
        # …and a birthday is billed even then.
        m = wa.send(wa.render("أهلاً، عيد ميلاد سعيد يا {first_name}", {"first_name": "سارة"}), PHONE,
                    template_type="birthday")
        db.session.commit()
        assert db.session.get(MessageLog, b_id).billing == "marketing"
        assert (r.billing, m.billing) == ("utility_free", "marketing")


def test_the_budget_warns_in_the_bell_of_the_admin_and_the_doctor(clinic):
    _prices(clinic, budget="40")
    _log(clinic, "birthday", "marketing", n=12)      # 0.60 $ → 34.5 EGP = 86%
    from app.utils import notifications
    with clinic["app"].app_context():
        notifications.invalidate()
    for who, sees in (("boss", True), ("doc", True), ("desk", False)):
        page = clinic["sign_in"](who).get("/", follow_redirects=True).get_data(as_text=True)
        assert ("86٪" in page or "86%" in page) is sees, who
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/costs").get_data(as_text=True)
    assert 'data-cost-budget="near"' in page


def test_the_admin_alone_when_the_clinic_says_so(clinic):
    _prices(clinic, budget="10", notify="admin")
    _log(clinic, "birthday", "marketing", n=12)
    from app.utils import notifications
    with clinic["app"].app_context():
        notifications.invalidate()
        items = notifications._compute()
    alerts = [i for i in items if i["key"].startswith("wa_budget")]
    assert [(i["key"], i["endpoint"]) for i in alerts] == [("wa_budget_over", "messages.costs")]
    doc = clinic["sign_in"]("doc").get("/", follow_redirects=True).get_data(as_text=True)
    assert "عدّت ميزانية" not in doc and "passed the month" not in doc


def test_a_spent_budget_holds_birthdays_but_not_reminders(clinic, wire):
    _cloud(clinic)
    _prices(clinic, budget="1", pause="on")
    _log(clinic, "birthday", "marketing", n=2)
    from app.extensions import db
    from app.utils import whatsapp as wa
    with clinic["app"].app_context():
        cfg = wa.get_config()
        assert wa.resolve_provider(cfg, "birthday") == "web"
        assert wa.resolve_provider(cfg, "appointment_reminder") == "cloud_api"
    _prices(clinic, budget="1")      # the hold switched off again
    with clinic["app"].app_context():
        assert wa.resolve_provider(wa.get_config(), "birthday") == "cloud_api"
        db.session.rollback()


def test_only_the_admin_sets_prices(clinic):
    doc = clinic["sign_in"]("doc")
    assert doc.post("/messages/costs", data={"rate": "1"}).status_code in (302, 403)
    from app.models import Setting
    with clinic["app"].app_context():
        assert "\"rate\": \"1.0\"" not in (Setting.get("wa_cost", "") or "")


def test_meta_s_own_figure(clinic, monkeypatch):
    _cloud(clinic)
    _prices(clinic)
    from app.utils import wa_costs

    class Answer:
        def __init__(self, body):
            self.body = body

        def read(self):
            return json.dumps(self.body).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    seen = []

    def urlopen(req, timeout=20):
        seen.append(req.full_url)
        return Answer({"currency": "USD", "pricing_analytics": {"data": [{"data_points": [
            {"cost": 0.3, "volume": 6}, {"cost": 0.2, "volume": 4}]}]}})

    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with clinic["app"].app_context():
        bill = wa_costs.meta_bill()
    assert bill == {"usd": 0.5, "count": 10, "currency": "USD"}
    assert "pricing_analytics" in seen[0] and "1234567890" in seen[0]
    boss = clinic["sign_in"]("boss")
    page = boss.post("/messages/costs", data={"action": "meta"}, follow_redirects=True).get_data(as_text=True)
    assert "$0.50" in page and "28.75" in page      # 0.5 × 50 × 1.15


def test_the_screen_has_a_door_and_a_line_in_the_guide(clinic):
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/occasions").get_data(as_text=True)
    assert "data-door-costs" in page and "/messages/costs" in page
    from app.utils import handbook
    text = json.dumps(handbook.__dict__.get("SECTIONS", None) or "", ensure_ascii=False) \
        if hasattr(handbook, "SECTIONS") else open(handbook.__file__, encoding="utf-8").read()
    assert "تكلفة واتساب" in text and "WhatsApp costs" in text


def test_the_doctor_is_told_but_the_screen_stays_the_admin_s(clinic):
    _prices(clinic, budget="40")
    _log(clinic, "birthday", "marketing", n=12)
    from app.utils import notifications
    with clinic["app"].app_context():
        notifications.invalidate()
        items = notifications._compute()
    doctors = [i for i in items if i["key"] == "wa_budget_near" and i.get("roles") == ["doctor"]]
    assert doctors and doctors[0]["endpoint"] == "main.dashboard"
    doc = clinic["sign_in"]("doc")
    assert doc.get("/messages/costs").status_code in (302, 403)
    assert clinic["sign_in"]("desk").get("/messages/costs").status_code in (302, 403)
    boss = clinic["sign_in"]("boss").get("/", follow_redirects=True).get_data(as_text=True)
    assert boss.count("86") >= 1
