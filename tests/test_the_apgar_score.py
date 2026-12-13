"""نتيجة Apgar — مراجعة الحضّانة، ١٢ ديسمبر ٢٠٢٦ (HOSPITAL_PLAN «الحضانات»).

What the code follows:

* **The 1953 table**: five signs, 0–2 each, the total their sum
  (Apgar 1953, printed CC BY in Dalili et al., PLoS One 2016, Table 1).
* **All five signs or the total alone** — four of five is refused.
* **No verdict** (AAP/ACOG 2015): numbers and the resuscitation mark only.
* **One record per child**, read by the newborn panel and the NICU board.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_umbilical_lines_are_two import nicu  # noqa: E402,F401


def _post(env, data, user="doc"):
    return env["sign_in"](user).post(f"/patients/{env['ids']['child']}/apgar",
                                     data=data, follow_redirects=True)


def _signs(minute, hr, resp, tone, reflex, color):
    p = f"m{minute}_"
    return {p + "heart_rate": str(hr), p + "respiration": str(resp), p + "tone": str(tone),
            p + "reflex": str(reflex), p + "color": str(color)}


def _rows(env):
    from app.utils import apgar

    with env["app"].app_context():
        return {m: (r.total, r.has_signs, bool(r.resuscitation))
                for m, r in apgar.rows(env["ids"]["child"]).items()}


def test_the_five_signs_are_added_up(clinic):
    page = _post(clinic, {**_signs(1, 2, 1, 1, 1, 1), **_signs(5, 2, 2, 2, 1, 1)}).get_data(as_text=True)
    assert "نتيجة Apgar اتحفظت" in page
    assert _rows(clinic) == {1: (6, True, False), 5: (8, True, False)}


def test_the_total_alone_as_the_paper_says_it(clinic):
    _post(clinic, {"m1_total": "7", "m5_total": "9"})
    assert _rows(clinic) == {1: (7, False, False), 5: (9, False, False)}


def test_four_signs_of_five_is_not_a_score(clinic):
    data = _signs(1, 2, 1, 1, 1, 1)
    data.pop("m1_color")
    page = _post(clinic, data).get_data(as_text=True)
    assert "أربعة من خمسة مش نتيجة" in page
    assert _rows(clinic) == {}


def test_a_typed_total_that_disagrees_with_the_signs_is_refused(clinic):
    page = _post(clinic, {**_signs(1, 2, 2, 2, 2, 2), "m1_total": "9"}).get_data(as_text=True)
    assert "مختلف عن مجموع البنود" in page
    assert _rows(clinic) == {}


@pytest.mark.parametrize("data,msg", [
    ({"m1_heart_rate": "3"}, "كل بند من ٠ لـ ٢"),
    ({"m5_total": "11"}, "المجموع من ٠ لـ ١٠"),
    ({"m10_resus": "1"}, "محتاجين نتيجة"),
])
def test_what_is_not_a_score_is_refused_and_nothing_is_written(clinic, data, msg):
    page = _post(clinic, {"m1_total": "8", **data}).get_data(as_text=True)
    assert msg in page
    assert _rows(clinic) == {}       # nothing half-written


def test_resuscitation_is_said_beside_the_number_and_emptying_a_minute_removes_it(clinic):
    _post(clinic, {**_signs(1, 1, 1, 0, 0, 0), "m1_resus": "1", "m5_total": "7"})
    assert _rows(clinic)[1] == (2, True, True)
    page = clinic["sign_in"]("doc").get(f"/patients/{clinic['ids']['child']}/apgar").get_data(as_text=True)
    assert 'data-apgar-resus="1"' in page and 'data-apgar-saved="5"' in page
    _post(clinic, {"m5_total": "7"})
    assert _rows(clinic) == {5: (7, False, False)}


def test_no_verdict_no_band(clinic):
    """AAP/ACOG 2015: the score is not for predicting outcome — the page shows
    numbers, never «low» or «abnormal», and says where the table is from."""
    _post(clinic, {"m1_total": "2", "m5_total": "3"})
    page = clinic["sign_in"]("doc").get(f"/patients/{clinic['ids']['child']}/apgar").get_data(as_text=True)
    assert "badge--danger" not in page and "badge--warn" not in page
    assert "PLoS One 2016" in page and "Pediatrics 2015" in page


def test_a_desk_user_without_medical_access_cannot_write_it(clinic):
    resp = clinic["sign_in"]("desk").post(f"/patients/{clinic['ids']['child']}/apgar",
                                          data={"m1_total": "8"})
    assert resp.status_code in (302, 403)
    assert _rows(clinic) == {}


def test_the_edit_page_has_the_door(clinic):
    page = clinic["sign_in"]("doc").get(f"/patients/{clinic['ids']['child']}/edit").get_data(as_text=True)
    assert "data-form-to-apgar" in page


# ------------------------------------------------------- the newborn panel ----
@pytest.fixture()
def neo(specialty):
    from app.models import User

    with specialty["app"].app_context():
        specialty["db"].session.get(User, specialty["ids"]["doctor"]).specialty_panels = "neonatology"
        specialty["db"].session.commit()
    return specialty


def test_the_newborn_panel_shows_the_line_with_a_door(neo):
    _post(neo, {**_signs(1, 2, 1, 1, 1, 1), "m5_total": "9", "m5_resus": "1"})
    visit = neo["ids"]["visit"]
    page = neo["sign_in"]("doc").get(f"/visits/{visit}/record").get_data(as_text=True)
    assert "data-apgar-card" in page and "data-apgar-line" in page
    assert "<strong>6</strong>" in page and "<strong>9</strong>" in page
    assert "data-to-apgar" in page
    assert f"next=/visits/{visit}/record" in page.replace("%2F", "/")


def test_the_newborn_panel_says_when_there_is_none(neo):
    page = neo["sign_in"]("doc").get(f"/visits/{neo['ids']['visit']}/record").get_data(as_text=True)
    assert "data-apgar-none" in page


# ------------------------------------------------------- the NICU board ----
def test_the_incubators_board_shows_apgar_with_a_star_for_resuscitation(nicu):
    _post(nicu, {"m1_total": "4", "m1_resus": "1", "m5_total": "8"})
    page = nicu["sign_in"]("boss").get("/nicu/").get_data(as_text=True)
    assert "data-board-apgar" in page
    assert "Apgar 4*/8" in page
