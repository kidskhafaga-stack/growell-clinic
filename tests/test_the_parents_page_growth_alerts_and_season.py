"""«صفحة الأهل» pp-20 — PARENTS_ONLINE_PLAN.md أ-٢٠.

The owner, 28 December: the last weight at the top «وارسم اهو فين من
الطبيعي زي ما بنطلع مخططات النمو فى الروشته»; an allergy «تفضل الارت عنده
واضحه … ولو اتقفل المشكله من البرنامج ودوس اعمل ابديت» it goes; the
clinic's own colours and logo; a way in «زي برنامج التطعيمات»; and the
season «رمضان كده الكريسماس برده وباقي المواسم».

Held here:

* the growth card carries the prescription's own numbers (``growth_picture``)
  — the percentile and the z-score untouched, «normal» exactly where the
  prescription says it (|z| ≤ 2); the old «آخر وزن» card is kept for an
  older Worker only;
* nothing about allergies or problems leaves after an update: both are off
  until the clinic ticks them on «صفحة الأهل أونلاين»; once on, the phrases
  as written (not «لا يوجد») and the problems still open — a problem closed
  in the program is off the next page;
* the seasons of the website go with the clinic's identity, the live and the
  coming ones only, Christmas among the kinds;
* the Worker is pp-20, draws all of it, and keeps no fixed blue of its own.
"""
import json
import os
from datetime import timedelta

URL = "/settings/parents-online"
WORKER = os.path.join(os.path.dirname(__file__), "..", "outside", "parents", "worker.js")


def _payload(clinic):
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        return pp.payload(db.session.get(Patient, clinic["ids"]["child"]))


def _measure(clinic, weight=None, height=None, head=None, days_ago=3):
    from app.extensions import db
    from app.models import GrowthRecord
    from app.utils.clock import local_today
    with clinic["app"].app_context():
        db.session.add(GrowthRecord(patient_id=clinic["ids"]["child"], weight_kg=weight, height_cm=height,
                                    head_circ_cm=head, record_date=local_today() - timedelta(days=days_ago)))
        db.session.commit()


def _picture(clinic):
    from app.extensions import db
    from app.models import Patient
    with clinic["app"].app_context():
        return {r["indicator"]: r for r in db.session.get(Patient, clinic["ids"]["child"]).growth_picture["rows"]}


# ---------------------------------------------------------------- growth
def test_no_measurement_no_growth_card(clinic):
    out = _payload(clinic)
    assert "growth" not in out
    assert not any(c.get("label") == "آخر وزن" for c in out["cards"])


def test_the_card_carries_the_prescriptions_own_numbers(clinic):
    _measure(clinic, weight=9.3, height=76.0, head=45.2)
    picture, g = _picture(clinic), _payload(clinic)["growth"]
    assert [r["t"] for r in g["rows"]] == [t for t in ("wfa", "hfa", "hcfa") if t in picture]
    for r in g["rows"]:
        src = picture[r["t"]]
        assert r["z"] == round(max(-4.0, min(4.0, float(src["z"]))), 2)
        assert r["p"] == (None if src["percentile"] is None else int(round(float(src["percentile"]))))
        assert r["ok"] is (abs(float(src["z"])) <= 2)
        assert r["v"] == f"{src['value']:g}"


def test_far_from_the_middle_is_not_called_normal(clinic):
    _measure(clinic, weight=2.0)          # far too light for the test child's age
    rows = {r["t"]: r for r in _payload(clinic)["growth"]["rows"]}
    assert rows["wfa"]["ok"] is False and rows["wfa"]["z"] < -2


def test_the_old_weight_card_stays_for_an_older_worker_only(clinic):
    _measure(clinic, weight=9.3)
    card = next(c for c in _payload(clinic)["cards"] if c.get("label") == "آخر وزن")
    assert card.get("gr_old") == 1


# ---------------------------------------------------------------- alerts
def _allergic_child(clinic, allergies="لبن البقر، بنسلين"):
    from app.extensions import db
    from app.models import Patient
    from app.models.patient import PatientProblem
    with clinic["app"].app_context():
        kid = db.session.get(Patient, clinic["ids"]["child"])
        kid.allergies = allergies
        db.session.add(PatientProblem(patient_id=kid.id, title="ربو شعبي", title_en="Asthma", status="active"))
        db.session.add(PatientProblem(patient_id=kid.id, title="التهاب أذن", status="resolved"))
        db.session.commit()


def _tick(clinic, allergy=True, problems=True):
    from app.models import Setting
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        Setting.set(po.ALLERGY_KEY, "1" if allergy else "0")
        Setting.set(po.PROBLEMS_KEY, "1" if problems else "0")
        clinic["db"].session.commit()


def test_nothing_is_shown_until_the_clinic_ticks_it(clinic):
    _allergic_child(clinic)
    assert "alerts" not in _payload(clinic)


def test_the_allergy_as_written_and_the_open_problems_only(clinic):
    _allergic_child(clinic)
    _tick(clinic)
    a = _payload(clinic)["alerts"]
    assert a["allergy"] == ["لبن البقر", "بنسلين"]
    assert a["problems"] == [{"t": "ربو شعبي", "t_en": "Asthma"}]


def test_each_choice_on_its_own(clinic):
    _allergic_child(clinic)
    _tick(clinic, allergy=True, problems=False)
    assert set(_payload(clinic)["alerts"]) == {"allergy"}
    _tick(clinic, allergy=False, problems=True)
    assert set(_payload(clinic)["alerts"]) == {"problems"}


