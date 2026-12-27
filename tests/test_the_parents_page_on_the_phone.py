"""«📲 احفظ على الموبايل» والفتح بالبصمة — PARENTS_ONLINE_PLAN.md أ-١٥ (§3-ح-٦).

The owner: «موضوع الايقونة، العادة تطلع الايقونة وهي دي اللي تتشاف على
الموبايل. موضوع البصمة بالوش كده … عشان تبقى الموضوع سهل والحفظ سهل على
الاندرويد وعلى الايفون».

Held here:

* the icon is the clinic's logo, whole, on a white square of 384 — never a
  see-through corner (an iPhone turns it black);
* the name under it is a setting, clipped to 20 letters, and logged;
* the Worker serves the install file (manifest) without the page's key, a
  service worker that keeps nothing, and the icon;
* the counters are numbers only, for pages that exist, once a day for each
  page (so nobody uses up the day's KV writes), and only the program (with
  the key) reads them;
* the fingerprint never reaches the Worker: the page has no route for it,
  and it is not offered on a page that opens with a code.
"""
import io
import json
import os
import re
import subprocess

from tests.test_parents_ask_the_clinic import _child_page
from tests.test_the_childs_page_outside import _family, no_outside  # noqa: F401
from tests.test_the_parents_page_outside import local_worker  # noqa: F401 — the fixture

WORKER = os.path.join(os.path.dirname(os.path.dirname(__file__)), "outside", "parents", "worker.js")


def _logo(clinic, size=(300, 150)):
    """A red logo with see-through corners, stored the way settings stores it."""
    from PIL import Image

    from app.data_home import upload_dir
    from app.models import Setting
    with clinic["app"].app_context():
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        im.paste((220, 30, 30, 255), (size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4))
        os.makedirs(upload_dir("clinic"), exist_ok=True)
        im.save(os.path.join(upload_dir("clinic"), "logo_test.png"))
        Setting.set("clinic_logo", "logo_test.png")
        clinic["db"].session.commit()


def _png(data_url):
    import base64

    from PIL import Image
    assert data_url.startswith("data:image/png;base64,")
    return Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1]))).convert("RGB")


# ------------------------------------------------------------ the icon
def test_the_icon_is_the_logo_whole_on_a_white_square(clinic):
    _logo(clinic)
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        b = po.brand()
        assert b["logo"].startswith("data:image/png;base64,")
        im = _png(b["icon"])
        assert im.size == (po.ICON_SIZE, po.ICON_SIZE)
        # White in every corner (no black on an iPhone), the logo in the middle.
        for xy in ((0, 0), (383, 0), (0, 383), (383, 383)):
            assert im.getpixel(xy) == (255, 255, 255)
        r, g_, bl = im.getpixel((192, 192))
        assert r > 180 and g_ < 80 and bl < 80
        assert po.logo_size() == (300, 150)


def test_no_logo_no_icon_and_the_settings_say_so(clinic):
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        assert "icon" not in po.brand() and po.logo_size() is None
    page = clinic["sign_in"]("boss").get("/settings/parents-online").get_data(as_text=True)
    assert "data-parents-app-settings" in page and "data-app-no-logo" in page
    assert page.count("data-app-preview=") == 2


def test_a_small_logo_is_warned_about(clinic):
    _logo(clinic, size=(120, 120))
    page = clinic["sign_in"]("boss").get("/settings/parents-online").get_data(as_text=True)
    assert "data-app-small-logo" in page and "data-app-no-logo" not in page


def test_the_name_under_the_icon_is_a_setting_clipped_and_logged(clinic):
    boss = clinic["sign_in"]("boss")
    boss.post("/settings/parents-online", data={
        "action": "app", "parents_short_name": "  عيادة   جروويل للأطفال والحديثي الولادة ",
        "parents_short_name_en": "Growell"})
    from app.models import ActivityLog, Setting
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        short = Setting.get(po.SHORT_KEY)
        assert short == "عيادة جروويل للأطفال والحديثي الولادة"[:po.SHORT_MAX] and "  " not in short
        assert Setting.get(po.SHORT_EN_KEY) == "Growell"
        assert ActivityLog.query.filter_by(action="parents_online.app").count() == 1
        b = po.brand()
        assert b["short"] == short and b["short_en"] == "Growell"
    # The same again changes nothing and logs nothing.
    boss.post("/settings/parents-online", data={
        "action": "app", "parents_short_name": short, "parents_short_name_en": "Growell"})
    with clinic["app"].app_context():
        assert ActivityLog.query.filter_by(action="parents_online.app").count() == 1


def test_only_a_manager_sets_it(clinic):
    nurse = clinic["sign_in"]("doc")
    r = nurse.post("/settings/parents-online", data={"action": "app", "parents_short_name": "x"})
    assert r.status_code in (302, 403)
    from app.models import Setting
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        assert not Setting.get(po.SHORT_KEY)


