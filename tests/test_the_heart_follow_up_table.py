"""The next heart review for ASD / VSD / PDA / AVSD — the clinic's table,
the doctor's own date, and the program reminds.

The owner, 10 Dec 2026: «العيادة هي التي تحدد فترات المتابعة، والبرنامج
يتولى التذكير فقط … يحسب موعد الزيارة القادمة، يعرض المتأخر من المتابعات،
يسمح بتعديل الموعد حسب تقييم الطبيب … حسب حجم الفتحة، والأعراض».

What is held:

* the program ships no row, and the table is the administrator's;
* the first matching row (defect, size, symptoms at the last review) sets the
  months after the last heart review;
* a row asking about what the file lacks does not match;
* symptoms are read from the last review only — an old «yes» is not today's;
* the doctor's own date, written at or after the last review, wins;
* the live alert fires once the date has gone by and says where it came
  from; nothing on file, or no row: silent;
* the visit shows the card with the date and its basis;
* (ق-١, 19 Dec 2026) a row may name subtypes and then matches only a child
  whose subtype the doctor wrote; a child the doctor marked complex or
  excluded gets no date from the table — the doctor's own date still works —
  and a table written before either existed reads as it always did.
"""
import os
import sys
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, specialty  # noqa: E402,F401


@pytest.fixture()
def heart(specialty):
    from app.extensions import db
    from app.models import Setting, User

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "cardiology"
        db.session.commit()
    return specialty


def _put(c, code, text=None, num=None, days_ago=0):
    from app.models import Measurement

    with c["app"].app_context():
        c["db"].session.add(Measurement(
            patient_id=c["ids"]["child"], code=code, panel="cardiology",
            value_text=text, value_num=num,
            recorded_at=datetime.utcnow() - timedelta(days=days_ago)))
        c["db"].session.commit()


def _form(rows, **extra):
    form = {"n": str(len(rows))}
    for i, r in enumerate(rows):
        for k, v in r.items():
            form[f"{k}_{i}"] = v if k in ("defects", "subtypes") else str(v)
    form.update(extra)
    return form


def _table(c, rows):
    """The old, unversioned table as a clinic saved it before ق-٤ — it keeps
    working exactly so until a rule set is approved (the screen now writes
    drafts: tests/test_the_heart_rules_with_versions.py)."""
    from app.utils import cardio_followup

    with c["app"].app_context():
        cardio_followup.set_rows(rows)
        c["db"].session.commit()


def _next(c):
    from app.utils import cardio_followup

    with c["app"].app_context():
        return cardio_followup.next_for(c["ids"]["child"])


def test_no_row_ships_and_the_table_is_the_administrators(heart):
    from app.utils import cardio_followup

    with heart["app"].app_context():
        assert cardio_followup.rows() == []
    admin = heart["sign_in"]("boss")
    page = admin.get("/panels/cardio-followup")
    assert page.status_code == 200
    assert "data-cardio-followup-empty" in page.get_data(as_text=True)
    assert "data-to-cardio-followup" in admin.get("/panels/alerts").get_data(as_text=True)
    # Since ق-٤ the heart doctor opens it too (to approve the rules);
    # nobody else does.
    assert heart["sign_in"]("doc").get("/panels/cardio-followup").status_code == 200
    resp = heart["sign_in"]("desk").post("/panels/cardio-followup",
                                         data=_form([{"months": 6}], source="x"))
    assert resp.status_code in (302, 403, 404)
    with heart["app"].app_context():
        from app.models import CardioRuleSet
        assert cardio_followup.rows() == [] and CardioRuleSet.query.count() == 0


def test_the_first_matching_row_sets_the_months(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=40)
    _put(heart, "defect_size_mm", num=3.5, days_ago=40)
    _put(heart, "sym_breathless", text="لأ", days_ago=40)
    _table(heart, [
        {"defects": ["ASD"], "months": 2},
        {"defects": ["VSD", "PDA"], "size_upto": 4, "symptoms": "none", "months": 6},
        {"months": 12},
    ])
    got = _next(heart)
    assert (got["by"], got["row"], got["months"]) == ("table", 2, 6)
    last = got["last"]
    from app.utils.vaccines import add_months

    assert got["due"] == add_months(last, 6)


