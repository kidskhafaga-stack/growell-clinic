"""نقاط الولاء — LOYALTY_PLAN.md ن-١ (المحرك والإعدادات).

The owner (26 Dec) sent the handoff from the vaccination program. Held here:

* off out of the box, and nothing changes for a clinic that never turns it on;
* points come from money actually paid (less refunds) and from doses given
  here — not outside, not unpaid bills;
* a family shares one balance, the window drops old points, a taken reward
  is subtracted and a cancelled one stops counting;
* the reward list is checked before it is kept, a reward taken before cannot
  be deleted, and every change is logged.
"""
from datetime import date, datetime, timedelta


def _ids(clinic):
    return clinic["ids"]


def _pay(clinic, pid, amount, kind="payment", days_ago=0, number=None):
    from app.extensions import db
    from app.models import Invoice, Payment

    with clinic["app"].app_context():
        inv = Invoice(invoice_number=number or f"INV-L-{pid}-{amount}-{kind}-{days_ago}", patient_id=pid, status="paid")
        db.session.add(inv)
        db.session.flush()
        db.session.add(Payment(invoice_id=inv.id, amount=amount, kind=kind,
                               paid_at=datetime.utcnow() - timedelta(days=days_ago)))
        db.session.commit()
        return inv.id


def _dose(clinic, pid, days_ago=0, outside=False):
    from app.extensions import db
    from app.models import PatientVaccine
    from app.utils.clock import local_today

    i = _ids(clinic)
    with clinic["app"].app_context():
        db.session.add(PatientVaccine(patient_id=pid, vaccine_id=i["pcv"], brand_id=i["brand"], dose_number=1,
                                      given_date=local_today() - timedelta(days=days_ago), event_type="given",
                                      given_outside=outside))
        db.session.commit()


def _bal(clinic, pid=None):
    from app.extensions import db
    from app.models import Patient
    from app.utils import loyalty as ly

    with clinic["app"].app_context():
        return ly.balance(db.session.get(Patient, pid or _ids(clinic)["child"]))


def _turn_on(clinic, **extra):
    from app.extensions import db
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("pts_on", "1")
        for k, v in extra.items():
            Setting.set(k, str(v))
        db.session.commit()


def test_off_out_of_the_box(clinic):
    from app.utils import loyalty as ly

    with clinic["app"].app_context():
        c = ly.cfg()
    assert c["on"] is False and c["show"] is False
    assert (c["money_unit"], c["pts_money"], c["pts_vax"], c["days"]) == (100, 1, 5, 365)


def test_points_from_money_paid_and_doses_given_here(clinic):
    kid = _ids(clinic)["child"]
    _turn_on(clinic)
    _pay(clinic, kid, 750)                   # 7 points
    _pay(clinic, kid, 150, kind="refund")    # back: 600 → 6 points
    _dose(clinic, kid)                       # 5
    _dose(clinic, kid, outside=True)         # given elsewhere: nothing
    b = _bal(clinic)
    assert (b["paid"], b["p_money"], b["doses"], b["p_vax"]) == (600.0, 6, 1, 5)
    assert b["balance"] == 11 and b["unit"]["kind"] == "child"
    assert [x["kind"] for x in b["recent"]] == ["earn"] and b["recent"][0]["pts"] == 11


def test_old_points_drop_out_and_soon_to_expire_is_told(clinic):
    kid = _ids(clinic)["child"]
    _turn_on(clinic, pts_days=60)
    _pay(clinic, kid, 500, days_ago=90)      # outside the window
    _dose(clinic, kid, days_ago=50)          # inside, in the first 30 days of the window → soon
    _dose(clinic, kid, days_ago=5)
    b = _bal(clinic)
    assert b["balance"] == 10 and b["p_money"] == 0
    assert b["soon"] == 5
    from app.utils.clock import local_today
    with clinic["app"].app_context():
        today = local_today()
    assert b["soon_by"] == today - timedelta(days=50) + timedelta(days=60)


def test_the_family_shares_one_balance(clinic):
    from app.extensions import db
    from app.models import Family, Patient

    kid = _ids(clinic)["child"]
    _turn_on(clinic)
    with clinic["app"].app_context():
        fam = Family(family_name="عيلة النقاط")
        db.session.add(fam)
        db.session.flush()
        brother = Patient(patient_number="PB", full_name="أخ", gender="male", date_of_birth=date(2022, 1, 1),
                          family_id=fam.id)
        db.session.add(brother)
        db.session.get(Patient, kid).family_id = fam.id
        db.session.commit()
        bro = brother.id
    _pay(clinic, kid, 300)
    _dose(clinic, bro)
    a, b = _bal(clinic, kid), _bal(clinic, bro)
    assert a["balance"] == b["balance"] == 8
    assert a["unit"]["unit"] == b["unit"]["unit"] and a["unit"]["kind"] == "family"