# ------------------------------------------------------------ the Worker
def test_the_worker_serves_the_install_file_the_icon_and_counts(clinic, local_worker):  # noqa: F811
    po, port = local_worker
    _logo(clinic)
    _family(clinic)
    with clinic["app"].app_context():
        from app.models import Setting
        Setting.set(po.SHORT_KEY, "جروويل")
        Setting.set(po.SHORT_EN_KEY, "Growell")
        clinic["db"].session.commit()
        po.push_brand()
    page_id, key = _child_page(clinic, po)
    import urllib.request
    base = f"http://127.0.0.1:{port}"

    def get(path):
        with urllib.request.urlopen(base + path, timeout=10) as r:  # noqa: S310 — the local test Worker
            return r.status, r.headers, r.read()

    st, h, body = get(f"/p/{page_id}/app.webmanifest")
    m = json.loads(body)
    assert st == 200 and h["Content-Type"].startswith("application/manifest+json")
    assert m["short_name"] == "جروويل" and m["dir"] == "rtl" and m["display"] == "standalone"
    assert m["start_url"] == f"/p/{page_id}?app=1" and m["scope"] == f"/p/{page_id}"
    assert key not in body.decode()  # the key is after # and never reaches the Worker
    m_en = json.loads(get(f"/p/{page_id}/app.webmanifest?l=en")[2])
    assert m_en["short_name"] == "Growell" and m_en["dir"] == "ltr"
    assert m["icons"][0]["src"] == "/icon.png" and m["icons"][0]["sizes"] == "384x384"

    st, h, png = get("/icon.png")
    from PIL import Image
    assert st == 200 and Image.open(io.BytesIO(png)).size == (384, 384)

    st, h, sw = get("/sw.js")
    assert st == 200 and "javascript" in h["Content-Type"]
    assert b"caches" not in sw and b"respondWith" not in sw  # it keeps nothing

    # The page's own address carries the manifest and the worker in its rules.
    st, h, _ = get(f"/p/{page_id}")
    assert "manifest-src 'self'" in h["Content-Security-Policy"] and "worker-src 'self'" in h["Content-Security-Policy"]

    # Counters: only for a page that exists, only the events it knows.
    for e in ("install", "app", "app", "bio"):
        assert po._call("POST", "/api/appstat", {"e": e, "k": "p", "i": page_id}, auth=False)[0] == 200
    # The same page opening from its icon twice the same day counts once.
    assert po._call("POST", "/api/appstat", {"e": "install", "k": "p", "i": "nopage12345"}, auth=False)[0] == 404
    assert po._call("POST", "/api/appstat", {"e": "name", "k": "p", "i": page_id}, auth=False)[0] == 400
    assert po._call("GET", "/api/appstats", auth=False)[0] == 401
    with clinic["app"].app_context():
        assert po.app_stats() == {"install": 1, "app": 1, "bio": 1}

    page = clinic["sign_in"]("boss").post("/settings/parents-online",
                                          data={"action": "app_stats"}).get_data(as_text=True)
    assert "data-app-numbers" in page
    assert len(re.findall(r"<b>1</b><span>[^<]+</span>", page)) == 3


def test_no_worker_no_numbers_and_a_calm_word(clinic):
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        assert po.app_stats() is None


# ------------------------------------------------------------ the page
def _viewer_script():
    out = subprocess.run(["node", "--input-type=module", "-e",
                          "import * as m from " + json.dumps(WORKER) + ";"
                          "const s=m.VIEWER,a=s.lastIndexOf('<script>'),b=s.lastIndexOf('</script>');"
                          "process.stdout.write(s.slice(a+8,b))"],
                         capture_output=True, text=True, timeout=60, check=True)
    return out.stdout


def test_the_page_keeps_the_fingerprint_on_the_phone(tmp_path):
    js = _viewer_script()
    f = tmp_path / "viewer.js"
    f.write_text(js, encoding="utf-8")
    subprocess.run(["node", "--check", str(f)], check=True, timeout=60)
    # A passkey on the phone itself, with the PRF secret; nothing about it is sent.
    assert "authenticatorAttachment: 'platform'" in js and "prf:" in js
    assert "userVerification: 'required'" in js
    sent = re.findall(r"fetch\('([^']+)'", js)
    assert all("bio" not in s and "prf" not in s for s in sent)
    # Not for a page that opens with a code, and not after «Not now» for 30 days.
    assert "meta.mode !== 'code'" in js and "30 * 864e5" in js
    # «Forget this phone» clears the remembered secret, the fingerprint and the key.
    assert "function forgetAll() { [SK, BK, KK, BN]" in js
    # Android's install box, the iPhone's three steps, and WhatsApp's own browser.
    assert "beforeinstallprompt" in js and "app_ios3" in js and "WhatsApp" in js
    src = open(WORKER, encoding="utf-8").read()
    assert "@media print{.appbar,#bio{display:none!important}}" in src


