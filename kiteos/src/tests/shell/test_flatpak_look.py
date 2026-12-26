"""KiteOS's look for Flathub's apps (owner, 2026-12-21): the exact accent
through the settings portal (kite-shell's kiteshell/portal.py, the portal's
config naming it before GTK's back end) for libadwaita apps, and the theme
mirrored in ~/.themes (kite-accent) with kite-storage's read-only Flatpak
override for GTK 3 apps. Everything in tmp_path; the D-Bus checks use a
private bus and skip without dbus-daemon or xdg-desktop-portal."""
import configparser
import os
import shutil
import subprocess
import sys
import time

import pytest

from test_theme_mode import accent, set_mode  # noqa: F401 (the fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL_PKG = os.path.join(ROOT, "packages", "kite-shell")
SHELL = os.path.join(SHELL_PKG, "usr", "lib", "kite", "shell")
PORTALS = os.path.join(SHELL_PKG, "usr", "share", "xdg-desktop-portal")
STORAGE_POSTINST = os.path.join(ROOT, "packages", "kite-storage", "DEBIAN", "postinst")
sys.path.insert(0, SHELL)

from kiteshell import portal  # noqa: E402

BLUE = (0x30, 0x51, 0x90)


# ------------------------------------------------- the portal's back end --

def test_parse_and_read_the_colour(tmp_path):
    assert portal.parse("#305190\n") == (0.1882, 0.3176, 0.5647)
    assert portal.parse("#FFFFFF") == (1.0, 1.0, 1.0)
    for bad in ("", "305190", "#30519", "#3051zz", "blue", None):
        assert portal.parse(bad) is None
    assert portal.read_colour(str(tmp_path / "none")) is None
    (tmp_path / "c").write_text("#000000\n")
    assert portal.read_colour(str(tmp_path / "c")) == (0.0, 0.0, 0.0)


def test_namespaces_as_the_portal_asks():
    assert portal.wanted([]) and portal.wanted([""])
    assert portal.wanted(["org.freedesktop.appearance"])
    assert portal.wanted(["org.freedesktop.*"]) and portal.wanted(["org.gnome.*", "org.freedesktop.*"])
    assert not portal.wanted(["org.gnome.desktop.interface"])
    assert not portal.wanted(["org.freedesktop.appearance.x"]) and not portal.wanted(["org.free*"])


class Invocation:
    def __init__(self):
        self.value = self.error = None

    def return_value(self, v):
        self.value = v

    def return_dbus_error(self, name, text):
        self.error = name


def call(p, method, *args):
    from gi.repository import GLib
    sig = {"ReadAll": "(as)", "Read": "(ss)"}.get(method, "()")
    inv = Invocation()
    p.on_call(None, ":1.1", portal.OBJECT_PATH, portal.INTERFACE, method, GLib.Variant(sig, tuple(args)), inv)
    return inv


def test_answers_only_the_accent(tmp_path):
    path = tmp_path / "accent-colour"
    path.write_text("#305190\n")
    p = portal.SettingsPortal(str(path))
    all_ = call(p, "ReadAll", ["org.freedesktop.appearance"]).value.unpack()[0]
    assert all_ == {"org.freedesktop.appearance": {"accent-color": (0.1882, 0.3176, 0.5647)}}
    assert call(p, "ReadAll", ["org.gnome.*"]).value.unpack()[0] == {}
    assert call(p, "Read", "org.freedesktop.appearance", "accent-color").value.unpack()[0] == (
        0.1882, 0.3176, 0.5647)
    # everything else is GTK's back end's: not found here, so the portal asks it
    for ns, key in (("org.freedesktop.appearance", "color-scheme"), ("org.gnome.desktop.interface", "gtk-theme")):
        assert call(p, "Read", ns, key).error == portal.NOT_FOUND
    assert p.on_get(None, None, None, None, "version").unpack() == 1
    # no colour written yet: nothing at all, never a made-up one
    q = portal.SettingsPortal(str(tmp_path / "none"))
    assert call(q, "ReadAll", []).value.unpack()[0] == {}
    assert call(q, "Read", "org.freedesktop.appearance", "accent-color").error == portal.NOT_FOUND


