"""«إدارة موقعك» — the clinic's website from inside the clinic (WEBSITE_PLAN.md).

What is held here:

* the family's «انشروا رأيي» is asked with the written comment, kept only
  with something written, under the first word of the name they typed;
* a review reaches the site only when the family agreed **and** somebody at
  the clinic pressed «اعرضه» — neither alone — and the child's name, dates and
  phone numbers are taken out of its text;
* nothing from a child's file is in what goes out;
* a video is an https link to YouTube, TikTok or Facebook; a photo is kept
  only with the parents' written consent ticked, and only a real image;
* nothing goes out until the clinic's owner set the key in clinic.env, and
  then it goes from the preview's button, with the key;
* the site's booking requests land in «طلبات المواعيد» as «الموقع», kept
  here before they are deleted there;
* the Worker refuses a caller without the key (run with Node);
* it is the program's, not one clinic's (the owner, 19 Dec 2026): in every
  copy, **off until switched on** — a clinic with no website sees no door, no
  screen and no new tick on its survey, and its survey keeps no consent.
"""
import io
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest  # noqa: E402

SITE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "outside", "site"))
KEY = "s" * 40
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
       b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01"
       b"\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def _feedback(clinic, token="tok"):
    from app.models import Feedback, Patient

    with clinic["app"].app_context():
        child = clinic["db"].session.get(Patient, clinic["ids"]["child"])
        child.full_name = "يوسف محمود"
        fb = Feedback(patient_id=child.id, token=token, status="sent")
        clinic["db"].session.add(fb)
        clinic["db"].session.commit()
        return fb.id


def _get(clinic, model, pk):
    with clinic["app"].app_context():
        return clinic["db"].session.get(model, pk)


def _switch(clinic, on):
    from app.models import Setting

    with clinic["app"].app_context():
        Setting.set("mod_enabled:website", "1" if on else "0")
        clinic["db"].session.commit()


@pytest.fixture(autouse=True)
def website_on(request):
    """Every test here is about a clinic that switched its website on — but
    the one about the clinic that did not."""
    if "clinic" in request.fixturenames and "website_off" not in request.node.name:
        _switch(request.getfixturevalue("clinic"), True)


@pytest.fixture()
def uploads(clinic, tmp_path):
    clinic["app"].config["UPLOAD_FOLDER"] = str(tmp_path)
    return tmp_path


# ------------------------------------------------------------ the consent
def test_the_family_agrees_with_the_comment_and_a_first_name_only(clinic):
    from app.models import Feedback

    _feedback(clinic, "a")
    page = clinic["app"].test_client().get("/f/a").get_data(as_text=True)
    assert "data-publish-consent" in page and 'name="publish_ok"' in page
    clinic["app"].test_client().post("/f/a", data={
        "doctor_rating": "5", "comment": "دكتورة ممتازة", "publish_ok": "1",
        "publish_name": "  منى أحمد علي "})
    with clinic["app"].app_context():
        fb = Feedback.query.filter_by(token="a").one()
        assert fb.publish_ok is True and fb.publish_name == "منى"
        assert fb.site_shown is False          # agreed, but nobody chose it yet

    # No comment, nothing to publish — the tick alone is not kept.
    _feedback(clinic, "b")
    clinic["app"].test_client().post("/f/b", data={"doctor_rating": "4",
                                                    "publish_ok": "1",
                                                    "publish_name": "منى"})
    with clinic["app"].app_context():
        fb = Feedback.query.filter_by(token="b").one()
        assert fb.publish_ok is False and fb.publish_name is None


def test_the_page_outside_carries_the_consent():
    with open(os.path.join(os.path.dirname(SITE), "survey", "api", "survey.js"), encoding="utf-8") as fh:
        assert "publish_ok|publish_name" in fh.read()
    with open(os.path.join(os.path.dirname(SITE), "survey", "survey.js"), encoding="utf-8") as fh:
        body = fh.read()
    assert "out.publish_ok = '1'" in body and "L.publish_ok" in body


# ---------------------------------------------------------- what goes out
def test_a_review_goes_only_agreed_and_shown_and_without_the_childs_name(clinic):
    from app.models import Feedback
    from app.utils import site_outside

    fid = _feedback(clinic, "c")
    clinic["app"].test_client().post("/f/c", data={
        "doctor_rating": "5", "publish_ok": "1", "publish_name": "منى",
        "comment": "يوسف اتحسن جداً، كشفنا يوم 12/11/2026 واتصلت على 01001234567"})
    boss = clinic["sign_in"]("boss")
    page = boss.get("/website/").get_data(as_text=True)
    assert f'data-site-review="{fid}"' in page and "data-review-masked" in page
    with clinic["app"].app_context():
        assert site_outside.bundle()["reviews"] == []      # agreed, not shown

    boss.post("/website/", data={"action": "review_show", "feedback_id": fid})
    with clinic["app"].app_context():
        out = site_outside.bundle()
        assert len(out["reviews"]) == 1
        review = out["reviews"][0]
        assert review["name"] == "منى" and review["stars"] == 5
        assert "يوسف" not in review["text"] and "محمود" not in review["text"]
        assert "2026" not in review["text"] and "0100" not in review["text"]
        assert "اتحسن جداً" in review["text"]
        # Nothing from the child's file anywhere in what leaves.
        flat = str(out)
        assert "يوسف" not in flat and "2025-01-01" not in flat and "P1" not in flat

    # A review the family did not agree to cannot be shown.
    nid = _feedback(clinic, "d")
    clinic["app"].test_client().post("/f/d", data={"doctor_rating": "5", "comment": "تمام"})
    assert boss.post("/website/", data={"action": "review_show",
                                        "feedback_id": nid}).status_code == 400
    assert _get(clinic, Feedback, nid).site_shown is False

    boss.post("/website/", data={"action": "review_hide", "feedback_id": fid})
    with clinic["app"].app_context():
        assert site_outside.bundle()["reviews"] == []


