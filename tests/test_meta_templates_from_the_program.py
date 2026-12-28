"""The automatic messages' templates, sent to Meta from the program
(CONNECTHUB_PLAN §13, «قوالب Meta»).

The program drafts each template from the clinic's own wording, a person
presses «ابعت لـ Meta», and «حدّث الحالة» ties what Meta approved to its type.
Meta is a fake here: nothing leaves the test.
"""
import json

import pytest


@pytest.fixture
def meta(monkeypatch):
    """A fake Graph API: records what was sent, answers like Meta."""
    from app.utils import wa_meta_templates as wmt
    calls, store = [], {"templates": {}}

    def graph(method, path, payload=None, query=None):
        calls.append((method, path, payload, query))
        if method == "POST":
            if payload["name"] in store["templates"]:
                return 400, {"error": {"message": "exists", "error_user_msg": "اسم القالب موجود"}}
            store["templates"][payload["name"]] = "PENDING"
            return 200, {"id": "9" + str(len(calls)), "status": "PENDING", "category": payload["category"]}
        return 200, {"data": [{"name": n, "status": st, "language": "ar"} for n, st in store["templates"].items()]}

    monkeypatch.setattr(wmt, "_graph", graph)
    return {"calls": calls, "store": store}


def _connect(clinic):
    from app.extensions import db
    from app.models import Setting
    with clinic["app"].app_context():
        Setting.set("wa_waba_id", "1234567890")
        Setting.set("wa_provider", "cloud_api")
        Setting.set("wa_cloud_token", "TOKEN-NEVER-SHOWN")
        Setting.set("wa_cloud_phone_id", "555")
        Setting.set("clinic_name_ar", "عيادة تجربة")
        db.session.commit()


def _body(clinic, kind, text):
    from app.extensions import db
    from app.models import MessageTemplate
    with clinic["app"].app_context():
        row = MessageTemplate.query.filter_by(occasion=kind, is_system=True).first()
        if row is None:
            row = MessageTemplate(name=kind, occasion=kind, is_system=True, is_active=True, body=text)
            db.session.add(row)
        row.body, row.is_active = text, True
        db.session.commit()


# --------------------------------------------------------------- drafting
def test_the_draft_is_the_clinics_own_words_numbered(clinic):
    _connect(clinic)
    _body(clinic, "appointment_reminder", "أهلاً، تذكير بموعد {patient} يوم {date} الساعة {time} مع {doctor}. {patient} في انتظاركم")
    from app.utils import wa_meta_templates as wmt
    with clinic["app"].app_context():
        d = wmt.draft("appointment_reminder")
    assert d["body"].startswith("أهلاً، تذكير بموعد {{1}} يوم {{2}} الساعة {{3}} مع {{4}}. {{1}} في انتظاركم")
    assert d["vars"] == ["patient", "date", "time", "doctor"]
    assert d["category"] == "UTILITY" and d["name"] == "pp_appointment_reminder" and d["problem"] is None
    assert len(d["example"]) == 4


def test_meta_s_rules_are_kept_without_changing_the_sentence(clinic):
    _connect(clinic)
    from app.utils import wa_meta_templates as wmt
    _body(clinic, "lab_result", "النتيجة جاهزة: {link}")
    _body(clinic, "birthday", "{first_name} كل سنة وانت طيب")
    with clinic["app"].app_context():
        lab = wmt.draft("lab_result")
        bday = wmt.draft("birthday")
    # Ending on a variable: the clinic's name signs it, as a fixed word.
    assert lab["body"] == "النتيجة جاهزة: {{1}}\n— عيادة تجربة" and lab["problem"] is None
    # Starting on one: «أهلاً،» goes before it in Meta's copy, and the screen says so.
    assert bday["problem"] is None and bday["body"].startswith("أهلاً، {{1}} كل سنة")
    assert bday["fixes"] == ["prefixed"] and bday["category"] == "MARKETING"


