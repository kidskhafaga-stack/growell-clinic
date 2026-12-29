"""نقاط الولاء على صفحة الأهل — LOYALTY_PLAN.md ن-٤.

Held here:

* a clinic that never turned points on, or turned them on without ticking
  «ظاهر للأهل», sends nothing new on the page;
* the card carries the balance, what it is worth, what runs out within a
  month, the next reward and how far it is, the rewards, and how the points
  were earned — and nothing about bills or amounts paid;
* the Worker that draws it is the version the program asks for.
"""
import os

from tests.test_loyalty_points import _dose, _ids, _pay, _turn_on


def _payload(clinic, pid=None):
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp

    with clinic["app"].app_context():
        return pp.payload(db.session.get(Patient, pid or _ids(clinic)["child"]))


def test_nothing_new_on_the_page_unless_shown_to_families(clinic):
    kid = _ids(clinic)["child"]
    _pay(clinic, kid, 750)
    assert "pts" not in _payload(clinic)            # points off
    _turn_on(clinic)
    assert "pts" not in _payload(clinic)            # on, but not shown to families
    _turn_on(clinic, pts_show="1")
    assert "pts" in _payload(clinic)


def test_the_card_has_the_balance_the_next_reward_and_how(clinic):
    kid = _ids(clinic)["child"]
    _turn_on(clinic, pts_show="1")
    _pay(clinic, kid, 750)      # 7 points
    _dose(clinic, kid)          # 5 points
    p = _payload(clinic)["pts"]
    assert p["bal"] == 12 and p["worth"] == 0         # the 100-pound discount needs 100
    assert p["next"]["cost"] == 50 and p["next"]["left"] == 38 and p["next"]["ar"]
    assert [r["cost"] for r in p["rw"]] == [50, 100] and not any(r["can"] for r in p["rw"])
    assert p["how"] == {"unit": 100.0, "pm": 1.0, "pv": 5.0, "days": 365,
                        "money": 7, "vax": 5, "doses": 1, "used": 0}
    assert "soon" not in p                            # nothing earned near the window's edge
    # no bill, no amount paid, no invoice on the card
    flat = repr(p)
    assert "750" not in flat and "INV-" not in flat


def test_what_runs_out_soon_and_what_is_worth(clinic):
    kid = _ids(clinic)["child"]
    _turn_on(clinic, pts_show="1")
    _pay(clinic, kid, 10000, days_ago=350)    # 100 points, leaving in 15 days
    p = _payload(clinic)["pts"]
    assert p["bal"] == 100 and p["worth"] == 100
    assert p["soon"] == 100 and p["soon_by"]
    assert all(r["can"] for r in p["rw"]) and "next" not in p


def test_the_worker_draws_it():
    from app.utils import parents_outside as po

    src = open(os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert po.WORKER_VERSION in ("pp-18", "pp-19", "pp-20") and f"export const VERSION = '{po.WORKER_VERSION}'" in src
    assert "function pts(k)" in src and "fold('ptw', pts(k)" in src
    # Arabic counting rules, and everything drawn as text
    assert "pt_w: n => n === 1 ? 'نقطة' : n === 2 ? 'نقطتين'" in src
    body = src[src.index("function pts(k)"):src.index("function section(sec)")]
    assert "innerHTML" not in body and "fetch(" not in body


def test_the_guide():
    from app.utils import handbook

    src = open(handbook.__file__, encoding="utf-8").read()
    assert "نقاط الولاء على صفحة الأهل" in src and "Loyalty points on the parents' page" in src
