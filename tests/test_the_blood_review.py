"""لوح أمراض الدم بعد مراجعة صاحب العيادة — SPECIALTY_REVIEW_PLAN (١ ديسمبر ٢٠٢٦).

He ticked all three:

* «تاريخ آخر نقل» and «تأخّر عن موعد النقل»: the newest transfusion on file
  (the panel's date or the hospital's transfusion log) plus the interval the
  doctor wrote;
* the iron chelator (ATC V03AC) per kg on the newest weight, the number only;
* a medicine on the clinic's own G6PD list written for a child with G6PD
  deficiency on file — the list is the clinic's, nothing is shipped.
"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import _fired, _reading, specialty  # noqa: E402,F401


def _visit(c, days_ago):
    from app.models import Visit
    from app.utils.clock import local_today

    v = Visit(patient_id=c["ids"]["child"], doctor_id=c["ids"]["doctor"],
              visit_date=local_today() - timedelta(days=days_ago), status="completed")
    c["db"].session.add(v)
    c["db"].session.flush()
    return v


# ------------------------------------------------------- the transfusion --
def test_late_for_the_transfusion(specialty):
    from app.utils.clock import local_today

    _reading(specialty, "last_transfusion_date", text=(local_today() - timedelta(days=30)).isoformat())
    assert "tx_late" not in _fired(specialty, ["haematology"]), "no interval written: nothing to be late for"
    _reading(specialty, "tx_interval", num=21)
    assert "tx_late" in _fired(specialty, ["haematology"]), "21 days after a transfusion 30 days ago"
    _reading(specialty, "tx_interval", num=35)
    assert "tx_late" not in _fired(specialty, ["haematology"])


def test_the_hospitals_log_counts_too(specialty):
    from app.models import BloodRequest, Transfusion

    _reading(specialty, "tx_interval", num=21)
    _reading(specialty, "last_transfusion_date",
             text=(datetime.utcnow().date() - timedelta(days=40)).isoformat())
    assert "tx_late" in _fired(specialty, ["haematology"])
    with specialty["app"].app_context():
        req = BloodRequest(patient_id=specialty["ids"]["child"], product="prbc", indication="ثلاسيميا")
        specialty["db"].session.add(req)
        specialty["db"].session.flush()
        specialty["db"].session.add(Transfusion(request_id=req.id, patient_id=specialty["ids"]["child"],
                                                started_at=datetime.utcnow() - timedelta(days=5)))
        specialty["db"].session.commit()
    assert "tx_late" not in _fired(specialty, ["haematology"]), "transfused five days ago on the ward"


# ------------------------------------------------------- the chelator -----
def test_the_chelator_per_kg(specialty):
    from app.models import Drug, GenericDrug, GrowthRecord, VisitMedication
    from app.utils import blood_care
    from app.utils.clock import local_today

    with specialty["app"].app_context():
        db = specialty["db"]
        g = GenericDrug(name_ar="ديفيراسيروكس", name_en="Deferasirox", atc_code="V03AC03", routes="oral")
        db.session.add(g)
        db.session.flush()
        d = Drug(trade_name="Exjade", generic_id=g.id, form="tablet", strength="500 mg")
        db.session.add(d)
        db.session.flush()
        v = _visit(specialty, 20)
        db.session.add(VisitMedication(visit_id=v.id, patient_id=v.patient_id, drug_id=d.id,
                                       name="Exjade 500", dose="1", frequency="مرة يومياً"))
        db.session.add(GrowthRecord(patient_id=v.patient_id, record_date=local_today(), weight_kg=25))
        db.session.commit()
        rows = blood_care.per_kg(specialty["ids"]["child"], "V03AC")
    assert rows and rows[0]["name"] == "Exjade 500"
    if rows[0]["mg_day"] is not None:
        assert rows[0]["per_kg"] == round(rows[0]["mg_day"] / 25, 1)


# ------------------------------------------------------------ G6PD --------
def _g6pd_setup(c, on_file=True, listed=True):
    from app.models import Drug, GenericDrug, Patient, VisitMedication
    from app.utils import blood_care

    with c["app"].app_context():
        db = c["db"]
        g = GenericDrug(name_ar="نيتروفورانتوين", name_en="Nitrofurantoin", atc_code="J01XE01", routes="oral")
        db.session.add(g)
        db.session.flush()
        d = Drug(trade_name="Macrofuran", generic_id=g.id, form="capsule")
        db.session.add(d)
        db.session.flush()
        if listed:
            blood_care.set_avoid_ids([g.id])
        if on_file:
            db.session.get(Patient, c["ids"]["child"]).chronic_diseases = "أنيميا الفول (نقص G6PD)"
        v = _visit(c, 3)
        db.session.add(VisitMedication(visit_id=v.id, patient_id=v.patient_id, drug_id=d.id, name="Macrofuran"))
        db.session.commit()
        return g.id


def test_g6pd_only_with_the_clinics_list_and_the_childs_file(specialty):
    _g6pd_setup(specialty, on_file=True, listed=False)
    assert "g6pd_rx" not in _fired(specialty, ["haematology"]), "the program ships no list"


def test_g6pd_fires_for_a_listed_medicine(specialty):
    _g6pd_setup(specialty)
    assert "g6pd_rx" in _fired(specialty, ["haematology"])
    assert "g6pd_rx" not in _fired(specialty, ["haematology"], patient_id=specialty["ids"]["other_child"])


def test_g6pd_not_without_the_deficiency_on_file(specialty):
    _g6pd_setup(specialty, on_file=False)
    assert "g6pd_rx" not in _fired(specialty, ["haematology"])


def test_the_list_screen(specialty):
    from app.models import GenericDrug
    from app.utils import blood_care

    with specialty["app"].app_context():
        g = GenericDrug(name_ar="دابسون", name_en="Dapsone", atc_code="J04BA02", routes="oral")
        specialty["db"].session.add(g)
        specialty["db"].session.commit()
        gid = g.id
    boss = specialty["sign_in"]("boss")
    assert "data-to-g6pd" in boss.get("/panels/alerts").get_data(as_text=True)
    page = boss.get("/panels/g6pd").get_data(as_text=True)
    assert "data-g6pd-empty" in page
    page = boss.get("/panels/g6pd?q=Dapsone").get_data(as_text=True)
    assert f'data-g6pd-found="{gid}"' in page
    boss.post("/panels/g6pd", data={"generic_id": gid})
    with specialty["app"].app_context():
        assert blood_care.avoid_ids() == [gid]
    boss.post("/panels/g6pd", data={"generic_id": gid, "action": "remove"})
    with specialty["app"].app_context():
        assert blood_care.avoid_ids() == []
    assert specialty["sign_in"]("doc").get("/panels/g6pd").status_code in (302, 403)
