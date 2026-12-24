"""A «back to» address from a form or a link, kept only when it is a page of
this program.

Several screens send the person back where they came from with a ``next`` or
``back`` field. That field is typed by whoever sends the request, so it must
never take them to another site. The old check — starts with ``/`` and not
with ``//`` — let ``/\\evil.example/`` through: browsers read a backslash as a
slash, so that is ``//evil.example/``, another site (an open redirect).

``same_site_path`` is the one check every such screen uses. It accepts only a
path on this site:

* it starts with exactly one ``/``;
* it has no backslash and no control character (tabs and newlines are
  dropped by browsers, which can turn ``/\\t/evil`` into ``//evil``);
* ``urlsplit`` finds no scheme and no host in it;
* the same holds once percent-escapes are undone, so ``/%5Cevil.example`` is
  refused too, whatever reads it on the way.

Anything else gives ``None``, and the caller falls back to its own page.
"""
from urllib.parse import unquote, urlsplit


def _is_local(path):
    if not path.startswith("/") or path.startswith("//"):
        return False
    if "\\" in path:
        return False
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in path):
        return False
    try:
        parts = urlsplit(path)
    except ValueError:
        return False
    return not parts.scheme and not parts.netloc


def same_site_path(raw):
    """``raw`` stripped, when it is a path on this site; otherwise ``None``."""
    if not isinstance(raw, str):
        return None
    raw = raw.strip()
    if not raw or not _is_local(raw):
        return None
    if not _is_local(unquote(raw)):
        return None
    return raw
