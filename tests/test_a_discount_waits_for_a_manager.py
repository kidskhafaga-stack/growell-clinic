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


# --- «مين يوافق» and the named discounts --------------------------------------
# «خليه يتبعت لطبيب العيادة لانه صاحب العيادة … ونحدده من المستخدمين»: the
# clinic names who says «موافق»; and the automatic discount (or one picked from
# the list) waits by the same per cent when the clinic ticks it.

def _named(clinic, bill, value=50, as_user="acct"):
    """Put a named discount on the bill as ``as_user`` would at the till."""
    from flask_login import login_user

    from app.blueprints.finance import routes as fr
    from app.models import Invoice, NamedDiscount, User

    app, db = clinic["app"], clinic["db"]
    with app.test_request_context("/"):
        disc = NamedDiscount(name="الإخوة", dtype="special", value=value,
                             is_percent=True, scope="all", is_active=True)
        db.session.add(disc)
        db.session.flush()
        login_user(User.query.filter_by(username=as_user).one())
        inv = db.session.get(Invoice, bill["invoice"])
        went_on = fr._named_discount_with_approval(inv, disc)
        inv.recalc_status()
        db.session.commit()
        return went_on, disc.id


def test_a_named_discount_waits_when_the_clinic_ticks_it(clinic, bill):
    from app.models import DiscountRequest, Invoice, Setting

    with clinic["app"].app_context():
        Setting.set("discount_named_needs_approval", "1")
        Setting.set("discount_no_approval_over", "30")
        clinic["db"].session.commit()
    went_on, disc_id = _named(clinic, bill, 50)
    assert went_on is False
    assert _line(clinic, bill) == (0.0, 200.0)             # full price meanwhile
    with clinic["app"].app_context():
        req = DiscountRequest.query.one()
        assert (req.discount_id, req.item_id, req.amount, req.percent) == (disc_id, None, 100.0, 50.0)
        assert clinic["db"].session.get(Invoice, bill["invoice"]).discount_id is None
        req_id = req.id
    boss = clinic["sign_in"]("boss")
    page = boss.get(f"/finance/invoices/{bill['invoice']}").get_data(as_text=True)
    assert f'data-discount-waiting-named="{req_id}"' in page
    assert boss.get("/beat").get_json()["dlast"]["line"] == "الإخوة"
    boss.post(f"/finance/discount-requests/{req_id}/decide", data={"decision": "approve"})
    assert _line(clinic, bill) == (100.0, 100.0)
    with clinic["app"].app_context():
        assert clinic["db"].session.get(Invoice, bill["invoice"]).discount_id == disc_id


def test_a_named_discount_within_the_share_goes_on(clinic, bill):
    from app.models import DiscountRequest, Setting

    with clinic["app"].app_context():
        Setting.set("discount_named_needs_approval", "1")
        Setting.set("discount_no_approval_over", "30")
        clinic["db"].session.commit()
    assert _named(clinic, bill, 20)[0] is True
    assert _line(clinic, bill) == (40.0, 160.0)
    with clinic["app"].app_context():
        assert DiscountRequest.query.count() == 0


def test_a_named_discount_goes_on_as_before_unless_ticked(clinic, bill):
    from app.models import DiscountRequest

    assert _named(clinic, bill, 50)[0] is True             # box not ticked
    assert _line(clinic, bill) == (100.0, 100.0)
    with clinic["app"].app_context():
        assert DiscountRequest.query.count() == 0


def test_the_clinic_names_its_doctor_to_approve(clinic, bill):
    from app.models import DiscountRequest, Setting

    with clinic["app"].app_context():
        Setting.set("discount_approvers", str(clinic["ids"]["doctor"]))
        clinic["db"].session.commit()
    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 50)
    doc = clinic["sign_in"]("doc")
    beat = doc.get("/beat").get_json()
    assert beat["discounts"] == 1 and beat["dlast"]["pct"] == 25.0
    # The admin is not the one named: no pop-up for them…
    boss = clinic["sign_in"]("boss")
    assert boss.get("/beat").get_json()["discounts"] == 0
    with clinic["app"].app_context():
        req_id = DiscountRequest.query.one().id
    # …the doctor decides, from the pop-up's buttons.
    assert doc.get("/finance/discount-requests").status_code == 200
    r = doc.post(f"/finance/discount-requests/{req_id}/decide",
                 data={"decision": "approve", "back": "bill"})
    assert r.status_code == 302
    assert _line(clinic, bill) == (50.0, 150.0)


def test_an_admin_can_still_answer_and_others_cannot(clinic, bill):
    from app.models import DiscountRequest, Setting

    with clinic["app"].app_context():
        Setting.set("discount_approvers", str(clinic["ids"]["doctor"]))
        clinic["db"].session.commit()
    acct = clinic["sign_in"]("acct")
    _edit(acct, bill, 50)
    with clinic["app"].app_context():
        req_id = DiscountRequest.query.one().id
    desk = clinic["sign_in"]("desk")
    assert desk.post(f"/finance/discount-requests/{req_id}/decide",
                     data={"decision": "approve"}).status_code == 403
    boss = clinic["sign_in"]("boss")
    boss.post(f"/finance/discount-requests/{req_id}/decide", data={"decision": "reject"})
    with clinic["app"].app_context():
        assert DiscountRequest.query.one().status == "rejected"


def test_whoever_approves_never_waits_for_their_own(clinic):
    from app.models import Setting, User
    from app.utils import discount_approval

    with clinic["app"].app_context():
        Setting.set("discount_approval_required", "1")
        Setting.set("discount_approvers", str(clinic["ids"]["doctor"]))
        doc = clinic["db"].session.get(User, clinic["ids"]["doctor"])
        acct = User.query.filter_by(username="acct").one()
        assert discount_approval.can_decide(doc) and not discount_approval.can_decide(acct)
        assert discount_approval.notified(doc)
        assert not discount_approval.notified(User.query.filter_by(username="boss").one())


def test_settings_name_who_approves(clinic):
    from app.models import Setting

    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/").get_data(as_text=True)
    doc_id = clinic["ids"]["doctor"]
    assert f'data-discount-approver="{doc_id}"' in page and "data-discount-named" in page
    boss.post("/settings/", data={"discount_approvers__present": "1",
                                  "discount_approvers": [str(doc_id), "99999"]})
    with clinic["app"].app_context():
        assert Setting.get("discount_approvers") == str(doc_id)
    boss.post("/settings/", data={"discount_approvers__present": "1"})
    with clinic["app"].app_context():
        assert Setting.get("discount_approvers") == ""
