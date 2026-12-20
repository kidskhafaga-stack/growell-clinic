"""The family page outside the clinic — PARENTS_ONLINE_PLAN.md أ-٤ (§3-ج).

One link with every child of the family on it, opened with any of the
children's date of birth and the last four digits of a parent's number (a
teenager's own number does not open it); or, when the clinic chose it, with
a six-digit code that goes in the WhatsApp message. Which children are on it
follows the clinic's choice; the reception can take one off; and a parent's
number added, changed or removed seals the pages that are up again.
"""
from datetime import date

from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture


def _sibling(clinic, dob=date(2022, 6, 6), own_phone=None):
    from app.extensions import db
    from app.models import Patient
    with clinic["app"].app_context():
        child = db.session.get(Patient, clinic["ids"]["child"])
        sib = Patient(patient_number="P2", full_name="أخوه الكبير", gender="female",
                      date_of_birth=dob, is_active=True, family_id=child.family_id,
                      own_phone=own_phone)
        db.session.add(sib)
        db.session.commit()
        return sib.id, child.family_id


def _open(po, kind, page_id, link_key, secret):
    from app.utils import parents_crypto as pc
    status, meta = po._call("GET", f"/api/{kind}/{page_id}/meta", auth=False)
    assert status == 200
    check = pc.check_for(meta, page_id, link_key, secret)
    status, opened = po._call("POST", f"/api/{kind}/{page_id}/open", {"check": check}, auth=False)
    if status != 200:
        return None
    return pc.unseal({**meta, **opened, "wraps": [{"check": check, "w": opened["w"]}]},
                     page_id, link_key, secret)


def _set(clinic, **kv):
    from app.extensions import db
    from app.models import Setting
    with clinic["app"].app_context():
        for k, v in kv.items():
            Setting.set(k, v)
        db.session.commit()


def test_the_numbers_are_the_parents_only(clinic):
    _family(clinic, (("mother", "01012345678"), ("father", "01198765432")))
    _, fid = _sibling(clinic, own_phone="01255554444")
    from app.extensions import db
    from app.models import Family
    from app.utils import parents_pages as pp
    with clinic["app"].app_context():
        phones = pp.family_phones(db.session.get(Family, fid))
        assert phones == [("01012345678", "mother"), ("01198765432", "father")]


def test_without_the_setup_nothing_leaves(clinic, no_outside):  # noqa: F811
    _family(clinic)
    _, fid = _sibling(clinic)
    client = clinic["sign_in"]("doc")
    page = client.get(f"/vaccinations/family/{fid}/parents-page").get_data(as_text=True)
    assert 'data-family-page="not_configured"' in page
    client.post(f"/vaccinations/family/{fid}/parents-page", data={"action": "publish"})
    from app.models import ParentPage
    with clinic["app"].app_context():
        assert ParentPage.query.count() == 0


def test_the_doors(clinic, local_worker):  # noqa: F811
    _family(clinic)
    _sibling(clinic)
    client = clinic["sign_in"]("doc")
    cid = clinic["ids"]["child"]
    assert "data-family-page-door" in client.get(f"/vaccinations/{cid}").get_data(as_text=True)
    assert "data-family-page-door" in client.get(f"/vaccinations/{cid}/parents-page").get_data(as_text=True)


def test_by_default_only_children_whose_page_is_up(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic, (("mother", "01012345678"), ("father", "01198765432")))
    sid, fid = _sibling(clinic)
    client = clinic["sign_in"]("doc")
    url = f"/vaccinations/family/{fid}/parents-page"
    client.post(url, data={"action": "publish"})
    from app.models import ParentPage
    with clinic["app"].app_context():
        assert ParentPage.query.filter_by(kind="f").count() == 0      # no child's page is up yet
    cid = clinic["ids"]["child"]
    client.post(f"/vaccinations/{cid}/parents-page", data={"action": "publish"})
    page = client.get(url).get_data(as_text=True)
    assert f'data-family-kid="{sid}" data-why="no_page"' in page
    assert f'data-family-kid="{cid}" data-why="on"' in page
    client.post(url, data={"action": "publish"})
    with clinic["app"].app_context():
        row = ParentPage.query.filter_by(kind="f").one()
        assert row.family_id == fid
        page_id, key = row.page_id, row.link_key
    body = _open(po, "f", page_id, key, "2025-01-01|5678")
    assert [k["name"] for k in body["kids"]] == ["طفل"]
    page = client.get(url).get_data(as_text=True)
    assert "data-family-link" in page and "?s=wa#" in page


