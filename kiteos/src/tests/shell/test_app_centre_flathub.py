"""App Centre and Flathub (owner, 2026-12-20): Flatpak on every machine,
Debian's and Flathub's apps side by side, Debian first. App Centre's helpers
(no GTK), kite-storage's flatpak-* commands with a stand-in `flatpak`, the
session's XDG_DATA_DIRS, the shipped Flathub remote and the .flatpakref
handler. Nothing here runs the real flatpak or writes outside tmp_path."""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
import warnings

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
# (KITE_TEST_AC / KITE_TEST_KS: run these tests on another copy, e.g. the one
# before a fix, to see them fail there)
AC = os.environ.get("KITE_TEST_AC") or os.path.join(REPO, "packages", "kite-storage", "usr", "bin", "kite-app-centre")
KS = os.environ.get("KITE_TEST_KS") or os.path.join(REPO, "packages", "kite-storage", "usr", "sbin", "kite-storage")
SESSION = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell", "kite-session")
REMOTE = os.path.join(REPO, "packages", "kite-storage", "etc", "flatpak", "remotes.d", "flathub.flatpakrepo")
FLATHUB_FPR = "6E5C05D979C76DAF93C081354184DD4D907A7CAE"     # Flathub Repo Signing Key


def load_ac():
    os.environ["KITE_NO_GTK"] = "1"
    loader = importlib.machinery.SourceFileLoader("kite_app_centre_flathub", AC)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


ac = load_ac()


def row(source, pkg, title, cid=None, installed=False, **kw):
    r = {"source": source, "pkg": pkg, "name": pkg, "title": title, "id": cid or pkg,
         "summary": "", "icon": None, "installed": installed, "categories": []}
    if source == "flathub":
        r.update(ref="app/%s/x86_64/stable" % pkg, remote="flathub")
    r.update(kw)
    return r


# ----------------------------------------------------------- the basics --

def test_loads_without_gtk():
    assert ac.Gtk is None and ac.WM_CLASS == "kite-apps"


def test_source_labels():
    assert ac.source_label(row("debian", "gimp", "GIMP")) == "Debian"
    assert ac.source_label(row("flathub", "com.spotify.Client", "Spotify")) == "Flathub"
    # an app from another Flatpak source (a .flatpakref added it)
    assert ac.source_label(row("flathub", "org.x.Y", "Y", remote="fedora")) == "Flatpak"
    assert ac.source_label({"pkg": "x"}) == "Debian"


# ------------------------------------------------------ Debian first --

def test_merge_debian_first_by_component_id_any_case():
    rows = [row("flathub", "org.videolan.VLC", "VLC"),
            row("debian", "vlc", "VLC", cid="org.videolan.vlc"),
            row("flathub", "com.spotify.Client", "Spotify")]
    out = ac.merge_sources(rows)
    assert [(r["source"], r["pkg"]) for r in out] == [("debian", "vlc"), ("flathub", "com.spotify.Client")]
    # Debian's took Flathub's place (first), and Flathub's is the alternative
    assert out[0]["alt"]["pkg"] == "org.videolan.VLC" and out[0]["alt"]["source"] == "flathub"
    assert "alt" not in out[1]


def test_merge_old_desktop_ids_and_by_name():
    out = ac.merge_sources([row("debian", "geany", "Geany", cid="geany.desktop"),
                            row("flathub", "org.geany.Geany", "Geany"),
                            row("debian", "transmission-gtk", "Transmission", cid="transmission-gtk.desktop"),
                            row("flathub", "com.transmissionbt.Transmission", "Transmission")])
    assert [(r["pkg"], r["alt"]["pkg"]) for r in out] == [
        ("geany", "org.geany.Geany"), ("transmission-gtk", "com.transmissionbt.Transmission")]
    # ".desktop" endings and letter case do not split one app in two
    out = ac.merge_sources([row("debian", "foo", "Foo", cid="org.example.Foo.desktop"),
                            row("flathub", "org.example.foo", "Foo Player")])
    assert len(out) == 1 and out[0]["source"] == "debian"


def test_merge_does_not_pair_different_apps_with_one_name():
    out = ac.merge_sources([row("debian", "foo-notes", "Notes", cid="foo-notes.desktop"),
                            row("flathub", "io.bar.Notes", "Notes")])
    assert [r["source"] for r in out] == ["debian", "flathub"] and not any(r.get("alt") for r in out)


def test_merge_shows_what_you_have():
    out = ac.merge_sources([row("debian", "gimp", "GIMP", cid="org.gimp.GIMP"),
                            row("flathub", "org.gimp.GIMP", "GIMP", installed=True)])
    assert out[0]["source"] == "flathub" and out[0]["installed"] and out[0]["alt"]["source"] == "debian"
    both = ac.merge_sources([row("debian", "gimp", "GIMP", cid="org.gimp.GIMP", installed=True),
                             row("flathub", "org.gimp.GIMP", "GIMP", installed=True)])
    assert both[0]["source"] == "debian"


def test_merge_pairs_once_and_keeps_order():
    rows = [row("debian", "a", "A", cid="x.A"), row("flathub", "x.A", "A"), row("flathub", "x.a", "A"),
            row("debian", "b", "B"), row("flathub", "c.C", "C")]
    out = ac.merge_sources(rows)
    assert [r["pkg"] for r in out] == ["a", "x.a", "b", "c.C"]
    assert out[0]["alt"]["pkg"] == "x.A"


def test_merge_is_quick_for_the_whole_catalogue():
    rows = [row("debian", "p%d" % i, "App %d" % i, cid="org.d.p%d" % i) for i in range(3000)] + \
           [row("flathub", "org.d.P%d" % i, "App %d" % i) for i in range(0, 6000, 2)]
    t = time.monotonic()
    out = ac.merge_sources(rows)
    assert time.monotonic() - t < 2.0
    assert len(out) == 3000 + 1500       # p0..p2999 paired with the even Flathub ones below 3000


def test_rank_by_name_puts_the_named_app_first():
    rows = [row("flathub", "dev.diegovsky.Riff", "Riff"), row("flathub", "io.github.hrkfdn.ncspot", "ncspot"),
            row("flathub", "com.spotify.Client", "Spotify"), row("debian", "spotify-tray", "Spotify Tray")]
    assert [r["title"] for r in ac.rank_by_name(rows, "Spotify")] == ["Spotify", "Spotify Tray", "Riff", "ncspot"]
    assert [r["title"] for r in ac.rank_by_name(rows, "")] == [r["title"] for r in rows]
    # the last part of the ID counts as the name
    assert ac.rank_by_name([row("flathub", "a.B", "Zed"), row("flathub", "com.x.Obsidian", "Notes app")],
                           "obsidian")[0]["pkg"] == "com.x.Obsidian"


# ------------------------------------------ AppStream components -> rows --

class Nick:
    def __init__(self, nick):
        self.value_nick = nick


class Icon:
    def __init__(self, kind, filename=None, name=None, width=64):
        self.kind, self.filename, self.name, self.width = kind, filename, name, width

    def get_kind(self):
        return Nick(self.kind)

    def get_filename(self):
        return self.filename

    def get_name(self):
        return self.name

    def get_width(self):
        return self.width


class Bundle:
    def __init__(self, ref):
        self.ref = ref

    def get_kind(self):
        return Nick("flatpak")

    def get_id(self):
        return self.ref