def test_symptoms_are_read_from_the_last_review_only(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=200)
    _put(heart, "sym_breathless", text="نعم", days_ago=200)
    _put(heart, "sym_breathless", text="لأ", days_ago=10)
    _table(heart, [{"symptoms": "some", "months": 1}, {"symptoms": "none", "months": 9}])
    assert _next(heart)["row"] == 2
    _put(heart, "sym_feed_sweat", text="نعم", days_ago=10)
    assert _next(heart)["row"] == 1


def test_a_row_asking_for_what_the_file_lacks_does_not_match(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=10)
    _table(heart, [{"size_above": 8, "months": 3}, {"symptoms": "none", "months": 4},
                   {"defects": ["ASD"], "months": 12}])
    assert _next(heart)["row"] == 3


def test_the_doctors_own_date_wins_and_an_old_one_does_not(heart):
    _put(heart, "defect_kind", text="PDA", days_ago=30)
    _table(heart, [{"months": 12}])
    from app.utils.clock import local_today

    with heart["app"].app_context():
        own = (local_today() + timedelta(days=20)).isoformat()
    _put(heart, "next_cardio_review", text=own, days_ago=30)
    got = _next(heart)
    assert got["by"] == "doctor" and got["due"].isoformat() == own
    # A newer review without a date from the doctor: back to the table.
    _put(heart, "murmur_grade", text="2/6", days_ago=5)
    assert _next(heart)["by"] == "table"


def test_the_alert_fires_once_the_date_has_gone_by(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=120)
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"]), "no table: silent"
    _table(heart, [{"defects": ["VSD"], "months": 1}])
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"]), "no row for an ASD: silent"
    _table(heart, [{"defects": ["ASD"], "months": 3}])
    assert "cardio_fu_late" in _fired(heart, ["cardiology"]), "120 days is past 3 months"
    _table(heart, [{"defects": ["ASD"], "months": 6}])
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"])


def test_the_save_is_logged_and_bad_rows_are_dropped(heart):
    from app.models import ActivityLog, CardioRuleSet

    heart["sign_in"]("boss").post("/panels/cardio-followup", data=_form(
        [{"defects": ["VSD", "XYZ"], "months": 6}, {"size_upto": 3}, {"months": "abc"}],
        source="ACC 2026"))
    with heart["app"].app_context():
        rs = CardioRuleSet.query.one()
        assert rs.rows == [{"defects": ["VSD"], "symptoms": "any", "months": 6.0}]
        log = ActivityLog.query.filter_by(action="cardio_rules_draft").first()
        assert log is not None and "VSD" in log.detail
    form = _form([{"months": 6, "defects": ["VSD"], "drop": "1"}], source="ACC 2026")
    heart["sign_in"]("boss").post("/panels/cardio-followup", data=form)
    with heart["app"].app_context():
        newest = CardioRuleSet.query.order_by(CardioRuleSet.version.desc()).first()
        assert newest.version == 2 and newest.rows == []


def test_the_visit_shows_the_card_and_its_basis(heart):
    _put(heart, "defect_kind", text="VSD", days_ago=100)
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next" in page and "data-cardio-next-no-table" in page
    _table(heart, [{"defects": ["VSD"], "months": 3}])
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-cardio-next="table"' in page
    assert "data-cardio-next-late" in page
    assert "سطر 1" in page


def test_no_defect_on_file_is_no_row_and_no_card(heart):
    # Kawasaki or an arrhythmia: the panel is filled, no ASD/VSD/PDA/AVSD.
    _put(heart, "murmur_grade", text="2/6", days_ago=400)
    _table(heart, [{"months": 12}])
    assert _next(heart) is None
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"])
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next" not in page


def test_an_echo_number_from_a_study_does_not_restart_the_interval(heart):
    from app.utils.clock import local_today

    _put(heart, "defect_kind", text="VSD", days_ago=30)
    with heart["app"].app_context():
        own = (local_today() + timedelta(days=60)).isoformat()
    _put(heart, "next_cardio_review", text=own, days_ago=30)
    _put(heart, "ef_pct", num=65, days_ago=3)      # pulled in from an echo
    got = _next(heart)
    assert got["by"] == "doctor" and got["due"].isoformat() == own


def test_a_months_typo_is_not_kept(heart):
    from app.utils import cardio_followup

    _table(heart, [{"months": 100000}, {"months": "inf"}, {"months": 6}])
    with heart["app"].app_context():
        assert [r["months"] for r in cardio_followup.rows()] == [6.0]