def test_items_videos_and_photos_follow_their_rules(clinic, uploads):
    from app.models import SiteItem
    from app.utils import site_outside

    boss = clinic["sign_in"]("boss")
    assert clinic["sign_in"]("desk").get("/website/").status_code in (302, 403)
    assert boss.get("/website/").status_code == 200

    boss.post("/website/", data={"action": "add", "kind": "service",
                                 "title_ar": "كشف أطفال", "title_en": "Check-up",
                                 "body_ar": "كشف كامل"})
    boss.post("/website/", data={"action": "add", "kind": "video", "title_ar": "فيديو",
                                 "url": "https://evil.example/watch"})
    boss.post("/website/", data={"action": "add", "kind": "video", "title_ar": "فيديو",
                                 "url": "http://www.youtube.com/watch?v=x"})
    boss.post("/website/", data={"action": "add", "kind": "video", "title_ar": "فيديو",
                                 "url": "https://www.youtube.com/watch?v=abc"})
    # No consent ticked: not kept. A file that is not an image: not kept.
    boss.post("/website/", data={"action": "add", "kind": "photo", "title_ar": "عيد ميلاد",
                                 "image": (io.BytesIO(PNG), "a.png")},
              content_type="multipart/form-data")
    boss.post("/website/", data={"action": "add", "kind": "photo", "title_ar": "صورة",
                                 "consent_ok": "1", "image": (io.BytesIO(b"<svg/>"), "a.png")},
              content_type="multipart/form-data")
    boss.post("/website/", data={"action": "add", "kind": "photo", "title_ar": "العيادة",
                                 "consent_ok": "1", "image": (io.BytesIO(PNG), "a.png")},
              content_type="multipart/form-data")
    with clinic["app"].app_context():
        kinds = sorted(i.kind for i in SiteItem.query.all())
        assert kinds == ["photo", "service", "video"]
        photo = SiteItem.query.filter_by(kind="photo").one()
        assert photo.consent_ok and photo.image.endswith(".png")
        out = site_outside.bundle()
        assert out["services"][0]["title_en"] == "Check-up"
        assert out["videos"] == [{"title_ar": "فيديو", "title_en": "",
                                  "url": "https://www.youtube.com/watch?v=abc"}]
        assert out["photos"][0]["image"].startswith("data:image/png;base64,")
        service_id = SiteItem.query.filter_by(kind="service").one().id
        photo_id = photo.id
    assert boss.get(f"/website/photo/{photo_id}").data == PNG

    boss.post("/website/", data={"action": "hide", "item_id": service_id})
    with clinic["app"].app_context():
        assert site_outside.bundle()["services"] == []


# ------------------------------------------------------------- the moves
def test_nothing_leaves_without_the_key_and_then_from_the_preview(clinic, monkeypatch):
    from app.models import Setting
    from app.utils import site_outside

    boss = clinic["sign_in"]("boss")
    boss.post("/website/", data={"action": "texts", "site_about_ar": "عيادة أطفال",
                                 "site_hours_ar": "يومياً ٥–١٠"})
    sent = []
    monkeypatch.setattr(site_outside, "_call",
                        lambda method, path, payload=None: sent.append((method, path, payload)) or {"ok": True})

    page = boss.get("/website/preview").get_data(as_text=True)
    assert "عيادة أطفال" in page and "disabled" in page
    boss.post("/website/preview")
    assert sent == []                                  # no key, nothing went

    monkeypatch.setenv("SITE_URL", "https://site.example.workers.dev")
    monkeypatch.setenv("SITE_SYNC_KEY", KEY)
    page = boss.get("/website/preview").get_data(as_text=True)
    assert "data-publish-btn" in page
    boss.post("/website/preview")
    assert [(m, p) for m, p, _ in sent] == [("PUT", "/api/site")]
    assert sent[0][2]["clinic"]["about_ar"] == "عيادة أطفال"
    assert sent[0][2]["version"] == "site-1"
    with clinic["app"].app_context():
        assert Setting.get(site_outside.PUBLISHED_KEY)
    # The key is in clinic.env only — never kept in the database.
    with clinic["app"].app_context():
        from app.models import ActivityLog
        assert not Setting.query.filter(Setting.value.contains(KEY)).count()
        assert not ActivityLog.query.filter(ActivityLog.detail.contains(KEY)).count()


