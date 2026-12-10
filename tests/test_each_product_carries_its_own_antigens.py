"""What is in each vaccine **product**, as data.

The owner, 10 Dec 2026: «كل مستحضر يكون له مكوناته المناعية الخاصة، وليس
مجرد اسم لقاح عام … المكونات قابلة للإضافة والتعديل من لوحة الإدارة … لا
نفترض التكافؤ بين المستحضرات لمجرد اشتراكها في المكونات».

What is held:

* the catalogue's products are read right without anybody ticking anything:
  Hexaxim and Infanrix Hexa from their composition text, the government
  pentavalent from the vaccine's name — whole-cell or acellular pertussis is
  never guessed: where the name does not say, it is «type not recorded»;
* a carrier protein («Vi polysaccharide-TT») is not read as a tetanus dose;
* the clinic's list for a product comes first, is saved only by a prescriber,
  takes one kind of pertussis, and is logged before → after; clearing it goes
  back to reading;
* the polio card reads IPV from the product's list (a clinic hexavalent with
  no composition text now counts; a product the clinic says carries no IPV
  does not), and the measles card reads a product's components;
* the CDC immunodeficiency table reads a clinic vaccine by its live antigens;
* the vaccine's page shows each product's antigens and its source, the
  catalogue shows them in short, and no schedule date moves.
"""
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from app.utils.clock import local_today  # noqa: E402


@pytest.fixture()
def seeded(clinic):
    from app.extensions import db
    from app.utils.vaccines import seed_vaccine_schedules, seed_vaccines

    with clinic["app"].app_context():
        seed_vaccines()
        seed_vaccine_schedules()
        db.session.commit()
    return clinic


def _brand(c, vaccine_code, brand_name=None):
    from app.models import Vaccine

    with c["app"].app_context():
        v = Vaccine.query.filter_by(code=vaccine_code).first()
        b = next(b for b in v.brands
                 if brand_name is None or b.name == brand_name
                 or b.name_en == brand_name)
        return b.id


def _read(c, brand_id):
    from app.extensions import db
    from app.models import VaccineBrand
    from app.utils import vaccine_antigens as va

    with c["app"].app_context():
        b = db.session.get(VaccineBrand, brand_id)
        return va.read(b.vaccine, b)


def test_the_catalogue_is_read_without_anybody_ticking(seeded):
    hexa = _read(seeded, _brand(seeded, "HEXA", "Hexaxim"))
    assert hexa == {"keys": ["diphtheria", "tetanus", "pertussis_ap", "hepb",
                             "hib", "ipv"], "source": "text"}
    pentaxim = _read(seeded, _brand(seeded, "PENTAXIM"))
    assert set(pentaxim["keys"]) == {"diphtheria", "tetanus", "pertussis_ap",
                                     "hib", "ipv"}
    assert "hepb" not in pentaxim["keys"]
    quinvaxem = _read(seeded, _brand(seeded, "PENTA", "Quinvaxem"))
    assert "pertussis_wp" in quinvaxem["keys"]
    assert "ipv" not in quinvaxem["keys"]
    gov_penta = _read(seeded, _brand(seeded, "PENTA", "Government"))
    assert gov_penta["source"] == "code"
    # The name says DTP and nothing about which pertussis — not guessed.
    assert "pertussis" in gov_penta["keys"]
    assert "pertussis_wp" not in gov_penta["keys"]
    assert "pertussis_ap" not in gov_penta["keys"]
    mmrv = _read(seeded, _brand(seeded, "MMRV", "ProQuad"))
    assert mmrv["keys"] == ["measles", "mumps", "rubella", "varicella"]
    dt = _read(seeded, _brand(seeded, "DT"))
    assert dt["keys"] == ["diphtheria", "tetanus"]
    rota = _read(seeded, _brand(seeded, "ROTA", "RotaTeq"))
    assert rota == {"keys": ["rotavirus"], "source": "code"}
    assert _read(seeded, _brand(seeded, "VIT_A"))["keys"] == []


def test_a_carrier_protein_is_not_a_tetanus_dose(seeded):
    from app.utils import vaccine_antigens as va

    assert va.read_text("Typhoid conjugate; Vi polysaccharide-TT") == []
    typhoid = _read(seeded, _brand(seeded, "TYPHOID", "Typbar TCV"))
    assert typhoid["keys"] == ["typhoid"]
    assert va.read_text("Diphtheria toxoid + tetanus toxoid") == [
        "diphtheria", "tetanus"]


