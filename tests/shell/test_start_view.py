"""KiteOS Start as in the owner's pictures of 2026-12-25 and as he changed them
the same evening (docs/audit/start.md): pins, the apps used last, All Apps by
the alphabet, a folder unfolded in place, the arrow keys, times and shares. No screen."""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import startdata as data  # noqa: E402
from kiteshell.startdata import fkey  # noqa: E402


def app(id_, name=None, cats=()):
    return {"id": id_ + ".desktop", "name": name or id_, "categories": list(cats), "exec": id_, "keywords": [], "generic": ""}


APPS = [app("a", "Alpha"), app("b", "Beta"), app("c", "Çeviri"), app("d", "7-Zip"), app("e", "Émile"), app("f", "日記")]
HAVE = {a["id"] for a in APPS}


def ids(*names):
    return [n + ".desktop" for n in names]


# ------------------------------------------------------------- start.json --
OLD = {"order": ids("a", "b") + [fkey("Work"), fkey("System")], "folders": {"Work": ids("c", "d"), "System": ids("e", "f")},
       "known": ids("a", "b", "c", "d", "e", "f"), "recent": ids("b")}


def test_an_old_file_opens_without_losing_anything():
    """The person's own folders are pinned the first time (KiteOS's are not),
    then the apps that led their arrangement, as far as the first row has room."""
    new = data.sync_config(OLD, APPS)
    assert new["pinned"] == [fkey("Work")] + ids("a", "b")
    assert {k: new[k] for k in OLD} == OLD
    many = dict(OLD, order=ids("f", "gone", "e", "b", "a") + [fkey("Work")], folders={"Work": ids("c", "d")})
    apps = APPS + [app("x")]
    assert data.sync_config(many, apps)["pinned"] == [fkey("Work")] + ids("f", "e", "b", "a")
    assert len(data.sync_config(dict(many, order=many["order"] + ids("x")), apps)["pinned"]) == data.COLUMNS
    # once chosen, pins are the person's: an empty row stays empty, also when the list is lost
    assert data.sync_config(dict(new, pinned=[]), APPS)["pinned"] == []
    assert data.with_pins({k: v for k, v in new.items() if k != "pinned"}, HAVE)["pinned"] == []


def test_an_older_kiteos_reads_the_new_file(tmp_path):
    """2.1.88's load_config asks for a list "order" and a dict "folders", and
    takes the rest or leaves it."""
    path = str(tmp_path / "start.json")
    cfg = data.foot_with(data.pin(data.sync_config(OLD, APPS), "a.desktop"), "downloads", True)
    data.save_config(dict(cfg, commands=["ls"]), path)
    with open(path) as f:
        raw = json.load(f)
    assert isinstance(raw["order"], list) and isinstance(raw["folders"], dict)
    assert {k: raw[k] for k in OLD} == OLD
    # and what a newer one adds stays when this one writes
    assert data.sync_config(dict(cfg, later=1), APPS)["later"] == 1


def test_pins_that_are_nonsense_are_left_out():
    assert data.clean(dict(OLD, pinned=["a.desktop", 3, "", "a.desktop"]))["pinned"] == ids("a")
    assert data.with_pins(data.clean(dict(OLD, pinned="x")))["pinned"] == [fkey("Work")]


def test_what_does_not_belong_in_the_file_is_left_out():
    wrong = {"order": [1, "a.desktop", ["b"], "c.desktop", "a.desktop"], "known": None, "recent": 5, "foot": {"usage": 1}, "commands": [["x"], "ls"], "later": 1,
             "folders": {"F": ["c.desktop", 3, "d.desktop", "folder:G"], "G": 7, " ": ids("e"), "H": ids("c", "e")}}
    out = data.clean(wrong)
    assert out == {"order": ids("a"), "folders": {"F": ids("c", "d"), "H": ids("e")}, "commands": ["ls"], "later": 1}
    good = data.sync_config(out, APPS)
    assert sorted(good["order"]) == sorted(ids("a", "b", "e", "f") + [fkey("F")]) and data.clean(good) == good


def test_a_file_nothing_can_be_made_of_is_set_aside(tmp_path):
    path = tmp_path / "start.json"
    for text in ("{bad", "", "\0\0", "[1]", '"x"', '{"order": 1}', "[" * 100000):
        path.write_text(text)
        assert data.load_config(str(path)) is None
        assert not path.exists() and (tmp_path / "start.json.bad").read_text() == text


