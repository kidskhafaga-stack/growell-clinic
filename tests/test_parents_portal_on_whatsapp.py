"""«بوابة الأهل» على الواتساب — PARENTS_ONLINE_PLAN.md أ-١٨.

A parent writes «بوابة الأهل» to the clinic's WhatsApp (the website's button
opens WhatsApp on exactly that). With «تلقائي» and a parent's number on one
family's file, the family page goes back to that same number at once; with
«بموافقة», or a number not on file, the ask waits for reception. The link
never goes to a number that is not on the file, and a number is shown by its
first three digits only — the last four open the page.
"""
import pytest

from tests.test_the_childs_page_outside import _family
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture

MOTHER = "01012345678"


@pytest.fixture
def sent(monkeypatch):
    """What the program sends, without WhatsApp; automatic sending on."""
    from app.utils import parents_link_ask as pla
    out = []
    monkeypatch.setattr(pla, "_send", lambda body, phone, patient_id=None, user_id=None:
                        out.append((phone, body)) or None)
    monkeypatch.setattr(pla, "_can_answer", lambda: True)
    return out


def _mode(clinic, m):
    from app.extensions import db
    from app.utils import parents_link_ask as pla
    with clinic["app"].app_context():
        pla.save(m)
        db.session.commit()


def _write(clinic, phone, text="بوابة الأهل", msg="m1"):
    from app.extensions import db
    from app.utils import inbound
    with clinic["app"].app_context():
        out = inbound.handle_inbound({"from_phone": phone, "text": text, "msg_id": msg}, "cloud_api")
        db.session.commit()
        return out


def _asks(clinic):
    from app.models import ParentLinkAsk
    with clinic["app"].app_context():
        return [(a.status, a.why, a.auto, a.family_id is not None) for a in ParentLinkAsk.query.order_by(ParentLinkAsk.id)]


# ------------------------------------------------------------ the words
def test_the_words_are_understood_however_they_are_written():
    from app.utils import parents_link_ask as pla
    for text in ("بوابة الأهل", "بوابه الاهل", " بوابة الأهل 🙏 ", "بوابةُ الأهلِ!", "Parents portal", "PORTAL"):
        assert pla.is_ask(text), text
    for text in ("", "عايز ميعاد", "هي بوابة الأهل بتفتح إزاي؟", "بوابة"):
        assert not pla.is_ask(text), text


def test_a_number_is_shown_by_its_first_three_digits_only():
    from app.utils import parents_link_ask as pla
    for phone in ("01012345678", "201012345678", "+20 101 234 5678"):
        shown = pla.mask(phone)
        assert shown.strip("\u2066\u2069").startswith("010")
        assert "5678" not in shown and "678" not in shown and "8" not in shown[4:]


# ------------------------------------------------------------ off
def test_off_after_an_update_the_message_is_just_a_message(clinic, local_worker, sent):  # noqa: F811
    _family(clinic)
    out = _write(clinic, MOTHER)
    assert out["link_ask"] is False and sent == [] and _asks(clinic) == []


# ------------------------------------------------------------ automatic
def test_automatic_a_parents_number_gets_the_family_page_back(clinic, local_worker, sent):  # noqa: F811
    _family(clinic)
    _mode(clinic, "auto")
    out = _write(clinic, "201012345678")
    assert out["link_ask"] is True and out["away"] is False
    assert _asks(clinic) == [("sent", None, True, True)]
    [(phone, body)] = sent
    assert phone.endswith("1012345678")
    assert "/f/" in body and "#" in body                       # the family page's link
    assert "010" in body and "5678" not in body                # masked: never the last four
    assert "Safari" in body and "Chrome" in body               # how to keep it like an app
    from app.models import ParentPage
    with clinic["app"].app_context():
        assert ParentPage.query.filter_by(kind="f", stopped_at=None).count() == 1
        assert ParentPage.query.filter_by(kind="p", stopped_at=None).count() == 1   # the child's page went up for it


def test_the_same_ask_twice_is_answered_once(clinic, local_worker, sent):  # noqa: F811
    _family(clinic)
    _mode(clinic, "auto")
    _write(clinic, MOTHER, msg="a")
    _write(clinic, MOTHER, text="بوابه الاهل", msg="b")
    assert len(sent) == 1 and len(_asks(clinic)) == 1


