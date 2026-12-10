"""The child's operations and the post-operative day — the surgery review,
10 Dec 2026 (SPECIALTY_REVIEW_PLAN «جراحة الأطفال»).

The owner: «Operation Date, Operation Name, Operation Type, Hospital /
Surgeon, Postoperative Day (يُحسب تلقائياً) … العملية يوم 1 ديسمبر،
والزيارة يوم 5 ديسمبر = POD 4 … ونسمح بتسجيل أكثر من عملية للطفل».

What is held:

* POD 0 is the day of the operation, and before it there is none;
* several operations per child, newest first, each with its own POD;
* saving the surgery panel fills «اليوم بعد العملية» from the latest one on
  or before the visit's date — and with none a typed figure stays;
* a date in the future, no name or no date is refused; edits and deletes
  are logged;
* a case done in the hospital's own theatre is read beside them;
* the doors: the child's file and the surgery panel open the screen, and the
  screen goes back to the visit it came from.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401


def test_pod_zero_is_the_day_of_the_operation():
    from app.utils.surgeries import pod

    assert pod(date(2026, 12, 1), date(2026, 12, 5)) == 4
    assert pod(date(2026, 12, 5), date(2026, 12, 5)) == 0
    assert pod(date(2026, 12, 6), date(2026, 12, 5)) is None
    assert pod(None, date(2026, 12, 5)) is None


def _setup(c):
    from app.extensions import db
    from app.models import User

    with c["app"].app_context():
        db.session.get(User, c["ids"]["doctor"]).specialty_panels = "surgery"
        db.session.commit()


def _visit_date(c):
    from app.models import Visit

    with c["app"].app_context():
        return c["db"].session.get(Visit, c["ids"]["visit"]).visit_date


def _add(c, days_before_visit, name, **extra):
    when = _visit_date(c) - timedelta(days=days_before_visit)
    data = {"op_date": when.isoformat(), "name": name}
    data.update(extra)
    return c["sign_in"]("doc").post(f"/patients/{c['ids']['child']}/surgeries",
                                    data=data)


def _pod_on_record(c):
    from app.models import Measurement

    with c["app"].app_context():
        row = Measurement.query.filter_by(visit_id=c["ids"]["visit"],
                                          code="post_op_day").first()
        return row and row.value_num


def test_several_operations_newest_first_each_with_its_pod(specialty):
    from app.utils import surgeries

    _add(specialty, 30, "إصلاح فتق أربي", op_type="منظار",
         hospital="مستشفى الأطفال", surgeon="د. سامي")
    _add(specialty, 4, "استئصال الزائدة", op_type="طارئة")
    with specialty["app"].app_context():
        rows = surgeries.operations(specialty["ids"]["child"],
                                    _visit_date(specialty))
    assert [(r["name"], r["pod"]) for r in rows] == [
        ("استئصال الزائدة", 4), ("إصلاح فتق أربي", 30)]
    assert rows[1]["hospital"] == "مستشفى الأطفال" and rows[1]["surgeon"] == "د. سامي"


def test_saving_the_panel_fills_the_post_op_day(specialty):
    _setup(specialty)
    _add(specialty, 30, "إصلاح فتق أربي")
    _add(specialty, 4, "استئصال الزائدة")
    specialty["sign_in"]("doc").post(
        f"/visits/{specialty['ids']['visit']}/record",
        data={"m_post_op_day": "", "m_wound_status": "ملتئم"})
    assert _pod_on_record(specialty) == 4, "an empty box gets the worked-out day"


def test_a_figure_the_doctor_typed_is_not_overwritten(specialty):
    # Code review, 10 Dec: an old recorded operation must not turn the POD of
    # an operation done elsewhere (not recorded yet) into its own age.
    _setup(specialty)
    _add(specialty, 700, "إصلاح فتق أربي")
    doc = specialty["sign_in"]("doc")
    url = f"/visits/{specialty['ids']['visit']}/record"
    doc.post(url, data={"m_post_op_day": "3"})
    assert _pod_on_record(specialty) == 3
    doc.post(url, data={"m_post_op_day": "3"})
    assert _pod_on_record(specialty) == 3, "a re-save keeps it"


def test_a_delete_without_a_row_is_refused(specialty):
    _setup(specialty)
    resp = specialty["sign_in"]("doc").post(f"/patients/{specialty['ids']['child']}/surgeries",
                                            data={"action": "delete"})
    assert resp.status_code == 400


def test_without_an_operation_the_typed_figure_stays(specialty):
    _setup(specialty)
    specialty["sign_in"]("doc").post(
        f"/visits/{specialty['ids']['visit']}/record", data={"m_post_op_day": "3"})
    assert _pod_on_record(specialty) == 3


def test_the_future_no_name_and_no_date_are_refused(specialty):
    from app.models import PatientSurgery

    doc = specialty["sign_in"]("doc")
    url = f"/patients/{specialty['ids']['child']}/surgeries"
    tomorrow = (_visit_date(specialty) + timedelta(days=30)).isoformat()
    for data in ({"op_date": tomorrow, "name": "x"},
                 {"op_date": "2026-01-01", "name": " "},
                 {"op_date": "", "name": "x"},
                 {"op_date": "bad", "name": "x"}):
        doc.post(url, data=data)
    with specialty["app"].app_context():
        assert PatientSurgery.query.count() == 0


def test_edit_and_delete_are_logged(specialty):
    from app.models import ActivityLog, PatientSurgery

    _add(specialty, 10, "ختان")
    with specialty["app"].app_context():
        sid = PatientSurgery.query.one().id
    doc = specialty["sign_in"]("doc")
    url = f"/patients/{specialty['ids']['child']}/surgeries"
    when = (_visit_date(specialty) - timedelta(days=9)).isoformat()
    doc.post(url, data={"surgery_id": sid, "op_date": when, "name": "ختان (تعديل)"})
    with specialty["app"].app_context():
        assert PatientSurgery.query.one().name == "ختان (تعديل)"
    doc.post(url, data={"surgery_id": sid, "action": "delete"})
    with specialty["app"].app_context():
        assert PatientSurgery.query.count() == 0
        details = [a.detail for a in ActivityLog.query.filter_by(
            action="patient.surgery").order_by(ActivityLog.id).all()]
    assert details[0].startswith("new: ")
    assert "→" in details[1] and details[2].startswith("deleted: ")


def test_a_theatre_case_is_read_beside_them(specialty):
    from app.extensions import db
    from app.models import Operation, Setting, Theatre
    from app.utils import surgeries
    from app.utils.request_cache import forget

    day = _visit_date(specialty)
    with specialty["app"].app_context():
        Setting.set("mod_enabled:theatres", "1")
        room = Theatre(name="غرفة ١")
        db.session.add(room)
        db.session.flush()
        db.session.add(Operation(patient_id=specialty["ids"]["child"], theatre_id=room.id,
                                 on_date=day - timedelta(days=2),
                                 procedure="تثبيت كسر", status="done"))
        db.session.add(Operation(patient_id=specialty["ids"]["child"], theatre_id=room.id,
                                 on_date=day + timedelta(days=5),
                                 procedure="مجدولة", status="scheduled"))
        db.session.commit()
        forget()
        rows = surgeries.operations(specialty["ids"]["child"], day)
    assert [(r["name"], r["pod"], r["from_theatre"], r["op_type"]) for r in rows] == [
        ("تثبيت كسر", 2, True, "")]
    # Theatres switched off: a hospital part, not shown (CLAUDE.md).
    with specialty["app"].app_context():
        Setting.set("mod_enabled:theatres", "0")
        db.session.commit()
        forget()
        assert surgeries.operations(specialty["ids"]["child"], day) == []


def test_the_doors(specialty):
    _setup(specialty)
    _add(specialty, 4, "استئصال الزائدة")
    doc = specialty["sign_in"]("doc")
    visit = doc.get(f"/visits/{specialty['ids']['visit']}/record").get_data(as_text=True)
    assert 'data-surgeries-visit="1"' in visit
    assert 'data-pod-latest="4"' in visit
    assert "data-to-surgeries" in visit
    file_page = doc.get(f"/patients/{specialty['ids']['child']}").get_data(as_text=True)
    assert "data-to-surgeries-file" in file_page
    back = f"/visits/{specialty['ids']['visit']}/record"
    screen = doc.get(f"/patients/{specialty['ids']['child']}/surgeries?next={back}") \
        .get_data(as_text=True)
    assert 'data-surgeries-list="1"' in screen
    assert f'href="{back}"' in screen and "data-surgeries-back" in screen
    assert 'data-pod="4"' in screen
    # An outside address is not followed.
    other = doc.get(f"/patients/{specialty['ids']['child']}/surgeries?next=//evil.example") \
        .get_data(as_text=True)
    assert "evil.example" not in other


def test_reception_cannot_open_it(specialty):
    resp = specialty["sign_in"]("desk").get(
        f"/patients/{specialty['ids']['child']}/surgeries")
    assert resp.status_code in (302, 403)