def test_every_code_and_token_names_a_known_antigen():
    from app.utils import vaccine_antigens as va
    from app.utils import vaccine_components as vc

    d = va.data()
    known = set(d["order"])
    assert known == set(d["antigens"])
    for keys in list(d["by_code"].values()) + list(d["text_tokens"].values()):
        assert set(keys) <= known
    # The four the measles card counts mean the same thing in both files.
    for code, comps in vc.data()["by_code"].items():
        assert [k for k in d["by_code"][code] if k in comps] == comps
    assert set(d["pertussis_kinds"]) <= known


def test_the_clinic_list_is_saved_by_a_prescriber_and_logged(seeded):
    from app.extensions import db
    from app.models import ActivityLog, VaccineBrand

    bid = _brand(seeded, "PENTA", "Government")
    desk = seeded["sign_in"]("desk")
    resp = desk.post(f"/vaccinations/manage/brand/{bid}/antigens",
                     data={"antigens": ["diphtheria"]})
    assert resp.status_code in (403, 302)
    with seeded["app"].app_context():
        assert db.session.get(VaccineBrand, bid).antigens is None

    doc = seeded["sign_in"]("doc")
    resp = doc.post(f"/vaccinations/manage/brand/{bid}/antigens",
                    data={"antigens": ["pertussis_wp", "pertussis_ap",
                                       "diphtheria"]})
    assert resp.status_code in (302, 303)
    with seeded["app"].app_context():
        assert db.session.get(VaccineBrand, bid).antigens is None

    resp = doc.post(f"/vaccinations/manage/brand/{bid}/antigens",
                    data={"antigens": ["hib", "tetanus", "diphtheria",
                                       "pertussis_wp", "hepb", "junk"]})
    assert resp.status_code in (302, 303)
    assert "#antigens" in resp.headers["Location"]
    with seeded["app"].app_context():
        b = db.session.get(VaccineBrand, bid)
        assert b.antigens == "diphtheria,tetanus,pertussis_wp,hepb,hib"
        log = (ActivityLog.query.filter_by(action="vaccine.brand_antigens")
               .order_by(ActivityLog.id.desc()).first())
        assert log is not None and log.entity_id == bid
        assert "—" in log.detail and "pertussis_wp" in log.detail
    got = _read(seeded, bid)
    assert got["source"] == "brand"
    assert got["keys"] == ["diphtheria", "tetanus", "pertussis_wp", "hepb",
                           "hib"]

    # Cleared: back to reading by the vaccine's name.
    doc.post(f"/vaccinations/manage/brand/{bid}/antigens", data={})
    assert _read(seeded, bid)["source"] == "code"


def _child(c, days_old):
    from app.extensions import db
    from app.models import Patient

    with c["app"].app_context():
        row = Patient(patient_number=f"AG{days_old}", full_name="طفل",
                      gender="male", is_active=True,
                      date_of_birth=local_today() - timedelta(days=days_old))
        db.session.add(row)
        db.session.commit()
        return row.id


def _give(c, pid, brand_id, on_day):
    from app.extensions import db
    from app.models import Patient, PatientVaccine, VaccineBrand

    with c["app"].app_context():
        kid = db.session.get(Patient, pid)
        b = db.session.get(VaccineBrand, brand_id)
        db.session.add(PatientVaccine(
            patient_id=pid, vaccine_id=b.vaccine_id, brand_id=b.id,
            dose_number=1, event_type="given",
            given_date=kid.date_of_birth + timedelta(days=on_day)))
        db.session.commit()


def _ipv_count(c, pid):
    from app.extensions import db
    from app.models import Patient
    from app.utils import polio_series

    with c["app"].app_context():
        _opv, ipv = polio_series._doses(db.session.get(Patient, pid))
        return len(ipv)


def test_the_polio_card_reads_ipv_from_the_product(seeded):
    from app.extensions import db
    from app.models import Vaccine, VaccineBrand

    # A clinic hexavalent product with no composition text: the vaccine's
    # name (Hexavalent, DTaP-IPV-Hib-HepB) carries IPV.
    with seeded["app"].app_context():
        v = Vaccine.query.filter_by(code="HEXA").first()
        b = VaccineBrand(vaccine_id=v.id, name="هيكسا محلي")
        db.session.add(b)
        db.session.commit()
        local = b.id
    pid = _child(seeded, 400)
    _give(seeded, pid, local, 120)
    _give(seeded, pid, _brand(seeded, "PENTA", "Quinvaxem"), 180)
    assert _ipv_count(seeded, pid) == 1

    # The clinic says this product carries no IPV: it stops counting.
    seeded["sign_in"]("doc").post(
        f"/vaccinations/manage/brand/{local}/antigens",
        data={"antigens": ["diphtheria", "tetanus", "pertussis_ap", "hib",
                           "hepb"]})
    assert _ipv_count(seeded, pid) == 0


