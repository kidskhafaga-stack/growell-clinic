"""The parents' page outside the clinic — the program's side (PARENTS_ONLINE_PLAN).

Same idea as ``survey_outside.py``: the program stays on the clinic's own
network, and one small thing lives outside — here a Cloudflare Worker
(``outside/parents``) on the clinic's own Cloudflare account. **Nothing
comes into the clinic from outside**: the program uploads sealed pages and,
in later stages, pulls requests and ratings.

The keys are in ``clinic.env``, never in the database or the code:

    PARENTS_PAGE_URL=https://<name>.<account>.workers.dev
    PARENTS_SYNC_KEY=<the same long random key set on Cloudflare as UPLOAD_TOKEN>

Stage أ-٠ is the connection and a test page (``flask --app run parents-try``).
A failure outside is reported calmly, never as «the server is down»
(PARENTS_ONLINE_PLAN §8).
"""
import json
import os
import time
import urllib.error
import urllib.request

from app.utils import parents_crypto as pc

ENV_URL = "PARENTS_PAGE_URL"
ENV_KEY = "PARENTS_SYNC_KEY"
MIN_KEY = 24
TIMEOUT = 20
#: The Worker this program ships (``outside/parents/worker.js``: ``VERSION``).
WORKER_VERSION = "pp-1"

#: The made-up child of the test page: nobody's real data.
TRY_DOB = "2020-01-01"
TRY_PHONE = "01000001234"


def base_url():
    url = (os.environ.get(ENV_URL) or "").strip().rstrip("/")
    return url if url.startswith("https://") else None


def key():
    value = (os.environ.get(ENV_KEY) or "").strip()
    return value if len(value) >= MIN_KEY else None


def configured():
    return bool(base_url() and key())


class OutsideError(RuntimeError):
    """The page outside did not answer as expected; ``str()`` says what to fix."""


def _call(method, path, body=None, auth=True):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": "PediaPro"}
    if auth:
        headers["Authorization"] = f"Bearer {key()}"
    req = urllib.request.Request(f"{base_url()}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:  # noqa: S310 — https only, TLS verified
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8") or "{}")
        except ValueError:
            payload = {}
        return exc.code, payload


def ping(retries=3, wait=7):
    """``/api/ping``. A Worker just deployed can answer 404 for its first
    twenty seconds or so, so a 404 is tried again before it is believed."""
    last = None
    for attempt in range(retries):
        try:
            status, data = _call("GET", "/api/ping")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise OutsideError(f"no_answer: {exc}") from exc
        if status == 200 and data.get("ok"):
            if not data.get("kv"):
                raise OutsideError("kv_missing")
            return data
        last = status
        if status == 401:
            raise OutsideError("key_mismatch")
        if attempt + 1 < retries:
            time.sleep(wait)
    raise OutsideError(f"not_the_parents_worker ({last})")


def try_page(keep_days=1):
    """Upload a made-up child's page, open it back the way a phone would,
    and return its link — for the IT person to open on a phone. Nothing in
    it is anyone's real data."""
    info = ping()
    page_id, link_key = pc.new_page_id(), pc.new_link_key()
    payload = {"name": "طفل تجربة · Test child", "updated": time.strftime("%Y-%m-%d"),
               "cards": [{"label": "تجربة", "label_en": "Test", "value": "✓"}],
               "sections": [{"title": "صفحة تجربة", "title_en": "Test page",
                             "rows": [["الاتصال", "شغال"]], "rows_en": [["Connection", "working"]],
                             "note": "دي صفحة تجربة من البرنامج، ومفيهاش بيانات حد.",
                             "note_en": "A test page from the program, with nobody's data."}]}
    secret = pc.secret_for(TRY_DOB, TRY_PHONE)
    rec = pc.seal(page_id, link_key, payload, [secret], exp=int(time.time()) + 86400 * keep_days,
                  hints=[pc.hint_for(TRY_PHONE, "mother")])
    status, data = _call("PUT", f"/api/p/{page_id}", rec)
    if status != 200:
        raise OutsideError(f"upload_refused ({status} {data.get('error', '')})")
    status, meta = _call("GET", f"/api/p/{page_id}/meta", auth=False)
    if status != 200:
        raise OutsideError(f"meta ({status})")
    check = pc.check_for({**rec, **meta}, page_id, link_key, secret)
    status, opened = _call("POST", f"/api/p/{page_id}/open", {"check": check, "again": 1}, auth=False)
    if status != 200:
        raise OutsideError(f"open ({status} {opened.get('error', '')})")
    back = pc.unseal({**rec, **opened, "wraps": [{"check": check, "w": opened["w"]}]},
                     page_id, link_key, secret)
    if back != payload:
        raise OutsideError("round_trip_differs")
    return {"version": info.get("version"), "outdated": info.get("version") != WORKER_VERSION,
            "link": f"{base_url()}/p/{page_id}?s=try#{link_key}", "page_id": page_id,
            "dob": TRY_DOB, "last4": TRY_PHONE[-4:]}
