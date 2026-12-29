"""صفحة الأهل بشكل الموقع (pp-20).

The owner, 29 Dec 2026: «ليه مش شبه الموقع؟ … والمواعيد ظاهرة … علشان
المستخدم ما يحسش انه راح بره، نفس النمط ونفس العين».

Held here:

* with no hours of its own, the parents' page shows the website's week
  («إدارة موقعك»), in both languages, a closed day as a day off;
* the parents' page's own hours, when written, stay first;
* the seasons go with the brand only when they are on and dated, with their
  greeting and nothing else;
* the page itself has the website's header, the way back to it, the notice
  strip, the seasons' band and snow, and the dark look — and still no file
  from anywhere else.
"""
import json
import os

WORKER = os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js")


def test_the_websites_hours_and_seasons_go_with_the_brand(clinic):
    from app.models import Setting
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        Setting.set(po.HOURS_KEY, "")
        Setting.set(po.HOURS_EN_KEY, "")
        Setting.set("site_hours_table", json.dumps({
            "sat": {"open": True, "from": "15:00", "to": "18:00"},
            "sun": {"open": True, "from": "10:00", "to": "12:00", "from2": "17:00", "to2": "21:30"}}))
        Setting.set("site_seasons", json.dumps([
            {"kind": "newyear", "on": True, "from": "2026-12-15", "to": "2027-01-08",
             "ar": "عام سعيد | من العيادة", "en": "Happy New Year | From the clinic"},
            {"kind": "ramadan", "on": False, "from": "2027-02-07", "to": "2027-03-08"},
            {"kind": "eid_fitr", "on": True, "from": "", "to": ""}]))
        b = po.brand()
        assert b["hours"][0] == "السبت: 3:00 م – 6:00 م"
        assert b["hours_en"][0] == "Saturday: 3:00 PM – 6:00 PM"
        assert b["hours"][1] == "الأحد: 10:00 ص – 12:00 م و 5:00 م – 9:30 م"
        assert b["hours"][2] == "الإثنين: إجازة" and b["hours_en"][2] == "Monday: Closed"
        assert b["seasons"] == [{"kind": "newyear", "from": "2026-12-15", "to": "2027-01-08",
                                 "ar": "عام سعيد | من العيادة", "en": "Happy New Year | From the clinic"}]
        Setting.set(po.HOURS_KEY, "كل يوم من ٣ لـ ٦")
        assert po.brand()["hours"] == ["كل يوم من ٣ لـ ٦"]
        Setting.set("site_hours_table", "")
        Setting.set("site_seasons", "[]")
        Setting.set(po.HOURS_KEY, "")
        b = po.brand()
        assert "hours" not in b and "seasons" not in b


def test_the_page_looks_like_the_website():
    src = open(WORKER, encoding="utf-8").read()
    viewer = src[src.index("export const VIEWER"):]
    for part in ('<header class="site">', 'id="back"', 'id="links"', 'id="offer"', 'id="occ"', 'id="adbox"', 'id="docn"',
                 '<footer class="site">', "prefers-color-scheme: dark", "--teal:#0f5c66"):
        assert part in viewer, part
    for part in ("function renderSite(", "function showOcc(", "const SNOW = ", "newyear: '12-15..01-08'"):
        assert part in src, part
    # Still nothing from anywhere else: no font, no library.
    assert "googleapis" not in viewer and "<link rel=\"stylesheet\"" not in viewer


def test_the_install_numbers_come_with_the_place_and_the_phone():
    """«عايز اعرف كام واحد منزل الصفحة على موبايله ومنين وانواع الموبايلات»:
    the Worker's breakdown is kept as counts only, cut to short labels."""
    from app.utils import parents_outside as po
    raw = {"install": {"n": 3, "since": "2026-12-29", "cc": {"EG": 3}, "ci": {"Alexandria, EG": 2, "Cairo, EG": 1},
                       "dv": {"android": 2, "iphone": 1}, "os": {"Android 14": 2}, "br": {"Chrome": 2},
                       "md": {"SM-A515F": 2, "x" * 99: 1}, "days": {"2026-12-29": 3}, "evil": {"a": 1}},
           "nope": {"n": 1}}
    by = po._clean_by(raw)
    assert set(by) == {"install"}
    assert by["install"]["n"] == 3 and by["install"]["ci"]["Alexandria, EG"] == 2
    assert "evil" not in by["install"] and max(len(k) for k in by["install"]["md"]) == 60
    assert po._clean_by(None) == {}
