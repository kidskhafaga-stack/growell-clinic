"""The quick survey on WhatsApp: one question, three buttons, then one short
question with buttons and a thank-you (``utils/quick_survey``), and the Meta
templates that carry a picture or buttons (``utils/wa_meta_templates``).

Meta is a fake here: nothing leaves the test.
"""
import re
import json
import pytest

PHONE = "01000000001"


@pytest.fixture
def wire(monkeypatch):
    """What the program sent to the Cloud API."""
    from app.utils import whatsapp as wa
    sent = []

    def post(url, payload, headers, timeout=12):
        sent.append((url, payload))
        return 200, json.dumps({"messages": [{"id": f"wamid.{len(sent)}"}]})

    monkeypatch.setattr(wa, "_post_json", post)
    monkeypatch.setattr(wa, "_in_window", lambda cfg, when: True)
    monkeypatch.setattr(wa, "_cap_reached", lambda cfg, when: False)
    return sent


def _setup(clinic, quick="on", approved=True, long="first", review="https://g.page/r/x/review"):
    from app.extensions import db
    from app.models import Family, Parent, Patient, Setting
    from app.utils import wa_templates
    with clinic["app"].app_context():
        for key, value in (("crm_mode", "automatic"), ("wa_provider", "cloud_api"),
                           ("wa_cloud_token", "TOKEN"), ("wa_cloud_phone_id", "555"),
                           ("wa_waba_id", "1234567890"), ("clinic_name_ar", "عيادة تجربة"),
                           ("survey_quick", quick), ("survey_quick_long", long),
                           ("survey_review_url", review), ("survey_mode", "external"),
                           ("survey_external_url", "https://forms.example/long")):
            Setting.set(key, value)
        if approved:
            Setting.set("wa_meta_templates", json.dumps({"feedback_quick": {
                "name": "pp_feedback_quick", "lang": "ar", "status": "APPROVED", "buttons": True,
                "body": "أهلاً 👋 إزاي كانت زيارة {{1}} النهاردة في {{2}}؟", "vars": ["patient", "clinic"]}}))
            Setting.set(wa_templates.SETTING_KEY, "pp_feedback_quick | ar | أهلاً 👋 إزاي كانت زيارة {{1}} النهاردة في {{2}}؟")
            Setting.set(wa_templates.TYPE_KEY, "feedback_quick | pp_feedback_quick | patient, clinic")
        fam = Family(family_name="عائلة")
        db.session.add(fam)
        db.session.flush()
        db.session.add(Parent(family_id=fam.id, full_name="الأم", relation="mother", phone=PHONE))
        child = db.session.get(Patient, clinic["ids"]["child"])
        child.family_id = fam.id
        db.session.commit()


def _survey(clinic):
    """A survey after the visit, sent the clinic's way. Returns (fb id, log)."""
    from app.extensions import db
    from app.models import Feedback, Patient
    from app.utils import feedback
    with clinic["app"].app_context():
        child = db.session.get(Patient, clinic["ids"]["child"])
        fb = Feedback(patient_id=child.id, visit_id=clinic["ids"]["visit"], token=Feedback.new_token())
        db.session.add(fb)
        db.session.flush()
        log = feedback.deliver(fb, child)
        db.session.commit()
        return fb.id, (log.template_type, log.status, log.body)


def _tap(clinic, payload=None, reply=None, text=None):
    """A family's tap as Meta's webhook carries it."""
    from app.extensions import db
    from app.utils import inbound
    if payload:
        m = {"from": "2" + PHONE, "id": f"wamid.in.{payload}", "type": "button",
             "button": {"payload": payload, "text": "x"}}
    elif reply:
        m = {"from": "2" + PHONE, "id": f"wamid.in.{reply}", "type": "interactive",
             "interactive": {"type": "button_reply", "button_reply": {"id": reply, "title": "x"}}}
    else:
        m = {"from": "2" + PHONE, "id": "wamid.in.text", "type": "text", "text": {"body": text}}
    envelope = {"entry": [{"changes": [{"value": {"messages": [m]}}]}]}
    with clinic["app"].app_context():
        [item] = inbound.normalize_meta(envelope)
        out = inbound.handle_inbound(item, "cloud_api")
        db.session.commit()
        return out


def _fb(clinic, fb_id):
    from app.extensions import db
    from app.models import Feedback
    with clinic["app"].app_context():
        fb = db.session.get(Feedback, fb_id)
        return {"status": fb.status, "rating": fb.service_rating, "concerns": fb.concerns,
                "comment": fb.comment, "answers": json.loads(fb.answers or "{}")}


