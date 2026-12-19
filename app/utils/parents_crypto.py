"""Sealing a page for the parents' page outside the clinic (PARENTS_ONLINE_PLAN §5).

The page lives on the clinic's own Cloudflare Worker (``outside/parents``).
Cloudflare keeps the sealed page and never sees what is in it:

* **The link key** is the part of the link after ``#`` — a browser never
  sends it to the server. 16 random bytes, written as 32 hex digits.
* **The family's secret** is the child's date of birth and the last four
  digits of one of the family's registered mobiles (``2024-03-07|4321``), or
  a six-digit code (``code:123456``). It is stretched with PBKDF2-SHA512
  (``ITERATIONS`` rounds — OWASP's figure for it — and a fresh salt per page) — the secret is small, so
  being slow is what protects it if someone ever holds both the stored page
  and its link.
* **Both are needed.** HKDF over ``link key ‖ stretched secret`` gives two
  keys: one unwraps the page's content key, the other is the ``check`` the
  Worker compares to count wrong tries and lock the page. The check is
  computed in the browser from the same two things, so the secret itself
  never travels — not to Cloudflare, not anywhere.
* **One wrap per secret.** The content is sealed once with a random content
  key (AES-256-GCM, the page id as associated data); each mobile gets its own
  wrap of that key, so the father opens with his number and the mother with
  hers and neither needs the other's. The wraps are shuffled, so their order
  does not say whose is whose.

The reference this replaces (the vaccination unit's program) used a hand-made
SHAKE-256 stream with an HMAC, a single SHA-256 of the secret and an unsalted
check; none of that is carried over. The browser half is ``ppDerive`` /
``ppDecrypt`` in ``outside/parents/worker.js`` and must match this file
exactly — ``tests/test_the_parents_page_outside.py`` seals here and opens
there.
"""
import base64
import hashlib
import json
import os
import re
import secrets

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

VERSION = 1
#: PBKDF2-SHA512 rounds for a new page (OWASP's figure for SHA-512). The
#: Worker refuses fewer than ``MIN_ITERATIONS``, so a page can never be
#: sealed weaker by mistake.
ITERATIONS = 210_000
MIN_ITERATIONS = 200_000
#: The salt of HKDF, the same on both sides.
_HKDF_SALT = b"pediapro-parents-v1"
#: What may be said about a number on the sign-in page (PARENTS_ONLINE_PLAN
#: §3-ج): who it belongs to, and its first three digits — never the last four.
RELATIONS = ("father", "mother", "guardian", "self", "other")
KINDS = ("p", "f", "c", "rx", "r")
#: Wraps one page may carry — the Worker refuses more. A family page has one
#: per (child's date of birth, number) (أ-٤).
MAX_WRAPS = 32


class Tampered(ValueError):
    """The sealed page does not open: wrong secret, or changed on the way."""


def new_link_key() -> str:
    return secrets.token_hex(16)


def new_page_id() -> str:
    return secrets.token_urlsafe(12)


def digits(text) -> str:
    """Western digits only, from Arabic-Indic or Persian ones too."""
    s = str(text or "")
    s = s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    return re.sub(r"[^0-9]", "", s)


def secret_for(dob, phone) -> str:
    """The secret for one registered number: ``YYYY-MM-DD|last4``."""
    d = dob.isoformat() if hasattr(dob, "isoformat") else str(dob)
    last4 = digits(phone)[-4:]
    if len(last4) != 4:
        raise ValueError("phone_too_short")
    return f"{d[:10]}|{last4}"


def code_secret(code) -> str:
    c = digits(code)
    if len(c) != 6:
        raise ValueError("code_not_six_digits")
    return f"code:{c}"


def hint_for(phone, relation) -> dict:
    """What the sign-in page may show for a number: its relation and first
    three digits (``010``). The last four are part of the secret."""
    rel = relation if relation in RELATIONS else "other"
    return {"r": rel, "d": digits(phone)[:3]}


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"), validate=True)


def _derive(page_id: str, link_key: str, secret: str, salt: bytes, iterations: int):
    stretched = hashlib.pbkdf2_hmac("sha512", secret.encode("utf-8"), salt, iterations, 32)
    ikm = bytes.fromhex(link_key) + stretched

    def hkdf(label):
        return HKDF(algorithm=hashes.SHA256(), length=32, salt=_HKDF_SALT,
                    info=f"pediapro-parents/{label}/{page_id}".encode("utf-8")).derive(ikm)
    return hkdf("wrap"), hkdf("check").hex()


def _check_link_key(link_key: str):
    if not re.fullmatch(r"[0-9a-f]{32}", link_key or ""):
        raise ValueError("bad_link_key")


def seal(page_id: str, link_key: str, payload: dict, secrets_list, *, exp: int,
         hints=(), mode="dob_phone", iterations=ITERATIONS) -> dict:
    """The body the program uploads (``PUT /api/<kind>/<id>``): everything in
    it is either sealed or meant to be seen (the salt, the rounds, the hints,
    the expiry)."""
    _check_link_key(link_key)
    wanted = list(dict.fromkeys(s for s in secrets_list if s))
    if not wanted:
        raise ValueError("no_secret")
    if len(wanted) > MAX_WRAPS:
        raise ValueError("too_many_secrets")
    salt = os.urandom(16)
    content_key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    plain = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ct = AESGCM(content_key).encrypt(nonce, plain, page_id.encode("utf-8"))
    wraps = []
    for secret in wanted:
        kek, check = _derive(page_id, link_key, secret, salt, iterations)
        wn = os.urandom(12)
        wrapped = wn + AESGCM(kek).encrypt(wn, content_key, page_id.encode("utf-8"))
        wraps.append({"check": check, "w": _b64(wrapped)})
    secrets.SystemRandom().shuffle(wraps)
    return {"v": VERSION, "mode": mode, "salt": _b64(salt), "it": iterations,
            "nonce": _b64(nonce), "ct": _b64(ct), "wraps": wraps,
            "exp": int(exp), "hint": [h for h in hints if h][:6]}


def check_for(record: dict, page_id: str, link_key: str, secret: str) -> str:
    """The check a browser would send for this secret."""
    _check_link_key(link_key)
    return _derive(page_id, link_key, secret, _unb64(record["salt"]), int(record["it"]))[1]


def unseal(record: dict, page_id: str, link_key: str, secret: str) -> dict:
    """Open a sealed page the way the browser does — for the connection test
    and the tests. Raises :class:`Tampered` when it does not open."""
    _check_link_key(link_key)
    kek, check = _derive(page_id, link_key, secret, _unb64(record["salt"]), int(record["it"]))
    wrap = next((w for w in record.get("wraps") or [] if w.get("check") == check), None)
    if wrap is None:
        raise Tampered("wrong_secret")
    aad = page_id.encode("utf-8")
    try:
        raw = _unb64(wrap["w"])
        content_key = AESGCM(kek).decrypt(raw[:12], raw[12:], aad)
        plain = AESGCM(content_key).decrypt(_unb64(record["nonce"]), _unb64(record["ct"]), aad)
    except Exception as exc:  # noqa: BLE001 — any failure here is «it was changed»
        raise Tampered("changed") from exc
    return json.loads(plain.decode("utf-8"))