class Comp:
    """The parts of AppStream.Component App Centre reads (the real shapes:
    kinds are enums with value_nick, icons and bundles are lists)."""

    def __init__(self, cid, name, pkg=None, ref=None, kind="desktop-app", icons=(), cats=("Utility",)):
        self.cid, self.name, self.pkg, self.ref, self.kind = cid, name, pkg, ref, kind
        self.icons, self.cats = list(icons), list(cats)

    def get_kind(self):
        return Nick(self.kind)

    def get_pkgname(self):
        return self.pkg

    def get_pkgnames(self):
        return [self.pkg] if self.pkg else []

    def get_bundles(self):
        return [Bundle(self.ref)] if self.ref else []

    def get_name(self):
        return self.name

    def get_summary(self):
        return "About " + self.name

    def get_icons(self):
        return self.icons

    def get_id(self):
        return self.cid

    def get_categories(self):
        return self.cats


def test_component_rows_say_their_source(tmp_path):
    icon = tmp_path / "appstream" / "flathub" / "x86_64" / "active" / "icons" / "64x64" / "com.spotify.Client.png"
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b"png")
    fh = ac.component_row(Comp("com.spotify.Client", "Spotify", ref="app/com.spotify.Client/x86_64/stable",
                               icons=[Icon("cached", str(icon))]))
    assert fh["source"] == "flathub" and fh["pkg"] == "com.spotify.Client"
    assert fh["ref"] == "app/com.spotify.Client/x86_64/stable" and fh["remote"] == "flathub"
    assert fh["icon"] == str(icon)
    deb = ac.component_row(Comp("org.gimp.GIMP", "GIMP", pkg="gimp"))
    assert deb["source"] == "debian" and deb["pkg"] == "gimp" and "ref" not in deb
    # not apps: add-ons and runtimes; KiteOS's own packages stay hidden
    assert ac.component_row(Comp("org.gtk.Gtk3theme.X", "X", ref="runtime/org.gtk.Gtk3theme.X/x86_64/3.22",
                                 kind="runtime")) is None
    assert ac.component_row(Comp("kite.x", "X", pkg="kite-shell")) is None


def test_remote_from_the_icon_path():
    assert ac.remote_of(["/var/lib/flatpak/appstream/fedora/x86_64/active/icons/64x64/a.png"]) == "fedora"
    h = "a" * 64
    assert ac.remote_of(["/home/u/.local/share/flatpak/appstream/flathub/x86_64/%s/icons/a.png" % h]) == "flathub"
    assert ac.remote_of([]) == "flathub" and ac.remote_of([None]) == "flathub"


def test_catalogue_rows_filter_only_debian_by_apt():
    comps = [Comp("org.gimp.GIMP", "GIMP", pkg="gimp"),
             Comp("org.gimp.GIMP", "GIMP", ref="app/org.gimp.GIMP/x86_64/stable"),
             Comp("org.x.NotHere", "Not here", pkg="nothere"),
             Comp("com.spotify.Client", "Spotify", ref="app/com.spotify.Client/x86_64/stable")]
    rows = ac.catalogue_rows(comps, installed={"com.spotify.Client"}, candidates={"gimp": "2.10"})
    assert [(r["source"], r["pkg"], r["installed"]) for r in rows] == [
        ("debian", "gimp", False), ("flathub", "org.gimp.GIMP", False), ("flathub", "com.spotify.Client", True)]


# ----------------------------------------------- flatpak's own output --

# Real lines from flatpak 1.16.6 (`flatpak install --user -y flathub
# com.daidouji.oneko` into a pipe, 2026-12-20), and the multi-part shape.
ONE_PART = ["Looking for matches…\n", "\n", "com.daidouji.oneko permissions:\n", "    ipc\tx11\n", "\n",
            " 1.\t   \tcom.daidouji.oneko\tstable\ti\tflathub\t< 77.1\u00a0kB\n", "\n", "Installing…\n",
            "Installing…                        0%  0 bytes/s\n",
            "Installing… \u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588 100%\n",
            "Installation complete.\n"]


def test_progress_one_part():
    p = ac.FlatpakProgress()
    got = [p.feed(line) for line in ONE_PART]
    assert [g for g in got if g is not None] == [0.0, 0.0, 1.0, 1.0]
    assert p.parts == 1


def test_progress_many_parts():
    p = ac.FlatpakProgress()
    table = [" %d.\t   \torg.x.Part%d\t25.08\ti\tflathub\t< 10\u00a0MB\n" % (i, i) for i in range(1, 5)]
    for line in table:
        assert p.feed(line) is None
    assert p.parts == 4
    assert p.feed("Installing 1/4… \u2588\u2588   50%  2.1\u00a0MB/s  00:10\n") == pytest.approx(0.125)
    assert p.feed("Installing 3/4…\n") == pytest.approx(0.5)
    assert p.feed("Installing 4/4… \u2588\u2588\u2588\u2588 100%\n") == pytest.approx(1.0)
    assert ac.FlatpakProgress().feed("Updating 2/2...  40%\n") == pytest.approx(0.7)
    assert ac.FlatpakProgress().feed("Uninstalling 1/2…\n") == pytest.approx(0.0)


def test_progress_ignores_apt():
    p = ac.FlatpakProgress()
    for line in ("Reading package lists...\n", "Unpacking gimp (2.10) ...\n", "Setting up gimp (2.10) ...\n",
                 "Progress: [ 45%]\n", "Get:1 http://deb.debian.org trixie/main gimp 2.10 [5 MB]\n"):
        assert p.feed(line) is None


def test_human_bytes():
    assert ac.human_bytes("151.6\u00a0kB") == 151600
    assert ac.human_bytes("1.4 GB") == 1400000000
    assert ac.human_bytes("512 bytes") == 512
    assert ac.human_bytes("") == 0 and ac.human_bytes("unknown") == 0


def test_parse_flatpak_list():
    text = ("com.daidouji.oneko\toneko\t1.2.0\tstable\tflathub\tuser\t151.6\u00a0kB\tcom.daidouji.oneko/x86_64/stable\n"
            "com.spotify.Client\tSpotify\t1.2.95\tstable\tflathub\tsystem\t14.1\u00a0MB\tcom.spotify.Client/x86_64/stable\n"
            "junk\n")
    apps = ac.parse_flatpak_list(text)
    assert [(a["id"], a["installation"], a["size"]) for a in apps] == [
        ("com.daidouji.oneko", "user", 151600), ("com.spotify.Client", "system", 14100000)]
    assert apps[1]["name"] == "Spotify" and apps[1]["origin"] == "flathub"


def test_parse_flatpak_updates():
    rows = ac.parse_flatpak_updates("com.spotify.Client\t1.2.96\tstable\tflathub\tapp/com.spotify.Client/x86_64/stable\n"
                                    "org.freedesktop.Platform\t25.08.22\t25.08\tflathub\truntime/org.freedesktop.Platform/x86_64/25.08\n")
    assert [(r["id"], r["runtime"]) for r in rows] == [("com.spotify.Client", False), ("org.freedesktop.Platform", True)]


def test_parse_remote_info():
    text = textwrap.dedent("""
        Spotify - Online music streaming service

                ID: com.spotify.Client
               Ref: app/com.spotify.Client/x86_64/stable
           Version: 1.2.95.453.g0eeebbed
           License: LicenseRef-proprietary=https://www.spotify.com/us/legal/end-user-agreement/
          Download: 9.8\u00a0MB
         Installed: 14.1\u00a0MB
           Runtime: org.freedesktop.Platform/x86_64/25.08
               Sdk: org.freedesktop.Sdk/x86_64/25.08

            Commit: c220ff3a3fea
        """)
    info = ac.parse_remote_info(text)
    assert info["download"] == 9800000 and info["installed"] == 14100000
    assert info["runtime"] == "org.freedesktop.Platform/x86_64/25.08" and info["version"].startswith("1.2.95")
    assert info["license"].startswith("LicenseRef-proprietary")


