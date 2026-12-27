"""App Centre (kite-storage) and the Drivers window (kite-system) on the new
desktop: the data behind the restyled windows, the KiteOS toolkit guarded,
the launchers. No display needed."""
import gzip
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KD = os.path.join(REPO, "packages", "kite-system", "usr", "sbin", "kite-drivers")
AC = os.path.join(REPO, "packages", "kite-storage", "usr", "bin", "kite-app-centre")
APPS = os.path.join(REPO, "packages", "kite-storage", "usr", "share", "applications")


def load(path, name):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------------------------ Drivers --
class FakeSurvey:
    managed = ["firmware-atheros", "firmware-iwlwifi", "firmware-realtek", "intel-microcode"]
    need = {"firmware-iwlwifi": [], "firmware-realtek": []}
    have = {"firmware-realtek", "firmware-atheros"}


def test_driver_rows_match_what_the_command_prints():
    kd = load(KD, "kd_rows")
    rows = {r["package"]: r for r in kd.survey_rows(FakeSurvey())}
    assert rows["firmware-iwlwifi"]["kind"] == "missing" and rows["firmware-iwlwifi"]["state"] == "Missing"
    assert rows["firmware-realtek"]["kind"] == "ok" and rows["firmware-realtek"]["state"] == "In use"
    assert rows["firmware-atheros"]["kind"] == "idle"
    assert rows["intel-microcode"]["kind"] == "absent" and rows["intel-microcode"]["state"] == "Not installed"
    assert rows["firmware-iwlwifi"]["name"] == "Intel Wi-Fi and Bluetooth"


def test_driver_window_data(tmp_path, monkeypatch):
    index = tmp_path / "index.gz"
    with gzip.open(str(index), "wt") as f:
        f.write("firmware-iwlwifi\tiwlwifi-so-a0.ucode\nfirmware-realtek\trtl_nic/rtl8168h-2.fw\n")
    klog = tmp_path / "klog"
    klog.write_text("firmware: failed to load iwlwifi-so-a0.ucode (-2)\n"
                    "firmware: failed to load ath10k/none.bin (-2)\n")
    monkeypatch.setenv("KITE_FW_INDEX", str(index))
    monkeypatch.setenv("KITE_KLOG", str(klog))
    monkeypatch.setenv("KITE_SYS", str(tmp_path / "sys"))
    monkeypatch.setenv("KITE_STICK", str(tmp_path / "no-stick"))
    kd = load(KD, "kd_data")
    kd.installed = lambda _packages: set()          # not what this computer has
    data = kd.window_data()
    assert not data["no_list"] and data["missing"]
    assert [r["package"] for r in data["rows"] if r["kind"] == "missing"] == ["firmware-iwlwifi"]
    assert any("ath10k/none.bin" in n for n in data["notes"])
    monkeypatch.setenv("KITE_FW_INDEX", str(tmp_path / "missing.gz"))
    assert load(KD, "kd_nolist").window_data()["no_list"]


def test_drivers_command_line_unchanged():
    text = read(KD)
    assert 'if args == ["--window"]:' in text and "return window()" in text
    # the window draws without X11, with the toolkit when it is there
    for word in ("GdkX11", "Wnck", "xprop", "wmctrl"):
        assert word not in text
    assert "import kiteui" in text and "except Exception" in text


# --------------------------------------------------------------- App Centre --
def test_app_centre_loads_without_gtk_or_toolkit(monkeypatch):
    monkeypatch.setenv("KITE_NO_GTK", "1")
    ac = load(AC, "ac_nogtk")
    assert ac.Gtk is None and ac.kiteui is None and ac.WM_CLASS == "kite-apps"
    assert ac.ICON == "kite-apps" and ac.ICON_FALLBACK == "system-software-install"


def test_app_centre_home_and_installed_helpers(monkeypatch):
    monkeypatch.setenv("KITE_NO_GTK", "1")
    ac = load(AC, "ac_helpers")
    policy = ("gimp:\n  Installed: (none)\n  Candidate: 2.10.38-1\n  Version table:\n"
              "kdenlive:\n  Installed: (none)\n  Candidate: (none)\n")
    assert ac.parse_policy(policy) == {"gimp": "2.10.38-1", "kdenlive": None}
    assert ac.parse_sizes("foot\t678\nthunar\t1300\nbroken\tx\n") == {"foot": 678 * 1024, "thunar": 1300 * 1024}
    assert [ac.size_text(n) for n in (0, 940_000, 2_000_000, 12_400_000, 1_200_000_000)] == \
        ["", "940 KB", "2.0 MB", "12 MB", "1.2 GB"]
    pkgs = ac.shop_packages()
    assert len(pkgs) == len(set(pkgs)) and "gimp" in pkgs and len(ac.FEATURED) == 3
    ids = [e[0] for e in ac.shop_entries()]
    assert len(ids) == len(set(ids))
    for entry in ac.shop_entries():
        assert len(entry) == 5 and all(entry), entry


