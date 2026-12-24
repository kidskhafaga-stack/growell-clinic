"""«💬 اسأل الدكتور» — PARENTS_ONLINE_PLAN.md أ-١٣ (§3-ح-٤).

The owner's road: «طلب له رد، على نفس طريق الطلبات (أ-٥)، مش شات مفتوح.
كده مفيش سؤال يضيع، ومحدش بيستنى رد في ساعتها. والرد بيظهر في صفحة الطفل.»

Held here:

* off after an update; the administrator turns it on; it needs the visits part;
* the question is sealed on the phone: the Worker stores bytes it cannot
  read, refuses a child whose box is not open, and a question sealed for
  another child is dropped when the program opens it;
* one open question a child: the box hides once one waits, and a second one
  is not kept;
* each question ends in an answer, «محتاج يجي العيادة» or closed with a reason
  that never reaches the page — and the page says which, under the doctor's
  name;
* only someone with the medical file answers; the bell and the patients list
  lead there.
"""
import base64
import os

from tests.test_parents_ask_the_clinic import MOTHER, _check, _child_page, _secret
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_family_page_outside import _open, _set, _sibling
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture

URL = "/patients/parents-questions"


def _turn_on(clinic, value=True):
    from app.extensions import db
    from app.utils import parents_questions as pq
    with clinic["app"].app_context():
        pq.save(value)
        db.session.commit()


