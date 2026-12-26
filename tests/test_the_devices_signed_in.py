"""SECURITY_PLAN.md أ-٥ «المراقبة», the devices part: every sign-in is a
device with a token inside the login (so «remember me» ends with it), the
server's idle lock, «اطرده», one device for an ordinary account, and a new
password / role / switched-off account signing the person out everywhere."""
from datetime import datetime, timedelta

URL = "/users/sessions"


def _live(clinic, username):
    from app.models import User, UserSession

    with clinic["app"].app_context():
        uid = User.query.filter_by(username=username).one().id
        return UserSession.query.filter_by(user_id=uid, ended_at=None).count()


def _in(client):
    """Signed in, as a page the person opens (a navigation)."""
    r = client.get("/dashboard", headers={"Sec-Fetch-Mode": "navigate"})
    return r.status_code == 200


def test_the_screen_has_its_door_and_shows_each_device(clinic):
    boss = clinic["sign_in"]("boss")
    assert 'data-to-sessions' in boss.get("/users/").get_data(as_text=True)
    clinic["sign_in"]("desk")
    html = boss.get(URL).get_data(as_text=True)
    assert "الأجهزة الداخلة دلوقتي" in html and "data-sessions-mine" in html
    assert html.count("data-sessions-row=") == 2
    assert clinic["sign_in"]("desk").get(URL).status_code in (302, 403)   # not the desk's


def test_kicked_ends_the_device_and_the_remember_me_cookie(clinic):
    from app.models import User, UserSession

    desk = clinic["app"].test_client()
    desk.post("/login", data={"username": "desk", "password": "secret", "remember_me": "on"})
    assert _in(desk)
    cookie = desk.get_cookie("remember_token")
    assert cookie is not None and ":" in cookie.value                     # the token rides inside it
    boss = clinic["sign_in"]("boss")
    with clinic["app"].app_context():
        uid = User.query.filter_by(username="desk").one().id
        rid = UserSession.query.filter_by(user_id=uid, ended_at=None).one().id
    boss.post(f"{URL}/{rid}/end")
    r = desk.get("/dashboard", headers={"Sec-Fetch-Mode": "navigate"})
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    page = desk.get(r.headers["Location"]).get_data(as_text=True)
    assert "المدير قفل الجهاز ده" in page
    # A fresh browser with only the old «remember me» cookie: still out.
    other = clinic["app"].test_client()
    other.set_cookie("remember_token", cookie.value)
    assert other.get("/dashboard", headers={"Sec-Fetch-Mode": "navigate"}).status_code == 302
    from app.extensions import db

    with clinic["app"].app_context():
        assert db.session.get(UserSession, rid).ended_reason == "kicked"


def test_the_idle_lock_and_screens_that_ask_on_their_own(clinic):
    from app.extensions import db
    from app.models import Setting, User, UserSession

    desk = clinic["sign_in"]("desk")
    with clinic["app"].app_context():
        uid = User.query.filter_by(username="desk").one().id
        row = UserSession.query.filter_by(user_id=uid, ended_at=None).one()
        rid = row.id
        row.last_seen_at = datetime.utcnow() - timedelta(minutes=10)
        db.session.commit()
    desk.get("/dashboard", headers={"Sec-Fetch-Mode": "cors"})                     # the bell asking: not the person
    with clinic["app"].app_context():
        assert db.session.get(UserSession, rid).last_seen_at < datetime.utcnow() - timedelta(minutes=9)
    assert _in(desk)                                                      # a page opened: the person
    with clinic["app"].app_context():
        assert db.session.get(UserSession, rid).last_seen_at > datetime.utcnow() - timedelta(minutes=1)
        db.session.get(UserSession, rid).last_seen_at = datetime.utcnow() - timedelta(minutes=61)
        db.session.commit()
    r = desk.get("/dashboard", headers={"Sec-Fetch-Mode": "navigate"})
    assert r.status_code == 302
    assert "من غير حركة" in desk.get(r.headers["Location"]).get_data(as_text=True)
    with clinic["app"].app_context():
        assert db.session.get(UserSession, rid).ended_reason == "idle"
        Setting.set("idle_lock_minutes", "0")                             # off
        db.session.commit()
    desk = clinic["sign_in"]("desk")
    with clinic["app"].app_context():
        r2 = UserSession.query.filter_by(user_id=uid, ended_at=None).one()
        r2.last_seen_at = datetime.utcnow() - timedelta(days=2)
        db.session.commit()
    assert _in(desk)


