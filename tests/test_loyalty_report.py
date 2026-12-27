"""«تقرير نقاط الولاء» — LOYALTY_PLAN.md ن-٥.

Held here:

* the period: points earned from money (whole steps per family or child)
  and from doses at the clinic, points taken and how many times, the value
  of the discounts and how much of it was on a bill, and those returned;
* today: the points families hold inside the validity, and what they would
  cost if all went on the best discount on offer, within each reward's limit;
* the doors: the reports list and the points settings; whoever opens the
  reports sees it.
"""
import json
from datetime import datetime, timedelta

from tests.test_loyalty_points import _dose, _pay, _turn_on

R = [{"key": "d50", "kind": "disc", "icon": "💸", "ar": "خصم ٥٠", "en": "50 off", "cost": 10, "value": 50,
      "on": True, "from": "", "to": "", "limit": 2},
     {"key": "cert", "kind": "cert", "icon": "🎁", "ar": "شهادة", "en": "Cert", "cost": 5, "value": 0,
      "on": True, "from": "", "to": "", "limit": 0}]


def _world(clinic):
    """The child: 2,350 paid this month (23 points at 100 → 1) and one dose
    (5 points); a cert taken (5), a discount on a bill (10, 50 pounds), and
    a cert cancelled."""
    from app.extensions import db
    from app.models import LoyaltyRedemption, Patient, Setting

    _turn_on(clinic, pts_vax=5)
    pid = clinic["ids"]["child"]
    with clinic["app"].app_context():
        Setting.set("pts_rewards", json.dumps(R, ensure_ascii=False))
        db.session.commit()
        unit = f"f:{db.session.get(Patient, pid).family_id}" if db.session.get(Patient, pid).family_id else f"p:{pid}"
    iid = _pay(clinic, pid, 2000)
    _pay(clinic, pid, 350, number="INV-L-2")
    _pay(clinic, pid, 9000, days_ago=400, number="INV-L-old")       # before the validity and the period
    _dose(clinic, pid)
    with clinic["app"].app_context():
        now = datetime.utcnow()
        db.session.add_all([
            LoyaltyRedemption(unit=unit, patient_id=pid, reward="cert", title="🎁 شهادة", points=5, created_at=now),
            LoyaltyRedemption(unit=unit, patient_id=pid, reward="d50", title="💸 خصم ٥٠", points=10, value=50,
                              invoice_id=iid, created_at=now),
            LoyaltyRedemption(unit=unit, patient_id=pid, reward="cert", title="🎁 شهادة", points=5, status="cancel",
                              created_at=now)])
        db.session.commit()
    return unit


def test_the_period_and_what_the_clinic_owes(clinic):
    from app.utils import loyalty as ly
    from app.utils.clock import local_today

    unit = _world(clinic)
    today = local_today()
    with clinic["app"].app_context():
        rep = ly.report(today - timedelta(days=7), today)
        assert (rep["earned_money"], rep["earned_vax"], rep["earned"], rep["families"]) == (23, 5, 28, 1)
        assert (rep["used"], rep["used_n"], rep["returned"], rep["returned_n"]) == (15, 2, 5, 1)
        assert (rep["disc_value"], rep["disc_on_bill"]) == (50, 50)
        assert {r["key"]: (r["n"], r["points"]) for r in rep["rewards"]} == {"cert": (1, 5), "d50": (1, 10)}
        # today: 28 earned − 15 taken = 13 held; one d50 left in its limit of 2 → 50 pounds
        assert (rep["owed"], rep["holders"], rep["owed_value"]) == (13, 1, 50)
        (top,) = rep["top"]
        assert (top["unit"], top["balance"], top["worth"]) == (unit, 13, 50)
        # the balance on the child's file says the same
        from app.extensions import db
        from app.models import Patient
        assert ly.balance(db.session.get(Patient, clinic["ids"]["child"]))["balance"] == 13
        # an earlier period knows nothing of this month
        old = ly.report(today - timedelta(days=500), today - timedelta(days=300))
        assert old["used"] == 0 and old["earned_money"] == 90


def test_the_limit_caps_what_the_balance_is_worth(clinic):
    from app.extensions import db
    from app.models import Setting
    from app.utils import loyalty as ly
    from app.utils.clock import local_today

    _world(clinic)
    with clinic["app"].app_context():
        rows = [dict(R[0], limit=1), R[1]]                              # the one d50 already taken
        Setting.set("pts_rewards", json.dumps(rows, ensure_ascii=False))
        db.session.commit()
        rep = ly.report(local_today(), local_today())
        assert rep["owed"] == 13 and rep["owed_value"] == 0


def test_the_screen_and_its_doors(clinic):
    _world(clinic)
    boss = clinic["sign_in"]("boss")
    page = boss.get("/reports/loyalty").get_data(as_text=True)
    assert "data-loyalty-report" in page and 'data-ly-earned="28"' in page and 'data-ly-owed="13"' in page
    assert 'data-ly-reward="d50"' in page and "data-ly-row=" in page and "data-ly-off" not in page
    assert "reports/loyalty" in boss.get("/settings/loyalty").get_data(as_text=True)
    from app.utils import report_catalog
    assert any(e[0] == "reports.loyalty" for e in report_catalog.CATALOG)


def test_off_still_reports_what_happened(clinic):
    from app.extensions import db
    from app.models import Setting

    _world(clinic)
    with clinic["app"].app_context():
        Setting.set("pts_on", "0")
        db.session.commit()
    page = clinic["sign_in"]("boss").get("/reports/loyalty").get_data(as_text=True)
    assert "data-ly-off" in page and 'data-ly-used="15"' in page


def test_the_guide_says_how():
    from app.utils import handbook
    src = open(handbook.__file__, encoding="utf-8").read()
    assert "تقرير نقاط الولاء" in src and "Loyalty points report" in src
