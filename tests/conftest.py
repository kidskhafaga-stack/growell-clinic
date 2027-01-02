"""A clinic with a day's worth of people and things in it.

The flow tests need the same world each time — a doctor, a cashier, a child,
a service with a commission on it, a vaccine with stock in two batches — and
building it inline in every test buries what each test is actually about.

Everything is handed back as **ids**, never as model objects: the tests open
their own app contexts, and an object loaded in the fixture's session would be
read in one session and written from another, which is how a test comes to
report a stock deduction that did happen as if it hadn't.
"""
import os
import sys
from datetime import date, timedelta

# The clinic's today, not the machine's. The program books, bills and lists
# "today" with ``local_today``; a fixture that builds its world with
# ``date.today`` puts the data on a different day whenever the server's zone
# and the clinic's disagree — which on a UTC server and a Cairo clinic is
# every night after 22:00, and is how twenty tests come to fail on the hour
# rather than on a change.

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from app.utils.clock import local_today  # noqa: E402


# --- running the suite on a clock the clinic does not share ---------------
#
# `local_today()` is the date in the clinic's zone; `date.today()` is the date
# on the machine. They differ for the three hours a night when it is already
# tomorrow in Cairo and still today in UTC, and the suite has gone red in that
# window three separate times — each time on a different file, found by
# whoever happened to be running tests after eleven.
#
#     pytest --tz=Pacific/Midway
#
# forces the two eleven hours apart, all day, so the whole class shows up at
# once instead of one file per night. It found a bug in the cashier rollup
# that grepping for `date.today()` had missed entirely: that file contains
# none, and the mixing was in the production code it exercises.
#
# `test_today_is_the_clinics_today` asserts the shipped default and is
# expected to fail under this flag. Nothing else should.
def pytest_addoption(parser):
    parser.addoption("--tz", action="store", default=None,
                     help="Run as if the clinic's timezone were this, to "
                          "expose code that mixes the clinic's clock with "
                          "the server's.")


def pytest_configure(config):
    chosen = config.getoption("--tz")
    if chosen:
        import app.utils.clock as clock
        clock.DEFAULT_TZ = chosen


@pytest.fixture()
def clinic():
    """A working clinic: staff, a child, a priced service, and vaccines.

    The two vaccine batches are created **later-expiry first** on purpose, so
    a test that expects first-expiry-first-out is actually testing something —
    with the batches in order, insertion order and FEFO give the same answer
    and the test would pass either way.
    """
    from app import create_app
    from app.extensions import db

    app = create_app("testing")
    with app.app_context():
        db.create_all()
        from app.models import (Patient, Service, User, Vaccine, VaccineBrand,
                                VaccineBrandDose, VaccineInventory, Visit)

        people = {}
        for username, role, name in (("boss", "admin", "المدير"),
                                     ("doc", "doctor", "د. أحمد"),
                                     ("desk", "reception", "الاستقبال"),
                                     ("acct", "accountant", "المحاسب")):
            user = User(username=username, full_name=name, role=role,
                        is_active=True)
            user.set_password("secret")
            db.session.add(user)
            people[username] = user
        db.session.flush()

        exam = Service(name="كشف", category="consultation", price=200,
                       commission_type="percent", commission_value=40,
                       is_active=True)
        nebul = Service(name="جلسة تنفس", category="procedure", price=150,
                        commission_type="percent", commission_value=50,
                        is_active=True)
        db.session.add_all([exam, nebul])

        child = Patient(patient_number="P1", full_name="طفل", gender="male",
                        date_of_birth=date(2025, 1, 1), is_active=True)
        db.session.add(child)
        db.session.flush()

        visit = Visit(patient_id=child.id, doctor_id=people["doc"].id,
                      visit_date=local_today())
        db.session.add(visit)

        # An optional (clinic-supplied) vaccine — the kind that costs money and
        # comes out of the clinic's own fridge.
        pcv = Vaccine(code="PCV", name_ar="المكورات الرئوية", is_mandatory=False)
        db.session.add(pcv)
        db.session.flush()
        brand = VaccineBrand(vaccine_id=pcv.id, name="Prevenar", price=900,
                             doses_per_vial=1)
        db.session.add(brand)
        db.session.flush()
        for number, months in ((1, 2), (2, 4), (3, 6)):
            db.session.add(VaccineBrandDose(brand_id=brand.id,
                                            dose_number=number,
                                            age_months=months))
        db.session.add(VaccineInventory(brand_id=brand.id, lot_number="LATE",
                                        qty_received=5, qty_used=0,
                                        expiry_date=date(2030, 1, 1)))
        # Six months from today, not a fixed day: it was 1 Jan 2027, and on
        # the 2nd the program rightly stopped taking doses from an expired
        # box — and every first-expiry-first-out test read LATE.
        db.session.add(VaccineInventory(brand_id=brand.id, lot_number="SOON",
                                        qty_received=5, qty_used=0,
                                        expiry_date=local_today() + timedelta(days=180)))

        # A government vaccine: free, and never drawn from clinic stock.
        opv = Vaccine(code="OPV", name_ar="شلل الأطفال", is_mandatory=True)
        db.session.add(opv)
        db.session.flush()
        gov_brand = VaccineBrand(vaccine_id=opv.id, name="OPV", price=0)
        db.session.add(gov_brand)
        db.session.flush()
        db.session.add(VaccineBrandDose(brand_id=gov_brand.id, dose_number=1,
                                        age_months=2))
        db.session.add(VaccineInventory(brand_id=gov_brand.id, lot_number="GOV",
                                        qty_received=5, qty_used=0,
                                        expiry_date=date(2030, 1, 1)))
        db.session.commit()

        ids = {"exam": exam.id, "nebul": nebul.id, "child": child.id,
               "visit": visit.id, "pcv": pcv.id, "brand": brand.id,
               "opv": opv.id, "gov_brand": gov_brand.id,
               "doctor": people["doc"].id, "admin": people["boss"].id,
               "desk": people["desk"].id, "accountant": people["acct"].id}

    def sign_in(username="boss"):
        client = app.test_client()
        client.post("/login", data={"username": username, "password": "secret"},
                    follow_redirects=True)
        return client

    # Every clinic starts with an empty bell. The list is a process-level
    # cache, so a test that left «اتوافق — سلّم الفلوس» in it for user 3
    # would otherwise hand it to the next test's user 3 on a brand-new
    # database (RECEPTION_MONEY_PLAN.md ر-٣).
    from app.utils import notifications

    notifications.invalidate()
    yield {"app": app, "db": db, "ids": ids, "sign_in": sign_in}


