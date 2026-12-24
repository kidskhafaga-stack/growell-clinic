"""«🩸 تقرير جهاز السكر» — PARENTS_ONLINE_PLAN.md أ-١٦ (step ١).

The owner: «او يسحب قياسات السكر فى الفترات إلى عيبعتها».

Held here:

* nothing after an update; only the diabetes doctor asks for it, from the
  diabetes card, and only while the clinic takes files from families;
* the page of a child the card applies to offers a standing line; the
  report is sealed on the phone for that line and reaches the child's papers
  under its name — a line nobody asked for is dropped;
* the doctor's screen beside the visit: the assistant's reading is a
  proposal, marked, never saved by itself; the doctor confirms, the time in
  range goes into the visit's «القراءات داخل المدى», the report's own low
  events are not turned into a weekly number, and the page stops saying
  «مستنية الدكتور»;
* only the medical file opens it, and the panels part off hides it.
"""
import base64
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

from tests.test_an_alert_that_cries_wolf import specialty  # noqa: E402,F401
from tests.test_parents_ask_the_clinic import MOTHER, _check, _child_page  # noqa: E402
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: E402,F401
from tests.test_the_family_page_outside import _open  # noqa: E402
from tests.test_the_parents_page_outside import local_worker  # noqa: E402,F401

CARD = "/panels/parents-card/diabetes"
PDF = b"%PDF-1.4\n" + os.urandom(300)


@pytest.fixture()
def endo(specialty):  # noqa: F811
    from app.extensions import db
    from app.models import PatientProblem, User
    from app.utils import parents_cards as pc

    _family(specialty)
    with specialty["app"].app_context():
        doc = db.session.get(User, specialty["ids"]["doctor"])
        doc.specialty_panels = "endocrinology"
        db.session.add(PatientProblem(patient_id=specialty["ids"]["child"],
                                      title="السكر النوع الأول", status="active"))
        db.session.commit()
        pc.set_on("diabetes", True, doc)
        db.session.commit()
    return specialty


def _uploads(c, value=True):
    from app.utils import parents_uploads as pu
    with c["app"].app_context():
        pu.save(value)
        c["db"].session.commit()


def _ask(c, who="doc"):
    return c["sign_in"](who).post(CARD, data={"action": "reads", "reads": "cgm"})


def _secret(c):
    from app.models import Patient
    from app.utils import parents_crypto as pc
    with c["app"].app_context():
        dob = c["db"].session.get(Patient, c["ids"]["child"]).date_of_birth
    return pc.secret_for(dob.isoformat(), MOTHER)


def _row(c):
    from app.models import Patient
    from app.utils import parents_pages as pp
    with c["app"].app_context():
        body = pp.payload(c["db"].session.get(Patient, c["ids"]["child"]))
    return next((o for o in (body.get("ups") or {}).get("orders") or [] if o.get("kind") == "cgm"), None)