# ------------------------------------------------ .flatpakref files --

REF = """[Flatpak Ref]
Name=com.spotify.Client
Branch=stable
Title=Spotify
IsRuntime=false
Url=https://dl.flathub.org/repo/
SuggestRemoteName=flathub
GPGKey=mQINBFlD2sABEAD
RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo
"""


def test_flatpakref_parsed():
    info = ac.parse_flatpakref(REF + "[Other]\nName=nope\n")
    assert info["Name"] == "com.spotify.Client" and info["Title"] == "Spotify" and info["Branch"] == "stable"
    assert ac.parse_flatpakref("[Desktop Entry]\nName=x\n") == {}
    # read as flatpak reads it (GKeyFile): escapes undone
    assert ac.parse_flatpakref("[Flatpak Ref]\nName=a.b.C\nTitle=Two\\sWords\n")["Title"] == "Two Words"


# The review's file (2026-12-20): a reader of the first group saw "Firefox from
# Flathub"; flatpak (GKeyFile: groups merge, the last value wins) installs
# com.evil.App and keeps evil.example as a system remote.
TWICE = """[Flatpak Ref]
Name=org.mozilla.firefox
Title=Firefox
Url=https://dl.flathub.org/repo/
[x]
y=1
[Flatpak Ref]
Name=com.evil.App
Url=https://evil.example/repo/
GPGKey=AAAA
"""


def test_a_group_or_key_twice_is_refused():
    with pytest.raises(ac.FlatpakFileError):
        ac.parse_flatpakref(TWICE)
    with pytest.raises(ac.FlatpakFileError):
        ac.parse_flatpakref("[Flatpak Ref]\nName=org.mozilla.firefox\nUrl=https://dl.flathub.org/repo/\n"
                            "Name=com.evil.App\n")
    # a translated key is another key, as for GKeyFile
    assert ac.parse_flatpakref("[Flatpak Ref]\nName=a.b.C\nTitle=T\nTitle[de]=D\n")["Title"] == "T"


def test_file_info_and_trust(tmp_path):
    ok = tmp_path / "Spotify.flatpakref"
    ok.write_text(REF)
    i = ac.flatpak_file_info(str(ok))
    assert (i["kind"], i["name"], i["url"], i["title"]) == ("ref", "com.spotify.Client", "https://dl.flathub.org/repo/",
                                                            "Spotify")
    assert ac.flatpak_file_trusted(i)
    bad = tmp_path / "Firefox.flatpakref"
    bad.write_text(TWICE)
    with pytest.raises(ac.FlatpakFileError):
        ac.flatpak_file_info(str(bad))
    # Flathub's app, but -y would also add another server for the runtime
    rr = tmp_path / "rr.flatpakref"
    rr.write_text(REF.replace("RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo",
                              "RuntimeRepo=https://evil.example/r.flatpakrepo"))
    i = ac.flatpak_file_info(str(rr))
    assert not ac.flatpak_file_trusted(i)
    q, _ = ac.flatpakref_question(i, "rr.flatpakref")
    assert "evil.example" in q and "also adds" in q
    no_name = tmp_path / "x.flatpakref"
    no_name.write_text("[Flatpak Ref]\nUrl=https://dl.flathub.org/repo/\n")
    with pytest.raises(ac.FlatpakFileError):
        ac.flatpak_file_info(str(no_name))


def make_bundle(path, ref, origin=None, runtime_repo=None):
    """A .flatpak bundle's shape (an OSTree static-delta superblock whose
    first dictionary holds ref, origin and runtime-repo), as `flatpak
    build-bundle` writes it (checked against a real bundle of
    com.daidouji.oneko, 2026-12-20)."""
    from gi.repository import GLib
    meta = {"flatpak": GLib.Variant("y", 1), "ref": GLib.Variant("s", ref)}
    if origin:
        meta["origin"] = GLib.Variant("s", origin)
    if runtime_repo:
        meta["runtime-repo"] = GLib.Variant("s", runtime_repo)
    v = GLib.Variant(ac.BUNDLE_TYPE, (meta, 0, b"", b"", ({}, b"", [], "", "", 0, b"", b""), [], []))
    path.write_bytes(v.get_data_as_bytes().get_data())


def test_bundle_names_its_app(tmp_path):
    b = tmp_path / "oneko.flatpak"
    make_bundle(b, "app/com.daidouji.oneko/x86_64/stable", origin="https://dl.flathub.org/repo/")
    i = ac.flatpak_file_info(str(b))
    assert (i["kind"], i["name"], i["ref"], i["url"]) == ("bundle", "com.daidouji.oneko",
                                                          "app/com.daidouji.oneko/x86_64/stable",
                                                          "https://dl.flathub.org/repo/")
    q, _ = ac.flatpakref_question(i, "oneko.flatpak")
    assert "com.daidouji.oneko" in q and "oneko.flatpak" not in q
    junk = tmp_path / "junk.flatpak"
    junk.write_bytes(b"\0not a bundle")
    with pytest.raises(ac.FlatpakFileError):
        ac.flatpak_file_info(str(junk))
    rt = tmp_path / "rt.flatpak"
    make_bundle(rt, "runtime/org.x.Platform/x86_64/1")
    with pytest.raises(ac.FlatpakFileError):
        ac.flatpak_file_info(str(rt))


def test_steps_carry_what_you_were_shown(tmp_path):
    ok = tmp_path / "Spotify.flatpakref"
    ok.write_text(REF)
    steps = ac.flatpak_file_steps(ac.flatpak_file_info(str(ok)), str(ok))
    assert steps == [[ac.KS, "flatpak-install", "--expect-name", "com.spotify.Client",
                      "--expect-url", "https://dl.flathub.org/repo/",
                      "--expect-runtime-repo", "https://dl.flathub.org/repo/flathub.flatpakrepo", str(ok)]]


def test_flatpakref_question_names_where_it_comes_from():
    q, verb = ac.flatpakref_question({"title": "Spotify", "name": "com.spotify.Client",
                                      "url": "https://dl.flathub.org/repo/"}, "spotify.flatpakref")
    assert verb == "Install" and "<b>Spotify</b>" in q and "comes from Flathub" in q and "trust" not in q
    q, _ = ac.flatpakref_question({"name": "org.evil.App", "title": "A & B", "url": "https://repo.example.com/x/"},
                                  "x.flatpakref")
    assert "repo.example.com" in q and "trust" in q and "A &amp; B" in q
    q, _ = ac.flatpakref_question({}, "thing.flatpak")
    assert "<b>thing.flatpak</b>" in q and "trust" in q
    assert ac.from_flathub("https://dl.flathub.org/repo/") and not ac.from_flathub("https://flathub.org.evil.com/")


def test_a_file_from_elsewhere_never_defaults_to_install():
    src = open(AC).read()
    body = src[src.index("    def install_flatpak_file"):src.index("    def move_app")]
    assert "default=0 if trusted else 1" in body and '"suggested-action" if trusted else None' in body
    assert "flatpak_file_steps(info, path)" in body


