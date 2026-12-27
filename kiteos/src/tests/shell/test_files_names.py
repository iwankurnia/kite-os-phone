"""KiteOS Files: names, sizes, sorting, path bar, clipboard, bookmarks
(kitefiles.names)."""
import os
import sys

import pytest
import time
from types import SimpleNamespace as E

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..",
                                "packages", "kite-shell", "usr", "lib", "kite", "apps"))
from kitefiles import names  # noqa: E402


def test_format_size():
    assert names.format_size(0) == "0 B"
    assert names.format_size(942) == "942 B"
    assert names.format_size(1500) == "1.5 KB"
    assert names.format_size(12_000_000) == "12 MB"
    assert names.format_size(3_400_000_000) == "3.4 GB"
    assert names.format_bytes_exact(421884) == "422 KB (421,884 bytes)"
    assert names.format_bytes_exact(1) == "1 byte"


def test_counts_and_eta():
    assert names.format_count(0, 0) == "0 files"
    assert names.format_count(1, 2) == "1 folder, 2 files"
    assert names.format_count(3, 0) == "3 folders"
    assert names.format_eta(5) == "5 s left"
    assert names.format_eta(125) == "2 min left"
    assert names.format_eta(None) == ""


def test_format_date():
    now = time.mktime((2026, 12, 1, 15, 0, 0, 0, 0, -1))
    assert names.format_date(now - 3600, now) == "Today, 14:00"
    assert names.format_date(now - 86400, now) == "Yesterday, 15:00"
    assert names.format_date(time.mktime((2026, 11, 20, 14, 40, 0, 0, 0, -1)), now) == "20 Nov, 14:40"
    assert names.format_date(time.mktime((2025, 11, 20, 14, 40, 0, 0, 0, -1)), now) == "20 Nov 2025"
    assert names.format_mode(0o754) == "rwxr-xr--"


def entry(name, is_dir=False, size=0, mtime=0, type_name=""):
    return E(name=name, is_dir=is_dir, size=size, mtime=mtime, type_name=type_name)


def test_sort_natural_folders_first():
    items = [entry("file10.txt"), entry("File2.txt"), entry("b", True), entry("a", True), entry("éclair")]
    out = [e.name for e in names.sort_entries(items)]
    assert out == ["a", "b", "éclair", "File2.txt", "file10.txt"]
    out = [e.name for e in names.sort_entries(items, descending=True)]
    assert out == ["b", "a", "file10.txt", "File2.txt", "éclair"]


def test_sort_by_size_date_type():
    items = [entry("big", size=900), entry("small", size=1), entry("dir", True), entry("mid", size=50)]
    assert [e.name for e in names.sort_entries(items, "size")] == ["dir", "small", "mid", "big"]
    items = [entry("old", mtime=1), entry("new", mtime=9)]
    assert [e.name for e in names.sort_entries(items, "date", descending=True)] == ["new", "old"]
    items = [entry("z.txt", type_name="Text"), entry("a.png", type_name="PNG image")]
    assert [e.name for e in names.sort_entries(items, "type")] == ["a.png", "z.txt"]


def test_hidden():
    assert names.is_hidden(".bashrc") and names.is_hidden("notes.txt~")
    assert not names.is_hidden("notes.txt")


def test_split_ext_and_numbered():
    assert names.split_ext("Report.pdf") == ("Report", ".pdf")
    assert names.split_ext("backup.tar.gz") == ("backup", ".tar.gz")
    assert names.split_ext(".bashrc") == (".bashrc", "")
    assert names.split_ext("Makefile") == ("Makefile", "")
    assert names.split_ext("v1.2", is_dir=True) == ("v1.2", "")
    assert names.numbered_name("Invoice.pdf", 2) == "Invoice (2).pdf"
    assert names.numbered_name("Invoice (2).pdf", 3) == "Invoice (3).pdf"
    assert names.numbered_name("site.tar.gz", 2) == "site (2).tar.gz"
    assert names.numbered_name("My.Folder", 2, is_dir=True) == "My.Folder (2)"


def test_free_name():
    taken = {"a.txt", "a (2).txt", "b (4).txt"}
    assert names.free_name("new.txt", taken.__contains__) == "new.txt"
    assert names.free_name("a.txt", taken.__contains__) == "a (3).txt"
    assert names.free_name("b (4).txt", taken.__contains__) == "b (5).txt"


