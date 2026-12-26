"""«❤️ متابعة القلب» on the family's page — PARENTS_ONLINE_PLAN.md أ-١٢ (§3-ح-٣).

The owner: «طبيب القلب محتاج التنبيهات دي تبقى مع الاهل» — and, for the
warning signs, «إحنا هنكتبه كجايد … لو عايز يزود حاجة أو عايز ينقص حاجة».

Held here:

* off after an update; only a doctor who works the heart panel turns it on;
  the administrator can turn it off, not on;
* only a child with a defect on the heart panel gets it, and only while the
  panels part is on;
* the date shown is one a doctor gave (their own, or their answer to the
  suggestion) — the engine's suggestion alone is not; the tests come from
  the rule the doctor answered;
* the warning signs: the program's draft, every line with its CDC source,
  reaches no family; a saved draft does not either; approving needs the tick
  and the heart doctor (not the administrator); then the page carries the
  lines and who approved them; a newer approval retires the older; retiring
  takes them off;
* the family's cards are their own file, apart from the doctor's panels.
"""
import json
import re
from urllib.parse import urlparse
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402,F401

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_the_heart_follow_up_table import _put, _table, heart  # noqa: E402,F401
from tests.test_the_heart_rules_with_versions import _approve, _draft, _sets  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app", "data")
URL = "/panels/parents-card/cardiology"


def _sections(c, child="child"):
    from app.models import Patient
    from app.utils import parents_pages as pp
    with c["app"].app_context():
        body = pp.payload(c["db"].session.get(Patient, c["ids"][child]))
        return [s for s in body["sections"] if "القلب" in s["title"] or "الدكتور" in s["title"]]


def _on(c, who="doc"):
    return c["sign_in"](who).post(URL, data={"action": "on"})


def _today(c):
    from app.utils.clock import local_today
    with c["app"].app_context():
        return local_today()


def _save(c, lines, who="doc"):
    form = {"action": "draft", "n": str(len(lines))}
    for i, ln in enumerate(lines):
        for k, v in ln.items():
            form[f"{k}_{i}"] = v
    return c["sign_in"](who).post(URL, data=form)


def _texts(c):
    from app.models import ParentCardText
    with c["app"].app_context():
        return [(t.id, t.version, t.status) for t in ParentCardText.query.order_by(ParentCardText.version)]


# ------------------------------------------------------------ the switch
def test_off_after_an_update_and_only_the_heart_doctor_turns_it_on(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=10)
    assert _sections(heart) == []
    boss = heart["sign_in"]("boss")
    page = boss.get(URL).get_data(as_text=True)
    assert "data-parents-card-switch" in page and "data-parents-card-on" in page
    assert boss.post(URL, data={"action": "on"}).status_code == 403
    assert heart["sign_in"]("desk").get(URL).status_code in (302, 403)
    _on(heart)
    secs = _sections(heart)
    assert len(secs) == 1 and secs[0]["title"] == "❤️ متابعة القلب"
    # No date a doctor gave yet: the page says the clinic will tell them.
    assert secs[0]["rows"] == [] and "العيادة هتبلّغكم" in secs[0]["note"]
    from app.models import ActivityLog
    with heart["app"].app_context():
        assert ActivityLog.query.filter_by(action="parents_card_on").count() == 1
    boss.post(URL, data={"action": "off"})
    assert _sections(heart) == []


def test_only_a_child_with_a_defect_and_only_with_the_panels_part(heart):
    _on(heart)
    assert _sections(heart) == []  # no defect on the panel
    _put(heart, "defect_kind", text="ASD", days_ago=5)
    assert len(_sections(heart)) == 1
    from app.models import Setting
    with heart["app"].app_context():
        Setting.set("mod_enabled:panels", "0")
        heart["db"].session.commit()
    assert _sections(heart) == []


# ------------------------------------------------------------ the date
def test_the_date_is_the_doctors_never_the_suggestion_alone(heart):
    _on(heart)
    _put(heart, "defect_kind", text="ASD", days_ago=30)
    _table(heart, [{"defects": ["ASD"], "months": 12}])
    (sec,) = _sections(heart)
    assert sec["rows"] == []  # the table suggests; nobody confirmed it
    own = (_today(heart) + timedelta(days=90)).isoformat()
    _put(heart, "next_cardio_review", text=own, days_ago=0)
    (sec,) = _sections(heart)
    assert sec["rows"] == [["ميعاد مراجعة القلب الجاية", own]]
    assert sec["rows_en"] == [["Next heart review", own]]


def test_an_accepted_suggestion_shows_with_the_rules_tests(heart):
    _on(heart)
    _put(heart, "defect_kind", text="VSD", days_ago=20)
    _put(heart, "defect_size_mm", num=3, days_ago=20)
    _draft(heart, [{"defects": ["VSD"], "size_upto": 4, "every": 6, "unit": "month",
                    "test_TTE": "yes", "test_ECG": "maybe"}])
    _approve(heart, _sets(heart)[-1][0])
    heart["sign_in"]("doc").post(f"/visits/{heart['ids']['visit']}/cardio-followup",
                                 data={"action": "accept"})
    (sec,) = _sections(heart)
    assert sec["rows"][0][0] == "ميعاد مراجعة القلب الجاية"
    assert sec["rows"][1] == ["الفحوص المطلوبة", "إيكو على القلب، رسم قلب (لو احتاج)"]
    assert sec["rows_en"][1] == ["Tests to bring or do", "Echocardiogram, ECG (if needed)"]
    # ط-٦: the same day as data, for the page to lead with (pp-16)
    assert sec["spec"] == "cardiology" and not sec.get("warn")
    assert sec["nx"]["at"] and sec["nx"]["label"] == "ميعاد مراجعة القلب الجاية"
    assert sec["nx"]["tests"] == "إيكو على القلب، رسم قلب (لو احتاج)"
    assert sec["nx"]["tests_en"] == "Echocardiogram, ECG (if needed)"


