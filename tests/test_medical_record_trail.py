"""سجل التعديل والحذف للسجلات الطبية (SECURITY_PLAN.md أ-٥ (٥)).

Asked as «الحذف تعليم ويرجع بزرار للمدير، وجدول تدقيق بيتضاف ليه بس، فيه كل
خانة قبل/بعد» — checked by «حذف ثم رجّعه يرجّع السجل بكل بياناته». Held here:

* deleting a prescription from its screen keeps it and its items; «رجّعه»
  (the manager) brings them back with the same ids and every field, once;
* an edit keeps each changed field before and after; bookkeeping alone, or a
  save that changed nothing, keeps nothing;
* the trail is only ever added to;
* a record whose visit is gone can't come back on its own — the visit first;
* the screen is the manager's, with a door from the security log;
* a deleted document keeps its file, so it comes back whole.
"""
import json
import os

import pytest


def _rx(clinic):
    from app.extensions import db
    from app.models import Prescription, PrescriptionItem

    with clinic["app"].app_context():
        rx = Prescription(patient_id=clinic["ids"]["child"], doctor_id=clinic["ids"]["doctor"],
                          visit_id=clinic["ids"]["visit"], diagnosis="التهاب لوز", notes="بعد الأكل")
        rx.items = [PrescriptionItem(drug_name="Augmentin 457", dose="5 مل", frequency="مرتين",
                                     duration="7 أيام"),
                    PrescriptionItem(drug_name="Paracetamol", dose="4 مل", frequency="عند اللزوم")]
        db.session.add(rx)
        db.session.commit()
        return rx.id, [i.id for i in rx.items]


def _trail(clinic, **kw):
    from app.models import RecordTrail

    with clinic["app"].app_context():
        return [(r.action, r.entity, r.entity_id, r.head, json.loads(r.data), r.batch, r.patient_id)
                for r in RecordTrail.query.filter_by(**kw).order_by(RecordTrail.id).all()]


def test_delete_then_restore_brings_it_back_whole(clinic):
    from app.extensions import db
    from app.models import Prescription, PrescriptionItem

    rx_id, item_ids = _rx(clinic)
    clinic["sign_in"]("doc").post(f"/prescriptions/{rx_id}/delete")
    with clinic["app"].app_context():
        assert db.session.get(Prescription, rx_id) is None
        assert PrescriptionItem.query.filter(PrescriptionItem.id.in_(item_ids)).count() == 0
    kept = _trail(clinic, action="delete")
    assert sorted((e, h) for _, e, _, h, *_ in kept) == [
        ("prescription_items", False), ("prescription_items", False), ("prescriptions", True)]
    batch = kept[0][5]
    from app.models import RecordTrail
    with clinic["app"].app_context():
        assert {r.user_id for r in RecordTrail.query.all()} == {clinic["ids"]["doctor"]}
    assert {k[5] for k in kept} == {batch} and {k[6] for k in kept} == {clinic["ids"]["child"]}

    boss = clinic["sign_in"]("boss")
    page = boss.get("/users/record-trail?kind=delete").get_data(as_text=True)
    assert page.count("data-trail-restore ") == 1 and "روشتة" in page and "طفل" in page
    assert "ومعاه 2 سجل" in page
    # only the manager
    assert clinic["sign_in"]("doc").post(f"/users/record-trail/{batch}/restore").status_code in (302, 403)
    with clinic["app"].app_context():
        assert db.session.get(Prescription, rx_id) is None

    r = boss.post(f"/users/record-trail/{batch}/restore", data={"kind": "delete"},
                  headers={"Referer": "https://evil.example/"})
    assert r.headers["Location"].endswith("/users/record-trail?kind=delete")
    with clinic["app"].app_context():
        rx = db.session.get(Prescription, rx_id)
        assert (rx.diagnosis, rx.notes, rx.patient_id, rx.visit_id) == (
            "التهاب لوز", "بعد الأكل", clinic["ids"]["child"], clinic["ids"]["visit"])
        assert sorted((i.id, i.drug_name, i.dose, i.frequency) for i in rx.items) == sorted([
            (item_ids[0], "Augmentin 457", "5 مل", "مرتين"), (item_ids[1], "Paracetamol", "4 مل", "عند اللزوم")])
    assert [k[0] for k in _trail(clinic, action="restore")] == ["restore"]
    page = boss.get("/users/record-trail?kind=delete").get_data(as_text=True)
    assert "data-trail-restored" in page and "data-trail-restore " not in page
    # once only
    boss.post(f"/users/record-trail/{batch}/restore")
    with clinic["app"].app_context():
        assert PrescriptionItem.query.filter_by(prescription_id=rx_id).count() == 2
    assert len(_trail(clinic, action="restore")) == 1


