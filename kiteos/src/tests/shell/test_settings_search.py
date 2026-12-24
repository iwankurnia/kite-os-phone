"""Start's file search, the settings side: KiteOS's defaults for the
indexer (60_kite-search.gschema.override, compiled strictly against the
indexer's schemas) and Settings > Search (kitesettings/searchindex.py and
pages/search.py) in a scratch account: nothing here reads or writes the
person's own settings (memory GSettings, scratch XDG_CONFIG_HOME)."""
import os
import shutil
import subprocess
import sys
import textwrap

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "packages", "kite-shell")
LIB = os.path.join(ROOT, "usr", "lib", "kite")
OVERRIDE = os.path.join(ROOT, "usr", "share", "glib-2.0", "schemas", "60_kite-search.gschema.override")
sys.path.insert(0, os.path.join(LIB, "shell"))
sys.path.insert(0, os.path.join(LIB, "ui"))

SYSTEM = "/usr/share/glib-2.0/schemas"
REAL = ("org.freedesktop.Tracker3.Miner.Files.gschema.xml", "org.freedesktop.Tracker3.Extract.gschema.xml",
        "org.freedesktop.Tracker3.FTS.gschema.xml")

# The keys of LocalSearch 3.8.2's schemas that the override sets (types and
# ranges as Debian 13's tracker-extract 3.8.2-4 ships them), for computers
# without the indexer.
STAND_IN = textwrap.dedent("""\
    <schemalist>
      <schema id="org.freedesktop.Tracker3.Miner.Files" path="/org/freedesktop/tracker/miner/files/">
        <key name="initial-sleep" type="i"><range min="0" max="1000"/><default>15</default></key>
        <key name="throttle" type="i"><range min="0" max="20"/><default>0</default></key>
        <key name="low-disk-space-limit" type="i"><range min="-1" max="100"/><default>-1</default></key>
        <key name="index-removable-devices" type="b"><default>false</default></key>
        <key name="index-optical-discs" type="b"><default>false</default></key>
        <key name="index-on-battery" type="b"><default>true</default></key>
        <key name="index-on-battery-first-time" type="b"><default>true</default></key>
        <key name="index-recursive-directories" type="as"><default>[ '&amp;DESKTOP' ]</default></key>
        <key name="index-single-directories" type="as"><default>[ '$HOME' ]</default></key>
        <key name="ignored-files" type="as"><default>[]</default></key>
        <key name="ignored-directories" type="as"><default>[]</default></key>
        <key name="ignored-directories-with-content" type="as"><default>[]</default></key>
      </schema>
      <schema id="org.freedesktop.Tracker3.Extract" path="/org/freedesktop/tracker/extract/">
        <key name="max-bytes" type="i"><range min="0" max="10485760"/><default>1048576</default></key>
        <key name="text-allowlist" type="as"><default>[ '*.txt' ]</default></key>
      </schema>
      <schema id="org.freedesktop.Tracker3.FTS" path="/org/freedesktop/tracker/fts/">
        <key name="ignore-numbers" type="b"><default>true</default></key>
      </schema>
    </schemalist>
    """)


