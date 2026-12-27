"""KiteOS Start (work package B): the arrangement in start.json, folders,
drag and drop, recent apps, search, placement. No screen."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import start, startdata as data  # noqa: E402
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
    cfg = {"order": [fkey(data.SETTINGS_FOLDER)],
           "folders": {data.SETTINGS_FOLDER: ids("nm-connection-editor", "pavucontrol2", "printers")},
           "known": ids("nm-connection-editor", "pavucontrol2", "printers"),
           "recent": ids("nm-connection-editor")}
    out = start.sync_config(cfg, apps + [editor])
    assert "nm-connection-editor.desktop" not in out["folders"][data.SETTINGS_FOLDER]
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
        assert data.search([settings], query, {settings["id"]}) == ([], [settings["id"]]), query


def test_utility_apps_stay_loose():
    """A2-11: Calculator, editors, archive managers are ordinary apps."""
    for cats in (["Utility", "Calculator"], ["Utility", "TextEditor"], ["Utility", "Archiving"],
                 ["Utility"]):
        assert start.classify(app("x", cats=cats)) == "app"
    assert start.classify(app("x", cats=["System", "Monitor"])) == "system"
    assert start.classify(app("x", cats=["Utility", "System"])) == "system"


def older():
    """An arrangement as KiteOS made it at the first run until 2026.12.19."""
    folders = {"More settings": ids("kite-bluetooth", "kite-power-settings"), "System": ids("thunar", "pavucontrol")}
    loose = [i for i in start.sync_config(None, APPS)["order"] if not any(i in v for v in folders.values())]
    return {"order": loose + [fkey(n) for n in folders], "folders": folders, "known": start.sync_config(None, APPS)["known"], "recent": [],
            "pinned": ids("brave-browser"), "pins_made": True}


def test_old_settings_folder_renamed():
    """A2-12: the folder beside the Settings app is not also "Settings"."""
    cfg = older()
    old = dict(cfg, order=[fkey("Settings") if k == fkey("More settings") else k for k in cfg["order"]],
               folders={("Settings" if n == "More settings" else n): v for n, v in cfg["folders"].items()})
    new = start.sync_config(old, APPS)
    assert "Settings" not in new["folders"] and fkey("Settings") not in new["order"]
    assert new["folders"]["More settings"] == cfg["folders"]["More settings"]
    assert new["order"] == cfg["order"]


# -------------------------------------------------------------- first run --
def test_a_fresh_installation_has_no_pins_and_no_folders():
    """Owner, 2026-12-26: "by default after fresh install no pinned apps and no app in folder"."""
    cfg = start.sync_config(None, APPS)
    assert cfg["pinned"] == [] and cfg["folders"] == {} and cfg["recent"] == [] and cfg["pins_made"]
    assert "kite-start.desktop" not in cfg["order"] + cfg["known"]
    assert set(cfg["order"]) == {a["id"] for a in start.visible(APPS)} and len(set(cfg["order"])) == len(cfg["order"])
    again = start.sync_config(cfg, APPS + [app("foot", "Foot", ["System"])])
    assert again["folders"] == {} and again["pinned"] == [] and "foot.desktop" in again["order"]
    # the live stick alone has the installer: it stands on top
    assert start.sync_config(None, APPS + [app("kite-install", "Install KiteOS", ["System"])])["pinned"] == ids("kite-install")


def test_what_somebody_has_arranged_stays():
    new = start.sync_config(older(), APPS)
    assert new["folders"] == older()["folders"] and new["pinned"] == ids("brave-browser")


# --------------------------------------------------------------- updates --
def test_new_apps_placed_never_resorted():
    cfg = older()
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
    cfg = older()
    fewer = [a for a in APPS if a["id"] not in ids("thunar", "brave-browser")]
    new = start.sync_config(cfg, fewer)
    assert "brave-browser.desktop" not in new["order"]
    assert "System" not in new["folders"]                                 # one app left: dissolved
    assert "pavucontrol.desktop" in new["order"]
    assert new["order"].index("pavucontrol.desktop") == cfg["order"].index(fkey("System")) - 1


def test_known_app_moved_out_stays_out():
    cfg = older()
    cfg = start.remove_from_folder(cfg, "More settings", "kite-bluetooth.desktop")
    again = start.sync_config(cfg, APPS)
    assert "kite-bluetooth.desktop" in again["order"]


def test_tidy():
    cfg = {"order": ["a", fkey("F"), fkey("G")], "folders": {"F": ["b"], "G": []}}
    assert start.tidy(cfg)["order"] == ["a", "b"] and start.tidy(cfg)["folders"] == {}
    dup = {"order": ["b", fkey("F")], "folders": {"F": ["b"]}}
    assert start.tidy(dup)["order"] == ["b"]                              # never a second copy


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
    renamed = data.rename_folder(cfg, "Folder", "  Work ")
    assert renamed["order"] == ["x", fkey("Work")] and "Work" in renamed["folders"]
    assert data.rename_folder(cfg, "Folder", "Games") is cfg                # taken
    assert data.rename_folder(cfg, "Folder", "   ") is cfg                  # empty
    unfolded = start.unfold(renamed, "Work")
    assert unfolded["order"] == ["x", "a", "b"] and "Work" not in unfolded["folders"]


def test_remove_from_folder_goes_after_it():
    cfg = {"order": ["x", fkey("F"), "y"], "folders": {"F": ["a", "b", "c"]}}
    out = start.remove_from_folder(cfg, "F", "b")
    assert out["order"] == ["x", fkey("F"), "b", "y"] and out["folders"]["F"] == ["a", "c"]


def test_place_in_folder():
    cfg = {"order": ["a", fkey("F"), "b"], "folders": {"F": ["c", "d", "e"], "G": ["g", "h", "i"]}}
    # from All Apps into a folder, at a place
    out = data.place_in_folder(cfg, "a", "F", ["c", "a", "d", "e"])
    assert out["folders"]["F"] == ["c", "a", "d", "e"] and "a" not in out["order"]
    # within the folder, and out of another one
    assert data.place_in_folder(cfg, "e", "F", ["e", "c", "d"])["folders"]["F"] == ["e", "c", "d"]
    out = data.place_in_folder(cfg, "g", "F", ["c", "d", "e", "g"])
    assert out["folders"] == {"F": ["c", "d", "e", "g"], "G": ["h", "i"]}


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
def test_an_open_folder_is_as_square_as_its_apps_let_it():
    """(columns, rows, pages); owner, 2026-12-26: "make the popup grid more square, based on the app in folder"."""
    expect = {0: (2, 1, 1), 1: (2, 1, 1), 2: (2, 1, 1), 3: (2, 2, 1), 4: (2, 2, 1), 5: (3, 2, 1), 6: (3, 2, 1), 7: (3, 3, 1), 9: (3, 3, 1),
              10: (4, 3, 1), 12: (4, 3, 1), 13: (4, 4, 1), 16: (4, 4, 1), 17: (4, 4, 2), 33: (4, 4, 3)}
    assert {count: data.folder_shape(count) for count in expect} == expect
    # a low screen with room for two rows: wider first, then pages
    assert [data.folder_shape(n, 2) for n in (4, 6, 8, 9, 16)] == [(2, 2, 1), (3, 2, 1), (4, 2, 1), (4, 2, 2), (4, 2, 2)]
    assert data.folder_shape(3, 1) == (4, 1, 1) and data.folder_shape(9, 0)[1] == 1
    for count in range(1, 60):
        for room in range(1, 6):
            columns, rows, pages = data.folder_shape(count, room)
            assert columns <= 4 and rows <= min(4, room) and columns * rows * pages >= count > columns * rows * (pages - 1)


def test_wheel_flip_one_page_a_gesture():
    # a mouse wheel notch (1.0) turns at once
    assert data.wheel_flip(0.0, 1.0, False) == (0.0, 1, True)
    assert data.wheel_flip(0.0, -1.0, False) == (0.0, -1, True)
    # a touchpad's small steps add up, then turn once; the rest is ignored
    total, flip, locked = 0.0, 0, False
    turns = []
    for delta in (0.4, 0.5, 0.4, 0.6, 2.0, 3.0):
        total, flip, locked = data.wheel_flip(total, delta, locked, 1.5)
        turns.append(flip)
    assert turns == [0, 0, 0, 1, 0, 0] and locked
    # back and forth that never reaches a step turns nothing
    assert data.wheel_flip(0.7, -0.7, False, 1.5) == (0.0, 0, False)


# ------------------------------------------------------------ recent, search --
def test_recent():
    cfg = {"order": [], "folders": {}, "recent": []}
    for i in range(12):
        cfg = start.record_use(cfg, "app%d" % i)
    cfg = start.record_use(cfg, "app5")
    assert cfg["recent"][0] == "app5" and len(cfg["recent"]) == min(12, data.RECENT_KEEP)
    assert cfg["recent"].count("app5") == 1
    assert "app0" not in cfg["recent"]                          # the oldest fell off


def test_search_ranking():
    shown = start.visible(APPS)
    settings = {a["id"] for a in shown if start.classify(a) == "settings"}
    best, sett = data.search(shown, "ter", settings)
    assert best[0] == "kite-terminal.desktop"
    best, sett = data.search(shown, "ed", settings)
    assert best == ["zed.desktop"]                              # a word of the name starts with it
    best, sett = data.search(shown, "pair", settings)
    assert best == [] and sett == ["kite-bluetooth.desktop"]    # keywords, and it is a setting
    assert data.search(shown, "   ", settings) == ([], [])
    assert data.search(shown, "start", settings) == ([], [])   # hidden apps are not found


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
    best, _ = data.search(apps, "brave", set())
    assert best == ids("b1", "b8", "b18", "b108", "b188")


def test_a_page_of_settings_goes_before_an_app_that_only_has_the_word_among_its_keywords():
    from kiteshell import startdata

    def page(title, row=None):
        return {"page": title.lower(), "row": row, "title": title}
    drivers = {"name": "Drivers", "generic": "", "keywords": ["bluetooth", "wifi"]}
    before = startdata.page_before
    assert before([page("Bluetooth"), page("Bluetooth", "power")], drivers, "bluetooth")["row"] is None
    assert before([page("Network"), page("Drivers"), page("Restart Wi-Fi", "wifi")], drivers, "wifi")["title"] == "Network"
    assert before([page("Network")], drivers, "internet") is None                       # no title has it: the app stays
    assert before([page("Sound")], {"name": "Sound Recorder"}, "sound")["title"] == "Sound"
    assert before([page("Drivers")], drivers, "drivers") is None
    assert before([page("Default browser", "web")], {"name": "Brave", "generic": "Web Browser"}, "browser") is None
    assert before([page("Check for updates", "check")], drivers, "update") is None
    assert before([], drivers, "wifi") is None


def test_an_arrangement_that_cannot_be_read_is_no_first_run(tmp_path):
    """A disk or rights error is not a missing file: Start must not write its
    first arrangement over it."""
    import pytest
    from kiteshell import startdata
    assert startdata.load_config(str(tmp_path / "none.json")) is None
    (tmp_path / "folder.json").mkdir()
    with pytest.raises(OSError):
        startdata.load_config(str(tmp_path / "folder.json"))
    assert (tmp_path / "folder.json").is_dir()


def test_settings_is_the_best_match_when_only_its_name_begins_so():
    from kiteshell import startdata
    names = {"brave": "Brave Web Browser", "settings": "Settings", "sheets": "Sheets"}
    best = startdata.best_of
    assert best(["brave"], ["settings"], names, "se") == ["settings"]
    assert best(["sheets"], ["settings"], names, "s") == ["sheets"]         # both begin: the app
    assert best(["brave"], ["settings"], names, "web") == ["brave"]
    assert best([], ["settings"], names, "tt") == ["settings"] and best(["brave"], [], names, "se") == ["brave"]
    assert best([], [], names, "x") == []


def test_a_folder_gets_a_name_of_its_own():
    """A name another folder has was silently not taken."""
    cfg = {"order": [fkey("Work"), fkey("Work 2"), fkey("Play")], "folders": {"Work": ids("a", "b"), "Work 2": ids("c", "d"), "Play": ids("e", "f")}}
    assert data.free_name(cfg, "Tools") == "Tools" and data.free_name(cfg, "Work") == "Work 3"
    new = data.rename_folder(cfg, "Play", data.free_name(cfg, "Work"))
    assert new["folders"]["Work 3"] == ids("e", "f") and new["folders"]["Work"] == ids("a", "b")


def test_a_row_called_just_that_comes_before_an_app_with_the_word_among_its_keywords():
    from kiteshell import startdata
    app = {"name": "Settings", "generic": "Settings"}
    proxy = {"page": "network", "row": "proxy", "title": "Proxy"}
    more = {"page": "network", "row": "x", "title": "Proxy for something"}
    assert startdata.page_before([more, proxy], app, "proxy") is proxy
    assert startdata.page_before([proxy], app, "prox") is None
    assert startdata.page_before([proxy], {"name": "Proxy Manager", "generic": ""}, "proxy") is None
