"""«إدارة موقعك» — the look, the seasons, the hours and the live preview
(WEBSITE_PLAN.md م-١٣ … م-١٦). The owner, 27 Dec 2026: «شاشة ادارة الموقع
… مفيهاش الى اتفقنا عليه معاينة الصفحة وشكله والقوالب ومش باينه فى القائمة
الجانبية» and «فين قصة المواسم والمواعيد».

What is held here:

* the screen has a door in the side menu for the administrator, only while
  the website is switched on; the desk never sees it;
* the look (template, movement, corners, colour) is kept as chosen, anything
  unknown falls back to the default, and it goes out with the site;
* a season goes out only while it is on and not over; the screen still
  shows the ones that are over, marked «خلصت»; at most twelve;
* the week's hours are kept day by day; a day ticked open without its hours
  is closed; the table goes out with the site and «امسح الجدول» takes it off;
* the live preview is the site's own script with the site's data in it,
  nothing that can close the script early, and sends nothing;
* site.js draws the look, the season and the table (run with Node).
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

SITE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "outside", "site"))


def _switch(clinic, on):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("mod_enabled:website", "1" if on else "0")
        clinic["db"].session.commit()


@pytest.fixture()
def boss(clinic):
    _switch(clinic, True)
    return clinic["sign_in"]("boss")


def _bundle(clinic):
    from app.utils import site_outside

    with clinic["app"].app_context():
        return site_outside.bundle()


# ---------------------------------------------------------------- the door
def test_the_side_menu_has_the_door_only_while_the_site_is_on(clinic):
    _switch(clinic, False)
    boss = clinic["sign_in"]("boss")
    assert "data-nav-website" not in boss.get("/dashboard").get_data(as_text=True)
    _switch(clinic, True)
    page = boss.get("/dashboard").get_data(as_text=True)
    assert "data-nav-website" in page and "/website/" in page
    assert "data-nav-website" not in clinic["sign_in"]("desk").get("/dashboard").get_data(as_text=True)


def test_the_screen_has_its_five_tabs_and_the_live_preview(boss):
    page = boss.get("/website/").get_data(as_text=True)
    for tab in ("content", "look", "seasons", "hours", "reviews"):
        assert f'data-site-tab="{tab}"' in page and f'data-site-panel="{tab}"' in page
    assert "data-site-live-frame" in page and "/website/live" in page
    assert 'x-cloak data-site-panel="look"' in boss.get("/website/?tab=content").get_data(as_text=True)
    # An unknown tab is the content, not an empty screen.
    assert "tab: \"content\"" in boss.get("/website/?tab=nonsense").get_data(as_text=True)


# ---------------------------------------------------------------- the look
def test_the_look_is_kept_as_chosen_and_goes_out(clinic, boss):
    assert _bundle(clinic)["look"]["theme"] == "site"            # as before
    boss.post("/website/", data={"action": "look", "theme": "playful", "motion": "pop",
                                 "corners": "square", "colour": "#aa3366"})
    look = _bundle(clinic)["look"]
    assert look == {"theme": "playful", "motion": "pop", "corners": "square", "colour": "#aa3366"}
    boss.post("/website/", data={"action": "look", "theme": "<script>", "motion": "spin",
                                 "corners": "x", "colour": "red"})
    look = _bundle(clinic)["look"]
    assert (look["theme"], look["motion"], look["corners"]) == ("site", "fade", "round")
    assert look["colour"] in ("",) or look["colour"].startswith("#")


# ------------------------------------------------------------- the seasons
def test_a_season_goes_out_only_on_and_not_over(clinic, boss):
    today = date.today()
    past = (today - timedelta(days=10)).isoformat(), (today - timedelta(days=2)).isoformat()
    now = (today - timedelta(days=1)).isoformat(), (today + timedelta(days=5)).isoformat()
    boss.post("/website/", data={"action": "seasons", "s-new-kind": "ramadan",
                                 "s-new-from": now[0], "s-new-to": now[1],
                                 "s-new-ar": "رمضان كريم", "s-new-en": "Ramadan Kareem", "s-new-fx": "auto"})
    boss.post("/website/", data={"action": "seasons",
                                 "s-0-kind": "ramadan", "s-0-on": "1", "s-0-from": now[0], "s-0-to": now[1],
                                 "s-0-ar": "رمضان كريم", "s-0-en": "Ramadan Kareem", "s-0-fx": "auto",
                                 "s-new-kind": "eid_fitr", "s-new-from": past[0], "s-new-to": past[1],
                                 "s-new-ar": "عيد سعيد"})
    out = _bundle(clinic)["seasons"]
    assert [x["kind"] for x in out] == ["ramadan"] and out[0]["fx"] == "stars"
    page = boss.get("/website/?tab=seasons").get_data(as_text=True)
    assert 'data-season-state="live"' in page and 'data-season-state="past"' in page

    # Switched off: stays on the screen, leaves the site.
    boss.post("/website/", data={"action": "seasons",
                                 "s-0-kind": "ramadan", "s-0-from": now[0], "s-0-to": now[1],
                                 "s-0-ar": "رمضان كريم", "s-0-fx": "none",
                                 "s-1-kind": "eid_fitr", "s-1-on": "1", "s-1-from": past[0],
                                 "s-1-to": past[1], "s-1-ar": "عيد سعيد", "s-1-drop": "1"})
    assert _bundle(clinic)["seasons"] == []
    page = boss.get("/website/?tab=seasons").get_data(as_text=True)
    assert 'data-season-state="off"' in page and "عيد سعيد" not in page


def test_seasons_are_twelve_at_most_and_a_bad_date_is_no_date(clinic, boss):
    from app.models import Setting
    from app.utils import site_outside

    form = {"action": "seasons"}
    for i in range(12):
        form.update({f"s-{i}-kind": "other", f"s-{i}-on": "1", f"s-{i}-ar": f"تهنئة {i}",
                     f"s-{i}-from": "not-a-date"})
    form.update({"s-new-kind": "other", "s-new-ar": "الثالثة عشرة"})
    boss.post("/website/", data=form)
    with clinic["app"].app_context():
        rows = site_outside.seasons()
        assert len(rows) == 12 and all(r["from"] == "" for r in rows)
        assert "الثالثة عشرة" not in Setting.get("site_seasons")


# --------------------------------------------------------------- the hours
def test_the_week_is_kept_day_by_day_and_goes_out(clinic, boss):
    assert "hours_table" not in _bundle(clinic)
    boss.post("/website/", data={"action": "hours",
                                 "h-sat-open": "1", "h-sat-from": "10:00", "h-sat-to": "14:00",
                                 "h-sat-from2": "18:00", "h-sat-to2": "23:00",
                                 "h-sun-open": "1", "h-sun-from": "", "h-sun-to": "",
                                 "h-mon-open": "1", "h-mon-from": "25:00", "h-mon-to": "22:00"})
    table = _bundle(clinic)["hours_table"]
    assert table["sat"] == {"open": True, "from": "10:00", "to": "14:00", "from2": "18:00", "to2": "23:00"}
    assert table["sun"]["open"] is False and table["mon"]["open"] is False     # no hours, closed
    assert table["fri"]["open"] is False
    page = boss.get("/website/?tab=hours").get_data(as_text=True)
    assert 'value="18:00"' in page and "data-hours-clear" in page
    boss.post("/website/", data={"action": "hours", "h-clear": "1"})
    assert "hours_table" not in _bundle(clinic)


# -------------------------------------------------------- the live preview
def test_the_live_preview_is_the_sites_script_with_nothing_that_closes_it(clinic, boss):
    boss.post("/website/", data={"action": "texts", "site_about_ar": "عيادة </script><b>x"})
    page = boss.get("/website/live?theme=soft&colour=%23123456").get_data(as_text=True)
    assert page.count("</script>") == 2                    # the data's and the script's own
    assert "window.PP_PREVIEW = " in page and "\\u003c/script" in page
    data = json.loads(page.split("window.PP_PREVIEW = ", 1)[1].split(";</script>", 1)[0])
    assert data["look"]["theme"] == "soft" and data["look"]["colour"] == "#123456"
    assert "var PREVIEW = window.PP_PREVIEW" in page
    en = boss.get("/website/live?lang=en").get_data(as_text=True)
    assert 'dir="ltr"' in en and "Book an appointment" in en


def test_the_live_preview_shows_a_season_before_its_dates(clinic, boss):
    later = (date.today() + timedelta(days=30)).isoformat()
    boss.post("/website/", data={"action": "seasons", "s-new-kind": "winter",
                                 "s-new-from": later, "s-new-ar": "الشتاء بدأ"})
    page = boss.get("/website/live?season=0").get_data(as_text=True)
    assert "window.PP_PREVIEW_SEASON = 0;" in page and "الشتاء بدأ" in page


def test_the_desk_reaches_none_of_it(clinic):
    _switch(clinic, True)
    desk = clinic["sign_in"]("desk")
    assert desk.get("/website/live").status_code in (302, 403)
    assert desk.post("/website/", data={"action": "look", "theme": "soft"}).status_code in (302, 403)


# -------------------------------------------------------------- site.js
@pytest.mark.skipif(not shutil.which("node"), reason="needs Node")
def test_site_js_draws_the_look_the_season_and_the_table(tmp_path):
    runner = tmp_path / "run.cjs"
    runner.write_text(r"""
