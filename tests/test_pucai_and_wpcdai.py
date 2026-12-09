"""PUCAI and wPCDAI on the digestive panel — the owner's decision (2 and
9 Dec 2026): both, each with its own items, points, result and reading,
from the original papers (Turner 2007; Turner 2012) — never mixed with the
PCDAI or a short version.

* the points are the published ones (PUCAI max 85, wPCDAI max 125);
* the bands are the published cut-offs, strict where the source says «<»;
* each is its own score on the visit, offered only with the digestive panel.
"""
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


def _tool(key):
    from app.utils import visit_scores

    return next(t for t in visit_scores.catalogue_tools() if t["key"] == key)


def test_pucai_items_and_points_as_published():
    t = _tool("pucai")
    assert [[o["points"] for o in it["options"]] for it in t["items"]] == [
        [0, 5, 10],            # abdominal pain
        [0, 10, 20, 30],       # rectal bleeding
        [0, 5, 10],            # stool consistency
        [0, 5, 10, 15],        # number of stools / 24 h
        [0, 10],               # nocturnal stools
        [0, 5, 10],            # activity level
    ]
    assert (t["min"], t["max"]) == (0, 85) and t["for"] == ["gastroenterology"]
    assert "17681163" in t["reference"] and "10.1053/j.gastro.2007.05.029" in t["reference"]


def test_wpcdai_items_and_points_as_published():
    t = _tool("wpcdai")
    assert [[o["points"] for o in it["options"]] for it in t["items"]] == [
        [0, 10, 20],           # abdominal pain
        [0, 10, 20],           # general well-being
        [0, 7.5, 15],          # stools
        [0, 7.5, 15],          # ESR
        [0, 10, 20],           # albumin
        [0, 5, 10],            # weight
        [0, 7.5, 15],          # perirectal disease
        [0, 10],               # extra-intestinal manifestations
    ]
    assert (t["min"], t["max"]) == (0, 125)
    assert "21351206" in t["reference"] and "10.1002/ibd.21649" in t["reference"]
    assert "Not the PCDAI" in t["reference"]


@pytest.mark.parametrize("total, band", [(0, "Remission"), (5, "Remission"), (10, "Mild"), (30, "Mild"),
                                         (35, "Moderate"), (60, "Moderate"), (65, "Severe"), (85, "Severe")])
def test_pucai_bands(total, band):
    from app.utils import visit_scores

    assert visit_scores.band(_tool("pucai"), total)["en"] == band


@pytest.mark.parametrize("total, band", [(10, "Remission"), (12.5, "Mild"), (40, "Mild"), (42.5, "Moderate"),
                                         (57.5, "Moderate"), (60, "Severe"), (125, "Severe")])
def test_wpcdai_bands(total, band):
    from app.utils import visit_scores

    assert visit_scores.band(_tool("wpcdai"), total)["en"] == band


def test_worked_totals():
    from app.utils import visit_scores

    # PUCAI: pain can be ignored 5 · small blood < 50% 10 · partially formed 5
    # · 3–5 stools 5 · no nocturnal 0 · occasional limitation 5 = 30 → mild.
    p = _tool("pucai")
    assert visit_scores.total_of(p, [1, 1, 1, 1, 0, 1]) == 30
    # wPCDAI: mild pain 10 · below par 10 · 2–5 liquid 7.5 · ESR 20–50 7.5 ·
    # albumin 3.1–3.4 10 · loss 1–9% 5 · none 0 · none 0 = 50 → moderate.
    w = _tool("wpcdai")
    total = visit_scores.total_of(w, [1, 1, 1, 1, 1, 1, 0, 0])
    assert total == 50 and visit_scores.band(w, total)["en"] == "Moderate"
    assert visit_scores.total_of(w, [1, 1, 1, None, 1, 1, 0, 0]) is None, "every item, or no score"


def test_only_with_the_digestive_panel(clinic):
    from app.utils import visit_scores

    with clinic["app"].app_context():
        keys = {t["key"] for t in visit_scores.tools_for(["gastroenterology"])}
        assert {"pucai", "wpcdai"} <= keys
        assert not {"pucai", "wpcdai"} & {t["key"] for t in visit_scores.tools_for(["cardiology"])}


def test_saved_on_the_visit_with_its_band(clinic):
    from app.models import Measurement, Setting, User

    db = clinic["db"]
    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "gastroenterology"
        db.session.commit()
    doc = clinic["sign_in"]("doc")
    url = f"/visits/{clinic['ids']['visit']}/record"
    page = doc.get(url).get_data(as_text=True)
    assert 'data-score="pucai"' in page and 'data-score="wpcdai"' in page
    form = {"chief_complaint": "إسهال"}
    for code, pick in zip(("pain", "wellbeing", "stools", "esr", "albumin", "weight", "perirectal", "eim"),
                          (2, 2, 2, 2, 2, 2, 1, 1)):
        form[f"sc_wpcdai_{code}"] = str(pick)
    doc.post(url, data=form)
    with clinic["app"].app_context():
        row = Measurement.query.filter_by(visit_id=clinic["ids"]["visit"], code="score_wpcdai").one()
        assert row.value_num == 20 + 20 + 15 + 15 + 20 + 10 + 7.5 + 10
        assert Measurement.query.filter_by(code="score_pucai").count() == 0, "each scale its own score"
    page = doc.get(url).get_data(as_text=True)
    assert "117.5 / 125" in page and "شديد" in page
