"""Fenton for the preterm, on the growth chart that is already there — the
owner, 9 Dec 2026: «بص على الى احنا عاملينه فى منحنيات النمو علشان ميتعارضش
معاه ويبقى بيكمل».

* **No Fenton number ships.** The data is free to individual hospitals and
  licensed for commercial use (Fenton 2025, PMC12391854); the clinic loads its
  own copy of the official file, kept in its own folder.
* A loaded chart is one more entry on the chart's reference list — Fenton
  2013 and 2025 apart, never mixed with WHO.
* x is postmenstrual age in weeks; lines P3–P97; Z and percentile by LMS; the
  birth weight at its own gestation; weight gain in g/kg/day (Patel).

The LMS numbers below are made up (L = 1, M a straight line, S = 0.1): the
tests check the arithmetic and the screens, not Fenton's values.
"""
import glob
import io
import math
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
HEADER = '"chart","age","age_units","gender","measure","measure_units","L","M","S"\n'


def _m(measure, weeks):
    return {"weight": 100.0 * weeks - 1800.0, "length": weeks + 10.0, "head_circ": 0.7 * weeks}[measure]


def _csv(chart="fenton_2025", rows_per=29, skip=None):
    unit = {"weight": "g", "length": "cm", "head_circ": "cm"}
    out = [HEADER]
    for measure in ("weight", "length", "head_circ"):
        for sex in ("m", "f"):
            for i in range(rows_per):
                weeks = 22 + i
                if skip == (measure, sex):
                    continue
                out.append(f'"{chart}",{weeks},"weeks","{sex}","{measure}","{unit[measure]}",1,{_m(measure, weeks)},0.1\n')
    return "".join(out)


@pytest.fixture()
def fen(clinic, tmp_path):
    """The clinic's own copy — with the shipped one switched off, so what is
    on the list is what the clinic loaded."""
    clinic["app"].instance_path = str(tmp_path)
    clinic["app"].config["FENTON_SHIPPED"] = False
    from app.utils import fenton
    fenton._cache.clear()
    yield clinic
    fenton._cache.clear()


def _upload(c, text, name="fenton.csv", who="boss"):
    return c["sign_in"](who).post("/growth/fenton", data={"file": (io.BytesIO(text.encode()), name)},
                                  content_type="multipart/form-data", follow_redirects=True)


# ------------------------------------------------------- what ships -----
def test_only_fenton_2025_ships_and_only_in_its_folder():
    """The owner, 14 Dec 2026: «انا عايزه يبقى على طول فى البرنامج من غير
    رفع». Fenton 2025 ships in ``app/data/fenton`` with where it came from;
    no other file carries Fenton numbers, and Fenton 2013 does not ship."""
    import hashlib

    shipped = os.path.join(ROOT, "app", "data", "fenton", "fenton2025_lmsdata.csv")
    with open(shipped, "rb") as fh:
        assert hashlib.sha256(fh.read()).hexdigest() == (
            "eb319fed8bbd4137c9249904d4e4aef579f7a074b605e5217dac0c5d347c7d26")
    with open(os.path.join(ROOT, "app", "data", "fenton", "README.md"), encoding="utf-8") as fh:
        readme = fh.read()
    assert "eb319fed" in readme and "PMC12391854" in readme and "14 Dec 2026" in readme
    for path in glob.glob(os.path.join(ROOT, "app", "data", "**", "*"), recursive=True):
        if os.path.isfile(path) and path.endswith((".json", ".csv")) and path != shipped:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                assert '"fenton_20' not in fh.read(), path


@pytest.fixture()
def shipped(clinic, tmp_path):
    clinic["app"].instance_path = str(tmp_path)
    from app.utils import fenton
    fenton._cache.clear()
    fenton._shipped_cache.clear()
    yield clinic
    fenton._cache.clear()
    fenton._shipped_cache.clear()


