"""«الأهل أونلاين» أ-٠ (PARENTS_ONLINE_PLAN.md): the sealing and the Worker.

The program seals a child's page here (``app/utils/parents_crypto.py``) and
the parents' phone opens it with the Worker's own page script
(``outside/parents/worker.js``). These tests seal in Python and open in Node
with that very script, so the two halves can never drift apart.
"""
import re
import json
import os
import shutil
import subprocess
import time

import pytest

from app.utils import parents_crypto as pc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "outside", "parents")

PAYLOAD = {"name": "يوسف أحمد", "updated": "2026-12-15",
           "cards": [{"label": "الزيارات", "value": "7"}],
           "sections": [{"title": "التطعيمات", "rows": [["الخماسي", "2026-10-01"]]}]}
DOB = "2024-03-07"
FATHER, MOTHER = "01012345678", "01298765432"


def _sealed(**kw):
    page_id, key = pc.new_page_id(), pc.new_link_key()
    rec = pc.seal(page_id, key, PAYLOAD,
                  [pc.secret_for(DOB, FATHER), pc.secret_for(DOB, MOTHER)],
                  exp=int(time.time()) + 86400,
                  hints=[pc.hint_for(FATHER, "father"), pc.hint_for(MOTHER, "mother")], **kw)
    return page_id, key, rec


def test_each_registered_number_opens_the_page_and_nothing_else_does():
    page_id, key, rec = _sealed()
    assert pc.unseal(rec, page_id, key, pc.secret_for(DOB, FATHER)) == PAYLOAD
    assert pc.unseal(rec, page_id, key, pc.secret_for(DOB, MOTHER)) == PAYLOAD
    with pytest.raises(pc.Tampered):
        pc.unseal(rec, page_id, key, pc.secret_for("2024-03-08", FATHER))
    with pytest.raises(pc.Tampered):
        pc.unseal(rec, page_id, pc.new_link_key(), pc.secret_for(DOB, FATHER))


def test_one_changed_byte_is_caught():
    import base64
    page_id, key, rec = _sealed()
    ct = bytearray(base64.b64decode(rec["ct"]))
    ct[5] ^= 1
    with pytest.raises(pc.Tampered):
        pc.unseal({**rec, "ct": base64.b64encode(bytes(ct)).decode()}, page_id, key,
                  pc.secret_for(DOB, FATHER))
    with pytest.raises(pc.Tampered):
        pc.unseal(rec, "another-page-id", key, pc.secret_for(DOB, FATHER))


def test_nothing_personal_leaves_in_the_clear():
    """What goes to Cloudflare: the salt, the rounds, the expiry, the sealed
    content, the wraps, and per number its relation and first three digits.
    No name, no full number, no last four, no date of birth."""
    page_id, key, rec = _sealed()
    body = json.dumps(rec, ensure_ascii=False)
    for plain in ("يوسف", "التطعيمات", DOB, FATHER, MOTHER, "12345678", key):
        assert plain not in body, plain
    # Four digits are looked for outside the random parts only: the salt,
    # the nonce, the sealed content, the wraps and the expiry are random
    # bytes or a timestamp, and «5678» turns up in a random hex string about
    # once in five hundred runs — that is chance, not the number leaking.
    clear = {k: v for k, v in rec.items() if k not in ("salt", "nonce", "ct", "wraps", "exp")}
    clear_body = json.dumps(clear, ensure_ascii=False)
    for plain in ("2024", "5678", "5432"):
        assert plain not in clear_body, plain
    for w in rec["wraps"]:
        assert set(w) == {"check", "w"}
    assert rec["hint"] == [{"r": "father", "d": "010"}, {"r": "mother", "d": "012"}]
    assert set(rec) == {"v", "mode", "salt", "it", "nonce", "ct", "wraps", "exp", "hint"}
    assert rec["it"] >= pc.MIN_ITERATIONS


def test_the_secret_is_the_date_and_the_last_four_in_any_digits():
    assert pc.secret_for(DOB, "٠١٠١٢٣٤٥٦٧٨") == "2024-03-07|5678"
    assert pc.code_secret("١٢٣٤٥٦") == "code:123456"
    with pytest.raises(ValueError):
        pc.secret_for(DOB, "12")
    with pytest.raises(ValueError):
        pc.seal("abcdefgh12", "nothex", PAYLOAD, ["x"], exp=1)
    # Two numbers that start the same: the page shows the relation only (the
    # Worker keeps the digits; the page leaves them out when they repeat).
    assert pc.hint_for("01011112222", "uncle") == {"r": "other", "d": "010"}


