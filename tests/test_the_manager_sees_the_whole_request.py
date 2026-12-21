"""موافقة المدير بالتفاصيل، وتنبيه «اتوافق — سلّم الفلوس» — RECEPTION_MONEY_PLAN.md ر-٣.

The manager approving a refund saw an invoice number, an amount and a reason,
and pressed «وافق» blind: not how the family paid, not which lines, not that
this was the family's third refund this month. Under each request there are
now four boxes, always the same four.

And after «وافق» nothing told the desk. The manager approved in an office;
the family was still standing at the counter, and the cashier found out by
refreshing. The requester's bell now rings until somebody at the desk presses
«سلّمت الفلوس», and the cashier screen lists every approved refund still to
hand over, with its receipt.
"""
from datetime import datetime, timedelta

from tests.test_money_that_went_back import _refund, billed  # noqa: F401


def _last_request(clinic):
    from app.models import RefundRequest

    with clinic["app"].app_context():
        r = RefundRequest.query.order_by(RefundRequest.id.desc()).first()
        return r.id if r else None


def _approve(clinic, req_id):
    return clinic["sign_in"]("boss").post(
        f"/finance/refund-requests/{req_id}/decide",
        data={"decision": "approve"}, follow_redirects=True)


def _line_id(clinic):
    from app.models import Invoice

    with clinic["app"].app_context():
        return clinic["db"].session.get(Invoice, clinic["invoice"]).items[0].id


# ------------------------------------------------- the manager's four boxes

def test_the_request_shows_how_it_was_paid_and_the_share(billed):  # noqa: F811
    _refund(billed, billed["total"], who="desk", reason_code="cancelled")
    req_id = _last_request(billed)
    page = billed["sign_in"]("boss").get("/finance/refund-requests").get_data(as_text=True)
    assert f'data-request-facts="{req_id}"' in page
    assert "اتدفعت بـ" in page and "نقدي" in page
    assert "data-request-share" in page and "80.00" in page
    assert "مبلغ من غير بنود" in page
    assert "ولا مرة" in page


def test_the_request_names_its_lines(billed):  # noqa: F811
    _refund(billed, billed["total"], who="desk", reason_code="cancelled",
            line_id=str(_line_id(billed)))
    page = billed["sign_in"]("boss").get("/finance/refund-requests").get_data(as_text=True)
    box = page.split("data-request-lines", 1)[1].split("</div>", 1)[0]
    assert "كشف" in box


def test_the_family_month_is_beside_the_request(billed):  # noqa: F811
    _refund(billed, 50, who="boss", reason_code="wrong_price")       # goes out now
    _refund(billed, 150, who="desk", reason_code="cancelled")        # the rest: waits
    page = billed["sign_in"]("boss").get("/finance/refund-requests").get_data(as_text=True)
    box = page.split("data-request-month", 1)[1].split("</div>", 1)[0]
    assert "1 مرة" in box and "50.00" in box


def test_the_month_counts_brothers_and_not_last_month(billed):  # noqa: F811
    from app.extensions import db
    from app.models import Family, Invoice, InvoiceItem, Patient, Payment
    from app.utils.clock import local_today
    from app.utils.refunds import family_this_month

    with billed["app"].app_context():
        child = db.session.get(Patient, billed["ids"]["child"])
        if child.family_id is None:
            fam = Family(family_name="عيلة")
            db.session.add(fam)
            db.session.flush()
            child.family_id = fam.id
        brother = Patient(full_name="أخ تجربة", family_id=child.family_id,
                          patient_number="P-BRO-1", gender="male", date_of_birth=child.date_of_birth)
        db.session.add(brother)
        db.session.flush()
        other = Invoice(invoice_number="INV-R2", patient_id=brother.id,
                        invoice_date=local_today())
        db.session.add(other)
        db.session.flush()
        db.session.add(InvoiceItem(invoice_id=other.id, description="x", quantity=1,
                                   unit_price=100, discount_value=0))
        other.payments.append(Payment(amount=100, method="cash"))
        other.payments.append(Payment(amount=30, method="cash", kind="refund"))
        other.payments.append(Payment(amount=70, method="cash", kind="refund",
                                      paid_at=datetime.utcnow() - timedelta(days=45)))
        db.session.commit()
        got = family_this_month(db.session.get(Invoice, billed["invoice"]))
    assert got == {"count": 1, "total": 30.0}


