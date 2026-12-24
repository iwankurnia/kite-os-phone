"""Automatic security updates and the "Updates are ready" notification:
kite-system's apt settings (60kite-updates), its counter
(/usr/lib/kite/kite-updates-count), kite-update --check --json, and
kite-shell's kiteshell/updates.py. Everything in tmp_path: no real apt run,
no real state file, no screen."""
import gzip
import importlib.machinery
import importlib.util
import io
import json
import os
import stat
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SYSTEM = os.path.join(ROOT, "packages", "kite-system")
COUNTER = os.path.join(SYSTEM, "usr", "lib", "kite", "kite-updates-count")
KITE_UPDATE = os.path.join(SYSTEM, "usr", "bin", "kite-update")
APT_CONF = os.path.join(SYSTEM, "etc", "apt", "apt.conf.d", "60kite-updates")
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@pytest.fixture
def uc(tmp_path, monkeypatch):
    """The counter, with every system path in tmp_path before it can write."""
    monkeypatch.setenv("KITE_UPDATES_STATE", str(tmp_path / "lib" / "updates.json"))
    monkeypatch.setenv("KITE_POWER_STATE", str(tmp_path / "power"))
    monkeypatch.setenv("KITE_SYSTEMD_DIR", str(tmp_path / "no-systemd"))
    monkeypatch.setenv("KITE_UPDATE_BIN", str(tmp_path / "kite-update"))
    monkeypatch.setenv("KITE_FLATPAK_BIN", str(tmp_path / "flatpak"))
    monkeypatch.setenv("KITE_FLATPAK_DIR", str(tmp_path / "flatpak-home"))      # no Flatpak app unless a test adds one
    monkeypatch.delenv("KITE_UPDATES_FORCE", raising=False)
    m = load(COUNTER, "kite_updates_count")
    monkeypatch.setattr(m, "metered", lambda: False)
    return m


# ------------------------------------------------------------ the counter --

def test_security_is_debian_security_only(uc):
    assert uc.is_security([{"origin": "Debian", "label": "Debian-Security", "archive": "stable-security",
                            "codename": "trixie-security"}])
    assert uc.is_security([{"origin": "Debian", "label": "Debian", "archive": "stable", "codename": "trixie"},
                           {"origin": "Debian", "label": "", "archive": "stable-security", "codename": ""}])
    # a point release, a third party calling itself security, nothing at all
    assert not uc.is_security([{"origin": "Debian", "label": "Debian", "archive": "stable-updates",
                                "codename": "trixie-updates"}])
    assert not uc.is_security([{"origin": "Brave Software", "label": "Debian-Security",
                                "archive": "stable-security", "codename": "x-security"}])
    assert not uc.is_security([])


class FakeFile:
    def __init__(self, origin, label, archive, codename):
        self.origin, self.label, self.archive, self.codename = origin, label, archive, codename


class FakeVer:
    def __init__(self, ver, files=()):
        self.ver_str = ver
        self.file_list = [(f, 0) for f in files]


class FakePkg:
    def __init__(self, name, cur, cand, arch="amd64"):
        self.name, self.current_ver, self.cand, self.architecture = name, cur, cand, arch


class FakeAptPkg:
    """What read_apt uses of python3-apt."""
    SEC = FakeFile("Debian", "Debian-Security", "stable-security", "trixie-security")
    MAIN = FakeFile("Debian", "Debian", "stable", "trixie")
    BRAVE = FakeFile("Brave Software", "Brave Browser", "stable", "stable")

    def __init__(self, packages):
        self._packages = packages
        outer = self

        class Config:
            @staticmethod
            def find(key):
                return "amd64" if key == "APT::Architecture" else ""

        class Cache:
            def __init__(self, _progress):
                self.packages = outer._packages

        class DepCache:
            def __init__(self, _cache):
                pass

            @staticmethod
            def get_candidate_ver(pkg):
                return pkg.cand

        self.config, self.Cache, self.DepCache = Config, Cache, DepCache

    @staticmethod
    def version_compare(a, b):
        key = lambda v: [int(x) for x in v.replace("-", ".").split(".")]   # noqa: E731
        return (key(a) > key(b)) - (key(a) < key(b))


def test_read_apt_lists_upgradable_with_security(uc):
    A = FakeAptPkg
    fake = A([
        FakePkg("openssl", FakeVer("3.5.1-1"), FakeVer("3.5.1-2", [A.SEC, A.MAIN])),
        FakePkg("brave-browser", FakeVer("1.101.66"), FakeVer("1.101.67", [A.BRAVE])),
        FakePkg("bash", FakeVer("5.2-1"), FakeVer("5.2-1", [A.MAIN])),          # up to date
        FakePkg("gimp", None, FakeVer("3.0-1", [A.MAIN])),                      # not installed
        FakePkg("held", FakeVer("2.0-1"), FakeVer("1.0-1", [A.MAIN])),          # pinned lower
        FakePkg("libc6", FakeVer("2.41-1"), FakeVer("2.41-2", [A.MAIN]), arch="i386"),
        FakePkg("nocand", FakeVer("1.0-1"), None),
    ])
    rows = uc.read_apt(fake)
    assert [(r["name"], r["old"], r["version"], r["security"]) for r in rows] == [
        ("openssl", "3.5.1-1", "3.5.1-2", True),
        ("brave-browser", "1.101.66", "1.101.67", False),
        ("libc6:i386", "2.41-1", "2.41-2", False)]


