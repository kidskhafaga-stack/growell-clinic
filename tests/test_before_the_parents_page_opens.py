"""«قبل التشغيل» — PARENTS_ONLINE_PLAN.md أ-١٤.

The same parents' page for any doctor or centre; what differs is what each
clinic has set. Held here:

* a clinic that has set nothing is told every step, in order, and is not
  «ready»;
* each row is read from what is set — a successful test and a sent brand
  turn their rows green, an older Worker turns «tested» back to a step;
* the clinic's own choices are shown as choices and never block «ready»;
* a specialty card is listed only when a doctor here works its panel, and
  says whether its warning signs wait for that doctor;
* the key itself never appears.
"""
import os
from datetime import datetime

import pytest

from tests.test_the_parents_online_screen import URL, no_outside  # noqa: F401
from tests.test_the_parents_page_outside import local_worker  # noqa: F401


def _rows(page):
    import re
    return dict(re.findall(r'data-launch-row="([a-z_]+)" data-launch-state="([a-z]+)"', page))


def _logo(clinic, size=256):
    from PIL import Image

    from app.data_home import upload_dir
    from app.extensions import db
    from app.models import Setting
    with clinic["app"].app_context():
        folder = upload_dir("clinic")
        os.makedirs(folder, exist_ok=True)
        Image.new("RGB", (size, size), (20, 110, 140)).save(os.path.join(folder, f"logo_{size}.png"))
        Setting.set("clinic_logo", f"logo_{size}.png")
        Setting.set("clinic_name_ar", "عيادة التجربة")
        db.session.commit()


def test_a_clinic_that_set_nothing_is_told_every_step(clinic, no_outside):
    page = clinic["sign_in"]("boss").get(URL).get_data(as_text=True)
    assert 'data-parents-launch="not_ready"' in page
    rows = _rows(page)
    assert rows["address"] == rows["key"] == rows["tried"] == rows["brand"] == "todo"
    assert rows["requests"] == rows["readings"] == rows["uploads"] == rows["questions"] == "choice"
    # The order a new clinic does them in: the connection, the brand, the choices.
    order = list(rows)
    assert order.index("address") < order.index("tried") < order.index("brand") < order.index("requests")
    assert not [k for k in rows if k.startswith("card_")]          # the panels part is off


def test_a_small_logo_is_named(clinic, no_outside):
    _logo(clinic, size=100)
    from app.utils import parents_launch as launch
    with clinic["app"].test_request_context():
        brand = next(r for r in launch.checklist(lambda *a, **k: "#")["rows"] if r["key"] == "brand")
    assert brand["state"] == "todo" and brand["args"]["missing"] == ["logo_small"]


def test_a_test_that_passed_and_a_sent_brand_make_it_ready(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _logo(clinic)
    boss = clinic["sign_in"]("boss")
    before = _rows(boss.get(URL).get_data(as_text=True))
    assert before["address"] == before["key"] == "ok" and before["tried"] == "todo"
    assert before["brand_unsent"] == "todo"
    page = boss.post(URL, data={"action": "try"}).get_data(as_text=True)
    page = boss.get(URL).get_data(as_text=True)
    rows = _rows(page)
    assert rows["tried"] == rows["brand_sent"] == "ok"
    assert 'data-parents-launch="ready"' in page and "data-launch-ready" in page
    # The key is never on the page.
    assert po.key() not in page


def test_an_older_worker_turns_the_test_back_into_a_step(clinic, no_outside):
    from app.extensions import db
    from app.models import Setting
    from app.utils import parents_launch as launch
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        Setting.set(launch.LAST_TRY_KEY, f"pp-3 {datetime.utcnow().isoformat(timespec='seconds')}")
        db.session.commit()
    page = clinic["sign_in"]("boss").get(URL).get_data(as_text=True)
    assert _rows(page)["tried_old"] == "todo"
    assert "pp-3" in page and po.WORKER_VERSION in page


def test_the_choices_never_block_ready(clinic, no_outside):
    from app.utils import parents_launch as launch
    with clinic["app"].test_request_context():
        out = launch.checklist(lambda *a, **k: "#")
    choices = [r for r in out["rows"] if r["state"] == "choice"]
    assert choices and out["of"] == len(out["rows"]) - len(choices)


@pytest.fixture()
def neurologist(clinic):
    from app.extensions import db
    from app.models import Setting, User
    with clinic["app"].app_context():
        Setting.set("mod_enabled:panels", "1")
        db.session.get(User, clinic["ids"]["doctor"]).specialty_panels = "neurology"
        db.session.commit()
    return clinic


def test_a_card_is_listed_only_for_a_panel_a_doctor_here_works(neurologist, no_outside):
    c = neurologist
    rows = _rows(c["sign_in"]("boss").get(URL).get_data(as_text=True))
    assert rows.get("card_off") == "choice"
    from app.utils import parents_launch as launch
    with c["app"].test_request_context():
        cards = [r for r in launch.checklist(lambda *a, **k: "#")["rows"] if r["key"].startswith("card_")]
    assert [r["args"]["card"]["en"] for r in cards] == ["🧠 Seizure follow-up"]   # no heart or diabetes doctor here


def test_a_card_on_waits_for_its_doctor_then_is_ready(neurologist, no_outside):
    c = neurologist
    from app.extensions import db
    from app.models import User
    from app.utils import parents_cards as pc
    with c["app"].app_context():
        doc = db.session.get(User, c["ids"]["doctor"])
        pc.set_on("seizures", True, doc)
        db.session.commit()
    rows = _rows(c["sign_in"]("boss").get(URL).get_data(as_text=True))
    assert rows["card_unapproved"] == "todo"
    with c["app"].app_context():
        doc = db.session.get(User, c["ids"]["doctor"])
        row = pc.save_draft("seizures", pc.card("seizures")["draft"], doc)
        pc.approve(row, doc)
        db.session.commit()
    rows = _rows(c["sign_in"]("boss").get(URL).get_data(as_text=True))
    assert rows["card_ready"] == "ok" and "card_unapproved" not in rows
