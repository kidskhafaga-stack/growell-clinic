"""Backups — the database *and* the files it points at.

Snapshots are taken with SQLite's online backup API, so they are consistent
even while the app is running (WAL included). Files live under
``instance/backups`` next to the database itself.

**Photos used to be lost.** A backup was the ``.db`` file alone, but a photo is
not in the database — the row only stores its filename, and the picture itself
sits in ``static/uploads``. Restoring gave you every record back with a broken
image beside it: patient photos, staff avatars, the clinic logo, doctors'
signatures and stamps, prescriptions' letterheads, attached documents.

So a backup is now a ``.zip`` holding the database and those files together.
Older ``.db`` snapshots still restore exactly as before — they are simply
missing the pictures they never contained.

**And that archive is every patient the clinic has ever seen.** Names, phone
numbers, diagnoses, prescriptions, the photographs. A backup's whole job is to
leave the building — onto a flash drive, into a cloud folder, sent to whoever
keeps the spare copy — and until it was encrypted, any of those journeys
handed the lot to whoever picked it up.

So when a passphrase is set, the archive is written as **AES-256 (WinZip)**,
which 7-Zip and every other archiver can open. That matters more than a
neater format of our own: a backup you can only restore by having this
program working is a backup that fails you on the day the computer doesn't.

Two things this does *not* do, said plainly:

* **The file names inside stay readable.** WinZip AES encrypts contents, not
  the directory. Someone with the archive learns that it holds a database and
  some upload paths — the paths are random ids, so this is close to nothing,
  but it is not nothing.
* **It does not protect the clinic's own computer.** The passphrase lives in
  ``clinic.env`` on that machine, because unattended nightly backups cannot
  stop and ask for it. Anyone with the PC has both. What it protects is the
  copy that left — which is the way this data actually escapes.
"""
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from contextlib import closing
from datetime import datetime, timedelta

import pyzipper
from flask import current_app

_NAME_RE = re.compile(r"^backup-\d{8}-\d{6}(-[a-z_]+)?\.(db|zip)$")

# Where the database's filenames actually resolve to on disk. Everything a row
# can point at lives under one of these.
UPLOAD_DIRS = ["users", "patients", "clinic", "crm", "patient_docs",
               "drug_media"]
# The database's name inside the archive.
DB_ENTRY = "database.db"
FILES_PREFIX = "uploads/"
# What this archive is, written beside the database. A backup that does not
# say where it came from is a backup you restore by guessing — which is the
# gap behind "I restored a backup and got a load of problems".
MANIFEST_ENTRY = "manifest.json"
# What the last check of an archive found, kept beside it rather than in the
# database: a restore replaces the database, and the record of which copies
# are sound must not be replaced with it.
CHECK_SUFFIX = ".check.json"
# Counted in a checked copy and shown beside it, so a person can see the copy
# holds the clinic they expect — a sound file holding last year's clinic, or
# an empty one, is not the copy they think it is.
COUNTED_TABLES = ("patients", "visits", "invoices")


def db_path():
    """Filesystem path of the SQLite database (None for non-file DBs)."""
    uri = current_app.config.get("SQLALCHEMY_DATABASE_URI", "")
    if not uri.startswith("sqlite:///") or uri.endswith(":memory:"):
        return None
    path = uri[len("sqlite:///"):]
    if not os.path.isabs(path):
        path = os.path.join(current_app.instance_path, path)
    return path


def backup_dir():
    d = os.path.join(current_app.instance_path, "backups")
    os.makedirs(d, exist_ok=True)
    return d


def uploads_root():
    """The folder holding every uploaded file — in the clinic's data folder
    (``app/data_home``)."""
    from app.data_home import uploads_root as _root

    return _root()


def _upload_dir(folder):
    """One kind's folder — where its files really are, even before they
    moved out of the program (``app/data_home.upload_dir``)."""
    from app.data_home import upload_dir

    return upload_dir(folder)


def backup_password():
    """The passphrase this install writes backups with, or None.

    Kept out of the database on purpose. A key stored beside the thing it
    locks is decoration — anyone who took the database would have taken the
    passphrase with it.
    """
    try:
        configured = (current_app.config.get("BACKUP_PASSWORD") or "").strip()
    except RuntimeError:      # outside an app context
        configured = ""
    return configured or (os.environ.get("BACKUP_PASSWORD") or "").strip() or None


def is_encrypted(path):
    """Whether an archive's contents need a passphrase."""
    if not path or not path.endswith(".zip"):
        return False
    try:
        with zipfile.ZipFile(path) as zf:
            return any(info.flag_bits & 0x1 for info in zf.infolist())
    except Exception:  # noqa: BLE001 - a damaged archive is not "encrypted"
        return False


def _zip_writer(dest, password):
    if not password:
        return zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED)
    zf = pyzipper.AESZipFile(dest, "w", compression=pyzipper.ZIP_DEFLATED,
                             encryption=pyzipper.WZ_AES)
    zf.setpassword(password.encode("utf-8"))
    return zf


def _zip_reader(path, password=None):
    """Open an archive, encrypted or not. ``AESZipFile`` reads plain zips too,
    so there is one reader rather than two paths that can drift apart."""
    zf = pyzipper.AESZipFile(path)
    if password:
        zf.setpassword(password.encode("utf-8"))
    return zf


def _snapshot_db(dest):
    """A consistent copy of the live database at ``dest``."""
    src = db_path()
    if not src or not os.path.isfile(src):
        raise RuntimeError("database file not found")
    with sqlite3.connect(src) as source, sqlite3.connect(dest) as target:
        source.backup(target)


def _include_files():
    """Whether this clinic wants its pictures inside the snapshot."""
    try:
        from app.models import Setting
        return Setting.get("backup_include_files", "1") != "0"
    except Exception:  # noqa: BLE001 - before the settings table exists
        return True