class _Enum:
    def __init__(self, nick):
        self.value_nick = nick


class _Icon:
    def __init__(self, kind, name=None, filename=None, width=0):
        self._k, self._n, self._f, self._w = kind, name, filename, width

    def get_kind(self):
        return _Enum(self._k)

    def get_name(self):
        return self._n

    def get_filename(self):
        return self._f

    def get_width(self):
        return self._w


class _Image:
    def __init__(self, kind, url, width):
        self._k, self._u, self._w = kind, url, width

    def get_kind(self):
        return _Enum(self._k)

    def get_url(self):
        return self._u

    def get_width(self):
        return self._w


class _Shot:
    def __init__(self, images):
        self._i = images

    def get_images(self):
        return self._i


class _Comp:
    def __init__(self, cid, pkg, kind="desktop-app", name=None, summary="", icons=(), shots=(),
                 cats=(), desc="", lic=""):
        self.cid, self.pkg, self.kind = cid, pkg, kind
        self.name, self.summary, self.icons, self.shots = name or pkg.title(), summary, list(icons), list(shots)
        self.cats, self.desc, self.lic = list(cats), desc, lic

    def get_id(self):
        return self.cid

    def get_kind(self):
        return _Enum(self.kind)

    def get_pkgname(self):
        return self.pkg

    def get_pkgnames(self):
        return [self.pkg] if self.pkg else []

    def get_bundles(self):
        return []                 # Debian's: no Flatpak bundle (test_app_centre_flathub.py has Flathub's)

    def get_name(self):
        return self.name

    def get_summary(self):
        return self.summary

    def get_icons(self):
        return self.icons

    def get_categories(self):
        return self.cats

    def get_screenshots_all(self):
        return self.shots

    def get_description(self):
        return self.desc

    def get_project_license(self):
        return self.lic


def _ac(monkeypatch, name):
    monkeypatch.setenv("KITE_NO_GTK", "1")
    return load(AC, name)


def test_app_centre_catalogue_keeps_apps_only(monkeypatch):
    ac = _ac(monkeypatch, "ac_cat_rows")
    comps = [
        _Comp("org.a.Video", "video-editor", name="Video Editor", summary="Cut films", cats=["Video"]),
        _Comp("org.a.Font", "fonts-cool", kind="font"),                   # not an app
        _Comp("org.a.Addon", "video-editor-plugin", kind="addon"),
        _Comp("calamares.desktop", "calamares"),                          # part of the desktop
        _Comp("org.a.Video2", "video-editor"),                            # same package twice
        _Comp("org.b.Gone", "gone-app"),                                  # apt cannot install it
        _Comp("org.b.Have", "have-app"),
    ]
    rows = ac.catalogue_rows(comps, installed={"have-app"}, candidates={"video-editor": "1", "have-app": None})
    assert [r["pkg"] for r in rows] == ["video-editor", "have-app"]
    assert rows[0]["title"] == "Video Editor" and rows[0]["summary"] == "Cut films"
    assert rows[0]["id"] == "org.a.Video" and rows[0]["categories"] == ["Video"] and not rows[0]["installed"]
    assert rows[1]["installed"]
    assert len(ac.catalogue_rows(comps, limit=1)) == 1


def test_app_centre_catalogue_icons(monkeypatch, tmp_path):
    ac = _ac(monkeypatch, "ac_cat_icons")
    small, big = tmp_path / "s.png", tmp_path / "b.png"
    small.write_text("x")
    big.write_text("x")
    icons = [_Icon("cached", filename=str(small), width=48), _Icon("cached", filename=str(big), width=64),
             _Icon("cached", filename=str(tmp_path / "missing.png"), width=128), _Icon("stock", name="vlc"),
             _Icon("remote", name="x.png", width=128)]
    c = _Comp("a", "a", icons=icons)
    assert ac.component_icon(c, 48) == str(small)
    assert ac.component_icon(c, 56) == str(big)
    assert ac.component_icon(c, 200) == str(big)             # nothing bigger: the biggest there is
    assert ac.component_icon(_Comp("a", "a", icons=[_Icon("stock", name="vlc")])) == "vlc"
    assert ac.component_icon(_Comp("a", "a")) is None


