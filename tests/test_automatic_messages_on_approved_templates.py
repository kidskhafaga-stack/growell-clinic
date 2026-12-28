"""Automatic WhatsApp messages leave as the clinic's approved templates
(CONNECTHUB_PLAN.md §13).

On the Cloud API Meta refuses free text to a family that has not written to
the clinic in the last 24 hours — which is nearly everybody a reminder, a
survey or a birthday greeting goes to. So each automatic type the clinic got
a template approved for is tied to it, and leaves as it, with the values the
message was made of.
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

APPROVED = "clinic_appt_reminder | ar | تذكير من {{1}}: عند {{2}} موعد يوم {{3}} الساعة {{4}} مع {{5}}."
LINK = "appointment_reminder | clinic_appt_reminder | clinic, patient, date, time, doctor"


@pytest.fixture()
def cloud(clinic, monkeypatch):
    sent = []

    def post(url, payload, headers, timeout=12):
        sent.append(payload)
        return 200, '{"messages":[{"id":"wamid.X%d"}]}' % len(sent)

    with clinic["app"].app_context():
        from app.models import Setting
        from app.utils import whatsapp as wa
        Setting.set("crm_mode", "automatic")
        Setting.set("wa_provider", "cloud_api")
        Setting.set("wa_cloud_token", "tok")
        Setting.set("wa_cloud_phone_id", "1")
        Setting.set("wa_send_from", "0")
        Setting.set("wa_send_to", "24")
        Setting.set("wa_approved_templates", APPROVED)
        Setting.set("wa_type_templates", LINK)
        clinic["db"].session.commit()
        monkeypatch.setattr(wa, "_post_json", post)
    clinic["sent"] = sent
    return clinic


def _reminder():
    from app.utils import whatsapp as wa
    body = wa.render(wa.template_body("appointment_reminder"),
                     {"clinic": "GROWELL", "patient": "سلمى أحمد", "date": "٣ يناير",
                      "time": "٥:٠٠ م", "doctor": "د. أحمد"})
    return wa.send(body, "201000000009", template_type="appointment_reminder", ignore_window=True)


def test_a_reminder_leaves_as_its_approved_template(cloud):
    with cloud["app"].app_context():
        log = _reminder()
        cloud["db"].session.commit()
        assert log.status == "sent"
        assert log.body.startswith("تذكير من GROWELL: عند سلمى أحمد موعد يوم ٣ يناير")
    msg = cloud["sent"][-1]
    assert msg["type"] == "template"
    assert msg["template"]["name"] == "clinic_appt_reminder"
    assert msg["template"]["language"]["code"] == "ar"
    assert [p["text"] for p in msg["template"]["components"][0]["parameters"]] == [
        "GROWELL", "سلمى أحمد", "٣ يناير", "٥:٠٠ م", "د. أحمد"]


def test_a_scheduled_one_keeps_its_values_until_it_goes(cloud):
    from datetime import datetime, timedelta
    with cloud["app"].app_context():
        from app.utils import whatsapp as wa
        body = wa.render(wa.template_body("appointment_reminder"),
                         {"clinic": "GROWELL", "patient": "يوسف", "date": "الأحد",
                          "time": "٤ م", "doctor": "د. أحمد"})
        log = wa.send(body, "201000000009", template_type="appointment_reminder",
                      scheduled_at=datetime.utcnow() + timedelta(minutes=5))
        cloud["db"].session.commit()
        assert log.status == "scheduled" and json.loads(log.template_params)["patient"] == "يوسف"
        wa._RENDERED.clear()                       # a restart in between
        log.scheduled_at = datetime.utcnow() - timedelta(minutes=1)
        cloud["db"].session.commit()
        wa.dispatch_due()
    assert cloud["sent"][-1]["type"] == "template"


def test_a_type_not_tied_leaves_as_before(cloud):
    with cloud["app"].app_context():
        from app.models import Setting
        Setting.set("wa_type_templates", "")
        cloud["db"].session.commit()
        _reminder()
    assert cloud["sent"][-1]["type"] == "text"


def test_a_message_somebody_wrote_by_hand_is_not_turned_into_a_template(cloud):
    with cloud["app"].app_context():
        from app.utils import whatsapp as wa
        wa.send("رسالة كتبتها الاستقبال", "201000000009",
                template_type="appointment_reminder", ignore_window=True)
    assert cloud["sent"][-1]["type"] == "text"


@pytest.mark.parametrize("line,why", [
    ("nothing_like_this | clinic_appt_reminder | clinic", "unknown_type"),
    ("appointment_reminder | not_approved_yet | clinic, patient, date, time, doctor", "not_approved"),
    ("appointment_reminder | clinic_appt_reminder | clinic, patient", "count"),
    ("appointment_reminder | clinic_appt_reminder | clinic, patient, date, time, vaccine", "unknown_variable"),
])
def test_a_wrong_line_is_not_used_and_says_why(cloud, line, why):
    with cloud["app"].app_context():
        from app.models import Setting
        from app.utils import wa_templates
        Setting.set("wa_type_templates", line)
        kind = line.split("|")[0].strip()
        assert wa_templates.type_links()[kind]["why"] == why
        assert wa_templates.for_type(kind) is None


def test_meta_never_gets_a_line_break_or_an_empty_value(cloud):
    from app.utils import wa_templates
    assert wa_templates.param_text("سطر\nسطر تاني\t") == "سطر — سطر تاني"
    assert wa_templates.param_text("") == "—"
    assert "     " not in wa_templates.param_text("a      b")


def test_the_screen_reads_the_links_back(cloud):
    with cloud["app"].app_context():
        from app.models import Setting
        Setting.set("wa_type_templates", LINK + "\nbirthday | not_there | clinic")
        cloud["db"].session.commit()
    html = cloud["sign_in"]().get("/messages/occasions").get_data(as_text=True)
    assert "data-type-links" in html
    assert 'data-type-link="appointment_reminder" data-ok="1"' in html
    assert 'data-type-link="birthday" data-ok="0"' in html


def test_the_survey_after_a_visit_leaves_as_its_template(cloud):
    """``feedback`` strips the rendered text before sending it."""
    with cloud["app"].app_context():
        from app.models import Setting
        from app.utils import whatsapp as wa
        Setting.set("wa_approved_templates", APPROVED + "\ngrowell_visit_survey | ar | أهلاً، شكراً إنكم زرتونا في {{1}} مع {{2}}. رأيكم في زيارة {{3}}: {{4}} شكراً.")
        Setting.set("wa_type_templates", "feedback | growell_visit_survey | clinic, doctor, first_name, link")
        cloud["db"].session.commit()
        body = wa.render("رأيكم في زيارة {first_name} في {clinic} مع {doctor}: {link}\n",
                         {"patient": "سلمى أحمد", "clinic": "GROWELL", "doctor": "د. أحمد",
                          "link": "https://x.example/f/abc"}).strip()
        wa.send(body, "201000000009", template_type="feedback", ignore_window=True)
    msg = cloud["sent"][-1]
    assert msg["type"] == "template" and msg["template"]["name"] == "growell_visit_survey"
    assert [p["text"] for p in msg["template"]["components"][0]["parameters"]] == [
        "GROWELL", "د. أحمد", "سلمى", "https://x.example/f/abc"]