def create_backup(reason="manual", kind=None):
    """Take a consistent snapshot; returns the created filename.

    ``kind`` is ``"full"`` (database + every uploaded file) or ``"db"``
    (database only). Default: whatever ``backup_include_files`` says, so
    existing callers keep behaving exactly as before.

    **Why there are two.** The two halves have different natures. The database
    is megabytes and changes every minute — every patient, every payment, every
    dose. The uploads are gigabytes and are effectively append-only: a photo
    taken today is never edited again. Putting them in one archive means
    copying gigabytes daily to capture megabytes of change, which does not just
    cost time — it makes the daily backup expensive, so people take it less
    often, and the daily backup is the one that saves you.

    **And the trap that comes with splitting them.** A database from Tuesday
    and a files archive from Friday are not a matched pair, and worse, a clinic
    taking only the quick one can believe it is covered for months. That is why
    :func:`last_full_backup` exists and the screen shows its age: a database
    restored beside pictures that were never backed up is the *original*
    failure this module was written to fix, arriving by a new road.
    """
    reason = re.sub(r"[^a-z_]", "", (reason or "manual").lower()) or "manual"
    with_files = _include_files() if kind is None else (kind == "full")
    name = f"backup-{datetime.now():%Y%m%d-%H%M%S}-{reason}.zip"
    dest = os.path.join(backup_dir(), name)

    tmp_db = os.path.join(tempfile.mkdtemp(prefix="gc-backup-"), DB_ENTRY)
    try:
        _snapshot_db(tmp_db)
        uploads = list(_upload_files()) if with_files else []
        manifest = _manifest_for("full" if with_files else "db")
        # How many files went in, so a check can tell an archive that holds
        # them all from one that lost some on the way.
        manifest["files"] = len(uploads)
        with _zip_writer(dest, backup_password()) as zf:
            zf.write(tmp_db, DB_ENTRY)
            zf.writestr(MANIFEST_ENTRY, json.dumps(manifest, indent=2))
            for rel, path in uploads:
                zf.write(path, FILES_PREFIX + rel)
    except Exception:
        if os.path.isfile(dest):
            os.remove(dest)
        raise
    finally:
        shutil.rmtree(os.path.dirname(tmp_db), ignore_errors=True)
    # Read back at once. A copy is only a backup once it has been opened and
    # found whole; until this, a clinic learned that on the day it restored.
    verify_backup(name)
    return name


def _upload_files():
    """``(relative_path, absolute_path)`` for every uploaded file."""
    for folder in UPLOAD_DIRS:
        base = _upload_dir(folder)
        if not os.path.isdir(base):
            continue
        for dirpath, _dirs, files in os.walk(base):
            for fn in files:
                path = os.path.join(dirpath, fn)
                rel = os.path.relpath(path, base).replace(os.sep, "/")
                yield f"{folder}/{rel}", path


def list_backups():
    """Existing backups, newest first.

    ``[{name, size, created, has_files, kind, encrypted}]`` — the lock is read
    from each archive rather than from its name, because a name can be changed
    by anyone who can rename a file and a clinic must not be told a snapshot is
    protected when it isn't.
    """
    out = []
    for fn in os.listdir(backup_dir()):
        if not _NAME_RE.match(fn):
            continue
        path = os.path.join(backup_dir(), fn)
        st = os.stat(path)
        # The version is read from inside, not guessed from the filename: it
        # is what tells somebody, before they click restore, that this one is
        # from before the change they are trying to undo.
        info = read_manifest(fn)
        files = _counts_files(path)
        out.append({"name": fn, "size": st.st_size,
                    "created": datetime.fromtimestamp(st.st_mtime),
                    "has_files": files,
                    "kind": _kind_from(info, files),
                    "encrypted": is_encrypted(path),
                    "app_version": info.get("app_version"),
                    "generation": info.get("schema_generation"),
                    "check": read_check(fn)})
    out.sort(key=lambda b: b["name"], reverse=True)
    return out


def last_backup_at():
    """When the newest snapshot was taken, or None if there has never been one.

    Deliberately not :func:`list_backups` — that one opens every archive to
    read its manifest, which is right on the backup screen and wrong on a page
    that only wants a date. This is a directory listing and a stat.
    """
    newest = None
    try:
        entries = os.listdir(backup_dir())
    except OSError:                 # noqa: BLE001 — a fact never breaks a page
        return None
    for fn in entries:
        if not _NAME_RE.match(fn):
            continue
        try:
            when = datetime.fromtimestamp(
                os.stat(os.path.join(backup_dir(), fn)).st_mtime)
        except OSError:
            continue
        if newest is None or when > newest:
            newest = when
    return newest


def _counts_files(path):
    """How many uploaded files this snapshot carries (0 for a bare ``.db``)."""
    if not path.endswith(".zip"):
        return 0
    try:
        with zipfile.ZipFile(path) as zf:
            return sum(1 for n in zf.namelist() if n.startswith(FILES_PREFIX))
    except Exception:  # noqa: BLE001 - a damaged archive must not break the list
        return 0


def backup_path(name):
    """Absolute path for a known backup name (validated), else None."""
    if not _NAME_RE.match(name or ""):
        return None
    path = os.path.join(backup_dir(), name)
    return path if os.path.isfile(path) else None


def _check_sqlite(path, full=False):
    """Raise unless ``path`` is a healthy database of *this* application.

    ``full`` runs SQLite's whole ``integrity_check`` — every page and every
    index — instead of the quick one. Slower, and what a check that is going
    to say «this copy is sound» owes the person reading it.
    """
    with open(path, "rb") as fh:
        if fh.read(16) != b"SQLite format 3\x00":
            raise ValueError("not_sqlite")
    try:
        with closing(sqlite3.connect(path)) as conn:
            pragma = "integrity_check" if full else "quick_check"
            ok = conn.execute(f"PRAGMA {pragma}").fetchone()
            if not ok or ok[0] != "ok":
                raise ValueError("corrupt")
            if not conn.execute("SELECT 1 FROM sqlite_master "
                                "WHERE type='table' AND name='users'").fetchone():
                raise ValueError("wrong_app")
    except sqlite3.DatabaseError as exc:
        raise ValueError("corrupt") from exc


