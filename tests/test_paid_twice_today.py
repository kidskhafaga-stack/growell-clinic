"""«اتدفعت مرتين؟» — RECEPTION_MONEY_PLAN.md ر-٤.

The same child paid for the same service, at the same price, on two bills the
same day: a second desk billed the exam the first had already collected, or
the family paid at the counter and again on the phone link. Nobody noticed
until the shift didn't add up. The program now says so — on the second bill
and on the cashier screen — and suggests the refund. It refunds nothing: the
desk opens the refund form with the line ticked and «اتدفعت مرتين» chosen and
presses the button itself, or says «مش مكرر» when it was on purpose.
"""
import pytest

from tests.test_money_that_went_back import billed  # noqa: F401


@pytest.fixture()
def twice(billed):  # noqa: F811
    """A second bill today for the same child, the same exam, paid."""
    from app.extensions import db
    from app.models import Invoice, InvoiceItem, Payment, Service
    from app.utils.clock import local_today

    with billed["app"].app_context():
        exam = Service.query.filter_by(name="كشف").first()
        second = Invoice(invoice_number="INV-R2", patient_id=billed["ids"]["child"],
                         invoice_date=local_today())
        db.session.add(second)
        db.session.flush()
        line = InvoiceItem(invoice_id=second.id, service_id=exam.id, description=exam.name,
                           quantity=1, unit_price=exam.price, discount_value=0)
        db.session.add(line)
        second.payments.append(Payment(amount=exam.price, method="cash"))
        second.recalc_status()
        db.session.commit()
        billed["second"] = second.id
        billed["second_line"] = line.id
    return billed


def _hits(clinic, invoice_id):
    from app.models import Invoice
    from app.utils.refunds import paid_twice_for

    with clinic["app"].app_context():
        return paid_twice_for(clinic["db"].session.get(Invoice, invoice_id))


def test_the_second_bill_is_the_one_that_asks(twice):
    hits = _hits(twice, twice["second"])
    assert len(hits) == 1 and hits[0]["line_id"] == twice["second_line"]
    assert hits[0]["other_no"] == "INV-R1" and hits[0]["net"] == 200
    assert _hits(twice, twice["invoice"]) == []      # the first payment is the real one


def test_another_day_or_another_child_is_not_twice(twice):
    from datetime import timedelta

    from app.models import Invoice

    with twice["app"].app_context():
        inv = twice["db"].session.get(Invoice, twice["second"])
        inv.invoice_date = inv.invoice_date - timedelta(days=1)
        twice["db"].session.commit()
    assert _hits(twice, twice["second"]) == []


def test_a_different_price_is_not_twice(twice):
    from app.models import InvoiceItem

    with twice["app"].app_context():
        it = twice["db"].session.get(InvoiceItem, twice["second_line"])
        it.discount_value = 50
        twice["db"].session.commit()
    assert _hits(twice, twice["second"]) == []


def test_once_refunded_it_stops_asking(twice):
    twice["sign_in"]("boss").post(f"/finance/invoices/{twice['second']}/refund",
                                  data={"amount": "200", "method": "cash",
                                        "reason_code": "paid_twice"})
    assert _hits(twice, twice["second"]) == []


def test_the_bill_shows_the_suggestion_and_opens_the_form_ready(twice):
    desk = twice["sign_in"]("desk")
    page = desk.get(f"/finance/invoices/{twice['second']}").get_data(as_text=True)
    assert "data-paid-twice" in page and f'data-twice-row="{twice["second_line"]}"' in page
    assert f"twice={twice['second_line']}" in page
    ready = desk.get(f"/finance/invoices/{twice['second']}?twice={twice['second_line']}").get_data(as_text=True)
    assert '"preset": {"code": "paid_twice", "line": %d}' % twice["second_line"] in ready \
        or '"preset": {"line": %d, "code": "paid_twice"}' % twice["second_line"] in ready
    assert 'id="refund" open' in ready


def test_a_made_up_line_opens_nothing(twice):
    page = twice["sign_in"]("desk").get(
        f"/finance/invoices/{twice['second']}?twice=999999").get_data(as_text=True)
    assert '"preset": null' in page and 'id="refund" open' not in page


def test_the_cashier_screen_lists_it(twice):
    page = twice["sign_in"]("desk").get("/finance/cashier").get_data(as_text=True)
    assert "data-paid-twice" in page and "INV-R2" in page


def test_not_a_duplicate_quiets_it(twice):
    desk = twice["sign_in"]("desk")
    rv = desk.post(f"/finance/invoices/{twice['second']}/not-twice",
                   data={"back": "cashier"}, follow_redirects=True)
    assert "data-paid-twice" not in rv.get_data(as_text=True)
    assert _hits(twice, twice["second"]) == []
    rv = desk.post(f"/finance/invoices/{twice['second']}/not-twice",
                   data={"next": "//evil.example", "back": "https://evil.example"})
    assert rv.headers["Location"].endswith(f"/finance/invoices/{twice['second']}")


def test_the_words_exist_in_both_languages():
    from app.i18n import _load_translations, _lookup

    tr = _load_translations()
    for lang in ("ar", "en"):
        for key in ("twice_title", "twice_hint", "twice_first", "twice_open", "twice_ok"):
            assert _lookup(tr, lang, f"refunds.{key}"), (lang, key)
