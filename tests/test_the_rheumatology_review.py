"""لوح الروماتيزم بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (٩ ديسمبر
٢٠٢٦): «JADAS-10، والعيادة تكتب جدول العين».

* **JADAS-10** as printed (Consolaro 2009; PMC13312513 Table 1 footnote):
  physician 0–10 + parent 0–10 + active joints cut to 10 + ESR normalised
  ((ESR − 20)/10, < 20 → 0, > 120 → 120). cJADAS-10 without the ESR. The
  state from the ACR 2021 cutoffs (Trincianti 2021, PMC8597164 Table 2), only
  for the categories they were made on.
* **The eye-check table is the clinic's**: nothing ships; the first row that
  matches the child sets the months; a row asking for something the file
  does not hold does not match; with no row the old single number works.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _number, _reading, specialty  # noqa: E402,F401


# ---------------------------------------------------------------- JADAS --
def test_the_published_sum():
    from app.utils import jadas

    assert jadas.work_out(3, 2, 4, 40) == {"jadas10": 11.0, "cjadas10": 9.0}
    assert jadas.work_out(3, 2, 14, 40)["jadas10"] == 17.0, "joints cut to 10"
    assert jadas.work_out(0, 0, 0, 12)["jadas10"] == 0.0, "ESR under 20 is 0"
    assert jadas.work_out(0, 0, 0, 150)["jadas10"] == 10.0, "ESR over 120 is 10"
    assert jadas.work_out(1.5, 0.5, 1, None) == {"jadas10": None, "cjadas10": 3.0}, "no ESR: cJADAS only"
    assert jadas.work_out(11, 2, 1, 30) == {"jadas10": None, "cjadas10": None}, "a global above 10 is no score"
    assert jadas.work_out(None, 2, 1, 30)["cjadas10"] is None


def test_the_acr_2021_states():
    from app.utils import jadas

    oligo, poly = "قليل المفاصل (مستمر)", "متعدد المفاصل RF سلبي"
    assert jadas.state(1.4, "jadas10", oligo) == "inactive"
    assert jadas.state(1.5, "jadas10", oligo) == "minimal"
    assert jadas.state(13, "jadas10", oligo) == "moderate"
    assert jadas.state(13.1, "jadas10", oligo) == "high"
    assert jadas.state(2.7, "jadas10", poly) == "inactive"
    assert jadas.state(17.5, "jadas10", poly) == "high"
    assert jadas.state(1.2, "cjadas10", oligo) == "minimal"
    assert jadas.state(2.5, "cjadas10", "قليل المفاصل (ممتد)") == "inactive", "extended oligo: the poly cutoffs"
    assert jadas.state(5, "jadas10", "جهازي") is None, "no cutoffs were made for it"
    assert jadas.state(5, "jadas10", None) is None


@pytest.fixture()
def rheum(specialty):
    from app.extensions import db
    from app.models import Setting, User

    with specialty["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, specialty["ids"]["doctor"]).specialty_panels = "rheumatology"
        db.session.commit()
    return specialty


def _rows(c):
    from app.models import Measurement

    with c["app"].app_context():
        return {m.code: (m.value_num if m.value_num is not None else m.value_text)
                for m in Measurement.query.filter_by(visit_id=c["ids"]["visit"])}


def _save(c, **boxes):
    url = f"/visits/{c['ids']['visit']}/record"
    data = {"chief_complaint": "متابعة", "specialty_panel": "rheumatology"}
    data.update({f"m_{k}": str(v) for k, v in boxes.items()})
    return c["sign_in"]("doc").post(url, data=data)


def test_the_visit_works_out_both_and_says_the_state(rheum):
    _save(rheum, jia_type="قليل المفاصل (مستمر)", md_global=3, parent_global=2, active_joints=4, esr_jadas=40,
          jadas10=99, cjadas10=99)
    rows = _rows(rheum)
    assert (rows["jadas10"], rows["cjadas10"]) == (11.0, 9.0), "what the page sent is not what is kept"
    page = rheum["sign_in"]("doc").get(f"/visits/{rheum['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-jadas-state="moderate"' in page and "قليل المفاصل" in page


def test_no_esr_keeps_the_typed_jadas_and_works_out_cjadas(rheum):
    _save(rheum, md_global=1, parent_global=1, active_joints=0, jadas10=4)
    rows = _rows(rheum)
    assert rows["cjadas10"] == 2.0 and rows["jadas10"] == 4


def test_a_category_without_cutoffs_says_so(rheum):
    _save(rheum, jia_type="جهازي", md_global=3, parent_global=2, active_joints=4, esr_jadas=40)
    page = rheum["sign_in"]("doc").get(f"/visits/{rheum['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-jadas-state=""' in page and "مفيش حالة" in page


# ----------------------------------------------------------- eye table --


def test_the_table_starts_empty_and_is_admin_only(rheum):
    with rheum["app"].app_context():
        from app.utils import eye_schedule
        assert eye_schedule.rows() == []
    admin = rheum["sign_in"]("boss")
    assert admin.get("/panels/eye-schedule").status_code == 200
    assert 'data-to-eye-schedule' in admin.get("/panels/alerts").get_data(as_text=True)
    assert rheum["sign_in"]("doc").get("/panels/eye-schedule").status_code in (302, 403)


def _child_dob(c, years):
    from app.extensions import db
    from app.models import Patient

    with c["app"].app_context():
        p = db.session.get(Patient, c["ids"]["child"])
        p.date_of_birth = date.today() - timedelta(days=int(years * 365.25))
        db.session.commit()


def _table(c, rows):
    form = {"n": str(len(rows))}
    for i, r in enumerate(rows):
        for k, v in r.items():
            if k == "types":
                form[f"types_{i}"] = v
            else:
                form[f"{k}_{i}"] = str(v)
    return c["sign_in"]("boss").post("/panels/eye-schedule", data=form)


def test_the_first_matching_row_sets_the_months(rheum):
    from app.utils import eye_schedule

    _child_dob(rheum, 8)
    _reading(rheum, "jia_type", text="قليل المفاصل (مستمر)", days_ago=300)
    _reading(rheum, "ana_status", text="إيجابي", days_ago=300)
    _reading(rheum, "jia_onset_date", text=(date.today() - timedelta(days=3 * 365)).isoformat(), days_ago=300)
    _table(rheum, [
        {"types": ["متعدد المفاصل RF سلبي"], "ana": "pos", "months": 2},
        {"types": ["قليل المفاصل (مستمر)", "متعدد المفاصل RF سلبي"], "ana": "pos", "onset_upto": 6, "years_upto": 4, "months": 3},
        {"months": 12},
    ])
    with rheum["app"].app_context():
        got = eye_schedule.months_for(rheum["ids"]["child"])
    assert got == {"months": 3, "row": 2}


def test_a_row_asking_for_what_the_file_lacks_does_not_match(rheum):
    from app.utils import eye_schedule

    _reading(rheum, "jia_type", text="قليل المفاصل (مستمر)", days_ago=10)
    _table(rheum, [{"ana": "pos", "months": 3}, {"years_upto": 4, "months": 4}, {"months": 12}])
    with rheum["app"].app_context():
        assert eye_schedule.months_for(rheum["ids"]["child"]) == {"months": 12, "row": 3}


def test_the_alert_reads_the_table_and_names_the_row(rheum):
    _reading(rheum, "uveitis_screen", text="سليم", days_ago=120)
    assert "uveitis_overdue" not in _fired(rheum, ["rheumatology"]), "no table, no number: silent"
    _table(rheum, [{"months": 3}])
    assert "uveitis_overdue" in _fired(rheum, ["rheumatology"]), "120 days is past 3 months"
    page = rheum["sign_in"]("doc").get(f"/visits/{rheum['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-schedule-row="1"' in page
    _table(rheum, [{"months": 6}])
    assert "uveitis_overdue" not in _fired(rheum, ["rheumatology"])


def test_with_no_row_the_old_single_number_still_works(rheum):
    _reading(rheum, "uveitis_screen", text="سليم", days_ago=120)
    _number(rheum, "rheumatology", "uveitis_overdue", 3)
    assert "uveitis_overdue" in _fired(rheum, ["rheumatology"])
    _table(rheum, [{"ana": "pos", "months": 6}])
    assert "uveitis_overdue" in _fired(rheum, ["rheumatology"]), "the row does not match: the number stands"


def test_a_row_without_months_is_not_kept_and_rows_can_be_dropped(rheum):
    from app.utils import eye_schedule

    _table(rheum, [{"ana": "pos"}, {"months": 6}, {"months": 12}])
    with rheum["app"].app_context():
        assert [r["months"] for r in eye_schedule.rows()] == [6, 12]
    _table(rheum, [{"months": 6, "drop": 1}, {"months": 12}])
    with rheum["app"].app_context():
        assert [r["months"] for r in eye_schedule.rows()] == [12]
