"""نقاط الولاء في ملف الطفل — LOYALTY_PLAN.md ن-٢.

Held here:

* nothing shows on the file while points are off;
* the money tab shows the balance, where it came from, the family and the
  rewards; whoever takes money redeems, and every rule is checked again on
  the server (not live, maxed, short);
* only the admin cancels, and the points come back; the row stays.
"""
import json
from datetime import datetime

from tests.test_loyalty_points import _dose, _pay, _turn_on


def _rewards(clinic, rows):
    from app.extensions import db
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("pts_rewards", json.dumps(rows, ensure_ascii=False))
        db.session.commit()


R = [{"key": "disc", "kind": "disc", "icon": "💸", "ar": "خصم ٥٠", "en": "50 off", "cost": 10, "value": 50,
      "on": True, "from": "", "to": "", "limit": 1},
     {"key": "big", "kind": "gift", "icon": "🎁", "ar": "هدية كبيرة", "en": "Big gift", "cost": 500, "value": 0,
      "on": True, "from": "", "to": "", "limit": 0},
     {"key": "old", "kind": "gift", "icon": "", "ar": "قديمة", "en": "Old", "cost": 1, "value": 0,
      "on": True, "from": "", "to": "2001-01-01", "limit": 0}]


def test_nothing_on_the_file_while_points_are_off(clinic):
    kid = clinic["ids"]["child"]
    page = clinic["sign_in"]("boss").get(f"/patients/{kid}").get_data(as_text=True)
    assert "data-loyalty-card" not in page


def test_the_desk_redeems_and_the_admin_cancels(clinic):
    from app.extensions import db
    from app.models import ActivityLog, LoyaltyRedemption

    kid = clinic["ids"]["child"]
    _turn_on(clinic)
    _rewards(clinic, R)
    _pay(clinic, kid, 1000)                  # 10
    _dose(clinic, kid)                       # 5 → 15

    desk = clinic["sign_in"]("desk")
    page = desk.get(f"/patients/{kid}").get_data(as_text=True)
    assert 'data-loyalty-balance="15"' in page and 'data-loyalty-r="disc"' in page
    assert 'data-loyalty-r="old"' not in page            # out of its dates
    assert "data-loyalty-redeem" in page and "data-loyalty-hidden" in page
    assert "data-loyalty-undo" not in page

    # rules checked on the server: a reward out of its dates, one too dear
    for key in ("old", "big", "nope"):
        desk.post(f"/patients/{kid}/loyalty/redeem", data={"reward": key})
    with clinic["app"].app_context():
        assert LoyaltyRedemption.query.count() == 0

    got = desk.post(f"/patients/{kid}/loyalty/redeem", data={"reward": "disc", "note": "<b>INV-9</b>"})
    assert got.status_code == 302 and got.headers["Location"].endswith("#loyalty")
    page = desk.get(f"/patients/{kid}").get_data(as_text=True)
    assert 'data-loyalty-balance="5"' in page and "data-loyalty-maxed" in page
    desk.post(f"/patients/{kid}/loyalty/redeem", data={"reward": "disc"})          # limit 1
    with clinic["app"].app_context():
        rows = LoyaltyRedemption.query.all()
        assert len(rows) == 1 and rows[0].note == "bINV-9/b" and rows[0].points == 10 and rows[0].value == 50
        assert rows[0].unit == f"p:{kid}"
        rid = rows[0].id
        assert ActivityLog.query.filter_by(action="loyalty.redeem").count() == 1

    assert desk.post(f"/patients/{kid}/loyalty/{rid}/cancel").status_code == 403
    boss = clinic["sign_in"]("boss")
    assert "data-loyalty-undo" in boss.get(f"/patients/{kid}").get_data(as_text=True)
    boss.post(f"/patients/{kid}/loyalty/{rid}/cancel")
    with clinic["app"].app_context():
        row = db.session.get(LoyaltyRedemption, rid)
        assert row.status == "cancel" and row.cancelled_at is not None
        assert ActivityLog.query.filter_by(action="loyalty.cancel").count() == 1
    page = boss.get(f"/patients/{kid}").get_data(as_text=True)
    assert 'data-loyalty-balance="15"' in page and "lyc-h--off" in page


def test_the_family_card_names_the_brothers(clinic):
    from datetime import date

    from app.extensions import db
    from app.models import Family, Patient

    kid = clinic["ids"]["child"]
    _turn_on(clinic)
    with clinic["app"].app_context():
        fam = Family(family_name="الشمري")
        db.session.add(fam)
        db.session.flush()
        db.session.add(Patient(patient_number="PB2", full_name="يوسف", gender="male",
                               date_of_birth=date(2021, 5, 5), family_id=fam.id))
        db.session.get(Patient, kid).family_id = fam.id
        db.session.commit()
    page = clinic["sign_in"]("desk").get(f"/patients/{kid}").get_data(as_text=True)
    assert "data-loyalty-family" in page and "يوسف" in page and "الشمري" in page


def test_a_doctor_without_the_till_sees_no_card(clinic):
    kid = clinic["ids"]["child"]
    _turn_on(clinic)
    doc = clinic["sign_in"]("doc")
    assert "data-loyalty-card" not in doc.get(f"/patients/{kid}").get_data(as_text=True)
    _pay(clinic, kid, 10000)
    assert doc.post(f"/patients/{kid}/loyalty/redeem", data={"reward": "cert"}).status_code in (302, 403)
    from app.models import LoyaltyRedemption
    with clinic["app"].app_context():
        assert LoyaltyRedemption.query.count() == 0
