"""الإيصال الحراري — RECEIPT_PLAN.md ط-١.

The owner, 20 Dec 2026: «شكل الايصال الحراري كان افضل من كده ومرتب عن كده»,
then, before anything changed: «بص على الموجود الاول … بيحط اللوجو … الابيض
واسود للعيادة او المستشفى ويطبع معاه ويبقى لوجو البرنامج ثابت تحت وشعار
البرنامج». What exists stays: the clinic's logo on top, the program's black
logo fixed at the bottom. What changed: the receipt obeys «إظهار الشعار في
المطبوعات», a clinic can upload a black-and-white logo for the roll (without
one the colour logo is printed black and white), the program's slogan is
printed once, figures carry their currency at the edge, and the receipt says
the time, each payment's method, and paid or owed.
"""

from tests.test_money_that_went_back import billed  # noqa: F401


def _receipt(billed):  # noqa: F811
    return billed["sign_in"]("boss").get(
        f"/finance/invoices/{billed['invoice']}/receipt").get_data(as_text=True)


def _set(billed, **kv):  # noqa: F811
    from app.extensions import db
    from app.models import Setting

    with billed["app"].app_context():
        for k, v in kv.items():
            Setting.set(k, v)
        db.session.commit()


def test_the_colour_logo_prints_black_and_white(billed):  # noqa: F811
    _set(billed, clinic_logo="c.png")
    page = _receipt(billed)
    assert 'class="logo bw"' in page and "uploads/clinic/c.png" in page
    assert ".logo.bw { filter: grayscale(1) contrast(1.8); }" in page


def test_an_uploaded_black_and_white_logo_wins(billed):  # noqa: F811
    _set(billed, clinic_logo="c.png", thermal_logo="bw.png")
    page = _receipt(billed)
    assert "data-thermal-logo" in page and "uploads/clinic/bw.png" in page
    assert 'class="logo bw"' not in page


def test_the_receipt_obeys_show_logo_on_print(billed):  # noqa: F811
    _set(billed, clinic_logo="c.png", thermal_logo="bw.png", show_logo_print="0")
    page = _receipt(billed)
    assert "uploads/clinic/c.png" not in page and "uploads/clinic/bw.png" not in page


def test_the_program_mark_is_printed_once(billed):  # noqa: F811
    page = _receipt(billed)
    foot = page[page.index("data-receipt-foot"):]
    assert foot.count("pediapro-logo-black.png") == 1
    # The text is the fall-back for a missing picture, hidden otherwise.
    assert '.prog-text { display: none;' in page


def test_figures_carry_their_currency_and_the_receipt_says_paid(billed):  # noqa: F811
    c = billed["sign_in"]("boss")
    c.post(f"/finance/invoices/{billed['invoice']}/pay", data={"amount": "200", "method": "cash"})
    page = _receipt(billed)
    assert "200.00\u00a0ج.م" in page
    assert "data-receipt-total" in page and "data-receipt-pay" in page
    assert "مدفوع بالكامل" in page
    assert "Courier" not in page


def test_settings_take_and_drop_the_black_and_white_logo(billed):  # noqa: F811
    c = billed["sign_in"]("boss")
    page = c.get("/settings/").get_data(as_text=True)
    assert "data-thermal-logo-setting" in page and 'name="thermal_logo"' in page
    from app.models import Setting

    with billed["app"].app_context():
        Setting.set("thermal_logo", "old.png")
        from app.extensions import db
        db.session.commit()
    rv = c.post("/settings/thermal-logo/delete")
    assert rv.status_code == 302
    with billed["app"].app_context():
        assert not Setting.get("thermal_logo")


def test_the_details_have_no_frame_and_share_the_slips_edges():
    """The owner, 21 Dec 2026: «المربع ملوش لازم الي حولين الكلام». The
    details sit on the same two edges as every other row, and the total bar
    reaches past them by exactly its own padding, so its word and figure line
    up with the rows above."""
    import os
    import re
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(here, "app/templates/finance/receipt_thermal.html"), encoding="utf-8").read()
    for rule in re.findall(r"\.info[^{]*\{([^}]*)\}", src):
        assert "border" not in rule and "padding: 4px" not in rule
    bar = re.search(r"\.total-bar \{([^}]*)\}", src).group(1)
    assert "padding: 4px 6px" in bar and "margin: 6px -6px 4px" in bar


def test_the_paid_stamp_has_no_frame():
    """The owner, 21 Dec 2026, asked whether «مدفوع بالكامل» keeps its frame:
    «شيله». The words stay bold and centred, with no border round them."""
    import os
    import re
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    src = open(os.path.join(here, "app/templates/finance/receipt_thermal.html"), encoding="utf-8").read()
    rule = re.search(r"\.stamp \{([^}]*)\}", src).group(1)
    assert "border" not in rule and "font-weight: 700" in rule