# ------------------------------------------------------------ the question
def test_the_question_leaves_as_the_template_with_three_buttons(clinic, wire):
    _setup(clinic)
    fb_id, (kind, status, _body) = _survey(clinic)
    assert kind == "feedback_quick" and status == "sent"
    [(url, payload)] = wire
    tpl = payload["template"]
    assert payload["type"] == "template" and tpl["name"] == "pp_feedback_quick"
    body = [c for c in tpl["components"] if c["type"] == "body"][0]
    assert [p["text"] for p in body["parameters"]] == ["طفل", "عيادة تجربة"]
    buttons = [c for c in tpl["components"] if c["type"] == "button"]
    assert [b["parameters"][0]["payload"] for b in buttons] == ["rate_5", "rate_4", "rate_2"]
    assert _fb(clinic, fb_id)["answers"]["quick"]["step"] == "asked"


def test_off_or_not_approved_the_survey_goes_as_it_always_did(clinic, wire):
    _setup(clinic, quick="off")
    _fb_id, (kind, _status, body) = _survey(clinic)
    assert kind == "feedback"
    from app.models import Setting
    with clinic["app"].app_context():
        Setting.set("survey_quick", "on")
        Setting.set("wa_meta_templates", "{}")
        from app.extensions import db
        db.session.commit()
    _fb_id, (kind, _status, _body) = _survey(clinic)
    assert kind == "feedback"


# ------------------------------------------------------------- the taps
def test_excellent_then_what_they_liked_then_thanks_with_google_and_the_long_survey(clinic, wire):
    _setup(clinic)
    fb_id, _ = _survey(clinic)
    assert _tap(clinic, payload="rate_5")["captured"] is True
    got = _fb(clinic, fb_id)
    assert got["status"] == "submitted" and got["rating"] == 5
    url, ask2 = wire[-1]
    assert ask2["type"] == "interactive" and "عجبتك" in ask2["interactive"]["body"]["text"]
    assert [b["reply"]["id"] for b in ask2["interactive"]["action"]["buttons"]] == ["fbq_doctor", "fbq_staff", "fbq_place"]
    assert all(len(b["reply"]["title"]) <= 20 for b in ask2["interactive"]["action"]["buttons"])
    assert _tap(clinic, reply="fbq_doctor")["captured"] is True
    thanks = wire[-1][1]["text"]["body"]
    assert "https://g.page/r/x/review" in thanks                 # «ممتاز»: the Google page
    assert "https://forms.example/long" in thanks                # first visit: the long survey
    got = _fb(clinic, fb_id)
    assert got["answers"]["quick"]["q2"] == "fbq_doctor" and got["answers"]["quick"]["long"] is True
    from app.extensions import db
    from app.models import Feedback
    from app.utils.feedback import long_open
    with clinic["app"].app_context():
        assert long_open(db.session.get(Feedback, fb_id)) is True


def test_not_good_is_a_complaint_and_the_comment_after_something_else_is_kept(clinic, wire):
    _setup(clinic, long="never")
    fb_id, _ = _survey(clinic)
    _tap(clinic, payload="rate_2")
    asks = [p for _u, p in wire if p.get("type") == "interactive"]
    assert "نحسّنها" in asks[-1]["interactive"]["body"]["text"]
    from app.models import MessageLog
    from app.utils import complaints
    with clinic["app"].app_context():
        assert MessageLog.query.filter_by(template_type=complaints.TYPE).count() == 1
    _tap(clinic, reply="fbq_other")
    assert "اكتبلنا" in wire[-1][1]["text"]["body"]
    _tap(clinic, text="استنينا ساعة ونص")
    got = _fb(clinic, fb_id)
    assert got["comment"] == "استنينا ساعة ونص" and got["answers"]["quick"]["step"] == "done"
    thanks = wire[-1][1]["text"]["body"]
    assert "هنتواصل" in thanks and "forms.example" not in thanks and "g.page" not in thanks
    with clinic["app"].app_context():
        assert MessageLog.query.filter_by(template_type=complaints.TYPE).count() == 1   # raised once


def test_waiting_is_a_concern_in_the_surveys_own_words(clinic, wire):
    _setup(clinic, long="never")
    fb_id, _ = _survey(clinic)
    _tap(clinic, payload="rate_4")
    _tap(clinic, reply="fbq_wait")
    assert _fb(clinic, fb_id)["concerns"] == "service:waiting"


def test_a_tap_with_no_survey_waiting_is_just_a_message(clinic, wire):
    _setup(clinic)
    assert _tap(clinic, reply="fbq_doctor")["captured"] is False