# ------------------------------------------ subtypes and the complex child
def test_the_panel_offers_each_defects_own_subtypes(heart):
    from app.utils import cardio_followup, panels

    with heart["app"].app_context():
        by = {f["code"]: f for f in panels.panel("cardiology")["fields"]}
        subs = cardio_followup.subtypes()
    assert subs["ASD"] == ["Secundum", "Primum", "Sinus venosus", "Coronary sinus"]
    assert "Perimembranous" in subs["VSD"] and "Complete" in subs["AVSD"]
    assert by["asd_subtype"]["show_if"] == {"code": "defect_kind", "in": ["ASD"]}
    assert by["vsd_subtype"]["show_if"]["in"] == ["VSD"]
    assert "lesion_scope" in by and len(by["lesion_scope"]["options"]) == 3
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-show-if="defect_kind"' in page and "Sinus venosus" in page


def test_a_row_for_a_subtype_matches_only_that_subtype(heart):
    _put(heart, "defect_kind", text="ASD", days_ago=40)
    _table(heart, [{"defects": ["ASD"], "subtypes": ["Primum"], "months": 3},
                   {"defects": ["ASD"], "months": 12}])
    # No subtype written: the subtype row asks what the file lacks.
    assert _next(heart)["row"] == 2
    _put(heart, "asd_subtype", text="Secundum", days_ago=40)
    assert _next(heart)["row"] == 2
    _put(heart, "asd_subtype", text="Primum", days_ago=20)
    got = _next(heart)
    assert got["row"] == 1 and got["facts"]["subtype"] == "Primum"


def test_a_subtype_of_another_defect_is_not_read(heart):
    # A VSD child with an old ASD subtype in the file: the VSD row is
    # judged on the VSD subtype only.
    _put(heart, "asd_subtype", text="Primum", days_ago=50)
    _put(heart, "defect_kind", text="VSD", days_ago=40)
    _table(heart, [{"subtypes": ["Primum"], "months": 3}, {"months": 9}])
    got = _next(heart)
    assert got["facts"]["subtype"] is None and got["row"] == 2


def test_a_complex_child_gets_no_date_from_the_table(heart):
    from app.utils.clock import local_today

    _put(heart, "defect_kind", text="VSD", days_ago=200)
    _table(heart, [{"defects": ["VSD"], "months": 3}])
    assert _next(heart)["by"] == "table"
    _put(heart, "lesion_scope", text="مركبة (جزء من عيب أكبر)", days_ago=10)
    assert _next(heart) is None
    assert "cardio_fu_late" not in _fired(heart, ["cardiology"])
    page = heart["sign_in"]("doc").get(f"/visits/{heart['ids']['visit']}/record").get_data(as_text=True)
    assert "data-cardio-next-excluded" in page and "مركبة" in page
    # The doctor's own date still works for them.
    with heart["app"].app_context():
        own = (local_today() + timedelta(days=30)).isoformat()
    _put(heart, "next_cardio_review", text=own, days_ago=0)
    got = _next(heart)
    assert got["by"] == "doctor" and got["due"].isoformat() == own


def test_marked_isolated_again_the_table_comes_back(heart):
    _put(heart, "defect_kind", text="PDA", days_ago=100)
    _put(heart, "lesion_scope", text="مستبعدة من متابعة الفتحة المعزولة", days_ago=90)
    _table(heart, [{"defects": ["PDA"], "months": 6}])
    assert _next(heart) is None
    _put(heart, "lesion_scope", text="معزولة", days_ago=80)
    assert _next(heart)["by"] == "table"


def test_subtypes_are_kept_from_the_list_only_and_old_rows_read_the_same(heart):
    from app.models import Setting
    from app.utils import cardio_followup

    _table(heart, [{"defects": ["VSD"], "subtypes": ["Perimembranous", "made-up"], "months": 6}])
    with heart["app"].app_context():
        assert cardio_followup.rows()[0]["subtypes"] == ["Perimembranous"]
        # A table saved before subtypes existed.
        Setting.set("cardio_followup_schedule", '[{"defects": ["VSD"], "symptoms": "any", "months": 4}]')
        heart["db"].session.commit()
    _put(heart, "defect_kind", text="VSD", days_ago=10)
    _put(heart, "vsd_subtype", text="Muscular", days_ago=10)
    assert _next(heart)["months"] == 4
    page = heart["sign_in"]("boss").get("/panels/cardio-followup").get_data(as_text=True)
    assert "data-cardio-fu-subtypes" in page and "Coronary sinus" in page
