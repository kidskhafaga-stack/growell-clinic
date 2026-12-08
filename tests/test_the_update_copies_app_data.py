"""A downloaded update copies the program's own data folder.

`update.bat` copied a downloaded copy over the clinic's folder with
`robocopy … /XD data instance …` to keep the clinic's own `data\\` folder out
of it. robocopy matches a bare name in /XD **at any depth**, so it also
skipped `app\\data` — the specialty panels' catalogue and every published
table — from 10 Nov 2026 (PR #553). The code that reads those tables arrived;
the tables did not, and on 8 Dec 2026 the owner's visit screen stopped with
«FileNotFoundError: app\\data\\coronary_z.json».

So the clinic's folders are excluded by their path at the top of the
download, a bare-name exclusion may never name a folder the program has, and
the update checks the catalogue arrived.
"""
import os
import re
import subprocess

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _copy_call():
    with open(os.path.join(REPO, "update.bat"), encoding="utf-8") as fh:
        text = fh.read()
    start = text.index('robocopy "%PP_SRC%"')
    return text, text[start:text.index("/NFL", start)]


def _program_folders():
    """Every folder the repository has, by its last name."""
    out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    names = set()
    for path in out.splitlines():
        parts = path.split("/")[:-1]
        names.update(parts)
    return names


def _excluded_dirs(call):
    xd = call[call.index("/XD") + 3:call.index("/XF")]
    return re.findall(r'"[^"]+"|[^\s^]+', xd)


def test_no_bare_name_exclusion_names_a_folder_the_program_has():
    _, call = _copy_call()
    bare = [d for d in _excluded_dirs(call) if not d.startswith('"')]
    clash = sorted(set(bare) & _program_folders())
    assert not clash, f"/XD {clash} would also skip the program's own folder(s) of that name"


def test_the_clinics_folders_are_excluded_by_their_path_at_the_top():
    _, call = _copy_call()
    excluded = _excluded_dirs(call)
    for folder in ("data", "instance", "uploads", "backups"):
        assert f'"%PP_SRC%\\{folder}"' in excluded, folder
        assert folder not in excluded, f"{folder} by bare name matches app\\{folder} too"


def test_app_data_is_really_a_folder_of_the_program():
    """The reason all this matters: the program keeps its own tables there."""
    assert "data" in _program_folders()
    assert os.path.exists(os.path.join(REPO, "app", "data", "specialty_panels.json"))


def test_the_update_checks_the_catalogue_arrived():
    text, _ = _copy_call()
    after = text[text.index('robocopy "%PP_SRC%"'):]
    check = after[after.index("fc /b"):][:400]
    assert '"%PP_SRC%\\app\\data\\specialty_panels.json"' in check
    assert '"%~dp0app\\data\\specialty_panels.json"' in check
    assert "goto :die" in check