def _seal(c, data, token=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from app.utils import parents_uploads as pu
    from app.utils import sugar_report as sr
    child = c["ids"]["child"]
    with c["app"].app_context():
        token = token or sr.token(child)
        iv = os.urandom(12)
        ct = AESGCM(pu.upload_key(child)).encrypt(iv, data, pu.aad(token))
    return token, base64.b64encode(iv).decode(), base64.b64encode(ct).decode()


def _up(po, page_id, check, o, iv, ct):
    return po._call("POST", f"/api/p/{page_id}/up",
                    {"check": check, "k": "", "o": o, "n": 1, "of": 1, "mt": "application/pdf",
                     "iv": iv, "ct": ct}, auth=False)


def _pull(c):
    from app.utils import parents_uploads as pu
    with c["app"].app_context():
        return pu.pull()


def _paper(c, name="تقرير جهاز السكر"):
    from app.models import PatientAttachment
    with c["app"].app_context():
        a = PatientAttachment(patient_id=c["ids"]["child"], filename="x.pdf", original_name=name,
                              kind="report", label=name, source="parents_page")
        c["db"].session.add(a)
        c["db"].session.commit()
        return a.id


def _visit_url(c, aid=None):
    return f"/visits/{c['ids']['visit']}/sugar-report" + (f"?paper={aid}" if aid else "")


# ------------------------------------------------------------ who asks
def test_nothing_after_an_update_and_only_the_diabetes_doctor_asks(endo):
    from app.utils import parents_cards as pc
    _uploads(endo)
    assert _row(endo) is None
    page = endo["sign_in"]("boss").get(CARD).get_data(as_text=True)
    assert 'data-read-kind="cgm"' in page
    assert _ask(endo, "boss").status_code == 403                 # the administrator does not ask
    with endo["app"].app_context():
        assert pc.reads_config("diabetes") == []
    assert _ask(endo).status_code == 302
    with endo["app"].app_context():
        assert pc.reads_config("diabetes") == ["cgm"]
        assert pc.reads_config("cardiology") == []               # one card's switch, not the other's
    row = _row(endo)
    assert row["state"] == "open" and row["open"] and row["note"] and row["name"] == "تقرير جهاز السكر"


def test_not_offered_while_files_from_families_are_off_or_for_another_child(endo):
    _ask(endo)
    assert _row(endo) is None
    assert "data-uploads-off" in endo["sign_in"]("doc").get(CARD).get_data(as_text=True)
    _uploads(endo)
    from app.models import Patient
    from app.utils import sugar_report as sr
    with endo["app"].app_context():
        other = endo["db"].session.get(Patient, endo["ids"]["other_child"])
        assert not sr.asked(other)                               # no diabetes on the list


# ------------------------------------------------------------ the road
def test_sent_from_the_page_read_by_the_doctor_and_into_the_panel(endo, local_worker):  # noqa: F811
    po, _ = local_worker
    _uploads(endo)
    _ask(endo)
    page_id, key = _child_page(endo, po)
    secret = _secret(endo)
    opened = _open(po, "p", page_id, key, secret)
    rows = opened["ups"]["orders"]
    assert rows[0]["kind"] == "cgm" and rows[0]["open"]
    check = _check(po, "p", page_id, key, secret)
    o, iv, ct = _seal(endo, PDF)
    assert _up(po, page_id, check, o, iv, ct) == (200, {"ok": True})
    assert _pull(endo) == {"new": 1, "dropped": 0}
    from app.models import Measurement, PatientAttachment, SugarReport
    with endo["app"].app_context():
        paper = PatientAttachment.query.one()
        assert paper.original_name == "تقرير جهاز السكر" and paper.investigation_id is None
        aid = paper.id
    assert _open(po, "p", page_id, key, secret)["ups"]["orders"][0]["state"] == "sent"

    doc = endo["sign_in"]("doc")
    record = doc.get(f"/visits/{endo['ids']['visit']}/record").get_data(as_text=True)
    assert "data-to-sugar-report" in record
    screen = doc.get(_visit_url(endo)).get_data(as_text=True)
    assert "data-sugar-form" in screen and 'data-field="tir"' in screen
    res = doc.post(_visit_url(endo), data={"action": "confirm", "paper": aid, "period": "1–14 Dec",
                                          "tir": "62 %", "lows": "9", "avg": "168 mg/dL"})
    assert res.status_code == 302
    with endo["app"].app_context():
        m = Measurement.query.filter_by(visit_id=endo["ids"]["visit"], code="in_range_pct").one()
        assert m.value_num == 62 and m.panel == "endocrinology"
        assert Measurement.query.filter_by(code="hypo_episodes").count() == 0   # not turned into a weekly number
        row = SugarReport.query.one()
        assert row.values == {"period": "1–14 Dec", "avg": "168 mg/dL", "tir": "62 %", "lows": "9"}
        assert row.from_ai == []
    assert _open(po, "p", page_id, key, secret)["ups"]["orders"][0]["state"] == "open"
    # Read once.
    doc.post(_visit_url(endo), data={"action": "confirm", "paper": aid, "tir": "70"})
    with endo["app"].app_context():
        assert SugarReport.query.count() == 1


def test_a_line_nobody_asked_for_is_dropped(endo, local_worker):  # noqa: F811
    po, _ = local_worker
    _uploads(endo)
    _ask(endo)
    page_id, key = _child_page(endo, po)
    check = _check(po, "p", page_id, key, _secret(endo))
    o, iv, ct = _seal(endo, PDF)
    # The doctor stops asking before the file is pulled: it is not filed.
    endo["sign_in"]("doc").post(CARD, data={"action": "reads"})
    assert _up(po, page_id, check, o, iv, ct)[0] == 200
    assert _pull(endo) == {"new": 0, "dropped": 1}


# ------------------------------------------------------------ the assistant
def test_the_assistant_proposes_and_nothing_is_kept_until_the_doctor_confirms(endo, monkeypatch):
    _uploads(endo)
    _ask(endo)
    aid = _paper(endo)
    from app.utils import ai, lab_read
    from app.utils import sugar_report as sr
    monkeypatch.setattr(lab_read, "_patient_paper_part", lambda patient, att, cfg: {"type": "text", "text": "paper"})
    monkeypatch.setattr(ai, "get_config", lambda: {"enabled": True})
    monkeypatch.setattr(ai, "patient_context_enabled", lambda: True)
    monkeypatch.setattr(ai, "chat", lambda *a, **k: {"ok": True, "text": 'Here: {"tir": "58%", "gmi": "7.4 %", "weight": "30", "lows": "  12 "}'})
    doc = endo["sign_in"]("doc")
    page = doc.post(_visit_url(endo), data={"action": "read", "paper": aid}).get_data(as_text=True)
    assert page.count("data-ai-read") >= 3 and 'value="58%"' in page and 'value="30"' not in page and 'data-field="weight"' not in page
    from app.models import Measurement, SugarReport
    with endo["app"].app_context():
        assert SugarReport.query.count() == 0 and Measurement.query.filter_by(code="in_range_pct").count() == 0
    doc.post(_visit_url(endo), data={"action": "confirm", "paper": aid, "tir": "58%", "gmi": "7.4 %",
                                     "lows": "12", "from_ai": "tir,gmi,lows"})
    with endo["app"].app_context():
        row = SugarReport.query.one()
        assert sorted(row.from_ai) == ["gmi", "lows", "tir"]
    assert sr.parse_reply("no json here") == {}
    assert sr.percent("62 %") == 62 and sr.percent("120%") is None and sr.percent("62 mg") is None


def test_a_time_in_range_that_is_not_a_percentage_is_refused(endo):
    _uploads(endo)
    _ask(endo)
    aid = _paper(endo)
    endo["sign_in"]("doc").post(_visit_url(endo), data={"action": "confirm", "paper": aid, "tir": "high"})
    from app.models import SugarReport
    with endo["app"].app_context():
        assert SugarReport.query.count() == 0


# ------------------------------------------------------------ who, and where
def test_only_the_medical_file_opens_it_and_the_panels_part_off_hides_it(endo):
    _paper(endo)
    assert endo["sign_in"]("desk").get(_visit_url(endo)).status_code in (302, 403)
    assert endo["sign_in"]("doc").get(_visit_url(endo)).status_code == 200
    from app.models import Setting
    with endo["app"].app_context():
        Setting.set("mod_enabled:panels", "0")
        endo["db"].session.commit()
    assert endo["sign_in"]("doc").get(_visit_url(endo)).status_code == 404