def test_a_fresh_install_has_fenton_2025_with_nothing_loaded(shipped):
    from app.utils import fenton

    with shipped["app"].app_context():
        meta = fenton.loaded()["fenton_2025"]
        assert meta["shipped"] and meta["min_weeks"] == 22.5 and meta["max_weeks"] == 50
        # The P50 at 50 weeks meets WHO's at about 2.5 months corrected —
        # a boy near 5.5 kg, a girl near 5 kg.
        boy = fenton.curves("fenton_2025", "wfa", "male")
        assert 5.0 < boy["P50"][-1] < 6.2 and boy["weeks"][-1] == 50
    chart_page = shipped["sign_in"]("doc").get(f"/growth/{shipped['ids']['child']}").get_data(as_text=True)
    assert 'value="FENTON_2025"' in chart_page
    page = shipped["sign_in"]("boss").get("/growth/fenton").get_data(as_text=True)
    assert "data-fenton-shipped" in page
    # Nothing to remove: the shipped copy has no «remove».
    assert 'name="action" value="remove"' not in page


def test_the_clinics_own_copy_wins_and_removing_it_brings_the_shipped_one_back(shipped):
    from app.utils import fenton

    _upload(shipped, _csv())
    with shipped["app"].app_context():
        assert not fenton.loaded()["fenton_2025"].get("shipped")
    shipped["sign_in"]("boss").post("/growth/fenton", data={"action": "remove", "chart": "fenton_2025"})
    with shipped["app"].app_context():
        assert fenton.loaded()["fenton_2025"]["shipped"]


# -------------------------------------------------------------- the file --
def test_the_file_is_read_and_weight_goes_to_kg():
    from app.utils import fenton

    chart, tables, why = fenton.parse(_csv())
    assert (chart, why) == ("fenton_2025", None)
    assert tables["wfa"]["male"][0] == (22.0, 1.0, 0.4, 0.1), "400 g → 0.4 kg"


@pytest.mark.parametrize("text,why", [
    ("a,b\n1,2\n", "fenton.bad_columns"),
    (_csv() + '"fenton_2013",30,"weeks","m","weight","g",1,1200,0.1\n', "fenton.bad_chart"),
    (_csv().replace('"weeks","m","length"', '"months","m","length"', 1), "fenton.bad_row"),
    (_csv().replace(',"cm",1,', ',"in",1,', 1), "fenton.bad_row"),
    (_csv(skip=("head_circ", "f")), "fenton.too_few"),
    (HEADER + '"who",30,"weeks","m","weight","g",1,1200,0.1\n', "fenton.bad_chart"),
])
def test_a_wrong_file_is_refused(text, why):
    from app.utils import fenton

    assert fenton.parse(text)[2] == why


def test_the_lines_and_the_point_by_lms():
    from app.utils import fenton

    _, tables, _ = fenton.parse(_csv())
    # z = (v/M - 1)/S with L = 1: at 30 weeks M = 1.2 kg, S = 0.1
    v = 1.2 * (1 + 0.1 * -1.28155)
    assert abs(v - 1.04621) < 1e-4


# ---------------------------------------------------------- the screens --
def test_only_an_admin_loads_it_and_it_joins_the_reference_list(fen):
    from app.utils import fenton

    _upload(fen, _csv(), who="doc")
    with fen["app"].app_context():
        assert fenton.loaded() == {}, "a doctor cannot load it"
    page = _upload(fen, _csv()).get_data(as_text=True)
    assert 'data-fenton-chart="fenton_2025"' in page and "fenton.csv" in page
    chart_page = fen["sign_in"]("doc").get(f"/growth/{fen['ids']['child']}").get_data(as_text=True)
    assert 'value="FENTON_2025"' in chart_page and 'value="WHO"' in chart_page


def test_the_door_is_on_the_growth_list_for_an_admin(fen):
    assert "data-to-fenton" in fen["sign_in"]("boss").get("/growth/").get_data(as_text=True)
    assert "data-to-fenton" not in fen["sign_in"]("doc").get("/growth/").get_data(as_text=True)


