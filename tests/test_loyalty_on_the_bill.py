"""خصم النقاط على الفاتورة نفسها — LOYALTY_PLAN.md ن-٣.

Held here:

* the checkout offers only the «disc» rewards in reach, and nothing while
  points are off;
* chosen at the till, the reward comes off the bill being collected (after
  the rule's discount), the doctor's share follows the lower price, and the
  redemption is written against that bill — points and money together;
* everything is checked again on the server; a bill smaller than the reward
  is refused rather than eating the points for part of it;
* a discount reward is no longer taken from the file (it goes to the till);
  a redemption on a bill is undone by refunding the bill, not by the admin's
  undo — and a bill refunded whole gives its points back.
"""
import json

import pytest

from tests.test_collect_screen import desk, owing  # noqa: F401
from tests.test_loyalty_points import _pay, _turn_on

R = [{"key": "d50", "kind": "disc", "icon": "💸", "ar": "خصم ٥٠", "en": "50 off", "cost": 10, "value": 50,
      "on": True, "from": "", "to": "", "limit": 0},
     {"key": "d500", "kind": "disc", "icon": "💸", "ar": "خصم ٥٠٠", "en": "500 off", "cost": 10, "value": 500,
      "on": True, "from": "", "to": "", "limit": 0},
     {"key": "dear", "kind": "disc", "icon": "💸", "ar": "خصم غالي", "en": "Dear", "cost": 9999, "value": 20,
      "on": True, "from": "", "to": "", "limit": 0},
     {"key": "cert", "kind": "cert", "icon": "🎁", "ar": "شهادة", "en": "Cert", "cost": 5, "value": 0,
      "on": True, "from": "", "to": "", "limit": 0}]


@pytest.fixture()
def pts(owing):  # noqa: F811
    from app.extensions import db
    from app.models import CashierShift, Setting

    _turn_on(owing)
    with owing["app"].app_context():
        Setting.set("pts_rewards", json.dumps(R, ensure_ascii=False))
        db.session.add(CashierShift(opened_by=owing["ids"]["desk"], opening_float=0, status="open"))
        db.session.commit()
    iid = _pay(owing, owing["ids"]["child"], 2000, days_ago=3)   # 20 points, on an older bill
    with owing["app"].app_context():
        from datetime import timedelta
        from app.models import Invoice
        from app.utils.clock import local_today
        inv = db.session.get(Invoice, iid)
        inv.invoice_date = local_today() - timedelta(days=3)
        db.session.commit()
    return owing


def _form(reward="", amount="150"):
    return {"line_desc": "جلسة تنفس", "line_service_id": "", "line_price": "150", "line_qty": "1",
            "line_no_commission": "0", "line_brand_id": "", "line_dose_id": "", "line_vs_id": "",
            "line_dose_number": "", "amount": amount, "method": "cash", "discount_id": "none",
            "points_reward": reward}


def _last(c):
    from app.models import Invoice
    return Invoice.query.filter_by(patient_id=c["ids"]["child"]).order_by(Invoice.id.desc()).first()


def test_nothing_at_the_till_while_points_are_off(owing, desk):  # noqa: F811
    page = desk.get(f"/finance/collect/{owing['ids']['child']}").get_data(as_text=True)
    assert "data-points-till" not in page


def test_the_till_offers_only_discounts_in_reach(pts, desk):  # noqa: F811
    page = desk.get(f"/finance/collect/{pts['ids']['child']}").get_data(as_text=True)
    assert "data-points-till" in page and 'name="points_reward"' in page
    assert 'value="d50" data-value="50.0"' in page and 'value="d500"' in page
    assert 'value="dear"' not in page and 'value="cert"' not in page   # too dear · not a discount
    assert "data-lines-scroll" in page          # the lines scroll in their card on a phone


