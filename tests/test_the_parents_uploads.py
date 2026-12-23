"""«📎 مطلوب للطفل» — PARENTS_ONLINE_PLAN.md أ-٨ (§3-هـ).

The owner: «الدكتور طلب أشعة أو تحاليل … لما يفتح صفحة الأهل وتختار الطفل
فيظهر إن هو مطلوبله … ارفع النتيجة أو التقرير، والتقرير يترفع … ويتبعت
للدكتور» — a second door onto the road WhatsApp files already take.

Held here:

* nothing is offered until the clinic turns it on;
* the page lists only the orders done outside, with the doctor and the day,
  and a button only on the open ones;
* the Worker takes a sealed file for an open order of that page only, with
  the page's own secret — it lists them without their content, and cannot
  read them;
* the program opens it with the child's key, checks the bytes are what they
  claim, and files it on the order itself: «arrived» for the doctor who
  asked, in «Results that came back», marked as from the parents' page;
* a file sealed for another child, or bytes that are not a picture or a
  PDF, are dropped; nothing writes a result;
* the page then says «uploaded», and «seen» once the doctor writes the answer.
"""
import base64
import os

from tests.test_parents_ask_the_clinic import _check, _child_page, _secret
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_family_page_outside import _open
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture

JPEG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF" + os.urandom(400)
PDF = b"%PDF-1.4\n" + os.urandom(200)


def _turn_on(clinic):
    from app.extensions import db
    from app.utils import parents_uploads as pu
    with clinic["app"].app_context():
        pu.save(True)
        db.session.commit()


def _order(clinic, name="أشعة صدر", kind="imaging", outside=True, place="مركز النور"):
    from app.extensions import db
    from app.models import VisitInvestigation
    with clinic["app"].app_context():
        o = VisitInvestigation(visit_id=clinic["ids"]["visit"], patient_id=clinic["ids"]["child"],
                               kind=kind, name=name, name_en="Chest X-ray" if kind == "imaging" else name,
                               done_outside=outside, outside_place=place if outside else None)
        db.session.add(o)
        db.session.commit()
        return o.id