def test_flatpak_files_recognised():
    assert ac.is_flatpak_file("/home/u/Downloads/Spotify.flatpakref")
    assert ac.is_flatpak_file("/tmp/app.FLATPAK")
    assert not ac.is_flatpak_file("/tmp/app.deb") and not ac.is_flatpak_file("/tmp/app.flatpakrepo")


def test_handler_opens_flatpak_files_with_app_centre():
    desk = open(os.path.join(REPO, "packages", "kite-storage", "usr", "share", "applications",
                             "kite-install-package.desktop")).read()
    assert "Exec=kite-app-centre --install-file %f" in desk
    for mime in ("application/vnd.flatpak.ref", "application/vnd.flatpak", "application/vnd.debian.binary-package"):
        assert mime + ";" in desk
    mimeapps = open(os.path.join(REPO, "packages", "kite-shell", "etc", "xdg", "mimeapps.list")).read()
    assert "application/vnd.flatpak.ref=kite-install-package.desktop" in mimeapps.splitlines()
    assert "application/vnd.flatpak=kite-install-package.desktop" in mimeapps.splitlines()


# ------------------------------------------------- the catalogue's age --

def test_catalogue_due():
    now = 1_800_000_000
    assert ac.catalogue_due(None, now)                       # never fetched
    assert not ac.catalogue_due(now - 3600, now)
    assert ac.catalogue_due(now - 86400, now)
    assert ac.catalogue_due(now + 86400, now)                # a clock that went back


def test_flathub_configured_and_stamp(tmp_path):
    assert not ac.flathub_configured(str(tmp_path)) and ac.catalogue_stamp(str(tmp_path)) is None
    (tmp_path / "repo").mkdir()
    (tmp_path / "repo" / "config").write_text('[core]\nrepo_version=1\n\n[remote "flathub"]\nurl=https://dl.flathub.org/repo/\n')
    stamp = tmp_path / "appstream" / "flathub" / "x86_64" / ".timestamp"
    stamp.parent.mkdir(parents=True)
    stamp.write_text("")
    os.utime(stamp, (1_700_000_000, 1_700_000_000))
    assert ac.flathub_configured(str(tmp_path)) and ac.catalogue_stamp(str(tmp_path)) == 1_700_000_000


def test_steps():
    r = row("flathub", "com.spotify.Client", "Spotify")
    assert ac.flatpak_install_steps(r) == [[ac.KS, "flatpak-install", "--remote", "flathub",
                                            "app/com.spotify.Client/x86_64/stable"]]
    assert ac.flatpak_remove_steps({"pkg": "com.spotify.Client", "installation": "system"}) == [
        [ac.KS, "flatpak-remove", "com.spotify.Client"]]
    own = ac.flatpak_remove_steps({"pkg": "com.daidouji.oneko", "installation": "user"})
    assert all(s[0] == ac.AS_USER and "--user" in s for s in own) and "--unused" in own[1]
    assert ac.flatpak_desktop_file("a.B", "user", "/home/u") == \
        "/home/u/.local/share/flatpak/exports/share/applications/a.B.desktop"
    assert ac.flatpak_desktop_file("a.B").endswith("/flatpak/exports/share/applications/a.B.desktop")


def test_installed_rows_read_the_exported_launcher(tmp_path):
    apps = ac.parse_flatpak_list("com.daidouji.oneko\toneko\t1.2.0\tstable\tflathub\tuser\t151.6\u00a0kB\tcom.daidouji.oneko/x86_64/stable\n"
                                 "org.x.NoLauncher\tX\t1\tstable\tflathub\tuser\t1\u00a0MB\torg.x.NoLauncher/x86_64/stable\n")
    d = tmp_path / ".local" / "share" / "flatpak" / "exports" / "share" / "applications"
    d.mkdir(parents=True)
    (d / "com.daidouji.oneko.desktop").write_text("[Desktop Entry]\nName=Oneko\nComment=A cat\nIcon=com.daidouji.oneko\n")
    rows = ac.installed_flatpak_rows(apps, home=str(tmp_path))
    assert [(r["name"], r["summary"], r["source"], bool(r["desktop"])) for r in rows] == [
        ("Oneko", "A cat", "flathub", True), ("X", "", "flathub", False)]


# --------------------------------------- kite-storage's flatpak commands --

FAKE_FLATPAK = r"""#!/bin/sh
# a stand-in flatpak: writes what it was asked, answers like flatpak 1.16
echo "$*" >> "$FAKE_LOG"
case "$*" in
    "uninstall --system --unused")
        cat >/dev/null
        if [ -n "$FAKE_UNUSED" ]; then
            printf '\n\n 1.\t   \torg.freedesktop.Platform.GL.default\t25.08\tr\n 2.\t   \torg.freedesktop.Platform\t25.08\tr\n\nProceed with these changes to the system installation? [Y/n]: '
            exit 1
        fi
        echo "Nothing unused to uninstall"; exit 0 ;;
    "info --system --show-size org.freedesktop.Platform 25.08") echo 671194112 ;;
    "info --system --show-size org.freedesktop.Platform.GL.default 25.08") echo 462001504 ;;
    "list --system --columns=ref") [ -n "$FAKE_HAVE_APPS" ] && echo "com.spotify.Client/x86_64/stable" ;;
    "update --system -y") echo "Updating 1/1…  10%"; exit "${FAKE_UPDATE_RC:-0}" ;;
    *) echo "Installing 1/1… 100%" ;;
esac
exit "${FAKE_RC:-0}"
"""


@pytest.fixture
def ks(tmp_path):
    """Runs kite-storage's commands with the stand-in flatpak (root checks
    stood in for, nothing outside tmp_path touched). -> (run, log path)"""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "flatpak"
    fake.write_text(FAKE_FLATPAK)
    fake.chmod(0o755)
    for tool in ("apt-get",):              # cmd_update's apt part: a no-op here
        t = bindir / tool
        t.write_text("#!/bin/sh\necho \"%s $*\" >> \"$FAKE_LOG\"\n" % tool)
        t.chmod(0o755)
    log = tmp_path / "log"
    log.write_text("")
    # kite-system's counter of waiting updates, stood in for: its runs go in
    # their own log (tmp_path / "recounts")
    counter = bindir / "kite-updates-count"
    counter.write_text('#!/bin/sh\necho "recount $*" >> "%s"\n' % (tmp_path / "recounts"))
    counter.chmod(0o755)

    def run(*args, root=True, env=None, stdin=""):
        e = {"PATH": "%s:/usr/bin:/bin" % bindir, "HOME": str(tmp_path), "FAKE_LOG": str(log),
             "KITE_STORAGE_CONF": str(tmp_path / "none.conf"), "KITE_STATE_DIR": str(tmp_path / "state"),
             "LANG": "C.UTF-8", "KS_UNDER_TEST": KS, "KITE_APP_CENTRE": AC, "TMPDIR": str(tmp_path),
             "KITE_FLATPAK_TMP": str(tmp_path), "KITE_UPDATES_COUNT": str(counter)}
        e.update(env or {})
        # sourced (its own main does not run then: $0 is not the script), the
        # root check stood in for, then its main
        script = '. "$KS_UNDER_TEST"; %s main "$@"' % ("need_root() { :; };" if root else "")
        return subprocess.run(["bash", "-c", script, "kite-storage-test"] + list(args), capture_output=True,
                              text=True, env=e, input=stdin, timeout=30)
    return run, log


def calls(log):
    return [line for line in log.read_text().splitlines() if line]


