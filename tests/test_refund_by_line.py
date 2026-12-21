"""الاسترداد بالبند — RECEPTION_MONEY_PLAN.md ر-١.

The refund was a typed figure, a method that always started on cash, and a
free-text reason the manager had to guess at. It is one form now, on the
invoice and on the collect screen:

* tick the lines that go back and the figure is theirs — worked out on the
  server too, capped at what was collected, never trusted from the page;
* a reason from a short list the manager can read, plus a note («سبب تاني»
  needs the note);
* the method starts on how the family paid;
* before the click it says the most that can go back, whether a manager has
  to agree and how much of the doctor's share goes with it;
* a cash refund cannot take more than the open drawer holds.
"""
import pytest

from tests.test_money_that_went_back import _refund, _state, billed  # noqa: F401


@pytest.fixture()
def two_lines(billed):  # noqa: F811
    """The 200 exam plus a 150 nebuliser, 350 paid by InstaPay and cash."""
    from app.models import Invoice, InvoiceItem, Payment

    with billed["app"].app_context():
        db = billed["db"]
        inv = db.session.get(Invoice, billed["invoice"])
        neb = InvoiceItem(invoice_id=inv.id, description="جلسة تنفس", quantity=1,
                          unit_price=150, discount_value=0)
        db.session.add(neb)
        inv.payments.append(Payment(amount=150, method="instapay"))
        db.session.flush()
        inv.recalc_status()
        db.session.commit()
        billed["exam_line"] = inv.items[0].id
        billed["neb_line"] = neb.id
    return billed


def _last_refund(clinic):
    from app.models import Payment, RefundRequest

    with clinic["app"].app_context():
        pay = (Payment.query.filter_by(invoice_id=clinic["invoice"], kind="refund")
               .order_by(Payment.id.desc()).first())
        req = (RefundRequest.query.filter_by(invoice_id=clinic["invoice"])
               .order_by(RefundRequest.id.desc()).first())
        return ((pay.amount, pay.method, pay.notes) if pay else None,
                (req.amount, req.reason) if req else None)


# ------------------------------------------------------------- the lines
def test_the_ticked_lines_decide_the_figure(two_lines):
    _refund(two_lines, 1, line_id=str(two_lines["neb_line"]), reason_code="cancelled")
    pay, _ = _last_refund(two_lines)
    assert pay[0] == 150
    assert "الخدمة اتلغت" in pay[2] and "جلسة تنفس" in pay[2]


def test_a_line_from_another_bill_is_not_refunded(two_lines):
    _refund(two_lines, 50, line_id="999999", reason_code="wrong_price")
    pay, _ = _last_refund(two_lines)
    assert pay[0] == 50  # the typed figure; the stranger's line is ignored


def test_the_lines_are_capped_at_what_was_collected(two_lines):
    from app.models import Invoice, Payment

    with two_lines["app"].app_context():
        db = two_lines["db"]
        inv = db.session.get(Invoice, two_lines["invoice"])
        inv.payments.append(Payment(amount=300, method="cash", kind="refund"))
        db.session.commit()
    _refund(two_lines, 1, line_id=[str(two_lines["exam_line"]), str(two_lines["neb_line"])],
            reason_code="cancelled")
    pay, _ = _last_refund(two_lines)
    assert pay[0] == 50  # 350 paid − 300 already back


def test_a_request_carries_the_lines_and_the_reason(two_lines):
    _refund(two_lines, 1, who="desk", line_id=str(two_lines["exam_line"]),
            reason_code="paid_twice", notes="الأم دفعت كاش وإنستاباي")
    pay, req = _last_refund(two_lines)
    assert pay is None  # 200 ≥ the 100 threshold → waits
    assert req[0] == 200
    assert "اتدفعت مرتين" in req[1] and "الأم دفعت" in req[1] and "كشف" in req[1]


def test_other_needs_words(two_lines):
    _refund(two_lines, 20, reason_code="other")
    pay, _ = _last_refund(two_lines)
    assert pay is None
    _refund(two_lines, 20, reason_code="other", notes="هدية للعيلة")
    pay, _ = _last_refund(two_lines)
    assert pay[0] == 20 and pay[2] == "هدية للعيلة"


def test_an_old_form_still_works(billed):  # noqa: F811
    _refund(billed, 30, notes="فرق سعر")
    pay, _ = _last_refund(billed)
    assert pay[0] == 30 and pay[2] == "فرق سعر"


# ---------------------------------------------------------- the drawer
def test_cash_cannot_take_more_than_the_drawer_holds(two_lines):
    from app.models import CashierShift

    with two_lines["app"].app_context():
        two_lines["db"].session.add(CashierShift(
            opened_by=two_lines["ids"]["admin"], opening_float=40, status="open"))
        two_lines["db"].session.commit()
    page = _refund(two_lines, 60, reason_code="wrong_price").get_data(as_text=True)
    pay, _ = _last_refund(two_lines)
    assert pay is None and "40" in page
    # The same money by InstaPay does not touch the drawer.
    _refund(two_lines, 60, method="instapay", reason_code="wrong_price")
    pay, _ = _last_refund(two_lines)
    assert pay[:2] == (60, "instapay")


