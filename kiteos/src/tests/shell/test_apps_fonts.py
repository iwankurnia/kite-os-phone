"""Font Viewer (kite-fonts, owner 2026-12-20: "double-click a font file to see
it and install it", as Windows): fc-scan's output, the font's own name table
(made-up fonts built here byte by byte), "already installed", installing and
uninstalling for you (a scratch XDG_DATA_HOME, a fake fc-cache), the root
helper's refusals (not a font, links, path tricks), the file types it opens,
and Settings > Appearance > Fonts' list. Nothing here touches the real font
folders; the window itself is built only where there is a display."""
import importlib.machinery
import importlib.util
import os
import shutil
import struct
import subprocess
import sys
import zlib

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
APPS = os.path.join(PKG, "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "ui"))

from kiteapps import fonts as F  # noqa: E402


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


HELPER = load_script("kite_font_install", os.path.join(PKG, "usr", "lib", "kite", "kite-font-install"))


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("KITE_FONTS_SYSTEM_DIR", str(tmp_path / "system-fonts"))
    monkeypatch.setenv("KITE_FONT_INSTALL", str(tmp_path / "no-helper"))
    return tmp_path


# ------------------------------------------------- a made-up font, by hand --
def name_table(records):
    """A 'name' table: RECORDS [(name id, text)] as Windows English strings."""
    strings, entries = b"", []
    for name_id, text in records:
        raw = text.encode("utf-16-be")
        entries.append(struct.pack(">HHHHHH", 3, 1, 0x409, name_id, len(raw), len(strings)))
        strings += raw
    head = struct.pack(">HHH", 0, len(records), 6 + 12 * len(records))
    return head + b"".join(entries) + strings


def sfnt(records, magic=b"\x00\x01\x00\x00"):
    table = name_table(records)
    header = magic + struct.pack(">HHHH", 1, 16, 0, 0)
    entry = struct.pack(">4sLLL", b"name", 0, 12 + 16, len(table))
    return header + entry + table


def woff(records):
    table = name_table(records * 4)            # long enough that zlib saves room
    packed = zlib.compress(table)
    assert len(packed) < len(table)            # (WOFF keeps a table packed only when it is smaller)
    header = b"wOFF" + struct.pack(">LLHHLHHLLLLL", 0x00010000, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0)   # 44 bytes
    offset = len(header) + 20
    return header + struct.pack(">4sLLLL", b"name", offset, len(packed), len(table), 0) + packed


def ttc(fonts):
    """A collection of the SFNT fonts FONTS (each table's offset fixed up)."""
    head_len = 12 + 4 * len(fonts)
    body, offsets = b"", []
    for font in fonts:
        start = head_len + len(body)
        offsets.append(start)
        num = struct.unpack_from(">H", font, 4)[0]
        fixed = bytearray(font)
        for i in range(num):
            at = 12 + 16 * i + 8
            struct.pack_into(">L", fixed, at, struct.unpack_from(">L", font, at)[0] + start)
        body += bytes(fixed)
    return b"ttcf" + struct.pack(">HHL", 1, 0, len(fonts)) + b"".join(struct.pack(">L", o) for o in offsets) + body


def write(path, data):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "wb") as f:
        f.write(data)
    return str(path)


FONT = [(0, "Copyright 2026 Kite Type"), (1, "Kite Sans"), (2, "Bold"), (5, "Version 2.010"), (9, "A. Designer")]


# ----------------------------------------------------------- what a font is --
def test_name_table_of_a_truetype_woff_and_collection(tmp_path):
    words = F.name_table(write(tmp_path / "k.ttf", sfnt(FONT)))
    assert words["copyright"] == "Copyright 2026 Kite Type" and words["designer"] == "A. Designer"
    assert words["family"] == "Kite Sans" and words["version"] == "Version 2.010"
    assert F.name_table(write(tmp_path / "k.woff", woff(FONT)))["designer"] == "A. Designer"
    second = [(1, "Kite Serif"), (9, "B. Designer")]
    path = write(tmp_path / "k.ttc", ttc([sfnt(FONT), sfnt(second)]))
    assert F.name_table(path, 1)["family"] == "Kite Serif" and F.name_table(path, 0)["family"] == "Kite Sans"
    assert F.name_table(write(tmp_path / "x.ttf", b"not a font at all")) == {}
    assert F.name_table(write(tmp_path / "w.woff2", b"wOF2" + b"\0" * 60)) == {}


