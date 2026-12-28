"""«مين اللي بعت، ومنين»: the notice says the channel and who it is, the way
the clinic knows them («الأم · سارة»), and the child's file shows what is
linked to each parent."""
from datetime import date, datetime

import pytest


@pytest.fixture()
def family(clinic):
    from app.models import Contact, ContactIdentity, Family, MessageLog, Parent, Patient

    with clinic["app"].app_context():
        db = clinic["db"]
        fam = Family(family_name="عائلة سالم")
        db.session.add(fam)
        db.session.flush()
        mother = Parent(family_id=fam.id, relation="mother", full_name="منى عبد الله",
                        phone="01001234567")
        father = Parent(family_id=fam.id, relation="father", full_name="سالم حسن")
        db.session.add_all([mother, father])
        sara = Patient(patient_number="P-100", full_name="سارة سالم", gender="female",
                       date_of_birth=date(2021, 5, 3), family_id=fam.id, is_active=True)
        db.session.add(sara)
        db.session.flush()
        # Somebody on Messenger, not linked yet.
        stranger = Contact(name="Khaled Salem")
        db.session.add(stranger)
        db.session.flush()
        db.session.add(ContactIdentity(contact_id=stranger.id, kind="messenger_psid",
                                       value="psid-77", shown="psid-77"))
        db.session.add(MessageLog(to_phone="", body="ازيكم", provider="messenger",
                                  channel="messenger", contact_id=stranger.id,
                                  direction="in", status="received",
                                  created_at=datetime.utcnow()))
        db.session.commit()
        out = {"sara": sara.id, "mother": mother.id, "father": father.id,
               "contact": stranger.id}
    return out


def _msg(clinic, **kw):
    from app.models import MessageLog

    db = clinic["db"]
    row = MessageLog(body="hi", direction="in", status="received",
                     created_at=datetime.utcnow(), **kw)
    db.session.add(row)
    db.session.commit()
    return row


def test_whatsapp_from_the_mothers_number_says_so(clinic, family):
    from app.utils.who_wrote import describe

    with clinic["app"].test_request_context():
        row = _msg(clinic, to_phone="+201001234567", provider="cloud_api",
                   patient_id=family["sara"])
        said = describe(row)
    assert said["ch"] == "واتساب"
    assert said["who"] == "الأم · سارة سالم"


def test_an_unknown_number_shows_three_digits_only(clinic, family):
    from app.utils.who_wrote import describe

    with clinic["app"].test_request_context():
        said = describe(_msg(clinic, to_phone="+201229998888", provider="cloud_api"))
    assert said["who"] == "201" + "•" * 9


def test_linking_an_account_says_whose_it_is(clinic, family):
    from app.models import Contact, MessageLog
    from app.utils.who_wrote import describe

    desk = clinic["sign_in"]("boss")
    r = desk.post(f"/messages/inbox/c{family['contact']}/link",
                  data={"patient_id": family["sara"], "relation": "mother"})
    assert r.status_code == 302
    with clinic["app"].test_request_context():
        c = clinic["db"].session.get(Contact, family["contact"])
        assert c.patient_id == family["sara"] and c.relation == "mother"
        assert c.parent_id == family["mother"]           # the mother on the file
        row = MessageLog.query.filter_by(contact_id=c.id).first()
        said = describe(row)
    assert said["ch"] == "فيسبوك / ماسنجر" and said["who"] == "الأم · سارة سالم"


def test_the_uncle_is_said_from_the_conversation(clinic, family):
    from app.models import Contact

    desk = clinic["sign_in"]("boss")
    desk.post(f"/messages/inbox/c{family['contact']}/link", data={"patient_id": family["sara"]})
    page = desk.get(f"/messages/inbox/p{family['sara']}").get_data(as_text=True)
    assert "data-who" in page and f'data-who-row="{family["contact"]}"' in page
    r = desk.post(f"/messages/inbox/p{family['sara']}/who",
                  data={"contact_id": family["contact"], "relation": "uncle_p"})
    assert r.status_code == 302
    with clinic["app"].app_context():
        c = clinic["db"].session.get(Contact, family["contact"])
        assert c.relation == "uncle_p" and c.parent_id is None
    # The file lists it among the family's other accounts, with who it is.
    file_ = desk.get(f"/patients/{family['sara']}").get_data(as_text=True)
    assert "data-linked-others" in file_ and "العم" in file_ and "Khaled Salem" in file_


def test_the_file_lists_the_mothers_accounts_beside_her(clinic, family):
    desk = clinic["sign_in"]("boss")
    desk.post(f"/messages/inbox/c{family['contact']}/link",
              data={"patient_id": family["sara"], "relation": "mother"})
    file_ = desk.get(f"/patients/{family['sara']}").get_data(as_text=True)
    start = file_.index(f'data-linked-accounts="{family["mother"]}"')
    chunk = file_[start:start + 1500]
    assert "bi-whatsapp" in chunk and "bi-messenger" in chunk and "Khaled Salem" in chunk


def test_a_relation_nobody_knows_is_not_kept(clinic, family):
    from app.models import Contact

    desk = clinic["sign_in"]("boss")
    desk.post(f"/messages/inbox/c{family['contact']}/link", data={"patient_id": family["sara"]})
    desk.post(f"/messages/inbox/p{family['sara']}/who",
              data={"contact_id": family["contact"], "relation": "<script>"})
    with clinic["app"].app_context():
        assert clinic["db"].session.get(Contact, family["contact"]).relation is None


def test_the_beat_says_the_channel_and_who(clinic, family):
    boss = clinic["sign_in"]("boss")
    last = boss.get("/beat").get_json()["last"]
    assert last["ch"] == "فيسبوك / ماسنجر" and last["who"] == "Khaled Salem"
    assert last["icon"] == "bi-messenger"
    page = boss.get("/dashboard", follow_redirects=True).get_data(as_text=True)
    assert "data-new-message-who" in page


def test_someone_without_the_inbox_hears_nothing_of_who(clinic, family):
    doc = clinic["sign_in"]("doc")
    assert doc.get("/beat").get_json()["last"] is None


def test_the_guide_tells_of_it():
    from app.utils import handbook

    assert "مين صاحب الحساب ده" in repr(handbook.__dict__)