def _seal(clinic, patient_id, order_id, data, token=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from app.utils import parents_uploads as pu
    with clinic["app"].app_context():
        token = token or pu.order_token(order_id)
        iv = os.urandom(12)
        ct = AESGCM(pu.upload_key(patient_id)).encrypt(iv, data, pu.aad(token))
        return token, base64.b64encode(iv).decode(), base64.b64encode(ct).decode()


def _up(po, kind, page_id, check, o, iv, ct, mt="image/jpeg", n=1, of=1, k=""):
    return po._call("POST", f"/api/{kind}/{page_id}/up",
                    {"check": check, "k": k, "o": o, "n": n, "of": of, "mt": mt, "iv": iv, "ct": ct}, auth=False)


# ---------------------------------------------------------------- off
def test_nothing_is_offered_until_the_clinic_turns_it_on(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    oid = _order(clinic)
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        assert "ups" not in pp.payload(db.session.get(Patient, clinic["ids"]["child"]))
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, _secret(clinic))
    o, iv, ct = _seal(clinic, clinic["ids"]["child"], oid, JPEG)
    status, data = _up(po, "p", page_id, check, o, iv, ct)
    assert status == 400 and data["error"] == "not offered"


def test_the_manager_turns_it_on(clinic):
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-uploads-settings" in page and "/visits/results" in page
    boss.post("/settings/parents-online", data={"action": "uploads", "ups_on": "1"})
    from app.models import ActivityLog
    from app.utils import parents_uploads as pu
    with clinic["app"].app_context():
        assert pu.on()
        assert ActivityLog.query.filter_by(action="parents_online.uploads").count() == 1
    boss.post("/settings/parents-online", data={"action": "uploads"})
    with clinic["app"].app_context():
        assert not pu.on()


# ------------------------------------------------------- the whole road
def test_sent_from_the_page_filed_on_the_order_and_seen(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _turn_on(clinic)
    oid = _order(clinic)
    _order(clinic, name="صورة دم", kind="lab", outside=False)           # done here: not on the page
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    opened = _open(po, "p", page_id, key, secret)
    rows = opened["ups"]["orders"]
    assert [(r["name"], r["state"], r["open"], r["place"]) for r in rows] == [("أشعة صدر", "open", True, "مركز النور")]
    assert rows[0]["by"] and rows[0]["on"]
    check = _check(po, "p", page_id, key, secret)
    child = clinic["ids"]["child"]

    o, iv, ct = _seal(clinic, child, oid, JPEG)
    assert _up(po, "p", page_id, check, o, iv, ct, n=1, of=2) == (200, {"ok": True})
    o, iv2, ct2 = _seal(clinic, child, oid, PDF)
    assert _up(po, "p", page_id, check, o, iv2, ct2, mt="application/pdf", n=2, of=2)[0] == 200
    assert _up(po, "p", page_id, "0" * 64, o, iv, ct)[0] == 401                # the wrong secret
    assert _up(po, "p", page_id, check, "f" * 16, iv, ct)[0] == 400            # not an order of this page
    assert _up(po, "p", page_id, check, o, iv, ct, mt="text/html")[0] == 400   # not a picture or a PDF
    # Listed without their content: the Worker holds sealed bytes only.
    status, data = po._call("GET", "/api/ups")
    assert status == 200 and len(data["ups"]) == 2
    assert all(set(u) == {"key", "kind", "id", "k", "o", "n", "of", "mt", "at"} for u in data["ups"])

    from app.models import PatientAttachment, VisitInvestigation
    from app.utils import parents_uploads as pu
    from app.utils.results_inbox import arrived_unread
    with clinic["app"].app_context():
        assert pu.pull() == {"new": 2, "dropped": 0}
        assert pu.pull() == {"new": 0, "dropped": 0}                          # taken off the Worker
        files = PatientAttachment.query.filter_by(investigation_id=oid).order_by(PatientAttachment.id).all()
        assert [(f.source, f.kind, f.visit_id) for f in files] == [("parents_page", "imaging", clinic["ids"]["visit"])] * 2
        assert files[0].filename.endswith(".jpg") and files[1].filename.endswith(".pdf")
        assert files[0].label == "أشعة صدر (1/2)" and files[0].arrived_from_family
        order = VisitInvestigation.query.get(oid)
        assert order.result_state == "arrived" and not order.has_result   # nothing wrote a result
        assert [r["order"].id for r in arrived_unread()] == [oid]
    # The doctor sees it in «Results that came back», from the parents' page.
    doc = clinic["sign_in"]("doc")
    assert "أشعة صدر" in doc.get("/visits/results").get_data(as_text=True)
    # And the page says it is uploaded.
    again = _open(po, "p", page_id, key, secret)["ups"]["orders"][0]
    assert again["state"] == "sent" and again["open"]

    # The doctor writes what it says: «seen», and no more uploads for it.
    from app.extensions import db
    from datetime import datetime
    with clinic["app"].app_context():
        order = db.session.get(VisitInvestigation, oid)
        order.result_text = "سليم"
        order.resulted_at = datetime.utcnow()
        db.session.commit()
        assert pu.refresh(datetime.utcnow().replace(year=2000)) == 1
    done = _open(po, "p", page_id, key, secret)["ups"]["orders"][0]
    assert done["state"] == "seen" and not done["open"]
    # The page was sealed again (a fresh salt, so a fresh check), and it
    # offers no order any more: the Worker refuses the file.
    check = _check(po, "p", page_id, key, secret)
    status, data = _up(po, "p", page_id, check, o, iv, ct)
    assert status == 400 and data["error"] == "not offered"


def test_a_file_sealed_for_another_child_or_not_what_it_says_is_dropped(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _turn_on(clinic)
    oid = _order(clinic)
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, _secret(clinic))
    child = clinic["ids"]["child"]
    o, iv, ct = _seal(clinic, child + 999, oid, JPEG)                          # another child's key
    assert _up(po, "p", page_id, check, o, iv, ct)[0] == 200
    o, iv, ct = _seal(clinic, child, oid, b"<html>not a picture</html>")      # labelled a JPEG
    assert _up(po, "p", page_id, check, o, iv, ct)[0] == 200
    from app.models import PatientAttachment
    from app.utils import parents_uploads as pu
    with clinic["app"].app_context():
        assert pu.pull() == {"new": 0, "dropped": 2}
        assert PatientAttachment.query.filter_by(investigation_id=oid).count() == 0
    assert po._call("GET", "/api/ups")[1]["ups"] == []                         # and gone from outside


def test_a_new_order_reaches_the_page_on_the_heartbeat(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _turn_on(clinic)
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    assert "ups" not in _open(po, "p", page_id, key, secret)
    from datetime import datetime, timedelta
    before = datetime.utcnow() - timedelta(seconds=5)
    _order(clinic, name="سونار بطن")
    from app.utils import parents_uploads as pu
    with clinic["app"].app_context():
        assert pu.refresh(before) == 1
    assert [r["name"] for r in _open(po, "p", page_id, key, secret)["ups"]["orders"]] == ["سونار بطن"]


def test_the_worker_knows_uploads_and_says_so_in_its_version():
    from app.utils import parents_outside as po
    from app.utils import parents_uploads as pu
    src = open(os.path.join(os.path.dirname(__file__), "..", "outside", "parents", "worker.js"),
               encoding="utf-8").read()
    assert int(po.WORKER_VERSION.split("-")[1]) >= 7 and f"export const VERSION = '{po.WORKER_VERSION}'" in src
    assert "/api/ups" in src and "cleanUpload" in src and "up_h:" in src
    # The same 3 MB on both sides, and the same three types.
    assert "3 * 1024 * 1024" in src and pu.MAX_BYTES == 3 * 1024 * 1024
    assert "UP_TYPES = ['image/jpeg', 'image/png', 'application/pdf']" in src
    assert set(pu.TYPES) == {"image/jpeg", "image/png", "application/pdf"}
