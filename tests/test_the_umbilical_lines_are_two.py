"""القساطر السُّرية زي الـ GAHAR — صاحب البرنامج، ١٢ ديسمبر ٢٠٢٦:
«اشتغل زي ال GAHAR».

`CSS.03` (ب) بيسمّي القسطرة **الشريانية** عالية الخطورة بالاسم، والسُّرّية
كانت نوع واحد — فالشريان السُّرّي (UAC) كان بيعدّي من غير ما حد يطلب
ملصقه. دلوقتي:

* الوريد السُّرّي والشريان السُّرّي نوعين، والشرياني عالي الخطورة.
* «سُرّية» القديمة ما بتتخمّنش: بتتعامل عالية الخطورة لحد ما حد يحدّد.
* مكان الطرف بعد الأشعة بيتكتب (دليل ٤: الإدارة والاستخدام في الملف).
* خريطة القساطر على لوحة القسم (د: خرايط القساطر في التسليم).
* مدة كل نوع رقم المستشفى (حزم IPC)، مش رقم البرنامج.
* وCLABSI بيعدّ أيام الاتنين، زي ما كان بيعدّ «سُرّية».
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


@pytest.fixture()
def nicu(clinic):
    from app.models import Patient, Setting
    from app.models.place import Bed, Space, Unit
    from app.utils import beds as place

    with clinic["app"].app_context():
        for module in ("observations", "beds", "nicu"):
            Setting.set(f"mod_enabled:{module}", "1")
        unit = Unit(name="الحضّانات", kind="nicu")
        clinic["db"].session.add(unit)
        clinic["db"].session.flush()
        space = Space(unit_id=unit.id, name="الصالة", kind="bay")
        clinic["db"].session.add(space)
        clinic["db"].session.flush()
        bed = Bed(space_id=space.id, name="ح١", kind="incubator")
        clinic["db"].session.add(bed)
        clinic["db"].session.flush()
        stay = place.admit(clinic["db"].session.get(Patient, clinic["ids"]["child"]), bed)
        clinic["db"].session.commit()
        clinic["stay"] = stay.id
    return clinic


def _line(env, kind, days_ago=0, **fields):
    from app.models import Admission, Line, User
    from app.utils import lines

    with env["app"].app_context():
        stay = env["db"].session.get(Admission, env["stay"])
        doc = env["db"].session.get(User, env["ids"]["doctor"])
        row = lines.insert(stay.patient, kind, user=doc, admission=stay,
                           at=datetime.utcnow() - timedelta(days=days_ago), **fields)
        env["db"].session.commit()
        return row.id


def _legacy_umbilical(env):
    """صف «سُرّية» زي اللي اتسجّل قبل التقسيم — مكتوب مباشرة، لأن «ركّب»
    ما بقاش بيقبله."""
    from app.models import Admission, Line

    with env["app"].app_context():
        stay = env["db"].session.get(Admission, env["stay"])
        row = Line(patient_id=stay.patient_id, admission_id=stay.id, kind="umbilical")
        env["db"].session.add(row)
        env["db"].session.commit()
        return row.id


def _get(env, lid):
    from app.models import Line

    return env["db"].session.get(Line, lid)


def test_the_arterial_one_is_high_risk_and_the_venous_one_is_not(nicu):
    uac = _line(nicu, "umbilical_arterial")
    uvc = _line(nicu, "umbilical_venous")
    with nicu["app"].app_context():
        assert _get(nicu, uac).high_risk
        assert not _get(nicu, uvc).high_risk


def test_the_book_s_own_three_are_left_as_the_book_wrote_them():
    from app.models import LINE_HIGH_RISK, LINE_RISKY

    assert LINE_HIGH_RISK == ("arterial", "epidural", "intrathecal")
    assert set(LINE_HIGH_RISK) < set(LINE_RISKY)
    assert "umbilical_arterial" in LINE_RISKY


def test_an_unlabelled_uac_is_on_the_watch_list(nicu):
    from app.utils import lines

    uac = _line(nicu, "umbilical_arterial")
    with nicu["app"].app_context():
        assert uac in [r.id for r in lines.unlabelled_high_risk()]
    body = nicu["sign_in"]("boss").get("/beds/watch").get_data(as_text=True)
    assert f'data-line-unlabelled="{uac}"' in body


def test_a_new_line_cannot_be_the_old_unsided_kind(nicu):
    from app.models import Admission
    from app.utils import lines

    with nicu["app"].app_context():
        stay = nicu["db"].session.get(Admission, nicu["stay"])
        with pytest.raises(ValueError):
            lines.insert(stay.patient, "umbilical", admission=stay)
    body = nicu["sign_in"]("boss").get(f"/beds/admission/{nicu['stay']}").get_data(as_text=True)
    assert 'value="umbilical_venous"' in body and 'value="umbilical_arterial"' in body
    assert 'value="umbilical"' not in body


def test_an_old_umbilical_is_treated_high_risk_until_someone_says(nicu):
    lid = _legacy_umbilical(nicu)
    with nicu["app"].app_context():
        assert _get(nicu, lid).high_risk and _get(nicu, lid).side_unknown
    boss = nicu["sign_in"]("boss")
    body = boss.get(f"/beds/admission/{nicu['stay']}").get_data(as_text=True)
    assert f'data-side-unknown="{lid}"' in body

    boss.post(f"/beds/line/{lid}/side", data={"side": "venous"})
    from app.models import ActivityLog

    with nicu["app"].app_context():
        row = _get(nicu, lid)
        assert row.kind == "umbilical_venous" and not row.high_risk
        assert ActivityLog.query.filter_by(action="line.side", entity_id=lid).count() == 1


def test_a_known_kind_is_not_changed_from_the_side_buttons(nicu):
    uac = _line(nicu, "umbilical_arterial")
    nicu["sign_in"]("boss").post(f"/beds/line/{uac}/side", data={"side": "venous"})
    with nicu["app"].app_context():
        assert _get(nicu, uac).kind == "umbilical_arterial"


def test_the_tip_is_written_at_insertion_or_after_the_x_ray(nicu):
    a = _line(nicu, "umbilical_venous", tip="T9")
    b = _line(nicu, "umbilical_arterial")
    nicu["sign_in"]("boss").post(f"/beds/line/{b}/tip", data={"tip": "T7"})
    with nicu["app"].app_context():
        assert _get(nicu, a).tip == "T9"
        assert _get(nicu, b).tip == "T7"


def test_the_board_carries_the_catheter_map_for_handover(nicu):
    _line(nicu, "umbilical_arterial", days_ago=3, tip="T7")
    body = nicu["sign_in"]("boss").get("/nicu/").get_data(as_text=True)
    assert 'data-board-line="umbilical_arterial"' in body
    assert "data-board-line-unlabelled" in body
    assert "T7" in body


def test_no_hospital_number_no_dwell_alert(nicu):
    from app.utils import lines

    _line(nicu, "umbilical_venous", days_ago=30)
    with nicu["app"].app_context():
        assert lines.policy() == {}
        assert lines.over_policy() == []


def test_the_hospital_s_number_raises_it(nicu):
    from app.models import ActivityLog
    from app.utils import lines
    from app.utils.request_cache import forget

    old = _line(nicu, "umbilical_venous", days_ago=8)
    young = _line(nicu, "umbilical_venous", days_ago=2)
    boss = nicu["sign_in"]("boss")
    assert boss.post("/beds/lines/policy", data={"umbilical_venous": "7"}).status_code == 302
    with nicu["app"].app_context():
        forget()
        assert lines.policy() == {"umbilical_venous": 7}
        assert [r.id for r in lines.over_policy()] == [old]
        assert young not in [r.id for r in lines.over_policy()]
        log = ActivityLog.query.filter_by(action="line.policy").one()
        assert "umbilical_venous:-→7" in log.detail
    assert f'data-line-over="{old}"' in boss.get("/beds/watch").get_data(as_text=True)
    assert f'data-over-policy="{old}"' in boss.get(f"/beds/admission/{nicu['stay']}").get_data(as_text=True)


def test_only_an_admin_writes_the_policy(nicu):
    doc = nicu["sign_in"]("doc")
    assert doc.get("/beds/lines/policy").status_code in (200, 403)
    assert doc.post("/beds/lines/policy", data={"central": "5"}).status_code == 403


def test_a_bad_number_is_refused(nicu):
    from app.utils import lines
    from app.utils.request_cache import forget

    nicu["sign_in"]("boss").post("/beds/lines/policy", data={"central": "-4"})
    with nicu["app"].app_context():
        forget()
        assert lines.policy() == {}


def test_clabsi_counts_both_umbilical_lines():
    from app.models.ipc_program import DEVICE_LINES

    for kind in ("central", "umbilical", "umbilical_venous", "umbilical_arterial"):
        assert kind in DEVICE_LINES["clabsi"]


def test_every_line_kind_has_a_name_in_both_languages():
    import json

    from app.models import LINE_KINDS

    for lang in ("ar", "en"):
        d = json.load(open(f"app/i18n/locales/{lang}.json", encoding="utf-8"))
        for kind in LINE_KINDS:
            assert d["lines"].get(f"kind_{kind}"), (lang, kind)


def test_the_policy_screen_has_a_door_and_a_handbook_line():
    from app.utils import handbook, settings_doors

    assert "beds.line_policy" in settings_doors.in_a_door()
    text = repr(handbook.SECTIONS if hasattr(handbook, "SECTIONS") else vars(handbook))
    assert "UAC" in text
