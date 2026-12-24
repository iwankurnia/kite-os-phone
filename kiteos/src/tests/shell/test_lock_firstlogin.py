"""First login (kite-shell-init): the X11 session's keyboard layout is carried
over, and the accent colour is applied before the desktop shows. Also the
lock and login screens' finger-or-face words (kitelock/signin.py)."""
import importlib.machinery
import importlib.util
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)

from kitelock import signin  # noqa: E402

LAYOUT = """<?xml version="1.0" encoding="UTF-8"?>
<channel name="keyboard-layout" version="1.0">
  <property name="Default" type="empty">
    <property name="XkbDisable" type="bool" value="%s"/>
    <property name="XkbLayout" type="string" value="de,us"/>
    <property name="XkbVariant" type="string" value="nodeadkeys,"/>
    <property name="XkbOptions" type="empty">
      <property name="Group" type="string" value="grp:alt_shift_toggle"/>
    </property>
  </property>
</channel>
"""


def load_init(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    path = os.path.join(SHELL, "kite-shell-init")
    loader = importlib.machinery.SourceFileLoader("kite_shell_init_%d" % id(tmp_path), path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def write_layout(tmp_path, disabled):
    folder = tmp_path / "config" / "xfce4" / "xfconf" / "xfce-perchannel-xml"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "keyboard-layout.xml").write_text(LAYOUT % ("true" if disabled else "false"))


def test_x11_layout_is_read(tmp_path, monkeypatch):
    write_layout(tmp_path, disabled=False)
    init = load_init(tmp_path, monkeypatch)
    assert init.x11_keyboard() == {"xkb_layout": "de,us", "xkb_variant": "nodeadkeys,",
                                   "xkb_options": "grp:alt_shift_toggle"}


def test_x11_layout_that_followed_the_system_is_left(tmp_path, monkeypatch):
    write_layout(tmp_path, disabled=True)
    assert load_init(tmp_path, monkeypatch).x11_keyboard() == {}


def test_no_x11_settings(tmp_path, monkeypatch):
    assert load_init(tmp_path, monkeypatch).x11_keyboard() == {}


def test_layout_and_accent_are_run_at_first_login(tmp_path, monkeypatch):
    write_layout(tmp_path, disabled=False)
    log = tmp_path / "calls"
    for name in ("config", "accent"):
        tool = tmp_path / ("fake-" + name)
        tool.write_text("#!/bin/sh\necho %s \"$@\" \"prune=$KITE_ACCENT_PRUNE_AFTER\" >> %s\n" % (name, log))
        tool.chmod(0o755)
    monkeypatch.setenv("KITE_SHELL_CONFIG", str(tmp_path / "fake-config"))
    monkeypatch.setenv("KITE_ACCENT", str(tmp_path / "fake-accent"))
    monkeypatch.setenv("PATH", "/nonexistent")        # no gsettings, no kite-scale
    init = load_init(tmp_path, monkeypatch)
    assert init.main([]) == 0
    calls = log.read_text().splitlines()
    assert "config set input xkb_layout de,us prune=" in calls
    assert "config set input xkb_options grp:alt_shift_toggle prune=" in calls
    assert calls[-1] == "accent prune=0"                # before the desktop, no pause
    # A later login: the accent again (in the background), the layout not.
    log.write_text("")
    assert init.main([]) == 0
    for _ in range(50):
        if log.read_text():
            break
        time.sleep(0.05)
    assert [line.split()[0] for line in log.read_text().splitlines()] == ["accent"]


def test_white_pointer_by_default(tmp_path, monkeypatch):
    """New accounts get DMZ-White (owner, 2026-12-02), in GSettings' values
    and for the compositor; Adwaita where DMZ-White is not installed."""
    icons = tmp_path / "icons"
    for name in ("Adwaita", "DMZ-White"):
        (icons / name / "cursors").mkdir(parents=True)
    monkeypatch.setenv("KITE_ICONS_DIR", str(icons))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    log = tmp_path / "calls"
    tool = tmp_path / "fake-config"
    tool.write_text("#!/bin/sh\necho \"$@\" >> %s\n" % log)
    tool.chmod(0o755)
    monkeypatch.setenv("KITE_SHELL_CONFIG", str(tool))      # read when the script loads
    monkeypatch.setenv("KITE_ACCENT", str(tmp_path / "no-accent"))
    init = load_init(tmp_path, monkeypatch)
    assert init.interface()["cursor-theme"] == "DMZ-White"
    (icons / "DMZ-White" / "cursors").rmdir()
    assert init.interface()["cursor-theme"] == "Adwaita"
    (icons / "DMZ-White" / "cursors").mkdir()
    monkeypatch.setenv("PATH", "/nonexistent")
    assert init.main([]) == 0
    assert "set input cursor_theme DMZ-White" in log.read_text().splitlines()
    ini = (tmp_path / "config" / "gtk-3.0" / "settings.ini").read_text()
    assert "gtk-cursor-theme-name=DMZ-White" in ini


def test_signin_words_fit_one_line_and_offer_a_retry_link():
    for kind in ("fingerprint", "face"):
        assert len(signin.prompt_words(kind)) <= 34
        assert len(signin.failed_words(kind)) <= 34
    assert '<a href="%s">' % signin.RETRY_LINK in signin.retry_hint()
    assert "password" in signin.waiting_hint()