def test_summary_counts_and_names_the_known_apps(uc):
    rows = [{"name": "code", "old": "1", "version": "2", "security": False},
            {"name": "openssl", "old": "1", "version": "2", "security": True},
            {"name": "brave-browser", "old": "1", "version": "2", "security": False},
            {"name": "firefox-esr", "old": "1", "version": "2", "security": True}]
    s = uc.summarise(rows, 1000.7)
    assert s["count"] == 4 and s["security"] == 2 and s["checked"] == 1000
    assert s["notable"] == ["Brave", "VS Code", "Firefox"]
    assert [p["name"] for p in s["packages"]] == ["brave-browser", "code", "firefox-esr", "openssl"]
    assert s["packages"][3] == {"name": "openssl", "version": "2", "security": True}
    assert uc.summarise([], 5)["count"] == 0 and uc.summarise([], 5)["notable"] == []


def test_count_writes_readable_file_keeps_kiteos_and_skips_unchanged(uc, tmp_path):
    path = tmp_path / "lib" / "updates.json"
    rows = [{"name": "code", "old": "1", "version": "2", "security": False}]
    assert uc.count(now=100, rows=rows) is True
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o644
    data = json.loads(path.read_text())
    assert data["count"] == 1 and data["notable"] == ["VS Code"] and data["checked"] == 100
    # the release check's part survives a count
    data["kiteos"] = {"state": "updates", "tag": "v2.5.4", "checked": 90, "packages": []}
    path.write_text(json.dumps(data))
    inode = os.stat(path).st_ino
    assert uc.count(now=200, rows=rows) is False              # nothing new: not written again
    assert os.stat(path).st_ino == inode
    rows.append({"name": "openssl", "old": "1", "version": "2", "security": True})
    assert uc.count(now=300, rows=rows) is True
    data = json.loads(path.read_text())
    assert data["count"] == 2 and data["security"] == 1 and data["kiteos"]["tag"] == "v2.5.4"
    assert not [f for f in os.listdir(path.parent) if f.startswith(".updates.")]   # no temporary file left


def test_release_due(uc):
    assert uc.release_due({}, 1000)
    assert uc.release_due({"kiteos": "broken"}, 1000)
    day = uc.RELEASE_EVERY
    assert not uc.release_due({"kiteos": {"state": "current", "checked": 1000}}, 1000 + day - 1)
    assert uc.release_due({"kiteos": {"state": "current", "checked": 1000}}, 1000 + day)
    assert uc.release_due({"kiteos": {"state": "error", "checked": 1000}}, 1000 + uc.RELEASE_RETRY)
    assert not uc.release_due({"kiteos": {"state": "error", "checked": 1000}}, 1000 + uc.RELEASE_RETRY - 1)
    assert uc.release_due({"kiteos": {"state": "current", "checked": 5000}}, 1000)      # clock went back


def test_parse_release(uc):
    r = uc.parse_release('{"state": "updates", "tag": "v2.5.4", "packages": [["kite-shell", "2.1.65", "2.1.66"]],'
                         ' "message": ""}\n', 0)
    assert r == {"state": "updates", "tag": "v2.5.4", "packages": [["kite-shell", "2.1.65", "2.1.66"]]}
    assert uc.parse_release('{"state": "current", "tag": "v2.5.3", "packages": []}', 0)["state"] == "current"
    e = uc.parse_release('{"state": "error", "tag": "", "packages": [], "message": "offline"}', 1)
    assert e["state"] == "error" and e["message"] == "offline"
    assert uc.parse_release("Traceback ...", 1)["state"] == "error"
    assert uc.parse_release("", 1)["state"] == "error"
    assert uc.parse_release('{"state": "odd"}', 0)["state"] == "error"


class Ran:
    def __init__(self, stdout="", rc=0):
        self.stdout, self.returncode, self.calls = stdout, rc, []

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        return self


def test_release_check_writes_kiteos_part(uc, tmp_path):
    path = tmp_path / "lib" / "updates.json"
    uc.count(now=100, rows=[])
    run = Ran('{"state": "updates", "tag": "v2.5.4", "packages": [["kite-shell", "1", "2"]], "message": ""}')
    assert uc.release_check(now=500, run=run) is True
    assert run.calls == [[str(tmp_path / "kite-update"), "--check", "--json"]]
    data = json.loads(path.read_text())
    assert data["kiteos"] == {"state": "updates", "tag": "v2.5.4", "packages": [["kite-shell", "1", "2"]],
                              "checked": 500}
    assert data["count"] == 0


def test_release_check_not_in_battery_saver_or_metered(uc, tmp_path, monkeypatch):
    run = Ran('{"state": "current", "tag": "v2.5.3", "packages": []}')
    (tmp_path / "power").write_text("saving\n")
    assert uc.release_check(now=1, run=run) is False and run.calls == []
    (tmp_path / "power").write_text("ac\n")
    monkeypatch.setattr(uc, "metered", lambda: True)
    assert uc.release_check(now=1, run=run) is False and run.calls == []
    assert not (tmp_path / "lib" / "updates.json").exists()


def test_release_check_is_started_apart_from_apt(uc):
    run = Ran()
    uc.start_release_check(run=run)
    argv = run.calls[0]
    assert argv[:2] == ["systemd-run", "--no-block"] and argv[-1] == "--release"
    assert "--collect" in argv and "RuntimeMaxSec=%d" % uc.RELEASE_LIMIT in argv


