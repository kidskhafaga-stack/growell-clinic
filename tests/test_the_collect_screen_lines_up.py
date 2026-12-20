"""شاشة التحصيل بعمودين — RECEPTION_MONEY_PLAN.md ح-١.

The owner: *«الدفع فى الاستقبال والاسترداد مهم نعمله اذكي شويه»* and
*«التنسيق والمحازة مهمة جداً»*. The money sits in one panel beside the bill,
its confirm bar rides the bottom of the window, «تحصيل كامل» says its amount
and «العميل ادّى» offers the cash handed over — and the amount still starts
empty, because a figure nobody typed is money that never reached the drawer.
"""
import re


def _page(clinic):
    client = clinic["sign_in"]("boss")
    res = client.get(f"/finance/collect/{clinic['ids']['child']}")
    assert res.status_code == 200
    return res.get_data(as_text=True)


def test_the_money_is_one_panel_beside_the_bill(clinic):
    page = _page(clinic)
    assert 'class="co-grid"' in page and 'class="co-main"' in page and 'class="co-side"' in page
    # The panel holds the totals, the payment rows and the confirm button —
    # in that order, and the confirm button is inside its sticky bar.
    start = page.index("data-pay-panel")
    panel = page[start:page.index("</aside>", start)]
    assert panel.index('name="amount"') < panel.index("data-confirm-bar") < panel.index("co-confirm")
    assert "data-pay-full" in panel and "data-cash-notes" in panel and "data-change" in panel


def test_the_services_stay_on_the_other_side(clinic):
    page = _page(clinic)
    main = page[page.index('class="co-main"'):page.index('class="co-side"')]
    assert 'name="discount_id"' in main and "addLine()" in main
    assert 'name="amount"' not in main


def test_the_amount_still_starts_empty(clinic):
    """«العميل ادّى» and «تحصيل كامل» fill it when pressed — nothing before."""
    page = _page(clinic)
    # The method may start on the family's last one (ح-٣); the amount never
    # starts on anything.
    assert "payments: [{amount:0, method:" in page
    assert re.search(r"handed\(n\) \{ this\.payments\[0\]\.amount = n;", page)


def test_the_steps_fold_and_are_remembered(clinic):
    page = _page(clinic)
    assert re.search(r'<details class="card gc-scale-in co-steps" id="coSteps" open data-steps>', page)
    assert "localStorage.setItem('co_steps'" in page


def test_the_handed_over_label_in_both_languages():
    from app.i18n import _load_translations, _lookup
    tr = _load_translations()
    assert _lookup(tr, "ar", "checkout.handed") == "العميل ادّى:"
    assert _lookup(tr, "en", "checkout.handed") == "Handed over:"