def _table_counts(path):
    """Rows in the tables a person recognises their clinic by."""
    out = {}
    with closing(sqlite3.connect(path)) as conn:
        have = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        for table in COUNTED_TABLES:
            if table in have:
                out[table] = conn.execute(
                    f"SELECT count(*) FROM {table}").fetchone()[0]
    return out


# Why a copy failed its check, in the words the screen uses.
CHECK_REASONS = ("not_found", "bad_password", "broken_zip", "files_missing",
                 "not_sqlite", "corrupt", "wrong_app", "unreadable")


def verify_backup(name, password=None, record=True):
    """Open a copy the way a restore would, and say whether it is whole.

    ``{"ok", "reason", "at", "counts", "files", "bad_entry"}``. Never raises:
    a check that crashes tells nobody anything.

    What is checked, in the order a restore would trip over it:

    * **the archive** — every entry is read and its checksum compared
      (``testzip``): the database, the manifest and every photograph. A copy
      cut short on a full disk, or damaged on the flash drive, fails here.
    * **the passphrase** — an encrypted copy has to open with the one given
      or configured. A copy written under an older passphrase is reported as
      that, not as damaged: it is not, and the fix is the old words.
    * **the files it says it holds** — the manifest's count against what is
      in the archive, for copies written since the count existed.
    * **the database** — SQLite's full integrity check, and that it is this
      program's database at all.

    And then what is in it — patients, visits, invoices, files — so a person
    can see it is the clinic they expect.

    With ``record`` the result is kept beside the copy (``CHECK_SUFFIX``)
    for the backup screen and the bell.
    """
    result = _verify_file(backup_path(name), password)
    if record:
        _write_check(name, result)
    return result


def _verify_file(path, password=None):
    """:func:`verify_backup` for any file on disk — also a copy in the
    clinic's off-machine folder, which is not in the backups folder."""
    result = {"ok": False, "reason": None,
              "at": datetime.now().isoformat(timespec="seconds"),
              "counts": {}, "files": 0, "bad_entry": None}
    if not path or not os.path.isfile(path):
        result["reason"] = "not_found"
        return result
    tmp = None
    try:
        db_file = path
        if path.endswith(".zip"):
            with _zip_reader(path, password or backup_password()) as zf:
                names = zf.namelist()
                bad = zf.testzip()
            if bad:
                result["bad_entry"] = bad
                raise ValueError("broken_zip")
            result["files"] = sum(1 for n in names if n.startswith(FILES_PREFIX))
            expected = _manifest_at(path, password).get("files")
            if isinstance(expected, int) and expected != result["files"]:
                raise ValueError("files_missing")
            tmp = _extract_db(path, password)
            db_file = tmp
        _check_sqlite(db_file, full=True)
        result["counts"] = _table_counts(db_file)
        result["ok"] = True
    except RuntimeError:
        # pyzipper's word for a passphrase that does not open the entry.
        result["reason"] = "bad_password"
    except (zipfile.BadZipFile, pyzipper.BadZipFile, EOFError, zlib.error):
        result["reason"] = "broken_zip"
    except ValueError as exc:
        reason = str(exc)
        result["reason"] = reason if reason in CHECK_REASONS else "corrupt"
    except Exception:  # noqa: BLE001 - a check that crashes says nothing
        result["reason"] = "unreadable"
    finally:
        if tmp:
            shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    return result


def _check_path(name):
    return os.path.join(backup_dir(), name + CHECK_SUFFIX)