def test_an_edit_keeps_each_field_before_and_after(clinic):
    from app.extensions import db
    from app.models import Visit

    with clinic["app"].test_request_context():
        v = db.session.get(Visit, clinic["ids"]["visit"])
        v.chief_complaint, v.plan = "سخونية", "خافض حرارة"
        db.session.commit()
        v = db.session.get(Visit, clinic["ids"]["visit"])
        v.plan = "مضاد حيوي"
        db.session.commit()
        v = db.session.get(Visit, clinic["ids"]["visit"])
        v.status = "completed"          # the visit's workflow, not what was written
        v.plan = "مضاد حيوي"            # the same value: nothing changed
        db.session.commit()
    edits = _trail(clinic, action="edit")
    assert [(e, d) for _, e, _, _, d, *_ in edits] == [
        ("visits", {"chief_complaint": [None, "سخونية"], "plan": [None, "خافض حرارة"]}),
        ("visits", {"plan": ["خافض حرارة", "مضاد حيوي"]})]
    assert edits[0][6] == clinic["ids"]["child"]
    page = clinic["sign_in"]("boss").get(
        f"/users/record-trail?kind=edit&patient_id={clinic['ids']['child']}").get_data(as_text=True)
    assert 'data-trail-field="plan"' in page and "خافض حرارة" in page and "مضاد حيوي" in page
    assert "الخطة" in page and "data-trail-patient" in page


def test_the_trail_is_only_added_to(clinic):
    from app.extensions import db
    from app.models import RecordTrail, Visit

    with clinic["app"].app_context():
        v = db.session.get(Visit, clinic["ids"]["visit"])
        v.notes = "ملاحظة"
        db.session.commit()
        row = RecordTrail.query.first()
        row.data = "{}"
        with pytest.raises(RuntimeError):
            db.session.commit()
        db.session.rollback()
        db.session.delete(RecordTrail.query.first())
        with pytest.raises(RuntimeError):
            db.session.commit()
        db.session.rollback()
        assert json.loads(RecordTrail.query.first().data) == {"notes": [None, "ملاحظة"]}


def test_a_diagnosis_waits_for_its_visit(clinic):
    from app.extensions import db
    from app.models import Diagnosis, Visit

    with clinic["app"].app_context():
        db.session.add(Diagnosis(visit_id=clinic["ids"]["visit"], title="نزلة برد", code="J00"))
        db.session.commit()
        dx = Diagnosis.query.first()
        db.session.delete(dx)
        db.session.commit()
        db.session.delete(db.session.get(Visit, clinic["ids"]["visit"]))
        db.session.commit()
    order = []
    for t in _trail(clinic, action="delete"):
        if t[5] not in order:
            order.append(t[5])
    dx_batch, visit_batch = order          # the diagnosis first, then its visit
    boss = clinic["sign_in"]("boss")
    page = boss.post(f"/users/record-trail/{dx_batch}/restore", follow_redirects=True).get_data(as_text=True)
    assert "رجّع ده الأول" in page
    with clinic["app"].app_context():
        assert Diagnosis.query.count() == 0
    boss.post(f"/users/record-trail/{visit_batch}/restore")
    boss.post(f"/users/record-trail/{dx_batch}/restore")
    with clinic["app"].app_context():
        assert db.session.get(Visit, clinic["ids"]["visit"]) is not None
        assert [(d.title, d.code) for d in Diagnosis.query.all()] == [("نزلة برد", "J00")]


def test_a_deleted_document_keeps_its_file(clinic):
    from app.extensions import db
    from app.models import PatientAttachment
    from app.utils.uploads import docs_dir

    with clinic["app"].app_context():
        att = PatientAttachment(patient_id=clinic["ids"]["child"], filename="trail-test.pdf",
                                original_name="تحليل دم.pdf", kind="lab")
        db.session.add(att)
        db.session.commit()
        aid, path = att.id, os.path.join(docs_dir(), "trail-test.pdf")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "wb").write(b"%PDF-1.4")
    clinic["sign_in"]("doc").post(f"/patients/documents/{aid}/delete")
    assert os.path.isfile(path)
    batch = _trail(clinic, action="delete")[0][5]
    clinic["sign_in"]("boss").post(f"/users/record-trail/{batch}/restore")
    with clinic["app"].app_context():
        att = db.session.get(PatientAttachment, aid)
        assert (att.filename, att.original_name) == ("trail-test.pdf", "تحليل دم.pdf")


def test_the_screen_is_the_managers_with_a_door(clinic):
    boss = clinic["sign_in"]("boss")
    assert "data-to-record-trail" in boss.get("/users/audit").get_data(as_text=True)
    page = boss.get("/users/record-trail").get_data(as_text=True)
    assert "data-trail-empty" in page and "data-trail-chips" in page
    assert clinic["sign_in"]("doc").get("/users/record-trail").status_code in (302, 403)
    child = clinic["ids"]["child"]
    assert f"/users/record-trail?patient_id={child}" in boss.get(f"/patients/{child}").get_data(as_text=True)
    assert "data-to-record-trail" not in clinic["sign_in"]("doc").get(f"/patients/{child}").get_data(as_text=True)


def test_the_guide():
    from app.utils import handbook

    src = open(handbook.__file__, encoding="utf-8").read()
    assert "سجل تعديل وحذف السجلات الطبية" in src and "Medical record edits and deletions" in src
