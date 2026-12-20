"""إيصال الاسترداد — RECEPTION_MONEY_PLAN.md ر-٢.

Money went back over the counter with nothing for the family to hold: the
only paper the program printed was the payment receipt, which after a refund
still read as money taken. A refund now has its own receipt, on the 80mm roll
and on an A5 page with a line for the parent to sign, and a WhatsApp message
to the parents' number. The screen the refund lands on says it once, with the
three buttons; the invoice keeps a link on the refund's row.
"""
import pytest

from tests.test_money_that_went_back import _refund, billed  # noqa: F401


def _refund_pay(clinic):
    from app.models import Payment

    with clinic["app"].app_context():
        pay = (Payment.query.filter_by(invoice_id=clinic["invoice"], kind="refund")
               .order_by(Payment.id.desc()).first())
        return pay.id if pay else None


def test_the_thermal_receipt(billed):  # noqa: F811
    _refund(billed, 50, reason_code="wrong_price", notes="فرق سعر")
    pay_id = _refund_pay(billed)
    page = billed["sign_in"]("desk").get(f"/finance/refunds/{pay_id}/receipt").get_data(as_text=True)
    assert "data-refund-receipt" in page and f"RF-{pay_id}" in page
    assert "50.00" in page and "INV-R1" in page and "فرق سعر" in page
    assert "80mm" in page
    assert "150.00" in page  # what is left paid on the bill


def test_the_a5_receipt_has_a_line_to_sign(billed):  # noqa: F811
    _refund(billed, 50, reason_code="wrong_price")
    pay_id = _refund_pay(billed)
    page = billed["sign_in"]("desk").get(f"/finance/refunds/{pay_id}/receipt?size=a5").get_data(as_text=True)
    assert "size: A5" in page and "استلمت المبلغ" in page


def test_a_payment_is_not_a_refund_receipt(billed):  # noqa: F811
    from app.models import Payment

    with billed["app"].app_context():
        pay_id = Payment.query.filter_by(invoice_id=billed["invoice"], kind="payment").first().id
    assert billed["sign_in"]("desk").get(f"/finance/refunds/{pay_id}/receipt").status_code == 404


def test_the_screen_it_lands_on_says_it_once(billed):  # noqa: F811
    page = _refund(billed, 50, reason_code="wrong_price").get_data(as_text=True)
    pay_id = _refund_pay(billed)
    assert f'data-refund-made="{pay_id}"' in page
    assert f"/finance/refunds/{pay_id}/receipt" in page
    again = billed["sign_in"]("boss").get(f"/finance/invoices/{billed['invoice']}").get_data(as_text=True)
    assert "data-refund-made" not in again
    # …and the refund's row keeps its link.
    assert f'data-refund-paper="{pay_id}"' in again


def test_the_collect_screen_says_it_too(billed):  # noqa: F811
    page = _refund(billed, 50, reason_code="wrong_price", next="collect").get_data(as_text=True)
    assert "data-refund-made" in page


def test_whatsapp_goes_to_the_parents_number(billed):  # noqa: F811
    from app.models import Patient

    with billed["app"].app_context():
        child = billed["db"].session.get(Patient, billed["ids"]["child"])
        child.own_phone = "01001234567"
        billed["db"].session.commit()
    page = _refund(billed, 50, reason_code="wrong_price").get_data(as_text=True)
    assert "data-refund-wa" in page and "https://wa.me/201001234567?text=" in page


def test_no_phone_says_so_instead_of_a_dead_button(billed):  # noqa: F811
    from app.models import Patient

    with billed["app"].app_context():
        child = billed["db"].session.get(Patient, billed["ids"]["child"])
        child.own_phone = None
        if child.family is not None:
            for parent in child.family.parents:
                parent.phone = None
        billed["db"].session.commit()
    page = _refund(billed, 50, reason_code="wrong_price").get_data(as_text=True)
    assert "data-refund-made" in page and "data-refund-wa" not in page
    assert "مفيش رقم للأهل" in page


def test_an_approval_lands_with_its_receipt(billed):  # noqa: F811
    from app.models import RefundRequest

    _refund(billed, 200, who="desk", reason_code="cancelled")
    with billed["app"].app_context():
        req_id = RefundRequest.query.filter_by(invoice_id=billed["invoice"]).one().id
    page = billed["sign_in"]("boss").post(f"/finance/refund-requests/{req_id}/decide",
                                         data={"decision": "approve"},
                                         follow_redirects=True).get_data(as_text=True)
    assert "data-refund-made" in page


@pytest.mark.parametrize("key", [
    "receipt_title", "receipt_no", "receipt_amount", "receipt_by", "receipt_left",
    "receipt_took", "receipt_gave", "receipt_print", "receipt_thermal", "receipt_a5",
    "receipt_wa", "receipt_back", "receipt_short", "no_phone", "made_say", "wa_text"])
def test_the_words_are_in_both_languages(key):
    from app.i18n import _load_translations, _lookup

    tr = _load_translations()
    assert _lookup(tr, "ar", f"refunds.{key}") and _lookup(tr, "en", f"refunds.{key}")