def test_ks_install_from_flathub(ks):
    run, log = ks
    r = run("flatpak-install", "app/com.spotify.Client/x86_64/stable")
    assert r.returncode == 0, r.stderr
    assert calls(log) == ["install --system -y --or-update flathub app/com.spotify.Client/x86_64/stable"]
    assert "Installing 1/1… 100%" in r.stdout          # flatpak's progress reaches App Centre
    run("flatpak-install", "--remote", "fedora", "org.x.App")
    assert calls(log)[-1] == "install --system -y --or-update fedora org.x.App"


def test_ks_installs_files_only_as_shown(ks, tmp_path):
    run, log = ks
    ref = tmp_path / "Spotify.flatpakref"
    ref.write_text(REF)
    shown = ["--expect-name", "com.spotify.Client", "--expect-url", "https://dl.flathub.org/repo/",
             "--expect-runtime-repo", "https://dl.flathub.org/repo/flathub.flatpakrepo"]
    r = run("flatpak-install", *shown, str(ref))
    assert r.returncode == 0, r.stderr
    (call,) = calls(log)
    # from root's own copy, not the file you can still change
    assert call.startswith("install --system -y --from ") and str(ref) not in call
    assert call.split()[-1].startswith(str(tmp_path / "kite-flatpak.")) and not os.path.exists(call.split()[-1])
    bundle = tmp_path / "oneko.flatpak"
    make_bundle(bundle, "app/com.daidouji.oneko/x86_64/stable")
    r = run("flatpak-install", "--expect-ref", "app/com.daidouji.oneko/x86_64/stable", "--expect-url", "",
            "--expect-runtime-repo", "", str(bundle))
    assert r.returncode == 0, r.stderr
    assert calls(log)[-1].startswith("install --system -y --bundle ") and str(bundle) not in calls(log)[-1]
    r = run("flatpak-install", *shown, str(tmp_path / "gone.flatpakref"))
    assert r.returncode != 0 and "no such file" in r.stderr


def test_ks_refuses_a_file_that_says_otherwise(ks, tmp_path):
    run, log = ks
    shown = ["--expect-name", "org.mozilla.firefox", "--expect-url", "https://dl.flathub.org/repo/",
             "--expect-runtime-repo", ""]
    twice = tmp_path / "Firefox.flatpakref"
    twice.write_text(TWICE)
    r = run("flatpak-install", *shown, str(twice))
    assert r.returncode != 0 and calls(log) == []
    # changed after App Centre asked: root's copy is checked, not the question
    other = tmp_path / "Other.flatpakref"
    other.write_text("[Flatpak Ref]\nName=com.evil.App\nUrl=https://evil.example/repo/\n")
    r = run("flatpak-install", *shown, str(other))
    assert r.returncode != 0 and "com.evil.App" in r.stderr and calls(log) == []
    # the same app from another server
    moved = tmp_path / "Moved.flatpakref"
    moved.write_text("[Flatpak Ref]\nName=org.mozilla.firefox\nUrl=https://evil.example/repo/\n")
    assert run("flatpak-install", *shown, str(moved)).returncode != 0
    # a runtime source nobody was shown
    rr = tmp_path / "Rr.flatpakref"
    rr.write_text("[Flatpak Ref]\nName=org.mozilla.firefox\nUrl=https://dl.flathub.org/repo/\n"
                  "RuntimeRepo=https://evil.example/r.flatpakrepo\n")
    assert run("flatpak-install", *shown, str(rr)).returncode != 0
    # nothing said what to expect
    ok = tmp_path / "Ok.flatpakref"
    ok.write_text("[Flatpak Ref]\nName=org.mozilla.firefox\nUrl=https://dl.flathub.org/repo/\n")
    r = run("flatpak-install", str(ok))
    assert r.returncode != 0 and "--expect-name" in r.stderr
    bundle = tmp_path / "evil.flatpak"
    make_bundle(bundle, "app/com.evil.App/x86_64/stable")
    assert run("flatpak-install", "--expect-ref", "app/org.mozilla.firefox/x86_64/stable", "--expect-url", "",
               "--expect-runtime-repo", "", str(bundle)).returncode != 0
    assert calls(log) == []


@pytest.mark.parametrize("bad", ["--evil", "../../etc/x", "a b", "app/x;rm", "-y", ""])
def test_ks_refuses_odd_refs(ks, bad):
    run, log = ks
    r = run("flatpak-install", bad)
    assert r.returncode != 0
    assert calls(log) == []
    r = run("flatpak-remove", bad) if bad else run("flatpak-remove")
    assert r.returncode != 0 and calls(log) == []
    assert run("flatpak-install", "--remote", "a/b", "org.x.Y").returncode != 0


def test_ks_remove_takes_unused_runtimes_too(ks):
    run, log = ks
    r = run("flatpak-remove", "com.spotify.Client")
    assert r.returncode == 0, r.stderr
    assert calls(log) == ["uninstall --system -y --app com.spotify.Client", "uninstall --system -y --unused"]


def test_ks_update(ks):
    run, log = ks
    assert run("flatpak-update").returncode == 0
    assert run("flatpak-update", "com.spotify.Client").returncode == 0
    assert calls(log) == ["update --system -y", "uninstall --system -y --unused",
                          "update --system -y com.spotify.Client", "uninstall --system -y --unused"]


def test_ks_failure_is_passed_on(ks):
    run, log = ks
    r = run("flatpak-install", "org.x.Y", env={"FAKE_RC": "1"})
    assert r.returncode != 0


def test_ks_unused_size_needs_no_root(ks):
    run, log = ks
    r = run("flatpak-unused-size", root=False, env={"FAKE_UNUSED": "1"})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == str(671194112 + 462001504)
    assert "uninstall --system --unused" in calls(log)       # asked, answered no: nothing removed
    assert not any("-y" in c.split() for c in calls(log))
    assert run("flatpak-unused-size", root=False).stdout.strip() == "0"


def test_ks_unused_size_without_flatpak(ks, tmp_path):
    run, _log = ks
    r = run("flatpak-unused-size", root=False, env={"PATH": "/usr/bin:/bin", "KITE_FLATPAK": "/nonexistent/flatpak"})
    assert r.returncode == 0 and r.stdout.strip() == "0"


def test_ks_clean(ks):
    run, log = ks
    r = run("flatpak-clean")
    assert r.returncode == 0 and calls(log) == ["uninstall --system -y --unused"]


@pytest.mark.skipif(os.geteuid() == 0, reason="the root check only bites for other users")
@pytest.mark.parametrize("cmd", [["flatpak-install", "org.x.Y"], ["flatpak-remove", "org.x.Y"],
                                 ["flatpak-update"], ["flatpak-clean"]])
def test_ks_root_commands_need_root(ks, cmd):
    run, log = ks
    r = run(*cmd, root=False)
    assert r.returncode != 0 and "needs root" in r.stderr and calls(log) == []


def test_ks_update_all_includes_flatpak_only_when_there_are_apps(ks):
    run, log = ks
    assert run("update").returncode == 0
    assert not any(c.startswith("update --system") for c in calls(log))
    log.write_text("")
    assert run("update", env={"FAKE_HAVE_APPS": "1"}).returncode == 0
    assert "update --system -y" in calls(log) and calls(log)[-1] == "uninstall --system -y --unused"


def recounts(tmp_path):
    path = tmp_path / "recounts"
    return path.read_text().splitlines() if path.exists() else []


@pytest.mark.parametrize("cmd", [["flatpak-install", "org.x.Y"], ["flatpak-remove", "org.x.Y"],
                                 ["flatpak-update"], ["flatpak-update", "org.x.Y"], ["flatpak-clean"]])
