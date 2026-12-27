"""«الإعدادات الطبية» للمدير الطبي — SETTINGS_PLAN.md إ-٣.

* الدكتور العادي زي ما هو: الشاشات الطبية للمدير بس؛
* اللي اتدّاله «الإعدادات الطبية» بيفتح الحدود ونص الموافقة والشاشات
  الطبية، ومش بيفتح شاشة الإعدادات الكبيرة ولا أبوابها ولا البيانات؛
* الحفظ بيكتب الحدود والموافقة بس، وبيتسجّل في سجل النشاط بالقيمة القديمة
  والجديدة (إ-٤)؛
* شاشة الإعدادات الكبيرة لسه بتحفظ الحدود زي ما كانت؛
* ليها باب في القايمة الجانبية وسطر في الدليل.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

RULE = "triage_spo2_urgent"


@pytest.fixture()
def director(clinic):
    from app.models import User, UserCapability

    with clinic["app"].app_context():
        u = User(username="meddir", full_name="المدير الطبي", role="doctor", is_active=True)
        u.set_password("secret")
        clinic["db"].session.add(u)
        clinic["db"].session.flush()
        clinic["db"].session.add(UserCapability(user_id=u.id, capability="medical_settings",
                                                granted_by=clinic["ids"]["admin"]))
        clinic["db"].session.commit()
    return clinic


MEDICAL = ("/settings/medical", "/prescriptions/drugs", "/prescriptions/investigations",
           "/settings/abbreviations", "/settings/risks")


def test_a_doctor_without_it_is_refused_as_before(director):
    doc = director["sign_in"]("doc")
    for url in MEDICAL:
        assert doc.get(url).status_code == 403, url
    assert "data-nav-medical-settings" not in doc.get("/dashboard").get_data(as_text=True)


def test_the_medical_director_opens_the_medical_door_and_nothing_else(director):
    md = director["sign_in"]("meddir")
    for url in MEDICAL:
        assert md.get(url).status_code == 200, url
    # The panels' screens: open where the panels part is on, 404 where it is off.
    assert md.get("/panels/alerts").status_code in (200, 404)
    for url in ("/settings/", "/settings/doors", "/settings/data"):
        assert md.get(url).status_code in (403, 404), url
    home = md.get("/dashboard").get_data(as_text=True)
    assert "data-nav-medical-settings" in home
    page = md.get("/settings/medical").get_data(as_text=True)
    assert 'id="clinical"' in page and 'id="consent-text"' in page
    assert 'data-medical-screen="drugs"' in page
    # Nothing of the big form beside them.
    assert 'name="ai_api_key"' not in page and 'name="clinic_name"' not in page


def test_a_save_writes_the_medical_keys_only_and_is_logged(director):
    from app.models import ActivityLog, Setting
    from app.utils import consent

    md = director["sign_in"]("meddir")
    with director["app"].app_context():
        kind = consent.kinds_offered()[0]
        ckey = consent.setting_key(kind, "ar")
        before_name = Setting.get("clinic_name", "")
    r = md.post("/settings/medical", data={RULE: "88", ckey: "نص الموافقة بتاعنا",
                                           "clinic_name": "اسم تاني", "active_tab": "consent"})
    assert r.status_code == 302 and "tab=consent" in r.headers["Location"]
    with director["app"].app_context():
        assert Setting.get(RULE) == "88"
        assert Setting.get(ckey) == "نص الموافقة بتاعنا"
        assert Setting.get("clinic_name", "") == before_name, "the page writes the medical keys only"
        row = ActivityLog.query.filter_by(action="settings.medical").one()
        assert RULE in row.detail and "88" in row.detail and "→" in row.detail
    # Not a number: dropped, the old one stays. Blank: the default comes back.
    # (The form always carries every box; a box missing is a box cleared.)
    md.post("/settings/medical", data={RULE: "abc", ckey: "نص الموافقة بتاعنا"})
    with director["app"].app_context():
        assert Setting.get(RULE) == "88"
    md.post("/settings/medical", data={RULE: "", ckey: "نص الموافقة بتاعنا"})
    with director["app"].app_context():
        assert (Setting.get(RULE) or "") == ""
        assert ActivityLog.query.filter_by(action="settings.medical").count() == 2


def test_the_settings_screen_still_saves_the_thresholds(director):
    from app.models import Setting

    boss = director["sign_in"]("boss")
    assert boss.get("/settings/medical").status_code == 200
    boss.post("/settings/", data={RULE: "87", "active_tab": "clinical"})
    with director["app"].app_context():
        assert Setting.get(RULE) == "87"


def test_the_doors_say_who_and_the_guide_says_how(director):
    body = director["sign_in"]("boss").get("/settings/doors").get_data(as_text=True)
    with director["app"].test_request_context():
        from app.i18n import t as tr
        assert tr("settings_doors.c_medical_page") in body
        assert tr("settings_doors.who_medical") in body
    import inspect

    from app.utils import handbook
    src = inspect.getsource(handbook)
    assert "الإعدادات الطبية للمدير الطبي" in src and "Medical settings for the medical director" in src