const fs = require('fs'), vm = require('vm');
function Classes() { const s = new Set(); s.add = function (...xs) { xs.forEach((x) => Set.prototype.add.call(s, x)); return s; }; return s; }
function El(tag) { this.tagName = tag; this.children = []; this.classList = Classes(); this.style = { setProperty() {} };
  this.attrs = {}; this.textContent = ''; }
El.prototype.appendChild = function (c) { this.children.push(c); return c; };
El.prototype.insertBefore = function (c) { this.children.unshift(c); return c; };
El.prototype.setAttribute = function (k, v) { this.attrs[k] = v; };
El.prototype.getAttribute = function (k) { return this.attrs[k]; };
El.prototype.addEventListener = function () {};
El.prototype.remove = function () {};
El.prototype.querySelector = function () { return null; };
Object.defineProperty(El.prototype, 'className', { set(v) { v.split(' ').filter(Boolean).forEach((c) => this.classList.add(c)); } });
const boxes = {};
['season', 'hours', 'services'].forEach((k) => { const b = new El('div'); b.attrs['data-pp'] = k;
  boxes[k] = b; });
const head = new El('head'), body = new El('body');
const document = { documentElement: { lang: 'ar' }, head, body, currentScript: { src: 'https://x.example/site.js', getAttribute: () => null },
  createElement: (t) => new El(t),
  createTextNode: (t) => ({ text: t }), getElementById: () => null,
  querySelectorAll: (q) => q === '[data-pp]' ? Object.values(boxes) : q === '[data-pp="season"]' ? [boxes.season] : [],
  querySelector: () => null };
