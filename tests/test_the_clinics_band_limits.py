"""The clinic's band limits for the assessment tools — the owner, 10 Dec 2026:
«حدود wPCDAI: ٤٠ خفيف و٥٧٫٥ متوسط. ده تمام عند الطبيب المسؤول؟ اه ويقدر يعدله».

* the published limits stay the default;
* a manager moves a band's upper limit — never its name, the points or the
  tool's maximum — with the published one beside it, and back in one press;
* limits out of order or out of range are refused;
* each change is in the activity log, old and new;
* the visit shows «حدود العيادة» beside a moved band, and the band follows it.
"""
import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401


def _tool(c, key):
    from app.utils import visit_scores

    with c["app"].app_context():
        return next(t for t in visit_scores.all_tools() if t["key"] == key)


def test_the_published_limits_are_the_default(specialty):
    from app.utils import visit_scores

    tool = _tool(specialty, "wpcdai")
    assert not tool.get("bands_clinic")
    assert visit_scores.band(tool, 40)["ar"] == visit_scores.band(tool, 12.5)["ar"], "40 is mild, as published"
    assert visit_scores.band(tool, 57.5) != visit_scores.band(tool, 40)


def test_a_manager_moves_wpcdai_and_the_band_follows(specialty):
    from app.models import ActivityLog
    from app.utils import visit_scores

    boss = specialty["sign_in"]("boss")
    page = boss.get("/visits/scores/bands").get_data(as_text=True)
    assert 'data-bands-tool="wpcdai"' in page and 'data-bands-tool="pucai"' in page
    form = page[page.index('data-bands-tool="wpcdai"'):]
    form = form[:form.index("</form>")]
    # The boxes carry the numbers in force, so saving one box keeps the others.
    for i, x in enumerate(("12.5", "40", "57.5")):
        assert f'value="{x}" data-band-limit="{i}"' in form
    r = boss.post("/visits/scores/bands", data={"tool": "wpcdai", "b_0": "12.5", "b_1": "35", "b_2": "57.5"})
    assert r.status_code == 302
    tool = _tool(specialty, "wpcdai")
    assert tool["bands_clinic"] is True
    assert [b.get("below", b.get("max")) for b in tool["bands"]] == [12.5, 35, 57.5, 125]
    mild = tool["bands_published"][1]
    assert visit_scores.band(tool, 38)["ar"] != mild["ar"], "38 is above the clinic's 35"
    with specialty["app"].app_context():
        row = ActivityLog.query.filter_by(action="score_bands").one()
        assert json.loads(row.detail) == {"tool": "wpcdai", "from": None, "to": [12.5, 35.0, 57.5]}
    page = boss.get("/visits/scores/bands").get_data(as_text=True)
    assert "data-bands-clinic" in page and "data-bands-reset" in page
    assert 'value="35" data-band-limit="1"' in page


def test_back_to_the_published(specialty):
    boss = specialty["sign_in"]("boss")
    boss.post("/visits/scores/bands", data={"tool": "wpcdai", "b_0": "12.5", "b_1": "35", "b_2": "57.5"})
    boss.post("/visits/scores/bands", data={"tool": "wpcdai", "reset": "1"})
    assert not _tool(specialty, "wpcdai").get("bands_clinic")


def test_the_published_numbers_saved_again_are_not_the_clinics(specialty):
    boss = specialty["sign_in"]("boss")
    boss.post("/visits/scores/bands", data={"tool": "wpcdai", "b_0": "12.5", "b_1": "40", "b_2": "57.5"})
    assert not _tool(specialty, "wpcdai").get("bands_clinic")


def test_limits_out_of_order_or_range_are_refused(specialty):
    boss = specialty["sign_in"]("boss")
    for data in ({"b_0": "40", "b_1": "12.5", "b_2": "57.5"},
                 {"b_0": "12.5", "b_1": "40", "b_2": "130"},
                 {"b_0": "0", "b_1": "40", "b_2": "57.5"},
                 {"b_0": "abc", "b_1": "40", "b_2": "57.5"}):
        boss.post("/visits/scores/bands", data=dict(data, tool="wpcdai"))
        assert not _tool(specialty, "wpcdai").get("bands_clinic"), data


def test_the_screen_is_the_managers(specialty):
    r = specialty["sign_in"]("doc").get("/visits/scores/bands")
    assert r.status_code == 403
    r = specialty["sign_in"]("doc").post("/visits/scores/bands", data={"tool": "wpcdai", "b_0": "1", "b_1": "2", "b_2": "3"})
    assert r.status_code == 403
    assert not _tool(specialty, "wpcdai").get("bands_clinic")


def test_the_door_from_settings(specialty):
    page = specialty["sign_in"]("boss").get("/settings/").get_data(as_text=True)
    assert "data-to-score-bands" in page and "/visits/scores/bands" in page


def test_the_visit_says_clinic_limits(specialty):
    from app.models import Setting, User

    boss = specialty["sign_in"]("boss")
    boss.post("/visits/scores/bands", data={"tool": "wpcdai", "b_0": "12.5", "b_1": "35", "b_2": "57.5"})
    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        specialty["db"].session.get(User, specialty["ids"]["doctor"]).specialty_panels = "gastroenterology"
        specialty["db"].session.commit()
    page = specialty["sign_in"]("doc").get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    i = page.index('data-score="wpcdai"')
    part = page[i:page.index("</details>", i)]
    assert "data-bands-clinic" in part and "حدود العيادة" in part
    assert "&lt; 12.5, ≤ 35, ≤ 57.5" in part or "< 12.5, ≤ 35, ≤ 57.5" in part
    j = page.index('data-score="pucai"')
    assert "data-bands-clinic" not in page[j:page.index("</details>", j)], "only the tool the clinic moved"
