"""صفحة الأهل الجديدة: «ابني محتاج إيه وإمتى؟» — PARENTS_ONLINE_PLAN.md ٣-ط.

Held here:

* the payload carries ``vax`` (the doses left with their dates, the vaccines
  given, counts) and the child's short name and age, built from the same
  plan the clinic sees — nothing from the age alone;
* the old vaccine parts stay on the payload for an older Worker, marked
  ``vx_old`` so pp-16 leaves them out;
* the Worker draws the answer first and folds the rest, keeps the old layout
  for a payload without ``vax``, and the program asks for pp-16;
* ط-٦ (the owner: «هنا في كذا تخصصات بتبقي محتاجه متابعة اكثر وتفاصيل
  اكثر»): a child followed for a specialty gets it first and open — the
  review day as a card, the doctor's warning signs, the readings asked for —
  never folded; the family card names the specialty.
"""
import os
import re

from tests.test_loyalty_points import _dose

WORKER = os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js")


def test_the_payload_leads_with_what_the_child_needs(clinic):
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp

    kid = clinic["ids"]["child"]
    _dose(clinic, kid, days_ago=30)
    with clinic["app"].app_context():
        p = db.session.get(Patient, kid)
        p.full_name = "عبد الرحمن محمد علي"
        body = pp.payload(p)
        vax = body["vax"]
        assert vax["doses"] == 1 and vax["years"] == 1
        assert [g["n"] for g in vax["given"]] == ["المكورات الرئوية"] and vax["given"][0]["c"] == 1
        assert vax["given"][0]["br"] == ["Prevenar"]
        # dose 2 and 3 of the course begun here, with dates, oldest first
        left = [x for x in vax["left"] if x["n"] == "المكورات الرئوية"]
        assert [x["d"] for x in left] == [2, 3] and all(x["of"] == 3 and x["done"] == 1 for x in left)
        assert left[0]["at"] <= left[1]["at"] and left[0]["br"] == "Prevenar"
        assert all("n_en" in x for x in vax["left"])
        # a vaccine never begun here is not a dose «left»
        assert not [x for x in vax["left"] if x["n"] == "شلل الأطفال"]
        assert body["short"] == "عبد الرحمن محمد" and body["age"] and body["age_en"]
        # the old parts are still there for an older Worker, and marked
        assert all(c.get("vx_old") for c in body["cards"] if c["label"] in ("جرعات اتاخدت", "الجرعة الجاية"))
        assert body["sections"][0]["vx_old"] == 1


def test_a_child_with_nothing_given_has_an_empty_plan(clinic):
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp

    with clinic["app"].app_context():
        vax = pp.payload(db.session.get(Patient, clinic["ids"]["child"]))["vax"]
        assert vax == {"left": [], "given": [], "doses": 0, "years": 0}


def test_the_worker_draws_the_answer_first_and_folds_the_rest():
    src = open(WORKER, encoding="utf-8").read()
    assert int(re.search(r"export const VERSION = 'pp-(\d+)'", src).group(1)) >= 16   # pp-16 or newer
    # the new layout only for a payload that carries ``vax``
    assert "if (kids.some(k => k && k.vax && Array.isArray(k.vax.left))) { renderNew(v, kids)" in src
    # the old vaccine parts left out, the rest folded
    # (pp-20 leaves out the old «آخر وزن» card too, when the growth card shows it)
    assert "filter(c => !c.vx_old" in src and "filter(sec => !sec.vx_old && !sec.spec)" in src
    for part in ("fold('fbw', rate(k)", "fold('opw np', vaxBox(k)", "fold('akw np', asks(k)", "fold('np', qa(k)",
                 "fold('np', reads(k)", "fold('upw np', ups(k)"):
        assert part in src, part
    # missed / next / later split by the phone's own day
    assert "dayOf(x.at) < now" in src and "dayOf(x.at) >= now" in src
    # no motion for whoever turned motion off; printing opens every fold
    assert "@media (prefers-reduced-motion:reduce){.nxh,.kpan,.fold[open]>.fbd{animation:none!important}" in src
    assert "addEventListener('beforeprint'" in src


def test_the_program_asks_for_pp16():
    from app.utils import parents_outside as po
    assert int(po.WORKER_VERSION.split("-")[1]) >= 16


def test_a_specialty_child_gets_the_follow_up_first_and_open():
    src = open(WORKER, encoding="utf-8").read()
    body = src[src.index("function kidPanel(k, many) {"):src.index("function kidStatus(k) {")]
    # the specialty block and its readings come before the vaccines
    assert body.index("add(sp)") < body.index("add(nx)")
    assert "if (spReads) { const r = reads(k); r.classList.add('spread'); add(r) }" in body
    # specialty sections are not folded; the other sections still are
    assert "filter(sec => !sec.vx_old && !sec.spec)" in body
    assert "if (!spReads && k.reads" in body
    spec = src[src.index("function specBlock(k) {"):src.index("function kidPanel(k, many) {")]
    assert "list.filter(x => x.warn).forEach(sec => { const s2 = section(sec); s2.classList.add('warn')" in spec
    assert "T[L].sp_range(dmy(x.at), dmy(x.to))" in spec and "T[L].rel(n)" in spec
    # the family card names the specialty, and its review can be the status
    assert "el('span', 'kspec', pick(x, 'title'))" in src
    assert "T[L].k_spec(dayMonth(rv))" in src