# ----------------------------------------------------------- the screens
def test_the_builder_switches_it_and_says_what_it_waits_for(clinic, wire):
    _setup(clinic, quick="off", approved=False)
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/survey").get_data(as_text=True)
    assert 'data-quick-survey="off"' in page and 'name="survey_quick"' in page
    boss.post("/messages/survey", data={"survey_mode": "external", "survey_quick": "1",
                                        "survey_quick_long": "all"})
    page = boss.get("/messages/survey").get_data(as_text=True)
    assert 'data-quick-survey="on"' in page and "data-quick-waiting" in page
    from app.models import Setting
    with clinic["app"].app_context():
        assert Setting.get("survey_quick") == "on" and Setting.get("survey_quick_long") == "all"


def test_the_quick_template_goes_to_meta_with_its_buttons(clinic, monkeypatch):
    _setup(clinic, approved=False)
    from app.utils import wa_meta_templates as wmt
    calls = []
    monkeypatch.setattr(wmt, "_graph", lambda m, p, payload=None, query=None:
                        calls.append(payload) or (200, {"id": "77", "status": "PENDING"}))
    boss = clinic["sign_in"]("boss")
    page = boss.get("/messages/occasions").get_data(as_text=True)
    assert 'data-meta-row="feedback_quick:new"' in page and "data-meta-buttons" in page
    boss.post("/messages/connection/meta-templates", data={"kind": "feedback_quick"})
    [payload] = calls
    kinds = [c["type"] for c in payload["components"]]
    assert kinds == ["BODY", "BUTTONS"] and payload["category"] == "UTILITY"
    assert [b["type"] for b in payload["components"][1]["buttons"]] == ["QUICK_REPLY"] * 3
    # Meta refuses a button with an emoji, a newline or a variable in it.
    for b in payload["components"][1]["buttons"]:
        assert re.fullmatch(r"[\w\s]+", b["text"]) and "{{" not in b["text"], b["text"]
    # Once Meta has answered, the screen still draws the row (the entry keeps
    # True/False for its buttons, the row the titles).
    after = boss.get("/messages/occasions")
    assert after.status_code == 200 and 'data-meta-row="feedback_quick:PENDING"' in after.get_data(as_text=True)


def test_a_template_with_a_picture_sends_it_as_the_header(clinic, monkeypatch, tmp_path):
    _setup(clinic, approved=False)
    from app.utils import wa_meta_templates as wmt
    picture = tmp_path / "card.jpeg"
    picture.write_bytes(b"\xff\xd8\xff" + b"0" * 100)
    monkeypatch.setattr(wmt, "image_for", lambda kind: {"path": str(picture), "url": "/x", "source": "own"}
                        if kind == "birthday" else None)
    monkeypatch.setattr(wmt, "_upload_example", lambda path: "HANDLE-1")
    calls = []
    monkeypatch.setattr(wmt, "_graph", lambda m, p, payload=None, query=None:
                        calls.append(payload) or (200, {"id": "78", "status": "PENDING"}))
    from app.extensions import db
    from app.models import MessageTemplate
    with clinic["app"].app_context():
        row = MessageTemplate.query.filter_by(occasion="birthday", is_system=True).first()
        if row is None:
            row = MessageTemplate(name="birthday", occasion="birthday", is_system=True, is_active=True)
            db.session.add(row)
        row.body, row.is_active = "{first_name} كل سنة وانت طيب 🎉", True
        db.session.commit()
        draft = wmt.draft("birthday")
    # Meta's rules kept, and said: it started on a variable.
    assert draft["problem"] is None and draft["body"].startswith("أهلاً، {{1}}") and "prefixed" in draft["fixes"]
    boss = clinic["sign_in"]("boss")
    boss.post("/messages/connection/meta-templates", data={"kind": "birthday"})
    [payload] = calls
    assert payload["components"][0] == {"type": "HEADER", "format": "IMAGE",
                                         "example": {"header_handle": ["HANDLE-1"]}}
    assert payload["category"] == "MARKETING"
    from app.models import Setting
    with clinic["app"].app_context():
        assert json.loads(Setting.get("wa_meta_templates"))["birthday"]["image"] is True


def test_the_queue_message_that_started_on_a_variable_now_fits(clinic):
    _setup(clinic, approved=False)
    from app.extensions import db
    from app.models import MessageTemplate
    from app.utils import wa_meta_templates as wmt
    with clinic["app"].app_context():
        row = MessageTemplate.query.filter_by(occasion="queue_near", is_system=True).first()
        if row is None:
            row = MessageTemplate(name="queue_near", occasion="queue_near", is_system=True, is_active=True)
            db.session.add(row)
        row.body = "{clinic}: دور {patient} قرّب — رقم {queue}، وفاضل قبلكم {ahead}.\nياريت تكونوا في العيادة."
        db.session.commit()
        d = wmt.draft("queue_near")
    assert d["problem"] is None and d["body"].startswith("أهلاً، {{1}}:")
    assert "ahead" in d["vars"] and d["example"][d["vars"].index("ahead")] == "2"
