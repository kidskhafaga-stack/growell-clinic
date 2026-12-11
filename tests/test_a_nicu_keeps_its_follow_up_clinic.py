"""الحضّانة ومعاها عيادة المتابعة — صاحب البرنامج، ١١ ديسمبر ٢٠٢٦:
«هيبقى معاها عيادة متابعة بعد الحضانة».

**تعليم «الحضّانات» في معالج التجهيز كان بيسيب النمو والتطعيمات ولوح
حديثي الولادة مقفولين.** نسخة شغالة حضّانة بس كانت بتفتح شاشة الحضّانات
والأسرّة، وما تلاقيش فين ترسم منحنى Fenton للطفل اللي جوّه، ولا فين تسجّل
BCG والكبدي ب بتوع الولادة، ولا لوح العمر المصحّح وزيادة الوزن اللي
عيادة المتابعة بتقراه بعد الخروج.

المعالج بيعلّمهم تلقائياً بس — نسخة اتجهزت قبل كده بتفضل على اللي حفظته.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: F401,E402

FOLLOW_UP = ("visits", "appointments", "growth", "vaccinations", "inventory", "panels")


def test_ticking_the_nicu_ticks_its_follow_up_clinic():
    from app.utils import facility

    modules = set(facility.derive_modules(["nicu"]))
    for module in FOLLOW_UP + ("nicu", "beds", "observations"):
        assert module in modules, module


def test_the_wizard_screen_ticks_them_with_it(clinic):
    """الخريطة اللي الشاشة بتعلّم بيها الموديولز وانت بتعلّم القدرة."""
    from app.models import User

    with clinic["app"].app_context():
        User.query.filter_by(username="boss").one().is_super_admin = True
        clinic["db"].session.commit()
    page = clinic["sign_in"]("boss").get("/settings/setup").get_data(as_text=True)
    import json
    import re

    m = re.search(r'"nicu":\s*(\[[^\]]*\])', page)
    assert m, "the capability → modules map is not on the wizard page"
    ticked = set(json.loads(m.group(1)))
    for module in ("growth", "vaccinations", "inventory", "panels"):
        assert module in ticked, module


def _nicu_only(clinic):
    from app.extensions import db
    from app.utils import facility
    from app.utils.request_cache import forget

    with clinic["app"].app_context():
        facility.apply_facility("hospital", "", ["nicu"],
                                facility.derive_modules(["nicu"]))
        db.session.commit()
        forget()


def test_a_copy_that_is_only_a_nicu_opens_the_follow_up_screens(clinic):
    _nicu_only(clinic)
    boss = clinic["sign_in"]("boss")
    for url in ("/nicu/", "/growth/", "/vaccinations/", "/panels/"):
        assert boss.get(url).status_code == 200, url


def test_a_clinic_that_never_ticked_the_nicu_is_left_as_it_was(clinic):
    """القاعدة: سلوك العيادة ما يتغيّرش بعد التحديث. التعديل في خريطة
    المعالج بس، فعيادة اتجهزت من غير حضّانة ما يتفتحلهاش حاجة."""
    from app.extensions import db
    from app.utils import facility
    from app.utils.request_cache import forget

    caps = facility.TEMPLATES["pediatric_clinic"]["caps"]
    with clinic["app"].app_context():
        facility.apply_facility("pediatric_center", "", caps,
                                facility.derive_modules(caps))
        db.session.commit()
        forget()
        assert not facility.module_enabled("nicu")
        assert not facility.module_enabled("beds")
        assert not facility.module_enabled("panels")
