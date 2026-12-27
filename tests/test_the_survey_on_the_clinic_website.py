"""The survey after a visit on the clinic's own website — WEBSITE_PLAN.md م-٩.

The owner, 19 Dec 2026: «لو انت عايز تعملها ان هي تبقى على طول على الموقع
ويفتح جزء من الموقع … يبقى زي الفل. ممكن نظهر سؤال نخفي سؤال … من … الاستبيان».

Held here:

* the choice is there only for a clinic that runs «إدارة موقعك», and only
  once its site's keys are in clinic.env — until then the clinic's own page;
* the link is on the site (``<SITE_URL>/rate/``), and the moves go to the
  site's Worker with the site's key;
* a question hidden in the survey screen is not on what the site is sent;
* answers are collected from every place a key is set for, so a survey sent
  before the clinic changed its mind is not lost;
* «لينك الصفحة المدمجة» says in red when its link would not open at home;
* the Worker's survey moves and its page (run with Node).
"""
import json
import os
import shutil
import subprocess

import pytest

SITE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "outside", "site"))
SITE_URL = "https://growell.example"


def _set(clinic, **values):
    from app.models import Setting

    with clinic["app"].app_context():
        for k, v in values.items():
            Setting.set(k.replace("__", ":"), v)
        clinic["db"].session.commit()


@pytest.fixture()
def site(clinic, monkeypatch):
    """A clinic with its website on, its keys set, and the Worker as an
    in-memory store behind the same three moves."""
    from app.models import Patient
    from app.utils import survey_outside

    monkeypatch.setenv("SITE_URL", SITE_URL)
    monkeypatch.setenv("SITE_SYNC_KEY", "s" * 40)
    monkeypatch.delenv("SURVEY_PAGE_URL", raising=False)
    store = {"website": {"surveys": {}, "answers": {}}, "outside": {"surveys": {}, "answers": {}},
             "calls": []}

    def fake(action, payload=None, where=None):
        where = where or survey_outside.current()
        box = store[where]
        payload = payload or {}
        store["calls"].append((where, action))
        if action == "push":
            for s in payload.get("surveys", []):
                box["surveys"][s["token"]] = s["config"]
            return {"ok": True, "pushed": [s["token"] for s in payload.get("surveys", [])]}
        if action == "pull":
            return {"ok": True, "answers": [{"token": t, "payload": p} for t, p in box["answers"].items()]}
        if action == "done":
            for t in payload.get("tokens", []):
                box["answers"].pop(t, None)
                box["surveys"].pop(t, None)
            return {"ok": True}
        raise AssertionError(action)

    monkeypatch.setattr(survey_outside, "_call", fake)
    _set(clinic, mod_enabled__website="1", survey_mode="website")
    with clinic["app"].app_context():
        kid = clinic["db"].session.get(Patient, clinic["ids"]["child"])
        kid.full_name, kid.own_phone = "يوسف أحمد", "01012345678"
        clinic["db"].session.commit()
    clinic["store"] = store
    return clinic


def _send(clinic):
    from app.models import Feedback, Patient, User
    from app.utils import feedback

    with clinic["app"].app_context(), clinic["app"].test_request_context():
        fb = Feedback(patient_id=clinic["ids"]["child"], token=Feedback.new_token(),
                      doctor_id=clinic["ids"]["doctor"])
        clinic["db"].session.add(fb)
        clinic["db"].session.flush()
        log = feedback.deliver(fb, clinic["db"].session.get(Patient, clinic["ids"]["child"]),
                               doctor=clinic["db"].session.get(User, clinic["ids"]["doctor"]))
        clinic["db"].session.commit()
        return fb.token, log.body