def test_the_measles_card_reads_the_product(seeded):
    from app.extensions import db
    from app.models import Patient, Vaccine, VaccineBrand
    from app.utils import vaccine_components as vc

    with seeded["app"].app_context():
        v = Vaccine(code="LOCAL_MR", name_ar="MR", name_en="MR",
                    is_mandatory=False, vaccine_type="live")
        db.session.add(v)
        db.session.flush()
        b = VaccineBrand(vaccine_id=v.id, name="MR محلي",
                         antigens="measles,rubella")
        db.session.add(b)
        db.session.commit()
        bid = b.id
    pid = _child(seeded, 800)
    _give(seeded, pid, bid, 400)
    with seeded["app"].app_context():
        got = vc.status(db.session.get(Patient, pid))
        counted = {r["component"]: len(r["counted"]) for r in got["rows"]}
    assert counted["measles"] == 1 and counted["rubella"] == 1
    assert counted["mumps"] == 0


def test_the_cdc_table_reads_a_clinic_vaccine_by_its_live_antigens(seeded):
    from app.extensions import db
    from app.models import Vaccine, VaccineBrand
    from app.utils.immune_vaccines import _names_for

    with seeded["app"].app_context():
        v = Vaccine(code="BOPV_LOCAL", name_ar="bOPV", name_en="bOPV",
                    is_mandatory=False, vaccine_type="live")
        db.session.add(v)
        db.session.flush()
        db.session.add(VaccineBrand(vaccine_id=v.id, name="bOPV",
                                    valency="bOPV types 1 and 3",
                                    is_default=True))
        db.session.commit()
        assert _names_for(db.session.get(Vaccine, v.id)) == {"OPV"}
        # The seeded codes keep their names.
        names = {x.code: _names_for(x) for x in Vaccine.query.all()
                 if x.code in ("OPV", "BCG", "ROTA", "MMR")}
    assert names == {"OPV": {"OPV"}, "BCG": {"BCG"}, "ROTA": {"ROTA"},
                     "MMR": {"MMR"}}


def test_the_pages_show_the_antigens_and_no_date_moves(seeded):
    from app.extensions import db
    from app.models import Patient, Vaccine
    from app.utils.vaccines import patient_plan

    pid = _child(seeded, 200)
    _give(seeded, pid, _brand(seeded, "PENTA", "Government"), 60)

    def dates():
        with seeded["app"].app_context():
            plan = patient_plan(db.session.get(Patient, pid))
            return [(i["vaccine"].code, d["dose_number"], d["due_date"],
                     d["status"]) for i in plan for d in i["doses"]]

    before = dates()
    with seeded["app"].app_context():
        hexa_id = Vaccine.query.filter_by(code="HEXA").first().id
        penta_id = Vaccine.query.filter_by(code="PENTA").first().id
    doc = seeded["sign_in"]("doc")
    page = doc.get(f"/vaccinations/manage/vaccine/{penta_id}/schedules") \
        .get_data(as_text=True)
    assert "data-antigens-section" in page
    assert 'data-antigen-source="code"' in page
    assert "data-pertussis-unknown" in page
    assert "data-antigen-form=" in page
    page = doc.get(f"/vaccinations/manage/vaccine/{hexa_id}/schedules") \
        .get_data(as_text=True)
    assert 'data-antigen-chip="ipv"' in page
    assert 'data-antigen-source="text"' in page
    assert "data-pertussis-unknown" not in page

    # Reception sees the list and no form.
    desk = seeded["sign_in"]("desk").get(
        f"/vaccinations/manage/vaccine/{hexa_id}/schedules")
    if desk.status_code == 200:
        assert "data-antigen-form=" not in desk.get_data(as_text=True)

    catalogue = seeded["sign_in"]("boss").get("/vaccinations/manage?cat=all") \
        .get_data(as_text=True)
    assert "data-brand-antigens=" in catalogue
    assert "D·T·aP·HepB·Hib·IPV" in catalogue

    # Confirming a product's antigens moves no date on the schedule.
    doc.post(f"/vaccinations/manage/brand/"
             f"{_brand(seeded, 'PENTA', 'Government')}/antigens",
             data={"antigens": ["diphtheria", "tetanus", "pertussis_wp",
                                "hepb", "hib"]})
    assert dates() == before