def test_for_days_every_child_opens_with_any_dob_and_any_parent(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic, (("mother", "01012345678"), ("father", "01198765432")))
    sid, fid = _sibling(clinic, own_phone="01255554444")
    from app.utils import parents_outside as pou
    _set(clinic, **{pou.FAMILY_KEY: "days", pou.FAMILY_DAYS_KEY: "10"})
    client = clinic["sign_in"]("doc")
    url = f"/vaccinations/family/{fid}/parents-page"
    client.post(url, data={"action": "publish"})
    from app.models import ParentPage
    with clinic["app"].app_context():
        row = ParentPage.query.filter_by(kind="f").one()
        page_id, key = row.page_id, row.link_key
        assert 9 <= (row.expires_at - row.uploaded_at).days <= 10
    for secret in ("2025-01-01|5678", "2022-06-06|5678", "2022-06-06|5432"):
        body = _open(po, "f", page_id, key, secret)
        assert [k["name"] for k in body["kids"]] == ["أخوه الكبير", "طفل"], secret
    # The teenager's own number opens nothing here.
    assert _open(po, "f", page_id, key, "2022-06-06|4444") is None
    status, meta = po._call("GET", f"/api/f/{page_id}/meta", auth=False)
    assert {(h["r"], h["d"]) for h in meta["hint"]} == {("mother", "010"), ("father", "011")}

    # The reception takes the elder one off.
    client.post(url, data={"action": "leave_out", "child_id": sid})
    body = _open(po, "f", page_id, key, "2025-01-01|5678")
    assert [k["name"] for k in body["kids"]] == ["طفل"]
    assert f'data-family-kid="{sid}" data-why="left_out"' in client.get(url).get_data(as_text=True)
    client.post(url, data={"action": "put_back", "child_id": sid})
    assert len(_open(po, "f", page_id, key, "2025-01-01|5678")["kids"]) == 2

    client.post(url, data={"action": "stop"})
    status, _ = po._call("GET", f"/api/f/{page_id}/meta", auth=False)
    assert status == 404


def test_with_a_code_the_message_carries_it_and_a_new_one_stops_the_old(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic)
    _, fid = _sibling(clinic)
    from app.utils import parents_outside as pou
    _set(clinic, **{pou.FAMILY_KEY: "days", pou.LOGIN_KEY: "code"})
    client = clinic["sign_in"]("doc")
    url = f"/vaccinations/family/{fid}/parents-page"
    client.post(url, data={"action": "publish"})
    from app.extensions import db
    from app.models import ParentPage
    with clinic["app"].app_context():
        row = ParentPage.query.filter_by(kind="f").one()
        page_id, key, code = row.page_id, row.link_key, row.code
    assert len(code) == 6 and code.isdigit()
    status, meta = po._call("GET", f"/api/f/{page_id}/meta", auth=False)
    assert meta["mode"] == "code" and meta["hint"] == []
    assert _open(po, "f", page_id, key, f"code:{code}")["kids"]
    page = client.get(url).get_data(as_text=True)
    assert f"الكود: {code}" in page and "data-family-new-code" in page

    # An update keeps the code; «كود جديد» changes it.
    client.post(url, data={"action": "publish"})
    with clinic["app"].app_context():
        assert ParentPage.query.filter_by(kind="f").one().code == code
    client.post(url, data={"action": "new_code"})
    with clinic["app"].app_context():
        new = db.session.get(ParentPage, ParentPage.query.filter_by(kind="f").one().id).code
    assert new != code
    assert _open(po, "f", page_id, key, f"code:{code}") is None
    assert _open(po, "f", page_id, key, f"code:{new}") is not None


def test_a_removed_number_stops_opening_the_pages(clinic, local_worker):  # noqa: F811
    po, _ = local_worker
    _family(clinic, (("mother", "01012345678"), ("father", "01198765432")))
    _, fid = _sibling(clinic)
    cid = clinic["ids"]["child"]
    client = clinic["sign_in"]("doc")
    client.post(f"/vaccinations/{cid}/parents-page", data={"action": "publish"})
    client.post(f"/vaccinations/family/{fid}/parents-page", data={"action": "publish"})
    from app.models import Parent, ParentPage
    with clinic["app"].app_context():
        p = ParentPage.query.filter_by(kind="p").one()
        f = ParentPage.query.filter_by(kind="f").one()
        pages = [("p", p.page_id, p.link_key), ("f", f.page_id, f.link_key)]
        father = Parent.query.filter_by(relation="father").one().id
    for kind, pid, key in pages:
        assert _open(po, kind, pid, key, "2025-01-01|5432") is not None
    client.post(f"/patients/parents/{father}/delete", data={"patient_id": cid})
    for kind, pid, key in pages:
        assert _open(po, kind, pid, key, "2025-01-01|5432") is None, kind
        assert _open(po, kind, pid, key, "2025-01-01|5678") is not None, kind


def test_the_settings_are_saved(clinic):
    client = clinic["sign_in"]("boss")
    from app.utils import parents_outside as po
    page = client.get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-login-choices" in page
    client.post("/settings/parents-online", data={"action": "save", "keep_days": "90",
                                                  po.LOGIN_KEY: "code", po.FAMILY_KEY: "days",
                                                  po.FAMILY_DAYS_KEY: "5000"})
    with clinic["app"].app_context():
        assert po.login_mode() == "code" and po.family_mode() == "days"
        assert po.family_days() == po.KEEP_MAX
    client.post("/settings/parents-online", data={"action": "save", "keep_days": "90",
                                                  po.LOGIN_KEY: "nonsense", po.FAMILY_KEY: "x"})
    with clinic["app"].app_context():
        assert po.login_mode() == "dob_phone" and po.family_mode() == "live"