def test_a_new_colour_is_said_once_and_a_half_written_file_is_ignored(tmp_path, monkeypatch):
    path = tmp_path / "accent-colour"
    path.write_text("#305190\n")
    p = portal.SettingsPortal(str(path))
    said = []
    monkeypatch.setattr(p, "emit", lambda: said.append(p.colour))
    path.write_text("#107c10\n")
    p.reread()
    p.reread()                                           # the same again: quiet
    path.write_text("")                                  # being replaced
    p.reread()
    assert said == [portal.parse("#107c10")] and p.colour == portal.parse("#107c10")


def test_the_shell_starts_it_and_the_portal_asks_it_first():
    from kiteshell import app
    assert "portal" in app.MODULES
    conf = configparser.ConfigParser()
    conf.read(os.path.join(PORTALS, "kiteos-portals.conf"))
    assert conf["preferred"]["org.freedesktop.impl.portal.Settings"] == "kite;gtk"
    assert conf["preferred"]["default"] == "gtk"
    dot = configparser.ConfigParser()
    dot.read(os.path.join(PORTALS, "portals", "kite.portal"))
    assert dot["portal"]["DBusName"] == portal.BUS_NAME
    # Settings and the permission questions (kiteshell.access): nothing else is taken from GTK
    assert dot["portal"]["Interfaces"].split(";") == [portal.INTERFACE, "org.freedesktop.impl.portal.Access"]
    assert "UseIn" not in dot["portal"]                          # used where the config names it, nowhere else


def numbers(text):
    import re
    return [round(float(n), 4) for n in re.findall(r"[0-9]+\.[0-9]+", text)]


def tool(name):
    return shutil.which(name) or (os.path.exists(name) and name)


@pytest.mark.skipif(not (tool("dbus-daemon") and tool("/usr/libexec/xdg-desktop-portal")),
                    reason="needs dbus-daemon and xdg-desktop-portal")