def _write_check(name, result):
    try:
        with open(_check_path(name), "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False)
    except OSError:
        pass        # the copy is still there; only its label could not be


def read_check(name):
    """What the last check of this copy found, or ``None`` if never checked."""
    if not _NAME_RE.match(name or ""):
        return None
    try:
        with open(_check_path(name), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def newest_check():
    """``(name, check)`` for the newest copy, without opening any archive.

    For the bell, which asks every minute and a half: one directory listing
    and one small file, never a zip.
    """
    try:
        names = [fn for fn in os.listdir(backup_dir()) if _NAME_RE.match(fn)]
    except OSError:
        return None, None
    if not names:
        return None, None
    newest = max(names)
    return newest, read_check(newest)


def save_uploaded_backup(file_storage, max_bytes=500 * 1024 * 1024,
                         password=None):
    """Store a backup file uploaded from the admin's device.

    Accepts either format: an archive from a newer install (database + files)
    or a bare ``.db`` from an older one. Either way it must be a real SQLite
    database of *this* application, so a stray file can't be restored over the
    clinic's data. Returns the stored filename.

    An encrypted archive is proved the same way as any other, which means it
    has to be opened — so a file this install cannot decrypt is refused
    (``bad_password``) rather than stored unverified. Keeping something we
    could not read, next to a restore button, is how a stray file gets written
    over a clinic's records.
    """
    head = file_storage.stream.read(4)
    file_storage.stream.seek(0)
    is_zip = head[:2] == b"PK"
    if not is_zip and head != b"SQLi":
        raise ValueError("not_sqlite")

    suffix = "zip" if is_zip else "db"
    name = f"backup-{datetime.now():%Y%m%d-%H%M%S}-uploaded.{suffix}"
    dest = os.path.join(backup_dir(), name)
    file_storage.save(dest)
    tmp = None
    try:
        if os.path.getsize(dest) > max_bytes:
            raise ValueError("too_big")
        if is_zip:
            tmp = _extract_db(dest, password)
            _check_sqlite(tmp)
        else:
            _check_sqlite(dest)
    except Exception:
        os.remove(dest)
        raise
    finally:
        if tmp:
            shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    # And then whole, the way every other copy is: every entry's checksum,
    # not only the database inside it.
    check = verify_backup(name, password)
    if not check["ok"]:
        delete_backup(name)
        raise ValueError({"bad_password": "bad_password",
                          "wrong_app": "wrong_app",
                          "not_sqlite": "not_sqlite"}.get(check["reason"], "corrupt"))
    return name


def _manifest_for(kind="full"):
    """The manifest written into a new archive (best-effort)."""
    try:
        from app.utils.version import manifest
        info = manifest()
        info["kind"] = kind
        return info
    except Exception:  # noqa: BLE001 - never fail a backup over its label
        return {"kind": kind}


def read_manifest(name, password=None):
    """What an archive says about itself, or ``{}``.

    Empty for a snapshot taken before manifests existed, and for a bare
    ``.db``. Those are not errors — they are most of the backups a clinic
    already has, and refusing them would make this feature cost people the
    archives it is meant to protect.
    """
    return _manifest_at(backup_path(name), password)


def _manifest_at(path, password=None):
    """:func:`read_manifest` for a file by its path."""
    if not path or not path.endswith(".zip"):
        return {}
    try:
        with _zip_reader(path, password or backup_password()) as zf:
            if MANIFEST_ENTRY not in zf.namelist():
                return {}
            data = json.loads(zf.read(MANIFEST_ENTRY).decode("utf-8"))
    except Exception:  # noqa: BLE001 - an unreadable label is no label
        return {}
    return data if isinstance(data, dict) else {}


def restore_check(name, password=None):
    """Whether this archive may be restored onto this build.

    Returns ``(ok, reason, info)``. Three cases, and the third is the one with
    teeth:

    * **older** — restore it, then bring the schema forward. This already
      happens; the manifest only means we can now *say* it is happening.
    * **same** — nothing to say.
    * **newer** — refused. The archive was written by a build that knows
      columns this one does not, so this code would read that data through an
      older understanding of it: not a crash, a **misreading**, which is the
      kind of damage that gets noticed weeks later in a number nobody can
      explain. Somebody moving a backup from an updated computer onto one that
      was never updated is the ordinary way this happens.

    An archive with no manifest is allowed through — see :func:`read_manifest`.
    """
    from app.utils.migrations import known
    from app.utils.version import schema_generation

    info = read_manifest(name, password)
    # A numbered migration this program has never heard of: the copy was
    # written by a newer program, whatever the column count says.
    if not known(info.get("migration")):
        return False, "newer", info
    theirs = info.get("schema_generation")
    if not isinstance(theirs, int):
        return True, "unknown", info
    mine = schema_generation()
    if theirs > mine:
        return False, "newer", info
    return True, ("older" if theirs < mine else "same"), info


def _extract_db(archive, password=None):
    """Pull the database out of an archive into a temp dir; returns its path.

    ``password`` overrides the configured one, which is what makes an archive
    from before a passphrase change restorable at all: the clinic types the
    old words once instead of losing every snapshot taken under them.
    """
    password = password or backup_password()
    with _zip_reader(archive, password) as zf:
        names = zf.namelist()
        entry = DB_ENTRY if DB_ENTRY in names else next(
            (n for n in names if n.endswith(".db") and "/" not in n), None)
        if entry is None:
            raise ValueError("wrong_app")
        out = tempfile.mkdtemp(prefix="gc-restore-")
        try:
            zf.extract(entry, out)
        except (RuntimeError, ValueError) as exc:
            shutil.rmtree(out, ignore_errors=True)
            raise ValueError("bad_password") from exc
        return os.path.join(out, entry)


def delete_backup(name):
    path = backup_path(name)
    if path:
        os.remove(path)
        try:
            os.remove(_check_path(name))
        except OSError:
            pass
        return True
    return False


def _count(value, fallback):
    try:
        return max(int(value), 1)
    except (TypeError, ValueError):
        return fallback


def _tier(value, fallback):
    """A tier length that may be switched off (0), unlike :func:`_count`."""
    try:
        return min(max(int(value), 0), 3650)
    except (TypeError, ValueError):
        return fallback


_STAMP_RE = re.compile(r"^backup-(\d{8}-\d{6})")


def taken_at(entry):
    """When a copy was taken — from its name, which the program wrote, and
    only then from the file's date, which copying a folder changes."""
    m = _STAMP_RE.match(entry["name"] if isinstance(entry, dict) else entry)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y%m%d-%H%M%S")
        except ValueError:
            pass
    return entry.get("created") if isinstance(entry, dict) else None


def _is_automatic(name):
    """Manual and uploaded copies are the admin's: never trimmed."""
    return not re.search(r"-(manual|uploaded)\.(db|zip)$", name)


def retention_plan(keep, full_keep=None, daily_days=0, weekly_weeks=0,
                   now=None, entries=None):
    """Which automatic copies a retention pass keeps and which it deletes.

    Three layers, kept together (SECURITY_PLAN أ-١):

    * the newest ``keep`` of each kind — the count this screen always had;
    * the newest database copy of each day for ``daily_days`` days;
    * the newest database copy of each week for ``weekly_weeks`` weeks.

    The day and week layers are for the **database** copies. Those are
    megabytes and are what somebody reaches for after a mistake noticed a
    fortnight late; the full archives are gigabytes, and thirty of them would
    fill the disk the backups are meant to protect, so they keep their own
    count only. The newest copy of each kind is never deleted, whatever the
    numbers say.

    Read only — :func:`apply_retention` is what deletes, and the settings
    screen calls this to show what a change would cost before it is saved.
    """
    keep = _count(keep, 14)
    full_keep = keep if full_keep is None else _count(full_keep, keep)
    daily_days = _tier(daily_days, 0)
    weekly_weeks = _tier(weekly_weeks, 0)
    limits = {"db": keep, "full": full_keep}
    now = now or datetime.now()
    rows = list_backups() if entries is None else entries
    autos = [b for b in rows if _is_automatic(b["name"])]
    autos.sort(key=lambda b: taken_at(b) or datetime.min, reverse=True)
    kept = set()
    seen = {}
    days, weeks = set(), set()
    day_floor = (now - timedelta(days=daily_days)).date() if daily_days else None
    week_floor = (now - timedelta(weeks=weekly_weeks)).date() if weekly_weeks else None
    for b in autos:
        kind = backup_kind(b)
        seen[kind] = seen.get(kind, 0) + 1
        if seen[kind] <= limits.get(kind, max(keep, full_keep)):
            kept.add(b["name"])
        if kind != "db":
            continue
        when = taken_at(b)
        if when is None:
            continue
        d = when.date()
        if day_floor and d > day_floor and d not in days:
            days.add(d)
            kept.add(b["name"])
        wk = d.isocalendar()[:2]
        if week_floor and d > week_floor and wk not in weeks:
            weeks.add(wk)
            kept.add(b["name"])
    keep_rows = [b for b in autos if b["name"] in kept]
    gone = [b for b in autos if b["name"] not in kept]
    return {"keep": [b["name"] for b in keep_rows],
            "delete": [b["name"] for b in gone],
            "keep_bytes": sum(b.get("size") or 0 for b in keep_rows),
            "delete_bytes": sum(b.get("size") or 0 for b in gone)}


def apply_retention(keep, full_keep=None, daily_days=0, weekly_weeks=0):
    """Trim *automatic* snapshots (auto/prerestore/preupgrade/pre-operation)
    per :func:`retention_plan`. Manual and uploaded backups are the admin's —
    never deleted automatically.

    Counting the two kinds separately is the whole point. One shared quota
    means the cheap nightly database snapshots, which are taken far more often,
    steadily push the large full archives off the end — so the clinic ends up
    with a fortnight of databases and not one copy of the photographs, which is
    precisely the failure the split exists to avoid.

    ``full_keep`` defaults to ``keep`` and the day and week layers to off, so
    the older callers behave as they always did.
    """
    removed = 0
    for name in retention_plan(keep, full_keep, daily_days, weekly_weeks)["delete"]:
        if delete_backup(name):
            removed += 1
    return removed


def retention_settings():
    """The four retention numbers this clinic set (with their defaults)."""
    from app.models import Setting

    return {"keep": Setting.get("backup_keep", "14"),
            "full_keep": Setting.get("backup_full_keep", "4"),
            "daily_days": Setting.get("backup_daily_days", "30"),
            "weekly_weeks": Setting.get("backup_weekly_weeks", "13")}


def _retain():
    """Apply the configured layers (used by the scheduler)."""
    r = retention_settings()
    return apply_retention(r["keep"], r["full_keep"], r["daily_days"],
                           r["weekly_weeks"])


# Throttle so the due-check costs nothing on normal requests.
_AUTO = {"checked_at": 0.0}
_AUTO_CHECK_EVERY = 300  # seconds


def _days_since_auto(kind=None):
    """Days since the last automatic snapshot of ``kind`` (any kind if None).

    A very large number when there has never been one, so "never taken" and
    "long overdue" take the same branch — which is what they deserve.
    """
    for entry in list_backups():
        if not re.search(r"-auto\.(db|zip)$", entry["name"]):
            continue
        if kind is not None and backup_kind(entry) != kind:
            continue
        return (datetime.now().date() - entry["created"].date()).days
    return 10 ** 6


def _kind_from(info, has_files):
    """What an archive holds, from its manifest or from what is in it.

    The manifest is believed first; falling back on the contents is what keeps
    every backup a clinic already owns honestly labelled, because those were
    written before manifests existed and there is no going back to stamp them.
    """
    kind = info.get("kind")
    if kind in ("full", "db"):
        return kind
    return "full" if has_files else "db"


def backup_kind(entry):
    """What an archive holds: ``"full"``, ``"db"``, or ``"unknown"``.

    Takes a row from :func:`list_backups` — which already carries the answer,
    so this costs nothing there — or a bare name, which is read from disk.
    """
    if isinstance(entry, dict) and entry.get("kind") in ("full", "db"):
        return entry["kind"]
    name = entry["name"] if isinstance(entry, dict) else entry
    info = read_manifest(name)
    if isinstance(entry, dict) and entry.get("has_files") is not None:
        return _kind_from(info, entry["has_files"])
    path = backup_path(name)
    if not path:
        return "unknown"
    return _kind_from(info, _counts_files(path))


def last_full_backup():
    """The newest archive that actually contains the pictures, or ``None``.

    The number the split makes necessary. A clinic taking the quick database
    snapshot nightly can go months believing it is covered, and find out on the
    day the disk dies that every photograph, signature and scanned document is
    gone. Records restored beside missing pictures is the failure this module
    was written to fix; splitting the backup lets it back in through a
    different door, and this is the door's alarm.
    """
    for entry in list_backups():
        if backup_kind(entry) == "full":
            return entry
    return None


def full_backup_age_days():
    """Days since the last archive containing files, or ``None`` if never."""
    last = last_full_backup()
    if last is None:
        return None
    return (datetime.now() - last["created"]).days


def full_backup_overdue(age=None, every=None):
    """Whether the full copy is old enough that somebody should be told.

    Never taken counts as overdue — that is the state a clinic can sit in for
    a year without noticing, and the one with the most to lose.

    The threshold is **twice** the configured interval rather than one, because
    a weekly archive is normally a day or two late and a banner that lights up
    every Monday is furniture nobody reads by the second week. Twice over means
    a schedule that has actually stopped running, which is worth interrupting
    somebody for.
    """
    if age is None:
        age = full_backup_age_days()
        if age is None:
            return True
    if every is None:
        try:
            from app.models import Setting
            every = Setting.get("backup_full_every_days", "7")
        except Exception:  # noqa: BLE001 - before the settings table exists
            every = 7
    return age > _count(every, 7) * 2


def auto_backup_if_due():
    """Opportunistic scheduled backup (poor-man's cron for a single clinic PC).

    On the first request after the configured hour, take whichever kind is due
    and trim both shelves. Throttled to one cheap check every few minutes;
    never raises — a failed backup must not cost somebody the page they asked
    for.

    Each kind carries its own pair of numbers, set by the admin:

    * ``backup_every_days`` / ``backup_keep`` — the quick database snapshot.
    * ``backup_full_every_days`` / ``backup_full_keep`` — the archive with the
      uploaded files in it.

    The intervals are counted from the last *automatic* snapshot — a manual
    copy does not quietly cancel tonight's. The full one counts only full
    archives, since a database snapshot never held the pictures. The quick one
    counts **either**, because a full archive contains the database too and
    taking a second copy of it hours later would be work for nothing.
    """
    import time as _time

    now = _time.time()
    if now - _AUTO["checked_at"] < _AUTO_CHECK_EVERY:
        return None
    _AUTO["checked_at"] = now
    try:
        from app.models import Setting

        if Setting.get("backup_auto_enabled", "1") == "0":
            return None
        try:
            hour = int(Setting.get("backup_hour", "2"))
        except (TypeError, ValueError):
            hour = 2
        try:
            every = max(int(Setting.get("backup_every_days", "1")), 1)
        except (TypeError, ValueError):
            every = 1
        try:
            full_every = max(int(Setting.get("backup_full_every_days", "7")), 1)
        except (TypeError, ValueError):
            full_every = 7
        today = datetime.now()
        if today.hour < hour:
            return None
    except Exception:  # noqa: BLE001 - a failed backup must never break a request
        return None

    # Claimed before it is asked whether one is due. With ``WORKERS`` every
    # process keeps its own five-minute throttle, so at two in the morning
    # each of them would find tonight's backup missing and take it — every
    # photo the clinic has, copied four times over at once. The one holding
    # the claim takes it; the others find it taken when they next look.
    try:
        claim = _claim("auto-backup")
    except Exception:  # noqa: BLE001 - no folder to claim in: no backup either
        return None
    if claim is None:
        return None
    try:
        name = _auto_backup_now(every, full_every)
        # After tonight's copy, so the one carried off the machine and the
        # one tested are the newest there is.
        _offsite_if_due()
        _drill_if_due()
        return name
    finally:
        _release(claim)


def _auto_backup_now(every, full_every):
    try:
        # Two rhythms, because the halves have different natures: the database
        # changes every minute and is small; the pictures barely change and are
        # large. One schedule for both means copying gigabytes nightly to catch
        # megabytes of change — which makes the nightly backup expensive, so it
        # gets taken less often, and the nightly one is the one that saves you.
        #
        # The full one is checked first. When both fall due on the same day the
        # full archive covers the quick one, and taking two would be writing
        # the database twice for no reason.
        if _days_since_auto("full") >= full_every:
            name = create_backup("auto", kind="full")
            _retain()
            return name
        if _days_since_auto(None) >= every:
            name = create_backup("auto", kind="db")
            _retain()
            return name
        return None
    except Exception:  # noqa: BLE001 - a failed backup must never break a request
        return None


#: A claim older than this is from a process that died holding it. Longer
#: than any full backup takes, so a slow one is never taken twice.
_CLAIM_STALE_SECONDS = 3 * 60 * 60


def _claim(name, now=None):
    """Take a claim only one process can hold, or ``None`` if another has it.

    A file created with "only if it is not already there", which every
    operating system this runs on does in one step — the database is not
    used, because a copy whose licence has lapsed can write nothing to it
    and must still be backed up."""
    import time as _time

    path = os.path.join(backup_dir(), f".{name}.claim")
    now = _time.time() if now is None else now
    for _attempt in (1, 2):
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if now - os.path.getmtime(path) < _CLAIM_STALE_SECONDS:
                    return None
                os.remove(path)             # left by a process that died
            except OSError:
                return None
            continue
        except OSError:
            return None
        os.write(handle, str(os.getpid()).encode())
        os.close(handle)
        return path
    return None


def _release(path):
    try:
        os.remove(path)
    except OSError:
        pass


def restore_backup(name, password=None):
    """Replace the live database — and the uploaded files — with a backup's.

    A fresh snapshot of the current state is taken first (reason
    ``prerestore``) so a mistaken restore is itself reversible. SQLAlchemy's
    pool is disposed before copying so no pooled connection serves stale
    pages; the database copy runs through SQLite's backup API, which is safe
    against readers and needs no app restart.

    Files are written back *over* what is there rather than replacing the
    folder wholesale: a snapshot restored onto a newer install must not delete
    pictures taken since, and a bare ``.db`` from an older install carries no
    files at all, so it must leave the ones on disk alone.

    Returns the pre-restore snapshot's filename.
    """
    src = backup_path(name)
    if not src:
        raise RuntimeError("backup not found")
    # A backup from a *newer* build is refused before anything is touched.
    # Older code reading newer data does not crash — it misreads, and that is
    # the kind of damage somebody finds weeks later in a number they cannot
    # explain.
    allowed, reason, _info = restore_check(name, password)
    if not allowed:
        raise ValueError("backup_newer")
    live = db_path()
    if not live or not os.path.isfile(live):
        raise RuntimeError("database file not found")

    # Checked whole before anything is replaced — every entry's checksum and
    # the database's integrity. A copy that is damaged is refused here, with
    # the clinic's data untouched, instead of being written over it.
    check = verify_backup(name, password)
    if not check["ok"]:
        raise ValueError("bad_password" if check["reason"] == "bad_password"
                         else "backup_broken")

    # Opened before anything is replaced. A wrong passphrase discovered after
    # the live database had been overwritten would be the worst possible
    # moment to find out.
    tmp = _extract_db(src, password) if src.endswith(".zip") else None

    pre = create_backup("prerestore")

    from app.extensions import db as _db
    _db.session.remove()
    _db.engine.dispose()

    if tmp is not None:
        try:
            with sqlite3.connect(tmp) as source, sqlite3.connect(live) as target:
                source.backup(target)
            _restore_files(src, password)
        finally:
            shutil.rmtree(os.path.dirname(tmp), ignore_errors=True)
    else:
        with sqlite3.connect(src) as source, sqlite3.connect(live) as target:
            source.backup(target)

    _upgrade_restored_schema()
    return pre


def _upgrade_restored_schema():
    """Bring the restored database's shape up to the running code's.

    Without this, restoring last month's backup onto a version that has since
    gained a column leaves the program reading a column that database has never
    had. The symptoms scatter — one screen fine, the next raising ``no such
    column`` — so it reads as a corrupt backup rather than a schema a version
    behind, and the reasonable response to a corrupt backup is to abandon it and
    re-enter everything by hand. That is a restore that appeared to work and
    cost somebody their afternoon.

    Additive and idempotent, so restoring a backup that is already current does
    nothing. It runs **after** the copy and never before: the shape has to be
    brought forward on the database that is now live, not on the one being
    replaced.

    A failure here is reported through the caller rather than swallowed. The
    data is already back; what has not happened is the upgrade, and telling
    somebody "restored, but run upgrade-db" is far better than letting them
    discover it one screen at a time.
    """
    from app.utils.schema import apply_schema

    return apply_schema()


def _restore_files(archive, password=None):
    """Write the archive's uploaded files back into the uploads folder."""
    restored = 0
    with _zip_reader(archive, password or backup_password()) as zf:
        for entry in zf.namelist():
            if not entry.startswith(FILES_PREFIX) or entry.endswith("/"):
                continue
            rel = entry[len(FILES_PREFIX):]
            kind, _, name = rel.partition("/")
            if not kind or not name or kind in (".", ".."):
                continue
            root = _upload_dir(kind)
            # Never let an archive write outside the uploads folder.
            dest = os.path.normpath(os.path.join(root, name))
            if not dest.startswith(os.path.normpath(root) + os.sep):
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with zf.open(entry) as fh, open(dest, "wb") as out:
                shutil.copyfileobj(fh, out)
            restored += 1
    return restored


# ============================================ a copy before a big change ====
class BackupFirstFailed(RuntimeError):
    """The copy a big change needs before it could not be taken."""


def backup_before(reason):
    """A database copy taken, and found whole, before a change that is hard
    to undo — merging two files, importing a list (SECURITY_PLAN أ-١).

    Returns the copy's name, or ``None`` when this install's database is not
    a file this program copies (a database server keeps its own backups).
    Raises :class:`BackupFirstFailed` when the copy failed: the caller stops,
    because a change with no way back is the thing the copy exists for.
    """
    if not db_path():
        return None
    try:
        name = create_backup(reason, kind="db")
    except Exception as exc:  # noqa: BLE001 - every failure means the same here
        raise BackupFirstFailed(str(exc)) from exc
    if not (read_check(name) or {}).get("ok"):
        raise BackupFirstFailed("check_failed")
    return name


# ================================================ a copy off this machine ====
#: Days the off-machine folder keeps copies — ours only, by name.
OFFSITE_KEEP_DAYS = 30
#: Days without an off-machine copy before somebody is told.
OFFSITE_LATE_DAYS = 2
#: A failed attempt is not retried on every request for this long.
_OFFSITE_RETRY_SECONDS = 60 * 60

OFFSITE_ERRORS = ("no_folder", "no_password", "missing_folder", "same_folder",
                  "no_encrypted_copy", "copy_failed", "copy_differs")


class OffsiteError(RuntimeError):
    """Why the off-machine copy was not made (one of ``OFFSITE_ERRORS``)."""


def _status_path(key):
    return os.path.join(backup_dir(), f".{key}.json")


def _read_status(key):
    """A small state file in the backups folder — not the database, because a
    copy whose licence has lapsed can write nothing there and must still be
    backed up and tested."""
    try:
        with open(_status_path(key), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_status(key, data):
    try:
        with open(_status_path(key), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
    except OSError:
        pass


def _when(text):
    try:
        return datetime.fromisoformat(text) if text else None
    except (TypeError, ValueError):
        return None


def offsite_dir():
    """The folder this clinic chose for the daily off-machine copy, or None."""
    try:
        from app.models import Setting
        return (Setting.get("backup_offsite_dir", "") or "").strip() or None
    except Exception:  # noqa: BLE001 - before the settings table exists
        return None


def offsite_status():
    """``{"last", "name", "error", "tried", "same_disk"}`` — ``last`` and
    ``tried`` as datetimes."""
    data = _read_status("offsite")
    return {"last": _when(data.get("last")), "name": data.get("name"),
            "error": data.get("error"), "tried": _when(data.get("tried")),
            "same_disk": bool(data.get("same_disk"))}


def offsite_overdue(now=None):
    """A folder is set and no copy reached it for more than two days."""
    if not offsite_dir():
        return False
    last = offsite_status()["last"]
    now = now or datetime.now()
    return last is None or (now - last) > timedelta(days=OFFSITE_LATE_DAYS)


def _sha256(path):
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def offsite_copy(now=None):
    """Copy the newest whole, **encrypted** copy into the clinic's folder.

    The folder is somewhere off this machine — a flash drive, another
    computer's shared folder, a synced cloud folder. A copy beside the
    database dies with the disk that holds both. Never unencrypted: a flash
    drive left in a drawer is the easiest way to lose every child's record to
    a stranger, so without a passphrase nothing is copied.

    The copy is written beside its final name and renamed once whole, then
    read back and compared byte for byte. Copies older than
    ``OFFSITE_KEEP_DAYS`` are removed from the folder — only files named the
    way this program names its copies; nothing else there is touched, and the
    newest is never removed. Returns the copy's name; raises
    :class:`OffsiteError`.
    """
    now = now or datetime.now()
    state = _read_status("offsite")
    state["tried"] = now.isoformat(timespec="seconds")
    try:
        name, same_disk = _offsite_copy(now)
    except OffsiteError as exc:
        state["error"] = str(exc)
        _write_status("offsite", state)
        raise
    state.update({"last": now.isoformat(timespec="seconds"), "name": name,
                  "error": None, "same_disk": same_disk})
    _write_status("offsite", state)
    return name


def _offsite_copy(now):
    folder = offsite_dir()
    if not folder:
        raise OffsiteError("no_folder")
    if not backup_password():
        raise OffsiteError("no_password")
    if not os.path.isdir(folder):
        raise OffsiteError("missing_folder")
    if os.path.realpath(folder) == os.path.realpath(backup_dir()):
        raise OffsiteError("same_folder")
    src = next((b for b in list_backups()
                if b["encrypted"] and (b.get("check") or {}).get("ok")), None)
    if src is None:
        raise OffsiteError("no_encrypted_copy")
    source = backup_path(src["name"])
    dest = os.path.join(folder, src["name"])
    try:
        if not (os.path.isfile(dest) and os.path.getsize(dest) == src["size"]):
            part = dest + ".part"
            shutil.copyfile(source, part)
            os.replace(part, dest)
        if _sha256(dest) != _sha256(source):
            raise OffsiteError("copy_differs")
    except OSError as exc:
        raise OffsiteError("copy_failed") from exc
    try:
        same_disk = os.stat(folder).st_dev == os.stat(backup_dir()).st_dev
    except OSError:
        same_disk = False
    floor = now - timedelta(days=OFFSITE_KEEP_DAYS)
    try:
        for fn in os.listdir(folder):
            if fn == src["name"] or not _NAME_RE.match(fn):
                continue
            when = taken_at(fn)
            if when is not None and when < floor:
                try:
                    os.remove(os.path.join(folder, fn))
                except OSError:
                    pass
    except OSError:
        pass
    return src["name"], same_disk


def _offsite_if_due(now=None):
    """Once a day, from the nightly run. Never raises."""
    try:
        if not offsite_dir():
            return None
        now = now or datetime.now()
        st = offsite_status()
        if st["last"] and st["last"].date() >= now.date():
            return None
        if (st["error"] and st["tried"]
                and (now - st["tried"]).total_seconds() < _OFFSITE_RETRY_SECONDS):
            return None
        return offsite_copy(now)
    except Exception:  # noqa: BLE001 - recorded in the status; never breaks a page
        return None


# ===================================================== a monthly restore test ==
#: Days between restore tests.
DRILL_EVERY_DAYS = 30
#: Days after which a test that never ran again is worth telling somebody.
DRILL_LATE_DAYS = 45

DRILL_REASONS = CHECK_REASONS + ("no_copy", "changed_since")


def drill_status():
    """``{"at", "ok", "name", "reason", "counts", "offsite"}`` of the last
    restore test, ``at`` as a datetime (``None`` if never)."""
    data = _read_status("drill")
    data["at"] = _when(data.get("at"))
    return data


def drill_due(now=None):
    last = drill_status()["at"]
    now = now or datetime.now()
    return last is None or (now - last) >= timedelta(days=DRILL_EVERY_DAYS)


def drill_alarm(now=None):
    """The last test failed, or none ran for ``DRILL_LATE_DAYS``."""
    st = drill_status()
    if st["at"] is None:
        return False
    now = now or datetime.now()
    return (not st.get("ok")) or (now - st["at"]) > timedelta(days=DRILL_LATE_DAYS)


def _drill_one(path, recorded):
    """Open one copy the way a restore would, on a temporary copy of its
    database, and compare what is in it with what was counted when it was
    taken."""
    result = _verify_file(path)
    if result["ok"] and recorded and recorded.get("counts"):
        if result["counts"] != recorded["counts"]:
            result["ok"] = False
            result["reason"] = "changed_since"
    return result


def restore_drill(now=None):
    """The monthly restore test (SECURITY_PLAN أ-١).

    The newest copy that passed its check when it was taken is opened again
    the way a restore opens it — its database pulled into a temporary folder,
    never onto the live one — given SQLite's full integrity check, and its
    counts compared with those written beside it on the day it was taken. A
    copy that has quietly gone bad on the disk since fails here, a month
    before the day it is needed. The same copy in the off-machine folder, when
    there is one, is opened too: that is the copy left when this disk dies.
    """
    now = now or datetime.now()
    entry = next((b for b in list_backups()
                  if (b.get("check") or {}).get("ok")), None)
    if entry is None:
        status = {"at": now.isoformat(timespec="seconds"), "ok": False,
                  "name": None, "reason": "no_copy", "counts": {},
                  "offsite": None}
        _write_status("drill", status)
        return drill_status()
    local = _drill_one(backup_path(entry["name"]), entry["check"])
    off = None
    folder = offsite_dir()
    if folder:
        there = os.path.join(folder, entry["name"])
        if os.path.isfile(there):
            o = _drill_one(there, entry["check"])
            off = {"ok": o["ok"], "reason": o["reason"]}
    ok = local["ok"] and (off is None or off["ok"])
    status = {"at": now.isoformat(timespec="seconds"), "ok": ok,
              "name": entry["name"],
              "reason": local["reason"] or (off or {}).get("reason"),
              "counts": local["counts"], "offsite": off}
    _write_status("drill", status)
    return drill_status()


def _drill_if_due(now=None):
    try:
        if drill_due(now):
            return restore_drill(now)
    except Exception:  # noqa: BLE001 - a test that crashes must not break a page
        return None
    return None