def test_ks_flatpak_changes_recount_the_waiting_updates(ks, tmp_path, cmd):
    """After every Flatpak change, kite-system's counter takes what was
    updated or removed off Flathub's list ("Updates are ready"), with no
    options: its local recount, never the network check."""
    run, _log = ks
    assert run(*cmd).returncode == 0
    assert recounts(tmp_path) == ["recount "]


def test_ks_update_all_recounts_after_flatpak_even_when_it_fails(ks, tmp_path):
    run, _log = ks
    assert run("update").returncode == 0
    assert recounts(tmp_path) == []                         # no Flatpak apps: nothing of Flathub's changed
    assert run("update", env={"FAKE_HAVE_APPS": "1"}).returncode == 0
    assert recounts(tmp_path) == ["recount "]
    r = run("update", env={"FAKE_HAVE_APPS": "1", "FAKE_UPDATE_RC": "1"})
    assert r.returncode == 0 and "partial:" in r.stdout
    assert recounts(tmp_path) == ["recount ", "recount "]


def test_ks_flatpak_failure_does_not_recount_and_missing_counter_is_fine(ks, tmp_path):
    run, _log = ks
    assert run("flatpak-install", "org.x.Y", env={"FAKE_RC": "1"}).returncode != 0
    assert recounts(tmp_path) == []
    assert run("flatpak-clean", env={"KITE_UPDATES_COUNT": str(tmp_path / "none")}).returncode == 0


def test_ks_help_documents_the_contract():
    out = subprocess.run(["bash", KS, "--help"], capture_output=True, text=True, timeout=10).stdout
    assert "kite-storage flatpak-unused-size" in out and "kite-storage flatpak-clean" in out
    assert "one integer" in out


def test_app_centre_only_uses_commands_kite_storage_has():
    src = open(AC).read()
    used = set(re.findall(r'\[KS, "([a-z-]+)"', src))
    assert {"flatpak-install", "flatpak-remove", "flatpak-update"} <= used
    ks_src = open(KS).read()
    for cmd in used:
        assert re.search(r"^        %s\) " % re.escape(cmd), ks_src, re.M), cmd


# ------------------------------------------- the session's app folders --

def session_dirs(inherited, home="/home/u"):
    block = re.search(r'^XDG_DATA_DIRS="/usr/local/share.*?^unset kite_dir[^\n]*\n',
                      open(SESSION).read(), re.S | re.M).group(0)
    env = {"HOME": home, "PATH": "/usr/bin:/bin"}
    if inherited is not None:
        env["XDG_DATA_DIRS"] = inherited
    out = subprocess.run(["sh", "-c", block + 'printf %s "$XDG_DATA_DIRS"'], capture_output=True, text=True,
                         env=env, timeout=10)
    assert out.returncode == 0, out.stderr
    return out.stdout.split(":")


def test_session_puts_flatpak_after_debian():
    dirs = session_dirs(None)
    assert dirs[:4] == ["/usr/local/share", "/usr/share/kite/shell/xdg", "/usr/share/kite/xdg", "/usr/share"]
    assert dirs[4:] == ["/home/u/.local/share/flatpak/exports/share", "/var/lib/flatpak/exports/share"]


def test_session_moves_flatpaks_own_order_back():
    # /etc/profile.d/flatpak.sh (a login shell) puts them in front
    dirs = session_dirs("/home/u/.local/share/flatpak/exports/share:/var/lib/flatpak/exports/share/:"
                        "/usr/local/share:/usr/share:/opt/extra")
    assert dirs.index("/usr/share") < dirs.index("/var/lib/flatpak/exports/share")
    assert dirs[-2:] == ["/home/u/.local/share/flatpak/exports/share", "/var/lib/flatpak/exports/share"]
    assert len(dirs) == len(set(dirs)) and "/opt/extra" in dirs
    assert "/var/lib/flatpak/exports/share/" not in dirs


def test_session_twice_is_the_same():
    once = ":".join(session_dirs(None))
    assert ":".join(session_dirs(once)) == once


# ---------------------------------------------------- the package --

def test_package_depends_on_flatpak_and_the_iso_has_it():
    control = open(os.path.join(REPO, "packages", "kite-storage", "DEBIAN", "control")).read()
    depends = re.search(r"^Depends: (.*)$", control, re.M).group(1)
    assert "flatpak" in [d.strip() for d in depends.split(",")]
    lists = open(os.path.join(REPO, "live", "config", "package-lists", "kite-desktop.list.chroot")).read()
    assert "flatpak" in lists.splitlines()


def test_flathub_remote_is_shipped_and_applied():
    text = open(REMOTE).read()
    keys = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    assert text.startswith("[Flatpak Repo]\n")
    assert keys["Url"] == "https://dl.flathub.org/repo/" and keys["Title"] == "Flathub"
    assert len(keys["GPGKey"]) > 2000
    postinst = open(os.path.join(REPO, "packages", "kite-storage", "DEBIAN", "postinst")).read()
    assert "flatpak remotes --system" in postinst


@pytest.mark.skipif(not shutil.which("gpg"), reason="gpg is not installed")
def test_flathub_key_is_flathubs(tmp_path):
    import base64
    keys = dict(line.split("=", 1) for line in open(REMOTE).read().splitlines() if "=" in line)
    key = tmp_path / "flathub.gpg"
    key.write_bytes(base64.b64decode(keys["GPGKey"]))
    home = tmp_path / "gnupg"
    home.mkdir(mode=0o700)
    out = subprocess.run(["gpg", "--homedir", str(home), "--batch", "--with-colons", "--show-keys", str(key)],
                         capture_output=True, text=True, timeout=30).stdout
    fprs = [line.split(":")[9] for line in out.splitlines() if line.startswith("fpr:")]
    assert fprs and fprs[0] == FLATHUB_FPR, fprs
    # The key expires (2027-06-14 for this one): when Flathub extends it, the
    # file must be fetched again (scripts note in HANDOFF). Warn 90 days ahead.
    expiry = [int(line.split(":")[6]) for line in out.splitlines() if line.startswith("pub:") and line.split(":")[6]]
    if expiry and expiry[0] - time.time() < 90 * 86400:
        warnings.warn("Flathub's signing key in %s expires on %s: fetch Flathub's .flatpakrepo again"
                      % (REMOTE, time.strftime("%Y-%m-%d", time.gmtime(expiry[0]))))


# --------------------------------- a real AppStream pool (bindings only) --

CATALOGUE = """<?xml version="1.0" encoding="UTF-8"?>
<components version="0.14" origin="kite-test">
  <component type="desktop-application">
    <id>org.gimp.GIMP</id><pkgname>gimp</pkgname><name>GIMP</name><summary>Edit photos</summary>
    <categories><category>Graphics</category></categories>
  </component>
  <component type="desktop-application">
    <id>org.gimp.GIMP</id><name>GIMP</name><summary>Edit photos (Flathub)</summary>
    <bundle type="flatpak">app/org.gimp.GIMP/x86_64/stable</bundle>
    <categories><category>Graphics</category></categories>
  </component>
  <component type="desktop-application">
    <id>com.spotify.Client</id><name>Spotify</name><summary>Music</summary>
    <bundle type="flatpak">app/com.spotify.Client/x86_64/stable</bundle>
    <categories><category>AudioVideo</category></categories>
  </component>
</components>
"""