def test_a_number_not_on_file_is_never_sent_a_link(clinic, local_worker, sent):  # noqa: F811
    _family(clinic)
    _mode(clinic, "auto")
    _write(clinic, "01199999999")
    assert _asks(clinic) == [("new", "not_on_file", False, False)]
    [(phone, body)] = sent
    assert "/f/" not in body and "http" not in body
    assert "مش مسجّل" in body and "تاريخ ميلاده" in body


def test_in_manual_whatsapp_nothing_is_answered_and_reception_is_told(clinic, local_worker, monkeypatch):  # noqa: F811
    from app.utils import parents_link_ask as pla
    out = []
    monkeypatch.setattr(pla, "_send", lambda *a, **k: out.append(a))
    _family(clinic)
    _mode(clinic, "auto")
    _write(clinic, MOTHER)                       # the test clinic's WhatsApp is manual
    assert out == [] and _asks(clinic) == [("new", "manual", False, True)]


# ------------------------------------------------------------ reception
def test_approve_waits_for_reception_who_sends_it(clinic, local_worker, sent):  # noqa: F811
    _family(clinic)
    _mode(clinic, "approve")
    _write(clinic, MOTHER)
    assert _asks(clinic) == [("new", "approve", False, True)]
    assert "وصل طلبكم" in sent[0][1] and "/f/" not in sent[0][1]
    desk = clinic["sign_in"]("doc")
    page = desk.get("/patients/parents-requests").get_data(as_text=True)
    assert "data-link-asks" in page and "data-link-ask=" in page
    bell = desk.get("/dashboard").get_data(as_text=True)
    assert "طلب رابط من الواتساب" in bell
    from app.models import ParentLinkAsk
    with clinic["app"].app_context():
        ask_id = ParentLinkAsk.query.one().id
    desk.post("/patients/parents-requests", data={"action": "link_send", "ask_id": ask_id})
    assert _asks(clinic) == [("sent", "approve", False, True)]
    assert "/f/" in sent[-1][1]


def test_reception_looks_again_after_putting_the_number_on_the_file(clinic, local_worker, sent):  # noqa: F811
    _family(clinic)
    _mode(clinic, "approve")
    _write(clinic, "01199999999")
    from app.extensions import db
    from app.models import Parent, ParentLinkAsk
    with clinic["app"].app_context():
        ask_id = ParentLinkAsk.query.one().id
    desk = clinic["sign_in"]("doc")
    desk.post("/patients/parents-requests", data={"action": "link_send", "ask_id": ask_id})
    assert _asks(clinic)[0][0] == "new"          # no family: nothing sent
    with clinic["app"].app_context():
        Parent.query.first().phone_alt = "01199999999"
        db.session.commit()
    desk.post("/patients/parents-requests", data={"action": "link_rematch", "ask_id": ask_id})
    assert _asks(clinic)[0][3] is True
    desk.post("/patients/parents-requests", data={"action": "link_close", "ask_id": ask_id})
    assert _asks(clinic)[0][0] == "closed"


# ------------------------------------------------------------ settings
def test_the_manager_chooses_the_mode_and_sees_the_websites_link(clinic):
    from app.extensions import db
    from app.models import Setting
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        Setting.set(po.WHATSAPP_KEY, "01001234567")
        db.session.commit()
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-link-ask-settings" in page and 'data-link-mode="auto"' in page
    assert "https://wa.me/201001234567?text=" in page
    boss.post("/settings/parents-online", data={"action": "link_ask", "link_mode": "approve"})
    from app.utils import parents_link_ask as pla
    with clinic["app"].app_context():
        assert pla.mode() == "approve"
    boss.post("/settings/parents-online", data={"action": "link_ask", "link_mode": "anything"})
    with clinic["app"].app_context():
        assert pla.mode() == "off"


def test_a_polite_sentence_asks_too_but_a_complaint_does_not():
    """«ماتبقاش مكتوبة كلمة بوابة الأهل بس» (the owner, 28 Dec): the website
    writes a whole polite sentence, and the program still knows it is the ask."""
    from app.utils.parents_link_ask import SITE_MESSAGE, is_ask

    assert is_ask(SITE_MESSAGE["ar"]) and is_ask(SITE_MESSAGE["en"])
    assert is_ask("من فضلكم ابعتولي رابط بوابة الأهل") and is_ask("عايز لينك صفحة الأهل")
    assert not is_ask("بوابة الاهل مش بتفتح معايا"), "names it, asks nothing: for a person"
    assert not is_ask("ممكن ميعاد بكرة؟")
    assert not is_ask("ابعتولي رابط بوابة الأهل " + "و" * 300), "a long message is for a person"
