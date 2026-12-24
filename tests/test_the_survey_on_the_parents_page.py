"""«⭐ قيّم الزيارة» on the parents' page — PARENTS_ONLINE_PLAN.md أ-٦.

The plan: «الزرار جوّه صفحة الطفل، فمش محتاج لينك لوحده. الرد … والبرنامج
بيسحبه ويحكم عليه بـ survey_flow.save نفسها … صفحة Vercel/Supabase الموجودة
تفضل اختيار في محرّر الاستبيان، ويتضاف «صفحة الأهل — Cloudflare»».

Held here:

* the choice is on the survey screen, and is used only once the parents'
  page keys are in clinic.env — until then the clinic's own page;
* the link and the moves go to the parents' Worker with its key;
* the child's sealed page carries a button for each survey still open, and
  only when the clinic surveys through this page;
* sending a survey puts the child's live page up again with its button;
* the answers come back through the same ``survey_flow.save``, and the
  button goes once the survey is answered;
* the parents' Worker is asked for answers only once the clinic has used it;
* the Worker the IT pastes is still one file, with the rate page inside it.
"""
import io
import zipfile

import pytest

PURL = "https://pp.example.workers.dev"


def _set(clinic, **values):
    from app.models import Setting

    with clinic["app"].app_context():
        for k, v in values.items():
            Setting.set(k, v)
        clinic["db"].session.commit()


@pytest.fixture()
def parents(clinic, monkeypatch):
    from app.utils import parents_pages, survey_outside

    monkeypatch.setenv("PARENTS_PAGE_URL", PURL)
    monkeypatch.setenv("PARENTS_SYNC_KEY", "p" * 40)
    monkeypatch.delenv("SURVEY_PAGE_URL", raising=False)
    store = {"surveys": {}, "answers": {}, "calls": [], "published": []}

    def fake(action, payload=None, where=None):
        where = where or survey_outside.current()
        store["calls"].append((where, action))
        payload = payload or {}
        if action == "push":
            for s in payload.get("surveys", []):
                store["surveys"][s["token"]] = s["config"]
            return {"ok": True, "pushed": [s["token"] for s in payload.get("surveys", [])]}
        if action == "pull":
            return {"ok": True, "answers": [{"token": t, "payload": p}
                                            for t, p in store["answers"].items()]}
        if action == "done":
            for t in payload.get("tokens", []):
                store["answers"].pop(t, None)
            return {"ok": True}
        raise AssertionError(action)

    monkeypatch.setattr(survey_outside, "_call", fake)
    monkeypatch.setattr(parents_pages, "publish",
                        lambda patient, user=None, force=False: store["published"].append(patient.id))
    _set(clinic, survey_mode="parents")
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


def _live_page(clinic):
    from datetime import datetime, timedelta

    from app.models import ParentPage

    with clinic["app"].app_context():
        clinic["db"].session.add(ParentPage(
            patient_id=clinic["ids"]["child"], kind="p", page_id="pg" + "a" * 20,
            link_key="k" * 32, expires_at=datetime.utcnow() + timedelta(days=30),
            uploaded_at=datetime.utcnow()))
        clinic["db"].session.commit()


def _payload(clinic):
    from app.models import Patient
    from app.utils import parents_pages

    with clinic["app"].app_context(), clinic["app"].test_request_context():
        return parents_pages.payload(clinic["db"].session.get(Patient, clinic["ids"]["child"]))


def test_the_choice_waits_for_the_parents_page_keys(clinic, monkeypatch):
    from app.utils import feedback

    _set(clinic, survey_mode="parents")
    monkeypatch.delenv("PARENTS_PAGE_URL", raising=False)
    monkeypatch.delenv("PARENTS_SYNC_KEY", raising=False)
    with clinic["app"].app_context():
        assert feedback.survey_delivery()[0] == "link"
    page = clinic["sign_in"]("boss").get("/messages/survey").get_data(as_text=True)
    assert "data-mode-parents" in page and "PARENTS_SYNC_KEY" in page
    assert "/settings/parents-online" in page
    monkeypatch.setenv("PARENTS_PAGE_URL", PURL)
    monkeypatch.setenv("PARENTS_SYNC_KEY", "p" * 40)
    with clinic["app"].app_context():
        assert feedback.survey_delivery()[0] == "parents"
    page = clinic["sign_in"]("boss").get("/messages/survey").get_data(as_text=True)
    assert f"{PURL}/rate/" in page


