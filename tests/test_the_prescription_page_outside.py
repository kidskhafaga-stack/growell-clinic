"""The prescription's own page outside the clinic — PARENTS_ONLINE_PLAN.md أ-٣.

Made only when a person presses the button (or sends the family their copy);
it holds the prescription as the doctor wrote it, opens with the date of
birth and the last four digits of a registered number, and once it exists
its code prints on the paper and the WhatsApp copy carries its link.
"""
from datetime import date

from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture


def _rx(clinic):
    from app.extensions import db
    from app.models import Prescription, PrescriptionItem
    with clinic["app"].app_context():
        rx = Prescription(patient_id=clinic["ids"]["child"], doctor_id=clinic["ids"]["doctor"],
                          rx_date=date(2026, 12, 19), diagnosis="التهاب لوز")
        db.session.add(rx)
        db.session.flush()
        db.session.add(PrescriptionItem(prescription_id=rx.id, drug_name="Augmentin 457",
                                        dose="5 مل", frequency="كل ١٢ ساعة", duration="٧ أيام",
                                        instructions="بعد الأكل"))
        db.session.add(PrescriptionItem(prescription_id=rx.id, drug_name="سرّ الدكتور",
                                        dose="x", printed=False))
        db.session.commit()
        return rx.id


def test_the_page_holds_what_the_doctor_wrote_and_what_prints(clinic):
    _family(clinic)
    rid = _rx(clinic)
    from app.extensions import db
    from app.models import Prescription
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        body = pp.rx_payload(db.session.get(Prescription, rid))
        text = repr(body)
        assert "Augmentin 457" in text and "5 مل · كل ١٢ ساعة · ٧ أيام — بعد الأكل" in text
        assert "سرّ الدكتور" not in text          # a line that does not print
        assert "01012345678" not in text


def test_without_the_setup_no_button_and_nothing_leaves(clinic, no_outside):  # noqa: F811
    _family(clinic)
    rid = _rx(clinic)
    client = clinic["sign_in"]("doc")
    page = client.get(f"/prescriptions/{rid}").get_data(as_text=True)
    assert "data-rx-parents" not in page and "data-rx-parents-qr" not in page
    client.post(f"/prescriptions/{rid}/parents-page", data={"action": "publish"})
    from app.models import ParentPage
    with clinic["app"].app_context():
        assert ParentPage.query.count() == 0


def test_made_opened_printed_sent_and_closed(clinic, local_worker):  # noqa: F811
    po, port = local_worker
    _family(clinic)
    rid = _rx(clinic)
    client = clinic["sign_in"]("doc")
    page = client.get(f"/prescriptions/{rid}").get_data(as_text=True)
    assert "data-rx-parents-make" in page and "data-rx-parents-qr" not in page

    client.post(f"/prescriptions/{rid}/parents-page", data={"action": "publish"})
    from app.models import MessageLog, ParentPage
    from app.utils import parents_crypto as pc
    with clinic["app"].app_context():
        row = ParentPage.query.one()
        assert (row.kind, row.ref_id) == ("rx", rid)
        status, meta = po._call("GET", f"/api/rx/{row.page_id}/meta", auth=False)
        assert status == 200
        secret = pc.secret_for("2025-01-01", "01012345678")
        check = pc.check_for(meta, row.page_id, row.link_key, secret)
        status, opened = po._call("POST", f"/api/rx/{row.page_id}/open", {"check": check}, auth=False)
        assert status == 200
        body = pc.unseal({**meta, **opened, "wraps": [{"check": check, "w": opened["w"]}]},
                         row.page_id, row.link_key, secret)
        assert "Augmentin 457" in repr(body)
        page_id = row.page_id

    # Its code is on the paper, marked as opened from the paper.
    page = client.get(f"/prescriptions/{rid}").get_data(as_text=True)
    assert "data-rx-parents-qr" in page and "data-rx-parents-stop" in page
    assert client.get(f"/prescriptions/{rid}/parents-qr.svg").status_code == 200
    # The digital copy keeps its own verification code, not this one.
    assert "data-rx-parents-qr" not in client.get(f"/prescriptions/{rid}?digital=1").get_data(as_text=True)

    # «Send to the family» carries this page's link — never the secret.
    client.post(f"/prescriptions/{rid}/send")
    with clinic["app"].app_context():
        sent = MessageLog.query.order_by(MessageLog.id.desc()).first()
        assert f"/rx/{page_id}?s=wa#" in sent.body
        assert "2025-01-01" not in sent.body
        assert ParentPage.query.count() == 1      # the same page, not a second

    client.post(f"/prescriptions/{rid}/parents-page", data={"action": "stop"})
    with clinic["app"].app_context():
        assert ParentPage.query.one().stopped_at is not None
    assert client.get(f"/prescriptions/{rid}/parents-qr.svg").status_code == 404


def test_the_childs_page_and_the_prescriptions_are_separate(clinic, local_worker):  # noqa: F811
    _family(clinic)
    rid = _rx(clinic)
    client = clinic["sign_in"]("doc")
    client.post(f"/vaccinations/{clinic['ids']['child']}/parents-page", data={"action": "publish"})
    client.post(f"/prescriptions/{rid}/parents-page", data={"action": "publish"})
    from app.models import ParentPage
    with clinic["app"].app_context():
        assert sorted((p.kind, p.ref_id) for p in ParentPage.query.all()) == [("p", None), ("rx", rid)]
