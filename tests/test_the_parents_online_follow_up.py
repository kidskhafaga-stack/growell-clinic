"""«📈 الأهل أونلاين — المتابعة» — PARENTS_ONLINE_PLAN.md أ-٧.

Held here:

* only the administrator opens it, and its doors are in the reports list
  and on the parents' settings screen;
* the Worker's counts for the program's own pages come in and stay (the IT
  person's test page does not), and a second pull does not count twice;
* openings show by channel, wrong tries name the child with the file one
  press away, and a page never opened offers «ابعتلهم تاني» with a link
  marked as WhatsApp;
* what families did from the page is counted from the program's own rows.
"""
from datetime import date, datetime

from tests.test_the_childs_page_outside import _family, _url
from tests.test_the_parents_page_outside import local_worker  # noqa: F401

URL = "/reports/parents-online"


def test_only_the_admin_opens_it_and_its_doors(clinic):
    boss = clinic["sign_in"]("boss")
    assert boss.get(URL).status_code == 200
    assert clinic["sign_in"]("doc").get(URL).status_code in (302, 403)
    assert 'href="/reports/parents-online"' in boss.get("/reports/").get_data(as_text=True)
    assert "data-parents-stats-door" in boss.get("/settings/parents-online").get_data(as_text=True)


def _open(po, row, secret, s=None, wrong=False):
    from app.utils import parents_crypto as pc
    status, meta = po._call("GET", f"/api/{row.kind}/{row.page_id}/meta", auth=False)
    check = "0" * 64 if wrong else pc.check_for(meta, row.page_id, row.link_key, secret)
    body = {"check": check}
    if s:
        body["s"] = s
    return po._call("POST", f"/api/{row.kind}/{row.page_id}/open", body, auth=False)[0]