def test_the_worker_says_pp_8():
    from app.utils import parents_outside as po
    src = open(WORKER, encoding="utf-8").read()
    assert int(po.WORKER_VERSION.split("-")[1]) >= 8 and f"export const VERSION = '{po.WORKER_VERSION}'" in src


# ------------------------------------------------------------ the colour
def test_the_parents_page_wears_the_websites_colour_first(clinic):
    """صاحب العيادة، ٢٧ ديسمبر: «ليه طالع بلون ازرق هو مش الوان الموقع زي
    اللوجو» — the website's colour, then the clinic's accent, then none (the
    page's own default). Anything that is not a colour is never sent."""
    from app.models import Setting
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        Setting.set("site_look_colour", "")
        Setting.set("clinic_accent", "")
        assert "color" not in po.brand()
        Setting.set("clinic_accent", "#118855")
        assert po.brand()["color"] == "#118855"
        Setting.set("site_look_colour", "#07afc5")
        assert po.brand()["color"] == "#07afc5"
        Setting.set("site_look_colour", "red;}body{x")
        assert po.brand()["color"] == "#118855"
        Setting.set("clinic_accent", "#12345")
        assert "color" not in po.brand()


# ------------------------------------------------------------ an icon of its own
def _png_bytes(size, colour=(20, 90, 92)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    buf.seek(0)
    return buf


def test_an_uploaded_icon_replaces_the_one_made_from_the_logo(clinic):
    """صاحب العيادة، ٢٧ ديسمبر: the wide logo shrinks to nothing in a square,
    so the clinic can upload a ready icon. Not square → the middle; logged;
    «رجّع الأيقونة من اللوجو» puts the logo's icon back and deletes the file."""
    _logo(clinic)
    boss = clinic["sign_in"]("boss")
    boss.post("/settings/parents-online", data={
        "action": "app", "app_icon": (_png_bytes((600, 500)), "icon.png")},
        content_type="multipart/form-data")
    from app.data_home import upload_dir
    from app.models import ActivityLog, Setting
    from app.utils import parents_outside as po
    with clinic["app"].app_context():
        name = Setting.get(po.ICON_KEY)
        assert name.startswith("icon_") and os.path.isfile(os.path.join(upload_dir("clinic"), name))
        im = _png(po.brand()["icon"])
        assert im.size == (po.ICON_SIZE, po.ICON_SIZE)
        # The whole square is the uploaded teal — no white margin from the logo tile.
        assert im.getpixel((2, 2)) == (20, 90, 92) and im.getpixel((192, 192)) == (20, 90, 92)
        assert ActivityLog.query.filter_by(action="parents_online.app").count() == 1
    page = boss.get("/settings/parents-online").get_data(as_text=True)
    assert "data-app-icon-own" in page and "data-app-icon-reset" in page
    boss.post("/settings/parents-online", data={"action": "app_icon_reset"})
    with clinic["app"].app_context():
        assert not Setting.get(po.ICON_KEY)
        assert not os.path.exists(os.path.join(upload_dir("clinic"), name))
        corner = _png(po.brand()["icon"]).getpixel((2, 2))
        assert corner == (255, 255, 255)        # the logo on white again


def test_a_bad_or_tiny_icon_is_refused(clinic):
    boss = clinic["sign_in"]("boss")
    from app.models import Setting
    from app.utils import parents_outside as po
    for upload in ((_png_bytes((100, 100)), "small.png"),
                   (io.BytesIO(b"<svg></svg>"), "icon.svg"),
                   (io.BytesIO(b"not a picture"), "fake.png")):
        r = boss.post("/settings/parents-online", data={"action": "app", "app_icon": upload},
                      content_type="multipart/form-data", follow_redirects=True)
        assert "مش صورة تنفع أيقونة" in r.get_data(as_text=True)
        with clinic["app"].app_context():
            assert not Setting.get(po.ICON_KEY)


def test_the_icons_kind_comes_from_the_picture_not_its_name(clinic):
    """The stored name never carries anything from the uploaded file's name."""
    from PIL import Image
    boss = clinic["sign_in"]("boss")
    from app.models import Setting
    from app.utils import parents_outside as po
    gif = io.BytesIO()
    Image.new("RGB", (300, 300), (1, 2, 3)).save(gif, "GIF")
    gif.seek(0)
    r = boss.post("/settings/parents-online", data={"action": "app", "app_icon": (gif, "icon.png")},
                  content_type="multipart/form-data", follow_redirects=True)
    assert "مش صورة تنفع أيقونة" in r.get_data(as_text=True)
    jpg = io.BytesIO()
    Image.new("RGB", (300, 300), (1, 2, 3)).save(jpg, "JPEG")
    jpg.seek(0)
    boss.post("/settings/parents-online", data={"action": "app", "app_icon": (jpg, "../../evil.png")},
              content_type="multipart/form-data")
    with clinic["app"].app_context():
        assert re.fullmatch(r"icon_[0-9a-f]{32}\.jpg", Setting.get(po.ICON_KEY))