# ------------------------------------------------- «اتوافق — سلّم الفلوس»

def test_approval_rings_the_requesters_bell(billed):  # noqa: F811
    from app.models import RefundRequest

    _refund(billed, billed["total"], who="desk", reason_code="cancelled")
    req_id = _last_request(billed)
    _approve(billed, req_id)
    with billed["app"].app_context():
        req = billed["db"].session.get(RefundRequest, req_id)
        assert req.status == "approved" and req.payment_id and req.handed_at is None
        pay_id = req.payment_id
    page = billed["sign_in"]("desk").get("/finance/cashier").get_data(as_text=True)
    assert "سلّم الفلوس للأهل" in page           # the bell
    assert "data-refund-to-hand" in page and f'data-hand-row="{req_id}"' in page
    assert f"/finance/refunds/{pay_id}/receipt" in page


def test_handing_over_stops_the_bell(billed):  # noqa: F811
    from app.models import RefundRequest

    _refund(billed, billed["total"], who="desk", reason_code="cancelled")
    req_id = _last_request(billed)
    _approve(billed, req_id)
    desk = billed["sign_in"]("desk")
    page = desk.post(f"/finance/refund-requests/{req_id}/handed",
                     data={"back": "cashier"}, follow_redirects=True).get_data(as_text=True)
    assert "اتسجّل إن الفلوس اتسلّمت" in page
    assert "data-refund-to-hand" not in page and "سلّم الفلوس للأهل" not in page
    with billed["app"].app_context():
        req = billed["db"].session.get(RefundRequest, req_id)
        assert req.handed_at is not None and req.handed_by is not None


def test_the_manager_sees_the_hand_over_list_too(billed):  # noqa: F811
    _refund(billed, billed["total"], who="desk", reason_code="cancelled")
    req_id = _last_request(billed)
    page = _approve(billed, req_id).get_data(as_text=True)
    assert f'data-hand-row="{req_id}"' in page


def test_a_pending_or_rejected_request_cannot_be_handed(billed):  # noqa: F811
    _refund(billed, billed["total"], who="desk", reason_code="cancelled")
    req_id = _last_request(billed)
    desk = billed["sign_in"]("desk")
    assert desk.post(f"/finance/refund-requests/{req_id}/handed").status_code == 404
    billed["sign_in"]("boss").post(f"/finance/refund-requests/{req_id}/decide",
                                   data={"decision": "reject"})
    assert billed["sign_in"]("desk").post(f"/finance/refund-requests/{req_id}/handed").status_code == 404
    page = billed["sign_in"]("desk").get("/finance/cashier").get_data(as_text=True)
    assert "سلّم الفلوس للأهل" not in page


def test_handed_goes_back_to_a_named_page_only(billed):  # noqa: F811
    """The form names where it came from; a URL in it is never followed."""
    _refund(billed, billed["total"], who="desk", reason_code="cancelled")
    req_id = _last_request(billed)
    _approve(billed, req_id)
    rv = billed["sign_in"]("desk").post(f"/finance/refund-requests/{req_id}/handed",
                                        data={"next": "//evil.example/x", "back": "https://evil.example"})
    assert rv.status_code == 302 and rv.headers["Location"].endswith("/finance/cashier")


def test_the_requests_page_card_comes_back_to_the_requests_page(billed):  # noqa: F811
    _refund(billed, billed["total"], who="desk", reason_code="cancelled")
    req_id = _last_request(billed)
    page = _approve(billed, req_id).get_data(as_text=True)
    assert 'name="back" value="requests"' in page
    rv = billed["sign_in"]("boss").post(f"/finance/refund-requests/{req_id}/handed",
                                        data={"back": "requests"})
    assert rv.headers["Location"].endswith("/finance/refund-requests")


def test_the_words_exist_in_both_languages():
    from app.i18n import _load_translations, _lookup

    tr = _load_translations()
    for lang in ("ar", "en"):
        for key in ("refunds.to_hand_title", "refunds.to_hand_hint", "refunds.handed",
                    "refunds.handed_done", "refunds.paid_by", "refunds.back_by",
                    "refunds.approved_by", "refunds.lines_title", "refunds.lines_none",
                    "refunds.month_title", "refunds.month_say", "refunds.month_none",
                    "refunds.share_title", "refunds.paid_now", "notif.refund_approved"):
            assert _lookup(tr, lang, key), (lang, key)
