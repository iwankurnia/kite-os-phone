"""Text Editor: encoding detection and safe saving (no GTK)."""
import os
import stat
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                "usr", "lib", "kite", "apps"))
from kiteapps import textio  # noqa: E402


def test_utf8_and_newlines(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes("héllo\r\nwörld\r\n".encode())
    text, enc, nl = textio.read_text(str(p))
    assert (text, enc, nl) == ("héllo\nwörld\n", "utf-8", "\r\n")
    p.write_bytes(b"one\ntwo\n")
    assert textio.read_text(str(p))[2] == "\n"
    p.write_bytes(b"one\rtwo\r")
    assert textio.read_text(str(p)) == ("one\ntwo\n", "utf-8", "\r")
    p.write_bytes(b"")
    assert textio.read_text(str(p)) == ("", "utf-8", "\n")


def test_bom_and_utf16(tmp_path):
    p = tmp_path / "b.txt"
    p.write_bytes(b"\xef\xbb\xbfhi")
    assert textio.read_text(str(p))[:2] == ("hi", "utf-8-sig")
    p.write_bytes("hi there".encode("utf-16"))
    assert textio.read_text(str(p))[:2] == ("hi there", "utf-16")


def test_latin1_kept(tmp_path):
    p = tmp_path / "c.txt"
    p.write_bytes("café".encode("latin-1"))
    text, enc, _ = textio.read_text(str(p))
    assert (text, enc) == ("café", "iso-8859-1")
    textio.write_text(str(p), text, enc, "\n")
    assert p.read_bytes() == "café".encode("latin-1")


def test_binary_refused(tmp_path):
    p = tmp_path / "d.bin"
    p.write_bytes(b"\x7fELF\x00\x01\x02" * 50)
    with pytest.raises(textio.NotText):
        textio.read_text(str(p))
    p.write_bytes(bytes(range(1, 30)) * 40)           # many control characters, no NUL
    with pytest.raises(textio.NotText):
        textio.read_text(str(p))


def test_safe_save_keeps_mode_and_leaves_no_temp(tmp_path):
    p = tmp_path / "e.sh"
    p.write_text("old")
    os.chmod(p, 0o750)
    textio.write_text(str(p), "new\nline\n", "utf-8", "\r\n")
    assert p.read_bytes() == b"new\r\nline\r\n"
    assert stat.S_IMODE(os.stat(p).st_mode) == 0o750
    assert os.listdir(tmp_path) == ["e.sh"]


def test_save_new_file_and_symlink(tmp_path):
    p = tmp_path / "new.txt"
    textio.write_text(str(p), "x")
    assert p.read_text() == "x"
    link = tmp_path / "link.txt"
    link.symlink_to(p)
    textio.write_text(str(link), "y")
    assert link.is_symlink() and p.read_text() == "y"


def test_failed_save_removes_temp(tmp_path):
    with pytest.raises(OSError):
        textio.write_text(str(tmp_path / "missing" / "f.txt"), "x")
    assert os.listdir(tmp_path) == []


def test_helpers(tmp_path):
    assert textio.display_name(None) == "Untitled"
    assert textio.display_name("/a/b/c.py") == "c.py"
    a = tmp_path / "a"
    a.write_text("")
    assert textio.same_file(str(a), str(tmp_path / "." / "a"))


@pytest.mark.skipif(os.getuid() == 0, reason="root may write everything")
def test_a_read_only_file_is_not_written_over(tmp_path):
    p = tmp_path / "a.txt"
    p.write_bytes(b"mine")
    os.chmod(p, 0o444)
    with pytest.raises(PermissionError):
        textio.write_text(str(p), "yours")
    assert p.read_bytes() == b"mine" and os.listdir(tmp_path) == ["a.txt"]
    (tmp_path / "link").symlink_to("a.txt")
    with pytest.raises(PermissionError):
        textio.write_text(str(tmp_path / "link"), "yours")


def test_a_name_that_is_no_utf8_is_shown():
    textio.display_name("/m/caf\udce9.txt").encode("utf-8")
    assert textio.display_name(None) == "Untitled"
