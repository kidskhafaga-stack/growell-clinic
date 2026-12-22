"""حركة الطباعة — RECEIPT_PLAN.md ط-٣.

The owner: «لما يفتح الايصال وطباعة يظهر الايصال كأنه بيطبع فعلاً ويظهر واحده
واحدة بحركة». On screen the receipt is revealed top to bottom in steps of
about one line, under a printer bar, and the print dialog opens when it has
come out. On paper nothing moves: the print styles undo all of it. A device
that asked for less motion gets the receipt at once, printed as before.
"""
from tests.test_money_that_went_back import billed  # noqa: F401


def _receipt(billed):  # noqa: F811
    return billed["sign_in"]("boss").get(
        f"/finance/invoices/{billed['invoice']}/receipt").get_data(as_text=True)


def test_the_receipt_is_one_sheet_under_a_printer(billed):  # noqa: F811
    page = _receipt(billed)
    assert 'data-printer hidden' in page and 'class="paper" data-paper' in page
    paper = page[page.index("data-paper"):page.index("data-receipt-foot")]
    assert "data-receipt-head" in paper and "data-receipt-total" in paper


def test_it_feeds_in_steps_then_prints_once(billed):  # noqa: F811
    page = _receipt(billed)
    assert "@keyframes feed { from { clip-path: inset(0 0 100% 0); } to { clip-path: inset(0 0 0 0); } }" in page
    assert "steps(var(--feed-steps, 30), end)" in page
    assert "paper.addEventListener('animationend'" in page
    assert "if (done) return; done = true;" in page
    assert '<body onload=' not in page          # the old print-on-load is gone


def test_less_motion_and_paper_get_no_animation(billed):  # noqa: F811
    page = _receipt(billed)
    assert "matchMedia('(prefers-reduced-motion: reduce)')" in page
    assert ".paper { clip-path: none !important; animation: none !important;" in page
    assert ".printer { display: none !important; }" in page