# ------------------------------------------------------------- Flathub --

GIMP = "app/org.gimp.GIMP/x86_64/stable"
GNOME = "runtime/org.gnome.Platform/x86_64/49"
OLD_GIMP, NEW_GIMP = "a" * 64, "b" * 64
OLD_GNOME, NEW_GNOME = "c" * 64, "d" * 64


def flatpak_home(tmp_path, *apps):
    """The system installation's app folders and launchers, for APPS
    ((id, Name) pairs)."""
    home = tmp_path / "flatpak-home"
    (home / "app").mkdir(parents=True, exist_ok=True)
    launchers = home / "exports" / "share" / "applications"
    launchers.mkdir(parents=True, exist_ok=True)
    for app_id, name in apps:
        (home / "app" / app_id).mkdir(exist_ok=True)
        (launchers / (app_id + ".desktop")).write_text(
            "[Desktop Action new]\nName=New Window\n\n" if app_id.endswith("Odd") else
            "[Desktop Entry]\nType=Application\nName=%s\nName[de]=Anders\n[Desktop Action x]\nName=No\n" % name)
    return home


class Flatpak:
    """Stands in for kite-update and flatpak: ANSWERS maps the first words of
    a command to (stdout, return code)."""

    def __init__(self, tmp_path, answers):
        self.prefix = {str(tmp_path / "kite-update"): "kite-update", str(tmp_path / "flatpak"): "flatpak"}
        self.answers, self.calls = answers, []

    def __call__(self, argv, **kw):
        words = " ".join([self.prefix.get(argv[0], argv[0])] + list(argv[1:]))
        self.calls.append(words)
        assert kw.get("env", {}).get("LC_ALL", "C.UTF-8") == "C.UTF-8"
        for start, (out, rc) in self.answers.items():
            if words.startswith(start):
                r = Ran(out, rc)
                r.stderr = "" if rc == 0 else "error: Unable to load summary from remote flathub: Could not resolve host"
                return r
        raise AssertionError("unexpected: " + words)


CURRENT = ('{"state": "current", "tag": "v2.7.0", "packages": []}', 0)
REMOTE_LS = "flatpak remote-ls --system --updates --columns=ref,version,commit:f"
LIST = "flatpak list --system --columns=ref,active:f"


def test_flatpak_parsers(uc):
    text = "%s\t3.0.6\t%s\n%s\t\t%s\n\nnot a ref\t1\tx\n%s\t3.0.6\t%s\n" % (
        GIMP, NEW_GIMP, GNOME, NEW_GNOME, GIMP, NEW_GIMP)
    assert uc.parse_flatpak_updates(text) == [
        {"ref": GIMP, "version": "3.0.6", "commit": NEW_GIMP, "runtime": False},
        {"ref": GNOME, "version": "", "commit": NEW_GNOME, "runtime": True}]
    assert uc.parse_flatpak_list("%s\t%s\n%s\t%s\nOdd\tx\n" % (GIMP, OLD_GIMP, GNOME, OLD_GNOME)) == {
        GIMP: OLD_GIMP, GNOME: OLD_GNOME}
    # flatpak list itself prints the ref without app/ or runtime/ (seen in
    # the VM test of 2.7.1): still found by the full ref remote-ls gives
    real = uc.parse_flatpak_list("org.gimp.GIMP/x86_64/stable\t%s\norg.gnome.Platform/x86_64/49\t%s\n" % (
        OLD_GIMP, OLD_GNOME))
    assert real[GIMP] == OLD_GIMP and real[GNOME] == OLD_GNOME
    assert uc.still_waiting([{"ref": GIMP, "commit": NEW_GIMP}], real) == [{"ref": GIMP, "commit": NEW_GIMP}]
    assert uc.still_waiting([{"ref": GIMP, "commit": OLD_GIMP}], real) == []
    assert uc.same_commit(NEW_GIMP, NEW_GIMP[:12]) and not uc.same_commit(NEW_GIMP, OLD_GIMP)
    assert not uc.same_commit("", "") and not uc.same_commit("abc", "abc")        # too short to tell


def test_flatpak_names_come_from_the_launchers(uc, tmp_path):
    flatpak_home(tmp_path, ("org.gimp.GIMP", "GNU Image Manipulation Program"), ("org.x.Odd", ""))
    assert uc.flatpak_name(GIMP) == "GNU Image Manipulation Program"
    assert uc.flatpak_name("app/org.x.Odd/x86_64/stable") == "Odd"          # no [Desktop Entry] Name
    assert uc.flatpak_name("app/org.y.Gone/x86_64/stable") == "Gone"        # no launcher
    assert uc.flatpak_name(GNOME) == ""


def test_no_flatpak_app_no_flatpak_at_all(uc, tmp_path):
    run = Flatpak(tmp_path, {"kite-update": CURRENT})
    assert uc.release_check(now=500, run=run) is True
    assert run.calls == ["kite-update --check --json"]
    assert "flatpak" not in json.loads((tmp_path / "lib" / "updates.json").read_text())
    (tmp_path / "flatpak-home" / "app").mkdir(parents=True)               # Flatpak, no app: the same
    assert uc.release_check(now=600, run=run) is True and len(run.calls) == 2
    assert uc.count(now=700, rows=[], run=run) is True and len(run.calls) == 2


