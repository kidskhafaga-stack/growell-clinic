"""«عادتك» بتتعلم — SMART_PATTERNS ج-٣، the owner's question on 28 Nov 2026:
*«ليه منخلهوش يتعلم؟»*, and his choice of the three ways that stay a count
a doctor can check:

1. **the last visits weigh more** — past ten visits of a diagnosis, the
   share that decides is the last ten's: a new protocol shows in weeks, a
   medicine he stopped writing fades out;
2. **what he does with a suggestion counts** — offered five times and never
   written, it fades and goes last; written from the strip three times, it
   comes first;
3. **each age group its own** — where he has enough children of this
   child's age with the diagnosis, those are his habits here.

Every chip says why in numbers.
"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402


def _visit(c, patient_id, code, drugs=(), ago=30):
    from app.models import Diagnosis, Visit, VisitMedication
    from app.utils.clock import local_today

    db = c["db"]
    v = Visit(patient_id=patient_id, doctor_id=c["ids"]["doctor"],
              visit_date=local_today() - timedelta(days=ago), status="completed")
    db.session.add(v)
    db.session.flush()
    db.session.add(Diagnosis(visit_id=v.id, code=code, title="التهاب"))
    for drug in drugs:
        db.session.add(VisitMedication(visit_id=v.id, patient_id=patient_id,
                                       drug_id=drug, name="x"))
    return v


def _child(c, born, tag):
    from app.models import Patient

    p = Patient(patient_number=f"HL{tag}", full_name="طفل", gender="male",
                date_of_birth=born, is_active=True)
    c["db"].session.add(p)
    c["db"].session.flush()
    return p.id


def _drugs(c, *names):
    from app.models import Drug

    rows = [Drug(trade_name=n) for n in names]
    c["db"].session.add_all(rows)
    c["db"].session.flush()
    return [r.id for r in rows]


def _refresh(c):
    from app.utils import doctor_patterns as dp

    with c["app"].app_context():
        dp.refresh()
        c["db"].session.commit()


def _today_visit(c, patient_id, code):
    from app.models import Diagnosis

    with c["app"].app_context():
        v = _visit(c, patient_id, code, ago=0)
        v.status = "in_progress"
        c["db"].session.add(Diagnosis(visit_id=v.id, code=code, title="التهاب"))
        c["db"].session.commit()
        return v.id


def _strip(c, visit_id):
    page = c["sign_in"]("doc").get(f"/visits/{visit_id}/record")
    assert page.status_code == 200
    return page.get_data(as_text=True)


def _chip(page, kind, item_id):
    at = page.index(f'data-habit-item="{kind}:{item_id}"')
    return page[at:page.index(">", at)]


# ------------------------------------------------------ 1. the last visits --
def test_a_changed_protocol_shows_in_weeks(clinic):
    """Twenty visits of tonsillitis: amoxicillin in the older ten, then the
    doctor moved to a cephalosporin for the last ten. Over eighteen months
    each is half; the last ten say which is his habit now."""
    from app.models import OrderPattern

    with clinic["app"].app_context():
        kid = clinic["ids"]["child"]
        amox, ceph = _drugs(clinic, "Amoxil", "Zinnat")
        for i in range(20):
            _visit(clinic, kid, "J03.9", drugs=[ceph] if i < 10 else [amox], ago=10 + i * 7)
        clinic["db"].session.commit()
    _refresh(clinic)
    with clinic["app"].app_context():
        rows = {r.item_id: r for r in OrderPattern.query.filter_by(
            doctor_id=clinic["ids"]["doctor"], dx_key="J03.9", age_band=None)}
        assert (rows[ceph].share, rows[ceph].share_all) == (100.0, 50.0)
        assert (rows[ceph].recent_seen, rows[ceph].recent_n, rows[ceph].visits) == (10, 10, 20)
        assert amox not in rows, "none of the last ten: it fades out"
    page = _strip(clinic, _today_visit(clinic, clinic["ids"]["child"], "J03.9"))
    chip = _chip(page, "drug", ceph)
    assert 'data-habit-strong="1"' in chip
    assert "10 من آخر 10 زيارات" in chip and "10 من 20 في آخر 18 شهر" in chip


# ------------------------------------------------- 2. what he does with it --
def test_passed_by_fades_and_used_comes_first(clinic):
    """Ten otitis visits, two drugs in all of them and a drop in four. On the
    five visits without the drop the strip had offered it, and he passed it
    by; on three it offered the second and he wrote it."""
    from app.models import SuggestionFeedback

    with clinic["app"].app_context():
        kid = clinic["ids"]["child"]
        first, second, drop = _drugs(clinic, "Augmentin", "Brufen", "Otocalm")
        visits = []
        for i in range(10):
            visits.append(_visit(clinic, kid, "H66.9", drugs=[first, second] + ([drop] if i < 4 else []),
                                 ago=5 + i))
        doc = clinic["ids"]["doctor"]
        # Offered on the five visits it was not written in…
        for v in visits[5:]:
            clinic["db"].session.add(SuggestionFeedback(doctor_id=doc, visit_id=v.id, dx_key="H66.9",
                                                         kind="drug", item_id=drop, action="shown"))
        # …and the second offered on three, where it was written.
        for v in visits[:3]:
            clinic["db"].session.add(SuggestionFeedback(doctor_id=doc, visit_id=v.id, dx_key="H66.9",
                                                         kind="drug", item_id=second, action="shown"))
        clinic["db"].session.commit()
    _refresh(clinic)
    page = _strip(clinic, _today_visit(clinic, clinic["ids"]["child"], "H66.9"))
    chip = _chip(page, "drug", drop)
    assert "data-habit-ignored" in chip and 'data-habit-strong="0"' in chip
    assert "اتعرض عليك 5 مرة وكتبته 0" in chip
    order = [page.index(f'data-habit-item="drug:{d}"') for d in (second, first, drop)]
    assert order == sorted(order), "used from the strip first, passed by last"
    assert "اتعرض عليك 3 مرة وكتبته 3" in _chip(page, "drug", second)


# --------------------------------------------------------- 3. by age group --
def test_each_age_its_own(clinic):
    """Sore throat: twelve babies on one medicine, twelve school children on
    another. A baby today sees the babies' habit, named as such; a school
    child the other."""
    with clinic["app"].app_context():
        today = date.today()
        baby = _child(clinic, today - timedelta(days=200), "b")
        pupil = _child(clinic, today - timedelta(days=8 * 365), "p")
        syrup, tablets = _drugs(clinic, "Syrup", "Tablets")
        for i in range(12):
            _visit(clinic, baby, "J02.9", drugs=[syrup], ago=5 + i)
            _visit(clinic, pupil, "J02.9", drugs=[tablets], ago=5 + i)
        clinic["db"].session.commit()
    _refresh(clinic)
    page = _strip(clinic, _today_visit(clinic, baby, "J02.9"))
    assert 'data-habit-age="u1"' in page and "أطفال أقل من سنة" in page
    assert f'data-habit-item="drug:{syrup}"' in page and f'data-habit-item="drug:{tablets}"' not in page
    page = _strip(clinic, _today_visit(clinic, pupil, "J02.9"))
    assert 'data-habit-age="5-11"' in page
    assert f'data-habit-item="drug:{tablets}"' in page and f'data-habit-item="drug:{syrup}"' not in page


def test_my_habits_page_is_every_age_together(clinic):
    from app.utils import doctor_patterns as dp

    with clinic["app"].app_context():
        today = date.today()
        baby = _child(clinic, today - timedelta(days=200), "b2")
        pupil = _child(clinic, today - timedelta(days=8 * 365), "p2")
        syrup, = _drugs(clinic, "Syrup")
        for i in range(12):
            _visit(clinic, baby, "J02.9", drugs=[syrup], ago=5 + i)
            _visit(clinic, pupil, "J02.9", drugs=[syrup], ago=5 + i)
        clinic["db"].session.commit()
    _refresh(clinic)
    with clinic["app"].app_context():
        groups = [g for g in dp.mine(clinic["ids"]["doctor"]) if g["dx_key"] == "J02.9"]
        assert len(groups) == 1 and groups[0]["visits"] == 24


def test_age_groups():
    from app.utils.doctor_patterns import age_band

    born = date(2020, 6, 15)
    assert age_band(born, date(2021, 6, 14)) == "u1"
    assert age_band(born, date(2021, 6, 15)) == "1-4"
    assert age_band(born, date(2025, 6, 15)) == "5-11"
    assert age_band(born, date(2032, 6, 15)) == "12+"
    assert age_band(None, date(2025, 1, 1)) is None