@pytest.fixture()
def bell_held_warm(clinic, monkeypatch):
    """الجرس دافي طول الاختبار — لأي اختبار بيعدّ استعلامات صفحة.

    الإشعارات بتتحسب حيّة وبتتخزّن **على مستوى البروسيس** تسعين ثانية.
    فتكلفة أي صفحة بتعتمد على امتى حد تاني سأل: لو التسعين ثانية خلصت
    جوّه الطلب اللي بنقيسه، الصفحة بتدفع حوالي ١٥ استعلام زيادة — والفرق
    ساعتها الساعة مش الكود. `test_performance` اكتشف ده الأول ووقف عنده؛
    والاختبارات اللي اتكتبت بعده بتعدّ «٢ سرير زي ٢٢ سرير» و«أمر زي عشرين
    أمر» كانت بتقع على CI بس، لأن CI بيشغّل ملفات كتير في نفس البروسيس —
    والكاش جاي من اختبار تاني، على قاعدة بيانات مبقتش موجودة.

    فالكاش بيتفضّى، ويتحسب مرة على الداتا بتاعة الاختبار ده، ويتثبّت؛
    وبعد الاختبار بيتفضّى تاني علشان محدّش يورثه.
    """
    from app.utils import notifications

    monkeypatch.setattr(notifications, "_TTL", 10 ** 6)
    notifications.invalidate()
    # والنسخة الاحتياطية التلقائية نفس الحكاية: كل خمس دقايق أول طلب بيسأل
    # «جه ميعادها؟» وبيقرا ٤ إعدادات. لو الخمس دقايق خلصت جوّه القياس،
    # الصفحة بتدفع ٤ استعلامات زيادة (اتقاس على CI: ٦٤ ← ٦٨) — والفرق
    # الساعة مش الكود. فالسؤال بيتأجل طول الاختبار.
    import time

    from app.utils import backups

    monkeypatch.setattr(backups, "_AUTO_CHECK_EVERY", 10 ** 9)
    monkeypatch.setitem(backups._AUTO, "checked_at", time.time())
    with clinic["app"].app_context():
        notifications._all()
    try:
        yield
    finally:
        notifications.invalidate()
