"""الباركود على الإيصال — RECEIPT_PLAN.md ط-٢.

The owner: «رقم code للفاتورة ممكن نبحث عليها منه … او الباركود». The search
already took the invoice number; what was missing was the barcode to scan.
The receipt now prints the invoice number as Code 39 — the symbology every
cheap USB scanner reads, already used on the wristband and stock labels — and
a scan into the invoice search, which is the number followed by Enter, opens
the bill when it is exactly one invoice's number.
"""
from tests.test_money_that_went_back import billed  # noqa: F401


def _number(billed):  # noqa: F811
    from app.extensions import db
    from app.models import Invoice

    with billed["app"].app_context():
        return db.session.get(Invoice, billed["invoice"]).invoice_number


def test_the_receipt_carries_the_number_as_a_barcode(billed):  # noqa: F811
    page = billed["sign_in"]("boss").get(
        f"/finance/invoices/{billed['invoice']}/receipt").get_data(as_text=True)
    bar = page[page.index("data-receipt-barcode"):]
    assert "<svg" in bar and "<rect" in bar and _number(billed) in bar


def test_a_scan_opens_the_bill(billed):  # noqa: F811
    c = billed["sign_in"]("boss")
    rv = c.get("/finance/invoices", query_string={"q": _number(billed).lower()})
    assert rv.status_code == 302
    assert rv.headers["Location"].endswith(f"/finance/invoices/{billed['invoice']}")


def test_part_of_a_number_or_a_name_is_still_the_list(billed):  # noqa: F811
    c = billed["sign_in"]("boss")
    assert c.get("/finance/invoices", query_string={"q": _number(billed)[:3]}).status_code == 200
    assert c.get("/finance/invoices", query_string={"q": "طفل"}).status_code == 200