def test_kinds_and_names(tmp_path):
    assert F.kind_of(b"OTTO....") == "otf" and F.kind_of(b"ttcf") == "ttc" and F.kind_of(b"%PDF") is None
    assert F.is_font_name("/a/B.TTF") and F.is_font_name("x.woff2") and not F.is_font_name("x.pfb")
    assert F.looks_like_font(write(tmp_path / "a.otf", b"OTTO" + b"\0" * 20))
    assert not F.looks_like_font(write(tmp_path / "b.ttf", b"#!/bin/sh\n"))
    assert not F.looks_like_font(write(tmp_path / "c.txt", b"OTTO"))


SCAN = ("{f}\x1f0\x1fKite Sans\x1fBold\x1fKite Sans Bold\x1f131727\x1fKiteSans-Bold\x1fTrueType\x1fFalse\x1f"
        "20-7e a0\x1e"
        "{v}\x1f0\x1fFlex\x1fRegular\x1fFlex Regular\x1f65536\x1fFlex\x1fCFF\x1fFalse\x1f20-7e\x1e"
        "{v}\x1f0\x1fFlex\x1f\x1f\x1f65536\x1fFlex\x1fCFF\x1fTrue\x1f20-7e\x1e"
        "{v}\x1f65537\x1fFlex\x1fBold\x1fFlex Bold\x1f65536\x1fFlex-Bold\x1fCFF\x1fFalse\x1f20-7e\x1e"
        "{w}\x1f0\x1fWave\x1f\x1f\x1f65536\x1fWave\x1fCFF\x1fTrue\x1f20-7e\x1e")


def test_fc_scan_output_is_read_and_variable_fonts_kept_once():
    text = SCAN.format(f="/f/k.ttf", v="/f/flex.otf", w="/f/wave.otf")
    faces = F.parse_scan(text)
    assert faces[0] == F.Face("/f/k.ttf", 0, "Kite Sans", "Bold", "Kite Sans Bold", "2.010", "KiteSans-Bold",
                              "TrueType", False, "20-7e a0")
    tidy = F.tidy(faces)
    assert [(f.family, f.style) for f in tidy] == [("Kite Sans", "Bold"), ("Flex", "Regular"), ("Wave", "Variable")]
    assert F.version_text("65602") == "1.001" and F.version_text("") == ""


def test_scan_asks_fc_scan_for_font_files_only():
    calls = []

    def runner(argv, timeout=60):
        calls.append(argv)
        return 0, SCAN.format(f="/f/k.ttf", v="/f/flex.otf", w="/f/wave.otf")

    assert F.scan(["/x/readme.txt"], runner) == [] and calls == []
    faces = F.scan(["/f/k.ttf", "/x/readme.txt"], runner)
    assert calls[0][:3] == ["fc-scan", "--format", F.scan_format()] and calls[0][3:] == ["/f/k.ttf"]
    assert len(faces) == 3


def test_sample_text_for_symbol_fonts():
    assert F.sample_text(F.charset_ranges("20-7e a0-17f")) == F.SAMPLE
    symbols = F.sample_text(F.charset_ranges("e000-e00f"))
    assert symbols and all(0xE000 <= ord(c) <= 0xE00F for c in symbols if c != " ")


@pytest.mark.skipif(shutil.which("fc-scan") is None, reason="fontconfig's tools are not installed")
def test_real_fc_scan_of_an_installed_font():
    rc, out = F.run(["fc-list", "--format", "%{file}\n", ":fontformat=TrueType"])
    files = [f for f in out.splitlines() if f.endswith(".ttf")]
    if not files:
        pytest.skip("no TrueType font installed")
    faces = F.scan(files[:1])
    assert faces and faces[0].family and faces[0].file == files[0]


# -------------------------------------------------------- installed or not --
KNOWN = [F.Installed("/usr/share/fonts/truetype/k/KiteSans-Bold.ttf", 0, "Kite Sans", "Bold"),
         F.Installed("/usr/share/fonts/truetype/k/KiteSans.ttf", 0, "Kite Sans", "Regular")]


