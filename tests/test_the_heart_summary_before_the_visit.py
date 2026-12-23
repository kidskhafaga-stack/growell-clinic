"""«من البيت من آخر زيارة» on the visit screen — PARENTS_ONLINE_PLAN.md أ-١٢.

The plan: each card gives «ملخص للدكتور في الزيارة». The owner: «انا عايز
الدكتور اسهل عليه مش اصعبها».

Held here:

* nothing shows for a child the family sent nothing for;
* only what someone in the clinic confirmed is counted, and only since the
  child's last visit (or the last 90 days for a first visit);
* the signs: how many times and the last day; the saturation: the latest,
  the lowest, how many, and how many were under the doctor's own target —
  numbers as sent, no judgement;
* readings still waiting are a count with a door to the inbox, never facts;
* a person without the medical file does not see it; nor a clinic without
  the panels part.
"""
from datetime import datetime, timedelta


def _reading(c, day, status="accepted", spo2=None, symptoms=None):
    from app.models import ParentReading
    with c["app"].app_context():
        c["db"].session.add(ParentReading(
            patient_id=c["ids"]["child"], measured_on=day, status=status, spo2=spo2,
            symptoms=symptoms, sent_at=datetime.utcnow(), page_kind="p",
            done_at=datetime.utcnow() if status != "new" else None))
        c["db"].session.commit()


def _setup(c, target=88):
    from app.models import Measurement, Setting
    with c["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        if target is not None:
            c["db"].session.add(Measurement(patient_id=c["ids"]["child"], code="spo2_target", panel="cardiology",
                                            value_num=target, recorded_at=datetime.utcnow() - timedelta(days=40)))
        c["db"].session.commit()


def _today(c):
    from app.models import Visit
    with c["app"].app_context():
        return c["db"].session.get(Visit, c["ids"]["visit"]).visit_date


def _summary(c):
    from app.models import Visit
    from app.utils import parents_cards as pc
    with c["app"].app_context():
        return pc.visit_summary(c["db"].session.get(Visit, c["ids"]["visit"]))


def _page(c, who="doc"):
    return c["sign_in"](who).get(f"/visits/{c['ids']['visit']}/record").get_data(as_text=True)


def test_nothing_for_a_child_the_family_sent_nothing_for(clinic):
    _setup(clinic)
    assert _summary(clinic) is None
    assert "data-home-summary" not in _page(clinic)


def test_the_confirmed_readings_since_the_last_visit(clinic):
    _setup(clinic, target=88)
    today = _today(clinic)
    from app.models import Visit
    with clinic["app"].app_context():
        clinic["db"].session.add(Visit(patient_id=clinic["ids"]["child"], doctor_id=clinic["ids"]["doctor"],
                                       visit_date=today - timedelta(days=30)))
        clinic["db"].session.commit()
    _reading(clinic, today - timedelta(days=40), spo2=70, symptoms="sym_cyanosis")    # before that visit
    _reading(clinic, today - timedelta(days=20), spo2=90, symptoms="sym_breathless")
    _reading(clinic, today - timedelta(days=10), spo2=84, symptoms="sym_breathless,sym_feed_sweat")
    _reading(clinic, today - timedelta(days=3), spo2=86)
    _reading(clinic, today - timedelta(days=2), spo2=60, status="rejected")              # turned down
    _reading(clinic, today - timedelta(days=1), symptoms="sym_swelling", status="new")   # waiting

    s = _summary(clinic)
    assert s["since"] == today - timedelta(days=30) and s["since_visit"] is True
    assert [(g["code"], g["n"], g["last"]) for g in s["signs"]] == [
        ("sym_breathless", 2, today - timedelta(days=10)),
        ("sym_feed_sweat", 1, today - timedelta(days=10))]
    sp = s["spo2"]
    assert sp["n"] == 3 and sp["last"] == (today - timedelta(days=3), 86)
    assert sp["low"] == (today - timedelta(days=10), 84) and sp["target"] == 88 and sp["under"] == 2
    assert s["waiting"] == 1

    page = _page(clinic)
    assert "data-home-summary" in page and 'data-home-sign="sym_breathless"' in page
    assert 'data-home-sign="sym_cyanosis"' not in page and 'data-home-sign="sym_swelling"' not in page
    assert 'data-home-under="2"' in page and 'data-home-waiting="1"' in page
    assert f"/growth/parents-readings?patient_id={clinic['ids']['child']}" in page


def test_a_first_visit_looks_back_ninety_days_and_no_target_no_count(clinic):
    _setup(clinic, target=None)
    today = _today(clinic)
    _reading(clinic, today - timedelta(days=100), spo2=80)
    _reading(clinic, today - timedelta(days=5), spo2=92)
    s = _summary(clinic)
    assert s["since_visit"] is False and s["since"] == today - timedelta(days=90)
    assert s["spo2"]["n"] == 1 and s["spo2"]["target"] is None
    assert "data-home-under" not in _page(clinic)


def test_only_waiting_readings_show_as_a_count(clinic):
    _setup(clinic)
    _reading(clinic, _today(clinic), spo2=85, status="new")
    s = _summary(clinic)
    assert s["spo2"] is None and s["signs"] == [] and s["waiting"] == 1
    page = _page(clinic)
    assert 'data-home-waiting="1"' in page and "data-home-spo2" not in page


def test_not_for_the_desk_nor_without_the_panels(clinic):
    _setup(clinic)
    _reading(clinic, _today(clinic), spo2=85)
    assert "data-home-summary" not in _page(clinic, "desk")
    from app.models import Setting
    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "0")
        clinic["db"].session.commit()
    assert _summary(clinic) is None