def test_app_centre_catalogue_page_helpers(monkeypatch):
    ac = _ac(monkeypatch, "ac_cat_page")
    assert ac.plain_text("<p>Edits   videos &amp; more.</p><ul><li>Cuts</li><li>Joins</li></ul><p>Free.</p>") == \
        "Edits videos & more.\n\n• Cuts\n• Joins\n\nFree."
    assert ac.plain_text(None) == ""
    shots = [_Shot([_Image("source", "https://x/big.png", 1920), _Image("thumbnail", "https://x/a.png", 752),
                    _Image("thumbnail", "https://x/b.png", 624)]),
             _Shot([_Image("source", "https://x/only.png", 800)]), _Shot([]),
             _Shot([_Image("thumbnail", "https://x/c.png", 624)]), _Shot([_Image("thumbnail", "https://x/d.png", 624)])]
    assert ac.pick_screenshot_urls(_Comp("a", "a", shots=shots)) == \
        ["https://x/b.png", "https://x/only.png", "https://x/c.png"]
    show = "Package: foo\nVersion: 1.0-1\nInstalled-Size: 2048\nSize: 500000\nDescription: Foo\n long\n"
    assert ac.parse_apt_show(show) == {"version": "1.0-1", "installed": 2048 * 1024, "download": 500000}


def test_app_centre_falls_back_to_apt_without_the_catalogue(monkeypatch):
    monkeypatch.setenv("KITE_NO_APPSTREAM", "1")
    ac = _ac(monkeypatch, "ac_cat_fallback")
    assert ac.appstream_pool() is None
    assert ac.catalogue_search("video") is None and ac.catalogue_by_ids(["org.gimp.GIMP"]) == {}
    assert ac.component_details("org.gimp.GIMP") is None
    out = "vlc - multimedia player\nlibvlc-dev - development files\n"
    monkeypatch.setattr(ac, "installed_packages", lambda: {"vlc"})
    monkeypatch.setattr(ac, "run", lambda argv, **k: (0, out, ""))
    apps, tech = ac.collect_search("vlc")
    assert [r["name"] for r in apps] == ["vlc"] and apps[0]["installed"] and [r["name"] for r in tech] == ["libvlc-dev"]


def test_app_centre_search_asks_apt_what_can_be_installed(monkeypatch):
    ac = _ac(monkeypatch, "ac_cat_search")
    comps = [_Comp("org.a.One", "one"), _Comp("org.a.Two", "two"), _Comp("org.a.Three", "three")]
    monkeypatch.setattr(ac, "catalogue_search", lambda term: comps)
    monkeypatch.setattr(ac, "installed_packages", lambda: {"three"})
    monkeypatch.setattr(ac, "flatpak_installed_ids", lambda: set())
    seen = []

    def fake_run(argv, **k):
        seen.append(argv)
        return 0, "one:\n  Candidate: 1\ntwo:\n  Candidate: (none)\nthree:\n  Candidate: (none)\n", ""
    monkeypatch.setattr(ac, "run", fake_run)
    apps, tech = ac.collect_search("x")
    assert [r["pkg"] for r in apps] == ["one", "three"] and tech == []
    assert seen == [["apt-cache", "policy", "one", "two"]]      # one call, not one per app (installed ones need none)


def test_app_centre_home_prefers_the_catalogue(monkeypatch):
    ac = _ac(monkeypatch, "ac_cat_home")
    entry = ac.FEATURED[0]
    cat = {entry[0]: {"title": "Long Official Name", "summary": "From Debian", "icon": "/x/gimp.png"}}
    row = ac.shop_row(entry, cat, {"gimp"})
    assert row["title"] == entry[2] and row["summary"] == "From Debian" and row["icon"] == "/x/gimp.png"
    assert row["pkg"] == "gimp" and row["installed"]
    row = ac.shop_row(entry, {}, set())
    assert row["summary"] == entry[3] and row["icon"] == entry[4] and not row["installed"]