def test_the_file_is_for_the_person_only_and_a_full_disk_leaves_nothing(tmp_path, monkeypatch):
    path = str(tmp_path / "start.json")
    with open(path, "w") as f:
        f.write("{}")
    os.chmod(path, 0o644)
    data.save_config(OLD, path)
    assert os.stat(path).st_mode & 0o777 == 0o600

    def full(*_a, **_k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(data.json, "dump", full)
    try:
        data.save_config(dict(OLD, order=[]), path)
        raise AssertionError("it said nothing")
    except OSError:
        pass
    assert os.listdir(str(tmp_path)) == ["start.json"] and data.load_config(path) == OLD


def test_a_pin_outlives_an_update_of_its_app():
    cfg = dict(data.sync_config(OLD, APPS), pinned=ids("b", "a"))
    away = data.sync_config(cfg, [a for a in APPS if a["id"] != "b.desktop"])
    assert data.shown_pins(away, HAVE - set(ids("b"))) == ids("a")
    assert data.shown_pins(data.sync_config(away, APPS), HAVE) == ids("b", "a")


# ------------------------------------------------------- Pinned and Recent --
def test_recent_is_the_last_four_without_a_card():
    cfg = dict(OLD, pinned=ids("a"), recent=ids("b", "a", "gone", "e", "c", "f", "d"))
    assert data.recent(cfg, HAVE) == ids("b", "e", "c", "f") and data.RECENT_SHOWN == 4
    assert data.recent(dict(cfg, pinned=[], recent=[]), HAVE) == []


def test_there_is_no_limit_for_pins():
    """Owner, 2026-12-25: "there is no limit for pinned apps"."""
    many = ["p%d.desktop" % n for n in range(120)]
    cfg = {"order": many, "folders": {}, "pinned": many[:-1]}
    assert data.shown_pins(data.pin(cfg, many[-1]), set(many)) == many
    apps = [app("p%d" % n) for n in range(120)]
    assert data.sync_config(dict(cfg, known=many, recent=[]), apps)["pinned"] == many[:-1]
    folders = {"F%d" % n: many[2 * n:2 * n + 2] for n in range(20)}
    old = {"order": [fkey(n) for n in folders], "folders": folders, "known": many, "recent": []}
    assert data.sync_config(old, apps)["pinned"] == [fkey(n) for n in folders]


def test_pin_where_it_was_dropped():
    cfg = {"order": [], "folders": {}, "pinned": ["a", "b", "away"]}
    assert data.pin(cfg, "s", ["a", "s", "b"])["pinned"] == ["a", "s", "b", "away"]
    assert data.pin(cfg, "a", ["b", "a"])["pinned"] == ["b", "a", "away"]
    assert data.pin(cfg, "n")["pinned"] == ["a", "b", "away", "n"] and data.pin(cfg, "a") is cfg
    assert data.unpin(cfg, "a")["pinned"] == ["b", "away"]


def test_pins_follow_their_folders():
    cfg = dict(data.sync_config(OLD, APPS), pinned=[fkey("Work")])
    assert data.rename_folder(cfg, "Work", "Tools")["pinned"] == [fkey("Tools")]
    assert data.unfold(cfg, "Work")["pinned"] == []
    left = data.sync_config(cfg, [a for a in APPS if a["id"] != "c.desktop"])       # one app left: it takes the pin
    assert "Work" not in left["folders"] and left["pinned"] == ids("d")
    made = data.make_folder(dict(cfg, pinned=ids("a", "b")), "a.desktop", "b.desktop")
    assert made["pinned"] == [fkey("Folder")] and made["folders"]["Folder"] == ids("b", "a")


def test_the_last_app_of_a_folder_takes_its_place():
    """An app dragged out of a folder of two to a place among the cards: the other stands where the folder stood."""
    cfg = {"order": [fkey("F")] + ids("a", "b"), "folders": {"F": ids("c", "d")}, "pinned": ids("a") + [fkey("F")] + ids("b")}
    live = ids("a") + [fkey("F")] + ids("c", "b")
    out = data.remove_from_folder(data.pin(cfg, "c.desktop", live), "F", "c.desktop")
    assert out["pinned"] == ids("a", "d", "c", "b") and out["folders"] == {}


def test_dropped_on_its_own_folder_an_app_keeps_its_place():
    cfg = {"order": [fkey("F")], "folders": {"F": ids("a", "b", "c")}, "pinned": [fkey("F")]}
    assert data.add_to_folder(cfg, "F", "a.desktop")["folders"] == cfg["folders"]


def test_a_new_folder_takes_its_apps_out_of_others():
    cfg = dict(OLD, folders={"Work": ids("c", "d", "b")}, pinned=ids("c"))
    out = data.make_folder(cfg, "a.desktop", "c.desktop")
    assert out["folders"] == {"Work": ids("d", "b"), "Folder": ids("c", "a")}


# -------------------------------------------------------- questions, held keys --
def test_the_second_press_counts_only_once_the_question_was_read():
    ask = data.Ask()
    assert not ask.press(10.0) and not ask.press(10.2) and not ask.press(10.59) and ask.press(10.61)


def test_a_key_held_down_is_one_press():
    held = data.Held()
    assert not held.press("Enter", 1000)
    assert held.press("Enter", 1500) and held.press("Enter", 1530) and not held.press("space", 1540)
    held.press("Enter", 2000)
    held.lift("Enter")
    assert not held.press("Enter", 2010)
    assert not held.press("Enter", 2900)                # the lift was not heard: long enough ago


# ---------------------------------------------------------------- All Apps --
def test_letters():
    assert [data.letter(n) for n in ("App", "émile", "Çeviri", "Łódź", "7-Zip", "日記", "", " x")] == \
        ["A", "E", "C", "L", "#", "#", "#", "X"]


def test_the_alphabet():
    cfg = data.sync_config(OLD, APPS)
    got = [(x, [(k, n) for k, _i, n in rows]) for x, rows in data.alphabet(cfg, APPS)]
    # Work is pinned: its apps have rows of their own. System is a row, with its two in it.
    assert got == [("A", [("app", "Alpha")]), ("B", [("app", "Beta")]), ("C", [("app", "Çeviri")]),
                   ("S", [("folder", "System")]), ("#", [("app", "7-Zip")])]


def test_every_app_is_somewhere():
    cfg = data.sync_config(OLD, APPS)
    for pinned in ([], [fkey("Work")], [fkey("System"), fkey("Work")]):
        now = dict(cfg, pinned=pinned)
        shown = [i for _x, rows in data.alphabet(now, APPS) for kind, i, _n in rows if kind == "app"]
        inside = [i for n, v in now["folders"].items() if fkey(n) not in pinned for i in v]
        assert sorted(shown + inside) == sorted(HAVE)


def groups(*sizes):
    return [(chr(65 + n), [("app", "%d.%d" % (n, k), "x") for k in range(size)]) for n, size in enumerate(sizes)]


def heights(side):
    return sum(data.HEAD_H if line[0] == "letter" else data.ROW_H for line in side)


def test_two_columns_about_as_high():
    left, right = data.columns(groups(2, 1, 5, 2, 1, 1, 4, 3))
    assert [x[1] for x in left + right if x[0] == "letter"] == list("ABCDEFGH")
    assert abs(heights(left) - heights(right)) < 6 * data.ROW_H
    assert data.columns([]) == ([], [])
    assert data.columns(groups(1)) == ([("letter", "A"), ("app", "0.0", "x")], [])


def test_a_letter_with_very_many_apps_goes_on_in_the_other_column():
    left, right = data.columns(groups(1, 60, 1))
    assert right[0] == ("letter", "B") and abs(heights(left) - heights(right)) < 3 * data.ROW_H
    keys = [x[1] for x in left + right if x[0] == "app"]
    assert len(keys) == len(set(keys)) == 62


# ---------------------------------------------------------------- the keys --
def test_arrow_keys():
    cards = [(n * 110, 0, 98, 97) for n in range(5)]
    rows = [(0, 150, 250, 33), (0, 183, 250, 33), (290, 160, 250, 33)]

    def go(at, way):
        return data.nearest(cards + rows, at, way)
    assert [go(0, w) for w in ("right", "left", "down", "up")] == [1, None, 5, None]
    assert go(4, "down") == 7 and go(4, "right") is None
    assert go(5, "down") == 6 and go(6, "up") == 5 and go(6, "down") is None
    assert go(5, "right") == 7 and go(7, "left") == 5 and go(5, "up") == 0


# ----------------------------------------------------- times, sizes, shares --
def test_ago():
    now = time.mktime((2026, 12, 25, 15, 0, 0, 0, 0, -1))

    def at(*when):
        return data.ago(time.mktime(when + (0, 0, 0, -1)), now)
    assert data.ago(now - 5, now) == "Just now" and data.ago(now - 300, now) == "5 min ago"
    assert data.ago(now - 7300, now) == "2h ago" and data.ago(now - 20 * 3600, now) == "Yesterday"
    assert data.ago(now - 3 * 86400, now) == "3 days ago"
    assert at(2026, 11, 2, 9, 0).startswith("2 ")
    assert at(2025, 12, 2, 9, 0).endswith(" 2025") and data.ago(None, now) == ""


def test_shares():
    first = data.cpu_ticks("cpu  100 0 100 800 0 0 0 0 0 0\ncpu0 1 1 1 1\n")
    second = data.cpu_ticks("cpu  130 0 110 860 0 0 0 0 0 0\n")
    assert data.cpu_share(first, second) == 40
    assert data.cpu_share(None, second) is None and data.cpu_share(second, second) is None
    assert data.memory_share("MemTotal: 1000 kB\nMemFree: 1 kB\nMemAvailable: 680 kB\n") == 32
    assert data.memory_share("") is None and data.cpu_ticks("") == (0, 0)


def test_foot():
    assert data.foot({}) == ["usage"] == data.foot({"foot": "x"})
    cfg = data.foot_with({}, "downloads", True)
    assert cfg["foot"] == ["downloads", "usage"]
    assert data.foot(data.foot_with(cfg, "usage", False)) == ["downloads"]