def test_on_a_private_bus_the_portal_merges_it_and_passes_changes_on(tmp_path):
    """The real xdg-desktop-portal, KiteOS's config and .portal file, this
    back end in a process of its own (as the shell), on a private bus. GTK's
    back end is not started (no screen): the portal then has KiteOS's alone,
    which is what this checks (the merge with GTK's was checked by hand)."""
    portals = tmp_path / "portals"
    portals.mkdir()
    shutil.copy(os.path.join(PORTALS, "portals", "kite.portal"), portals)
    conf = open(os.path.join(PORTALS, "kiteos-portals.conf")).read().replace("kite;gtk", "kite")
    (portals / "kiteos-portals.conf").write_text(conf)
    colour = tmp_path / "config" / "kite" / "accent-colour"
    colour.parent.mkdir(parents=True)
    colour.write_text("#305190\n")
    bus = subprocess.Popen(["dbus-daemon", "--session", "--nofork", "--print-address"], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, text=True)
    address = bus.stdout.readline().strip()
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "DBUS_SESSION_BUS_ADDRESS": address,
           "XDG_CONFIG_HOME": str(tmp_path / "config"), "XDG_DESKTOP_PORTAL_DIR": str(portals),
           "XDG_CURRENT_DESKTOP": "KiteOS", "PYTHONPATH": SHELL, "LANG": "C.UTF-8",
           "XDG_RUNTIME_DIR": str(tmp_path)}
    backend = subprocess.Popen([sys.executable, "-c",
                                "from gi.repository import GLib; from kiteshell import portal;"
                                "p = portal.SettingsPortal(); assert p.start(); GLib.MainLoop().run()"], env=env)
    procs = [bus, backend]
    try:
        time.sleep(1)
        procs.append(subprocess.Popen(["/usr/libexec/xdg-desktop-portal", "-r"], env=env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        gdbus = ["gdbus", "call", "--session", "-d", "org.freedesktop.portal.Desktop",
                 "-o", "/org/freedesktop/portal/desktop", "-m"]
        out = ""
        for _ in range(20):
            out = subprocess.run(gdbus + ["org.freedesktop.portal.Settings.ReadOne", "org.freedesktop.appearance",
                                          "accent-color"], env=env, capture_output=True, text=True).stdout
            if out:
                break
            time.sleep(0.5)
        assert numbers(out) == [0.1882, 0.3176, 0.5647], out
        monitor = subprocess.Popen(["gdbus", "monitor", "--session", "-d", "org.freedesktop.portal.Desktop"],
                                   env=env, stdout=subprocess.PIPE, text=True)
        procs.append(monitor)
        time.sleep(1)
        colour.write_text("#107c10\n")
        seen = ""
        deadline = time.time() + 10
        while time.time() < deadline and "SettingChanged" not in seen:
            seen += monitor.stdout.readline()
        changed = [line for line in seen.splitlines() if "SettingChanged" in line][0]
        assert "'org.freedesktop.appearance', 'accent-color'" in changed
        assert numbers(changed.split("accent-color")[1]) == [0.0627, 0.4863, 0.0627], changed
    finally:
        for p in reversed(procs):
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


# ------------------------------------------------------------ kite-accent --

def test_the_light_base_accent_goes_to_the_portal_in_every_mode(accent):
    path = accent.config / "kite" / "accent-colour"
    for mode in ("light", "dark", "mixed"):
        set_mode(accent, mode)
        accent.apply(BLUE, "/pic.jpg")
        assert path.read_text() == "#305190\n"            # libadwaita makes its own dark-window shade
    # a theme chosen in Settings still gets the accent for libadwaita apps
    accent.settings["gtk-theme"] = "HighContrast"
    accent.apply((0x10, 0x7C, 0x10), None)
    assert path.read_text() == "#107c10\n"
    inode = os.stat(path).st_ino
    assert accent.write_portal_accent((0x10, 0x7C, 0x10)) is False and os.stat(path).st_ino == inode


def add_pictures(accent, tmp_path):
    """Pictures in the stand-in Fluent-Light that a theme copy links to."""
    for gtk in ("gtk-3.0", "gtk-4.0"):
        assets = tmp_path / "Fluent-Light" / gtk / "assets"
        (assets / "scalable").mkdir(parents=True, exist_ok=True)
        (assets / "check.png").write_bytes(b"PNG " + gtk.encode())
        (assets / "scalable" / "radio.svg").write_text("<svg/>")
    (tmp_path / "Fluent-Light" / "gtk-3.0" / "thumbnail.png").write_bytes(b"THUMB")


def sandbox_view(root):
    """What a sandbox that sees only ROOT finds: every link must resolve
    inside it."""
    found = {}
    for folder, dirs, files in os.walk(root, followlinks=True):
        for name in files + dirs:
            path = os.path.join(folder, name)
            if os.path.islink(path):
                target = os.path.realpath(path)
                assert target.startswith(os.path.realpath(root) + os.sep), (path, target)
                assert os.path.exists(target), path
        for name in files:
            found[os.path.relpath(os.path.join(folder, name), root)] = True
    return found


def test_the_theme_in_use_is_mirrored_whole_in_home_themes(accent, tmp_path):
    add_pictures(accent, tmp_path)
    set_mode(accent, "light")
    accent.apply(BLUE, "/pic.jpg")
    slot = accent.settings["gtk-theme"]
    root = tmp_path / "home-themes"
    seen = sandbox_view(root)
    for path in ("index.theme", "gtk-3.0/gtk.css", "gtk-3.0/gtk-dark.css", "gtk-3.0/assets/check.png",
                 "gtk-3.0/assets/scalable/radio.svg", "gtk-3.0/thumbnail.png", "gtk-4.0/gtk.css",
                 "gtk-4.0/assets/check.png"):
        assert os.path.join(slot, path) in seen, path
    assert (root / slot / "gtk-3.0" / "gtk.css").read_text() == (
        tmp_path / "data" / "themes" / slot / "gtk-3.0" / "gtk.css").read_text()
    assert "#305190" in (root / slot / "gtk-3.0" / "gtk.css").read_text()
    assert not (root / slot / "gtk-2.0").exists()
    # the pictures are copied once, for every copy of the theme
    assert os.readlink(root / slot / "gtk-3.0" / "assets") == "../../.kiteos-files/Fluent-Light/gtk-3.0/assets"
    assert (root / ".kiteos-files" / "Fluent-Light" / "gtk-4.0" / "assets" / "check.png").read_bytes() == \
        b"PNG gtk-4.0"


def test_a_new_accent_moves_the_mirror_and_empties_the_old_copy(accent, tmp_path):
    add_pictures(accent, tmp_path)
    set_mode(accent, "light")
    accent.apply(BLUE, "/pic.jpg")
    first = accent.settings["gtk-theme"]
    accent.apply((0xCA, 0x50, 0x10), "/other.jpg")
    second = accent.settings["gtk-theme"]
    root = tmp_path / "home-themes"
    assert second != first and "#ca5010" in (root / second / "gtk-3.0" / "gtk.css").read_text()
    # emptied as the real copy is, its links to the pictures kept for apps still running
    assert not (root / first / "gtk-3.0" / "gtk.css").exists()
    assert (root / first / "gtk-3.0" / "assets" / "check.png").exists()
    # dark mode: its own copy, mirrored the same way
    set_mode(accent, "dark")
    accent.apply(BLUE, "/pic.jpg")
    assert accent.settings["gtk-theme"] in accent.DARK_SLOTS
    assert (root / accent.settings["gtk-theme"] / "gtk-3.0" / "gtk.css").exists()
    sandbox_view(root)


def test_an_unchanged_accent_puts_back_a_missing_mirror(accent, tmp_path):
    """An account from before this (or a mirror someone deleted): the next
    run of kite-accent (at sign-in) makes it, without making the theme again."""
    add_pictures(accent, tmp_path)
    accent.apply(BLUE, "/pic.jpg")
    slot = accent.settings["gtk-theme"]
    shutil.rmtree(tmp_path / "home-themes")
    assert accent.apply(BLUE, "/pic.jpg").startswith("unchanged")
    assert accent.settings["gtk-theme"] == slot
    assert (tmp_path / "home-themes" / slot / "gtk-3.0" / "assets" / "check.png").exists()
    assert accent.mirror(slot) is False                    # all in place: nothing written


def test_the_mirror_copies_nothing_from_outside_the_system_themes(accent, tmp_path):
    add_pictures(accent, tmp_path)
    accent.apply(BLUE, "/pic.jpg")
    slot = accent.settings["gtk-theme"]
    stray = tmp_path / "data" / "themes" / slot / "gtk-3.0" / "secret"
    os.symlink("/etc", stray)
    accent.mirror(slot)
    assert not (tmp_path / "home-themes" / slot / "gtk-3.0" / "secret").exists()
    assert accent.shared_copy("/etc/hostname") is None


def test_a_home_themes_file_is_left_alone(accent, tmp_path):
    (tmp_path / "home-themes").write_text("not a folder")
    accent.apply(BLUE, "/pic.jpg")                         # the desktop's theme is made all the same
    assert (tmp_path / "home-themes").read_text() == "not a folder"
    assert os.path.isfile(os.path.join(accent.THEMES, accent.settings["gtk-theme"], "gtk-3.0", "gtk.css"))


# ------------------------------------------------------------ kite-storage --

def test_flatpak_apps_may_read_home_themes_once(tmp_path):
    """kite-storage's postinst gives every Flatpak app ~/.themes, read only,
    once (a marker in /var/lib/kite/storage), so someone who takes it away
    keeps it away."""
    text = open(STORAGE_POSTINST).read()
    assert "flatpak override --system --filesystem='~/.themes:ro'" in text
    assert "--filesystem=home" not in text and "host" not in text.split("flatpak override")[1].split("\n")[0]
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "flatpak").write_text('#!/bin/sh\necho "$*" >> "%s"\n' % (tmp_path / "log"))
    (bindir / "flatpak").chmod(0o755)
    for name in ("update-desktop-database",):
        (bindir / name).write_text("#!/bin/sh\n")
        (bindir / name).chmod(0o755)
    script = text.replace("/var/lib/kite/storage", str(tmp_path / "state")).replace(
        "/usr/local/share/applications", str(tmp_path / "apps"))
    (tmp_path / "postinst").write_text(script)
    env = {"PATH": "%s:/usr/bin:/bin" % bindir}
    for _ in range(2):
        r = subprocess.run(["sh", str(tmp_path / "postinst"), "configure"], env=env, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    overrides = [line for line in (tmp_path / "log").read_text().splitlines() if line.startswith("override")]
    assert overrides == ["override --system --filesystem=~/.themes:ro"]
    assert (tmp_path / "state" / "flatpak-themes-override").exists()
