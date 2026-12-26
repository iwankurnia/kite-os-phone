"""Terminal: argument parsing and preferences (no GTK)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                "usr", "lib", "kite", "apps"))
from kiteapps import termargs  # noqa: E402


def test_defaults():
    o = termargs.parse_args([])
    assert o == {"working_directory": None, "hold": False, "title": None, "command": None}


def test_command_takes_the_rest():
    o = termargs.parse_args(["-e", "htop", "--hold", "-d", "1"])
    assert o["command"] == ["htop", "--hold", "-d", "1"] and not o["hold"]
    o = termargs.parse_args(["--hold", "-x", "sh", "-c", "echo hi"])
    assert o["hold"] and o["command"] == ["sh", "-c", "echo hi"]


def test_double_dash_after_e():
    assert termargs.parse_args(["-e", "--", "ls", "-l"])["command"] == ["ls", "-l"]


def test_working_directory(tmp_path):
    assert termargs.parse_args(["--working-directory", str(tmp_path)])["working_directory"] == str(tmp_path)
    assert termargs.parse_args(["-w", str(tmp_path), "-T", "Build"])["title"] == "Build"
    with pytest.raises(ValueError):
        termargs.parse_args(["--working-directory", str(tmp_path / "nope")])


def test_bad_usage():
    with pytest.raises(ValueError):
        termargs.parse_args(["-e"])
    with pytest.raises(ValueError):
        termargs.parse_args(["--nonsense"])


def test_hold_command_shape():
    c = termargs.hold_command(["ls", "-l"])
    assert c[:2] == ["/bin/sh", "-c"] and c[-2:] == ["ls", "-l"]


def test_user_shell_exists():
    assert os.path.exists(termargs.user_shell())


def test_prefs_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert termargs.load_prefs() == {"font_size": 11, "palette": "dark"}
    termargs.save_prefs({"font_size": 14, "palette": "light"})
    assert termargs.load_prefs() == {"font_size": 14, "palette": "light"}
    with open(tmp_path / "kite" / "terminal.json") as f:
        assert json.load(f)["font_size"] == 14


def test_prefs_are_cleaned(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "kite").mkdir()
    (tmp_path / "kite" / "terminal.json").write_text('{"font_size": 999, "palette": "pink"}')
    assert termargs.load_prefs() == {"font_size": 40, "palette": "dark"}
    (tmp_path / "kite" / "terminal.json").write_text("not json")
    assert termargs.load_prefs() == {"font_size": 11, "palette": "dark"}
    (tmp_path / "kite" / "terminal.json").write_text("[1]")
    assert termargs.load_prefs()["palette"] == "dark"


def test_palettes_complete():
    for p in termargs.PALETTES:
        assert len(termargs.PALETTE_COLOURS[p]["colours"]) == 16


def test_an_address_nothing_opens_is_said():
    title, text = termargs.no_app_words("mailto:me@example.org", "Operation not supported")
    assert title == "No app for mail" and "“me@example.org”" in text and "App Centre" in text
    title, text = termargs.no_app_words("https://example.org/" + "x" * 300, "No application is registered.")
    assert text.endswith("No application is registered.") and len(text) < 200
    assert "“sip:”" in termargs.no_app_words("sip:me@example.org", "x")[1]
    source = open(os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps", "kite-terminal")).read()
    assert "no_app_words(url" in source


def test_a_mail_address_can_be_clicked():
    import re
    found = [m.group(0) for m in re.finditer(termargs.MAIL_RE, "Write to me.too@mail.example.org, or mailto:a@b.co.")]
    assert found == ["me.too@mail.example.org", "mailto:a@b.co"]
    for prompt in ("eyvan@kite-os:~$ ls", "me@laptop.local:~$", "git@github.com:me/repo.git", "a@b", "root@10.0.0.1"):
        assert re.search(termargs.MAIL_RE, prompt) is None, prompt
    assert termargs.address("a@b.co") == "mailto:a@b.co" and termargs.address("https://b.co/a@b") == "https://b.co/a@b"
    assert termargs.address("mailto:a@b.co") == "mailto:a@b.co"
