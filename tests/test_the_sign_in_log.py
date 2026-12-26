"""The sign-in log (SECURITY_PLAN.md أ-٥ (٣)): every sign-in and try with the
browser it came from, «new device», «after hours», and a filter by date."""
from datetime import datetime, timedelta

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
PHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Version/18.1 Mobile/15E148 Safari/604.1"


def _browser(clinic, agent):
    client = clinic["app"].test_client()
    client.environ_base["HTTP_USER_AGENT"] = agent
    return client


def _sign_in(client, username="desk", password="secret"):
    return client.post("/login", data={"username": username, "password": password},
                       follow_redirects=False)


def _logins(clinic, username):
    from app.models import ActivityLog, User

    with clinic["app"].app_context():
        uid = User.query.filter_by(username=username).first().id
        return [(r.action, r.detail, r.agent) for r in
                ActivityLog.query.filter_by(user_id=uid).order_by(ActivityLog.id)
                if r.action.startswith("login")]


def test_a_sign_in_keeps_the_browser_and_a_new_one_is_marked(clinic):
    office = _browser(clinic, CHROME)
    _sign_in(office)
    first = _logins(clinic, "desk")[-1]
    assert first[0] == "login" and first[2] == CHROME
    assert not first[1]                       # the first device on record flags nothing

    again = _browser(clinic, CHROME)
    again.set_cookie("gc_device", office.get_cookie("gc_device").value)
    _sign_in(again)
    assert not _logins(clinic, "desk")[-1][1]  # the same browser is not new

    phone = _browser(clinic, PHONE)
    _sign_in(phone)
    assert _logins(clinic, "desk")[-1][1] == "new_device"

    _sign_in(_browser(clinic, PHONE), password="wrong")
    failed = _logins(clinic, "desk")[-1]
    assert failed[0] == "login_failed" and failed[2] == PHONE


def test_after_hours_only_where_the_clinic_set_hours(clinic, monkeypatch):
    from app.extensions import db
    from app.models import Setting
    from app.utils import user_sessions

    with clinic["app"].app_context():
        assert user_sessions.after_hours() is False                     # no hours, never
        Setting.set("login_hours_from", "16:00")
        Setting.set("login_hours_to", "23:00")
        db.session.commit()
        at = datetime(2026, 12, 26)
        assert user_sessions.after_hours(at.replace(hour=10)) is True
        assert user_sessions.after_hours(at.replace(hour=18)) is False
        Setting.set("login_hours_to", "02:00")                            # past midnight
        db.session.commit()
        assert user_sessions.after_hours(at.replace(hour=1)) is False
        assert user_sessions.after_hours(at.replace(hour=3)) is True
    monkeypatch.setattr(user_sessions, "after_hours", lambda moment=None: True)
    _sign_in(_browser(clinic, CHROME))
    assert "after_hours" in (_logins(clinic, "desk")[-1][1] or "")


def test_the_log_screen_filters_by_mark_and_by_day(clinic):
    from app.extensions import db
    from app.models import ActivityLog, User

    _sign_in(_browser(clinic, CHROME))
    _sign_in(_browser(clinic, PHONE))                     # new device
    _sign_in(_browser(clinic, PHONE), password="wrong")
    with clinic["app"].app_context():
        uid = User.query.filter_by(username="desk").first().id
        old = ActivityLog.record("login", user_id=uid, entity="user", detail="after_hours")
        old.created_at = datetime.utcnow() - timedelta(days=40)
        db.session.commit()

    boss = clinic["sign_in"]("boss")
    page = boss.get("/users/audit").get_data(as_text=True)
    assert 'data-audit-chip="login"' in page and "data-audit-start" in page

    log = boss.get("/users/audit?kind=login").get_data(as_text=True)
    assert 'data-audit-row="login_failed"' in log and "data-audit-browser" in log
    assert "Safari · iPhone" in log
    assert 'data-audit-row="user.create"' not in log

    new = boss.get("/users/audit?kind=login&flag=new_device").get_data(as_text=True)
    assert new.count("data-audit-row=") == 1 and 'data-audit-flag="new_device"' in new

    failed = boss.get("/users/audit?kind=login&flag=failed").get_data(as_text=True)
    assert 'data-audit-row="login_failed"' in failed and 'data-audit-row="login"' not in failed

    late = boss.get("/users/audit?kind=login&flag=after_hours").get_data(as_text=True)
    assert late.count("data-audit-row=") == 1
    today = datetime.utcnow().date()
    recent = boss.get(f"/users/audit?kind=login&flag=after_hours&start={today - timedelta(days=7)}"
                      ).get_data(as_text=True)
    assert recent.count("data-audit-row=") == 0

    assert clinic["sign_in"]("desk").get("/users/audit?kind=login").status_code in (302, 403)


def test_the_hours_are_a_setting_and_the_doors_are_there(clinic):
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/").get_data(as_text=True)
    assert "data-login-hours" in page and "/users/audit?kind=login" in page
    assert "/users/sessions" in boss.get("/users/audit").get_data(as_text=True)


def test_the_alerts_reach_the_administrators_and_each_switches_off(clinic):
    from app.extensions import db
    from app.models import Setting
    from app.utils import notifications

    phone = _browser(clinic, PHONE)
    _sign_in(_browser(clinic, CHROME))
    for _ in range(3):
        _sign_in(_browser(clinic, CHROME), username="doc", password="wrong")
    _sign_in(phone)                                         # desk: a new device

    def bell(username):
        notifications.invalidate()
        with clinic["app"].test_request_context("/"):
            from app.models import User
            user = User.query.filter_by(username=username).first()
            return {n["key"]: n for n in notifications.get_notifications(user)}

    boss = bell("boss")
    assert boss["security_failed_burst"]["count"] == 1
    assert boss["security_new_device"]["count"] == 1
    assert boss["security_new_device"]["kwargs"] == {"kind": "login", "flag": "new_device"}
    assert "security_after_hours" not in boss                 # no hours set
    assert not any(k.startswith("security_") for k in bell("desk"))

    page = clinic["sign_in"]("boss").get("/users/audit?kind=login&flag=new_device").get_data(as_text=True)
    assert 'data-audit-flag="new_device"' in page

    with clinic["app"].app_context():
        Setting.set("alert_new_device", "0")
        db.session.commit()
    boss = bell("boss")
    assert "security_new_device" not in boss and "security_failed_burst" in boss


def test_two_wrong_passwords_are_not_a_burst_and_three_spread_out_are_not_either():
    from datetime import datetime, timedelta

    from app.utils.security_alerts import _bursts

    t0 = datetime(2026, 12, 26, 10)
    assert _bursts([("doc", t0), ("doc", t0 + timedelta(minutes=1))]) == 0
    assert _bursts([("doc", t0), ("doc", t0 + timedelta(minutes=10)),
                    ("doc", t0 + timedelta(minutes=20))]) == 0
    assert _bursts([("doc", t0), ("DOC", t0 + timedelta(minutes=5)),
                    ("doc", t0 + timedelta(minutes=14)), ("x", t0)]) == 1


def test_the_alert_switches_are_in_the_settings(clinic):
    boss = clinic["sign_in"]("boss")
    page = boss.get("/settings/").get_data(as_text=True)
    assert "data-security-alerts" in page and 'name="alert_new_device"' in page


def test_the_users_list_says_which_browser_each_signed_in_from(clinic):
    _sign_in(_browser(clinic, PHONE))
    page = clinic["sign_in"]("boss").get("/users/").get_data(as_text=True)
    assert "data-last-device" in page and "Safari · iPhone" in page and PHONE in page
