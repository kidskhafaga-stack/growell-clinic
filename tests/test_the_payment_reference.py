"""«رقم العملية» والطريقة اللي العيلة بتدفع بيها — RECEPTION_MONEY_PLAN.md ح-٣.

Two things the desk did by hand every visit:

* A family that pays by InstaPay every time had the method changed from
  «كاش» every time — and on the day nobody changed it, the drawer was short
  by a payment that had never been cash. The collect screen now opens on how
  the family (the child or a brother or sister) paid last time. The amount
  still starts empty.
* A transfer the clinic cannot find in its statement had nothing to trace it
  by. The card / InstaPay / transfer / wallet line now takes the number the
  bank or the machine gave it, kept on the payment and shown on the receipt,
  the invoice and the shift report. Cash has no such number and keeps none.
"""

import pytest

from tests.test_collect_screen import desk, owing  # noqa: F401 — fixtures
from tests.test_the_family_account_on_the_collect_screen import (
    _bill, _collect, _page, _sibling)


def _open_shift(clinic):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("require_shift_to_collect", "0")
        clinic["db"].session.commit()


def _last_payments(clinic):
    from app.models import Invoice

    with clinic["app"].app_context():
        inv = (Invoice.query.filter_by(patient_id=clinic["ids"]["child"])
               .order_by(Invoice.id.desc()).first())
        return inv.id, sorted((p.method, p.amount, p.reference) for p in inv.payments)


# ------------------------------------------------------------ the number
def test_the_number_is_kept_for_instapay(owing, desk):  # noqa: F811
    _collect(desk, owing, amount="150", method="instapay", reference="  TX  4471 ")
    _, rows = _last_payments(owing)
    assert rows == [("instapay", 150, "TX 4471")]


def test_cash_keeps_no_number(owing, desk):  # noqa: F811
    _open_shift(owing)
    _collect(desk, owing, amount="150", method="cash", reference="123")
    _, rows = _last_payments(owing)
    assert rows == [("cash", 150, None)]


def test_each_line_of_a_split_keeps_its_own_number(owing, desk):  # noqa: F811
    _open_shift(owing)
    _collect(desk, owing, amount=["50", "100"], method=["cash", "wallet"],
             reference=["", "W-9"])
    _, rows = _last_payments(owing)
    assert rows == [("cash", 50, None), ("wallet", 100, "W-9")]


def test_a_long_number_is_cut_to_the_column():
    from app.models import Payment

    assert Payment.clean_reference("transfer", "x" * 90) == "x" * 40
    assert Payment.clean_reference("card", "   ") is None
    assert Payment.clean_reference("cash", "77") is None


def test_the_invoice_page_takes_it_too(owing, desk):  # noqa: F811
    inv_id, _ = _bill(owing, owing["ids"]["child"], 200)
    page = desk.get(f"/finance/invoices/{inv_id}").get_data(as_text=True)
    assert 'name="reference"' in page
    desk.post(f"/finance/invoices/{inv_id}/payment",
              data={"amount": "200", "method": "transfer", "reference": "BNK-1"},
              follow_redirects=True)
    from app.models import Invoice

    with owing["app"].app_context():
        inv = owing["db"].session.get(Invoice, inv_id)
        assert [(p.method, p.reference) for p in inv.payments] == [("transfer", "BNK-1")]


def test_it_is_shown_on_the_receipt_the_invoice_and_the_shift(owing, desk):  # noqa: F811
    _collect(desk, owing, amount="150", method="instapay", reference="IP-2026")
    inv_id, _ = _last_payments(owing)
    receipt = desk.get(f"/finance/invoices/{inv_id}/receipt").get_data(as_text=True)
    assert "data-pay-ref" in receipt and "IP-2026" in receipt
    view = desk.get(f"/finance/invoices/{inv_id}").get_data(as_text=True)
    assert "#IP-2026" in view
    from app.models import Payment

    with owing["app"].app_context():
        pay = Payment.query.filter_by(reference="IP-2026").one()
        shift_id = pay.shift_id
    if shift_id:
        report = desk.get(f"/finance/shift/{shift_id}").get_data(as_text=True)
        assert "#IP-2026" in report


def test_the_shift_report_template_shows_it():
    import os

    root = os.path.join(os.path.dirname(__file__), "..", "app", "templates", "finance")
    with open(os.path.join(root, "shift_report.html"), encoding="utf-8") as fh:
        assert "p.reference" in fh.read()


# ------------------------------------------------------- the last method
def test_a_new_family_opens_on_cash(owing, desk):  # noqa: F811
    page = _page(desk, owing)
    assert "data-last-method" not in page
    assert ', "cash", ' in page  # handed to checkout() as lastMethod


def test_the_screen_opens_on_how_the_family_paid_last_time(owing, desk):  # noqa: F811
    from app.models import Payment

    sib = _sibling(owing)
    inv_id, _ = _bill(owing, sib, 100)
    with owing["app"].app_context():
        owing["db"].session.add(Payment(invoice_id=inv_id, amount=100, method="wallet"))
        owing["db"].session.commit()
    page = _page(desk, owing)
    assert 'data-last-method="wallet"' in page
    assert ', "wallet", ' in page
    # The amount does not follow: a figure nobody typed is money that never
    # reached the drawer (ح-١).
    assert "amount:0, method:" in page


def test_credit_is_not_a_way_of_paying(owing, desk):  # noqa: F811
    from app.models import CREDIT_METHOD, Payment

    inv_id, _ = _bill(owing, owing["ids"]["child"], 100)
    with owing["app"].app_context():
        owing["db"].session.add(Payment(invoice_id=inv_id, amount=100, method=CREDIT_METHOD))
        owing["db"].session.commit()
    assert "data-last-method" not in _page(desk, owing)


def test_a_refund_is_not_how_they_paid(owing, desk):  # noqa: F811
    from app.models import Payment

    inv_id, _ = _bill(owing, owing["ids"]["child"], 100)
    with owing["app"].app_context():
        owing["db"].session.add(Payment(invoice_id=inv_id, amount=100, method="card",
                                        kind="refund"))
        owing["db"].session.commit()
    assert "data-last-method" not in _page(desk, owing)


@pytest.mark.parametrize("key", ["reference", "reference_hint", "last_method"])
def test_the_words_are_in_both_languages(key):
    from app.i18n import _load_translations, _lookup

    tr = _load_translations()
    assert _lookup(tr, "ar", f"checkout.{key}") and _lookup(tr, "en", f"checkout.{key}")
