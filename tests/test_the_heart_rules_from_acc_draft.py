"""A draft from ACC 2026's figures — CARDIOLOGY_FOLLOWUP_PLAN.md ق-٤ج.

The rows are transcribed from Figures 2–11, each with its figure and page,
and saved only as a *draft* version: nothing is suggested until a heart
doctor approves it. Held here:

* every row is one the engine keeps as written (no answer the panel does not
  offer, no interval out of bounds) and names its figure;
* the button makes a draft, and only for whoever may write the rules;
* once approved, children down several of the figures' paths get what the
  figure says;
* the editor shows all of it, and saving the page as it stands keeps every
  row as it was.
"""
import os
import sys
from datetime import timedelta
from html.parser import HTMLParser

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _next, _put, heart  # noqa: E402,F401
from tests.test_the_heart_rules_from_acc_pathways import _born  # noqa: E402
from tests.test_the_heart_rules_with_versions import _approve, _sets  # noqa: E402


def _start(c, who="boss"):
    return c["sign_in"](who).post("/panels/cardio-followup/acc-draft", follow_redirects=True)


def _approved(c):
    _start(c)
    _approve(c, _sets(c)[-1][0])


def _kid(c, kind, state="مش مُصلح", subtype=None, days_ago=5, **finds):
    _put(c, "defect_kind", text=kind, days_ago=days_ago)
    _put(c, "defect_state", text=state, days_ago=days_ago)
    if subtype:
        code = {"ASD": "asd_subtype", "VSD": "vsd_subtype", "AVSD": "avsd_subtype"}[kind]
        _put(c, code, text=subtype, days_ago=days_ago)
    for code, text in finds.items():
        _put(c, code, text=text, days_ago=days_ago)


def test_every_row_is_kept_as_written_and_names_its_figure(heart):
    from app.utils import cardio_followup

    with heart["app"].app_context():
        got = cardio_followup.acc_draft()
        assert got["source"].startswith("ACC 2026") and "10.1016/j.jacc.2025.11.020" in got["source_ref"]
        assert len(got["rows"]) <= cardio_followup.MAX_ROWS
        for i, row in enumerate(got["rows"], start=1):
            kept = cardio_followup.clean(row)
            assert kept is not None, i
            for k, v in row.items():
                assert kept.get(k) == v, (i, k, v, kept.get(k))
            assert row["ref"].startswith("Fig "), i


def test_the_button_makes_a_draft_that_suggests_nothing(heart):
    _kid(heart, "PDA", pvd_concern="لأ", pda_character="صغيرة وصامتة")
    page = _start(heart).get_data(as_text=True)
    ((_, version, status),) = _sets(heart)
    assert status == "draft" and "ACC 2026" in page
    assert _next(heart) is None
    from app.models import CardioRuleSet

    with heart["app"].app_context():
        rs = CardioRuleSet.query.one()
        assert rs.source.startswith("ACC 2026") and len(rs.rows) == 57 and rs.notes


def test_only_whoever_writes_the_rules_may_start_it(heart):
    assert _start(heart, who="desk").status_code == 403
    assert _sets(heart) == []


def test_an_asd_toddler_is_seen_at_three_to_five_years_of_age(heart):
    from app.extensions import db
    from app.models import Patient
    from app.utils.cardio_followup import _add_months

    _born(heart, 24, 5)
    _kid(heart, "ASD", subtype="Secundum", pvd_concern="لأ", rv_dilation="لأ")
    _approved(heart)
    with heart["app"].app_context():
        dob = db.session.get(Patient, heart["ids"]["child"]).date_of_birth
    got = _next(heart)
    assert got["anchor"] == "birth" and got["rule"]["ref"] == "Fig 2, p. 3191"
    assert (got["due"], got["due_to"]) == (_add_months(dob, 36), _add_months(dob, 60))


def test_an_asd_without_its_rv_answer_stops_and_asks_for_it(heart):
    _born(heart, 24, 5)
    _kid(heart, "ASD", subtype="Secundum", pvd_concern="لأ")
    _approved(heart)
    got = _next(heart)
    assert got["due"] is None and got["missing"] == ["cond_rv_dilation"]


