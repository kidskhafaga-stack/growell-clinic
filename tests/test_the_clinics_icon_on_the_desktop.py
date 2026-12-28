"""The clinic's icon on the program's desktop shortcut (PARENTS_ONLINE_PLAN
أ-١٥ج, صاحب العيادة، ٢٧ ديسمبر).

``flask desktop-icon`` (tools.bat → 12) turns the same icon the parents'
page puts on the phone — the ready icon uploaded in «أيقونة الموبايل», or
else the logo on a white square — into ``data/pediapro.ico`` and points the
«PediaPro» shortcut on the desktop at the program with it. A shortcut that is
already there keeps its address; one that points anywhere but this computer
is put back on it.
"""
import io
import os

from tests.test_the_parents_page_on_the_phone import _logo


def _square(size=512, colour=(15, 92, 102)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (size, size), colour).save(buf, "PNG")
    buf.seek(0)
    return buf


def test_the_shortcut_wears_the_uploaded_icon_and_keeps_its_address(clinic, tmp_path):
    from PIL import Image
    _logo(clinic)
    clinic["sign_in"]("boss").post("/settings/parents-online", data={
        "action": "app", "app_icon": (_square(), "icon.png")}, content_type="multipart/form-data")
    from app.utils import desktop_icon as di
    desk = tmp_path / "Desktop"
    desk.mkdir()
    (desk / di.NAME).write_text("[InternetShortcut]\r\nURL=http://localhost:5000/appointments/\r\n"
                                "IconFile=C:\\Edge\\msedge.exe\r\nIconIndex=4\r\n", encoding="utf-8")
    ico = str(tmp_path / "pediapro.ico")
    with clinic["app"].app_context():
        assert di.make_ico(di.icon_png(), ico)
    with Image.open(ico) as im:
        assert im.format == "ICO" and (256, 256) in im.info["sizes"]
        # The uploaded teal, not the logo on white.
        assert im.convert("RGB").getpixel((5, 5)) == (15, 92, 102)
    path, url = di.write_shortcut(ico, 5000, desktop=str(desk))
    text = open(path, encoding="utf-8").read()
    assert url == "http://localhost:5000/appointments/"
    assert f"IconFile={ico}" in text and "IconIndex=0" in text and "msedge" not in text


def test_without_an_uploaded_icon_it_is_the_logo_on_white(clinic, tmp_path):
    from PIL import Image
    _logo(clinic)
    from app.utils import desktop_icon as di
    ico = str(tmp_path / "x.ico")
    with clinic["app"].app_context():
        assert di.make_ico(di.icon_png(), ico)
    with Image.open(ico) as im:
        assert im.convert("RGB").getpixel((2, 2)) == (255, 255, 255)


def test_a_new_shortcut_opens_the_program_on_its_port(tmp_path):
    from app.utils import desktop_icon as di
    path, url = di.write_shortcut(str(tmp_path / "x.ico"), 8080, desktop=str(tmp_path / "D"))
    assert url == "http://localhost:8080/" and os.path.isfile(path)
    # Never pointed at another site, whatever an old file said.
    open(path, "w", encoding="utf-8").write("[InternetShortcut]\nURL=https://example.com/\n")
    assert di.write_shortcut(str(tmp_path / "x.ico"), 8080,
                             desktop=str(tmp_path / "D"))[1] == "http://localhost:8080/"


def test_no_icon_no_logo_no_ico(clinic, tmp_path):
    from app.utils import desktop_icon as di
    with clinic["app"].app_context():
        assert not di.make_ico(di.icon_png(), str(tmp_path / "x.ico"))
    assert not os.path.exists(tmp_path / "x.ico")


def test_the_command_writes_both(clinic, tmp_path, monkeypatch):
    _logo(clinic)
    from app.utils import desktop_icon as di
    monkeypatch.setattr(di, "desktop_dir", lambda: str(tmp_path / "Desk"))
    monkeypatch.setattr(di, "ico_path", lambda: str(tmp_path / "data" / "pediapro.ico"))
    res = clinic["app"].test_cli_runner().invoke(args=["desktop-icon"])
    assert res.exit_code == 0, res.output
    assert os.path.isfile(tmp_path / "data" / "pediapro.ico")
    assert "IconFile=" in open(tmp_path / "Desk" / di.NAME, encoding="utf-8").read()


def test_the_maintenance_menu_and_the_guide_name_it():
    root = os.path.dirname(os.path.dirname(__file__))
    bat = open(os.path.join(root, "tools.bat"), encoding="utf-8").read()
    assert "goto desktopicon" in bat and "flask --app run desktop-icon" in bat
    hb = open(os.path.join(root, "app", "utils", "handbook.py"), encoding="utf-8").read()
    assert hb.count("pediapro.ico") == 2
