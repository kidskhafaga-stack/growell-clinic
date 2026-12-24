"""The card asks, the doctor taps — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٤د.

When a rule needs a finding nobody has written («تمدد البطين الأيمن»), the
card used to stop and name it, and the doctor had to find the box in the
panel. Now the answers are in the card: a tap writes the answer and presses
the visit's own Save, so the visit is kept with it. Held here:

* the card offers the panel's own answers for exactly what is missing;
* the tap is saved with the rest of the visit (the complaint typed beside it
  is not lost) and the suggestion follows at once;
* only a finding a rule may ask about, and only an answer the panel offers;
* a finding the panel shows only after another answer brings that answer
  onto today's visit, so the next Save does not drop it;
* no submit button and no form in the card: Enter still saves the visit
  plainly, and the consultation form is not cut.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_a_form_inside_a_form import forms_inside_forms  # noqa: E402
from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _next, _put, heart  # noqa: E402,F401
from tests.test_the_heart_rules_from_acc_pathways import _born, _rules  # noqa: E402

ASD_ROWS = [{"defects": ["ASD"], "conds": {"rv_dilation": ["نعم"]}, "action": "refer"},
            {"defects": ["ASD"], "conds": {"rv_dilation": ["لأ"]}, "unit": "year", "every": 1}]
PDA_ROWS = [{"defects": ["PDA"], "conds": {"pda_character": ["صغيرة وصامتة"]}, "action": "discharge"}]


def _page(c):
    return c["sign_in"]("doc").get(f"/visits/{c['ids']['visit']}/record").get_data(as_text=True)


def _save(c, **form):
    return c["sign_in"]("doc").post(f"/visits/{c['ids']['visit']}/record", data=form,
                                    follow_redirects=True)


def _today(c, code):
    from app.models import Measurement

    with c["app"].app_context():
        row = Measurement.query.filter_by(visit_id=c["ids"]["visit"], code=code).first()
        return row.value_text if row else None


def test_the_card_offers_the_answers_for_what_is_missing(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=30)
    _rules(heart, ASD_ROWS)
    page = _page(heart)
    assert "data-cardio-ask" in page and 'data-cardio-ask-row="rv_dilation"' in page
    assert 'value="rv_dilation:نعم"' in page and 'value="rv_dilation:لأ"' in page
    assert 'name="cardio_answer"' in page and 'data-cardio-answer-box="rv_dilation"' in page
    assert "data-cardio-next-missing" in page and "تمدد البطين الأيمن</b>" not in page   # said once, not twice
    assert "data-cardio-change open" not in page      # the date box stays folded: the answer is the easy way
    assert 'type="submit" name="cardio_answer"' not in page
    assert not forms_inside_forms(page)


def test_a_tap_is_saved_with_the_visit_and_the_suggestion_follows(heart):
    from app.extensions import db
    from app.models import Visit

    _put(heart, "defect_kind", text="ASD", days_ago=30)
    _rules(heart, ASD_ROWS)
    assert _next(heart)["missing"] == ["cond_rv_dilation"]
    client = heart["sign_in"]("doc")
    back = client.post(f"/visits/{heart['ids']['visit']}/record",
                       data={"chief_complaint": "متابعة قلب", "cardio_answer": "rv_dilation:لأ"})
    assert back.status_code == 302 and back.headers["Location"].endswith("#panel")
    with client.session_transaction() as sess:
        said = [m for _, m in sess.get("_flashes", [])]
    assert _today(heart, "rv_dilation") == "لأ"
    with heart["app"].app_context():
        assert db.session.get(Visit, heart["ids"]["visit"]).chief_complaint == "متابعة قلب"
    got = _next(heart)
    assert got["missing"] == [] and got["due"] is not None and got["rule"]["unit"] == "year"
    assert any("تمدد البطين الأيمن" in m and "لأ" in m for m in said), said
    # And the next plain Save, with the box as the page now draws it, keeps it.
    _save(heart, chief_complaint="متابعة قلب", m_rv_dilation="لأ")
    assert _today(heart, "rv_dilation") == "لأ"


@pytest.mark.parametrize("value", ["rv_dilation:ربما", "murmur_grade:2/6", "defect_kind:VSD", "rv_dilation", ""])
def test_only_a_finding_a_rule_asks_and_an_answer_the_panel_offers(heart, value):
    _put(heart, "defect_kind", text="ASD", days_ago=30)
    _rules(heart, ASD_ROWS)
    _save(heart, chief_complaint="x", cardio_answer=value)
    for code in ("rv_dilation", "murmur_grade", "defect_kind"):
        assert _today(heart, code) is None
    assert _next(heart)["missing"] == ["cond_rv_dilation"]


def test_two_questions_are_answered_with_one_save(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=30)
    _rules(heart, [{"defects": ["ASD"], "conds": {"rv_dilation": ["نعم"], "pvd_concern": ["لأ"]},
                    "action": "refer"}] + ASD_ROWS)
    assert 'data-cardio-ask="2"' in _page(heart)
    from werkzeug.datastructures import MultiDict

    heart["sign_in"]("doc").post(f"/visits/{heart['ids']['visit']}/record", data=MultiDict(
        [("chief_complaint", "x"), ("cardio_answer", "rv_dilation:نعم"), ("cardio_answer", "pvd_concern:لأ")]))
    assert (_today(heart, "rv_dilation"), _today(heart, "pvd_concern")) == ("نعم", "لأ")
    assert _next(heart)["action"] == "refer"


def test_a_finding_shown_after_another_answer_brings_that_answer_along(heart):
    _put(heart, "defect_kind", text="PDA", days_ago=30)
    _rules(heart, PDA_ROWS)
    assert _next(heart)["missing"] == ["cond_pda_character"]
    _save(heart, chief_complaint="x", cardio_answer="pda_character:صغيرة وصامتة")
    assert (_today(heart, "pda_character"), _today(heart, "defect_kind")) == ("صغيرة وصامتة", "PDA")
    assert _next(heart)["action"] == "discharge"
    # The next Save with both boxes as the page draws them keeps both.
    _save(heart, chief_complaint="x", m_defect_kind="PDA", m_pda_character="صغيرة وصامتة")
    assert (_today(heart, "pda_character"), _today(heart, "defect_kind")) == ("صغيرة وصامتة", "PDA")


def test_an_answer_the_parent_does_not_allow_is_not_written(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=30)
    _rules(heart, ASD_ROWS)
    _save(heart, chief_complaint="x", cardio_answer="pda_character:صغيرة وصامتة")
    assert _today(heart, "pda_character") is None and _today(heart, "defect_kind") is None


def test_the_handbook_tells_it(heart):
    from app.utils import handbook

    assert "إجاباتها بتظهر جوه الكارت نفسه" in repr(handbook.__dict__)
