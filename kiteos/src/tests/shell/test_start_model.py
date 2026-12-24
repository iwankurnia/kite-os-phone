"""KiteOS Start (work package B): the arrangement in start.json, folders,
drag and drop, recent apps, search, placement. No screen."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import start  # noqa: E402
from kiteshell.start import fkey  # noqa: E402


def app(id_, name=None, cats=(), exe=None, keywords=(), generic=""):
    return {"id": id_ + ".desktop", "name": name or id_, "categories": list(cats),
            "exec": exe or id_, "keywords": list(keywords), "generic": generic}


APPS = [
    app("brave-browser", "Brave", ["Network", "WebBrowser"]),
    app("kite-files", "Files", ["System", "FileManager"]),
    app("kite-terminal", "Terminal", ["System", "TerminalEmulator"]),
    app("thunar", "Thunar", ["System", "FileManager"]),
    app("kite-settings", "Settings", ["Settings"]),
    app("kite-power-settings", "Power", ["Settings", "HardwareSettings"]),
    app("pavucontrol", "Volume Control", ["AudioVideo", "Mixer"]),
    app("gimp", "GIMP", ["Graphics"]),
    app("zed", "Zed editor", ["Development"]),
    app("kite-start", "Start", ["System"]),               # hidden
    app("kite-bluetooth", "Bluetooth", ["System"], keywords=["pair"]),
]


def ids(*names):
    return [n + ".desktop" for n in names]


# ---------------------------------------------------------------- classify --
def test_classify():
    kinds = {a["id"]: start.classify(a) for a in APPS}
    assert kinds["kite-start.desktop"] == "hidden"
    assert kinds["kite-settings.desktop"] == "settings"
    assert kinds["kite-bluetooth.desktop"] == "settings"
    assert kinds["kite-terminal.desktop"] == "system"
    assert kinds["pavucontrol.desktop"] == "system"
    assert kinds["gimp.desktop"] == "app" and kinds["brave-browser.desktop"] == "app"
    assert start.classify(app("kite-shell", cats=["System"])) == "hidden"


def test_connection_editor_lives_in_settings():
    """nm-connection-editor opens from Settings > Network > Advanced: Start
    hides it, and a saved More settings folder lets it go (2026-12-21)."""
    editor = app("nm-connection-editor", "Advanced Network Configuration",
                 ["GTK", "Settings", "X-GNOME-NetworkSettings"])
    assert start.classify(editor) == "hidden"
    apps = APPS + [app("pavucontrol2", "Sound", ["Settings"]), app("printers", "Print Settings", ["Settings"])]
    cfg = {"order": [fkey(start.SETTINGS_FOLDER)],
           "folders": {start.SETTINGS_FOLDER: ids("nm-connection-editor", "pavucontrol2", "printers")},
           "known": ids("nm-connection-editor", "pavucontrol2", "printers"),
           "recent": ids("nm-connection-editor")}
    out = start.sync_config(cfg, apps + [editor])
    assert "nm-connection-editor.desktop" not in out["folders"][start.SETTINGS_FOLDER]
    assert "nm-connection-editor.desktop" not in out["recent"] + out["order"]


def test_old_editor_words_find_settings():
    """Typed in Start, the old entry's name still leads somewhere: Settings,
    whose Network page now opens the editor (kite-settings.desktop Keywords)."""
    path = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "share", "applications",
                        "kite-settings.desktop")
    with open(path) as f:
        line = next(x for x in f if x.startswith("Keywords="))
    words = [w for w in line.strip()[len("Keywords="):].split(";") if w]
    settings = app("kite-settings", "Settings", ["Settings"], keywords=words)
    for query in ("advanced network", "Advanced Network Configuration", "connection editor", "vpn"):
        assert start.search([settings], query, {settings["id"]}) == ([], [settings["id"]]), query


def test_utility_apps_stay_loose():
    """A2-11: Calculator, editors, archive managers are ordinary apps."""
    for cats in (["Utility", "Calculator"], ["Utility", "TextEditor"], ["Utility", "Archiving"],
                 ["Utility"]):
        assert start.classify(app("x", cats=cats)) == "app"
    assert start.classify(app("x", cats=["System", "Monitor"])) == "system"
    assert start.classify(app("x", cats=["Utility", "System"])) == "system"


def test_old_settings_folder_renamed():
    """A2-12: the folder beside the Settings app is not also "Settings"."""
    cfg = start.sync_config(None, APPS)
    old = dict(cfg, order=[fkey("Settings") if k == fkey("More settings") else k for k in cfg["order"]],
               folders={("Settings" if n == "More settings" else n): v for n, v in cfg["folders"].items()})
    new = start.sync_config(old, APPS)
    assert "Settings" not in new["folders"] and fkey("Settings") not in new["order"]
    assert new["folders"]["More settings"] == cfg["folders"]["More settings"]
    assert new["order"] == cfg["order"]


def test_default_favourites_take_ours_first():
    installed = set(ids("kite-files", "thunar", "kite-terminal", "brave-browser", "kite-settings"))
    assert start.default_favourites(installed) == ids("brave-browser", "kite-files", "kite-terminal",
                                                      "kite-settings")
    assert start.default_favourites(set(ids("thunar"))) == ids("thunar")


# -------------------------------------------------------------- first run --
def test_first_run_layout():
    cfg = start.sync_config(None, APPS)
    order = cfg["order"]
    assert order[:4] == ids("brave-browser", "kite-files", "kite-terminal", "kite-settings")
    assert order[-2:] == [fkey("More settings"), fkey("System")]
    assert "kite-start.desktop" not in order
    assert cfg["folders"]["More settings"] == ids("kite-bluetooth", "kite-power-settings")
    assert cfg["folders"]["System"] == ids("thunar", "pavucontrol")      # by name: Thunar, Volume Control
    # favourites are only loose, never also in a folder
    assert "kite-files.desktop" not in cfg["folders"]["System"]
    assert cfg["recent"] == [] and "kite-start.desktop" not in cfg["known"]


def test_first_run_given_favourites():
    cfg = start.sync_config(None, APPS, favourites=ids("gimp", "not-installed", "gimp"))
    assert cfg["order"][0] == "gimp.desktop" and cfg["order"].count("gimp.desktop") == 1


# --------------------------------------------------------------- updates --
def test_new_apps_placed_never_resorted():
    cfg = start.sync_config(None, APPS)
    mine = dict(cfg, order=list(reversed(cfg["order"])))
    more = APPS + [app("foot", "Foot", ["System", "TerminalEmulator"]),
                   app("inkscape", "Inkscape", ["Graphics"]),
                   app("kite-display", "Display", ["Settings"])]
    new = start.sync_config(mine, more)
    assert new["order"][:len(mine["order"])] == mine["order"]            # your order kept
    assert new["order"][-1] == "inkscape.desktop"                        # loose apps at the end
    assert new["folders"]["System"][-1] == "foot.desktop"
    assert new["folders"]["More settings"][-1] == "kite-display.desktop"


def test_removed_apps_go_and_folders_dissolve():
    cfg = start.sync_config(None, APPS)
    fewer = [a for a in APPS if a["id"] not in ids("thunar", "brave-browser")]
    new = start.sync_config(cfg, fewer)
    assert "brave-browser.desktop" not in new["order"]
    assert "System" not in new["folders"]                                 # one app left: dissolved
    assert "pavucontrol.desktop" in new["order"]
    assert new["order"].index("pavucontrol.desktop") == cfg["order"].index(fkey("System")) - 1


def test_known_app_moved_out_stays_out():
    cfg = start.sync_config(None, APPS)
    cfg = start.remove_from_folder(cfg, "More settings", "kite-bluetooth.desktop")
    again = start.sync_config(cfg, APPS)
    assert "kite-bluetooth.desktop" in again["order"]


def test_tidy():
    cfg = {"order": ["a", fkey("F"), fkey("G")], "folders": {"F": ["b"], "G": []}}
    assert start.tidy(cfg)["order"] == ["a", "b"] and start.tidy(cfg)["folders"] == {}
    dup = {"order": ["b", fkey("F")], "folders": {"F": ["b"]}}
    assert start.tidy(dup)["order"] == ["b"]                              # never a second copy


def test_grid():
    cfg = {"order": ["a", fkey("F"), "gone", fkey("Missing")], "folders": {"F": ["b", "c"]}}
    assert start.grid([{"id": "a"}, {"id": "b"}], cfg) == [("app", "a"), ("folder", "F")]


# ---------------------------------------------------------------- folders --
def test_make_and_fill_folder():
    cfg = {"order": ["a", "b", "c"], "folders": {}}
    cfg = start.make_folder(cfg, "c", "a")
    assert cfg["order"] == [fkey("Folder"), "b"] and cfg["folders"]["Folder"] == ["a", "c"]
    cfg = dict(cfg, order=cfg["order"] + ["d", "e"])
    cfg = start.make_folder(cfg, "e", "d")
    assert "Folder 2" in cfg["folders"]
    cfg = start.add_to_folder(cfg, "Folder", "b")
    assert cfg["folders"]["Folder"] == ["a", "c", "b"] and "b" not in cfg["order"]


def test_rename_and_unfold():
    cfg = {"order": ["x", fkey("Folder")], "folders": {"Folder": ["a", "b"], "Games": ["c", "d"]}}
    renamed = start.rename_folder(cfg, "Folder", "  Work ")
    assert renamed["order"] == ["x", fkey("Work")] and "Work" in renamed["folders"]
    assert start.rename_folder(cfg, "Folder", "Games") is cfg                # taken
    assert start.rename_folder(cfg, "Folder", "   ") is cfg                  # empty
    unfolded = start.unfold(renamed, "Work")
    assert unfolded["order"] == ["x", "a", "b"] and "Work" not in unfolded["folders"]


def test_remove_from_folder_goes_after_it():
    cfg = {"order": ["x", fkey("F"), "y"], "folders": {"F": ["a", "b", "c"]}}
    out = start.remove_from_folder(cfg, "F", "b")
    assert out["order"] == ["x", fkey("F"), "b", "y"] and out["folders"]["F"] == ["a", "c"]


def test_commit_drop():
    cfg = {"order": ["a", fkey("F"), "b"], "folders": {"F": ["c", "d", "e"]}}
    # within All apps: the live order wins
    out = start.commit_drop(cfg, "b", None, None, ["b", "a", fkey("F")])
    assert out["order"] == ["b", "a", fkey("F")]
    # out of the folder into All apps
    out = start.commit_drop(cfg, "d", "F", None, ["a", "d", fkey("F"), "b"])
    assert out["order"] == ["a", "d", fkey("F"), "b"] and out["folders"]["F"] == ["c", "e"]
    # from All apps into a folder, at a place
    out = start.commit_drop(cfg, "a", None, "F", ["c", "a", "d", "e"])
    assert out["folders"]["F"] == ["c", "a", "d", "e"] and "a" not in out["order"]


def test_move_item_and_drop_zone():
    assert start.move_item(["a", "b", "c"], "a", "c", True) == ["b", "c", "a"]
    assert start.move_item(["a", "b", "c"], "c", "a", False) == ["c", "a", "b"]
    assert start.move_item(["a", "b"], "z", "missing", False) == ["a", "b", "z"]
    assert start.drop_zone(5, 100, True) == "before"
    assert start.drop_zone(50, 100, True) == "into"
    assert start.drop_zone(95, 100, True) == "after"
    assert start.drop_zone(40, 100, False) == "before"
    assert start.drop_zone(60, 100, False) == "after"


# ------------------------------------------------------------- open folder --
def test_folder_size_follows_its_apps():
    """An open folder fits its apps: one row of up to 4, then rows of 4, up
    to 3 rows; past 12 it stays 3 x 4 and turns pages (owner, 2026-12-03)."""
    assert (start.FOLDER_COLUMNS, start.FOLDER_ROWS) == (4, 3)
    expect = {0: (1, 1, False), 1: (1, 1, False), 2: (2, 1, False), 3: (3, 1, False),
              4: (4, 1, False), 5: (4, 2, False), 8: (4, 2, False), 9: (4, 3, False),
              12: (4, 3, False), 13: (4, 3, True), 25: (4, 3, True), 200: (4, 3, True)}
    for count, size in expect.items():
        assert start.folder_grid(count) == size, count
    # the two limits are the only numbers: 4 rows of 3 would be one change
    assert start.folder_grid(4, columns=3, rows=4) == (3, 2, False)
    assert start.folder_grid(12, columns=3, rows=4) == (3, 4, False)
    assert start.folder_grid(13, columns=3, rows=4) == (3, 4, True)


def test_folder_pages():
    # (pages, blank rows at the end so the last page starts on a whole page)
    assert start.folder_pages(13) == (2, 2)              # rows 4: page 2 is 1 row + 2 blank
    assert start.folder_pages(24) == (2, 0)
    assert start.folder_pages(25) == (3, 2)
    assert start.folder_pages(36) == (3, 0)
    assert start.folder_pages(1) == (1, 2)
    # a drawer too short for 3 rows (large text, a small screen): pages of 2 rows, or 1
    assert start.folder_pages(25, rows_per_page=2) == (4, 1)
    assert start.folder_pages(25, rows_per_page=1) == (7, 0)
    assert start.folder_pages(25, columns=0, rows_per_page=0) == (25, 0)   # never divides by 0


def test_page_of():
    assert [start.page_of(i) for i in (0, 11, 12, 23, 24)] == [0, 0, 1, 1, 2]
    assert start.page_of(-1) == 0
    assert start.page_of(8, rows_per_page=2) == 1                  # pages of 8


def test_wheel_flip_one_page_a_gesture():
    # a mouse wheel notch (1.0) turns at once
    assert start.wheel_flip(0.0, 1.0, False) == (0.0, 1, True)
    assert start.wheel_flip(0.0, -1.0, False) == (0.0, -1, True)
    # a touchpad's small steps add up, then turn once; the rest is ignored
    total, flip, locked = 0.0, 0, False
    turns = []
    for delta in (0.4, 0.5, 0.4, 0.6, 2.0, 3.0):
        total, flip, locked = start.wheel_flip(total, delta, locked, 1.5)
        turns.append(flip)
    assert turns == [0, 0, 0, 1, 0, 0] and locked
    # back and forth that never reaches a step turns nothing
    assert start.wheel_flip(0.7, -0.7, False, 1.5) == (0.0, 0, False)


# ------------------------------------------------------------ recent, search --
def test_recent():
    cfg = {"order": [], "folders": {}, "recent": []}
    for i in range(12):
        cfg = start.record_use(cfg, "app%d" % i)
    cfg = start.record_use(cfg, "app5")
    assert cfg["recent"][0] == "app5" and len(cfg["recent"]) == start.RECENT_KEEP
    assert cfg["recent"].count("app5") == 1
    assert "app0" not in cfg["recent"]                          # the oldest fell off
    assert start.recent_row(cfg, {"app5", "app11", "app0"}) == ["app5", "app11"]


def test_search_ranking():
    shown = start.visible(APPS)
    settings = {a["id"] for a in shown if start.classify(a) == "settings"}
    best, sett = start.search(shown, "ter", settings)
    assert best[0] == "kite-terminal.desktop"
    best, sett = start.search(shown, "ed", settings)
    assert best == ["zed.desktop"]                              # a word of the name starts with it
    best, sett = start.search(shown, "pair", settings)
    assert best == [] and sett == ["kite-bluetooth.desktop"]    # keywords, and it is a setting
    assert start.search(shown, "   ", settings) == ([], [])
    assert start.search(shown, "start", settings) == ([], [])   # hidden apps are not found


# ------------------------------------------------------------ config, place --
def test_config_round_trip(tmp_path):
    path = str(tmp_path / "kite" / "start.json")
    assert start.load_config(path) is None
    cfg = {"order": ["a"], "folders": {}, "known": ["a"], "recent": []}
    start.save_config(cfg, path)
    assert start.load_config(path) == cfg
    assert not [n for n in os.listdir(os.path.dirname(path)) if n.endswith(".tmp")]
    with open(path, "w") as f:
        json.dump({"order": "wrong"}, f)
    assert start.load_config(path) is None


def test_placement(tmp_path):
    assert start.drawer_height(768) == 600                     # 1366 x 768: the full drawer
    assert start.drawer_height(600) == 600 - start.BAR - 2 * start.GAP
    assert start.drawer_height(100) == 240
    assert start.drawer_x("center", 1366) == (1366 - start.WIDTH) // 2
    assert start.drawer_x("left", 1366) == start.GAP
    assert start.drawer_x("center", 400) == 0
    path = tmp_path / "desktop.json"
    assert start.taskbar_align(str(path)) == "center"
    path.write_text(json.dumps({"taskbar_align": "left"}))
    assert start.taskbar_align(str(path)) == "left"
    path.write_text("{bad")
    assert start.taskbar_align(str(path)) == "center"


def test_search_natural_order():
    """A2-22: numbers in names sort as numbers."""
    apps = [app("b%d" % n, "Brave %d" % n) for n in (108, 18, 8, 188, 1)]
    best, _ = start.search(apps, "brave", set())
    assert best == ids("b1", "b8", "b18", "b108", "b188")