def test_no_allergy_typed_as_none_is_not_a_warning(clinic):
    _allergic_child(clinic, allergies="لا يوجد")
    _tick(clinic, problems=False)
    assert "alerts" not in _payload(clinic)


def test_a_problem_closed_in_the_program_leaves_the_next_page(clinic):
    from app.models.patient import PatientProblem
    _allergic_child(clinic, allergies="")
    _tick(clinic)
    assert _payload(clinic)["alerts"]["problems"]
    with clinic["app"].app_context():
        for p in PatientProblem.query.filter_by(status="active"):
            p.status = "resolved"
        clinic["db"].session.commit()
    assert "alerts" not in _payload(clinic)


def test_the_screen_saves_both_choices_and_says_what_they_do(clinic):
    from app.models import Setting
    from app.utils import parents_outside as po
    c = clinic["sign_in"]()
    page = c.get(URL).get_data(as_text=True)
    assert "data-parents-allergies" in page and "data-parents-problems" in page
    assert 'name="parents_show_allergies" value="1" ' in page and "checked data-parents-allergies" not in page
    c.post(URL, data={"action": "save", "keep_days": "90", po.ALLERGY_KEY: "1"})
    with clinic["app"].app_context():
        assert Setting.get(po.ALLERGY_KEY) == "1" and Setting.get(po.PROBLEMS_KEY) == "0"
    assert "checked data-parents-allergies" in c.get(URL).get_data(as_text=True)


# ---------------------------------------------------------------- seasons
def test_the_seasons_go_with_the_clinic_live_and_coming_only(clinic):
    from app.models import Setting
    from app.utils import parents_outside as po
    from app.utils.clock import local_today
    with clinic["app"].app_context():
        today = local_today()
        day = lambda n: (today + timedelta(days=n)).isoformat()  # noqa: E731
        Setting.set("site_seasons", json.dumps([
            {"kind": "christmas", "on": True, "from": day(-2), "to": day(9), "ar": "عيد ميلاد مجيد", "fx": "auto"},
            {"kind": "ramadan", "on": True, "from": day(40), "to": day(70), "ar": "رمضان كريم", "fx": "none"},
            {"kind": "eid_fitr", "on": True, "from": day(-40), "to": day(-37), "ar": "عيد سعيد", "fx": "auto"},
            {"kind": "mothers", "on": False, "from": day(-1), "to": day(5), "ar": "عيد الأم", "fx": "auto"}],
            ensure_ascii=False))
        seasons = po.brand()["seasons"]
    assert [(x["kind"], x["fx"]) for x in seasons] == [("christmas", "snow"), ("ramadan", "none")]


def _site_on(clinic):
    from app.models import Setting
    with clinic["app"].app_context():
        Setting.set("mod_enabled:website", "1")
        clinic["db"].session.commit()


def test_christmas_is_a_season_of_its_own_on_the_website_screen(clinic):
    from app.utils import site_outside as so
    _site_on(clinic)
    assert "christmas" in so.SEASON_KINDS and so.SEASON_FX["christmas"] == "snow"
    assert so.SEASON_PRESETS["christmas"][0]
    page = clinic["sign_in"]().get("/website/").get_data(as_text=True)
    assert 'value="christmas"' in page


def test_saving_the_seasons_sends_them_to_the_parents_page_when_it_is_set_up(clinic, monkeypatch):
    from app.utils import parents_outside as po
    sent = []
    _site_on(clinic)
    monkeypatch.setattr(po, "configured", lambda: True)
    monkeypatch.setattr(po, "push_brand", lambda: sent.append(1) or True)
    clinic["sign_in"]().post("/website/", data={"action": "seasons", "s-new-kind": "christmas",
                                                 "s-new-ar": "عيد ميلاد مجيد", "s-new-fx": "auto"})
    assert sent == [1]


def test_a_parents_page_not_answering_never_stops_the_website_save(clinic, monkeypatch):
    from app.models import Setting
    from app.utils import parents_outside as po

    def down():
        raise po.OutsideError("upload_refused (502 )")
    _site_on(clinic)
    monkeypatch.setattr(po, "configured", lambda: True)
    monkeypatch.setattr(po, "push_brand", down)
    r = clinic["sign_in"]().post("/website/", data={"action": "seasons", "s-new-kind": "christmas",
                                                     "s-new-ar": "عيد ميلاد مجيد", "s-new-fx": "auto"})
    assert r.status_code in (200, 302)
    with clinic["app"].app_context():
        assert "christmas" in (Setting.get("site_seasons") or "")


# ---------------------------------------------------------------- the Worker
def _viewer_css():
    src = open(WORKER, encoding="utf-8").read()
    i = src.index("export const VIEWER = `")
    return src, src[i:src.index("</style></head><body>", i)]


def test_the_worker_is_pp_20_and_draws_all_of_it():
    from app.utils import parents_outside as po
    src, _ = _viewer_css()
    assert po.WORKER_VERSION == "pp-20" and "export const VERSION = 'pp-20'" in src
    for part in ("function growthNow(", "function alertBox(", "function season(", "!c.gr_old",
                 "christmas: '🎄'", "prefers-reduced-motion:no-preference", 'id="sea"'):
        assert part in src, part


def test_the_page_keeps_no_fixed_blue_of_its_own():
    _, css = _viewer_css()
    for blue in ("#0891b2", "#0a5e78", "#7dd3fc", "#bae6fd", "#e0f2fe", "#f0f9fc", "#dbeef6", "#38bdf8"):
        # only as the default of a colour variable, which the clinic's colour replaces
        assert css.count(blue) == sum(css.count(f"--{v}:{blue}") for v in ("b05", "b10", "b25")), blue