def test_already_installed_and_by_whom(sandbox):
    bold = F.Face("/tmp/k.ttf", 0, "Kite Sans", "Bold", "", "", "", "TrueType", False, "")
    italic = bold._replace(style="Italic")
    assert F.state_of([bold], KNOWN) == ("installed", [KNOWN[0].file])
    assert F.state_of([italic], KNOWN) == ("new", [])
    assert F.state_of([bold, italic], KNOWN)[0] == "some"
    mine = os.path.join(str(sandbox / "data"), "fonts", "Mine.ttf")
    everyone = os.path.join(str(sandbox / "system-fonts"), "All.ttf")
    assert F.where(mine) == "user" and F.where(everyone) == "system" and F.where(KNOWN[0].file) == "os"
    assert F.removable_files([mine, everyone, KNOWN[0].file]) == [mine, everyone]
    assert [f for f, _i in F.families(KNOWN)] == ["Kite Sans"]


def test_fc_list_output_is_read():
    text = "/a.ttf\x1f0\x1fA\\-B\x1fRegular\x1e/b.otf\x1f65537\x1fB\x1fBold\x1e"
    assert F.parse_list(text) == [F.Installed("/a.ttf", 0, "A-B", "Regular"), F.Installed("/b.otf", 65537, "B", "Bold")]


# ----------------------------------------------------- install, uninstall --
def test_install_for_you_copies_and_refreshes_that_folder_only(sandbox):
    calls = []

    def runner(argv, timeout=60):
        calls.append(argv)
        return 0, ""

    a = write(sandbox / "dl" / "Kite.ttf", sfnt(FONT))
    fake = write(sandbox / "dl" / "evil.ttf", b"#!/bin/sh\nrm -rf ~\n")
    done, failed = F.install_user([a, fake], runner)
    folder = os.path.join(str(sandbox / "data"), "fonts")
    assert done == [os.path.join(folder, "Kite.ttf")] and failed == [(fake, "not a font file")]
    assert calls == [["fc-cache", folder]]
    # the same file again is not copied twice; another file of that name is
    assert F.install_user([a], runner)[0] == [os.path.join(folder, "Kite.ttf")]
    b = write(sandbox / "other" / "Kite.ttf", sfnt(FONT[:2]))
    assert F.install_user([b], runner)[0] == [os.path.join(folder, "Kite (2).ttf")]


def test_uninstall_for_you_only_touches_your_fonts(sandbox):
    folder = sandbox / "data" / "fonts"
    mine = write(folder / "Kite.ttf", sfnt(FONT))
    elsewhere = write(sandbox / "elsewhere" / "Other.ttf", sfnt(FONT))
    os.symlink(elsewhere, str(folder / "Link.ttf"))
    sneaky = os.path.join(str(folder), "..", "..", "elsewhere", "Other.ttf")
    done, failed = F.uninstall_user([mine, elsewhere, str(folder / "Link.ttf"), sneaky], runner=lambda *a, **k: (0, ""))
    assert done == [mine] and len(failed) == 3
    assert os.path.exists(elsewhere) and not os.path.exists(mine)


def test_for_everyone_goes_through_pkexec_and_the_helper(sandbox):
    calls = []

    def runner(argv, timeout=60):
        calls.append(argv)
        return 126, ""

    ok, words = F.install_system(["rel/Kite.ttf"], runner)
    assert not ok and "password" in words
    assert calls[0][:3] == ["pkexec", str(sandbox / "no-helper"), "install"] and os.path.isabs(calls[0][3])
    assert F.uninstall_system(["/usr/share/fonts/x.ttf"], runner) == (False, "Nothing to remove")