# ------------------------------------------------------------ the warning signs
def test_the_draft_ships_with_sources_and_reaches_no_family(heart):
    data = json.load(open(os.path.join(DATA, "parents_cards.json"), encoding="utf-8"))
    draft = data["cardiology"]["draft"]
    assert data["cardiology"]["panel"] == "cardiology" and len(draft) >= 5
    for ln in draft:
        assert ln["ar"] and ln["en"] and ln["source"].startswith("CDC")
        assert all(u.startswith("https://www.cdc.gov/heart-defects/") for u in ln["url"].split(" · "))
    # The doctor's panels file holds nothing for the family.
    panels = open(os.path.join(DATA, "specialty_panels.json"), encoding="utf-8").read()
    assert "warn_title" not in panels and "parents_card" not in panels

    _on(heart)
    _put(heart, "defect_kind", text="VSD", days_ago=3)
    page = heart["sign_in"]("doc").get(URL).get_data(as_text=True)
    assert "data-parents-card-none" in page
    # The draft's links on the page point at the CDC itself (the host, exactly).
    hosts = {urlparse(u).hostname for u in re.findall(r'href="(https://[^"]+)"', page)}
    assert any(h == "www.cdc.gov" for h in hosts)
    assert draft[0]["ar"] in page and "data-parents-card-approve>" not in page
    assert len(_sections(heart)) == 1  # the date section only


def test_a_draft_is_approved_by_the_heart_doctor_with_the_tick(heart):
    _on(heart)
    _put(heart, "defect_kind", text="VSD", days_ago=3)
    _save(heart, [{"ar": "نهجان وقت الرضاعة", "en": "Breathless while feeding", "source": "CDC — VSD",
                   "url": "https://www.cdc.gov/heart-defects/about/ventricular-septal-defect.html"},
                  {"ar": "  ", "en": "dropped: no Arabic"},
                  {"ar": "سطر مشطوب", "drop": "1"},
                  {"ar": "عرق كتير", "url": "javascript:alert(1)"}], who="boss")
    (tid, v, st), = _texts(heart)
    assert (v, st) == (1, "draft")
    assert len(_sections(heart)) == 1  # a draft shows to nobody
    from app.models import ParentCardText
    with heart["app"].app_context():
        lines = heart["db"].session.get(ParentCardText, tid).lines
        assert [ln["ar"] for ln in lines] == ["نهجان وقت الرضاعة", "عرق كتير"]
        assert lines[1]["url"] == ""  # only https links are kept
    # The administrator wrote it but cannot approve it; the tick is required.
    assert heart["sign_in"]("boss").post(URL, data={"action": "approve", "id": tid, "checked": "1"}).status_code == 403
    heart["sign_in"]("doc").post(URL, data={"action": "approve", "id": tid})
    assert _texts(heart)[0][2] == "draft"
    heart["sign_in"]("doc").post(URL, data={"action": "approve", "id": tid, "checked": "1"})
    assert _texts(heart)[0][2] == "approved"
    date_sec, warn = _sections(heart)
    assert warn["rows"] == [["نهجان وقت الرضاعة"], ["عرق كتير"]]
    assert warn["spec"] == "cardiology" and warn["warn"] == 1
    assert date_sec["spec"] == "cardiology" and date_sec["nx"] is None  # no day given yet
    assert warn["rows_en"] == [["Breathless while feeding"], ["عرق كتير"]]
    assert warn["note"].startswith("اعتمدها ") and f"\u2066{_today(heart).isoformat()}\u2069" in warn["note"]

    # A second version retires the first; retiring it takes the lines off.
    _save(heart, [{"ar": "لون أزرق في الشفايف"}])
    tid2 = _texts(heart)[-1][0]
    heart["sign_in"]("doc").post(URL, data={"action": "approve", "id": tid2, "checked": "1"})
    assert [s for _, _, s in _texts(heart)] == ["retired", "approved"]
    assert _sections(heart)[1]["rows"] == [["لون أزرق في الشفايف"]]
    heart["sign_in"]("boss").post(URL, data={"action": "retire", "id": tid2})
    assert len(_sections(heart)) == 1
    from app.models import ActivityLog
    with heart["app"].app_context():
        got = {a.action for a in ActivityLog.query.filter(ActivityLog.action.like("parents_card_%"))}
        assert {"parents_card_draft", "parents_card_approved", "parents_card_retired"} <= got


def test_the_doors(heart):
    page = heart["sign_in"]("doc").get("/panels/cardio-followup").get_data(as_text=True)
    assert "data-to-parents-card" in page
    page = heart["sign_in"]("boss").get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-cards-door" in page and URL in page
    assert heart["sign_in"]("doc").get("/panels/parents-card/nothing").status_code == 404