def test_release_check_asks_flathub_and_count_drops_what_was_updated(uc, tmp_path):
    flatpak_home(tmp_path, ("org.gimp.GIMP", "GIMP"))
    path = tmp_path / "lib" / "updates.json"
    installed = {"out": "%s\t%s\n%s\t%s\n" % (GIMP, OLD_GIMP, GNOME, OLD_GNOME)}
    run = Flatpak(tmp_path, {"kite-update": CURRENT,
                             REMOTE_LS: ("%s\t3.0.6\t%s\n%s\t\t%s\n" % (GIMP, NEW_GIMP, GNOME, NEW_GNOME), 0)})
    run.answers[LIST] = installed["out"], 0
    uc.count(now=400, rows=[], run=run)                                  # apt's part first
    assert uc.release_check(now=500, run=run) is True
    assert run.calls == ["kite-update --check --json", REMOTE_LS, LIST]      # (no list yet: count asked nothing)
    fp = json.loads(path.read_text())["flatpak"]
    assert fp == {"checked": 500, "packages": [
        {"ref": GIMP, "name": "GIMP", "version": "3.0.6", "commit": NEW_GIMP, "runtime": False},
        {"ref": GNOME, "name": "", "version": "", "commit": NEW_GNOME, "runtime": True}]}
    # nothing changed: an apt run keeps it and does not write the file again
    inode = os.stat(path).st_ino
    assert uc.count(now=600, rows=[], run=run) is False and os.stat(path).st_ino == inode
    # GIMP updated in App Centre (or a terminal): the next count drops it, offline
    run.answers[LIST] = "%s\t%s\n%s\t%s\n" % (GIMP, NEW_GIMP[:12], GNOME, OLD_GNOME), 0
    assert uc.count(now=700, rows=[], run=run) is True
    assert [p["ref"] for p in json.loads(path.read_text())["flatpak"]["packages"]] == [GNOME]
    assert not any("remote-ls" in c for c in run.calls[3:])               # never the network
    # the runtime removed with the last app: nothing waits
    run.answers[LIST] = "", 0
    assert uc.count(now=800, rows=[], run=run) is True
    assert json.loads(path.read_text())["flatpak"]["packages"] == []


def test_an_update_while_flathub_answers_is_not_listed(uc, tmp_path):
    flatpak_home(tmp_path, ("org.gimp.GIMP", "GIMP"))
    run = Flatpak(tmp_path, {"kite-update": CURRENT, REMOTE_LS: ("%s\t3.0.6\t%s\n" % (GIMP, NEW_GIMP), 0),
                             LIST: ("%s\t%s\n" % (GIMP, NEW_GIMP), 0)})
    assert uc.release_check(now=500, run=run) is True
    assert json.loads((tmp_path / "lib" / "updates.json").read_text())["flatpak"]["packages"] == []


def test_flathub_unreachable_keeps_the_list_with_the_error(uc, tmp_path):
    flatpak_home(tmp_path, ("org.gimp.GIMP", "GIMP"))
    path = tmp_path / "lib" / "updates.json"
    run = Flatpak(tmp_path, {"kite-update": CURRENT, REMOTE_LS: ("%s\t3.0.6\t%s\n" % (GIMP, NEW_GIMP), 0),
                             LIST: ("%s\t%s\n" % (GIMP, OLD_GIMP), 0)})
    uc.release_check(now=500, run=run)
    run.answers[REMOTE_LS] = "", 1
    assert uc.release_check(now=600, run=run) is True
    fp = json.loads(path.read_text())["flatpak"]
    assert fp["checked"] == 500 and [p["ref"] for p in fp["packages"]] == [GIMP]
    assert "Could not resolve host" in fp["error"]
    # the first check ever fails: an empty list with the error
    path.unlink()
    assert uc.release_check(now=700, run=run) is True
    fp = json.loads(path.read_text())["flatpak"]
    assert fp["packages"] == [] and fp["checked"] == 0 and fp["error"]
    # a failing local look leaves the list alone and never fails apt
    run.answers[REMOTE_LS] = "%s\t3.0.6\t%s\n" % (GIMP, NEW_GIMP), 0
    uc.release_check(now=800, run=run)
    uc.count(now=850, rows=[], run=run)
    run.answers[LIST] = "", 1
    assert uc.count(now=900, rows=[], run=run) is False
    assert [p["ref"] for p in json.loads(path.read_text())["flatpak"]["packages"]] == [GIMP]


def test_last_flatpak_app_gone_drops_the_part(uc, tmp_path):
    home = flatpak_home(tmp_path, ("org.gimp.GIMP", "GIMP"))
    path = tmp_path / "lib" / "updates.json"
    run = Flatpak(tmp_path, {"kite-update": CURRENT, REMOTE_LS: ("%s\t3.0.6\t%s\n" % (GIMP, NEW_GIMP), 0),
                             LIST: ("%s\t%s\n" % (GIMP, OLD_GIMP), 0)})
    uc.release_check(now=500, run=run)
    (home / "app" / "org.gimp.GIMP").rmdir()
    calls = len(run.calls)
    assert uc.count(now=600, rows=[], run=run) is True and len(run.calls) == calls     # a folder look only
    assert json.loads(path.read_text())["flatpak"]["packages"] == []
    uc.release_check(now=700, run=run)
    assert "flatpak" not in json.loads(path.read_text())


def test_release_check_fits_its_time_limit(uc):
    assert uc.KITE_UPDATE_LIMIT + uc.FLATPAK_LIMIT + uc.FLATPAK_LOCAL_LIMIT < uc.RELEASE_LIMIT


