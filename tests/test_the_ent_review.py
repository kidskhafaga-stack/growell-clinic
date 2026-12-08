"""لوح الأنف والأذن والحنجرة بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN
(٨ ديسمبر ٢٠٢٦). He ticked all three:

* the tympanogram for each ear on its own; the single box retired
  (``split_into``) and its old readings moved to an ear by the doctor —
  the same shared feature as the eyes (utils/sides);
* «B persists across visits»: an ear whose latest readings are all B, unbroken,
  over at least the clinic's months; «لم يُعمل» is not a reading;
* the Pediatric Sleep Questionnaire as a licensed tool: 22 items, yes = 1,
  no = 0, «don't know» not counted; score = yeses ÷ answered; ≥ 0.33 — as
  Umano et al. 2022 (PMC9497855) print it. Only its shape ships.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _number, _reading, specialty  # noqa: E402,F401


# ------------------------------------------------------- one box per ear --
def test_each_ear_has_its_tympanogram_and_the_old_box_is_split():
    from app.utils import panels, sides

    assert sides.split_map()["tympanogram"] == ("tympanogram_right", "tympanogram_left")
    shown = {f["code"] for f in panels.panel("ent")["fields"]}
    assert {"tympanogram_right", "tympanogram_left"} <= shown and "tympanogram" not in shown


def test_the_doctor_moves_an_old_tympanogram_to_an_ear(specialty):
    from app.extensions import db
    from app.models import Measurement, Setting, User

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "ent"
        db.session.commit()
    _reading(specialty, "tympanogram", text="B", days_ago=40)
    with specialty["app"].app_context():
        mid = Measurement.query.filter_by(code="tympanogram").first().id
    doc = specialty["sign_in"]("doc")
    page = doc.get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert f'data-side-old-row="{mid}"' in page and f'id="side-move-{mid}-r"' in page
    doc.post(f"/visits/{specialty['ids']['visit']}/side-reading/{mid}", data={"side": "r"})
    with specialty["app"].app_context():
        row = specialty["db"].session.get(Measurement, mid)
        assert (row.code, row.value_text) == ("tympanogram_right", "B")


# ------------------------------------------------------------ B persists --
def test_b_on_one_ear_for_the_clinics_months(specialty):
    _reading(specialty, "tympanogram_right", text="B", days_ago=100)
    _reading(specialty, "tympanogram_right", text="B", days_ago=5)
    assert "tympanogram_b_persists" not in _fired(specialty, ["ent"]), "no number: silent"
    _number(specialty, "ent", "tympanogram_b_persists", 3)
    assert "tympanogram_b_persists" in _fired(specialty, ["ent"])
    _number(specialty, "ent", "tympanogram_b_persists", 4)
    assert "tympanogram_b_persists" not in _fired(specialty, ["ent"]), "95 days is not 4 months"


def test_another_answer_in_between_breaks_it_and_not_done_does_not(specialty):
    _number(specialty, "ent", "tympanogram_b_persists", 3)
    _reading(specialty, "tympanogram_left", text="B", days_ago=120)
    _reading(specialty, "tympanogram_left", text="A", days_ago=60)
    _reading(specialty, "tympanogram_left", text="B", days_ago=5)
    assert "tympanogram_b_persists" not in _fired(specialty, ["ent"]), "A in between: the run is 1"
    _reading(specialty, "tympanogram_left", text="لم يُعمل", days_ago=3)
    _reading(specialty, "tympanogram_left", text="B", days_ago=1)
    assert "tympanogram_b_persists" not in _fired(specialty, ["ent"]), "two Bs four days apart"


def test_not_done_is_not_a_reading(specialty):
    from app.utils import panel_alerts

    _reading(specialty, "tympanogram_right", text="B", days_ago=120)
    _reading(specialty, "tympanogram_right", text="لم يُعمل", days_ago=60)
    _reading(specialty, "tympanogram_right", text="B", days_ago=5)
    watches = {"of": "tympanogram_right,tympanogram_left", "is": ["B"], "skip": ["لم يُعمل"]}
    with specialty["app"].app_context():
        got = panel_alerts._persists(specialty["ids"]["child"], watches, 3)
    assert got and got["of"] == "tympanogram_right" and got["count"] == 2


def test_one_b_is_not_persisting(specialty):
    _number(specialty, "ent", "tympanogram_b_persists", 1)
    _reading(specialty, "tympanogram_right", text="B", days_ago=200)
    assert "tympanogram_b_persists" not in _fired(specialty, ["ent"])


# ------------------------------------------------------------------ PSQ --
def _picks(yes, no, dk):
    return [0] * yes + [1] * no + [2] * dk


def test_the_psq_is_a_proportion_of_the_answered():
    from app.utils import visit_scores

    psq = next(t for t in visit_scores.catalogue_tools() if t["key"] == "psq")
    assert len(psq["items"]) == 22 and psq.get("licensed")
    assert all("label_ar" not in it for it in psq["items"]), "the wording does not ship"
    assert visit_scores.total_of(psq, _picks(8, 12, 2)) == 0.4
    assert visit_scores.band(psq, 0.4)["en"].startswith("At or above")
    assert visit_scores.total_of(psq, _picks(6, 16, 0)) == 0.27
    assert visit_scores.band(psq, 0.27)["en"].startswith("Below")
    assert visit_scores.total_of(psq, _picks(7, 14, 1)) == 0.33, "7 of 21"
    assert visit_scores.band(psq, 0.33)["en"].startswith("At or above")
    assert visit_scores.total_of(psq, _picks(0, 0, 22)) is None, "nothing answered"
    assert visit_scores.total_of(psq, _picks(8, 12, 1) + [None]) is None, "one left blank"


def test_a_sum_tool_is_still_a_sum():
    from app.utils import visit_scores

    cact = next(t for t in visit_scores.catalogue_tools() if t["key"] == "cact")
    assert visit_scores.total_of(cact, [3, 3, 3, 3, 0, 0, 0]) == 27, "positions: 3 pts ×4, then 5 pts ×3"


def test_the_licensed_psq_fills_the_panel_box(specialty):
    from app.extensions import db
    from app.models import Measurement, Setting, User
    from app.utils import visit_scores

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "ent"
        visit_scores.save_licence("psq", "University of Michigan", "LIC-PSQ", [
            {"ar": f"سؤال {i}", "en": f"Q{i}", "options_ar": ["أيوه", "لأ", "مش عارف"],
             "options_en": ["Yes", "No", "Don't know"]} for i in range(1, 23)])
        db.session.commit()
    url = f"/visits/{specialty['ids']['visit']}/record"
    doc = specialty["sign_in"]("doc")
    page = doc.get(url).get_data(as_text=True)
    assert 'data-score="psq"' in page and 'data-scoring="proportion"' in page and 'data-missing="1"' in page
    form = {"chief_complaint": "شخير", "specialty_panel": "ent"}
    for i, pick in enumerate(_picks(8, 12, 2), start=1):
        form[f"sc_psq_q{i}"] = str(pick)
    doc.post(url, data=form)
    with specialty["app"].app_context():
        rows = {m.code: m.value_num for m in Measurement.query.filter_by(visit_id=specialty["ids"]["visit"])}
    assert rows["score_psq"] == 0.4 and rows["psq_score"] == 0.4