const today = new Date(), d = today.toISOString().slice(0, 10);
const day = ['sun','mon','tue','wed','thu','fri','sat'][today.getDay()];
const tb = {}; ['sat','sun','mon','tue','wed','thu','fri'].forEach((k) => { tb[k] = { open: false }; });
tb[day] = { open: true, from: '00:00', to: '23:59' };
const ctx = { window: { PP_PREVIEW: { look: { theme: 'playful', motion: 'none', corners: 'square', colour: '#112233' },
  seasons: [{ kind: 'ramadan', on: true, from: d, to: d, ar: 'رمضان كريم | كل عام', en: '', fx: 'stars' }],
  hours_table: tb, clinic: {}, services: [{ title_ar: 'كشف', body_ar: 'نص' }] } },
  document, navigator: {}, localStorage: { getItem: () => null, setItem() {} }, Math, Date, JSON, String, Number, Array, Object,
  setTimeout, console, URL };
ctx.window.document = document; ctx.window.localStorage = ctx.localStorage;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[2], 'utf8'), ctx);
const flat = (n, out) => { out.push(n); (n.children || []).forEach((c) => flat(c, out)); return out; };
const s = flat(boxes.season, []), h = flat(boxes.hours, []), sv = boxes.services;
console.log(JSON.stringify({
  season: s.some((n) => n.classList && n.classList.has && n.classList.has('pp-s-ramadan')),
  stars: s.some((n) => n.classList && n.classList.has && n.classList.has('pp-fx-stars')),
  title: s.some((n) => n.textContent === 'رمضان كريم'),
  open: h.some((n) => n.textContent === 'مفتوح الآن'),
  today: h.some((n) => n.classList && n.classList.has && n.classList.has('pp-today')),
  theme: sv.classList.has('pp-t-playful') && sv.classList.has('pp-r-square') && sv.classList.has('pp-grid'),
  css: head.children.some((n) => n.id === 'pp-look-css'),
}));
""", encoding="utf-8")
    out = subprocess.run(["node", str(runner), os.path.join(SITE, "site.js")],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {"season": True, "stars": True, "title": True, "open": True,
                   "today": True, "theme": True, "css": True}, got


def test_the_greeting_carries_the_clinics_logo_unless_untick(clinic, boss, tmp_path):
    from PIL import Image

    from app.data_home import upload_dir
    from app.models import Setting

    with clinic["app"].app_context():
        folder = upload_dir("clinic"); os.makedirs(folder, exist_ok=True)
        Image.new("RGB", (64, 64), (20, 110, 140)).save(os.path.join(folder, "logo.png"))
        Setting.set("clinic_logo", "logo.png"); clinic["db"].session.commit()
    boss.post("/website/", data={"action": "seasons", "s-new-kind": "eid_fitr",
                                 "s-new-ar": "عيد سعيد", "s-new-logo": ["0", "1"]})
    out = _bundle(clinic)
    assert out["logo"].startswith("data:image/png;base64,")
    assert out["seasons"][0]["logo"] is True and out["seasons"][0]["fx"] == "confetti"
    boss.post("/website/", data={"action": "seasons", "s-0-kind": "eid_fitr", "s-0-on": "1",
                                 "s-0-ar": "عيد سعيد"})
    assert _bundle(clinic)["seasons"][0]["logo"] is False
    boss.post("/website/", data={"action": "seasons", "s-new-kind": "other",
                                 "s-new-ar": "تهنئة", "s-new-logo": "0"})
    assert _bundle(clinic)["seasons"][-1]["logo"] is False


def test_the_live_preview_takes_only_the_allowed_look_values(clinic, boss):
    page = boss.get('/website/live?theme="><script>alert(1)</script>'
                    '&motion=pop&corners=x&colour=%23aabbcc<b>').get_data(as_text=True)
    assert "alert(1)" not in page and "<b>" not in page
    assert '"theme": "site"' in page and '"motion": "pop"' in page
    page = boss.get("/website/live?colour=%23AaBb09").get_data(as_text=True)
    assert '"colour": "#aabb09"' in page


def test_an_article_goes_out_with_its_picture_date_and_new_mark(clinic, boss):
    import io
    from datetime import datetime

    from PIL import Image

    from app.models import SiteItem
    from app.utils import site_outside as site

    png = io.BytesIO(); Image.new("RGB", (32, 18), (200, 40, 40)).save(png, "PNG")
    # A picture without the consent tick is refused.
    boss.post("/website/", data={"action": "add", "kind": "article", "title_ar": "قديم",
                                 "image": (io.BytesIO(png.getvalue()), "a.png")},
              content_type="multipart/form-data")
    with clinic["app"].app_context():
        assert SiteItem.query.filter_by(kind="article").count() == 0
    boss.post("/website/", data={"action": "add", "kind": "article", "title_ar": "قديم"})
    boss.post("/website/", data={"action": "add", "kind": "article", "title_ar": "الحمى عند الأطفال",
                                 "body_ar": "متى تقلق؟", "consent_ok": "1",
                                 "image": (io.BytesIO(png.getvalue()), "a.png")},
              content_type="multipart/form-data")
    with clinic["app"].app_context():
        old = SiteItem.query.filter_by(title_ar="قديم").one()
        old.created_at = datetime.utcnow() - timedelta(days=site.NEW_DAYS + 1)
        clinic["db"].session.commit()
    arts = _bundle(clinic)["articles"]
    assert [a["title_ar"] for a in arts] == ["الحمى عند الأطفال", "قديم"]
    assert arts[0]["new"] is True and arts[1]["new"] is False
    assert arts[0]["image"].startswith("data:image/png;base64,") and "image" not in arts[1]
    page = boss.get("/website/").get_data(as_text=True)
    assert "data-article-preview" in page and "data-article-new" in page


def test_the_programs_credit_and_rights_line_is_on_the_website_and_the_parents_page(clinic):
    """The owner, 27 Dec 2026: the program's credit and rights line goes on
    the website and the parents' page — word for word, from one place."""
    with clinic["app"].app_context():
        from flask import render_template_string
        with clinic["app"].test_request_context("/"):
            notice = render_template_string("{{ copyright_notice }}")
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for path in ("outside/site/site.js", "outside/parents/worker.js"):
        src = open(os.path.join(here, path), encoding="utf-8").read()
        assert notice in src, path
        assert "تطوير Eng. Mohamed Khafaga" in src and "Developed by Eng. Mohamed Khafaga" in src
    worker = open(os.path.join(here, "outside/parents/worker.js"), encoding="utf-8").read()
    # the footer now looks like the site's; the credit lines still close it
    assert '<div class="copy"><div data-t="credit1"' in worker