# -------------------------------------------------------- the root helper --
def test_helper_installs_a_font_and_refuses_everything_else(tmp_path, monkeypatch):
    monkeypatch.setattr(HELPER, "refresh", lambda folder=None: None)
    folder = str(tmp_path / "fonts-kite")
    good = write(tmp_path / "in" / "Kite.ttf", sfnt(FONT))
    assert HELPER.main(["x", "install", good], folder=folder, as_root=True) == 0
    assert os.path.isfile(os.path.join(folder, "Kite.ttf"))
    assert oct(os.stat(os.path.join(folder, "Kite.ttf")).st_mode & 0o777) == "0o644"

    shadow = write(tmp_path / "secret", b"root:x:0:0\n")
    text_named_font = write(tmp_path / "in" / "passwd.ttf", b"root:x:0:0\n")
    os.symlink(shadow, str(tmp_path / "in" / "link.ttf"))
    os.symlink(good, str(tmp_path / "in" / "link-to-font.ttf"))
    os.makedirs(str(tmp_path / "in" / "dir.ttf"))
    for bad in (text_named_font, str(tmp_path / "in" / "link.ttf"), str(tmp_path / "in" / "link-to-font.ttf"),
                str(tmp_path / "in" / "dir.ttf"), "in/Kite.ttf", shadow, str(tmp_path / "in" / "missing.ttf")):
        assert HELPER.main(["x", "install", bad], folder=folder, as_root=True) == 3, bad
    # all or nothing: one bad file and none is written
    other = write(tmp_path / "in" / "Other.otf", sfnt(FONT, magic=b"OTTO"))
    assert HELPER.main(["x", "install", other, text_named_font], folder=folder, as_root=True) == 3
    assert sorted(os.listdir(folder)) == ["Kite.ttf"]
    assert HELPER.main(["x", "install", good], folder=folder, as_root=False) == 1
    assert HELPER.main(["x", "format", good], folder=folder, as_root=True) == 2


def test_helper_removes_only_plain_names_in_its_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(HELPER, "refresh", lambda folder=None: None)
    folder = tmp_path / "fonts-kite"
    write(folder / "Kite.ttf", sfnt(FONT))
    outside = write(tmp_path / "keep" / "Outside.ttf", sfnt(FONT))
    os.symlink(outside, str(folder / "Link.ttf"))
    write(folder / "notes.txt", b"x")
    for bad in ("../keep/Outside.ttf", "sub/Kite.ttf", "..", ".", ".hidden.ttf", "Link.ttf", "notes.txt",
                "/etc/passwd", "Missing.ttf", ""):
        assert HELPER.main(["x", "remove", bad], folder=str(folder), as_root=True) in (2, 3), bad
    assert os.path.exists(outside) and os.path.exists(str(folder / "Kite.ttf"))
    assert HELPER.main(["x", "remove", "Kite.ttf"], folder=str(folder), as_root=True) == 0
    assert not os.path.exists(str(folder / "Kite.ttf"))


def test_helper_refuses_a_folder_that_is_a_link(tmp_path, monkeypatch):
    monkeypatch.setattr(HELPER, "refresh", lambda folder=None: None)
    real = tmp_path / "real"
    real.mkdir()
    os.symlink(str(real), str(tmp_path / "fonts-kite"))
    good = write(tmp_path / "in" / "Kite.ttf", sfnt(FONT))
    assert HELPER.main(["x", "install", good], folder=str(tmp_path / "fonts-kite"), as_root=True) == 3
    assert os.listdir(str(real)) == []


def test_helper_script_and_policy():
    path = os.path.join(PKG, "usr", "lib", "kite", "kite-font-install")
    assert os.access(path, os.X_OK)
    assert HELPER.FOLDER == F.SYSTEM_DIR
    policy = open(os.path.join(PKG, "usr", "share", "polkit-1", "actions", "org.kiteos.fonts.policy")).read()
    assert "/usr/lib/kite/kite-font-install" in policy and "<allow_active>auth_admin_keep</allow_active>" in policy
    # as org.kiteos.storage: the password is kept only for the person at the computer
    assert "<allow_any>auth_admin</allow_any>" in policy and "<allow_inactive>auth_admin</allow_inactive>" in policy
    r = subprocess.run([sys.executable, path, "install", "/nonexistent.ttf"], capture_output=True)
    assert r.returncode in (1, 3)                       # not root: refused before anything


# ------------------------------------------------------ opening, registry --
def test_font_files_open_in_font_viewer():
    desktop = open(os.path.join(PKG, "usr", "share", "applications", "kite-fonts.desktop")).read()
    listed = [l for l in desktop.splitlines() if l.startswith("MimeType=")][0][9:].strip(";").split(";")
    assert set(listed) == set(F.MIME_TYPES)
    assert "Exec=kite-fonts %F" in desktop and "StartupWMClass=kite-fonts\n" in desktop
    defaults = open(os.path.join(PKG, "etc", "xdg", "mimeapps.list")).read()
    for mime in ("font/ttf", "font/otf", "font/collection", "font/woff", "font/woff2"):
        assert "\n%s=kite-fonts.desktop\n" % mime in defaults
    from kiteapps import apphost
    assert apphost.APPS["fonts"]["app_id"] == "org.kiteos.Fonts"