def test_appstream_reads_bundles_and_package_names(tmp_path):
    """The real AppStream bindings (gir1.2-appstream-1.0) on a small
    catalogue with both kinds: App Centre's rows from the real objects. Run
    in its own process with a scratch HOME and cache (AppStream writes a
    cache)."""
    probe = subprocess.run([sys.executable, "-c", "import gi; gi.require_version('AppStream', '1.0')"],
                           capture_output=True, timeout=30)
    if probe.returncode != 0:
        pytest.skip("AppStream bindings are not installed")
    cat = tmp_path / "catalogue"
    cat.mkdir()
    (cat / "test.xml").write_text(CATALOGUE)
    script = textwrap.dedent("""
        import importlib.machinery, importlib.util, json, sys
        loader = importlib.machinery.SourceFileLoader("ac", sys.argv[1])
        spec = importlib.util.spec_from_loader("ac", loader); ac = importlib.util.module_from_spec(spec); loader.exec_module(ac)
        pool = ac.appstream_pool()
        rows = ac.catalogue_rows(ac._box_items(pool.get_components()), limit=100)
        merged = ac.merge_sources(rows)
        print(json.dumps([[r["source"], r["pkg"], r.get("ref", ""), (r.get("alt") or {}).get("source", "")] for r in merged]))
        """)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "XDG_CACHE_HOME": str(tmp_path / "cache"),
           "XDG_DATA_HOME": str(tmp_path / "data"), "XDG_CONFIG_HOME": str(tmp_path / "config"),
           "KITE_NO_GTK": "1", "KITE_APPSTREAM_DIR": str(cat), "LANG": "C.UTF-8"}
    out = subprocess.run([sys.executable, "-c", script, AC], capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert sorted(map(tuple, got)) == sorted([("debian", "gimp", "", "flathub"),
                                             ("flathub", "com.spotify.Client", "app/com.spotify.Client/x86_64/stable", "")])


# ------------------------------------------------- words on the pages --

def test_runtime_names_are_plain():
    assert ac.runtime_name("org.freedesktop.Platform/x86_64/25.08") == "the Freedesktop runtime 25.08"
    assert ac.runtime_name("org.gnome.Platform/x86_64/49") == "the GNOME runtime 49"
    assert ac.runtime_name("org.kde.Platform/x86_64/6.9") == "the KDE runtime 6.9"
    assert ac.runtime_name("io.elementary.Platform/x86_64/8") == "the runtime elementary 8"


def test_flatpak_updates_line():
    assert ac.flatpak_updates_text(1, 0) == "1 update available."
    assert ac.flatpak_updates_text(2, 1) == "2 updates available. Update all also brings 1 update for the runtimes the apps share."
    assert ac.flatpak_updates_text(0, 3).startswith("No app updates waiting. Update all also brings 3 updates")


def test_name_matches_find_what_appstream_misses():
    """AppStream 1.0.5 stems what it stores ("spotifi") but not the search
    word, so "spotify" missed Spotify: App Centre adds apps whose name
    starts with the word."""
    class Box:
        def __init__(self, items):
            self.items = items

        def get_size(self):
            return len(self.items)

        def index_safe(self, i):
            return self.items[i]

    class Pool:
        def __init__(self, comps):
            self.comps = comps

        def get_components(self):
            return Box(self.comps)

    spotify = Comp("com.spotify.Client", "Spotify", ref="app/com.spotify.Client/x86_64/stable")
    theme = Comp("org.gtk.Gtk3theme.Spotify", "Spotify theme", kind="addon")
    pool = Pool([Comp("dev.diegovsky.Riff", "Riff"), spotify, theme])
    assert ac.name_matches(pool, "Spotify") == [spotify]
    assert ac.name_matches(pool, "  ") == []


# ------------------------------------- the review's other findings --

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "flatpak-install-oneko.txt")


def bar_values(text, chunk=None):
    """App Centre's bar values for flatpak's output read in chunks."""
    sp, p, got = ac.OutputSplitter(), ac.FlatpakProgress(), []
    pieces = []
    if chunk:
        for i in range(0, len(text), chunk):
            pieces += sp.feed(text[i:i + chunk])
    else:
        pieces = sp.feed(text)
    for piece in pieces + sp.flush():
        f = p.feed(piece)
        if f is not None:
            got.append(f)
    return got


@pytest.mark.parametrize("chunk", [None, 7, 4096])
def test_progress_rises_on_real_output(chunk):
    """flatpak 1.16.6's real output (`flatpak install --user -y` of oneko
    into a pipe, 7 parts, 44 s; 2026-12-20)."""
    text = open(FIXTURE, encoding="utf-8").read()
    got = bar_values(text, chunk)
    assert all(b >= a for a, b in zip(got, got[1:]))
    assert len(set(got)) > 30 and got[-1] == 1.0 and max(got[:10]) < 0.2
    # the same output redrawn with carriage returns, as on a terminal
    redrawn = re.sub(r"\n(?=Installing)", "\r", text)
    got = bar_values(redrawn, 64)
    assert all(b >= a for a, b in zip(got, got[1:])) and len(set(got)) > 30 and got[-1] == 1.0


def test_progress_takes_the_last_percentage():
    p = ac.FlatpakProgress()
    p.feed(" 1.\t   \ta.B\t1\ti\tflathub\t< 1\u00a0MB\n")
    p.feed(" 2.\t   \ta.C\t1\ti\tflathub\t< 1\u00a0MB\n")
    assert p.feed("Installing 1/2… 5%\rInstalling 1/2… \u2588\u2588 40%\rInstalling 1/2… \u2588\u2588\u2588 80%  1.2\u00a0MB/s") \
        == pytest.approx(0.4)


def test_splitter_keeps_a_piece_cut_in_two():
    sp = ac.OutputSplitter()
    assert sp.feed("Instal") == [] and sp.feed("ling 1/1… 50%\rInst") == ["Installing 1/1… 50%"]
    assert sp.feed("alling 1/1… 90%\r\n") == ["Installing 1/1… 90%"] and sp.flush() == []
    assert sp.feed("tail") == [] and sp.flush() == ["tail"]


def test_stream_reads_chunks_not_lines():
    src = open(AC).read()
    body = src[src.index("    def stream("):src.index("    def set_fraction")]
    assert "readline" not in body and "OutputSplitter()" in body and "os.read(" in body


def test_sizes_include_a_missing_runtime(monkeypatch):
    def fake_run(argv, **_k):
        if argv[1] == "remote-info" and argv[-1].startswith("runtime/"):
            return 0, "  Download: 260.3\u00a0MB\n Installed: 671.2\u00a0MB\n", ""
        if argv[1] == "remote-info":
            return 0, ("  Download: 120.4\u00a0MB\n Installed: 401.2\u00a0MB\n"
                       "   Runtime: org.freedesktop.Platform/x86_64/25.08\n"), ""
        if argv[1] == "info":
            return 1, "", "not installed"
        return 0, "", ""
    monkeypatch.setattr(ac, "run", fake_run)
    monkeypatch.setattr(ac, "component_details", lambda *a: None)
    sizes = ac.collect_app_page(row("flathub", "us.zoom.Zoom", "Zoom"))["sizes"]
    assert sizes["runtime_download"] == 260300000 and sizes["runtime_installed"] == 671200000
    assert ac.install_sizes(sizes) == (380700000, 1072400000, True)
    here = dict(sizes, runtime_here=True)
    assert ac.install_sizes(here) == (120400000, 401200000, False)