def test_app_centre_groups_apps_by_category(monkeypatch):
    ac = _ac(monkeypatch, "ac_cat_groups")
    rows = [{"title": "Zed", "pkg": "zed", "categories": ["Office", "Utility", "GTK"]},
            {"title": "alpha", "pkg": "alpha", "categories": ["Office"]},
            {"title": "Cut", "pkg": "cut", "categories": ["AudioVideo", "Graphics"]},
            {"title": "Odd", "pkg": "odd", "categories": ["Core"]}, {"title": "None", "pkg": "n"}]
    g = ac.group_by_category(rows)
    assert [r["pkg"] for r in g["Office"]] == ["alpha", "zed"]          # A to Z, whatever the case
    assert [r["pkg"] for r in g["AudioVideo"]] == ["cut"] and [r["pkg"] for r in g["Graphics"]] == ["cut"]
    assert [r["pkg"] for r in g["Utility"]] == ["zed"] and g["Game"] == []
    assert not any("odd" == r["pkg"] for rows_ in g.values() for r in rows_)
    pool = [{"title": "Blender", "summary": "3D modelling", "pkg": "blender"},
            {"title": "Inkscape", "summary": "Vector drawing", "pkg": "inkscape"}]
    assert [r["pkg"] for r in ac.filter_rows(pool, "3d MODEL")] == ["blender"]       # every word, any case
    assert [r["pkg"] for r in ac.filter_rows(pool, "ink")] == ["inkscape"] and ac.filter_rows(pool, "  ") == pool
    assert ac.filter_rows(pool, "blender vector") == []
    ids = [c[0] for c in ac.CATEGORY_GROUPS]
    assert len(ids) == len(set(ids)) and all(len(c) == 4 and all(c) for c in ac.CATEGORY_GROUPS)
    monkeypatch.setenv("KITE_NO_APPSTREAM", "1")
    assert ac.collect_categories() is None                      # no catalogue: the page says so


def test_app_centre_depends_on_appstream():
    control = read(os.path.join(REPO, "packages", "kite-storage", "DEBIAN", "control"))
    assert "appstream," in control and "gir1.2-appstream-1.0" in control
    assert "apt-config-icons" in control            # without it apt fetches the catalogue but no icons


def test_app_centre_screenshots_only_fetched_when_a_page_opens():
    text = read(AC)
    assert text.count("fetch_url(") == 2         # its definition and _try_fetch, which only open_page threads call
    start = text.index("    def open_page")
    assert "_try_fetch" in text[start:text.index("    def open_package", start)]
    for fn in ("def collect_home", "def collect_search", "def show_home", "def show_results"):
        body = text[text.index(fn):][:2500]
        assert "fetch_url" not in body.split("\n\n\n")[0]


def test_app_centre_installed_rows_have_one_action():
    """Installed: Open plus a "…" menu (move, uninstall, details), no row of buttons."""
    text = read(AC)
    start = text.index("    def show_installed")
    body = text[start:text.index("    def more_button", start)]
    assert body.count('button("') == 1 and 'button("Open"' in body
    menu = text[text.index("    def more_button"):text.index("    def app_details")]
    for item in ("Move to the external disk", "Bring back to this computer", "Uninstall", "Details"):
        assert item in menu


def test_app_centre_help_and_bad_arguments():
    env = dict(os.environ, KITE_NO_GTK="1")
    r = subprocess.run([sys.executable, AC, "--help"], env=env, stdout=subprocess.PIPE, universal_newlines=True)
    assert r.returncode == 0 and "--install-file" in r.stdout
    assert subprocess.run([sys.executable, AC, "--nonsense"], env=env, stderr=subprocess.DEVNULL).returncode == 2


def test_app_centre_has_no_x11_window_lookups():
    text = read(AC)
    for word in ("GdkX11", "Wnck", "xprop", "wmctrl", "XOpenDisplay"):
        assert word not in text


def test_app_centre_launchers():
    main = read(os.path.join(APPS, "kite-apps.desktop")).splitlines()
    assert "Icon=kite-apps" in main and "StartupWMClass=kite-apps" in main and "Exec=kite-app-centre" in main
    deb = read(os.path.join(APPS, "kite-install-package.desktop")).splitlines()
    assert "Exec=kite-app-centre --install-file %f" in deb and "NoDisplay=true" in deb
    assert not any(line.startswith("StartupWMClass=") for line in deb)