# ------------------------------------------- the hours from the program
def _schedule(clinic, weekday, start, end, doctor="doctor", **extra):
    from datetime import time as _t

    from app.models import DoctorSchedule
    with clinic["app"].app_context():
        clinic["db"].session.add(DoctorSchedule(
            doctor_id=clinic["ids"][doctor], weekday=weekday,
            start_time=_t(*start), end_time=_t(*end), **extra))
        clinic["db"].session.commit()


def test_the_hours_come_from_the_doctors_schedule(clinic, boss):
    """«هو مدخل انى ادخل المواعيد تانى ممكن نجيب هات مواعيد الطبيب من البرنامج
    زرار علشان يملا» — the table is filled from the schedule, not saved."""
    from app.utils import site_outside
    _schedule(clinic, 5, (15, 0), (18, 0))              # Saturday
    _schedule(clinic, 5, (17, 30), (19, 0))             # meets it: joined
    _schedule(clinic, 6, (10, 0), (13, 0))              # Sunday, two spans
    _schedule(clinic, 6, (17, 0), (21, 0))
    _schedule(clinic, 0, (14, 0), (17, 0), start_date=date(2027, 2, 7),
              end_date=date(2027, 3, 8))                 # Ramadan: left out
    with clinic["app"].app_context():
        week = site_outside.hours_from_program()
    assert week["sat"] == {"open": True, "from": "15:00", "to": "19:00", "from2": "", "to2": ""}
    assert week["sun"] == {"open": True, "from": "10:00", "to": "13:00", "from2": "17:00", "to2": "21:00"}
    assert week["mon"]["open"] is False and week["fri"]["open"] is False
    page = boss.get("/website/?tab=hours&fill=program").get_data(as_text=True)
    assert "data-hours-filled" in page and 'value="19:00"' in page
    with clinic["app"].app_context():
        assert site_outside.hours_table() == {}           # nothing saved yet
    assert "data-hours-from-program" in boss.get("/website/?tab=hours").get_data(as_text=True)


def test_no_schedule_says_where_to_write_it(clinic, boss):
    page = boss.get("/website/?tab=hours&fill=program").get_data(as_text=True)
    assert "data-hours-no-schedule" in page and "/appointments/schedules" in page
