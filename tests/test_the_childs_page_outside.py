"""The child's page outside the clinic — PARENTS_ONLINE_PLAN.md أ-٢.

Made only when a person presses the button; it holds the vaccines as
recorded, opens with the date of birth and the last four digits of a
registered number, and the certificate's code opens it once it exists.
"""
from datetime import date

import pytest

from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture


def _family(clinic, phones=(("mother", "01012345678"),)):
    from app.extensions import db
    from app.models import Family, Parent, Patient, PatientVaccine
    with clinic["app"].app_context():
        child = db.session.get(Patient, clinic["ids"]["child"])
        fam = Family(family_name="عيلة التجربة")
        db.session.add(fam)
        db.session.flush()
        for rel, ph in phones:
            db.session.add(Parent(family_id=fam.id, relation=rel, full_name=rel, phone=ph,
                                  is_primary_contact=rel == "mother"))
        child.family_id = fam.id
        db.session.add(PatientVaccine(patient_id=child.id, vaccine_id=clinic["ids"]["pcv"],
                                      brand_id=clinic["ids"]["brand"], dose_number=1,
                                      given_date=date(2025, 3, 3), event_type="given"))
        db.session.commit()
        return child.id


def _url(clinic):
    return f"/vaccinations/{clinic['ids']['child']}/parents-page"


@pytest.fixture
def no_outside(monkeypatch):
    from app.utils import parents_outside as po
    monkeypatch.delenv(po.ENV_URL, raising=False)
    monkeypatch.delenv(po.ENV_KEY, raising=False)


def test_the_page_holds_the_vaccine_as_recorded_and_no_number(clinic):
    _family(clinic)
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        body = pp.payload(db.session.get(Patient, clinic["ids"]["child"]))
        text = repr(body)
        assert "Prevenar" in text and "2025-03-03" in text
        assert [c for c in body["cards"] if c["label"] == "الجرعة الجاية"]
        assert "01012345678" not in text and "5678" not in text


def test_the_numbers_are_the_familys_without_repeats(clinic):
    _family(clinic, (("mother", "01012345678"), ("father", "0101 234 5678"), ("father", "01198765432")))
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        phones = pp._phones(db.session.get(Patient, clinic["ids"]["child"]))
        assert phones == [("01012345678", "mother"), ("01198765432", "father")]


def test_without_the_setup_nothing_leaves(clinic, no_outside):
    _family(clinic)
    client = clinic["sign_in"]()
    page = client.get(_url(clinic)).get_data(as_text=True)
    assert 'data-parents-page="not_configured"' in page
    client.post(_url(clinic), data={"action": "publish"})
    from app.models import ParentPage
    with clinic["app"].app_context():
        assert ParentPage.query.count() == 0


def test_made_opened_by_the_mother_and_closed(clinic, local_worker):  # noqa: F811
    po, port = local_worker
    _family(clinic)
    client = clinic["sign_in"]("doc")
    page = client.post(_url(clinic), data={"action": "publish"}, follow_redirects=True).get_data(as_text=True)
    assert 'data-parents-page="live"' in page and f"127.0.0.1:{port}/p/" in page
    from app.models import ActivityLog, ParentPage
    from app.utils import parents_crypto as pc
    with clinic["app"].app_context():
        row = ParentPage.query.one()
        assert ActivityLog.query.filter_by(action="parents_page.publish").count() == 1
        status, meta = po._call("GET", f"/api/p/{row.page_id}/meta", auth=False)
        assert status == 200 and meta["hint"] == [{"r": "mother", "d": "010"}]
        secret = pc.secret_for("2025-01-01", "01012345678")
        check = pc.check_for(meta, row.page_id, row.link_key, secret)
        status, opened = po._call("POST", f"/api/p/{row.page_id}/open", {"check": check}, auth=False)
        assert status == 200
        body = pc.unseal({**meta, **opened, "wraps": [{"check": check, "w": opened["w"]}]},
                         row.page_id, row.link_key, secret)
        assert body["name"] == "طفل" and "Prevenar" in repr(body)
    # the WhatsApp message carries the link and never the secret
    assert "2025-01-01" not in page.split("data-parents-wa")[1].split("</textarea>")[0]
    client.post(_url(clinic), data={"action": "stop"})
    with clinic["app"].app_context():
        row = ParentPage.query.one()
        assert row.stopped_at is not None
        assert po._call("GET", f"/api/p/{row.page_id}/meta", auth=False)[0] == 404


def test_the_certificate_code_opens_the_page_once_it_exists(clinic, local_worker):  # noqa: F811
    po, port = local_worker
    _family(clinic)
    client = clinic["sign_in"]("doc")
    cert = f"/vaccinations/{clinic['ids']['child']}/certificate"
    assert "data-qr-online" not in client.get(cert).get_data(as_text=True)
    client.post(_url(clinic), data={"action": "publish"})
    assert "data-qr-online" in client.get(cert).get_data(as_text=True)


def test_no_number_is_a_message_not_a_page(clinic, local_worker):  # noqa: F811
    _family(clinic, ())
    client = clinic["sign_in"]()
    page = client.post(_url(clinic), data={"action": "publish"}, follow_redirects=True).get_data(as_text=True)
    assert "data-parents-no-number" in page
    from app.models import ParentPage
    with clinic["app"].app_context():
        assert ParentPage.query.count() == 0