def test_no_key_and_no_clinic_name_in_the_worker():
    src = open(os.path.join(PAGE, "worker.js"), encoding="utf-8").read()
    assert "UPLOAD_TOKEN" in src
    for leftover in ("الإسكندرية", "Alexandria", "APC", "js-sha3", "shake256", "خفاجة"):
        assert leftover not in src, leftover
    ignored = open(os.path.join(PAGE, ".gitignore"), encoding="utf-8").read()
    assert "wrangler.toml" in ignored.split() and ".dev.vars" in ignored.split()
    tpl = open(os.path.join(PAGE, "wrangler.toml.template"), encoding="utf-8").read()
    assert 'binding = "CERTS"' in tpl and "UPLOAD_TOKEN" not in tpl.split("#")[0]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_sealed_here_opens_with_the_pages_own_script(tmp_path):
    page_id, key, rec = _sealed()
    fixture = tmp_path / "fixture.json"
    fixture.write_text(json.dumps({
        "id": page_id, "key": key, "record": rec, "payload": PAYLOAD,
        "secrets": [pc.secret_for(DOB, FATHER), pc.secret_for(DOB, MOTHER)],
        "wrong": pc.secret_for(DOB, "01000000000")}, ensure_ascii=False), encoding="utf-8")
    out = subprocess.run(["node", os.path.join(PAGE, "test", "worker.test.mjs")],
                         capture_output=True, text=True, timeout=120,
                         env={**os.environ, "PP_FIXTURE": str(fixture)})
    assert out.returncode == 0, out.stdout + out.stderr
    assert re.search(r"^(\d+) passed$", out.stdout, re.M) and int(re.search(r"^(\d+) passed$", out.stdout, re.M).group(1)) >= 17, out.stdout   # 17 or more


@pytest.fixture
def local_worker(monkeypatch):
    """The Worker running on this computer (``test/serve.mjs``)."""
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    import socket
    from app.utils import parents_outside as po
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    token = "t" * 32
    proc = subprocess.Popen(["node", os.path.join(PAGE, "test", "serve.mjs")],
                            env={**os.environ, "PP_TOKEN": token, "PP_PORT": str(port)},
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        assert "READY" in proc.stdout.readline()
        monkeypatch.setenv(po.ENV_KEY, token)
        monkeypatch.setenv(po.ENV_URL, "https://example.invalid")
        monkeypatch.setattr(po, "base_url", lambda: f"http://127.0.0.1:{port}")
        yield po, port
    finally:
        proc.kill()
        proc.wait(timeout=10)


def test_the_programs_try_page_goes_up_and_opens_back(local_worker):
    po, port = local_worker
    assert po.configured()
    res = po.try_page()
    assert res["version"] == po.WORKER_VERSION and not res["outdated"]
    assert res["link"].startswith(f"http://127.0.0.1:{port}/p/{res['page_id']}?s=try#")
    assert len(res["link"].split("#")[1]) == 32


def test_a_wrong_key_is_named_not_a_crash(local_worker, monkeypatch):
    po, _ = local_worker
    monkeypatch.setenv(po.ENV_KEY, "w" * 32)
    with pytest.raises(po.OutsideError, match="key_mismatch"):
        po.ping()


def test_no_page_address_means_not_configured(monkeypatch):
    from app.utils import parents_outside as po
    monkeypatch.setenv(po.ENV_URL, "http://plain.example")
    monkeypatch.setenv(po.ENV_KEY, "k" * 32)
    assert not po.configured()  # https only
    monkeypatch.setenv(po.ENV_URL, "https://x.workers.dev")
    monkeypatch.setenv(po.ENV_KEY, "short")
    assert not po.configured()


def test_the_program_knows_which_worker_it_ships():
    import re
    from app.utils import parents_outside as po
    src = open(os.path.join(PAGE, "worker.js"), encoding="utf-8").read()
    assert re.search(r"export const VERSION = '([^']+)'", src).group(1) == po.WORKER_VERSION