def test_the_screen_saves_the_choice_and_remembers_it_was_used(parents):
    from app.models import Setting
    from app.utils.survey_outside import PARENTS_USED

    _set(parents, survey_mode="link")
    c = parents["sign_in"]("boss")
    assert c.post("/messages/survey", data={"survey_mode": "parents"}).status_code == 302
    with parents["app"].app_context():
        assert Setting.get("survey_mode") == "parents" and Setting.get(PARENTS_USED) == "1"


def test_the_link_and_the_moves_go_to_the_parents_page(parents):
    token, body = _send(parents)
    assert f"{PURL}/rate/?t={token}" in body
    assert ("parents", "push") in parents["store"]["calls"]
    assert token in parents["store"]["surveys"]


def test_the_childs_page_carries_a_button_for_each_open_survey(parents):
    _live_page(parents)
    token, _ = _send(parents)
    # Sending the survey put the child's live page up again, with its button.
    assert parents["store"]["published"] == [parents["ids"]["child"]]
    out = _payload(parents)
    assert [r["t"] for r in out["rate"]] == [token]
    r = out["rate"][0]
    assert r["d"] and r["u"] and r["u_en"]
    # Nothing about the family but the survey's own random code.
    assert set(r) == {"t", "d", "u", "u_en"}


def test_no_button_when_the_clinic_surveys_some_other_way(parents):
    _send(parents)
    _set(parents, survey_mode="link")
    assert "rate" not in _payload(parents)


def test_no_page_is_put_up_for_a_child_without_a_live_one(parents):
    _send(parents)
    assert parents["store"]["published"] == []


def test_the_answer_is_judged_here_and_the_button_goes(parents):
    from app.models import Feedback
    from app.utils import survey_outside

    token, _ = _send(parents)
    parents["store"]["answers"][token] = {"doctor_rating": ["2"], "service_rating": ["5"],
                                         "finance_rating": ["5"], "nps": ["7"],
                                         "comment": ["كويس"], "not_a_field": ["x"]}
    with parents["app"].app_context(), parents["app"].test_request_context():
        assert survey_outside.pull("ar") == 1
    with parents["app"].app_context():
        fb = Feedback.query.filter_by(token=token).one()
        assert fb.status == "submitted" and fb.doctor_rating == 2 and fb.comment == "كويس"
        assert fb.outside_state == "answered"
    assert ("parents", "done") in parents["store"]["calls"]
    assert "rate" not in _payload(parents)


def test_the_parents_page_is_asked_for_answers_only_once_used(parents):
    from app.utils import survey_outside
    from app.utils.survey_outside import PARENTS_USED

    with parents["app"].app_context():
        assert survey_outside.PARENTS in survey_outside.ready_places()
    _set(parents, survey_mode="link")
    with parents["app"].app_context():
        assert survey_outside.PARENTS not in survey_outside.ready_places()
    _set(parents, **{PARENTS_USED: "1"})
    with parents["app"].app_context():
        assert survey_outside.PARENTS in survey_outside.ready_places()


def test_the_worker_the_it_pastes_holds_the_rate_page(parents):
    from app.utils import parents_outside

    # One file still: the IT pastes worker.js, and the rate page is inside it.
    assert parents_outside.WORKER_VERSION in ("pp-4", "pp-5", "pp-6", "pp-7", "pp-8", "pp-9", "pp-10")
    res = parents["sign_in"]("boss").get("/settings/parents-online/files.zip")
    assert res.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(res.data))
    worker = z.read(next(n for n in z.namelist() if n.endswith("worker.js"))).decode("utf-8")
    assert "const RATE_PAGE = \"<!doctype html>" in worker and "fetch('/api/survey" in worker