def test_valid_name():
    assert names.valid_name("ok.txt") is None
    assert names.valid_name("") and names.valid_name("   ")
    assert names.valid_name("a/b") and names.valid_name("..")
    assert names.valid_name("x" * 256)


def test_crumbs():
    home = "/home/kite"
    assert names.crumbs("/home/kite", home) == [("Home", "/home/kite")]
    assert names.crumbs("/home/kite/Documents/Taxes", home) == [
        ("Home", "/home/kite"), ("Documents", "/home/kite/Documents"),
        ("Taxes", "/home/kite/Documents/Taxes")]
    assert names.crumbs("/usr/share", home) == [("/", "/"), ("usr", "/usr"), ("share", "/usr/share")]
    assert names.crumbs("/", home) == [("/", "/")]
    assert names.crumbs("/home/kitey", home)[0] == ("/", "/")
    assert names.crumbs("/media/kite/USB/x", home, {"/media/kite/USB": "USB stick"}) == [
        ("USB stick", "/media/kite/USB"), ("x", "/media/kite/USB/x")]


def test_parse_typed_path():
    assert names.parse_typed_path("~/Music", "/tmp", "/home/k") == "/home/k/Music"
    assert names.parse_typed_path("sub/../x", "/tmp", "/home/k") == "/tmp/x"
    assert names.parse_typed_path("/etc/", "/tmp") == "/etc"
    assert names.parse_typed_path("file:///etc/a%20b", "/tmp") == "/etc/a b"
    assert names.parse_typed_path("smb://nas/share", "/tmp") == "smb://nas/share"


def test_uris_round_trip():
    p = "/home/kite/Résumé #1 100%.txt"
    uri = names.path_to_uri(p)
    assert uri == "file:///home/kite/R%C3%A9sum%C3%A9%20%231%20100%25.txt"
    assert names.uri_to_path(uri) == p
    assert names.uri_to_path("smb://x/y") is None


def test_clipboard_formats():
    paths = ["/home/kite/a b.txt", "/home/kite/ü"]
    g = names.clipboard_gnome("cut", paths)
    assert g == "cut\nfile:///home/kite/a%20b.txt\nfile:///home/kite/%C3%BC"
    assert names.parse_clipboard(g) == ("cut", paths)
    u = names.clipboard_uri_list(paths)
    assert u.endswith("\r\n")
    assert names.parse_clipboard(u) == ("copy", paths)
    assert names.parse_clipboard("hello world") == (None, [])
    assert names.parse_clipboard("/etc/hosts") == ("copy", ["/etc/hosts"])
    assert names.parse_clipboard("") == (None, [])
    # words on a web page may look like Files' own list: never moved, and the window asks for them so
    assert names.parse_clipboard(g, plain=True) == ("copy", paths)
    with open(os.path.join(os.path.dirname(names.__file__), "clipboard.py")) as f:
        assert "parse_clipboard(text or \"\", plain=True)" in f.read()


def test_bookmarks():
    text = "file:///home/kite/Projects\nfile:///home/kite/My%20Stuff Stuff\nsmb://nas/share%20x\n\n"
    assert names.parse_bookmarks(text) == [
        ("file:///home/kite/Projects", "Projects"),
        ("file:///home/kite/My%20Stuff", "Stuff"),
        ("smb://nas/share%20x", "share x")]
    assert names.format_bookmarks([("file:///a", "A"), ("file:///b", "")]) == "file:///a A\nfile:///b\n"


def test_user_dirs():
    text = ('# comment\nXDG_DESKTOP_DIR="$HOME/Desktop"\nXDG_DOWNLOAD_DIR="$HOME/Unduhan"\n'
            'XDG_TEMPLATES_DIR="$HOME/"\nXDG_MUSIC_DIR="/srv/music"\n')
    assert names.parse_user_dirs(text, "/home/kite") == {
        "DESKTOP": "/home/kite/Desktop", "DOWNLOAD": "/home/kite/Unduhan", "MUSIC": "/srv/music"}