def _seal(clinic, patient_id, text, kid_of=None):
    """What the page does on the phone: AES-GCM under the child's key, bound
    to the child's token (``kid_of`` seals it as if for another child)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from app.utils import parents_questions as pq
    from app.utils import parents_requests as pr
    with clinic["app"].app_context():
        token = pr.kid_token(patient_id)
        iv = os.urandom(12)
        ct = AESGCM(pq.ask_key(patient_id)).encrypt(iv, text.encode(), pq.aad(pr.kid_token(kid_of or patient_id)))
        return token, base64.b64encode(iv).decode(), base64.b64encode(ct).decode()


def _send(po, kind, page_id, check, k, iv, ct):
    return po._call("POST", f"/api/{kind}/{page_id}/ask", {"check": check, "k": k, "iv": iv, "ct": ct}, auth=False)


def _questions(clinic):
    from app.models import ParentQuestion
    with clinic["app"].app_context():
        return [(q.patient_id, q.status, q.question) for q in ParentQuestion.query.order_by(ParentQuestion.id)]


def _pull(clinic, po):
    from app.utils import parents_questions as pq
    with clinic["app"].app_context():
        return pq.pull()


# ---------------------------------------------------------------- off
def test_nothing_until_the_clinic_turns_it_on(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    from app.extensions import db
    from app.models import Patient
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        assert "qa" not in pp.payload(db.session.get(Patient, clinic["ids"]["child"]))
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, _secret(clinic))
    k, iv, ct = _seal(clinic, clinic["ids"]["child"], "سؤال")
    status, data = _send(po, "p", page_id, check, k, iv, ct)
    assert status == 400 and data["error"] == "not offered"


def test_the_manager_turns_it_on_and_off(clinic):
    from app.models import ActivityLog
    from app.utils import parents_questions as pq
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-questions-settings" in page and URL in page
    boss.post("/settings/parents-online", data={"action": "questions", "qa_on": "1"})
    with clinic["app"].app_context():
        assert pq.on() and ActivityLog.query.filter_by(action="parents_online.questions").count() == 1
    boss.post("/settings/parents-online", data={"action": "questions"})
    with clinic["app"].app_context():
        assert not pq.on()


# ------------------------------------------------------- the whole road
def test_asked_sealed_pulled_answered_and_shown_on_the_page(clinic, local_worker):  # noqa: F811
    po, port = local_worker
    _family(clinic)
    _turn_on(clinic)
    child = clinic["ids"]["child"]
    page_id, key = _child_page(clinic, po)
    secret = _secret(clinic)
    opened = _open(po, "p", page_id, key, secret)
    qa = opened["qa"]
    assert qa["open"] is True and qa["list"] == [] and len(base64.b64decode(qa["key"])) == 32
    check = _check(po, "p", page_id, key, secret)

    k, iv, ct = _seal(clinic, child, "ابني عنده سخونية ٣٨ من امبارح، أديله خافض؟")
    assert _send(po, "p", page_id, check, k, iv, ct) == (200, {"ok": True})
    # The Worker keeps bytes it cannot read — no word of the question in it.
    import urllib.request, json  # noqa: E401
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/asks", headers={"Authorization": "Bearer " + "t" * 32})
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310 — the local test Worker
        stored = json.loads(r.read())["asks"]
    assert len(stored) == 1 and "سخونية" not in json.dumps(stored, ensure_ascii=False)
    # A second one while the first waits is the same question: not stored twice.
    assert _send(po, "p", page_id, check, k, iv, ct) == (200, {"ok": True, "dup": True})
    # A child this page does not open the box for is refused.
    k2, iv2, ct2 = _seal(clinic, child, "سؤال تاني")
    assert _send(po, "p", page_id, check, "f" * 16, iv2, ct2)[0] == 400

    assert _pull(clinic, po) == {"new": 1, "dropped": 0}
    assert _questions(clinic) == [(child, "new", "ابني عنده سخونية ٣٨ من امبارح، أديله خافض؟")]

    # The page was sealed again: «مستني رد», and the box is gone.
    check = _check(po, "p", page_id, key, secret)
    qa = _open(po, "p", page_id, key, secret)["qa"]
    assert qa["open"] is False and qa["list"][0]["state"] == "new"
    status, data = _send(po, "p", page_id, check, k, iv, ct)
    assert status == 400 and data["error"] in ("not offered", "bad question")

    # The doctor answers from «أسئلة الأهل».
    doc = clinic["sign_in"]("doc")
    page = doc.get(URL).get_data(as_text=True)
    assert "ابني عنده سخونية" in page and "data-answer-form" in page
    from app.models import ParentQuestion
    with clinic["app"].app_context():
        qid = ParentQuestion.query.one().id
    res = doc.post(URL, data={"action": "answer", "q_id": qid, "answer": "  أيوه، باراسيتامول بالوزن، ولو كملت يومين تعالى.  "})
    assert res.status_code == 302
    page = doc.get(res.headers["Location"]).get_data(as_text=True)
    assert "data-tell" in page and "wa.me" in page
    assert "باراسيتامول" not in page.split("data-tell")[1].split("</a>")[0]     # the WhatsApp text never carries the answer

    qa = _open(po, "p", page_id, key, secret)["qa"]
    row = qa["list"][0]
    assert row["state"] == "answered" and row["a"] == "أيوه، باراسيتامول بالوزن، ولو كملت يومين تعالى."
    assert row["by"] and row["on"]
    assert qa["open"] is True                                                 # the next question may come
    # Answered once: a second answer is refused.
    assert doc.post(URL, data={"action": "answer", "q_id": qid, "answer": "تاني"}).status_code == 302
    with clinic["app"].app_context():
        assert ParentQuestion.query.one().answer.startswith("أيوه")


def test_sealed_for_another_child_or_tampered_is_dropped(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    sid, _ = _sibling(clinic)
    _turn_on(clinic)
    child = clinic["ids"]["child"]
    page_id, key = _child_page(clinic, po)
    check = _check(po, "p", page_id, key, _secret(clinic))
    k, iv, ct = _seal(clinic, child, "سؤال", kid_of=sid)           # bound to the brother
    assert _send(po, "p", page_id, check, k, iv, ct)[0] == 200
    assert _pull(clinic, po) == {"new": 0, "dropped": 1}
    k, iv, ct = _seal(clinic, child, "سؤال")
    raw = bytearray(base64.b64decode(ct)); raw[0] ^= 1
    assert _send(po, "p", page_id, check, k, iv, base64.b64encode(bytes(raw)).decode())[0] == 200
    assert _pull(clinic, po) == {"new": 0, "dropped": 1}
    assert _questions(clinic) == []


def test_the_family_page_asks_for_each_child_by_its_token(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic, (("mother", MOTHER),))
    sid, fid = _sibling(clinic)
    _set(clinic, parents_family_mode="days")
    _turn_on(clinic)
    clinic["sign_in"]("doc").post(f"/vaccinations/family/{fid}/parents-page", data={"action": "publish"})
    from app.models import ParentPage
    from app.utils import parents_crypto as pc
    with clinic["app"].app_context():
        page = ParentPage.query.filter_by(kind="f", stopped_at=None).one()
        page_id, key = page.page_id, page.link_key
    secret = pc.secret_for("2022-06-06", MOTHER)
    opened = _open(po, "f", page_id, key, secret)
    assert all(kid["qa"]["open"] for kid in opened["kids"])
    check = _check(po, "f", page_id, key, secret)
    k, iv, ct = _seal(clinic, sid, "أخوه عنده كحة")
    assert _send(po, "f", page_id, check, k, iv, ct)[0] == 200
    assert _pull(clinic, po)["new"] == 1
    assert _questions(clinic) == [(sid, "new", "أخوه عنده كحة")]


# ------------------------------------------------------- the other endings
def _waiting(clinic, text="سؤال"):
    from app.models import ParentQuestion
    with clinic["app"].app_context():
        q = ParentQuestion(patient_id=clinic["ids"]["child"], question=text)
        clinic["db"].session.add(q)
        clinic["db"].session.commit()
        return q.id


def test_needs_to_come_in_and_closed_with_a_reason_kept_inside(clinic):
    _family(clinic)
    _turn_on(clinic)
    from app.models import ActivityLog, Patient
    from app.utils import parents_questions as pq
    doc = clinic["sign_in"]("doc")
    a = _waiting(clinic, "الرشح ده عادي؟")
    doc.post(URL, data={"action": "see", "q_id": a, "answer": "محتاج أسمع الصدر."})
    b = _waiting(clinic, "ممكن رقم الدكتور الخاص؟")
    assert doc.post(URL, data={"action": "close", "q_id": b, "reason": ""}).status_code == 302
    assert _questions(clinic)[1][1] == "new"                                  # no reason, not closed
    doc.post(URL, data={"action": "close", "q_id": b, "reason": "مش سؤال طبي"})
    with clinic["app"].app_context():
        rows = pq.for_page(clinic["db"].session.get(Patient, clinic["ids"]["child"]))["list"]
        assert {r["state"] for r in rows} == {"see", "closed"}
        see = next(r for r in rows if r["state"] == "see")
        closed = next(r for r in rows if r["state"] == "closed")
        assert see["a"] == "محتاج أسمع الصدر." and see["by"]
        assert "مش سؤال طبي" not in str(closed) and "a" not in closed       # the reason stays inside
        assert ActivityLog.query.filter_by(action="parents_question_closed").count() == 1
        assert ActivityLog.query.filter_by(action="parents_question_see").count() == 1


def test_off_again_still_answers_what_was_sent(clinic):
    _family(clinic)
    _turn_on(clinic)
    a = _waiting(clinic)
    _turn_on(clinic, False)
    from app.models import Patient
    from app.utils import parents_questions as pq
    with clinic["app"].app_context():
        qa = pq.for_page(clinic["db"].session.get(Patient, clinic["ids"]["child"]))
        assert qa["open"] is False and qa["list"][0]["state"] == "new"
    page = clinic["sign_in"]("doc").get(URL).get_data(as_text=True)
    assert "data-qa-off" in page and f'data-question="{a}"' in page


# ------------------------------------------------------- who, and the doors
def test_only_the_medical_file_answers_and_the_doors_lead_there(clinic):
    _family(clinic)
    _turn_on(clinic)
    a = _waiting(clinic)
    assert clinic["sign_in"]("desk").get(URL).status_code in (302, 403)
    assert clinic["sign_in"]("desk").post(URL, data={"action": "answer", "q_id": a, "answer": "x"}).status_code in (302, 403)
    assert _questions(clinic)[0][1] == "new"
    doc = clinic["sign_in"]("doc")
    listing = doc.get("/patients/").get_data(as_text=True)
    assert "data-parents-questions-door" in listing
    from app.utils import notifications
    with clinic["app"].app_context():
        notifications.invalidate()
        from app.models import User
        user = clinic["db"].session.get(User, clinic["ids"]["doctor"])
        keys = [n["key"] for n in notifications.get_notifications(user)]
    assert "parents_questions" in keys


def test_the_visits_part_off_hides_it(clinic):
    from app.models import Setting
    _turn_on(clinic)
    with clinic["app"].app_context():
        Setting.set("facility_configured", "1")
        Setting.set("mod_enabled:visits", "0")
        clinic["db"].session.commit()
    assert clinic["sign_in"]("doc").get(URL).status_code == 404