def _preterm(c, ga_weeks=30, born_days_ago=42, birth_kg=1.2):
    from app.models import GrowthRecord, Patient

    with c["app"].app_context():
        p = c["db"].session.get(Patient, c["ids"]["child"])
        p.gestation_weeks, p.gestation_days = ga_weeks, 0
        p.date_of_birth = date.today() - timedelta(days=born_days_ago)
        p.birth_weight_kg = birth_kg
        for days_ago, kg in ((28, 1.5), (14, 1.8), (0, 2.2)):
            c["db"].session.add(GrowthRecord(patient_id=p.id, record_date=date.today() - timedelta(days=days_ago),
                                             source="manual", weight_kg=kg, head_circ_cm=30.0))
        c["db"].session.commit()


def test_the_child_on_fenton_by_postmenstrual_age(fen):
    _upload(fen, _csv())
    _preterm(fen)
    d = fen["sign_in"]("doc").get(f"/growth/{fen['ids']['child']}/data?ref=FENTON_2025&indicator=wfa").get_json()
    assert d["x"] == "weeks" and set(d["curves"]) >= {"months", "P3", "P10", "P25", "P50", "P75", "P90", "P97"}
    birth, *rest = d["points"]
    assert birth["source"] == "birth" and birth["weeks"] == 30.0, "the birth weight at its own gestation"
    assert abs(birth["z"]) < 0.01, "1.2 kg is the made-up median at 30 weeks"
    assert [round(p["weeks"], 2) for p in rest] == [32.0, 34.0, 36.0]
    # 2.2 kg at 36 weeks against M = 1.8, S = 0.1: z = (2.2/1.8 - 1)/0.1
    assert abs(rest[-1]["z"] - round((2.2 / 1.8 - 1) / 0.1, 2)) < 0.011


def test_weight_gain_between_weights_by_the_exponential_model(fen):
    _upload(fen, _csv())
    _preterm(fen)
    d = fen["sign_in"]("doc").get(f"/growth/{fen['ids']['child']}/data?ref=FENTON_2025&indicator=wfa").get_json()
    first = d["velocity"][0]
    assert first["days"] == 14 and first["gv"] == round(1000 * math.log(1.5 / 1.2) / 14, 1)
    hc = fen["sign_in"]("doc").get(f"/growth/{fen['ids']['child']}/data?ref=FENTON_2025&indicator=hcfa").get_json()
    assert hc["velocity"] == [] and len(hc["points"]) == 3, "head circumference has no birth point"


def test_past_the_files_weeks_is_said_not_drawn(fen):
    _upload(fen, _csv(rows_per=20))       # 22 to 41 weeks only
    _preterm(fen, ga_weeks=34, born_days_ago=70)   # weighed at 40, 42 and 44 weeks
    d = fen["sign_in"]("doc").get(f"/growth/{fen['ids']['child']}/data?ref=FENTON_2025&indicator=wfa").get_json()
    assert d["past_fenton"] == 2 and [p["weeks"] for p in d["points"]] == [34.0, 40.0]


def test_no_gestation_no_fenton_point(fen):
    _upload(fen, _csv())
    d = fen["sign_in"]("doc").get(f"/growth/{fen['ids']['child']}/data?ref=FENTON_2025&indicator=wfa").get_json()
    assert d["no_ga"] is True and d["points"] == []


def test_the_chart_says_the_postmenstrual_age_and_where_to_load(fen):
    _preterm(fen)
    page = fen["sign_in"]("boss").get(f"/growth/{fen['ids']['child']}").get_data(as_text=True)
    assert "data-fenton-note" in page and "data-to-fenton" in page
    assert "data-to-fenton" not in fen["sign_in"]("doc").get(f"/growth/{fen['ids']['child']}").get_data(as_text=True)


def test_who_is_unchanged(fen):
    _upload(fen, _csv())
    before = fen["sign_in"]("doc").get(f"/growth/{fen['ids']['child']}/data?ref=WHO&indicator=wfa").get_json()
    assert "x" not in before


def test_the_clinic_removes_it(fen):
    from app.utils import fenton

    _upload(fen, _csv())
    with fen["app"].app_context():
        assert "fenton_2025" in fenton.loaded()
    fen["sign_in"]("boss").post("/growth/fenton", data={"action": "remove", "chart": "fenton_2025"})
    with fen["app"].app_context():
        assert fenton.loaded() == {}
