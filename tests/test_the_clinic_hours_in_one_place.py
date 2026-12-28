"""The clinic's hours and address, kept once and read everywhere.

«مواعيد العيادة والعنوان موجودين فى الموقع لازم نعمل طريقه تبقى فى كله حته
يتعملها اب ديت كده بدل ما كل حته تبقى بوعد» (the owner, 28 Dec 2026).
"""
import pytest

WEEK = {"h-sat-open": "1", "h-sat-from": "10:00", "h-sat-to": "14:00",
        "h-sat-from2": "17:00", "h-sat-to2": "22:00"}
for d in ("sun", "mon", "tue", "wed", "thu"):
    WEEK.update({f"h-{d}-open": "1", f"h-{d}-from": "10:00", f"h-{d}-to": "14:00",
                 f"h-{d}-from2": "17:00", f"h-{d}-to2": "22:00"})


@pytest.fixture
def boss(clinic):
    return clinic["sign_in"]("boss")


def _save(boss, **extra):
    data = dict(WEEK, clinic_address="شارع النصر، المعادي", clinic_address_en="Nasr St, Maadi")
    data.update(extra)
    return boss.post("/settings/clinic-hours", data=data)


def test_the_screen_has_a_door_from_settings(boss):
    html = boss.get("/settings/").get_data(as_text=True)
    assert "data-to-clinic-hours" in html and "/settings/clinic-hours" in html
    page = boss.get("/settings/clinic-hours")
    assert page.status_code == 200
    body = page.get_data(as_text=True)
    for part in ("data-hours-where", "data-clinic-hours", "data-hours-from-program", "data-hours-follow"):
        assert part in body


def test_one_save_is_the_website_s_table_and_the_address(clinic, boss):
    assert _save(boss).status_code == 302
    from app.models import Setting
    from app.utils import site_outside
    with clinic["app"].app_context():
        week = site_outside.hours_table()
        assert week["sat"] == {"open": True, "from": "10:00", "to": "14:00", "from2": "17:00", "to2": "22:00"}
        assert week["fri"]["open"] is False
        assert Setting.get("clinic_address") == "شارع النصر، المعادي"
        assert Setting.get("clinic_address_en") == "Nasr St, Maadi"


def test_the_week_reads_in_a_few_lines(clinic, boss):
    _save(boss)
    from app.utils import clinic_hours
    with clinic["app"].app_context():
        assert clinic_hours.lines("ar") == ["السبت – الخميس: من ١٠ ص لحد ٢ م و من ٥ م لحد ١٠ م",
                                            "الجمعة: مقفول"]
        assert clinic_hours.lines("en") == ["Saturday – Thursday: 10 AM – 2 PM and 5 PM – 10 PM",
                                            "Friday: Closed"]
        assert clinic_hours.clock("12:30", "ar") == "١٢:٣٠ م" and clinic_hours.clock("00:15", "en") == "12:15 AM"


def test_the_parents_page_takes_the_clinic_s_week(clinic, boss):
    from app.models import Setting
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        Setting.set(po.HOURS_KEY, "من ١٠ لحد ١٠")
        from app.extensions import db
        db.session.commit()
        assert po.brand()["hours"] == ["من ١٠ لحد ١٠"], "its own lines while the table is empty"
    _save(boss)
    with clinic["app"].app_context():
        b = po.brand()
        assert b["hours"][0].startswith("السبت – الخميس")
        assert b["address"] == "شارع النصر، المعادي"
    html = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-hours-from-clinic" in html


def test_the_away_reply_follows_only_when_chosen(clinic, boss):
    from app.utils import service_desk
    _save(boss)
    with clinic["app"].app_context():
        cfg = service_desk.hours_config()
        assert not cfg.get("from_clinic"), "a clinic that set its reply hours keeps them"
    _save(boss, wa_hours_from_clinic="1")
    with clinic["app"].app_context():
        cfg = service_desk.hours_config()
        assert cfg["from_clinic"] and 4 not in cfg["days"], "Friday closed"
        assert service_desk.day_hours(cfg, 5) == ("10:00", "22:00"), "first opening to last closing"
    html = boss.get("/messages/quick-replies").get_data(as_text=True)
    assert "data-away-from-clinic" in html


def test_the_website_screen_says_it_is_the_same_table(clinic, boss):
    from app.extensions import db
    from app.models import Setting
    with clinic["app"].app_context():
        Setting.set("mod_enabled:website", "1")
        db.session.commit()
    html = boss.get("/website/?tab=hours").get_data(as_text=True)
    assert "data-hours-one-place" in html and "/settings/clinic-hours" in html
    assert 'name="h-sat-from"' in html, "the table itself is still there"


def test_only_the_admin_changes_them(clinic):
    desk = clinic["sign_in"]("desk")
    r = desk.post("/settings/clinic-hours", data=WEEK)
    assert r.status_code in (302, 403)
    from app.utils import site_outside
    with clinic["app"].app_context():
        assert not site_outside.hours_table()