def test_nothing_outside_a_running_system(uc, tmp_path, monkeypatch):
    called = []
    monkeypatch.setattr(uc, "count", lambda *a, **k: called.append("count"))
    assert uc.main([]) == 0 and uc.main(["--after-update"]) == 0 and called == []
    assert uc.main(["--bogus"]) == 2


def test_after_update_starts_the_release_check_when_due(uc, tmp_path, monkeypatch):
    monkeypatch.setenv("KITE_UPDATES_FORCE", "1")
    monkeypatch.setattr(uc, "read_apt", lambda: [])
    started = []
    monkeypatch.setattr(uc, "start_release_check", lambda: started.append(1))
    monkeypatch.setattr(uc.os, "geteuid", lambda: 1000)
    assert uc.main(["--after-update"]) == 0 and started == []          # not root: systemd-run would ask
    monkeypatch.setattr(uc.os, "geteuid", lambda: 0)
    assert uc.main([]) == 0 and started == []                          # after an installation: never
    assert uc.main(["--after-update"]) == 0 and started == [1]         # no check yet: due
    path = tmp_path / "lib" / "updates.json"
    data = json.loads(path.read_text())
    data["kiteos"] = {"state": "current", "tag": "v2.5.3", "checked": int(__import__("time").time())}
    path.write_text(json.dumps(data))
    assert uc.main(["--after-update"]) == 0 and started == [1]         # checked just now: not again
    data["kiteos"]["checked"] = 0
    path.write_text(json.dumps(data))
    (tmp_path / "power").write_text("saving\n")
    assert uc.main(["--after-update"]) == 0 and started == [1]         # Battery saver: not now


def test_count_never_fails_apt(uc, monkeypatch, capsys):
    monkeypatch.setenv("KITE_UPDATES_FORCE", "1")

    def broken():
        raise RuntimeError("cache is broken")
    monkeypatch.setattr(uc, "read_apt", broken)
    assert uc.main(["--after-update"]) == 0
    assert "cache is broken" in capsys.readouterr().err


# ------------------------------------------------- the apt configuration --

def test_apt_settings_values():
    apt_pkg = pytest.importorskip("apt_pkg")
    text = open(APT_CONF).read()
    assert "60kite-updates" > "50unattended-upgrades" > "20auto-upgrades"   # read after Debian's
    return_cfg = apt_pkg.Configuration()
    # Debian's own defaults first, as on a computer that has them
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "20auto-upgrades"), "w").write(
            'APT::Periodic::Update-Package-Lists "0";\nAPT::Periodic::Unattended-Upgrade "0";\n')
        open(os.path.join(d, "50unattended-upgrades"), "w").write(
            'Unattended-Upgrade::Origins-Pattern {\n'
            '        "origin=Debian,codename=${distro_codename},label=Debian";\n'
            '        "origin=Debian,codename=${distro_codename},label=Debian-Security";\n'
            '        "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";\n};\n'
            'Unattended-Upgrade::Remove-New-Unused-Dependencies "true";\n')
        open(os.path.join(d, "60kite-updates"), "w").write(text)
        apt_pkg.read_config_dir(return_cfg, d)
    c = return_cfg
    assert c.find("APT::Periodic::Update-Package-Lists") == "1"
    assert c.find("APT::Periodic::Unattended-Upgrade") == "1"
    assert c.value_list("Unattended-Upgrade::Origins-Pattern") == [
        "origin=Debian,codename=${distro_codename},label=Debian-Security",
        "origin=Debian,codename=${distro_codename}-security,label=Debian-Security"]
    assert c.value_list("Unattended-Upgrade::Allowed-Origins") == []
    for key, value in (("OnlyOnACPower", True), ("Skip-Updates-On-Metered-Connections", True),
                       ("Automatic-Reboot", False), ("Remove-Unused-Dependencies", False),
                       ("Remove-New-Unused-Dependencies", False), ("Remove-Unused-Kernel-Packages", False),
                       ("MinimalSteps", True), ("InstallOnShutdown", False)):
        assert c.find_b("Unattended-Upgrade::" + key, not value) is value, key
    hooks = c.value_list("APT::Update::Post-Invoke-Success")
    assert any("/usr/lib/kite/kite-updates-count --after-update || true" in h for h in hooks)
    assert any(h.startswith("if [ -x /usr/lib/kite/kite-updates-count ]") and "|| true" in h
               for h in c.value_list("DPkg::Post-Invoke"))


def test_apt_settings_text():
    """The same, by text (for a test run without python3-apt)."""
    text = open(APT_CONF).read()
    assert "#clear Unattended-Upgrade::Origins-Pattern;" in text
    assert text.count("label=Debian-Security") == 2 and "label=Debian\"" not in text
    for line in ('Unattended-Upgrade::OnlyOnACPower "true";', 'Unattended-Upgrade::Automatic-Reboot "false";',
                 'Unattended-Upgrade::Remove-Unused-Dependencies "false";',
                 'Unattended-Upgrade::Remove-New-Unused-Dependencies "false";',
                 'Unattended-Upgrade::Skip-Updates-On-Metered-Connections "true";',
                 'Unattended-Upgrade::MinimalSteps "true";', 'Unattended-Upgrade::InstallOnShutdown "false";'):
        assert line in text, line