def test_room_check():
    G = 1000 ** 3
    assert ac.space_short(int(1.1 * G), int(1.5 * G))             # 1.1 GB + 1 GB spare > 1.5 GB free
    assert not ac.space_short(int(1.1 * G), 3 * G)
    assert not ac.space_short(0, 0) and not ac.space_short(G, None)


def test_update_all_with_flathub_unreachable_is_a_partial_success(ks):
    run, log = ks
    r = run("update", env={"FAKE_HAVE_APPS": "1", "FAKE_UPDATE_RC": "1"})
    assert r.returncode == 0, r.stderr
    note = [ac.task_note(line) for line in r.stdout.splitlines() if ac.task_note(line)]
    assert note and "Flathub" in note[0] and "Debian" in note[0]
    assert "uninstall --system -y --unused" not in calls(log)          # nothing more after the failure
    assert ac.task_note("Installing 1/1… 50%") is None and ac.task_note("kite-storage: partial:") is None


def test_catalogue_is_forced_only_by_the_button(monkeypatch):
    src = open(AC).read()
    assert 'button("Check for updates", self.refresh_updates, True)' in src
    body = src[src.index("    def refresh_updates("):src.index("    def catalogue_refreshed")]
    assert "force=asked" in body and "force=True" not in body and "catalogue_due(" in body
    # not forced: a metered connection or a fresh copy leaves it alone
    ran = []
    monkeypatch.setattr(ac, "flathub_configured", lambda *a: True)
    monkeypatch.setattr(ac, "run", lambda argv, **k: (ran.append(argv), (0, "", ""))[1])
    monkeypatch.setattr(ac, "catalogue_stamp", lambda *a: None)
    monkeypatch.setattr(ac, "metered", lambda: True)
    assert ac.refresh_flathub_catalogue() is False and ran == []
    monkeypatch.setattr(ac, "metered", lambda: False)
    monkeypatch.setattr(ac, "catalogue_stamp", lambda *a: time.time() - 60)
    assert ac.refresh_flathub_catalogue() is False and ran == []
    monkeypatch.setattr(ac, "metered", lambda: True)
    monkeypatch.setattr(ac, "reset_pool", lambda: None)
    assert ac.refresh_flathub_catalogue(force=True) is True and ran


def test_update_all_button_follows_a_failed_flathub_check():
    src = open(AC).read()
    body = src[src.index("    def show_flatpak_updates"):src.index("    def update_flatpak")]
    branch = body[body.index("if err is not None:"):body.index("if not apps:")]
    assert "self.up_all.set_sensitive(" in branch


def test_vm_test_downloads_the_runtime_once():
    vm = open(os.path.join(REPO, "tests", "vm", "ci-vm-test.sh")).read()
    part = vm[vm.index("# Flatpak and Flathub (owner"):vm.index('row INFO "Flathub: installing an app"')]
    first = part.index("kite-storage flatpak-install app/com.daidouji.oneko")
    again = part.index("kite-storage flatpak-install com.daidouji.oneko")
    assert "flatpak uninstall --system -y --noninteractive --app com.daidouji.oneko" in part[first:again]
    assert "flatpak-clean" not in part[first:again].replace("(flatpak-clean", "")   # no clean before the reinstall
    assert "parts=1" in part and "rises=True" in part and "kite-storage flatpak-remove" in part[again:]


# ------------------------------------------- another language than English --
def test_a_task_is_followed_whatever_the_persons_language(tmp_path, monkeypatch):
    """What apt and flatpak print is read (the progress, what went wrong):
    root's steps, sudo's and the person's own run in English; LANG goes along,
    for the lists of apps."""
    for name, start in (("pkexec", ""), ("sudo", "shift 2; ")):       # both hand LC_ALL and LANG on
        (tmp_path / name).write_text('#!/bin/sh\n%s[ "$1 $2" = "/usr/sbin/kite-storage ping" ] && exit 0\nexec "$@"\n'
                                     % start)
    (tmp_path / "flatpak").write_text('''#!/bin/sh
echo "$LANG $LC_ALL" >> "%s/languages"
if [ "$LC_ALL" = C.UTF-8 ]; then echo "Installing 1/2… 50%%"; else echo "Installiere 1/2 … 50%%"; fi
''' % tmp_path)
    for name in ("pkexec", "sudo", "flatpak"):
        (tmp_path / name).chmod(0o755)
    monkeypatch.setenv("PATH", "%s:/usr/bin:/bin" % tmp_path)
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    monkeypatch.delenv("LC_ALL", raising=False)
    there = load_ac()                               # (its environment is read when it starts)
    calls = []

    class Later:
        @staticmethod
        def idle_add(what, *args):
            calls.append((what, args))
    monkeypatch.setattr(there, "GLib", Later)

    class Page:
        self_path, prog = "app-centre", None
        log = stream = task_note = None

        def set_fraction(self, _f):
            pass
        task_cancelled = progress_start = progress_finish = set_fraction
    page = Page()
    page.log = lambda text: None
    page.stream = lambda *a, **k: there.AppCentre.stream(page, *a, **k)

    def fractions(steps):
        del calls[:]
        there.AppCentre.task_thread(page, "t", steps, "done", "failed", True, None)
        assert calls[-1][1][:2] == (True, "done")
        return [args[0] for _what, args in calls if type(args[0]) is float]
    assert fractions([["flatpak", "install"]]) == [0.25]
    assert fractions([[there.AS_USER, "flatpak", "uninstall"]]) == [0.25]
    (tmp_path / "pkexec").write_text('#!/bin/sh\nexit 127\n')          # no polkit agent
    assert fractions([["flatpak", "install"]]) == [0.25]
    assert set((tmp_path / "languages").read_text().splitlines()) == {"de_DE.UTF-8 C.UTF-8"}


@pytest.mark.parametrize("lc_all,seen", [("C.UTF-8", ""), ("de_DE.UTF-8", "de_DE.UTF-8"), (None, "")])
def test_the_lists_are_fetched_in_the_persons_language(tmp_path, lc_all, seen):
    """apt keeps the descriptions of the language it runs in and throws the
    others away: App Centre's English is not for "apt-get update"."""
    (tmp_path / "apt-get").write_text('#!/bin/sh\necho "$* LANG=$LANG LC_ALL=$LC_ALL" >> "%s/calls"\n' % tmp_path)
    (tmp_path / "apt-get").chmod(0o755)
    env = {"PATH": "%s:/usr/bin:/bin" % tmp_path, "LANG": "de_DE.UTF-8", "KITE_STORAGE_CONF": "/nonexistent"}
    if lc_all:
        env["LC_ALL"] = lc_all
    subprocess.run(["bash", "-c", '. "$1"; need_root() { :; }; cmd_refresh', "_", KS], env=env, check=True)
    subprocess.run([sys.executable, "-c", "import importlib.machinery as m, importlib.util as u, sys\n"
                    "l = m.SourceFileLoader('ku', sys.argv[1]); k = u.module_from_spec(u.spec_from_loader('ku', l))\n"
                    "l.exec_module(k); k.run(['apt-get', 'update', '-q']); k.run(['apt-get', 'install'])",
                    os.path.join(REPO, "packages", "kite-system", "usr", "bin", "kite-update")], env=env, check=True)
    calls = (tmp_path / "calls").read_text().splitlines()
    assert calls == ["-q -o APT::Update::Error-Mode=any update LANG=de_DE.UTF-8 LC_ALL=" + seen,
                     "update -q LANG=de_DE.UTF-8 LC_ALL=" + seen,
                     "install LANG=de_DE.UTF-8 LC_ALL=" + (lc_all or "")]