def test_one_device_for_an_ordinary_account_but_not_for_administrators(clinic):
    from app.extensions import db
    from app.models import Setting

    a0, b0 = clinic["sign_in"]("desk"), clinic["sign_in"]("desk")
    assert _in(a0) and _in(b0)                                            # off out of the box
    with clinic["app"].app_context():
        Setting.set("single_login", "1")
        db.session.commit()
    first = clinic["sign_in"]("desk")
    second = clinic["sign_in"]("desk")
    assert _in(second) and not _in(first)
    assert "دخل من جهاز تاني" in first.get("/login").get_data(as_text=True)
    assert _live(clinic, "desk") == 1
    a, b = clinic["sign_in"]("boss"), clinic["sign_in"]("boss")
    assert _in(a) and _in(b) and _live(clinic, "boss") == 2

    with clinic["app"].app_context():
        Setting.set("single_login", "0")
        db.session.commit()
    c, d = clinic["sign_in"]("desk"), clinic["sign_in"]("desk")
    assert _in(c) and _in(d)


def test_a_new_password_or_role_or_switch_off_signs_the_person_out(clinic):
    from app.extensions import db
    from app.models import Setting, User

    with clinic["app"].app_context():
        Setting.set("single_login", "0")
        db.session.commit()
        doc = User.query.filter_by(username="doc").one()
        form = {"username": doc.username, "full_name": doc.full_name, "role": doc.role,
                "is_active": "on", "is_practitioner": "on", "password": ""}
        doc_id = doc.id
    one, two = clinic["sign_in"]("doc"), clinic["sign_in"]("doc")
    boss = clinic["sign_in"]("boss")
    boss.post(f"/users/{doc_id}/edit", data=form)                         # nothing that matters changed
    assert _in(one) and _in(two)
    boss.post(f"/users/{doc_id}/edit", data={**form, "password": "N3w-passw0rd!x"})
    assert not _in(one) and not _in(two) and _live(clinic, "doc") == 0
    # One's own new password: the other devices out, this one stays.
    a = clinic["app"].test_client()
    a.post("/login", data={"username": "doc", "password": "N3w-passw0rd!x"})
    b = clinic["app"].test_client()
    b.post("/login", data={"username": "doc", "password": "N3w-passw0rd!x"})
    assert _in(a) and _in(b)
    a.post("/profile", data={"full_name": form["full_name"], "password": "An0ther-pass!word"})
    with clinic["app"].app_context():
        assert db.session.get(User, doc_id).check_password("An0ther-pass!word")
    assert _in(a) and not _in(b)


def test_another_administrators_devices_are_the_owners_alone(clinic):
    from app.extensions import db
    from app.models import User, UserSession

    with clinic["app"].app_context():
        boss = User.query.filter_by(username="boss").one()
        other = User(username="admin2", full_name="Admin Two", role="admin", is_active=True)
        other.set_password("secret")
        db.session.add(other)
        boss.is_super_admin = False
        db.session.commit()
        other_id = other.id
    clinic["sign_in"]("admin2")
    with clinic["app"].app_context():
        rid = UserSession.query.filter_by(user_id=other_id, ended_at=None).one().id
    b = clinic["sign_in"]("boss")
    with clinic["app"].app_context():
        assert not User.query.filter_by(username="boss").one().is_owner
    assert b.post(f"{URL}/{rid}/end").status_code == 403
    assert b.post(f"{URL}/user/{other_id}/end").status_code == 403
    b.post(f"{URL}/end-all")
    assert _live(clinic, "admin2") == 1