def test_packages_and_iso_carry_unattended_upgrades():
    control = open(os.path.join(SYSTEM, "DEBIAN", "control")).read()
    depends = next(l for l in control.splitlines() if l.startswith("Depends:"))
    assert "unattended-upgrades" in depends and "powermgmt-base" in depends
    lst = open(os.path.join(ROOT, "live", "config", "package-lists", "kite-base.list.chroot")).read().split()
    assert "unattended-upgrades" in lst and "powermgmt-base" in lst
    assert os.access(COUNTER, os.X_OK)
    postinst = open(os.path.join(SYSTEM, "DEBIAN", "postinst")).read()
    assert "count_updates" in postinst and "mkdir -p /var/lib/kite" in postinst
    assert "/var/lib/kite/updates.json" in open(os.path.join(SYSTEM, "DEBIAN", "postrm")).read()


# ----------------------------------------------- kite-update --check --json --

@pytest.fixture
def ku(tmp_path, monkeypatch):
    monkeypatch.setenv("KITE_RELEASE_FILE", str(tmp_path / "release"))
    monkeypatch.setenv("KITE_EXTRAS_STATE", str(tmp_path / "extras"))
    monkeypatch.setenv("KITE_APT_SOURCES", str(tmp_path / "sources"))
    monkeypatch.setenv("KITE_APT_PREFERENCES", str(tmp_path / "prefs"))
    monkeypatch.setenv("KITE_LEFTOVER_ROOT", str(tmp_path / "root"))
    m = load(KITE_UPDATE, "kite_update_json")
    m.CACHE = str(tmp_path / "cache")
    installed = {"kite-shell": "2.1.65", "kite-system": "1.5.14"}
    monkeypatch.setattr(m, "installed_version", installed.get)
    newer = lambda a, b: [int(x) for x in a.split(".")] > [int(x) for x in b.split(".")]   # noqa: E731
    orig_plan = m.plan
    monkeypatch.setattr(m, "plan", lambda rel: orig_plan(rel, installed.get, newer))
    m.become_root = lambda args: pytest.fail("--check must never ask for root")
    return m


def releases(*assets, tag="v2.5.4"):
    return [{"tag_name": tag, "draft": False, "prerelease": False,
             "assets": [{"name": a} for a in assets]}]


def run_main(ku, monkeypatch, capsys, rels, args=("--check", "--json")):
    monkeypatch.setattr(ku, "all_releases", lambda get=None: rels() if callable(rels) else rels)
    rc = ku.main(list(args))
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_json_updates(ku, monkeypatch, capsys):
    rc, out, err = run_main(ku, monkeypatch, capsys,
                            releases("kite-shell_2.1.66_all.deb", "kite-system_1.5.14_all.deb"))
    assert rc == 0 and err == ""
    assert json.loads(out) == {"state": "updates", "tag": "v2.5.4",
                               "packages": [["kite-shell", "2.1.65", "2.1.66"]], "message": ""}
    assert len(out.strip().splitlines()) == 1


def test_json_current_building_and_error(ku, monkeypatch, capsys):
    rc, out, _ = run_main(ku, monkeypatch, capsys, releases("kite-shell_2.1.65_all.deb", tag="v2.5.3"))
    assert rc == 0 and json.loads(out)["state"] == "current" and json.loads(out)["tag"] == "v2.5.3"
    rc, out, _ = run_main(ku, monkeypatch, capsys, releases("kiteos.iso"))
    assert rc == 0 and json.loads(out)["state"] == "building"

    def offline():
        raise OSError("timed out")
    rc, out, err = run_main(ku, monkeypatch, capsys, offline)
    r = json.loads(out)
    assert rc == 1 and r["state"] == "error" and "timed out" in r["message"] and err == ""


def test_text_check_unchanged_and_json_needs_check(ku, monkeypatch, capsys):
    rc, out, _ = run_main(ku, monkeypatch, capsys, releases("kite-shell_2.1.66_all.deb"), args=("--check",))
    assert rc == 0 and out.startswith("Updates in KiteOS v2.5.4:") and "kite-shell" in out
    assert ku.main(["--json"]) == 2
    assert ku.main(["--repair", "--json"]) == 2


def test_fetch_takes_compressed_lists(ku, monkeypatch):
    sent = {}

    class Response(io.BytesIO):
        headers = {"Content-Encoding": "gzip"}

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def urlopen(req, timeout=None):
        sent.update(req.headers)
        return Response(gzip.compress(b'[{"tag_name": "v2.5.4"}]'))
    monkeypatch.setattr(ku.urllib.request, "urlopen", urlopen)
    assert json.loads(ku.fetch("https://api.github.com/x")) == [{"tag_name": "v2.5.4"}]
    assert sent.get("Accept-encoding") == "gzip"

    class Plain(Response):
        headers = {}
    monkeypatch.setattr(ku.urllib.request, "urlopen", lambda req, timeout=None: (sent.clear(), sent.update(
        req.headers), Plain(b"DEB"))[2])
    assert ku.fetch("https://example.org/x.deb", binary=True) == b"DEB"
    assert "Accept-encoding" not in sent


# ------------------------------------------------- the shell's notification --

