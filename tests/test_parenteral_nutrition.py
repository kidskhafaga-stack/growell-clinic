"""التغذية الوريدية (TPN_PLAN.md ت-١) — صاحب العيادة، ١٣ ديسمبر ٢٠٢٦:
«اكتب الخطة وابدأ، والتمريض ميعلقش قبل تحضير الصيدلي».

* الحساب بس: المحلول والدهون ومعدلهم، وتركيز الدكستروز والأحماض الأمينية،
  وسعرات غير البروتين من معاملات مكتوبة في مصدر — ومن غير أي هدف.
* الطبيب يكتب، الصيدلي يراجع (مش اللي كتب)، الصيدلي يحضّر، وبعدين بس
  التمريض يعلّق — والمنع في السيرفر، مش في الزرار.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

ORDER = {"weight_kg": "1.0", "fluid_ml_kg": "150", "gir": "6", "aqueous_hours": "24",
         "amino_g_kg": "3", "lipid_g_kg": "3", "lipid_pct": "20", "lipid_hours": "24",
         "sodium": "3", "calcium": "1.5"}


@pytest.fixture()
def ward(clinic):
    from app.models import Patient, Setting, User
    from app.models.place import Bed, Space, Unit
    from app.utils import beds as place

    db = clinic["db"]
    with clinic["app"].app_context():
        for module in ("observations", "beds", "nicu", "pharmacy"):
            Setting.set(f"mod_enabled:{module}", "1")
        for username, role, name in (("nurse", "nursing", "الممرضة"),
                                     ("pharm", "pharmacy", "الصيدلي")):
            user = User(username=username, full_name=name, role=role, is_active=True)
            user.set_password("secret")
            db.session.add(user)
        unit = Unit(name="الحضّانات", kind="nicu")
        db.session.add(unit)
        db.session.flush()
        space = Space(unit_id=unit.id, name="الصالة", kind="bay")
        db.session.add(space)
        db.session.flush()
        bed = Bed(space_id=space.id, name="ح١", kind="incubator")
        db.session.add(bed)
        db.session.flush()
        stay = place.admit(db.session.get(Patient, clinic["ids"]["child"]), bed)
        db.session.commit()
        clinic["stay"] = stay.id
    return clinic


def _order(env):
    from app.models import TpnOrder

    return env["db"].session.query(TpnOrder).order_by(TpnOrder.id.desc()).first()


def _write(env, **changes):
    data = dict(ORDER, **changes)
    return env["sign_in"]("doc").post(f"/beds/stay/{env['stay']}/tpn", data=data)


# --- the arithmetic ---------------------------------------------------------

def test_the_arithmetic_of_one_bag(clinic):
    from app.utils import tpn

    with clinic["app"].app_context():
        numbers = tpn.read(ORDER)
        c = tpn.work(numbers, dextrose="hydrated")
    assert c["lipid_ml_kg"] == 15.0          # 3 g ÷ 20%
    assert c["aq_ml_kg"] == 135.0            # 150 − 15
    assert c["glucose_g_kg"] == 8.64         # 6 × 60 × 24 ÷ 1000
    assert c["dextrose_pct"] == 6.4          # 8.64 ÷ 135
    assert c["amino_pct"] == 2.22            # 3 ÷ 135
    assert abs(c["aq_rate"] - 5.625) < 0.01  # 135 mL ÷ 24 h
    assert abs(c["lipid_rate"] - 0.625) < 0.01
    assert c["electrolytes"] == [("sodium", 3.0, 3.0), ("calcium", 1.5, 1.5)]
    assert c["glucose_kcal"] == 29.4         # 8.64 × 3.4
    assert c["lipid_kcal"] == 30.0           # 3 g × 10 (20% emulsion)
    assert c["npe_kcal"] == 59.4


def test_a_shorter_infusion_carries_the_gir_over_its_own_hours(clinic):
    from app.utils import tpn

    with clinic["app"].app_context():
        c = tpn.work(tpn.read(dict(ORDER, aqueous_hours="12", weight_kg="2")), dextrose="anhydrous")
    assert c["glucose_g_kg"] == 4.32          # 6 × 60 × 12 ÷ 1000
    assert c["aq_ml_day"] == 270.0
    assert abs(c["aq_rate"] - 22.5) < 0.01   # 270 mL ÷ 12 h
    assert c["glucose_kcal"] == 17.3         # 4.32 × 4


def test_energy_is_not_guessed(clinic):
    from app.utils import tpn

    with clinic["app"].app_context():
        assert tpn.dextrose_form() is None
        c = tpn.work(tpn.read(ORDER))
        assert c["glucose_kcal"] is None and c["npe_kcal"] is None
        c = tpn.work(tpn.read(dict(ORDER, lipid_pct="10")), dextrose="hydrated")
        assert c["lipid_kcal"] is None and c["npe_kcal"] is None
        c = tpn.work(tpn.read(dict(ORDER, lipid_g_kg="")), dextrose="hydrated")
        assert c["lipid_kcal"] == 0.0 and c["npe_kcal"] == c["glucose_kcal"]


@pytest.mark.parametrize("changes,why", [
    ({"gir": ""}, "missing_gir"),
    ({"gir": "60"}, "range_gir"),
    ({"fluid_ml_kg": "1500"}, "range_fluid_ml_kg"),
    ({"amino_g_kg": "abc"}, "number_amino_g_kg"),
    ({"lipid_pct": ""}, "missing_lipid_pct"),
    ({"lipid_hours": ""}, "missing_lipid_hours"),
    ({"fluid_ml_kg": "10"}, "no_aqueous"),
])
def test_a_bad_order_is_refused(clinic, changes, why):
    from app.utils import tpn

    with clinic["app"].app_context():
        with pytest.raises(tpn.TpnError) as err:
            tpn.read(dict(ORDER, **changes))
    assert str(err.value) == why


# --- the order of work --------------------------------------------------------

def test_the_nurse_cannot_hang_before_the_pharmacy_prepares(ward):
    _write(ward)
    with ward["app"].app_context():
        oid = _order(ward).id
    nurse = ward["sign_in"]("nurse")
    nurse.post(f"/beds/tpn/{oid}/hang")
    with ward["app"].app_context():
        assert _order(ward).hung_at is None
    pharm = ward["sign_in"]("pharm")
    pharm.post(f"/pharmacy/tpn/{oid}/verify")
    nurse.post(f"/beds/tpn/{oid}/hang")
    with ward["app"].app_context():
        row = _order(ward)
        assert row.verified_at and row.hung_at is None
    pharm.post(f"/pharmacy/tpn/{oid}/prepare", data={"batch": "B-12"})
    nurse.post(f"/beds/tpn/{oid}/hang")
    with ward["app"].app_context():
        row = _order(ward)
        assert row.prepared_at and row.batch == "B-12" and row.hung_at
        assert row.stage == "hung"
        from app.models import ActivityLog
        done = {a.action for a in ActivityLog.query.filter_by(entity="tpn_order").all()}
    assert {"tpn_written", "tpn_verified", "tpn_prepared", "tpn_hung"} <= done


def test_prepare_needs_a_verified_order_and_the_writer_cannot_verify(ward):
    from app.models import User
    from app.utils import tpn

    _write(ward)
    with ward["app"].app_context():
        row = _order(ward)
        doc = ward["db"].session.get(User, ward["ids"]["doctor"])
        with pytest.raises(tpn.TpnError) as err:
            tpn.prepare(row)
        assert str(err.value) == "not_verified"
        with pytest.raises(tpn.TpnError) as err:
            tpn.verify(row, user=doc)
        assert str(err.value) == "own_order"


def test_a_bag_past_its_use_by_time_is_not_hung(ward):
    from app.utils import tpn

    _write(ward)
    with ward["app"].app_context():
        row = _order(ward)
        now = datetime.utcnow()
        tpn.verify(row, now=now)
        tpn.prepare(row, use_by=now + timedelta(hours=1), now=now)
        with pytest.raises(tpn.TpnError) as err:
            tpn.hang(row, now=now + timedelta(hours=2))
        assert str(err.value) == "expired"
        with pytest.raises(tpn.TpnError) as err:
            tpn.prepare(row, now=now)
        assert str(err.value) == "already_prepared"


def test_a_change_is_a_new_order_and_the_old_one_stops(ward):
    from app.models import TpnOrder

    _write(ward)
    _write(ward, gir="7")
    with ward["app"].app_context():
        rows = TpnOrder.query.order_by(TpnOrder.id).all()
        assert len(rows) == 2
        assert rows[0].stop_reason == "replaced" and rows[0].stage == "stopped"
        assert rows[1].is_open and rows[1].gir == 7.0


def test_only_a_prescriber_writes_and_only_the_nurse_side_hangs(ward):
    from app.models import TpnOrder

    r = ward["sign_in"]("nurse").post(f"/beds/stay/{ward['stay']}/tpn", data=ORDER)
    assert r.status_code == 403
    r = ward["sign_in"]("pharm").post(f"/beds/stay/{ward['stay']}/tpn", data=ORDER)
    assert r.status_code == 403
    with ward["app"].app_context():
        assert TpnOrder.query.count() == 0


# --- the screens and their doors -------------------------------------------

def test_the_stay_card_says_why_it_cannot_be_hung_yet(ward):
    _write(ward)
    page = ward["sign_in"]("nurse").get(f"/beds/admission/{ward['stay']}").get_data(as_text=True)
    assert "data-tpn " in page or "data-tpn>" in page
    assert "data-tpn-wait" in page and "data-tpn-hang" not in page
    assert "6.4%" in page                     # dextrose of the aqueous part
    with ward["app"].app_context():
        oid = _order(ward).id
    pharm = ward["sign_in"]("pharm")
    pharm.post(f"/pharmacy/tpn/{oid}/verify")
    pharm.post(f"/pharmacy/tpn/{oid}/prepare", data={"batch": "B-1"})
    page = ward["sign_in"]("nurse").get(f"/beds/admission/{ward['stay']}").get_data(as_text=True)
    assert "data-tpn-hang" in page and "data-tpn-wait" not in page


def test_the_pharmacy_list_and_its_door(ward):
    _write(ward)
    pharm = ward["sign_in"]("pharm")
    board = pharm.get("/pharmacy/ward").get_data(as_text=True)
    assert "data-to-tpn" in board
    page = pharm.get("/pharmacy/tpn").get_data(as_text=True)
    assert 'data-tpn-list="verify"' in page and "data-tpn-verify" in page
    assert "data-tpn-prepare" not in page
    pharm.post("/pharmacy/tpn/dextrose", data={"form": "hydrated"})
    with ward["app"].app_context():
        from app.utils import tpn
        assert tpn.dextrose_form() == "hydrated"
    page = ward["sign_in"]("doc").get(f"/beds/admission/{ward['stay']}").get_data(as_text=True)
    assert "59.4 kcal/kg/d" in page


def test_no_pharmacy_screen_without_beds(clinic):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("mod_enabled:pharmacy", "1")
        Setting.set("mod_enabled:beds", "0")
        clinic["db"].session.commit()
    assert clinic["sign_in"]("boss").get("/pharmacy/tpn").status_code == 404


def test_the_handbook_names_it():
    from app.utils import handbook

    text = open(handbook.__file__, encoding="utf-8").read()
    assert "التغذية الوريدية (TPN" in text
