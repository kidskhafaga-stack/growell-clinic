"""The program's shortcut on the desktop, with the clinic's icon.

``flask desktop-icon`` (tools.bat → 12) turns the clinic's own icon — the
square picture put in «صفحة الأهل ← الأيقونة على الموبايل ← أيقونة جاهزة», or else the logo
on a white square — into ``data/pediapro.ico`` and points a «PediaPro»
shortcut on the desktop at the program with that icon. A shortcut that is
already there keeps its address (a clinic that opens straight on the
appointments keeps doing so); only its picture changes.
"""
import io
import os

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
NAME = "PediaPro.url"


def icon_png():
    """The clinic's icon as PNG bytes — the same one the parents' page puts on
    the phone — b"" when the clinic has neither an icon nor a logo."""
    from app.utils import parents_outside as po
    return po.app_icon()


def ico_path():
    """Where the .ico is kept: the clinic's data folder, next to the database."""
    from app.data_home import data_dir
    return os.path.join(data_dir(), "pediapro.ico")


def make_ico(png, path):
    """Write ``png`` as a Windows .ico of the usual sizes; True when written."""
    if not png:
        return False
    from PIL import Image
    with Image.open(io.BytesIO(png)) as im:
        im = im.convert("RGBA")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        im.save(path, format="ICO", sizes=ICO_SIZES)
    return True


def desktop_dir():
    """The signed-in person's desktop — the real one on Windows, OneDrive or not."""
    if os.name == "nt":
        import ctypes
        buf = ctypes.create_unicode_buffer(260)
        # CSIDL_DESKTOPDIRECTORY = 0x10
        if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and buf.value:
            return buf.value
    return os.path.join(os.path.expanduser("~"), "Desktop")


def _read_url(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.strip().lower().startswith("url="):
                    return line.strip()[4:].strip()
    except OSError:
        pass
    return ""


def write_shortcut(ico, port, desktop=None):
    """Make (or repaint) the desktop shortcut. Returns (path, url)."""
    desktop = desktop or desktop_dir()
    path = os.path.join(desktop, NAME)
    url = _read_url(path)
    if not url.startswith(("http://localhost", "http://127.0.0.1")):
        url = f"http://localhost:{int(port)}/"
    text = ("[InternetShortcut]\r\n"
            f"URL={url}\r\n"
            "IconIndex=0\r\n"
            f"IconFile={os.path.abspath(ico)}\r\n")
    os.makedirs(desktop, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return path, url
