"""إيصال الاسترداد وإيصال تغيير الخدمة زي الإيصال — RECEIPT_PLAN.md ط-٤.

The three slips come off the same roll, so they now share one set of pieces
(`finance/_receipt_bits.html`): the logo rule (the black-and-white logo, or
the colour one printed black and white, and nothing when «إظهار الشعار في
المطبوعات» is off), the invoice number as a barcode, the program's mark once,
and the printing animation. Figures carry their currency.
"""
from tests.test_a_service_changed_on_the_bill import _change, desk  # noqa: F401
from tests.test_money_that_went_back import _refund, billed  # noqa: F401
from tests.test_the_refund_receipt import _refund_pay


def _set(app, **kv):
    from app.extensions import db
    from app.models import Setting

    with app.app_context():
        for k, v in kv.items():
            Setting.set(k, v)
        db.session.commit()


def test_the_refund_receipt_is_the_same_slip(billed):  # noqa: F811
    _set(billed["app"], clinic_logo="c.png")
    _refund(billed, 50, reason_code="wrong_price", notes="فرق سعر")
    pay_id = _refund_pay(billed)
    c = billed["sign_in"]("boss")
    page = c.get(f"/finance/refunds/{pay_id}/receipt").get_data(as_text=True)
    assert 'class="logo bw"' in page and "data-receipt-barcode" in page and "INV-R1" in page
    assert "50.00\u00a0ج.م" in page and "Courier" not in page
    assert page.count("pediapro-logo-black.png") == 1
    # It feeds out only when it is asked to print.
    assert "data-printer" not in page and "animationend" not in page
    printing = c.get(f"/finance/refunds/{pay_id}/receipt?print=1").get_data(as_text=True)
    assert "data-printer hidden" in printing and "paper.addEventListener('animationend'" in printing
    # The A5 sheet keeps the colour logo — it is not on a thermal head.
    a5 = c.get(f"/finance/refunds/{pay_id}/receipt?size=a5").get_data(as_text=True)
    assert 'class="logo"' in a5 and 'class="logo bw"' not in a5 and "--sheet-pad: 12mm" in a5


def test_the_refund_receipt_obeys_show_logo_on_print(billed):  # noqa: F811
    _set(billed["app"], clinic_logo="c.png", show_logo_print="0")
    _refund(billed, 50, reason_code="wrong_price", notes="x")
    pay_id = _refund_pay(billed)
    c = billed["sign_in"]("boss")
    for size in ("", "?size=a5"):
        page = c.get(f"/finance/refunds/{pay_id}/receipt{size}").get_data(as_text=True)
        assert "uploads/clinic/c.png" not in page


def test_the_service_change_voucher_is_the_same_slip(desk):  # noqa: F811
    _set(desk["app"], clinic_logo="c.png", thermal_logo="bw.png")
    inv_id, resp = _change(desk, "review")
    page = desk["sign_in"]("boss").get(resp.headers["Location"]).get_data(as_text=True)
    assert "data-thermal-logo" in page and "uploads/clinic/bw.png" in page
    assert "data-receipt-barcode" in page and "100.00\u00a0ج.م" in page
    assert "Courier" not in page and "<body onload=" not in page
    assert "data-printer hidden" in page and page.count("pediapro-logo-black.png") == 1