def test_the_counts_come_in_and_show_by_channel_with_wrong_tries(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    clinic["sign_in"]("doc").post(_url(clinic), data={"action": "publish"})
    from app.extensions import db
    from app.models import ParentPage, ParentPageStat
    from app.utils import parents_crypto as pc
    secret = pc.secret_for("2025-01-01", "01012345678")
    with clinic["app"].app_context():
        row = ParentPage.query.one()
        assert _open(po, row, secret, "wa") == 200
        assert _open(po, row, secret, "wa") == 200
        assert _open(po, row, secret) == 200
        assert _open(po, row, secret, wrong=True) == 401
        po.try_page()                                  # the IT person's test: not ours
    boss = clinic["sign_in"]("boss")
    boss.post(URL)
    boss.post(URL)                                     # a second pull counts nothing twice
    with clinic["app"].app_context():
        stats = ParentPageStat.query.all()
        assert len(stats) == 1 and stats[0].opens == 3 and stats[0].bad == 1
        assert stats[0].tally("ch") == {"wa": 2, "direct": 1}
        assert "ip" not in (stats[0].counts or "").lower()
        pid = db.session.get(ParentPage, row.id).patient_id
    page = boss.get(URL).get_data(as_text=True)
    assert "لينك الواتساب" in page and "فتح مباشر" in page
    assert f'data-ps-wrong-row="{pid}"' in page and f"/patients/{pid}" in page
    assert 'data-ps-kind="p"' in page


def test_a_page_never_opened_offers_send_again_marked_as_whatsapp(clinic, local_worker):  # noqa: F811
    _family(clinic)
    clinic["sign_in"]("doc").post(_url(clinic), data={"action": "publish"})
    page = clinic["sign_in"]("boss").get(URL).get_data(as_text=True)
    assert "data-ps-never-row" in page and "data-ps-resend" in page
    resend = page.split("data-ps-never-row")[1].split('href="')[1].split('"')[0]
    assert resend.startswith("https://wa.me/201012345678?text=") and "%3Fs%3Dwa" in resend


def test_the_message_to_the_family_carries_the_whatsapp_mark(clinic, local_worker):  # noqa: F811
    _family(clinic)
    page = clinic["sign_in"]("doc").post(_url(clinic), data={"action": "publish"},
                                          follow_redirects=True).get_data(as_text=True)
    text = page.split("data-parents-wa>")[1].split("</textarea>")[0]
    assert "?s=wa#" in text


def test_what_families_did_is_counted_from_the_programs_rows(clinic):
    from app.extensions import db
    from app.models import ParentQuestion, ParentReading, ParentRequest
    from app.utils import parents_stats as ps
    from app.utils.clock import local_today
    kid = clinic["ids"]["child"]
    now = datetime.utcnow()
    with clinic["app"].app_context():
        db.session.add_all([
            ParentRequest(patient_id=kid, kind="cert", status="done", asked_at=now, done_at=now),
            ParentRequest(patient_id=kid, kind="cert", status="cancelled", asked_at=now),
            ParentQuestion(patient_id=kid, question="؟", status="answered", asked_at=now, done_at=now),
            ParentReading(patient_id=kid, measured_on=date.today(), weight_kg=9.1, status="new", sent_at=now)])
        db.session.commit()
        today = local_today()
        rows = {a["key"]: a for a in ps.report(today, today)["actions"]}
    assert rows["requests"]["did"] == 2 and rows["requests"]["came"]["done"] == 1
    assert rows["requests"]["came"]["cancelled"] == 1
    assert rows["questions"]["came"]["answered"] == 1
    assert rows["readings"]["came"]["waiting"] == 1
    page = clinic["sign_in"]("boss").get(URL).get_data(as_text=True)
    assert 'data-ps-action="requests"' in page and 'data-ps-action="ratings"' in page


def test_the_childs_own_line_and_the_excel_file(clinic, local_worker):  # noqa: F811
    import io

    from openpyxl import load_workbook
    po, _ = local_worker
    _family(clinic)
    doc = clinic["sign_in"]("doc")
    doc.post(_url(clinic), data={"action": "publish"})
    assert 'data-child-numbers="none"' in doc.get(_url(clinic)).get_data(as_text=True)
    from app.models import ParentPage
    from app.utils import parents_crypto as pc
    with clinic["app"].app_context():
        row = ParentPage.query.one()
        assert _open(po, row, pc.secret_for("2025-01-01", "01012345678"), "wa") == 200
    boss = clinic["sign_in"]("boss")
    boss.post(URL)
    page = doc.get(_url(clinic)).get_data(as_text=True)
    assert 'data-child-numbers="yes"' in page and "لينك الواتساب" in page
    assert "/reports/parents-online" not in page            # the report's door is the administrator's
    reply = boss.get(URL + "/export.xlsx")
    assert reply.status_code == 200 and reply.mimetype.endswith("spreadsheetml.sheet")
    book = load_workbook(io.BytesIO(reply.data))
    assert book.sheetnames[0] == "الملخص" and "الصفحات" in book.sheetnames
    pages = list(book["الصفحات"].iter_rows(values_only=True))
    assert len(pages) == 2 and pages[1][3] == 1                # one page, opened once
    assert clinic["sign_in"]("doc").get(URL + "/export.xlsx").status_code in (302, 403)


def test_shown_counts_the_pages_that_offered_each_action(clinic, local_worker):  # noqa: F811
    """أ-٧ «اتعرض»: each action's funnel starts from the pages that offered
    it. A page records what it offered every time it is sent; a page sent
    before that was recorded shows «—», never a zero."""
    from app.extensions import db
    from app.models import ParentPage, Patient
    from app.utils import parents_pages as pp
    from app.utils import parents_requests as pr
    from app.utils import parents_stats as ps
    from app.utils.clock import local_today

    _family(clinic)
    today = local_today()
    with clinic["app"].app_context():
        page = pp.publish(db.session.get(Patient, clinic["ids"]["child"]))
        page.offers = None                     # as if sent before this release
        db.session.commit()
        assert all(a["shown"] is None for a in ps.report(today, today)["actions"] if a["key"] != "reopen")
        pr.save_config("cert", True, "free", None, "later")
        db.session.commit()
        page = pp.publish(db.session.get(Patient, clinic["ids"]["child"]), force=True)
        assert page.offers == "requests"
        rows = {a["key"]: a for a in ps.report(today, today)["actions"]}
        page_id = page.id
    assert rows["requests"]["shown"] == 1 and rows["vax"]["shown"] == 0
    html = clinic["sign_in"]("boss").get(URL).get_data(as_text=True)
    assert "data-ps-shown" in html and "اتعرض" in html
    with clinic["app"].app_context():          # a stopped page drops out after it stopped
        from datetime import timedelta
        db.session.get(ParentPage, page_id).stopped_at = datetime.utcnow() - timedelta(days=3)
        db.session.commit()
        assert {a["key"]: a for a in ps.report(today, today)["actions"]}["requests"]["shown"] == 0
    assert pp.offers_of({"asks": [{"t": "vax"}], "kids": [{"vx": [1]}, {"rate": [1]}, {"qa": {"open": True}}]}) \
        == "vax,questions,ratings"


def test_opened_again_after_the_page_changed(clinic, local_worker):  # noqa: F811
    """أ-٧ «🔄 فتح تاني بعد التحديث»: a page sent again with something new
    on it is «updated»; it counts as opened again once the Worker's last open
    is after that. Re-sending it unchanged is not an update."""
    from datetime import timedelta

    from app.extensions import db
    from app.models import ParentPage, ParentPageStat, Patient
    from app.utils import parents_pages as pp
    from app.utils import parents_requests as pr
    from app.utils import parents_stats as ps
    from app.utils.clock import local_today

    _family(clinic)
    today = local_today()
    with clinic["app"].app_context():
        kid = db.session.get(Patient, clinic["ids"]["child"])
        page = pp.publish(kid)
        assert page.changed_at is None                       # made, not updated
        page = pp.publish(kid, force=True)
        assert page.changed_at is None                       # sent again, nothing new
        pr.save_config("cert", True, "free", None, "later")  # something new on the page
        db.session.commit()
        page = pp.publish(kid)
        changed = page.changed_at
        assert changed is not None

        def row():
            return {a["key"]: a for a in ps.report(today, today)["actions"]}["reopen"]

        assert (row()["shown"], row()["did"]) == (1, 0)
        db.session.add(ParentPageStat(kind="p", page_id=page.page_id, opens=3,
                                      last_at=changed - timedelta(minutes=5)))
        db.session.commit()
        assert row()["did"] == 0                             # opened before the change
        ParentPageStat.query.filter_by(page_id=page.page_id).update({"last_at": changed + timedelta(minutes=5)})
        db.session.commit()
        assert row()["did"] == 1 and row()["came"] == {"not_opened": 0}
        assert ParentPage.query.count() == 1
    html = clinic["sign_in"]("boss").get(URL).get_data(as_text=True)
    assert 'data-ps-action="reopen"' in html


def test_the_icon_and_fingerprint_counters_come_with_the_pull(clinic, local_worker):  # noqa: F811
    """أ-١٥'s counters (saved as an icon, opened from it, fingerprint on) were
    only behind a button on the settings card. «حدّث الأرقام» brings them to
    the follow-up screen too, as totals since the start, and into Excel."""
    import io

    from openpyxl import load_workbook

    po, _ = local_worker
    _family(clinic)
    clinic["sign_in"]("doc").post(_url(clinic), data={"action": "publish"})
    from app.models import ParentPage
    from app.utils import parents_stats as ps

    boss = clinic["sign_in"]("boss")
    assert "data-ps-app" not in boss.get(URL).get_data(as_text=True)   # nothing pulled yet
    with clinic["app"].app_context():
        page_id = ParentPage.query.one().page_id
        for e in ("install", "app", "bio"):
            assert po._call("POST", "/api/appstat", {"e": e, "k": "p", "i": page_id}, auth=False)[0] == 200
        assert po._call("POST", "/api/appstat", {"e": "app", "k": "p", "i": page_id}, auth=False)[0] == 200  # once a day
    boss.post(URL)
    with clinic["app"].app_context():
        assert ps.app_numbers() == {"install": 1, "app": 1, "bio": 1}
    html = boss.get(URL).get_data(as_text=True)
    assert 'data-ps-app-n="install"' in html and "على موبايلات الأهل" in html and "موبايل حافظ الصفحة" in html
    wb = load_workbook(io.BytesIO(boss.get(URL + "/export.xlsx").data))
    first = [str(c.value) for row in wb.worksheets[0].iter_rows() for c in row]
    assert any("موبايل حافظ الصفحة" in v for v in first)
