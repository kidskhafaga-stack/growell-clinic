"""«شكل صفحة التقييم» — WEBSITE_PLAN.md م-١٠.

The owner, 19 Dec 2026: «ويبقى فيها أنواع الحركة … ممكن نعمل زي تمبلت كده،
3 تمبلت 4 تمبلت كده لشكل شاشة الاستبيان، والعيادة تقدر تعمل لها كاستمايز».

Held here:

* four templates, four ways of moving, three kinds of corner and a colour of
  its own, chosen on the survey screen and saved;
* a clinic that chose nothing gets the page as it was (soft, the gentle fade,
  round corners, the clinic's colour);
* anything not one of the known names is the default, on the way in and on
  the page itself;
* the look goes out with the brand, at once on saving — even with no survey
  waiting to carry it;
* the preview is the family's page itself with the clinic's questions, the
  look chosen before saving, and nothing fetched or sent;
* the page knows every name the program can send, and a phone set to reduce
  motion gets none.
"""
import json
import os
import re

import pytest

HERE = os.path.dirname(__file__)
SURVEY = os.path.abspath(os.path.join(HERE, "..", "outside", "survey"))


def _set(clinic, **values):
    from app.models import Setting

    with clinic["app"].app_context():
        for k, v in values.items():
            Setting.set(k.replace("__", ":"), v)
        clinic["db"].session.commit()


@pytest.fixture()
def wired(clinic, monkeypatch):
    """The clinic's site is on and keyed; every push is kept."""
    from app.utils import survey_outside

    monkeypatch.setenv("SITE_URL", "https://growell.example")
    monkeypatch.setenv("SITE_SYNC_KEY", "s" * 40)
    monkeypatch.delenv("SURVEY_PAGE_URL", raising=False)
    calls = []

    def fake(action, payload=None, where=None):
        calls.append((action, payload or {}))
        if action == "push":
            return {"ok": True, "pushed": [s["token"] for s in (payload or {}).get("surveys", [])]}
        return {"ok": True, "answers": []}

    monkeypatch.setattr(survey_outside, "_call", fake)
    _set(clinic, mod_enabled__website="1", survey_mode="website")
    clinic["calls"] = calls
    return clinic


def _save(clinic, **look):
    data = {"survey_mode": "website", "show_doctor": "1", "show_service": "1",
            "show_finance": "1", "show_nps": "1", "show_comment": "1"}
    data.update(look)
    return clinic["sign_in"]("boss").post("/messages/survey", data=data)


def test_a_clinic_that_chose_nothing_gets_the_page_as_it_was(clinic):
    from app.utils import survey_outside

    _set(clinic, clinic_accent="#aa3366")
    with clinic["app"].app_context(), clinic["app"].test_request_context():
        assert survey_outside.look() == {"theme": "soft", "motion": "fade",
                                         "corners": "round", "colour": "#aa3366"}


def test_the_screen_offers_four_templates_four_motions_and_a_preview(clinic):
    page = clinic["sign_in"]("boss").get("/messages/survey").get_data(as_text=True)
    assert "data-survey-look" in page and "data-survey-preview" in page
    for th in ("soft", "formal", "plain", "playful"):
        assert f'data-look-theme="{th}"' in page
    for m in ("fade", "slide", "pop", "none"):
        assert f'<option value="{m}"' in page
    assert "/messages/survey/look-preview" in page


def test_the_look_is_saved_and_goes_up_at_once_with_no_survey_waiting(wired):
    from app.models import Setting

    res = _save(wired, look_theme="playful", look_motion="pop",
                look_corners="square", look_colour="#3366cc")
    assert res.status_code == 302
    with wired["app"].app_context():
        assert Setting.get("survey_theme") == "playful"
        assert Setting.get("survey_motion") == "pop"
        assert Setting.get("survey_corners") == "square"
        assert Setting.get("survey_colour") == "#3366cc"
    pushes = [p for a, p in wired["calls"] if a == "push"]
    assert pushes and pushes[-1]["surveys"] == []
    brand = pushes[-1]["brand"]
    assert (brand["theme"], brand["motion"], brand["corners"], brand["colour"]) == (
        "playful", "pop", "square", "#3366cc")


def test_a_name_the_page_does_not_know_is_the_default(wired):
    from app.models import Setting

    _save(wired, look_theme="<script>", look_motion="spin", look_corners="x",
          look_colour="red; background:url(x)")
    with wired["app"].app_context():
        assert Setting.get("survey_theme") == "soft"
        assert Setting.get("survey_motion") == "fade"
        assert Setting.get("survey_corners") == "round"
        assert Setting.get("survey_colour") == ""


def test_without_a_colour_of_its_own_the_page_takes_the_clinics(wired):
    from app.utils import survey_outside

    _set(wired, clinic_accent="#118855")
    _save(wired, look_theme="formal", look_colour="")
    with wired["app"].app_context(), wired["app"].test_request_context():
        assert survey_outside.brand()["colour"] == "#118855"