def compile_dir(tmp_path, real):
    folder = tmp_path / ("real" if real else "stand-in")
    folder.mkdir()
    if real:
        for name in REAL:
            shutil.copy(os.path.join(SYSTEM, name), folder / name)
        enums = os.path.join(SYSTEM, "org.freedesktop.TrackerMiners3.enums.xml")
        if os.path.exists(enums):
            shutil.copy(enums, folder)
    else:
        (folder / "tracker-stand-in.gschema.xml").write_text(STAND_IN)
    shutil.copy(OVERRIDE, folder)
    r = subprocess.run(["glib-compile-schemas", "--strict", str(folder)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return str(folder)


def read_keys(folder):
    """The schemas' values as a fresh account sees them (no dconf)."""
    code = textwrap.dedent("""\
        import json
        from gi.repository import Gio
        out = {}
        for sid in ("org.freedesktop.Tracker3.Miner.Files", "org.freedesktop.Tracker3.Extract",
                    "org.freedesktop.Tracker3.FTS"):
            s = Gio.Settings.new(sid)
            out[sid] = {k: s.get_value(k).unpack() for k in s.props.settings_schema.list_keys()}
        print(json.dumps(out))
        """)
    env = dict(os.environ, GSETTINGS_SCHEMA_DIR=folder, GSETTINGS_BACKEND="memory")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    import json
    return json.loads(r.stdout)


def need_compiler():
    if shutil.which("glib-compile-schemas") is None:
        pytest.skip("no glib-compile-schemas")


@pytest.mark.parametrize("real", [False, True])
def test_override_compiles_strictly_and_sets_windows_like_defaults(tmp_path, real):
    need_compiler()
    if real and not all(os.path.exists(os.path.join(SYSTEM, n)) for n in REAL):
        # CI installs tracker-extract for this (.github/workflows/build-iso.yml):
        # there a missing schema is a failure, not a skip
        assert not os.environ.get("CI"), "CI must install tracker-extract for the indexer's schemas"
        pytest.skip("the indexer's schemas are not installed here")
    keys = read_keys(compile_dir(tmp_path, real))
    miner = keys["org.freedesktop.Tracker3.Miner.Files"]
    assert miner["index-recursive-directories"] == ["&DESKTOP", "&DOCUMENTS", "&DOWNLOAD", "&MUSIC",
                                                     "&PICTURES", "&VIDEOS"]
    assert miner["index-single-directories"] == ["$HOME"]
    assert miner["index-removable-devices"] is False and miner["index-optical-discs"] is False
    assert miner["index-on-battery-first-time"] is False and miner["index-on-battery"] is True
    assert miner["throttle"] == 0 and miner["low-disk-space-limit"] == 5
    for folder in ("node_modules", "__pycache__", ".venv"):
        assert folder in miner["ignored-directories"]
    for marker in (".trackerignore", "CACHEDIR.TAG", ".nomedia"):
        assert marker in miner["ignored-directories-with-content"]
    # Windows-like (review 2026-12-20): a folder kept in git (Notes' synced
    # folder, an Obsidian vault, a dotfiles repo at ~/.git) is still searched;
    # the hidden .git folder itself is left out as every hidden folder is
    for vcs in (".git", ".hg", ".svn"):
        assert vcs not in miner["ignored-directories-with-content"], vcs
    assert "*.swp" in miner["ignored-files"] and "*~" in miner["ignored-files"]
    extract = keys["org.freedesktop.Tracker3.Extract"]
    assert extract["max-bytes"] == 1048576
    assert "*.md" in extract["text-allowlist"] and "*.txt" in extract["text-allowlist"]
    assert keys["org.freedesktop.Tracker3.FTS"]["ignore-numbers"] is False


def test_start_follows_search_inside_files(tmp_path):
    """Start's backend reads max-bytes at once and follows its changes (the
    stand-in schemas, a memory GSettings: nothing of the account's)."""
    need_compiler()
    folder = compile_dir(tmp_path, False)
    code = textwrap.dedent("""\
        import sys
        sys.path.insert(0, %r)
        from gi.repository import Gio, GLib
        from kiteshell import filesearch
        b = filesearch.TrackerBackend()
        first = b.contents
        s = Gio.Settings.new("org.freedesktop.Tracker3.Extract")
        s.set_int("max-bytes", 0)
        ctx = GLib.MainContext.default()
        for _ in range(50):
            ctx.iteration(False)
        off = b.contents
        s.reset("max-bytes")
        for _ in range(50):
            ctx.iteration(False)
        print(first, off, b.contents)
        """) % os.path.join(LIB, "shell")
    env = dict(os.environ, GSETTINGS_SCHEMA_DIR=folder, GSETTINGS_BACKEND="memory")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["True", "False", "True"]


def test_override_names_only_keys_settings_reads(tmp_path):
    """The page's Classic is the override's value, Enhanced the whole home."""
    from kitesettings import searchindex as si
    assert si.mode_of(["&DESKTOP", "&DOCUMENTS"], ["$HOME"]) == "classic"
    assert si.mode_of(*si.ENHANCED) == "enhanced"
    assert si.mode_of([os.path.expanduser("~") + "/"], []) == "enhanced"
    text = open(OVERRIDE).read()
    assert "max-bytes=%d" % si.CONTENT_BYTES in text


# --------------------------------------------------------- excluded folders --
@pytest.fixture
def account(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home" / "Music" / "Old").mkdir(parents=True)
    return tmp_path


def test_exclude_puts_a_marker_and_lists_the_folder(account):
    from kitesettings import searchindex as si
    folder = str(account / "home" / "Music" / "Old")
    assert si.exclude(folder + "/") == [folder]
    assert os.path.isfile(os.path.join(folder, ".trackerignore"))
    assert si.exclude(folder) == [folder]                     # once
    assert si.read_excluded() == [folder]
    assert si.label_for(folder) == "~/Music/Old" and si.label_for(str(account / "home")) == "Home"
    assert si.include(folder) == []
    assert not os.path.exists(os.path.join(folder, ".trackerignore"))


def test_include_keeps_a_marker_the_person_made(account):
    from kitesettings import searchindex as si
    folder = account / "home" / "Music" / "Old"
    (folder / ".trackerignore").write_text("mine\n")
    si.exclude(str(folder))
    assert (folder / ".trackerignore").read_text() == "mine\n"
    si.include(str(folder))
    assert (folder / ".trackerignore").read_text() == "mine\n"


def test_include_never_deletes_an_empty_marker_the_person_made(account):
    """Review 2026-12-20: `touch ~/Projects/.trackerignore`, add the folder,
    remove it: the person's empty marker must stay."""
    from kitesettings import searchindex as si
    folder = account / "home" / "Music" / "Old"
    (folder / ".trackerignore").write_text("")
    si.exclude(str(folder))
    si.include(str(folder))
    assert (folder / ".trackerignore").exists() and (folder / ".trackerignore").read_text() == ""
    assert si.read_excluded() == []


def test_include_keeps_a_marker_with_our_text_that_we_did_not_make(account):
    from kitesettings import searchindex as si
    folder = account / "home" / "Music" / "Old"
    (folder / ".trackerignore").write_text(si.MARKER_TEXT)        # copied from elsewhere
    si.exclude(str(folder))
    si.include(str(folder))
    assert (folder / ".trackerignore").exists()


def test_include_removes_only_the_marker_kiteos_made_unchanged(account):
    from kitesettings import searchindex as si
    folder = account / "home" / "Music" / "Old"
    si.exclude(str(folder))
    marker = folder / ".trackerignore"
    marker.write_text(si.MARKER_TEXT + "mine too\n")               # the person added to it
    si.include(str(folder))
    assert marker.exists()
    si.exclude(str(folder))                                         # still there: not ours now
    marker.unlink()
    si.exclude(str(folder))                                         # made by KiteOS again
    si.include(str(folder))
    assert not marker.exists()


def test_a_list_from_before_the_fix_still_reads(account):
    """2.x before the fix wrote bare paths: still listed; such a marker goes
    only when it is exactly KiteOS's text."""
    from kitesettings import searchindex as si
    a, b = account / "home" / "Music" / "Old", account / "home" / "Music"
    (a / ".trackerignore").write_text(si.MARKER_TEXT)
    (b / ".trackerignore").write_text("")
    os.makedirs(os.path.dirname(si.excluded_path()), exist_ok=True)
    with open(si.excluded_path(), "w") as f:
        f.write("# old\n%s\n%s\n" % (a, b))
    assert si.read_excluded() == [str(a), str(b)]
    si.include(str(a))
    si.include(str(b))
    assert not (a / ".trackerignore").exists() and (b / ".trackerignore").exists()


def test_exclude_refuses_what_is_not_a_folder(account):
    from kitesettings import searchindex as si
    with pytest.raises(OSError):
        si.exclude(str(account / "home" / "nothing"))
    assert si.read_excluded() == []


def test_status_text():
    from kitesettings import searchindex as si
    assert si.status_text(False, True, False)[0] == "Not installed"
    assert si.status_text(True, False, True)[0] == "Off"
    assert si.status_text(True, True, False)[0] == "Starting"
    assert si.status_text(True, True, True, "Idle", 1.0, (), 12345) == ("Up to date", "12,345 items")
    assert si.status_text(True, True, True, "Idle", 1.0, (), 1) == ("Up to date", "1 item")
    assert si.status_text(True, True, True, "Processing\u2026", 0.42, ()) == ("Indexing (42%)", None)
    assert si.status_text(True, True, True, "Paused", 0.4, ("Battery saver",), 9)[0] == "Paused in Battery saver"
    assert si.status_text(True, True, True, "Paused", 0.4, ("Low disk space",)) == ("Paused", "Low disk space")
    assert si.enabled({}) and not si.enabled({"search_index": "false"})


# -------------------------------------------------------------- the page --
PAGE = textwrap.dedent("""\
    import os, sys
    sys.path.insert(0, %(shell)r); sys.path.insert(0, %(ui)r)
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gio, Gtk
    if not Gtk.init_check()[0]:
        print("NO-DISPLAY"); sys.exit(0)
    from kitesettings.app import load_pages
    page = next(p for p in load_pages(None) if p.id == "search")
    body = page.build()
    page.on_screen = True
    page.shown()
    for _ in range(50):
        Gtk.main_iteration_do(False)
    out = {"anchors": sorted(page.anchors), "installed": bool(page.settings),
           "mode": page.mode_drop.get_active_id(), "content": page.content_switch.get_active(),
           "index": page.index_switch.get_active(), "status": page.status_value.get_text()}
    if page.settings:
        page.on_mode("enhanced")
        page.on_content(False)
        m, e = page.settings["miner"], page.settings["extract"]
        out["enhanced"] = [m.get_strv("index-recursive-directories"), m.get_strv("index-single-directories"),
                           e.get_int("max-bytes")]
        page.on_mode("classic"); page.on_content(True)
        out["classic"] = [m.get_strv("index-recursive-directories")[:2], e.get_int("max-bytes")]
    page.on_screen = False
    page.hidden()
    import json; print(json.dumps(out))
    """)


BUS_CONF = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen><auth>EXTERNAL</auth>
<servicedir>%s</servicedir>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy>
</busconfig>"""


@pytest.mark.parametrize("installed", [True, False])
def test_page_builds_in_a_scratch_account(tmp_path, installed):
    need_compiler()
    if shutil.which("dbus-run-session") is None:
        pytest.skip("no dbus-run-session")
    if installed:
        folder = compile_dir(tmp_path, False)
    else:
        folder = str(tmp_path / "none")
        os.mkdir(folder)
    script = tmp_path / "page.py"
    script.write_text(PAGE % {"shell": os.path.join(LIB, "shell"), "ui": os.path.join(LIB, "ui")})
    env = dict(os.environ, GSETTINGS_BACKEND="memory", XDG_CONFIG_HOME=str(tmp_path / "config"),
               HOME=str(tmp_path / "home"), KITE_SHELL_CONFIG="/nonexistent/kite-shell-config",
               XDG_DATA_DIRS="/usr/share")
    if installed:
        env["GSETTINGS_SCHEMA_DIR"] = folder
    else:                                  # no indexer schemas anywhere: only the stand-in dir counts
        env["GSETTINGS_SCHEMA_DIR"] = folder
        env["XDG_DATA_DIRS"] = folder
    # a private bus that starts no service at all: no indexer, no a11y or gvfs helpers (an
    # abstract socket: a deep scratch folder is longer than a socket path may be)
    (tmp_path / "services").mkdir()
    conf = tmp_path / "bus.conf"
    conf.write_text(BUS_CONF % (tmp_path / "services"))
    r = subprocess.run(["dbus-run-session", "--config-file=%s" % conf, "--", sys.executable, str(script)],
                       capture_output=True, text=True, env=dict(env, NO_AT_BRIDGE="1"), timeout=60)
    assert r.returncode == 0, r.stderr[-2000:]
    last = [line for line in r.stdout.splitlines() if line.startswith(("{", "NO-DISPLAY"))][-1]
    if last == "NO-DISPLAY":
        pytest.skip("no display")
    import json
    out = json.loads(last)
    assert out["anchors"] == sorted(["index", "mode", "content", "status", "rebuild", "excluded"])
    assert out["installed"] is installed
    if installed:
        assert out["mode"] == "classic" and out["content"] is True and out["index"] is True
        assert out["enhanced"] == [["$HOME"], [], 0]
        assert out["classic"] == [["&DESKTOP", "&DOCUMENTS"], 1048576]
        assert out["status"] == "Starting"          # no indexer on the private bus
    else:
        assert out["status"] == "Not installed" and out["index"] is False