def test_a_significant_perimembranous_vsd_in_a_young_infant(heart):
    review = _born(heart, 2, 5)
    _kid(heart, "VSD", subtype="Perimembranous", lv_dilation="لأ", hemo_significant="نعم")
    _approved(heart)
    got = _next(heart)
    assert got["rule"]["ref"] == "Fig 6, p. 3195" and got["rule"]["unit"] == "week"
    assert (got["due"], got["due_to"]) == (review + timedelta(days=14), review + timedelta(days=28))


def test_a_small_silent_pda_is_discharged(heart):
    _kid(heart, "PDA", pvd_concern="لأ", pda_character="صغيرة وصامتة")
    _approved(heart)
    got = _next(heart)
    assert got["action"] == "discharge" and got["rule"]["ref"] == "Fig 8, p. 3198"


def test_a_complete_avsd_past_three_months_is_referred(heart):
    _born(heart, 5, 5)
    _kid(heart, "AVSD", subtype="Complete", pvd_concern="لأ")
    _approved(heart)
    got = _next(heart)
    assert got["action"] == "refer" and "٣–٦ شهور" in got["rule"]["note"]


def test_a_vsd_closed_by_surgery_three_weeks_ago(heart):
    from datetime import date

    on = date.today() - timedelta(days=21)
    _kid(heart, "VSD", state="اتصلح جراحة")
    _put(heart, "intervention_done_on", text=on.isoformat(), days_ago=5)
    _approved(heart)
    got = _next(heart)
    assert got["anchor"] == "repair" and got["rule"]["ref"] == "Fig 7, p. 3196"
    assert (got["due"], got["due_to"]) == (on + timedelta(days=14), on + timedelta(days=28))
    assert got["rule"]["tests"] == {"TTE": "yes", "ECG": "maybe", "CXR": "maybe"}


class _Form(HTMLParser):
    """The rule editor's form as a browser would send it, untouched."""

    def __init__(self):
        super().__init__()
        self.on = False
        self.data = []
        self.select = None
        self.text = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "form" and "data-cardio-followup" in a:
            self.on = True
        if not self.on:
            return
        if tag == "input" and a.get("name"):
            if a.get("type") == "checkbox":
                if "checked" in a:
                    self.data.append((a["name"], a.get("value", "on")))
            elif a.get("type") != "submit":
                self.data.append((a["name"], a.get("value", "")))
        elif tag == "select":
            self.select = [a["name"], None, None]
        elif tag == "textarea":
            self.text = [a["name"], ""]
        elif tag == "option" and self.select is not None:
            if self.select[2] is None:
                self.select[2] = a.get("value", "")
            if "selected" in a:
                self.select[1] = a.get("value", "")

    def handle_data(self, data):
        if self.text is not None:
            self.text[1] += data

    def handle_endtag(self, tag):
        if tag == "textarea" and self.text is not None:
            self.data.append(tuple(self.text))
            self.text = None
        if tag == "select" and self.select is not None:
            name, chosen, first = self.select
            self.data.append((name, chosen if chosen is not None else first))
            self.select = None
        if tag == "form" and self.on:
            self.on = False


def test_the_editor_shows_every_row_and_saving_it_as_is_keeps_them(heart):
    from werkzeug.datastructures import MultiDict

    from app.models import CardioRuleSet

    _start(heart)
    boss = heart["sign_in"]("boss")
    page = boss.get("/panels/cardio-followup").get_data(as_text=True)
    assert 'data-cardio-fu-row="56"' in page and "Fig 11, p. 3202" in page
    form = _Form()
    form.feed(page)
    data = MultiDict(form.data)
    data["source"] = "ACC 2026 — checked again"
    assert boss.post("/panels/cardio-followup", data=data).status_code == 302
    with heart["app"].app_context():
        first, again = CardioRuleSet.query.order_by(CardioRuleSet.version).all()
        assert again.rows == first.rows


def test_the_screen_has_the_button_and_the_handbook_tells_it(heart):
    from app.utils import handbook

    page = heart["sign_in"]("boss").get("/panels/cardio-followup").get_data(as_text=True)
    assert "data-cardio-acc-draft-start" in page
    assert "ابدأ مسودة من ACC 2026" in repr(handbook.__dict__)