def test_only_a_clinic_with_its_website_on_and_its_keys_set(clinic, monkeypatch):
    from app.utils import feedback, survey_outside

    _set(clinic, survey_mode="website", mod_enabled__website="0")
    monkeypatch.setenv("SITE_URL", SITE_URL)
    monkeypatch.setenv("SITE_SYNC_KEY", "s" * 40)
    with clinic["app"].app_context():
        assert survey_outside.configured("website") is False
        assert feedback.survey_delivery()[0] == "link"          # website off
    page = clinic["sign_in"]("boss").get("/messages/survey").get_data(as_text=True)
    assert "data-mode-website" not in page
    _set(clinic, mod_enabled__website="1")
    monkeypatch.delenv("SITE_SYNC_KEY")
    with clinic["app"].app_context():
        assert feedback.survey_delivery()[0] == "link"          # no key yet
    page = clinic["sign_in"]("boss").get("/messages/survey").get_data(as_text=True)
    assert "data-mode-website" in page and "SITE_SYNC_KEY" in page
    monkeypatch.setenv("SITE_SYNC_KEY", "s" * 40)
    with clinic["app"].app_context():
        assert feedback.survey_delivery()[0] == "website"
    page = clinic["sign_in"]("boss").get("/messages/survey").get_data(as_text=True)
    assert f"{SITE_URL}/rate/" in page


def test_the_link_is_on_the_site_and_the_family_does_not_leave(site):
    token, body = _send(site)
    assert f"{SITE_URL}/rate/?t={token}" in body
    sent = site["store"]["website"]["surveys"][token]
    text = json.dumps(sent, ensure_ascii=False)
    assert "يوسف" not in text and "01012345678" not in text
    assert site["store"]["outside"]["surveys"] == {}


def test_a_question_hidden_in_the_survey_screen_is_not_sent(site):
    _set(site, survey_show_finance="0")
    token, _ = _send(site)
    keys = [s["key"] for s in site["store"]["website"]["surveys"][token]["steps"]]
    assert "finance" not in keys and "doctor" in keys


def test_answers_come_in_from_both_places(site, monkeypatch):
    from app.models import Feedback
    from app.utils import survey_outside

    token, _ = _send(site)
    # An older survey, sent while the clinic still used the page on Vercel.
    monkeypatch.setenv("SURVEY_PAGE_URL", "https://survey.example.app")
    monkeypatch.setenv("SURVEY_SYNC_KEY", "k" * 32)
    _set(site, survey_mode="outside")
    old, _ = _send(site)
    _set(site, survey_mode="website")
    site["store"]["website"]["answers"][token] = {"doctor_rating": ["5"]}
    site["store"]["outside"]["answers"][old] = {"doctor_rating": ["4"]}
    with site["app"].app_context(), site["app"].test_request_context():
        res = survey_outside.sync()
        assert res["answered"] == 2 and res["error"] is None
        assert Feedback.query.filter_by(token=token).one().doctor_rating == 5
        assert Feedback.query.filter_by(token=old).one().doctor_rating == 4
    assert site["store"]["website"]["answers"] == {} and site["store"]["outside"]["answers"] == {}


def test_the_wire_is_the_sites_worker_with_the_sites_key(clinic, monkeypatch):
    import urllib.request

    from app.utils import survey_outside

    monkeypatch.setenv("SITE_URL", SITE_URL)
    monkeypatch.setenv("SITE_SYNC_KEY", "s" * 40)
    _set(clinic, mod_enabled__website="1", survey_mode="website")
    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": true, "answers": []}'

    def opened(req, timeout=None):
        seen["url"], seen["auth"] = req.full_url, req.get_header("Authorization")
        # Cloudflare refuses Python's default name (error 1010) before the Worker.
        seen["ua"] = req.get_header("User-agent")
        seen["body"] = json.loads(req.data)
        return Reply()

    monkeypatch.setattr(urllib.request, "urlopen", opened)
    with clinic["app"].app_context():
        survey_outside._call("pull")
    assert seen == {"url": f"{SITE_URL}/api/survey/sync", "auth": "Bearer " + "s" * 40,
                    "body": {"action": "pull"}, "ua": "PediaPro"}


@pytest.mark.parametrize("base,reach", [
    ("", "no_base"), ("http://192.168.1.10:5000", "lan"), ("http://127.0.0.1:5000", "lan"),
    ("http://clinic-pc:5000", "lan"), ("http://10.0.0.5", "lan"),
    ("https://growell.trycloudflare.com", None), ("https://41.33.10.2", None)])
def test_the_built_in_link_says_when_it_would_not_open_at_home(clinic, base, reach):
    from app.utils.feedback import link_reach

    _set(clinic, wa_public_base_url=base, survey_mode="link")
    with clinic["app"].app_context():
        assert link_reach() == reach
    page = clinic["sign_in"]("boss").get("/messages/survey").get_data(as_text=True)
    assert ("data-link-internal" in page) == (reach is not None)
    if reach:
        assert "اللينك ده مش هيفتح عند الأهل في البيت" in page


