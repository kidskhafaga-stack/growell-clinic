"""«تم الدفع» with a printer — RECEIPT_PLAN.md ط-٥ (the owner, 2 Jan 2027).

A thermal printer across the top of the screen; under it the payment's state
and «اطبع الإيصال». Pressed, the receipt feeds out of the slot (1800 ms) and
what is under the printer moves down with it; then «اطبعه تاني» pulls it back
and prints again, «اقطع الإيصال» shakes it and lets it fall. The real slip
goes to the thermal printer when the paper on screen is out.

Off until the clinic switches it on: checkout still prints the receipt by
itself and returns to the appointments, as it always did.
"""
import re

from tests.test_clock_offset_day import _bill_form
from tests.test_money_that_went_back import billed  # noqa: F401


def _turn_on(clinic, on=True):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("payment_success_screen", "1" if on else "0")
        clinic["db"].session.commit()


def _screen(billed):  # noqa: F811
    resp = billed["sign_in"]("boss").get(f"/finance/invoices/{billed['invoice']}/paid")
    assert resp.status_code == 200
    return resp.get_data(as_text=True)


def test_checkout_prints_and_goes_back_as_before_when_it_is_off(clinic):
    ids = clinic["ids"]
    resp = clinic["sign_in"]("desk").post(f"/finance/collect/{ids['child']}", data=_bill_form(ids))
    assert resp.status_code == 302
    assert "/receipt" in resp.location and "auto=1" in resp.location


def test_checkout_opens_the_payment_screen_when_it_is_on(clinic):
    _turn_on(clinic)
    ids = clinic["ids"]
    resp = clinic["sign_in"]("desk").post(f"/finance/collect/{ids['child']}", data=_bill_form(ids))
    assert resp.status_code == 302 and re.search(r"/finance/invoices/\d+/paid$", resp.location)


def test_the_screen_carries_the_bill_and_nothing_made_up(billed):  # noqa: F811
    from app.i18n import t

    page = _screen(billed)
    assert "data-receipt-print" in page and 'data-state="idle"' in page
    items = page[page.index("data-rp-items"):page.index("rp-sums")]
    assert "كشف" in items and "200.00" in items and "ج.م" not in items
    assert "INV-R1" in page and "<svg" in page[page.index("rp-barcode"):]
    with billed["app"].test_request_context():
        assert t("receipt.paid_full") in page
        assert t("receipt_print.title") in page and t("receipt_print.print") in page
    # No tax line: the program does not work one out for a receipt.
    assert "data-rp-tax" not in page
    # The real slip, quietly, and the way back to the board.
    assert f"/finance/invoices/{billed['invoice']}/receipt?embed=1" in page
    assert "data-rp-done" in page and "/appointments" in page


def test_the_five_states_and_their_timings(billed):  # noqa: F811
    page = _screen(billed)
    for state in ("'idle'", "'printing'", "'printed'", "'tearing'", "'torn'"):
        assert state in page
    assert "], 1800)" in page                      # out of the printer
    assert "], 400, 'ease-in')" in page            # back in, for a re-print
    assert "], 300, 'ease-in-out')" in page        # the shake before the tear
    assert "700, 'cubic-bezier(.55,0,1,.45)')" in page   # the fall: ease-in
    assert "rotate(-12deg)" in page and "opacity: 0" in page
    assert ".rp-fall { transform-origin:top center; }" in page
    assert "translateX(-.5px)" in page and "translateX(.5px)" in page


def test_no_double_press_and_only_transform_and_opacity_move(billed):  # noqa: F811
    page = _screen(billed)
    assert "if (this.state === 'printing' || this.state === 'tearing') return;" in page
    assert "if (this.state !== 'printed') return;" in page
    assert ":disabled=\"state === 'printing'\"" in page
    script = page[page.index("function receiptPrint"):page.index("</script>", page.index("function receiptPrint"))]
    for frame in re.findall(r"\{ (?:transform|opacity)[^}]*\}", script):
        assert "height" not in frame and "width" not in frame
    assert "@keyframes rp-jitter { 0% { transform:translateX(-.5px); }" in page


def test_the_paper_comes_out_of_the_slot_not_over_the_printer(billed):  # noqa: F811
    page = _screen(billed)
    assert ".rp-printer { position:relative; z-index:3;" in page
    assert "overflow:hidden; z-index:2;" in page        # the window under the slot
    assert ".rp-below { position:relative; z-index:1;" in page   # falls in front of the words
    assert "transform:translateY(-101%)" in page         # the paper starts inside
    assert "conic-gradient(from -45deg at bottom" in page   # the torn zigzag edge
    assert "--rp-w: min(90vw, 340px)" in page


def test_less_motion_shows_and_hides_without_moving(billed):  # noqa: F811
    page = _screen(billed)
    assert "matchMedia('(prefers-reduced-motion: reduce)')" in page
    assert "if (still()) {" in page


def test_the_embedded_slip_prints_alone(billed):  # noqa: F811
    client = billed["sign_in"]("boss")
    plain = client.get(f"/finance/invoices/{billed['invoice']}/receipt").get_data(as_text=True)
    quiet = client.get(f"/finance/invoices/{billed['invoice']}/receipt?embed=1").get_data(as_text=True)
    assert "data-printer" in plain and "window.print()" in plain
    assert "data-printer" not in quiet and "paper.classList.add('go')" not in quiet
    assert "data-receipt-total" in quiet and "INV-R1" in quiet


def test_the_doors(billed):  # noqa: F811
    client = billed["sign_in"]("boss")
    view = f"/finance/invoices/{billed['invoice']}"
    assert "data-to-payment-screen" not in client.get(view).get_data(as_text=True)
    _turn_on(billed)
    assert "data-to-payment-screen" in client.get(view).get_data(as_text=True)
    settings = client.get("/settings/").get_data(as_text=True)
    assert 'name="payment_success_screen"' in settings


def test_the_guide_and_both_languages(billed):  # noqa: F811
    import json
    import os

    from app.utils import handbook

    here = os.path.join(os.path.dirname(__file__), "..", "app", "i18n", "locales")
    for lang in ("ar", "en"):
        with open(os.path.join(here, f"{lang}.json"), encoding="utf-8") as fh:
            words = json.load(fh)
        for key in ("title", "sub", "torn_title", "torn_sub", "print", "printing", "reprint", "tear"):
            assert words["receipt_print"][key]
        assert words["settings"]["payment_success_screen"]
    src = open(handbook.__file__, encoding="utf-8").read()
    assert "شاشة «تم الدفع»" in src and "«Payment successful» screen" in src
