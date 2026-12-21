"""قواعد الشكل على باقي الشاشات — RECEPTION_MONEY_PLAN.md ش-٢.

ش-١ wrote the rules and put them on the cashier screen; this carries them to
the screens reception opens next: the invoice list, one invoice, and the
collect screen. Each figure keeps its currency on its line, numbers stand
digit under digit, the filter fields are one height and its buttons one width,
and no button breaks onto a second line.
"""
from tests.test_money_that_went_back import billed, _refund  # noqa: F401


def test_the_invoice_list_lines_up(billed):  # noqa: F811
    page = billed["sign_in"]("boss").get("/finance/invoices").get_data(as_text=True)
    assert 'class="flt-form" data-invoice-filters' in page
    assert '<div class="flt-acts">' in page
    assert "grid-template-columns:2fr repeat(4, minmax(0, 1fr))" in page
    # The sums under the filters were bare «200.00»; now a figure and its currency.
    assert "200.00\u00a0ج.م" in page
    assert '<th class="num">' in page and '<td class="num">' in page


def test_one_invoice_lines_up(billed):  # noqa: F811
    _refund(billed, 50, reason="other", note="x")
    page = billed["sign_in"]("boss").get(
        f"/finance/invoices/{billed['invoice']}").get_data(as_text=True)
    assert page.count('<td class="num">') >= 4          # price, qty, discount, net
    assert "200.00\u00a0ج.م" in page
    # A refund row says minus, with its currency, written left to right.
    assert '<span dir="ltr">−50.00\u00a0ج.م</span>' in page


def test_the_collect_screen_lines_up(billed):  # noqa: F811
    page = billed["sign_in"]("boss").get(
        f"/finance/collect/{billed['ids']['child']}").get_data(as_text=True)
    # «تحصيل كامل · 0.00» had no currency.
    full = page[page.index("data-pay-full"):]
    full = full[:full.index("</button>")]
    assert 'x-text="due.toFixed(2)"' in full and "ج.م" in full
    # The confirm bar: the amount on its own line, two buttons that never wrap.
    assert ".co-actions { display: grid; grid-template-columns: minmax(0,1fr) minmax(0,2fr);" in page
    assert ".co-actions .btn { height: 42px; justify-content: center; white-space: nowrap;" in page