@pytest.fixture
def up(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    from kiteshell import updates
    monkeypatch.setattr(updates, "STATE", str(tmp_path / "lib" / "updates.json"))
    return updates


def state(*pkgs, kiteos=None, notable=()):
    s = {"count": len(pkgs), "security": sum(1 for p in pkgs if p[2]), "notable": list(notable),
         "packages": [{"name": n, "version": v, "security": sec} for n, v, sec in pkgs]}
    if kiteos:
        s["kiteos"] = {"state": "updates", "tag": kiteos, "checked": 1, "packages": []}
    return s


def test_message_text(up):
    assert up.message(state()) is None
    assert up.message({}) is None
    assert up.message(state(("code", "2", False), notable=["VS Code"])) == ("Updates are ready", "1 update: VS Code.")
    assert up.message(state(("libfoo", "2", False))) == ("Updates are ready", "1 update.")
    many = state(*[("p%d" % i, "1", False) for i in range(10)], ("brave-browser", "2", False), ("code", "2", False),
                 notable=["Brave", "VS Code"], kiteos="v2.5.4")
    assert up.message(many) == ("Updates are ready",
                                "12 updates, including Brave and VS Code. KiteOS 2.5.4 is out.")
    three = state(("a", "1", False), ("b", "1", False), ("c", "1", False), notable=["Brave", "VS Code", "ONLYOFFICE"])
    assert up.message(three)[1] == "3 updates, including Brave, VS Code and ONLYOFFICE."
    assert up.message(state(kiteos="v2.5.4")) == ("Updates are ready", "KiteOS 2.5.4 is out.")
    assert up.message(state(("a", "1", False), ("b", "1", False)))[1] == "2 updates."


def with_flatpak(s, *rows):
    """S with a Flathub part: ROWS are (ref, name, commit)."""
    s["flatpak"] = {"checked": 1, "packages": [
        {"ref": ref, "name": name, "version": "", "commit": commit, "runtime": not ref.startswith("app/")}
        for ref, name, commit in rows]}
    return s


def test_message_counts_and_names_flathub_apps(up):
    gimp = ("app/org.gimp.GIMP/x86_64/stable", "GIMP", "b" * 64)
    gnome = ("runtime/org.gnome.Platform/x86_64/49", "", "d" * 64)
    assert up.message(with_flatpak(state(), gimp)) == ("Updates are ready", "1 update: GIMP.")
    assert up.message(with_flatpak(state(), gnome)) == ("Updates are ready", "1 update.")
    s = with_flatpak(state(("code", "2", False), ("libfoo", "2", False), notable=["VS Code"]), gimp, gnome)
    assert up.message(s)[1] == "4 updates, including VS Code and GIMP."
    # Debian's known apps first, then Flathub's; three names at most
    s = with_flatpak(state(("brave-browser", "2", False), ("code", "2", False), notable=["Brave", "VS Code"]),
                     gimp, ("app/org.inkscape.Inkscape/x86_64/stable", "Inkscape", "e" * 64))
    assert up.message(s)[1] == "4 updates, including Brave, VS Code and GIMP."
    # a broken part is no part
    assert up.message(dict(state(), flatpak={"packages": [{"name": "x"}, "y"]})) is None
    assert up.message(dict(state(), flatpak="odd")) is None


def test_decide_announces_a_new_flathub_commit(up):
    gimp = ("app/org.gimp.GIMP/x86_64/stable", "GIMP", "b" * 64)
    s = with_flatpak(state(), gimp)
    yes, seen = up.decide(s, {}, 1000)
    assert yes and set(seen) == {"flatpak:app/org.gimp.GIMP/x86_64/stable=" + "b" * 64}
    assert not up.decide(s, seen, 2000)[0]
    s["flatpak"]["packages"][0]["commit"] = "f" * 64                     # a newer one since
    assert up.decide(s, seen, 3000)[0]
    assert up.decide(state(), seen, 4000) == (False, seen)                # updated: quiet


def test_decide_announces_only_what_is_new(up):
    s = state(("brave-browser", "1.1", False), ("openssl", "3", True), notable=["Brave"])
    yes, seen = up.decide(s, {}, 1000)
    assert yes and set(seen) == {"deb:brave-browser=1.1"}             # security fixes are not keys
    no, seen2 = up.decide(s, seen, 2000)
    assert not no and seen2 == seen                                     # the same again: quiet
    s["packages"].append({"name": "code", "version": "2", "security": False})
    s["count"] += 1
    yes, seen3 = up.decide(s, seen2, 3000)
    assert yes and seen3["deb:code=2"] == 3000 and seen3["deb:brave-browser=1.1"] == 1000
    # a newer version of something announced before is new
    s["packages"][0]["version"] = "1.2"
    assert up.decide(s, seen3, 4000)[0]


def test_decide_security_only_never_announces(up):
    s = state(("openssl", "3", True), ("libc6", "2", True))
    assert up.message(s) is not None
    assert up.decide(s, {}, 1) == (False, {})


def test_decide_kiteos_release(up):
    yes, seen = up.decide(state(kiteos="v2.5.4"), {}, 10)
    assert yes and seen == {"kiteos:2.5.4": 10}
    assert not up.decide(state(kiteos="v2.5.4"), seen, 20)[0]
    assert up.decide(state(kiteos="v2.5.5"), seen, 30)[0]
    assert not up.decide({"kiteos": {"state": "current", "tag": "v2.5.4"}, "count": 0}, {}, 1)[0]


def test_decide_forgets_after_a_while(up):
    seen = {"deb:old=1": 0, "deb:keep=1": 0}
    s = state(("keep", "1", False))
    no, out = up.decide(s, seen, up.FORGET_AFTER + 5)
    assert not no and out == {"deb:keep=1": 0}                          # still waiting: kept
    # gone for a moment (a list read half-way through an installation): not announced again
    no, out = up.decide(state(), {"deb:keep=1": 100}, 200)
    assert not no and out == {"deb:keep=1": 100}
    assert not up.decide(s, out, 300)[0]


def test_seen_file_round_trip(up, tmp_path):
    path = str(tmp_path / "state" / "kite" / "updates-announced.json")
    assert up.seen_path() == path
    assert up.load_seen() == ({}, [])
    assert up.save_seen({"deb:a=1": 5}, list(range(1, 20)))
    seen, ids = up.load_seen()
    assert seen == {"deb:a=1": 5} and ids == list(range(20 - up.KEEP_IDS, 20))
    open(path, "w").write("[broken")
    assert up.load_seen() == ({}, [])


class FakeUpdates:
    """The part's check() with the D-Bus calls recorded instead of made."""

    def __init__(self, up):
        self.part = up.Updates(None)
        self.shown, self.withdrawn = [], 0
        self.part.show = lambda title, body: self.shown.append(body)

        def withdraw():
            self.withdrawn += 1
        self.part.withdraw = withdraw


def write_state(up, s):
    os.makedirs(os.path.dirname(up.STATE), exist_ok=True)
    with open(up.STATE, "w") as f:
        json.dump(s, f)


def test_check_shows_once_across_restarts(up):
    write_state(up, state(("brave-browser", "2", False), notable=["Brave"]))
    f = FakeUpdates(up)
    f.part.check()
    f.part.check()
    assert f.shown == ["1 update: Brave."]
    again = FakeUpdates(up)                                             # the shell started again, or a sign-in
    again.part.check()
    assert again.shown == []
    write_state(up, state(("brave-browser", "2", False), ("code", "3", False), notable=["Brave", "VS Code"]))
    again.part.check()
    assert again.shown == ["2 updates, including Brave and VS Code."]
    write_state(up, state())
    again.part.check()
    assert again.withdrawn == 1 and len(again.shown) == 1


def test_no_file_is_quiet(up):
    f = FakeUpdates(up)
    f.part.check()
    assert f.shown == []


def test_click_opens_updates_only_for_ours(up, monkeypatch):
    from gi.repository import GLib
    opened = []
    monkeypatch.setattr(up, "open_updates", lambda: opened.append(1))
    part = up.Updates(None)
    part.ids = [7]
    part.on_action(None, None, None, None, None, GLib.Variant("(us)", (8, "default")))
    part.on_action(None, None, None, None, None, GLib.Variant("(us)", (7, "saver")))
    assert opened == []
    part.on_action(None, None, None, None, None, GLib.Variant("(us)", (7, "default")))
    part.on_action(None, None, None, None, None, GLib.Variant("(us)", (7, "open")))
    assert opened == [1, 1]


def test_without_the_folder_no_watch(up, tmp_path, monkeypatch):
    monkeypatch.setattr(up, "STATE", str(tmp_path / "missing" / "updates.json"))
    part = up.Updates(None).start()
    assert part.monitor is None and part.first == 0


def test_the_shell_starts_it():
    from kiteshell import app
    assert "updates" in app.MODULES and "updates" not in app.FIRST


def test_file_monitor_brings_a_new_list(up, monkeypatch, tmp_path):
    """The real Gio file monitor: a list written as root writes it (a new
    file renamed over the old one) is read once, after it settles."""
    import time as _time
    from gi.repository import GLib
    monkeypatch.setattr(up, "START_DELAY", 0)
    monkeypatch.setattr(up, "SETTLE_MS", 50)
    write_state(up, state(("brave-browser", "2", False), notable=["Brave"]))
    f = FakeUpdates(up)
    f.part.start()
    assert f.part.monitor is not None

    def spin(until, limit=3.0):
        end = _time.monotonic() + limit
        ctx = GLib.MainContext.default()
        while not until() and _time.monotonic() < end:
            ctx.iteration(False)
            _time.sleep(0.01)
    try:
        spin(lambda: f.shown)
        assert f.shown == ["1 update: Brave."]                          # at start
        tmp = os.path.join(os.path.dirname(up.STATE), ".updates.new")
        with open(tmp, "w") as fh:
            json.dump(state(("brave-browser", "2", False), ("code", "3", False), notable=["Brave", "VS Code"]), fh)
        os.replace(tmp, up.STATE)
        spin(lambda: len(f.shown) > 1)
        spin(lambda: False, limit=0.3)                                  # nothing more comes
        assert f.shown == ["1 update: Brave.", "2 updates, including Brave and VS Code."]
    finally:
        f.part.stop()


def test_saved_ids_are_not_trusted_after_a_restart(up, tmp_path, monkeypatch):
    """Review 2026-12-19: after a restart the notification server may number
    from 1 again, so an id saved by an earlier shell could be another app's
    card: a new shell trusts only the ids of cards it sent itself."""
    from gi.repository import GLib
    path = tmp_path / "announced.json"
    monkeypatch.setattr(up, "SEEN", str(path), raising=False)
    up.save_seen({"deb:a=1": 5}, [3], str(path))
    monkeypatch.setattr(up, "load_seen", lambda path=None: ({"deb:a=1": 5}, [3]))
    opened = []
    monkeypatch.setattr(up, "open_updates", lambda: opened.append(1))
    part = up.Updates(None)
    assert part.seen == {"deb:a=1": 5} and part.ids == []
    part.on_action(None, None, None, None, None, GLib.Variant("(us)", (3, "default")))
    assert opened == []
