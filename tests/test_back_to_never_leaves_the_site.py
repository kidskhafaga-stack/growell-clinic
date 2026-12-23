"""A «back to» address never sends anyone to another site.

Screens that send the person back where they came from read a ``next`` or
``back`` field from the request. The old check — starts with ``/`` and not
``//`` — let ``/\\evil.example/`` through, and a browser reads a backslash as
a slash: that is ``//evil.example/``, an open redirect (the same pattern
CodeQL flagged on PR #687). Every one of those screens now asks
``utils/safe_redirect.same_site_path``; each keeps its own fallback.
"""
from urllib.parse import urlsplit

import pytest

from app.utils.safe_redirect import same_site_path

OUTSIDE = ["/\\evil.example/", "//evil.example", "https://evil.example",
           "/%5Cevil.example"]
HOME = "/patients/1"


def _stays_here(reply, expect=None):
    """A redirect that a browser keeps on this site."""
    assert reply.status_code in (301, 302, 303), reply.status_code
    where = reply.headers["Location"]
    assert "evil.example" not in where, where
    # As a browser reads it: tabs and newlines dropped, «\» taken as «/».
    seen = where.replace("\t", "").replace("\n", "").replace("\r", "").replace("\\", "/")
    assert urlsplit(seen).netloc in ("", "localhost"), where
    if expect is not None:
        assert urlsplit(where).path == expect, where


# --- the helper itself -----------------------------------------------------

@pytest.mark.parametrize("raw", [
    "/", "/patients/1", "/patients/1?tab=visits#coverage", " /patients/1 ",
    "/finance/cashier?q=%D8%A3%D8%AD%D9%85%D8%AF", "/a:b",
])
def test_a_page_of_this_program_is_kept(raw):
    assert same_site_path(raw) == raw.strip()


@pytest.mark.parametrize("raw", OUTSIDE + [
    None, "", "   ", 7, "patients/1", "//", "///evil.example", "/\\/evil.example",
    "\\\\evil.example", "/\t/evil.example", "/\n/evil.example", "/x\x00",
    "/x\x7f", "javascript:alert(1)", "http:/evil.example", "https:evil.example",
    "/%2F/evil.example", "/%5C%5Cevil.example", "/%09/evil.example",
])
def test_anything_else_is_refused(raw):
    assert same_site_path(raw) is None


# --- each screen that reads one ---------------------------------------------

@pytest.mark.parametrize("bad", OUTSIDE)
def test_signing_in_does_not_leave_the_site(clinic, bad):
    reply = clinic["app"].test_client().post(
        "/login", query_string={"next": bad},
        data={"username": "boss", "password": "secret"})
    _stays_here(reply)


def test_signing_in_still_goes_back_to_the_page_asked_for(clinic):
    reply = clinic["app"].test_client().post(
        "/login", query_string={"next": HOME},
        data={"username": "boss", "password": "secret"})
    _stays_here(reply, HOME)


def _coverage(clinic):
    from app.models import PatientCoverage, PayerEntity

    with clinic["app"].app_context():
        db = clinic["db"]
        payer = PayerEntity(name="شركة النيل", entity_type="insurance")
        db.session.add(payer)
        db.session.flush()
        cov = PatientCoverage(patient_id=clinic["ids"]["child"], payer_id=payer.id,
                              membership_number="M-77", is_active=True)
        db.session.add(cov)
        db.session.commit()
        return cov.id


def test_the_patient_card_screens_do_not_leave_the_site(clinic):
    cov_id = _coverage(clinic)
    boss = clinic["sign_in"]("boss")
    url = f"/patients/coverage/{cov_id}/claim-details"
    for bad in OUTSIDE:
        _stays_here(boss.post(url, data={"next": bad, "policy_number": "P-1"}),
                    f"/patients/{clinic['ids']['child']}")
    _stays_here(boss.post(url, data={"next": HOME, "policy_number": "P-1"}), HOME)


def test_the_finance_screens_do_not_leave_the_site(clinic):
    """``finance._safe_next``, and the purchase-invoice terms, which used to
    follow its ``next`` with no check at all."""
    from datetime import date

    from app.models import StoreDocument

    with clinic["app"].app_context():
        doc = StoreDocument(doc_number="GRN-0001", kind="grn", doc_date=date(2026, 1, 1))
        clinic["db"].session.add(doc)
        clinic["db"].session.commit()
        doc_id = doc.id
    boss = clinic["sign_in"]("boss")
    url = f"/finance/documents/{doc_id}/terms"
    for bad in OUTSIDE:
        _stays_here(boss.post(url, data={"next": bad, "payment_terms": "cash"}),
                    "/finance/payables")
    _stays_here(boss.post(url, data={"next": HOME, "payment_terms": "cash"}), HOME)


def test_completing_the_basics_does_not_leave_the_site(clinic):
    child = clinic["ids"]["child"]
    boss = clinic["sign_in"]("boss")
    form = {"guardian_name": "أبو الطفل", "guardian_relation": "father",
            "phone": "01001234567"}
    for bad in OUTSIDE:
        _stays_here(boss.post(f"/patients/{child}/complete", data={**form, "next": bad}),
                    f"/patients/{child}")
        _stays_here(boss.get(f"/patients/{child}/complete", query_string={"next": bad}),
                    f"/patients/{child}")
    _stays_here(boss.post(f"/patients/{child}/complete", data={**form, "next": HOME}), HOME)
    _stays_here(boss.get(f"/patients/{child}/complete", query_string={"next": HOME}), HOME)


def test_calling_the_next_child_does_not_leave_the_site(clinic):
    doctor = clinic["ids"]["doctor"]
    doc = clinic["sign_in"]("doc")
    url = f"/appointments/queue/{doctor}/next"
    for bad in OUTSIDE:
        _stays_here(doc.post(url, data={"back": bad}), "/appointments/queue")
    _stays_here(doc.post(url, data={"back": HOME}), HOME)


def test_a_test_result_does_not_leave_the_site(clinic):
    from app.models import VisitInvestigation

    with clinic["app"].app_context():
        inv = VisitInvestigation(visit_id=clinic["ids"]["visit"],
                                 patient_id=clinic["ids"]["child"],
                                 kind="lab", name="CBC")
        clinic["db"].session.add(inv)
        clinic["db"].session.commit()
        inv_id = inv.id
    doc = clinic["sign_in"]("doc")
    url = f"/visits/investigations/{inv_id}/result"
    for bad in OUTSIDE:
        _stays_here(doc.post(url, data={"next": bad, "result_text": "normal"}),
                    f"/visits/{clinic['ids']['visit']}/record")
    _stays_here(doc.post(url, data={"next": HOME, "result_text": "normal"}), HOME)
