"""The growth chart on the parents' page — PARENTS_ONLINE_PLAN.md أ-١٠.

The plan: «الوزن والطول ومحيط الرأس، كل واحد في منحنى لوحده … نفس الأرقام
اللي في شاشة النمو في البرنامج … اللي مش في مدى المرجع ما بيترسمش. ومحيط
الرأس بيظهر بس لو له قراءات … الموديول: growth».

Held here:

* the page's points are the growth screen's points — same ages, same values;
* a chart only for a measurement the child has readings of, and none when
  the clinic does not run ``growth``;
* a birth weight alone draws nothing, and is marked when it is drawn;
* the reference lines are cut to the child's ages, and kept short;
* the screen's answer did not change shape when its arithmetic moved;
* the Worker the IT pastes knows how to draw it, and says so in its version.
"""
import os
from datetime import date


def _child(clinic, readings, birth_weight=None):
    from app.models import GrowthRecord, Patient

    with clinic["app"].app_context():
        child = clinic["db"].session.get(Patient, clinic["ids"]["child"])
        child.birth_weight_kg = birth_weight
        for day, w, h, hc in readings:
            clinic["db"].session.add(GrowthRecord(
                patient_id=child.id, record_date=day, weight_kg=w, height_cm=h,
                head_circ_cm=hc))
        clinic["db"].session.commit()


def _payload(clinic):
    from app.models import Patient
    from app.utils import parents_pages

    with clinic["app"].app_context(), clinic["app"].test_request_context():
        return parents_pages.payload(clinic["db"].session.get(Patient, clinic["ids"]["child"]))


READINGS = [(date(2025, 2, 1), 4.6, 55.0, 38.0),
            (date(2025, 4, 1), 6.3, 61.5, 40.5),
            (date(2025, 7, 1), 7.6, 67.0, None),
            (date(2025, 10, 1), 8.7, 71.5, None)]


def test_the_page_draws_the_screens_own_points(clinic):
    _child(clinic, READINGS)
    charts = {c["ind"]: c for c in _payload(clinic)["charts"]}
    assert list(charts) == ["wfa", "hfa", "hcfa"]
    client = clinic["sign_in"]("doc")
    for ind, chart in charts.items():
        screen = client.get(f"/growth/{clinic['ids']['child']}/data?ref={chart['ref']}&indicator={ind}").get_json()
        assert [[p["age_months"], p["value"], p["date"]] for p in screen["points"]] == \
            [p[:3] for p in chart["pts"]], ind
        # The lines are the screen's lines, only cut to the child's ages.
        at = {m: i for i, m in enumerate(screen["curves"]["months"])}
        for name, values in chart["lines"]:
            assert values == [screen["curves"][name][at[m]] for m in chart["x"]], (ind, name)


def test_head_circumference_only_with_readings_of_it(clinic):
    _child(clinic, [(d, w, h, None) for d, w, h, _ in READINGS])
    assert [c["ind"] for c in _payload(clinic)["charts"]] == ["wfa", "hfa"]


def test_no_chart_without_readings_and_none_from_a_birth_weight_alone(clinic):
    assert "charts" not in _payload(clinic)
    _child(clinic, [], birth_weight=3.3)
    assert "charts" not in _payload(clinic)


def test_the_birth_weight_is_drawn_and_marked(clinic):
    _child(clinic, READINGS[:2], birth_weight=3.3)
    weight = _payload(clinic)["charts"][0]
    assert weight["pts"][0] == [0.0, 3.3, "2025-01-01", "birth"]
    assert all(p[3] == "" for p in weight["pts"][1:])


def test_no_chart_when_the_clinic_does_not_run_growth(clinic, monkeypatch):
    from app.utils import facility

    _child(clinic, READINGS)
    real = facility.module_enabled
    monkeypatch.setattr(facility, "module_enabled", lambda m: m != "growth" and real(m))
    assert "charts" not in _payload(clinic)


def test_the_lines_are_cut_to_the_childs_ages_and_kept_short(clinic):
    from app.utils import parents_pages

    _child(clinic, READINGS)
    for chart in _payload(clinic)["charts"]:
        ages = [p[0] for p in chart["pts"]]
        assert chart["x"][0] <= min(ages) and chart["x"][-1] >= max(ages)
        assert chart["x"][-1] - chart["x"][0] >= 11
        assert len(chart["x"]) <= parents_pages.CHART_MAX_STEPS
        assert all(len(values) == len(chart["x"]) for _, values in chart["lines"])


def test_a_long_reference_is_thinned_but_keeps_its_ends():
    from app.utils import parents_pages

    curves = {"months": [i / 4 for i in range(0, 961)]}
    idx = parents_pages._curve_window(curves, [{"age_months": 0.0}, {"age_months": 230.0}])
    assert len(idx) <= parents_pages.CHART_MAX_STEPS
    assert idx[0] == 0 and curves["months"][idx[-1]] == 236.0


def test_the_screens_answer_kept_its_shape(clinic):
    _child(clinic, READINGS)
    data = clinic["sign_in"]("doc").get(
        f"/growth/{clinic['ids']['child']}/data?ref=WHO&indicator=wfa").get_json()
    assert set(data) == {"curves", "points", "corrected", "unit", "gender"}
    assert {"age_months", "value", "z", "percentile", "date", "status", "corrected"} <= set(data["points"][0])


def test_the_worker_draws_the_chart_and_says_so_in_its_version():
    import re

    from app.utils import parents_outside as po

    src = open(os.path.join(os.path.dirname(__file__), "..", "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert re.search(r"export const VERSION = '([^']+)'", src).group(1) == po.WORKER_VERSION and int(po.WORKER_VERSION.split("-")[1]) >= 5
    assert "function chart(c)" in src and "k.charts" in src
    # Drawn element by element: nothing from the page's data is put in as HTML.
    body = src.split("function chart(c)")[1].split("\n  function ")[0]
    assert "innerHTML" not in body and "insertAdjacentHTML" not in body