def test_the_reward_comes_off_this_bill_and_is_written_on_it(pts, desk):  # noqa: F811
    from app.models import ActivityLog, LoyaltyRedemption
    from app.utils import loyalty as ly

    kid = pts["ids"]["child"]
    form = _form("d50", amount="100")
    form["line_service_id"] = str(pts["ids"]["nebul"])
    desk.post(f"/finance/collect/{kid}", data=form, follow_redirects=True)
    with pts["app"].app_context():
        inv = _last(pts)
        assert inv.subtotal == 150 and inv.total == 100 and inv.paid == 100 and inv.status == "paid"
        assert inv.discount_name == "💸 خصم ٥٠"
        assert all((i.commission_amount or 0) <= i.net for i in inv.items)
        (row,) = LoyaltyRedemption.query.all()
        assert (row.invoice_id, row.points, row.value, row.status) == (inv.id, 10, 50, "ok")
        assert ActivityLog.query.filter_by(action="loyalty.redeem").count() == 1
        from app.models import Patient
        b = ly.balance(pts["db"].session.get(Patient, kid))
        assert b["used"] == 10
    # the file shows it on the bill, with no admin undo (a refund undoes it)
    page = pts["sign_in"]("boss").get(f"/patients/{kid}").get_data(as_text=True)
    assert "data-loyalty-inv" in page and "data-loyalty-undo" not in page


def test_a_bill_smaller_than_the_reward_is_refused_and_keeps_the_points(pts, desk):  # noqa: F811
    from app.models import LoyaltyRedemption

    desk.post(f"/finance/collect/{pts['ids']['child']}", data=_form("d500"))
    with desk.session_transaction() as sess:
        assert ("warning", "الفاتورة أقل من قيمة خصم النقاط، فماتخصمش ومااتاخدتش نقاط.") in sess.get("_flashes", [])
    with pts["app"].app_context():
        inv = _last(pts)
        assert inv.total == 150 and inv.paid == 150
        assert LoyaltyRedemption.query.count() == 0


def test_the_server_checks_again(pts, desk):  # noqa: F811
    from app.models import LoyaltyRedemption

    for key in ("dear", "cert", "nope"):
        desk.post(f"/finance/collect/{pts['ids']['child']}", data=_form(key), follow_redirects=True)
    with pts["app"].app_context():
        assert LoyaltyRedemption.query.count() == 0
        assert all(i.discount_piastres == 0 for i in _last(pts).items)


def test_a_discount_is_not_taken_from_the_file(pts, desk):  # noqa: F811
    from app.models import LoyaltyRedemption

    kid = pts["ids"]["child"]
    page = desk.get(f"/patients/{kid}").get_data(as_text=True)
    assert "data-loyalty-till" in page                       # the way to the till
    desk.post(f"/patients/{kid}/loyalty/redeem", data={"reward": "d50"})
    with pts["app"].app_context():
        assert LoyaltyRedemption.query.count() == 0


def test_a_bill_refunded_whole_gives_the_points_back(pts, desk):  # noqa: F811
    from app.models import ActivityLog, LoyaltyRedemption, Payment
    from app.utils import refunds

    desk.post(f"/finance/collect/{pts['ids']['child']}", data=_form("d50", amount="100"),
              follow_redirects=True)
    with pts["app"].app_context():
        db = pts["db"]
        inv = _last(pts)
        db.session.add(Payment(invoice_id=inv.id, amount=50, kind="refund"))
        db.session.flush()
        db.session.refresh(inv)
        assert refunds.close_if_emptied(inv) is False             # half back: nothing returns
        assert LoyaltyRedemption.query.one().status == "ok"
        db.session.add(Payment(invoice_id=inv.id, amount=50, kind="refund"))
        db.session.flush()
        db.session.refresh(inv)
        assert refunds.close_if_emptied(inv) is True
        db.session.commit()
        row = LoyaltyRedemption.query.one()
        assert row.status == "cancel" and inv.invoice_number in row.note
        assert ActivityLog.query.filter_by(action="loyalty.returned").count() == 1