def test_an_approval_is_held_to_the_drawer_too(two_lines):
    from app.models import CashierShift, RefundRequest

    _refund(two_lines, 1, who="desk", line_id=str(two_lines["exam_line"]), reason_code="cancelled")
    with two_lines["app"].app_context():
        two_lines["db"].session.add(CashierShift(
            opened_by=two_lines["ids"]["admin"], opening_float=10, status="open"))
        two_lines["db"].session.commit()
        req_id = RefundRequest.query.filter_by(invoice_id=two_lines["invoice"]).one().id
    two_lines["sign_in"]("boss").post(f"/finance/refund-requests/{req_id}/decide",
                                      data={"decision": "approve"}, follow_redirects=True)
    with two_lines["app"].app_context():
        assert two_lines["db"].session.get(RefundRequest, req_id).status == "pending"


# ------------------------------------------------------------ the form
def _invoice_page(clinic, who="boss"):
    return clinic["sign_in"](who).get(f"/finance/invoices/{clinic['invoice']}").get_data(as_text=True)


def test_the_form_lists_the_lines_and_the_reasons(two_lines):
    page = _invoice_page(two_lines)
    assert "data-refund-lines" in page
    assert f'name="line_id" value="{two_lines["neb_line"]}"' in page
    for code in ("cancelled", "wrong_price", "paid_twice", "changed", "other"):
        assert f'value="{code}"' in page
    assert "data-refund-say" in page


def test_the_method_starts_on_how_they_paid(two_lines):
    from app.models import Invoice
    from app.utils import refunds

    with two_lines["app"].app_context():
        inv = two_lines["db"].session.get(Invoice, two_lines["invoice"])
        assert refunds.original_method(inv) == "cash"  # 200 cash > 150 InstaPay
    page = _invoice_page(two_lines)
    assert '"method": "cash"' in page


def test_the_preview_knows_the_rules(two_lines):
    page = _invoice_page(two_lines, who="desk")
    assert '"waits": true' in page and '"under": 100.0' in page
    page = _invoice_page(two_lines, who="boss")
    assert '"waits": false' in page
    assert '"share": 80' in page  # the doctor's 40% of the exam


# --------------------------------------------------- the doctor's share
def test_reception_is_not_shown_the_doctors_share(two_lines):
    page = _invoice_page(two_lines, who="desk")
    assert '"share": 80' not in page and '"share": 0' in page


def _notices(clinic):
    from app.models import RefundNotice

    with clinic["app"].app_context():
        return [n.doctor_amount for n in RefundNotice.query.filter_by(invoice_id=clinic["invoice"])]


def test_a_line_with_no_commission_takes_nothing_off_the_doctor(two_lines):
    _refund(two_lines, 1, line_id=str(two_lines["neb_line"]), reason_code="cancelled")
    assert _last_refund(two_lines)[0][0] == 150
    assert _notices(two_lines) == []


def test_the_doctors_own_line_takes_its_own_share(two_lines):
    _refund(two_lines, 1, line_id=str(two_lines["exam_line"]), reason_code="cancelled")
    assert _notices(two_lines) == [80]


def test_the_clinic_can_keep_the_proportional_rule(two_lines):
    from app.models import Setting

    with two_lines["app"].app_context():
        Setting.set("refund_share_rule", "proportional")
        two_lines["db"].session.commit()
    _refund(two_lines, 1, line_id=str(two_lines["neb_line"]), reason_code="cancelled")
    assert _notices(two_lines) == [round(80 * 150 / 350, 2)]
    page = _invoice_page(two_lines)
    assert '"by_lines": false' in page


def test_an_approved_request_takes_its_lines_share(two_lines):
    from app.models import RefundRequest

    _refund(two_lines, 1, who="desk", line_id=str(two_lines["neb_line"]), reason_code="cancelled")
    _refund(two_lines, 1, who="desk", line_id=str(two_lines["exam_line"]), reason_code="paid_twice")
    with two_lines["app"].app_context():
        reqs = RefundRequest.query.filter_by(invoice_id=two_lines["invoice"]).order_by(RefundRequest.id).all()
        assert [r.line_ids for r in reqs][-1] == str(two_lines["exam_line"])
        last = reqs[-1].id
    two_lines["sign_in"]("boss").post(f"/finance/refund-requests/{last}/decide",
                                      data={"decision": "approve"}, follow_redirects=True)
    assert _notices(two_lines) == [80]


def test_the_rule_is_a_setting_on_the_settings_page(two_lines):
    page = two_lines["sign_in"]("boss").get("/settings/").get_data(as_text=True)
    assert "data-refund-share-rule" in page and 'value="proportional"' in page
    from app.blueprints.settings.routes import TEXT_KEYS

    assert "refund_share_rule" in TEXT_KEYS


def test_the_collect_screen_uses_the_same_form(two_lines):
    page = two_lines["sign_in"]("desk").get(
        f"/finance/collect/{two_lines['ids']['child']}").get_data(as_text=True)
    assert f'data-refund-form="{two_lines["invoice"]}"' in page
    assert 'name="next" value="collect"' in page


@pytest.mark.parametrize("key", [
    "r_cancelled", "r_wrong_price", "r_paid_twice", "r_changed", "r_other", "lines_said",
    "other_needs_words", "drawer_short", "say_max", "say_waits", "say_now", "say_share",
    "say_drawer", "send_request", "do_refund", "open_change", "change_better", "line",
    "note_ph", "note_needed", "share_rule", "share_rule_lines", "share_rule_prop",
    "share_rule_hint"])
def test_the_words_are_in_both_languages(key):
    from app.i18n import _load_translations, _lookup

    tr = _load_translations()
    assert _lookup(tr, "ar", f"refunds.{key}") and _lookup(tr, "en", f"refunds.{key}")