def test_taken_rewards_count_limits_and_worth(clinic):
    import json

    from app.extensions import db
    from app.models import LoyaltyRedemption, Setting

    kid = _ids(clinic)["child"]
    _turn_on(clinic)
    with clinic["app"].app_context():
        Setting.set("pts_rewards", json.dumps([
            {"key": "disc", "kind": "disc", "icon": "", "ar": "خصم", "en": "Off", "cost": 100, "value": 100,
             "on": True, "from": "", "to": "", "limit": 2},
            {"key": "big", "kind": "gift", "icon": "", "ar": "هدية", "en": "Gift", "cost": 400, "value": 0,
             "on": True, "from": "", "to": "", "limit": 0},
            {"key": "late", "kind": "gift", "icon": "", "ar": "بعدين", "en": "Later", "cost": 1, "value": 0,
             "on": True, "from": "2999-01-01", "to": "", "limit": 0}]))
        db.session.commit()
    _pay(clinic, kid, 35000)                 # 350 points
    b = _bal(clinic)
    assert [r["key"] for r in b["rewards"]] == ["disc", "big"]      # «late» not yet
    assert b["worth"] == 200.0                                       # limit 2 × 100
    assert b["next"]["key"] == "big"
    with clinic["app"].app_context():
        for _ in range(2):
            db.session.add(LoyaltyRedemption(unit=f"p:{kid}", patient_id=kid, reward="disc", points=100, title="خصم"))
        db.session.add(LoyaltyRedemption(unit=f"p:{kid}", patient_id=kid, reward="disc", points=100, status="cancel"))
        db.session.commit()
    b = _bal(clinic)
    assert b["balance"] == 150 and b["used"] == 200
    disc = [r for r in b["rewards"] if r["key"] == "disc"][0]
    assert disc["maxed"] and not disc["can"] and b["worth"] == 0
    assert [x["pts"] for x in b["recent"] if x["kind"] == "use"] == [-100, -100]


def test_the_reward_list_is_checked_before_it_is_kept(clinic):
    import pytest

    from app.utils import loyalty as ly

    ok = {"ar": "خصم", "en": "Off", "cost": "100", "value": "50", "kind": "disc"}
    with clinic["app"].app_context():
        for bad, key in (({**ok, "en": ""}, "loyalty.err_names"), ({**ok, "cost": "0"}, "loyalty.err_cost"),
                         ({**ok, "value": "0"}, "loyalty.err_disc_value"),
                         ({**ok, "from": "2027-02-01", "to": "2027-01-01"}, "loyalty.err_dates"),
                         ({**ok, "cost": "x"}, "loyalty.err_numbers")):
            with pytest.raises(ly.RewardError) as e:
                ly.clean_rewards([bad])
            assert e.value.key == key and e.value.n == 1
        with pytest.raises(ly.RewardError):
            ly.clean_rewards([ok] * 16)
        got = ly.clean_rewards([{**ok, "ar": "<b>خصم</b>", "key": "Disc!", "kind": "nope", "value": "0"},
                                {**ok, "key": "disc"}])
    assert got[0]["ar"] == "bخصم/b" and got[0]["kind"] == "gift" and got[0]["key"] == "disc"
    assert got[1]["key"] != "disc"            # keys stay unique


def test_the_settings_screen_saves_logs_and_keeps_used_rewards(clinic):
    from app.extensions import db
    from app.models import ActivityLog, LoyaltyRedemption, Setting
    from app.utils import loyalty as ly

    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/loyalty").get_data(as_text=True)
    assert 'data-loyalty-state="off"' in page and 'data-loyalty-reward="cert"' in page
    assert 'data-loyalty-reward="new"' in page
    assert "data-to-loyalty" in boss.get("/settings/").get_data(as_text=True)

    form = {"on": "1", "show": "", "money_unit": "50", "pts_money": "2", "pts_vax": "10", "days": "5000", "n": "3",
            "r0_key": "cert", "r0_kind": "cert", "r0_ar": "شهادة", "r0_en": "Cert", "r0_cost": "40", "r0_on": "1",
            "r0_order": "2",
            "r1_key": "disc", "r1_kind": "disc", "r1_ar": "خصم", "r1_en": "Off", "r1_cost": "100", "r1_value": "100",
            "r1_on": "", "r1_order": "1",
            "r2_key": "", "r2_kind": "gift", "r2_ar": "", "r2_en": "", "r2_cost": "", "r2_order": "3"}
    assert boss.post("/settings/loyalty", data=form).status_code == 302
    with clinic["app"].app_context():
        c = ly.cfg()
        rw = ly.rewards_all()
        assert c["on"] and not c["show"] and (c["money_unit"], c["pts_money"], c["pts_vax"]) == (50, 2, 10)
        assert c["days"] == 1095                                     # clamped
        assert [r["key"] for r in rw] == ["disc", "cert"] and rw[0]["on"] is False
        assert ActivityLog.query.filter_by(action="settings.loyalty").count() == 1
        db.session.add(LoyaltyRedemption(unit="p:1", patient_id=_ids(clinic)["child"], reward="cert", points=40))
        db.session.commit()

    page = boss.get("/settings/loyalty").get_data(as_text=True)
    assert 'data-loyalty-state="on"' in page
    # deleting the used one is refused, nothing written
    bad = {**form, "r0_remove": "1"}
    boss.post("/settings/loyalty", data=bad)
    with clinic["app"].app_context():
        assert [r["key"] for r in ly.rewards_all()] == ["disc", "cert"]
        assert Setting.get("pts_money_unit") == "50.0"
    # a wrong row is refused with its number
    page = boss.post("/settings/loyalty", data={**form, "r1_en": ""}, follow_redirects=True).get_data(as_text=True)
    # «خصم» is first by its order, so it is reward 1
    assert "المكافأة رقم 1: اكتب الاسم بالعربي والإنجليزي" in page

    desk = clinic["sign_in"]("desk")
    assert desk.get("/settings/loyalty").status_code in (302, 403)
