"""«عايزه للخصم كمان»: a discount past what the desk may give alone waits for a
manager's «موافق / لا», the refund's twin (``utils/discount_approval``)."""
import pytest


@pytest.fixture()
def bill(clinic):
    from app.models import Invoice, InvoiceItem, Setting
    from app.utils.finance import generate_invoice_number

    ids = clinic["ids"]
    with clinic["app"].app_context():
        db = clinic["db"]
        inv = Invoice(invoice_number=generate_invoice_number(), patient_id=ids["child"],
                      doctor_id=ids["doctor"])
        inv.items.append(InvoiceItem(service_id=ids["exam"], description="كشف",
                                     unit_price=200, quantity=1))
        db.session.add(inv)
        inv.recalc_status()
        Setting.set("discount_approval_required", "1")
        Setting.set("discount_no_approval_over", "10")
        db.session.commit()
        out = {"invoice": inv.id, "item": inv.items[0].id}
    # Out of the app context before the test runs: a context held open shares
    # one ``g`` — and the signed-in user cached in it — between two clients.
    return out


def _edit(client, bill, value, percent=False):
    data = {"description": "كشف", "unit_price": 200, "quantity": 1, "discount_value": value}
    if percent:
        data["discount_is_percent"] = "1"
    return client.post(f"/finance/invoices/{bill['invoice']}/item/{bill['item']}/edit", data=data)


def _line(clinic, bill):
    from app.models import InvoiceItem

    with clinic["app"].app_context():
        it = clinic["db"].session.get(InvoiceItem, bill["item"])
        return it.discount_amount, it.net


def test_a_small_discount_goes_on_at_once(clinic, bill):
    acct = clinic["sign_in"]("acct")
    assert _edit(acct, bill, 10, percent=True).status_code == 302
    assert _line(clinic, bill) == (20.0, 180.0)


def test_a_big_discount_waits_and_the_line_keeps_its_price(clinic, bill):
    from app.models import DiscountRequest

    acct = clinic["sign_in"]("acct")
    r = _edit(acct, bill, 50)
    assert r.status_code == 302
    assert _line(clinic, bill) == (0.0, 200.0)
    with clinic["app"].app_context():
        req = DiscountRequest.query.one()
        assert (req.status, req.amount, req.percent) == ("pending", 50.0, 25.0)
    page = acct.get(f"/finance/invoices/{bill['invoice']}").get_data(as_text=True)
    assert f'data-discount-waiting="{bill["item"]}"' in page
    assert "data-pop-approve" not in page            # the desk cannot decide it


def test_the_manager_hears_it_and_says_yes(clinic, bill):
    from app.models import DiscountRequest

    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 50)
    boss = clinic["sign_in"]("boss")
    beat = boss.get("/beat").get_json()
    assert beat["discounts"] == 1 and beat["dlast"]["pct"] == 25.0
    assert beat["dlast"]["by"] == "المحاسب"
    with clinic["app"].app_context():
        req_id = DiscountRequest.query.one().id
    r = boss.post(f"/finance/discount-requests/{req_id}/decide", data={"decision": "approve"})
    assert r.status_code == 302
    assert _line(clinic, bill) == (50.0, 150.0)
    # The one who asked hears the answer, until they open it.
    answer = acct.get("/beat").get_json()
    assert answer["answers"] == 1 and answer["alast"]["approved"] is True
    acct.get("/finance/discount-requests")
    assert acct.get("/beat").get_json()["answers"] == 0


def test_no_leaves_the_line_alone(clinic, bill):
    from app.models import DiscountRequest

    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 30, percent=True)
    boss = clinic["sign_in"]("boss")
    with clinic["app"].app_context():
        req_id = DiscountRequest.query.one().id
    boss.post(f"/finance/discount-requests/{req_id}/decide", data={"decision": "reject"})
    assert _line(clinic, bill) == (0.0, 200.0)
    with clinic["app"].app_context():
        assert clinic["db"].session.get(DiscountRequest, req_id).status == "rejected"
    # Answered once: a second answer changes nothing.
    boss.post(f"/finance/discount-requests/{req_id}/decide", data={"decision": "approve"})
    assert _line(clinic, bill) == (0.0, 200.0)


def test_only_a_manager_decides(clinic, bill):
    from app.models import DiscountRequest

    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 50)
    with clinic["app"].app_context():
        req_id = DiscountRequest.query.one().id
    r = acct.post(f"/finance/discount-requests/{req_id}/decide", data={"decision": "approve"})
    assert r.status_code == 403
    assert _line(clinic, bill) == (0.0, 200.0)


def test_a_manager_never_waits_for_themselves(clinic, bill):
    boss = clinic["sign_in"]("boss")
    _edit(boss, bill, 50)
    assert _line(clinic, bill) == (50.0, 150.0)


def test_switched_off_nothing_waits(clinic, bill):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("discount_approval_required", "0")
        clinic["db"].session.commit()
    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 50)
    assert _line(clinic, bill) == (50.0, 150.0)


def test_a_line_added_with_a_big_discount_waits(clinic, bill):
    from app.models import DiscountRequest, InvoiceItem

    acct = clinic["sign_in"]("acct")
    acct.post(f"/finance/invoices/{bill['invoice']}/item/add",
              data={"service_id": clinic["ids"]["nebul"], "discount_value": 100})
    with clinic["app"].app_context():
        req = DiscountRequest.query.one()
        line = clinic["db"].session.get(InvoiceItem, req.item_id)
        assert (line.discount_amount, req.amount) == (0.0, 100.0)


def test_the_bell_and_the_list_for_the_manager(clinic, bill):
    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 50)
    boss = clinic["sign_in"]("boss")
    page = boss.get("/finance/discount-requests").get_data(as_text=True)
    assert "data-discount-approve" in page and "data-discount-reject" in page
    shell = boss.get("/dashboard", follow_redirects=True).get_data(as_text=True)
    assert "خصومات مستنية موافقتك" in shell
    assert "finance/discount-requests/0/decide" in shell     # the pop-up can answer
    # And the door from Finance.
    assert "data-door-discounts" in boss.get("/finance/").get_data(as_text=True)


def test_the_setting_and_the_guide():
    from app.utils import handbook

    assert "موافقة المدير على الخصم" in repr(handbook.__dict__)


def test_the_answer_never_sends_anyone_to_another_site(clinic, bill):
    from app.models import DiscountRequest

    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 50)
    boss = clinic["sign_in"]("boss")
    with clinic["app"].app_context():
        req_id = DiscountRequest.query.one().id
    r = boss.post(f"/finance/discount-requests/{req_id}/decide",
                  data={"decision": "reject", "next": "//evil.example/x", "back": "//evil.example/y"})
    assert r.status_code == 302 and "evil" not in r.headers["Location"]
    assert r.headers["Location"].endswith("/finance/discount-requests")


def test_from_the_bill_the_answer_lands_on_the_bill(clinic, bill):
    from app.models import DiscountRequest

    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 50)
    boss = clinic["sign_in"]("boss")
    with clinic["app"].app_context():
        req_id = DiscountRequest.query.one().id
    r = boss.post(f"/finance/discount-requests/{req_id}/decide",
                  data={"decision": "approve", "back": "bill"})
    assert r.headers["Location"].endswith(f"/finance/invoices/{bill['invoice']}")