def test_the_websites_colour_comes_before_the_clinics(wired):
    """«لازم يكون واخد شكل العيادة» — the page after the visit wears the
    clinic's site, and the survey's own colour still wins over both."""
    from app.utils import survey_outside

    _set(wired, clinic_accent="#118855", site_look_colour="#145a5c")
    _save(wired, look_theme="formal", look_colour="")
    with wired["app"].app_context(), wired["app"].test_request_context():
        assert survey_outside.brand()["colour"] == "#145a5c"
    _save(wired, look_theme="formal", look_colour="#aa3300")
    with wired["app"].app_context(), wired["app"].test_request_context():
        assert survey_outside.brand()["colour"] == "#aa3300"


def test_a_survey_sent_carries_the_look(wired):
    from app.models import Feedback, Patient, User
    from app.utils import feedback

    _save(wired, look_theme="plain", look_motion="slide")
    with wired["app"].app_context(), wired["app"].test_request_context():
        fb = Feedback(patient_id=wired["ids"]["child"], token=Feedback.new_token(),
                      doctor_id=wired["ids"]["doctor"])
        wired["db"].session.add(fb)
        wired["db"].session.flush()
        feedback.deliver(fb, wired["db"].session.get(Patient, wired["ids"]["child"]),
                         doctor=wired["db"].session.get(User, wired["ids"]["doctor"]))
        wired["db"].session.commit()
        token = fb.token
    last = [p for a, p in wired["calls"] if a == "push"][-1]
    assert [s["token"] for s in last["surveys"]] == [token]
    assert last["brand"]["theme"] == "plain" and last["brand"]["motion"] == "slide"


def _preview_data(html):
    m = re.search(r"window\.SURVEY_PREVIEW = (.*?);</script>", html, re.S)
    assert m, "no preview data"
    return json.loads(m.group(1))


def test_the_preview_is_the_familys_page_with_the_clinics_questions(clinic):
    _set(clinic, survey_show_finance="0", survey_q_doctor_ar="الدكتور كان إزاي؟")
    res = clinic["sign_in"]("boss").get("/messages/survey/look-preview")
    assert res.status_code == 200 and res.headers["Cache-Control"] == "no-store"
    html = res.get_data(as_text=True)
    with open(os.path.join(SURVEY, "survey.js"), encoding="utf-8") as f:
        assert f.read() in html                        # the page's own code
    assert '<script src="survey.js"></script>' not in html
    data = _preview_data(html)
    keys = [s["key"] for s in data["survey"]["steps"]]
    assert "finance" not in keys and "doctor" in keys
    assert "الدكتور كان إزاي؟" in [s["label"] for s in data["survey"]["steps"]]
    assert data["brand"]["theme"] == "soft"


def test_the_preview_follows_the_choice_before_it_is_saved(clinic):
    from app.models import Setting

    html = clinic["sign_in"]("boss").get(
        "/messages/survey/look-preview?theme=formal&motion=pop&corners=medium&colour=%23224466"
    ).get_data(as_text=True)
    b = _preview_data(html)["brand"]
    assert (b["theme"], b["motion"], b["corners"], b["colour"]) == ("formal", "pop", "medium", "#224466")
    with clinic["app"].app_context():
        assert not Setting.get("survey_theme")         # nothing saved


def test_the_preview_cannot_break_out_of_its_script(clinic):
    _set(clinic, clinic_name_ar="</script><script>alert(1)</script>")
    html = clinic["sign_in"]("boss").get("/messages/survey/look-preview").get_data(as_text=True)
    assert "</script><script>alert(1)" not in html
    assert _preview_data(html)["brand"]["name"] == "</script><script>alert(1)</script>"


def test_the_preview_is_the_admins_only(clinic):
    res = clinic["sign_in"]("desk").get("/messages/survey/look-preview")
    assert res.status_code in (302, 403)


def test_the_page_knows_every_name_the_program_sends():
    from app.utils.survey_outside import LOOKS

    with open(os.path.join(SURVEY, "index.html"), encoding="utf-8") as f:
        css = f.read()
    with open(os.path.join(SURVEY, "survey.js"), encoding="utf-8") as f:
        js = f.read()
    for name, allowed in LOOKS.items():
        listed = re.search(name + r": \[([^\]]*)\]", js).group(1)
        assert [x.strip(" '") for x in listed.split(",")] == list(allowed)
        assert f'data-{name}="{allowed[0]}"' in css     # the default on the page
        for v in allowed[1:]:
            assert f'[data-{name}="{v}"]' in css, (name, v)
    assert "prefers-reduced-motion: reduce" in css
    assert "if (PREVIEW) return thanks();" in js      # the preview sends nothing
