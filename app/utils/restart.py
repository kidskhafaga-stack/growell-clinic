"""«أعد تشغيل السيرفر» from the settings, and the page that waits for it.

The owner, from the vaccination program: a button for the admin that restarts
the server, with a counter on the page — «السيرفر عمل ريستارت واخد قد ايه» —
and the same after an update: «تم عمل الابديت بنجاح».

**How it comes back.** The clinic runs as a Scheduled Task whose body is
``serve.bat``. A program that simply exits is *not* started again at once:
"restart on failure" does not count a clean exit, and the watchdog asks only
every five minutes. So the program leaves a note — ``logs/restart.request`` —
and closes exactly the way it closes for an update (``updates.close_after``,
which closes the workers too). ``serve.bat`` finds the note when the program
has gone, removes it, matches the database to the code again and serves:
a few seconds, with nobody at the server.

**Only where it can come back.** ``serve.bat`` says so in ``PEDIAPRO_SERVICE``.
A copy run by hand (``start.bat``) has nobody to start it again, so there the
button is not offered rather than a button that turns the clinic off.

**How the page knows it is back.** ``/healthz`` says when this process
started (``STARTED``); the page asks it every second and a half and the
answer changes when a new process is serving. After an update the version is
compared too, so «تم التحديث بنجاح» is said only when the new one is running.
"""
import os
from datetime import datetime

#: When this server started — the page compares it to tell a new server from
#: the old one still answering. Handed down to the workers (``utils/workers``
#: starts them from this process, with its environment), so every process of
#: one server says the same time and a page asking two of them does not read
#: «back» while nothing went down.
STARTED_ENV = "PEDIAPRO_STARTED"
STARTED = os.environ.get(STARTED_ENV) or datetime.utcnow().isoformat(timespec="seconds")
os.environ[STARTED_ENV] = STARTED

#: What ``serve.bat`` sets, and the note it looks for.
SERVICE_ENV = "PEDIAPRO_SERVICE"
NOTE = os.path.join("logs", "restart.request")


def _root():
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def note_path():
    return os.path.join(_root(), NOTE)


def supported(environ=None):
    """Whether a closed program is started again on its own (``serve.bat``)."""
    environ = os.environ if environ is None else environ
    return (environ.get(SERVICE_ENV) or "").strip() == "1"


def request():
    """Leave the note and close. Returns False (and does nothing) where
    nobody would start the program again."""
    if not supported():
        return False
    path = note_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(datetime.utcnow().isoformat(timespec="seconds"))
    from app.utils import updates
    updates.close_after()
    return True
