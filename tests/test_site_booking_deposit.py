"""بيانات الدفع على صفحة الحجز في الموقع (PARENTS_ONLINE_PLAN.md ي-٥).

After a family books on the clinic's website, the page itself shows how to
pay the deposit. Held here:

* nothing about money goes to the site unless the clinic chose «بعربون
  أونلاين» for bookings *and* takes money online — then only the amount and
  the details the clinic receives money on (no bills, no families);
* the site's script draws it as text, right after a booking arrives, and the
  family writes its phone in the transfer note (the site has no code yet);
* «طلبات المواعيد» tells the desk to look for the phone for a website booking;
* the site's Worker is unchanged: what it accepts is still ``site-1``.
"""
import os

from tests.test_booking_deposit import _booking, _deposit_on
from tests.test_the_clinic_website import _switch

ROOT = os.path.dirname(os.path.dirname(__file__))


def _bundle(clinic):
    from app.utils import site_outside

    with clinic["app"].app_context():
        return site_outside.bundle()


def test_nothing_about_money_unless_the_clinic_asks_a_deposit(clinic):
    _switch(clinic, True)
    assert "deposit" not in _bundle(clinic)
    _deposit_on(clinic, 80)
    out = _bundle(clinic)
    assert out["deposit"] == {"amount": 80, "instapay": "growell@instapay", "wallet": "01011112222",
                              "name": out["deposit"]["name"]}
    assert out["version"] == "site-1"
    # back to «من غير عربون»: gone again
    from app.extensions import db
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        cfg = pr.config("appt")
        pr.save_config("appt", True, "free", cfg["service_id"], "later", 80)
        db.session.commit()
    assert "deposit" not in _bundle(clinic)


def test_the_desk_is_told_to_look_for_the_phone(clinic):
    _switch(clinic, True)
    _deposit_on(clinic)
    _booking(clinic, source="website", patient=False)
    _booking(clinic, source="whatsapp", patient=False)
    page = clinic["sign_in"]("desk").get("/appointments/requests").get_data(as_text=True)
    assert page.count("data-deposit-from-site") == 1
    assert "رقم تليفونهم في ملاحظة التحويل" in page


def test_the_sites_script_draws_it_as_text():
    src = open(os.path.join(ROOT, "outside", "site", "site.js"), encoding="utf-8").read()
    assert "function depositBox(form)" in src and "depositBox(form); }" in src
    body = src[src.index("function depositBox(form)"):src.index("function booking(form)")]
    assert "innerHTML" not in body and "fetch(" not in body
    assert "اكتبوا رقم التليفون اللي حجزتوا بيه في ملاحظة التحويل" in src
    worker = open(os.path.join(ROOT, "outside", "site", "worker.js"), encoding="utf-8").read()
    assert "const VERSION = 'site-1';" in worker


def test_the_guide():
    from app.utils import handbook

    src = open(handbook.__file__, encoding="utf-8").read()
    assert "بيانات الدفع على صفحة الحجز في الموقع" in src and "Payment details on the website's booking form" in src