def test_command_line():
    app = load_script("kite_fonts_app", os.path.join(APPS, "kite-fonts"))
    assert app.parse_args(["a.ttf", "b.otf"]) == (["a.ttf", "b.otf"], None)
    assert app.parse_args(["--family", "Kite Sans"]) == ([], "Kite Sans")
    assert app.parse_args(["--family=Inter", "x.ttf"]) == (["x.ttf"], "Inter")


def test_settings_font_list(monkeypatch):
    from kitesettings import looks
    monkeypatch.delenv("XDG_DATA_HOME")
    text = ("Kite Sans\x1fBold\x1f/home/u/.local/share/fonts/k.ttf\x1f20-7e\x1e"
            "Kite Sans\x1fRegular\x1f/home/u/.local/share/fonts/kr.ttf\x1f20-7e\x1e"
            "Dingbats\x1fRegular\x1f/usr/share/fonts/d.otf\x1f20 2700-27bf\x1e"
            "alpha\x1fRegular\x1f/usr/local/share/fonts/kite/a.ttf\x1f20-7e\x1e")
    fams = looks.parse_font_families(text)
    assert [f[0] for f in fams] == ["alpha", "Dingbats", "Kite Sans"]
    assert fams[2][1] == ["Bold", "Regular"] and fams[2][3] and not fams[1][3]
    assert looks.font_source(fams[2][2], home="/home/u") == "you"
    assert looks.font_source(fams[0][2]) == "everyone" and looks.font_source(fams[1][2]) == ""


# ------------------------------------------------------------ drawing it --
def installed_ttf():
    if shutil.which("fc-list") is None:
        return None
    _rc, out = F.run(["fc-list", "--format", "%{file}\n", ":fontformat=TrueType"])
    files = [f for f in out.splitlines() if f.endswith(".ttf")]
    return files[0] if files else None


def test_private_font_map_holds_only_that_file(tmp_path):
    pytest.importorskip("gi")
    source = installed_ttf()
    if source is None:
        pytest.skip("no TrueType font installed")
    from kiteapps import fontmap
    from gi.repository import PangoCairo
    face = F.scan([source])[0]
    fonts = fontmap.FileFonts(source)
    assert fonts.error is None
    own = [f for f in fonts.families() if f not in ("Monospace", "Sans", "Serif", "System-ui")]
    assert own == [face.family]
    before = len(PangoCairo.FontMap.get_default().list_families())
    assert len(PangoCairo.FontMap.get_default().list_families()) == before
    bad = fontmap.FileFonts(write(tmp_path / "bad.ttf", b"nope"))
    assert bad.map is None and bad.error


def test_viewer_window_says_installed_for_a_copy_of_a_system_font(tmp_path):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check()[0]:
        pytest.skip("no display")
    source = installed_ttf()
    if source is None:
        pytest.skip("no TrueType font installed")
    copy = str(tmp_path / os.path.basename(source))
    shutil.copyfile(source, copy)
    mod = load_script("kite_fonts_app2", os.path.join(APPS, "kite-fonts"))
    app = mod.make_app()
    import time
    from gi.repository import Gio

    class CL:
        def get_arguments(self):
            return ["kite-fonts", copy]

        def create_file_for_arg(self, a):
            return Gio.File.new_for_path(a)

    app.register(None)
    app.do_command_line(CL())
    win = app.get_windows()[-1]
    deadline = time.time() + 20
    while not win.faces and time.time() < deadline:
        Gtk.main_iteration_do(False)
    for _ in range(50):
        Gtk.main_iteration_do(False)
    assert win.faces and win.title_label.get_text()
    assert win.state_box.get_visible() and not win.install.get_visible() and not win.uninstall.get_visible()
    assert win.state.get_text() == "Installed with KiteOS"
    win.destroy()