# --------------------------------------------------------------- sending
def test_a_press_sends_one_template_and_nothing_goes_on_its_own(clinic, meta):
    _connect(clinic)
    _body(clinic, "appointment_reminder", "أهلاً، موعد {patient} يوم {date}. مستنيينكم")
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/occasions").get_data(as_text=True)
    assert "data-meta-templates" in page and 'data-meta-submit="appointment_reminder"' in page
    assert meta["calls"] == []                                       # opening the screen sends nothing
    boss.post("/messages/connection/meta-templates", data={"kind": "appointment_reminder"})
    [(method, path, payload, _q)] = meta["calls"]
    assert method == "POST" and path == "1234567890/message_templates"
    assert payload["name"] == "pp_appointment_reminder" and payload["language"] == "ar"
    assert payload["components"][0]["text"] == "أهلاً، موعد {{1}} يوم {{2}}. مستنيينكم"
    assert len(payload["components"][0]["example"]["body_text"][0]) == 2
    page = boss.get("/messages/occasions").get_data(as_text=True)
    assert 'data-meta-row="appointment_reminder:PENDING"' in page


def test_approved_templates_are_tied_to_their_type_by_themselves(clinic, meta):
    _connect(clinic)
    _body(clinic, "appointment_reminder", "أهلاً، موعد {patient} يوم {date}. مستنيينكم")
    boss = clinic["sign_in"]("boss")
    boss.post("/messages/connection/meta-templates", data={"kind": "appointment_reminder"})
    meta["store"]["templates"]["pp_appointment_reminder"] = "APPROVED"
    boss.post("/messages/connection/meta-templates", data={"action": "refresh"})
    from app.utils import wa_templates
    with clinic["app"].app_context():
        link = wa_templates.for_type("appointment_reminder")
        assert link and link["name"] == "pp_appointment_reminder" and link["vars"] == ["patient", "date"]
    boss.post("/messages/connection/meta-templates", data={"action": "refresh"})
    from app.models import Setting
    with clinic["app"].app_context():
        assert Setting.get(wa_templates.SETTING_KEY).count("pp_appointment_reminder") == 1   # added once


def test_a_refused_one_goes_again_under_a_new_name(clinic, meta):
    _connect(clinic)
    _body(clinic, "feedback", "أهلاً، قيّمنا: {link} شكراً")
    boss = clinic["sign_in"]("boss")
    boss.post("/messages/connection/meta-templates", data={"kind": "feedback"})
    meta["store"]["templates"]["pp_feedback"] = "REJECTED"
    boss.post("/messages/connection/meta-templates", data={"action": "refresh"})
    boss.post("/messages/connection/meta-templates", data={"kind": "feedback"})
    assert meta["calls"][-1][2]["name"] == "pp_feedback_v2"
    from app.models import Setting
    with clinic["app"].app_context():
        assert json.loads(Setting.get("wa_meta_templates"))["feedback"]["status"] == "PENDING"


def test_without_a_linked_number_nothing_can_be_sent(clinic, meta):
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/occasions").get_data(as_text=True)
    assert 'data-meta-not-ready="no_waba"' in page
    boss.post("/messages/connection/meta-templates", data={"kind": "appointment_reminder"})
    assert meta["calls"] == []


def test_only_the_admin_sends_and_the_channels_page_has_the_door(clinic, meta):
    _connect(clinic)
    desk = clinic["sign_in"]("desk")
    assert desk.post("/messages/connection/meta-templates", data={"kind": "feedback"}).status_code in (302, 403)
    assert meta["calls"] == []
    page = clinic["sign_in"]("boss").get("/messages/channels").get_data(as_text=True)
    assert 'href="/messages/occasions#meta-templates" data-channel-meta-templates' in page
    assert "data-channels-summary" in page and "data-channels-nav" in page
    assert 'id="connect-messenger"' in page and 'class="ch-fold"' in page