def test_the_builder_offers_the_site_in_the_red_line_when_it_runs(clinic):
    _set(clinic, wa_public_base_url="", survey_mode="link", mod_enabled__website="1")
    page = clinic["sign_in"]("boss").get("/messages/survey").get_data(as_text=True)
    assert "اختار «صفحة التقييم على موقع العيادة»" in page


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_workers_survey_and_its_page():
    out = subprocess.run(["node", os.path.join(SITE, "test", "survey.test.mjs")],
                         cwd=SITE, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "site survey: ok" in out.stdout


# -------------------------------- «وقّف اللينك الداخلي» (the owner, 19 Dec)
def _complete(clinic):
    from app.models import MessageLog, Patient

    with clinic["app"].app_context():
        kid = clinic["db"].session.get(Patient, clinic["ids"]["child"])
        kid.own_phone = "01012345678"
        clinic["db"].session.commit()
    page = clinic["sign_in"]("doc").post(f"/visits/{clinic['ids']['visit']}/complete",
                                         follow_redirects=True).get_data(as_text=True)
    with clinic["app"].app_context():
        logs = MessageLog.query.filter_by(template_type="feedback").all()
        return page, [(m.status, m.error) for m in logs]


def test_a_link_that_opens_only_inside_is_not_sent_and_says_why(clinic):
    _set(clinic, wa_public_base_url="http://192.168.1.10:5000", survey_mode="link")
    page, logs = _complete(clinic)
    assert logs == [("skipped", "link_internal")]
    assert "لينك التقييم بيفتح من جوه العيادة بس" in page
    # The message log says it too, beside the other reasons.
    log_page = clinic["sign_in"]("boss").get("/messages/").get_data(as_text=True)
    assert "لينك التقييم بيفتح من جوه العيادة بس" in log_page


def test_a_link_that_opens_at_home_still_goes(clinic):
    _set(clinic, wa_public_base_url="https://clinic.example.com", survey_mode="link")
    _, logs = _complete(clinic)
    assert len(logs) == 1 and logs[0][0] != "skipped"


def test_the_questions_inside_the_message_need_no_link(clinic):
    _set(clinic, wa_public_base_url="", survey_mode="inline")
    _, logs = _complete(clinic)
    assert len(logs) == 1 and logs[0][0] != "skipped"


# ------------------- «ويترفع التغيير على الصفحة على طول» (the owner, 19 Dec)
def test_a_question_added_goes_up_at_once_to_the_surveys_already_out(site):
    from app.models import Feedback

    token, _ = _send(site)
    with site["app"].app_context():
        assert Feedback.query.filter_by(token=token).one().outside_state == "out"
    before = [s["key"] for s in site["store"]["website"]["surveys"][token]["steps"]]
    site["sign_in"]("boss").post("/messages/survey/questions/new",
                                 data={"kind": "yesno", "text_ar": "المكان كان نضيف؟"})
    after = site["store"]["website"]["surveys"][token]["steps"]
    assert len(after) == len(before) + 1
    assert any(s["label"] == "المكان كان نضيف؟" for s in after)
    with site["app"].app_context():
        assert Feedback.query.filter_by(token=token).one().outside_state == "out"


def test_a_question_hidden_goes_up_at_once_too(site):
    token, _ = _send(site)
    site["sign_in"]("boss").post("/messages/survey", data={
        "survey_mode": "website", "show_doctor": "1", "show_service": "1",
        "show_nps": "1", "show_comment": "1"})
    keys = [s["key"] for s in site["store"]["website"]["surveys"][token]["steps"]]
    assert "finance" not in keys and "doctor" in keys


def test_a_page_that_cannot_be_reached_does_not_break_the_screen(site, monkeypatch):
    from app.models import Feedback
    from app.utils import survey_outside

    token, _ = _send(site)

    def down(action, payload=None, where=None):
        raise OSError("down")

    monkeypatch.setattr(survey_outside, "_call", down)
    res = site["sign_in"]("boss").post("/messages/survey/questions/new",
                                       data={"kind": "yesno", "text_ar": "سؤال"})
    assert res.status_code == 302
    with site["app"].app_context():
        # Waiting, and goes up on the next sync.
        assert Feedback.query.filter_by(token=token).one().outside_state == "pending"