def test_the_sites_bookings_land_in_the_queue_as_the_website(clinic, monkeypatch):
    from app.models import BookingRequest
    from app.utils import site_outside

    monkeypatch.setenv("SITE_URL", "https://site.example.workers.dev")
    monkeypatch.setenv("SITE_SYNC_KEY", KEY)
    waiting = [{"id": "a" * 24, "name": "أم علي", "phone": "01001234567",
                "wanted_date": "2026-12-30", "message": "كشف"},
               {"id": "b" * 24, "name": "", "phone": ""},          # nobody
               {"id": "not-an-id", "name": "x", "phone": "01001234567"}]
    calls = []

    def fake(method, path, payload=None):
        calls.append((method, path, payload))
        return {"ok": True, "bookings": waiting} if path == "/api/bookings" else {"ok": True}

    monkeypatch.setattr(site_outside, "_call", fake)
    boss = clinic["sign_in"]("boss")
    boss.post("/website/", data={"action": "pull"})
    with clinic["app"].app_context():
        rows = BookingRequest.query.all()
        assert len(rows) == 1
        assert rows[0].source == "website" and rows[0].contact_phone == "01001234567"
        assert str(rows[0].wanted_date) == "2026-12-30"
    # Kept here, then deleted there — the one without a name too.
    assert calls[-1] == ("POST", "/api/bookings/done", {"ids": ["a" * 24, "b" * 24]})
    page = boss.get("/appointments/requests").get_data(as_text=True)
    assert 'data-source="website"' in page


def test_a_wrong_key_says_so_calmly(clinic, monkeypatch):
    from app.utils import site_outside

    monkeypatch.setenv("SITE_URL", "https://site.example.workers.dev")
    monkeypatch.setenv("SITE_SYNC_KEY", KEY)

    def refuse(method, path, payload=None):
        raise site_outside.SiteError("key_mismatch")

    monkeypatch.setattr(site_outside, "_call", refuse)
    page = clinic["sign_in"]("boss").post("/website/preview", follow_redirects=True).get_data(as_text=True)
    assert "المفتاح اللي في clinic.env مش هو اللي على الموقع" in page


def test_the_program_calls_the_worker_by_a_name_of_its_own(clinic, monkeypatch):
    """Cloudflare turns away Python's default name («Python-urllib/3.x») with
    «error code: 1010» before the Worker runs: on Dr. Ahmed's copy, 27 Dec,
    «انشر على الموقع» said "the site does not answer" for that alone."""
    import json
    import urllib.request

    from app.utils import site_outside

    monkeypatch.setenv("SITE_URL", "https://site.example.workers.dev")
    monkeypatch.setenv("SITE_SYNC_KEY", KEY)
    seen = {}

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"ok": true}'

    def opened(req, timeout=None):
        seen.update(url=req.full_url, ua=req.get_header("User-agent"),
                    auth=req.get_header("Authorization"), body=json.loads(req.data))
        return Reply()

    monkeypatch.setattr(urllib.request, "urlopen", opened)
    assert site_outside._call("PUT", "/api/site", {"a": 1}) == {"ok": True}
    assert seen == {"url": "https://site.example.workers.dev/api/site", "ua": "PediaPro",
                    "auth": "Bearer " + KEY, "body": {"a": 1}}
    assert "python" not in seen["ua"].lower()


# -------------------------------------------------------------- the Worker
@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_worker_with_an_in_memory_store():
    out = subprocess.run(["node", os.path.join(SITE, "test", "worker.test.mjs")],
                         cwd=SITE, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "site worker: ok" in out.stdout


# ------------------------------------- a clinic without a website (19 Dec)
def test_website_off_by_default_and_nothing_of_it_shows(clinic):
    from app.models import Feedback, Setting
    from app.utils.facility import module_enabled
    from app.utils import survey_outside

    with clinic["app"].test_request_context("/"):
        assert Setting.get("mod_enabled:website") is None
        assert module_enabled("website") is False        # never switched on
        assert "publish_ok" not in survey_outside._labels("ar")
    boss = clinic["sign_in"]("boss")
    assert boss.get("/website/").status_code == 404
    assert 'href="/website/"' not in boss.get("/settings/doors").get_data(as_text=True)

    _feedback(clinic, "off")
    page = clinic["app"].test_client().get("/f/off").get_data(as_text=True)
    assert "data-publish-consent" not in page and 'name="publish_ok"' not in page
    # Even a hand-made post keeps no consent while the website is off.
    clinic["app"].test_client().post("/f/off", data={
        "doctor_rating": "5", "comment": "ممتاز", "publish_ok": "1", "publish_name": "منى"})
    with clinic["app"].app_context():
        fb = Feedback.query.filter_by(token="off").one()
        assert fb.comment == "ممتاز" and fb.publish_ok is False and fb.publish_name is None

    # Switched on, the door and the screen are there.
    _switch(clinic, True)
    assert boss.get("/website/").status_code == 200
    assert 'href="/website/"' in boss.get("/settings/doors").get_data(as_text=True)
