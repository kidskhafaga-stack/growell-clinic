"""Reports and results on the parents' site — PARENTS_ONLINE_PLAN.md أ-٣ب.

Once the parents' site is set up, an approved assessment report and the lab
results the doctor has seen go there as the family's own page (``r``),
opened with the child's date of birth and the last four digits of their
number, and shown inside the page in a sandboxed frame. The message carries
that link and never the secret; a referring doctor's copy, and a clinic
without the site, go the way they did.
"""
from tests.test_a_result_the_doctor_saw_first import _answered, _shares as lab_shares  # noqa: F401
from tests.test_a_result_the_doctor_saw_first import sending  # noqa: F401 — fixture
from tests.test_a_result_line_by_line import bench  # noqa: F401 — fixture
from tests.test_the_sample_nobody_drew import lab  # noqa: F401 — fixture
from tests.test_an_assessment_report_to_the_family import _approved, family  # noqa: F401
from tests.test_an_assessment_the_specialist_writes import neuro  # noqa: F401 — fixture
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — fixture


def _open(po, row, born="2025-01-01", phone="01001234567"):
    from app.utils import parents_crypto as pc

    status, meta = po._call("GET", f"/api/r/{row.page_id}/meta", auth=False)
    assert status == 200
    secret = pc.secret_for(born, phone)
    check = pc.check_for(meta, row.page_id, row.link_key, secret)
    status, opened = po._call("POST", f"/api/r/{row.page_id}/open", {"check": check}, auth=False)
    assert status == 200
    return pc.unseal({**meta, **opened, "wraps": [{"check": check, "w": opened["w"]}]},
                     row.page_id, row.link_key, secret)


def test_the_assessment_report_goes_to_the_parents_site(family, local_worker):  # noqa: F811
    po, port = local_worker
    from app.models import AssessmentShare, MessageLog, ParentPage

    aid = _approved(family)
    family["sign_in"]("doc").post(f"/assessments/{aid}/send")
    with family["app"].app_context():
        page = ParentPage.query.one()
        assert (page.kind, page.ref_kind, page.ref_id) == ("r", "assessment", aid)
        log = MessageLog.query.one()
        assert f"127.0.0.1:{port}/r/{page.page_id}?s=wa#" in log.body
        assert "/assessments/r/" not in log.body and "2025-01-01" not in log.body
        assert AssessmentShare.query.one().mode == "link"
        body = _open(po, page)
        assert "data-sheet-tool" in body["doc"] and "تأخر في التواصل الاجتماعي" in body["doc"]
        assert body["doc_en"] and body["cards"] == []
    # Sent once: a second press does not send another.
    family["sign_in"]("doc").post(f"/assessments/{aid}/send")
    with family["app"].app_context():
        assert MessageLog.query.count() == 1


def test_the_family_results_go_there_and_the_doctors_copy_does_not(sending, local_worker):  # noqa: F811
    po, port = local_worker
    from app.models import MessageLog, ParentPage, ResultShare

    oid = _answered(sending)
    sending["sign_in"]("doc").post("/labs/results/seen", data={"order": [oid]})
    with sending["app"].app_context():
        page = ParentPage.query.one()
        share = ResultShare.query.one()
        assert (page.kind, page.ref_kind, page.ref_id) == ("r", "lab", share.id)
        log = MessageLog.query.one()
        assert f"/r/{page.page_id}?s=wa#" in log.body and "/labs/r/" not in log.body
        body = _open(po, page)
        assert f'data-card="{oid}"' in body["doc"]

    # The referring doctor's copy: the clinic's own link, as before.
    sending["sign_in"]("doc").post("/labs/results/to-doctor",
                                   data={"order": [oid], "external_doctor_id": sending["ext"]})
    with sending["app"].app_context():
        assert ParentPage.query.count() == 1
        sent = MessageLog.query.order_by(MessageLog.id.desc()).first()
        assert sent.template_type.startswith("lab_result_doctor") and "/labs/r/" in sent.body


def test_no_site_answer_falls_back_to_the_old_way(family, local_worker, monkeypatch):  # noqa: F811
    po, _ = local_worker
    from app.models import MessageLog, ParentPage

    monkeypatch.setattr(po, "_call", lambda *a, **k: (_ for _ in ()).throw(po.OutsideError("no_answer")))
    aid = _approved(family)
    family["sign_in"]("doc").post(f"/assessments/{aid}/send")
    with family["app"].app_context():
        assert "/assessments/r/" in MessageLog.query.one().body
        assert ParentPage.query.filter(ParentPage.uploaded_at.isnot(None)).count() == 0


def test_the_viewer_shows_a_report_in_a_sandboxed_frame():
    import os
    path = os.path.join(os.path.dirname(__file__), "..", "outside", "parents", "worker.js")
    src = open(path, encoding="utf-8").read()
    assert "f.setAttribute('sandbox', 'allow-scripts allow-modals')" in src
    assert "allow-same-origin" not in src and "f.srcdoc =" in src