def test_is_inside(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    assert names.is_inside(str(tmp_path / "a" / "b"), str(tmp_path / "a"))
    assert names.is_inside(str(tmp_path / "a"), str(tmp_path / "a"))
    assert not names.is_inside(str(tmp_path / "ab"), str(tmp_path / "a"))
    os.symlink(str(tmp_path / "a"), str(tmp_path / "l"))
    assert names.is_inside(str(tmp_path / "l" / "b"), str(tmp_path / "a"))


def test_numbers_before_letters():
    items = [entry("project", True), entry("5000 files", True), entry("b.txt"), entry("10 things.txt"),
             entry("9 lives.txt")]
    assert [e.name for e in names.sort_entries(items)] == [
        "5000 files", "project", "9 lives.txt", "10 things.txt", "b.txt"]


@pytest.mark.parametrize("typed,uri", [
    (r"\\nas\My files\2026", "smb://nas/My%20files/2026"), (r"\\nas", "smb://nas/"), ("//nas/music", "smb://nas/music"),
    ("nas/music", "smb://nas/music"), ("sftp://server/srv", "sftp://server/srv"), ("192.168.1.5/share", "smb://192.168.1.5/share"),
    ("", None), ("file:///etc", None), ("../x", None), ("two words/x", None), ("smb://", None),
    ("C:\\Users", None), ("/home/me", None)])
def test_network_address_as_people_write_it(typed, uri):
    assert names.network_uri(typed) == uri


def test_a_network_bookmark_with_a_space_comes_back():
    uri = names.network_uri("smb://nas/My Folder")
    assert uri == "smb://nas/My%20Folder" and names.network_uri(uri) == uri
    assert names.parse_bookmarks(names.format_bookmarks([(uri, "")]))[0][0] == uri


def test_a_windows_address_in_the_path_field():
    assert names.parse_typed_path(r"\\nas\music", "/home/x") == "smb://nas/music"
    assert names.parse_typed_path("//usr/share", "/home/x") != "smb://usr/share"      # a path of this computer


# ----------------------------------------------- names that GTK refuses --
def test_a_name_is_shown_without_what_breaks_a_line():
    assert names.shown("a\nb\udce9\u202egpj.exe") == "a\ufffdb\ufffd\ufffdgpj.exe"
    assert names.shown("Kïte 凧.jpg") == "Kïte 凧.jpg"
    names.shown("caf\udce9").encode("utf-8")
    assert names.base("/m/caf\udce9/") == "caf\ufffd"


def test_a_path_of_any_bytes_goes_into_a_list_and_back():
    for path in ("/a/b.txt", "/a/Résumé ✓ 凧", os.fsdecode(b"/m/caf\xe9 \xff\x80.jpg")):
        row = names.row_path(path)
        row.encode("utf-8")
        assert names.path_of_row(row) == path
    assert names.crumbs(os.fsdecode(b"/m/d\xe9r"), home="/h")[-1] == ("d\ufffdr", os.fsdecode(b"/m/d\xe9r"))


def test_a_password_does_not_go_into_the_bookmarks():
    assert names.network_uri("smb://me:se@cret@nas/share") == "smb://me@nas/share"
    assert names.network_uri("sftp://me:secret@nas:2222/x") == "sftp://me@nas:2222/x"
    assert names.network_uri("ftp://nas:2121/share") == "ftp://nas:2121/share"
    assert names.network_uri("smb://me@nas/a:b") == "smb://me@nas/a:b"
    # one that an older KiteOS wrote goes too, as the address and as a name
    assert names.parse_bookmarks("smb://me:secret@nas/share smb://me:secret@nas/share\n") == [
        ("smb://me@nas/share", "smb://me@nas/share")]


def test_a_new_file_goes_where_sorting_would_put_it():
    import random
    rnd = random.Random(3)
    entries = [E(name="%s %d%s" % (rnd.choice(("Photo", "photo", "Été", "zebra", "10")), rnd.randrange(40), x),
                 is_dir=rnd.random() < 0.2, size=rnd.randrange(5), mtime=rnd.randrange(5), ctime=0,
                 type_name=rnd.choice("abc")) for x in "abcdefgh" for _ in range(8)]
    for key in names.SORT_KEYS:
        for descending in (False, True):
            order = []
            for e in entries:
                order.insert(names.place_for(e, order, key, descending), e)
            want = names.sort_entries(entries, key, descending)
            assert [(e.name, e.is_dir, e.size) for e in order] == [(e.name, e.is_dir, e.size) for e in want], key


def test_a_folder_over_ssh_has_the_program_it_needs():
    """"Add a network folder" offers sftp://, and gvfs starts "ssh" for it."""
    assert names.network_uri("sftp://nas/photos") == "sftp://nas/photos"
    control = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "DEBIAN", "control")
    with open(control, encoding="utf-8") as f:
        depends = f.read().split("\nDepends:", 1)[1].split("\nRecommends:", 1)[0]
    assert "openssh-client" in [d.strip() for d in depends.split(",")]