def test_settings_show_all_adds_rows_a_batch_at_a_time():
    """Show all with hundreds of families: the first rows at once, the rest
    a batch per idle turn (each row loads its own font), and a new search
    stops the old list."""
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    if not Gtk.init_check()[0]:
        pytest.skip("no display")
    from kitesettings import fontlist
    families = [("Family %03d" % i, ["Regular"], ["/usr/share/fonts/f%d.ttf" % i], True) for i in range(300)]
    panel = fontlist.FontsPanel()
    panel.fill(families)
    assert len(panel.card.get_children()) == fontlist.SHOWN and not panel.filler
    panel.toggle_all()
    assert len(panel.card.get_children()) == fontlist.SHOWN and panel.filler
    turns = 0
    while panel.filler and turns < 1000:
        GLib.MainContext.default().iteration(False)
        turns += 1
    assert len(panel.card.get_children()) == 300
    assert turns >= (300 - fontlist.SHOWN) // fontlist.BATCH
    panel.toggle_all()                                   # back to SHOWN
    panel.toggle_all()                                   # again, then a search before it is done
    panel.search.set_text("123")
    panel.show_rows()
    for _ in range(50):
        GLib.MainContext.default().iteration(False)
    assert [r.title.get_text() for r in panel.card.get_children()] == ["Family 123"]
    panel.stop()
    assert not panel.filler and not panel.pending


def test_helper_streams_each_copy_and_never_holds_the_fonts_in_memory(tmp_path, monkeypatch):
    """Up to 256 files of up to 100 MB on a 4 GB computer: every file is
    checked first (as before), then copied from its checked fd a megabyte
    at a time."""
    import tracemalloc
    monkeypatch.setattr(HELPER, "refresh", lambda folder=None: None)
    folder = str(tmp_path / "fonts-kite")
    paths = []
    for i in range(5):
        data = sfnt(FONT) + bytes([i]) * (3 * 1024 * 1024)
        paths.append(write(tmp_path / "in" / ("Big%d.ttf" % i), data))
    tracemalloc.start()
    try:
        assert HELPER.main(["x", "install"] + paths, folder=folder, as_root=True) == 0
        _now, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 4 * 1024 * 1024, peak                    # was 15 MB and more: every font at once
    for p in paths:
        with open(p, "rb") as a, open(os.path.join(folder, os.path.basename(p)), "rb") as b:
            assert a.read() == b.read()
    # the same file again is recognised by content, chunk by chunk
    assert HELPER.main(["x", "install", paths[0]], folder=folder, as_root=True) == 0
    assert sorted(os.listdir(folder)) == ["Big%d.ttf" % i for i in range(5)]
    assert HELPER.MAX_FILES <= 256
    too_many = ["x", "install"] + [paths[0]] * (HELPER.MAX_FILES + 1)
    assert HELPER.main(too_many, folder=folder, as_root=True) == 2


def test_helper_refuses_a_file_that_stops_being_a_font_after_the_check(tmp_path, monkeypatch):
    monkeypatch.setattr(HELPER, "refresh", lambda folder=None: None)
    folder = tmp_path / "fonts-kite"
    folder.mkdir()
    path = write(tmp_path / "in" / "Swap.ttf", sfnt(FONT))
    fd, _size = HELPER.open_font(path)
    try:
        with open(path, "r+b") as f:                           # rewritten in place after the check
            f.write(b"#!/b")
        with pytest.raises(HELPER.Refused):
            HELPER.copy_font(fd, str(folder / "Swap.ttf"))
    finally:
        os.close(fd)
    assert os.listdir(str(folder)) == []


def test_woff_name_table_is_unpacked_with_a_limit(tmp_path):
    """A WOFF whose name table unpacks to far more than it says (or says it
    is huge) is refused, without unpacking it all on the main loop."""
    import tracemalloc
    table = name_table(FONT)
    bomb = zlib.compress(b"\0" * (64 * 1024 * 1024), 9)
    header = b"wOFF" + struct.pack(">LLHHLHHLLLLL", 0x00010000, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    entry = struct.pack(">4sLLLL", b"name", len(header) + 20, len(bomb), len(table) + 100, 0)
    path = write(tmp_path / "bomb.woff", header + entry + bomb)
    tracemalloc.start()
    try:
        assert F.name_table(path) == {}
        _now, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 8 * 1024 * 1024, peak
    huge = struct.pack(">4sLLLL", b"name", len(header) + 20, len(bomb), 200 * 1024 * 1024, 0)
    assert F.name_table(write(tmp_path / "huge.woff", header + huge + bomb)) == {}
    # a proper one still reads
    assert F.name_table(write(tmp_path / "ok.woff", woff(FONT)))["family"] == "Kite Sans"
