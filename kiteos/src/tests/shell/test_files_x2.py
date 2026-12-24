"""Files, the polish round (x-s2): archive contents with sizes and folders
(A4-30), right-to-left names (A4-28) and Computer's drive figures (A4-29).
Only what needs no screen."""
import io
import os
import sys
import tarfile
import zipfile

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
sys.path.insert(0, os.path.join(ROOT, "usr", "lib", "kite", "apps"))
sys.path.insert(0, os.path.join(ROOT, "usr", "lib", "kite", "ui"))
from kitefiles import archive, names  # noqa: E402


def make_zip(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Report/", "")
        z.writestr("Report/summary.pdf", b"x" * 1200)
        z.writestr("Report/figures/chart.png", b"x" * 300)
        z.writestr("notes.txt", "hello")


def test_zip_details_and_tree(tmp_path):
    path = str(tmp_path / "r.zip")
    make_zip(path)
    details = archive.list_details(path)
    assert {d["name"] for d in details} == {"Report/", "Report/summary.pdf", "Report/figures/chart.png", "notes.txt"}
    assert next(d for d in details if d["name"] == "Report/summary.pdf")["size"] == 1200
    tree = archive.build_tree(details)
    assert [n["name"] for n in tree] == ["Report", "notes.txt"]          # folders first
    report = tree[0]
    assert report["dir"] and report["size"] == 1500
    assert [n["name"] for n in report["children"]] == ["figures", "summary.pdf"]
    figures = report["children"][0]
    assert figures["dir"] and figures["children"][0]["path"] == "Report/figures/chart.png"
    assert archive.summary(details) == (3, 2, 1505)


def test_tar_details(tmp_path):
    path = str(tmp_path / "r.tar.gz")
    with tarfile.open(path, "w:gz") as t:
        data = b"abc" * 10
        info = tarfile.TarInfo("./top/a.txt")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
    details = archive.list_details(path)
    assert details[0]["size"] == 30 and not details[0]["dir"]
    tree = archive.build_tree(details)
    assert tree[0]["name"] == "top" and tree[0]["children"][0]["name"] == "a.txt"


def test_bsdtar_lines_and_odd_names():
    line = "-rw-r--r--  0 me     me       1234 Dec  2 10:00 a dir/b file.txt"
    assert archive.parse_verbose_line(line) == {"name": "a dir/b file.txt", "size": 1234, "dir": False,
                                                 "mtime": 0.0}
    assert archive.parse_verbose_line("drwxr-xr-x  0 me me 0 Dec  2 10:00 d/")["dir"]
    assert archive.parse_verbose_line("weird")["name"] == "weird"
    # the list only shows names (extracting is bsdtar's, which refuses ".."); "." parts go
    tree = archive.build_tree([{"name": "./x/./y.txt", "size": 1, "dir": False, "mtime": 0}])
    assert tree[0]["name"] == "x" and tree[0]["children"][0]["name"] == "y.txt"


def test_right_to_left_names_keep_their_extension_last():
    arabic = "تقرير.txt"
    assert names.ltr_name(arabic, rtl_desktop=False) == names.LRM + arabic
    assert names.ltr_name(arabic, rtl_desktop=True) == arabic
    assert names.ltr_name("report.txt", rtl_desktop=False) == "report.txt"
    assert names.ltr_name(names.LRM + arabic, rtl_desktop=False) == names.LRM + arabic
    assert names.ltr_name("", rtl_desktop=False) == ""


def test_computer_drive_figures():
    import importlib
    try:
        computer = importlib.import_module("kitefiles.computer")
    except (ImportError, ValueError):                 # no GTK here
        return
    assert computer.fullness(25, 100) == 0.75 and computer.fullness(0, 0) == 0.0
    assert computer.drive_words(12 * 10 ** 9, 64 * 10 ** 9) == "12 GB free of 64 GB"
    assert computer.drive_words(0, 0) == "Drive"
    folders = computer.home_and_folders([("DOCUMENTS", "Documents", "/home/x/Documents")])
    assert folders[0][0] == "Home" and folders[1] == ("Documents", "/home/x/Documents")
