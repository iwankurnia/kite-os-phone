"""The phone shell's rules, without a screen: Home's arrangement, which
notifications come up, what the lock screen may say, PIN waits, tiles."""
import json
import os
import time

import phoneshell  # noqa: F401  (paths)
from phoneshell import arrange, ending, firstrun, glance, notes, pinpad, radios, tiles, words

FILES, MUSIC, CLOCK, CALC, NOTES, SETTINGS = ("kite-files.desktop", "kite-music.desktop", "kite-clock.desktop",
                                              "kite-calc.desktop", "org.kiteos.Notes.desktop", "kite-settings.desktop")
ALL = {FILES, MUSIC, CLOCK, CALC, NOTES, SETTINGS, "kite-camera.desktop", "brave-browser.desktop"}


def items(layout):
    return [i for page in layout["pages"] for i in page]


def test_a_new_phone_gets_a_sensible_home():
    home = arrange.first(ALL)
    assert home["dock"] == ["brave-browser.desktop", "kite-camera.desktop"]
    assert MUSIC in home["pages"][0] and FILES in home["pages"][0]
    assert home["folders"]["1"] == {"name": "Tools", "apps": [CALC, CLOCK]}
    assert SETTINGS in home["pages"][1]
    assert arrange.first(set())["pages"] == [[]]


def test_an_app_that_goes_comes_back_to_its_place():
    home = arrange.first(ALL)
    without = arrange.sync(home, ALL - {MUSIC, "kite-camera.desktop"})
    assert MUSIC not in items(without) and "kite-camera.desktop" not in without["dock"]
    again = arrange.sync(without, ALL)
    assert again["pages"] == home["pages"] and again["dock"] == home["dock"] and not again["lost"]


def test_folders():
    home = {"version": 1, "pages": [[FILES, MUSIC, CLOCK]], "dock": [], "folders": {}, "lost": {}}
    made = arrange.into(home, CLOCK, FILES)
    assert made["pages"] == [["folder:1", MUSIC]] and made["folders"]["1"]["apps"] == [FILES, CLOCK]
    more = arrange.into(made, MUSIC, "folder:1")
    assert more["pages"] == [["folder:1"]] and more["folders"]["1"]["apps"] == [FILES, CLOCK, MUSIC]
    out = arrange.out_of_folder(made, CLOCK)            # a folder of one is no folder
    assert out["pages"] == [[FILES, CLOCK, MUSIC]] and not out["folders"]
    assert arrange.into(home, "folder:9", FILES) is home
    assert arrange.rename(made, "folder:1", "  My   tools ")["folders"]["1"]["name"] == "My tools"
    assert arrange.rename(made, "folder:1", " ") is made
    assert home["pages"] == [[FILES, MUSIC, CLOCK]]     # nothing is changed in place


def test_moving():
    home = {"version": 1, "pages": [[FILES, MUSIC], [CLOCK]], "dock": [NOTES], "folders": {}, "lost": {}}
    assert arrange.move(home, FILES, 1, 0)["pages"] == [[MUSIC], [FILES, CLOCK]]
    assert arrange.move(home, CLOCK, 0, 9)["pages"] == [[FILES, MUSIC, CLOCK]]      # the empty page goes
    assert arrange.move(home, CLOCK, 0, 9, keep_pages=True)["pages"] == [[FILES, MUSIC, CLOCK], []]
    assert arrange.move(home, FILES, 2, 0)["pages"] == [[MUSIC], [CLOCK], [FILES]]
    assert arrange.to_dock(home, FILES, 0)["dock"] == [FILES, NOTES]
    full = dict(home, dock=["a", "b", "c", "d"])
    pushed = arrange.to_dock(full, FILES, 1)
    assert pushed["dock"] == ["a", FILES, "b", "c"] and pushed["pages"][0] == ["d", MUSIC]
    assert arrange.to_dock(home, "folder:1", 0) is home
    assert items(arrange.remove(home, MUSIC)) == [FILES, CLOCK]


def test_a_step_that_leads_nowhere_is_not_offered():
    home = {"version": 1, "pages": [[FILES, MUSIC], [CLOCK]], "dock": [NOTES], "folders": {}, "lost": {}}
    assert arrange.stepped(home, FILES, 1)["pages"] == [[MUSIC, FILES], [CLOCK]]
    assert arrange.stepped(home, MUSIC, 1)["pages"] == [[FILES], [MUSIC, CLOCK]]
    assert arrange.stepped(home, CLOCK, -1)["pages"] == [[FILES, MUSIC, CLOCK]]
    assert arrange.stepped(home, FILES, -1) is home and arrange.stepped(home, CLOCK, 1) is home and arrange.stepped(home, NOTES, 1) is home


def test_a_broken_file_never_stops_home(tmp_path):
    file = tmp_path / "home.json"
    for text in ("", "[]", "{", '{"pages": 3}', '{"pages": [3, null]}'):
        file.write_text(text)
        found = arrange.load(str(file))
        assert found is None or found["pages"] == [[]]
    file.write_text(json.dumps({"pages": [[FILES, FILES, 4, "folder:1", "folder:2"]], "dock": [FILES, MUSIC, "folder:1"],
                                "folders": {"1": {"apps": [CLOCK, FILES, CALC]}, "2": {"apps": "x"}}, "lost": {"x": ["a"]}}))
    found = arrange.load(str(file))
    assert found["pages"] == [[FILES, "folder:1"]] and found["dock"] == [MUSIC]
    assert found["folders"] == {"1": {"name": "Folder", "apps": [CLOCK, CALC]}} and found["lost"] == {}
    arrange.save(found, str(file))
    assert arrange.load(str(file)) == found


def test_a_page_flows_over_when_the_screen_is_small():
    pages = [list("abcdefghij"), ["k"]]
    assert arrange.flow(pages, 8) == [(0, 0, list("abcdefgh")), (0, 8, ["i", "j"]), (1, 0, ["k"])]
    assert arrange.flow([[]], 8) == [(0, 0, [])]


def test_the_grid_fits_every_screen():
    for width, height in ((360, 740), (360, 640), (390, 844), (430, 932), (740, 360)):
        for cell in (96, 105):
            grid = arrange.Grid(width, height, 36, 24, cell)
            assert grid.rows >= 1 and grid.cell_w >= 88
            for count in (1, 5, grid.capacity):
                for place in range(count):
                    x, y, w, h = grid.rect(place, count)
                    assert x >= 0 and x + w <= width + .1 and y >= 0 and y + h <= grid.dots_y + 1, (width, height, place)
                    found, near = grid.place_at(x + w / 2, y + 40, count)
                    assert found == place and near > .9
            # equal margins of 16 and equal gaps, whatever the width
            tiles_at = [grid.rect(i, grid.columns)[0] + (grid.cell_w - 64) / 2 for i in range(grid.columns)]
            assert abs(tiles_at[0] - 16) < .01 and abs(width - tiles_at[-1] - 64 - 16) < .01
            # the dock: from margin to margin, 16 inside, every icon a target of its own
            assert width - 32 - 3 <= grid.dock_w <= width - 32 if width < height else grid.dock_w <= height - 32
            assert grid.dock_y + 72 + 12 + 24 == height and grid.dock_cell >= 52
            first = (width - grid.dock_w) / 2 + 16
            assert [grid.dock_place(first + 20 + i * (40 + grid.dock_gap)) for i in range(5)] == [0, 0, 1, 2, 3]
            # the last row stands lowest, over the dock
            assert grid.rect(0, 1)[1] == grid.rect(grid.capacity - 1, grid.capacity)[1]


def note(i, app="WhatsApp", read=False, ago=0, urgency=1, **more):
    return dict({"id": i, "app_name": app, "desktop_entry": app.lower(), "summary": "Rina", "body": "secret words", "time": 1000 - ago,
                 "read": read, "urgency": urgency, "actions": []}, **more)


def test_groups_newest_first_and_urgent_before_all():
    found = notes.groups([note(1), note(2, "Mail"), note(3), note(4, "Alarm", urgency=2)])
    assert [g["app"] for g in found] == ["Alarm", "WhatsApp", "Mail"]
    assert [n["id"] for n in found[1]["notes"]] == [1, 3] and found[1]["unread"] == 2


def test_what_comes_up_over_an_app():
    free = dict(urgency=1, dnd=False, locked=False, shade_open=False, fullscreen=False, own_front=False)
    assert notes.comes_up(**free)
    for name in ("dnd", "locked", "shade_open", "fullscreen", "own_front"):
        assert not notes.comes_up(**dict(free, **{name: True})), name
    urgent = dict(free, urgency=2)
    for name in ("dnd", "fullscreen", "own_front"):
        assert notes.comes_up(**dict(urgent, **{name: True})), name
    assert not notes.comes_up(**dict(urgent, locked=True))
    assert not notes.comes_up(**dict(free, urgency=0))


def test_the_lock_screen_keeps_words_to_itself():
    records = [note(1), note(2), note(3, "Mail", read=True), note(4, "Phone", urgency=2, summary="Missed call", body="Mum")]
    found = notes.for_lock(records)
    assert [f["app"] for f in found] == ["Phone", "WhatsApp"]
    assert found[1]["title"] == "2 new notifications" and "secret" not in json.dumps(found) and "Rina" not in json.dumps(found)
    assert found[0]["title"] == "Missed call"
    shown = notes.for_lock(records, "show")
    assert shown[1]["title"] == "Rina" and shown[1]["text"] == "secret words"
    assert "secret" not in json.dumps(notes.for_lock(records, "show", private={"whatsapp"}))
    assert notes.for_lock(records, "none") == []


def test_ago():
    assert [notes.ago(1000, 1000 + s) for s in (0, 59, 61, 7300)] == ["now", "now", "1 min", "2 h"]
    assert notes.ago(2000, 1000) == "now"                       # a clock that was put back


def test_actions():
    record = note(1, actions=[("default", ""), ("read", "Mark as read"), ("x", "")], reply={"hint": "", "send": ""})
    assert notes.actions_of(record) == ([("read", "Mark as read")], True)


def test_pin_waits():
    assert [pinpad.wait_after(n) for n in (0, 4, 5, 6, 7, 8, 9, 10, 50)] == [0, 0, 30, 60, 300, 900, 1800, 3600, 3600]
    assert pinpad.wrong_words(2) == "2 wrong tries · after 5, a short wait"
    assert pinpad.wrong_words(5, 30) == "5 wrong tries. Try again in 30 s"
    assert pinpad.wrong_words(8, 899) == "8 wrong tries. Try again in 15 min"
    assert pinpad.wrong_words(0) == ""


def test_tiles():
    assert tiles.chosen("") == list(tiles.DEFAULT) and tiles.chosen("wifi, torch,nonsense,wifi") == ["wifi", "torch"]
    assert tiles.moved(["a", "b", "c"], "c", -1) == ["a", "c", "b"] and tiles.moved(["a", "b"], "a", -1) == ["a", "b"]


def test_the_modem_in_plain_words():
    modem, gpp = {"State": 8, "Sim": "/s", "SignalQuality": (70, True), "AccessTechnologies": 1 << 14, "UnlockRequired": 1}, \
        {"RegistrationState": 1, "OperatorName": "Nusantara"}
    found = radios.read_modem({"/m": {radios.MODEM: modem, radios.GPP: gpp}})
    assert found["sim"] == "ready" and found["registered"] and found["technology"] == "4G" and found["strength"] == 70
    assert radios.data_words(found, True) == "Nusantara" and radios.data_words(found, False) == "Off"
    for change, sim, said in (({"UnlockRequired": 2}, "pin", "SIM locked"), ({"UnlockRequired": 4}, "puk", "SIM blocked"),
                              ({"State": -1, "StateFailedReason": 2}, "missing", "No SIM"), ({"Sim": "/"}, "missing", "No SIM")):
        found = radios.read_modem({"/m": {radios.MODEM: dict(modem, **change)}})
        assert found["sim"] == sim and radios.data_words(found, True) == said
    assert radios.read_modem({}) is None and radios.data_words(None, True) == "Not available"
    # whose card it is, for the access point: the card's own word before the network's
    objects = {"/m": {radios.MODEM: modem, radios.GPP: dict(gpp, OperatorCode="51001")}}
    assert radios.read_modem(objects)["code"] == "51001"
    assert radios.read_modem(dict(objects, **{"/s": {radios.SIM: {"OperatorIdentifier": "51010"}}}))["code"] == "51010"


def test_the_phone_turns_only_when_auto_rotate_is_on(monkeypatch):
    """To kiteshell.tablet a phone is a tablet for good (it has no keyboard), and one of those turned whatever was chosen."""
    from kiteshell import tablet
    from phoneshell.app import Shell
    monkeypatch.setattr(tablet.Policy, "rotating", tablet.Policy.rotating)
    Shell.phone_rotation()
    done = []
    io = type("IO", (), {"__getattr__": lambda self, name: lambda *a: done.append(name)})()
    policy = tablet.Policy(io, True, True)
    policy.set_tablet(True)
    assert policy.locked_tile() and "claim" not in done
    policy.set_unlocked(True)
    assert done.count("claim") == 1 and not policy.locked_tile()
    policy.set_unlocked(False)
    assert "release" in done and policy.locked_tile()


def test_why_the_phone_stays_on():
    kernel = ("shutdown:sleep:idle:handle-power-key", "KiteOS", "The phone's kernel is being written", "block", 0, 7)
    call = ("sleep", "Phone", "A call", "block", 1000, 8)
    slow = ("shutdown", "Text", "Saving", "delay", 1000, 9)
    assert ending.why_not([call, slow, kernel], "Operation denied") == "The phone's kernel is being written. Try again when that is done."
    assert ending.why_not([call, slow], "Operation denied") == "The phone says: Operation denied."


def test_what_is_printed():
    import shutil
    from phoneshell import share
    which, shutil.which = shutil.which, lambda name: "/usr/bin/" + name
    try:
        assert share.can_print(["a.pdf"]) and share.can_print(["a.jpg", "b.png"]) and not share.can_print(["a.jpg", "b.mp4"])
    finally:
        shutil.which = which


def test_a_laptops_words():
    assert words.in_phone_words("This computer's Wi-Fi card cannot be a hotspot.") == "This phone's Wi-Fi card cannot be a hotspot."
    assert words.in_phone_words("Enter your password for the computer", True) == "Enter your PIN for the phone"


def test_the_first_start_says_that_kiteos_is_in_english():
    from phonesetup import words as setup
    assert setup.english_only("en_US.UTF-8") == ""
    said = {setup.english_only(code) for code, _name in setup.LANGUAGES if not code.startswith("en")} | {setup.english_only("ja_JP.UTF-8")}
    assert len(said) == 4 and all("KiteOS" in s for s in said)
    known = ("us", "gb", "de", "fr", "jp")
    assert [setup.keyboard_for(c, known) for c in ("en_GB.UTF-8", "id_ID.UTF-8", "de_DE.UTF-8", "ja_JP.UTF-8", "eo")] == ["gb", "us", "de", "jp", "us"]


def test_settings_search():
    assert words.settings_found("wifi")[0][0] == "network" and words.settings_found("dark")[0][0] == "appearance"
    assert "security" in [f[0] for f in words.settings_found("pin")] and words.settings_found("zzz") == [] and words.settings_found("") == []


def test_glance(tmp_path):
    (tmp_path / "weather.json").write_text(json.dumps({"text": " 27°  light rain ", "until": 50}))
    assert glance.read("weather", 40, str(tmp_path))["text"] == "27° light rain"
    assert glance.read("weather", 60, str(tmp_path)) is None and glance.read("event", 0, str(tmp_path)) is None
    for text in ("", "3", '{"text": 3}', '{"text": "x", "until": "soon"}'):
        (tmp_path / "event.json").write_text(text)
        assert glance.read("event", 0, str(tmp_path)) is None


def test_wrong_pins_are_counted_across_a_restart(tmp_path):
    from phonelock import tries
    now, file = [100.0], str(tmp_path / "tries")
    one = tries.Tries(file, lambda: now[0])
    for _i in range(4):
        one.failed()
    assert one.left() == 0
    one.failed()
    assert one.left() == 30
    now[0] += 10
    again = tries.Tries(file, lambda: now[0])
    assert again.wrong == 5 and again.left() == 20
    now[0] += 30
    assert again.left() == 0
    again.right()
    assert tries.Tries(file, lambda: now[0]).wrong == 0
    (tmp_path / "tries").write_text('{"wrong": 6, "until": 9e99}')
    assert tries.Tries(file, lambda: now[0]).left() == 60       # a file from before a restart never locks out for ever


def test_pin_length(tmp_path):
    from phonelock import tries
    file = tmp_path / "pins"
    file.write_text("sam 6\nayu 99\nbad\n")
    assert tries.pin_length("sam", str(file)) == 6 and tries.pin_length("ayu", str(file)) == 0
    assert tries.pin_length("rina", str(file)) == 0 and tries.pin_length("sam", "/nowhere") == 0


def test_rows_of_tiles():
    assert [[n for n, _w in row] for row in tiles.rows(tiles.DEFAULT)] == [
        ["wifi", "bluetooth"], ["data", "dnd", "torch"], ["rotate", "hotspot", "flight"]]
    assert [len(row) for row in tiles.rows(["data", "wifi", "dnd"], 2)] == [1, 1, 1]


def test_the_steps_of_the_first_start():
    from phonesetup import words as plan
    ready = {"online": True, "clock_ok": True, "sim": "ready", "face": False, "extras": ["kite-notes"]}

    def shown(**facts):
        return [s for s in plan.STEPS if plan.wanted(s, dict(ready, **facts))]
    assert shown() == ["hello", "wifi", "name", "pin", "battery", "apps", "safe", "gestures"]
    assert "sim" in shown(sim="puk") and "sim" in shown(sim="missing") and "sim" not in shown(sim=None)
    assert "sim" not in shown(sim="pin", sim_done=True)
    assert "apps" not in shown(extras=[]) and "clock" in shown(clock_ok=False) and "apps" not in shown(online=False) and "face" in shown(finger=True)
    assert [plan.number(s) for s in plan.STEPS if s not in ("clock", "recovery")] == list(range(1, 11))
    assert shown(crypt=True)[3:5] == ["pin", "recovery"] and plan.number("recovery") == plan.number("pin")
    assert plan.number("finish") == 10
    assert not plan.clock_ok(1970) and plan.clock_ok(2026) and not plan.clock_ok(2099)
    assert plan.zone_for("id_ID.UTF-8") == "Asia/Jakarta" and plan.zone_for("sv_SE.UTF-8") == ""


def test_pins_that_are_too_easy():
    from phonesetup import words as plan
    assert plan.pin_problem("204118") == ""
    for easy in ("000000", "123456", "654321", "345678", "121212", "204204", "12345", "abcdef", "112233"):
        assert plan.pin_problem(easy), easy


def test_a_pin_changed_in_settings_counts_first(tmp_path):
    from phonelock import tries
    system = tmp_path / "pins"
    system.write_text("sam 6\n")
    own = tmp_path / ".config" / "kite" / "pin"
    own.parent.mkdir(parents=True)
    assert tries.pin_length("sam", str(system), str(tmp_path)) == 6
    own.write_text("0\n")
    assert tries.pin_length("sam", str(system), str(tmp_path)) == 0
    own.write_text("8\n")
    assert tries.pin_length("sam", str(system), str(tmp_path)) == 8
    own.write_text("4\n")
    assert tries.pin_length("sam", str(system), str(tmp_path)) == 0
    own.write_text("rubbish")
    assert tries.pin_length("sam", str(system), str(tmp_path)) == 6
    # changed with passwd in the terminal: kite-crypt has written its list since
    own.write_text("6\n")
    os.utime(own, (1000, 1000))
    system.write_text("sam 8\n")
    assert tries.pin_length("sam", str(system), str(tmp_path)) == 8
    system.write_text("ayu 6\n")
    assert tries.pin_length("sam", str(system), str(tmp_path)) == 0


def test_the_guard_counts_and_the_screen_only_reads(tmp_path):
    from phonelock import tries
    now = [1000.0]
    (tmp_path / "sam").write_text("6 1060\n")
    one = tries.Tries(str(tmp_path / "own"), lambda: now[0], "sam", str(tmp_path))
    assert one.wrong == 6 and one.left() == 60
    one.failed()
    assert one.wrong == 6 and not (tmp_path / "own").exists()
    (tmp_path / "sam").write_text("")
    one.failed()
    assert one.wrong == 0


def test_the_hotspot_asks_also_when_the_question_comes_late(monkeypatch):
    """The first tap reads what the Wi-Fi chip can do, so toggle() has no question yet."""
    from phoneshell import quickshade
    asked, answers = [], []
    spot = type("Spot", (), {"asking": "Turning the hotspot on disconnects Wi-Fi from “Home”: this Wi-Fi card cannot do both.",
                             "answer": lambda self, yes: (answers.append(yes), setattr(self, "asking", ""))})()
    monkeypatch.setattr(quickshade.km, "confirm", lambda _p, _t, words, **_k: asked.append(words) or True)
    shade = type("Shade", (), {"hotspot_question": False, "device": type("D", (), {"status": type("S", (), {"hotspot": spot})}),
                               "is_open": lambda self: self.there, "there": True})()
    quickshade.QuickShade.ask_hotspot(shade)
    quickshade.QuickShade.ask_hotspot(shade)
    assert answers == [True] and asked == ["Turning the hotspot on disconnects Wi-Fi from “Home”: the phone cannot do both."]
    spot.asking, shade.there = "again", False
    quickshade.QuickShade.ask_hotspot(shade)
    assert answers == [True, False] and len(asked) == 1         # the shade has closed: nobody is asked out of the blue


def test_the_proxys_words_on_a_phone():
    from phonesettings.words import phone_words
    assert phone_words("Updates and App Centre do not yet: they need an administrator's password. Press Edit and Save again.").endswith(
        "they need your PIN or password. Tap Proxy and save it again.")
    assert phone_words("for the last two an administrator's password is asked for.") == "for the last two your PIN or password is asked for."


def test_a_text_of_a_hundred_lines_is_a_card_like_others():
    from phoneshell import notes
    text, each = notes.body_of({"body": "\n\n".join("line %d" % n for n in range(100))}, 3)
    assert (text.count("\n") + 1) * each <= 3 and text.startswith("line 0\nline 1\nline 2 line 3")
    assert notes.body_of({"body": "a long one " * 40}, 3)[1] == 3 and notes.body_of({}, 2)[0] == ""


def test_kite_pin_guard(tmp_path):
    import subprocess
    guard = os.path.join(os.path.dirname(phoneshell.HERE), "kite-pin-guard")
    env = dict(os.environ, KITE_TRIES=str(tmp_path), PAM_USER="sam")

    def ask(what, **more):
        return subprocess.run(["sh", guard, what], env=dict(env, **more)).returncode
    own = tmp_path / ("sam.root" if os.getuid() == 0 else "sam")
    assert ask("check") == 0
    for _i in range(4):
        ask("failed")
    assert ask("check") == 0 and own.read_text().startswith("4 ")
    ask("failed")
    assert ask("check") == 1
    wrong, until = own.read_text().split()
    assert wrong == "5" and 25 <= int(until) - time.time() <= 31
    own.write_text("7 99999999999\n")            # the clock was put back
    assert ask("check") == 1 and int(own.read_text().split()[1]) - time.time() <= 301
    own.write_text("7 1\n")
    assert ask("check") == 0
    ask("failed")
    assert int(own.read_text().split()[1]) - time.time() > 800
    ask("right")
    assert ask("check") == 0
    assert ask("check", PAM_USER="../../etc") == 0 and ask("failed", PAM_USER="") == 0


ICONS = "/usr/share/icons/KiteOS" if os.path.isdir("/usr/share/icons/KiteOS") else os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(phoneshell.HERE))))),
    "..", "kite-shell/usr/share/icons/KiteOS")


def test_no_icon_of_the_theme_is_cut_off():
    """Every app's icon as the dock moves and scales it: nothing touches the
    edge of its box. (On tiles and in folders the theme's own drawing is used,
    and none of those goes beyond its box.)"""
    import glob
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    from phoneshell import apps
    files = sorted(glob.glob(os.path.join(ICONS, "42x42/apps/*.svg")))
    assert len(files) > 40, ICONS
    cut = []
    for file in files:
        def load(px, name=file):
            return GdkPixbuf.Pixbuf.new_from_file_at_size(name, px, px)
        surface = apps.even(load, 120)
        data, stride = bytes(surface.get_data()), surface.get_stride()
        edge = max(max(data[3:480:4]), max(data[119 * stride + 3:119 * stride + 480:4]), max(data[3::stride]), max(data[479::stride]))
        if edge > 12:
            cut.append("%s in the dock: %d" % (os.path.basename(file), edge))
    assert not cut, cut


def test_icons_of_the_dock_look_equally_large():
    from gi.repository import GdkPixbuf
    from phoneshell import apps

    def load(name):
        return lambda px: GdkPixbuf.Pixbuf.new_from_file_at_size(os.path.join(ICONS, "42x42/apps/%s.svg" % name), px, px)

    def seen(name):
        picture = Gdk_pixbuf(apps.even(load(name), 120))
        left, top, right, foot = apps.outline(picture)
        data, stride = picture.get_pixels(), picture.get_rowstride()
        area = sum(sum(data[y * stride + 3:y * stride + 480:4]) for y in range(120)) / 255.0 / 14400
        return (area * (right - left) * (foot - top) / 14400.0) ** .5
    sizes = [seen(n) for n in ("kite-launcher", "kite-inbox", "brave-browser", "kite-camera", "kite-files", "kite-photos")]
    assert max(sizes) / min(sizes) < 1.12, sizes


def Gdk_pixbuf(surface):                # noqa: N802
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    return Gdk.pixbuf_get_from_surface(surface, 0, 0, 120, 120)


def test_an_app_that_was_in_a_folder_comes_back():
    home = {"version": 1, "pages": [[FILES, "folder:1"]], "dock": [], "folders": {"1": {"name": "Tools", "apps": [MUSIC, CLOCK]}},
            "lost": {}}
    without = arrange.sync(home, {FILES, CLOCK})
    assert without["pages"] == [[FILES, CLOCK]] and not without["folders"]
    assert MUSIC in arrange.sync(without, {FILES, CLOCK, MUSIC})["pages"][0]


def test_a_month_on():
    import datetime
    from phonesetup import words
    assert words.month_on(datetime.datetime(2026, 1, 31, 9, 5), 1) == datetime.datetime(2026, 2, 28, 9, 5)
    assert words.month_on(datetime.datetime(2026, 1, 15), -1) == datetime.datetime(2025, 12, 15)
    assert words.month_on(datetime.datetime(2026, 12, 1), 1) == datetime.datetime(2027, 1, 1)


def test_the_frosted_wallpaper_has_no_dark_foot():
    from kiteshell import mica
    picture = os.path.join(os.path.dirname(os.path.dirname(ICONS)), "backgrounds", "kite", "bloom.jpg")
    for width, height in ((360, 740), (740, 360), (360, 640), (412, 915)):
        surface = mica.make(picture, "fill", width, height)
        data, stride, high = surface.get_data(), surface.get_stride(), surface.get_height()
        light = [sum(data[y * stride + 40:y * stride + 43]) for y in (high - 9, high - 1)]
        assert light[1] > light[0] * .9, (width, height, light)


def test_keyboard_button_only_where_it_is_needed():
    from phoneshell import keys
    app = {"base": "app", "keyboard": False, "keyboard_button": False, "panel": ""}
    assert not keys.button_wanted(app, False, True)             # it opens by itself
    assert keys.button_wanted(app, True, True)                  # the app cannot say where its fields are
    assert keys.button_wanted(dict(app, keyboard_button=True), False, True)
    assert keys.button_wanted(app, False, False)                # "Open it by itself" is off
    for state in (dict(app, keyboard=True), dict(app, base="home"), dict(app, panel="start")):
        assert not keys.button_wanted(state, True, False)


def test_the_battery_percentage_can_be_switched_off(monkeypatch):
    from kiteshell import shellconf
    from phoneshell import device
    for said, shown in (({}, True), ({"battery_percentage": "true"}, True), ({"battery_percentage": "false"}, False)):
        monkeypatch.setattr(shellconf, "values", lambda said=said: said)
        assert device.percent_wanted() is shown


def test_no_backup_over_a_connection_that_costs(monkeypatch):
    from gi.repository import Gio
    from kiteshell import backup
    from phoneshell import app
    began, config, costs = [], {}, [True]
    monkeypatch.setattr(backup.Backup, "consider", lambda self: began.append(dict(config)))
    monkeypatch.setattr(backup.engine, "read_config", lambda: config)
    monkeypatch.setattr(Gio.NetworkMonitor, "get_default", lambda: type("Net", (), {"get_network_metered": lambda self: costs[0]})())
    app.Shell.frugal_backup()
    config.update(folder="/home/sam/nas", mount="/home/sam/nas")        # a folder on the network
    backup.Backup.consider(None)
    assert not began
    costs[0] = False
    backup.Backup.consider(None)
    config.update(folder="", mount="", uuid="1234-ABCD")                # a drive: costs nothing
    costs[0] = True
    backup.Backup.consider(None)
    assert len(began) == 2


def test_the_battery_warns_once_on_each_step_down():
    from phoneshell import lowbattery
    steps = lowbattery.Steps()
    said = [steps.update(percent, True) for percent in (60, 21, 20, 19, 11, 10, 11, 10, 6, 5, 3)]
    assert said == [None, None, "ask", None, None, "save", None, None, None, "last", None]
    assert steps.update(3, False) == "gone" and steps.update(4, False) is None     # charging: the card goes, once
    assert steps.update(18, True) == "ask"                      # the next time down
    assert lowbattery.Steps().update(4, True) == "last"         # switched on almost empty
    assert lowbattery.Steps().update(None, True) is None


def test_battery_saver_comes_by_itself_and_can_be_undone():
    from phoneshell import lowbattery

    class Phone:
        def __init__(self, stop):
            self.stop, self.asked, self.notes, self.gone = stop, [], self, []
            self.device = self

        def power_stop(self):
            return self.stop

        def set_power(self, stop):
            self.stop = stop
            self.asked.append(stop)

        def dismiss(self, ids):
            self.gone += ids

    def phone(stop):
        warns = lowbattery.Battery(Phone(stop))
        warns.cards, warns.note_id = [], 7
        warns.notify = lambda step, title, words, actions: warns.cards.append((title, words, actions[:1]))
        return warns, warns.app

    def press(warns, key):
        warns.on_action(None, None, None, None, None, type("P", (), {"unpack": lambda self: (warns.note_id, key)})())

    warns, app = phone(1)
    warns.say("ask", 20)
    assert warns.cards == [("20 % left", "Battery saver makes it last longer.", ["saver"])] and not app.asked
    warns.say("save", 10)
    assert app.asked == [0] and warns.cards[1] == ("10 % left", "Battery saver is on now.", ["undo"])
    press(warns, "undo")
    assert app.asked == [0, 1] and app.gone == [7]
    warns.say("last", 5)                                        # undone stays undone until the next charge
    assert app.asked == [0, 1] and warns.cards[2] == ("5 % left", "Plug in the charger soon.", [])
    warns.withdraw()
    warns.say("save", 9)
    assert app.asked == [0, 1, 0]
    warns, app = phone(0)                                       # it was on already: nothing to say at 10 %
    warns.say("save", 10)
    assert not warns.cards and not app.asked
    warns, app = phone(None)                                    # no kite-power: no promise
    warns.say("ask", 20)
    assert warns.cards == [("20 % left", "Plug in the charger soon.", [])]


def test_a_laptops_question_in_a_phones_words():
    from phoneshell.words import in_phone_words as said
    assert said("Enter your password to allow this.", True) == "Enter your PIN to allow this."
    assert said("Enter your password to allow this.") == "Enter your password to allow this."
    assert said("That password isn't right", True) == "That PIN isn't right" and said("Password", True) == "PIN"
    assert said("make changes to this computer") == "make changes to this phone"
    assert said("restart the computer although an app asked to wait") == "restart the phone although an app asked to wait"


def test_the_emergency_pad_follows_the_call():
    from gi.repository import GLib
    from phoneshell import emergency
    said, over, heard, asked = [], [], {}, []

    class Bus:
        def call(self, _name, path, _interface, method, _args, _type, _flags, _timeout, _stop, done):
            asked.append(method)
            if done:
                done(self, method)

        def call_finish(self, method):
            return GLib.Variant("(o)", ("/call",)) if method == "CreateCall" else None

        def signal_subscribe(self, _name, _interface, signal, path, _arg, _flags, call):
            heard[1] = (signal, path, call)
            return 1

        def signal_unsubscribe(self, number):
            heard.pop(number)
    caller = emergency.Caller.__new__(emergency.Caller)
    caller.numbers, caller.path, caller.bus = [], "/modem", Bus()
    caller.call("112", said.append, lambda: over.append(True))
    assert asked == ["CreateCall", "Start"] and said == ["Calling 112…"] and heard[1][:2] == ("StateChanged", "/call")

    def state(old, new):
        heard[1][2](None, None, None, None, None, GLib.Variant("(iiu)", (old, new, 0)))
    state(1, 2)
    assert len(said) == 1 and not over                          # it rings there: nobody has answered
    state(2, 4)
    assert said[-1] == "Connected to 112" and not over
    state(4, 7)
    assert said[-1] == "Call ended" and over == [True] and not heard
    caller.path = None
    caller.call("112", said.append, lambda: over.append(True))
    assert "No mobile radio" in said[-1] and len(over) == 2


def test_the_light_for_what_was_missed(tmp_path):
    """On once when something comes in the dark, off once when somebody looks, or when it is taken back."""
    from phoneshell import missed
    assert missed.light(str(tmp_path)) is None
    (tmp_path / "s2mu004:missed").mkdir()
    path = missed.light(str(tmp_path))
    said, wanted = [], [True]
    lamp = missed.Missed(path, lambda name, value: said.append((name, value)), lambda: wanted[0])

    def note(number, ringing=False):
        return type("Note", (), {"id": number, "ringing": ringing})()
    lamp.came(note(1), False, False)
    assert said == []                                           # the screen is lit: it is seen
    lamp.screen(False)
    lamp.came(note(2), True, False)                             # Do not disturb
    lamp.came(note(3), False, True)                             # nothing that matters
    lamp.came(note(4, ringing=True), False, False)
    assert said == []
    lamp.came(note(5), False, False)
    lamp.came(note(6), False, False)
    assert said == [("s2mu004:missed", 1)]
    lamp.there([1, 6])
    assert len(said) == 1
    lamp.there([1])                                             # read on another device
    assert said[1:] == [("s2mu004:missed", 0)]
    lamp.came(note(7), False, False)
    lamp.screen(True)
    lamp.there([])
    assert said[2:] == [("s2mu004:missed", 1), ("s2mu004:missed", 0)]
    wanted[0] = False
    lamp.screen(False)
    lamp.came(note(8), False, False)
    assert len(said) == 4


def test_the_emergency_pad_calls_past_modem_manager(monkeypatch, tmp_path):
    """No SIM card, or one that is locked after a restart: the modem's daemon is asked itself."""
    import socket
    from gi.repository import GLib
    from kitecalls import direct
    from phoneshell import emergency
    monkeypatch.setattr(direct, "EVENTS", str(tmp_path / "events"))
    caller = emergency.Caller.__new__(emergency.Caller)
    caller.numbers, caller.path, caller.bus = [], None, None
    assert "No mobile radio" in caller.note()
    daemon = socket.socket(socket.AF_UNIX)
    daemon.bind(str(tmp_path / "events"))
    daemon.listen()
    assert "may fail" in caller.note()
    said, over = [], []

    def call():
        caller.call("112", said.append, lambda: over.append(True))
        peer = daemon.accept()[0]
        assert peer.recv(99) == b"emergency 112\n" and said[-1].startswith("Calling 112")
        return peer

    def tell(peer, words):
        peer.sendall(words)
        for _ in range(20):
            GLib.MainContext.default().iteration(False)
    peer = call()
    tell(peer, b"modem online\ncall end 4\n")                   # the end of another one
    assert not over
    tell(peer, b"call start 5 out\ncall active 5\n")
    assert said[-1] == "Connected to 112" and not over
    tell(peer, b"call end 5\n")
    assert said[-1] == "Call ended" and over == [True] and caller.past is None
    peer = call()
    tell(peer, b"emergency no\n")
    assert "No network took" in said[-1] and len(over) == 2
    peer = call()
    caller.hang_up()
    assert peer.recv(99) == b"hangup\n" and peer.recv(99) == b"" and caller.past is None


def test_quick_settings_tell_what_failed_and_leave_the_modem_alone(monkeypatch):
    from phoneshell import device
    asked = []
    made = device.Device.__new__(device.Device)
    made.listeners, made._due, made.told, made.spot, made.sorry = [], 1, "", None, asked.append
    spot = type("Spot", (), {"error": "", "listen": lambda self, call: asked.append("listened"), "toggle": lambda self: None})()
    made.status = type("Status", (), {"hotspot": spot, "client": object()})()
    made._hear_hotspot()
    made._hear_hotspot()
    assert asked == ["listened"]                                # once
    spot.error = "This computer's Wi-Fi card cannot be a hotspot."
    made._hear_hotspot()
    made._hear_hotspot()
    assert asked[1:] == ["This phone's Wi-Fi card cannot be a hotspot."]
    made._press_hotspot()
    made._hear_hotspot()
    assert len(asked) == 3                                      # asked again: said again
    made.modem = type("Modem", (), {"state": {"sim": "ready", "operator": "Lantern", "registered": True, "code": "00102"}})()
    monkeypatch.setattr(device.celldata, "wanted", lambda client: True)
    monkeypatch.setattr(device.celldata, "switch", lambda client, on, code, done: asked.append((on, code)))
    monkeypatch.setattr(device.flight, "is_on", lambda: False)
    assert made._face_data()["on"] and made._face_data()["words"] == "Lantern"
    made._press_data()
    assert asked[-1] == (False, "00102")
    monkeypatch.setattr(device.flight, "is_on", lambda: True)
    assert made._face_data() == {"on": False, "words": "Mobile data", "icon": "network-transmit-receive-symbolic", "here": False, "locked": False}


def test_a_locked_sim_card_is_not_a_network_to_sign_in_to(monkeypatch):
    """After each start with mobile data on it was "Sign in to Mobile data. It asks for a password"."""
    import types

    from kiteshell import secrets
    conn = {"connection": {"type": "gsm", "id": "Mobile data"}}
    asked = secrets.request("gsm", conn, ["pin"])
    assert asked["title"] == "SIM card locked" and asked["fields"][0]["key"] == "pin"
    assert secrets.request("gsm", conn, ["password"])["fields"][0]["key"] == "password"
    answered, shown = [], []
    monkeypatch.setattr(secrets, "_nm", lambda: types.SimpleNamespace(
        SecretAgentGetSecretsFlags=types.SimpleNamespace(ALLOW_INTERACTION=1), SecretAgentError=types.SimpleNamespace(AGENTCANCELED=3)))
    monkeypatch.setattr(secrets, "agent_error", lambda code, text: text)
    monkeypatch.setattr(secrets, "pin_elsewhere", True)
    part = secrets.Secrets.__new__(secrets.Secrets)
    part.held, part.queue, part.current, part.next = [], [], None, lambda: shown.append(part.queue)
    part.ask(None, types.SimpleNamespace(get_id=lambda: "Mobile data"), "/7", "gsm", ["pin"], 1, lambda *a: answered.append(a[3]), None)
    assert not shown and not answered                           # an answer would keep NetworkManager from trying again
    part.cancel("/7", "gsm")
    assert answered == ["Cancelled"] and not part.held


def test_mobile_data_goes_on_after_the_pin(monkeypatch):
    from phoneshell import device
    later, begun = [], []
    monkeypatch.setattr(device.GLib, "timeout_add_seconds", lambda _s, call: later.append(call))
    monkeypatch.setattr(device.celldata, "after_the_pin", begun.append)
    monkeypatch.setattr(device.flight, "is_on", lambda: False)
    made = device.Device.__new__(device.Device)
    made.sim, made.tell, made.status = "", lambda: None, type("Status", (), {"client": "NM"})()
    for sim in ("ready", "pin", "pin", "ready", "ready"):
        made.modem = type("Modem", (), {"state": {"sim": sim}})()
        made._modem_changed()
    assert len(later) == 1 and later[0]() is False and begun == ["NM"]


def test_a_wifi_that_wants_to_be_signed_in_to():
    import types

    from phonesettings import internet
    from phoneshell import weblogin
    assert internet.words(internet.LIMITED) == "Connected, no internet" and internet.words(internet.FULL) == "Connected"

    class Wifi:
        levels, name = (4, 1), "Harbour"

        def get_connectivity(self, kind):
            import socket
            return self.levels[kind == socket.AF_INET6]

        def get_active_connection(self):
            return types.SimpleNamespace(get_id=lambda: self.name) if self.name else None

    wifi, happened = Wifi(), []
    assert internet.level(wifi) == internet.FULL                # IPv4 alone is enough
    mobile = types.SimpleNamespace(get_connection_type=lambda: "gsm", get_id=lambda: "Mobile data",
                                   get_setting_connection=lambda: types.SimpleNamespace(get_autoconnect=lambda: True))
    modem = type("Modem", (), {})()
    running = [mobile]

    class Client:
        get_devices = staticmethod(lambda: [wifi, modem])
        get_connections = staticmethod(lambda: [mobile])
        get_active_connections = staticmethod(lambda: running)

        def deactivate_connection_async(self, active, _cancel, done, _data):
            running.remove(active)
            done(self, None)

        def activate_connection_async(self, conn, *_):
            running.append(conn)

    asks = weblogin.WebLogin.__new__(weblogin.WebLogin)
    asks.client, asks.asks, asks.NM = Client(), "", types.SimpleNamespace(DeviceWifi=Wifi)
    asks.say, asks.take_back = lambda name: happened.append("ask " + name), lambda: happened.append("away")
    from phonesettings import celldata
    was, celldata.device = celldata.device, lambda _client: modem
    try:
        asks.changed()
        assert happened == []
        wifi.levels = (2, 1)
        asks.changed()
        asks.changed()
        assert happened == ["ask Harbour"]                      # once
        internet.sign_in(asks.client, lambda: happened.append("page"))          # mobile data waits: the page is the Wi-Fi's
        assert not running and happened[-1] == "page"
        wifi.levels = (4, 1)
        asks.changed()
        assert happened[-1] == "away" and running == [mobile]
        wifi.levels = (2, 1)
        asks.changed()
        running.clear()
        wifi.name = ""                                          # left without having signed in
        asks.changed()
        assert running == [mobile]
    finally:
        celldata.device = was


def test_the_first_starts_choices_wait_for_who_keeps_them(tmp_path, monkeypatch):
    """Often was chosen, kitelife started after the shell, and the phone looked normally (52065276523)."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    chosen = tmp_path / "first-run.json"
    asked, looks, there = [], [], [None]

    def ask(value, answered):
        asked.append(value)
        answered(there[0])

    def go():
        firstrun.take_over(ask, looks.append, str(chosen))
    go()                                        # no choices: not a new phone
    assert not asked and not looks and not os.path.exists(firstrun.mark())
    chosen.write_text(json.dumps({"checkins": "often", "large-text": "on"}))
    go()                                        # nobody there yet
    there[0] = True
    go()
    go()                                        # done: what the person sets from now on stays
    assert asked == ["often", "often"] and len(looks) == 1
    os.unlink(firstrun.mark())
    chosen.write_text(json.dumps({"calm": "on"}))
    go()
    go()
    assert len(asked) == 2 and len(looks) == 2


def test_a_code_that_is_no_number_is_asked_for_again(monkeypatch):
    """A device that is being paired waits for its code; the wrong word was dropped, and the question with it."""
    import types

    from phoneshell import quickshade
    from kiteshell.quick import agent_reply
    typed, asked, replies = ["", "12a", "123456"], [], []

    def answer(accepted, text=""):
        reply = agent_reply("passkey", accepted, text)
        replies.append(reply)
        return reply is not None or not accepted
    monkeypatch.setattr(quickshade.km, "ask_text", lambda _w, _title, detail, **_more: asked.append(detail) or typed.pop(0))
    page = types.SimpleNamespace(shade=None, blue=types.SimpleNamespace(answer=answer))
    quickshade.BluetoothPage.ask(page, {"kind": "passkey", "title": "Keyboard", "detail": "Type its code.", "ok": "Pair"})
    assert asked[0] == "Type its code." and "not a number" in asked[1] and len(asked) == 3
    assert replies[-1] == ("(u)", (123456,))
    typed[:] = [None]                           # put away: said once, and that is all
    quickshade.BluetoothPage.ask(page, {"kind": "passkey", "title": "Keyboard", "detail": "Type its code.", "ok": "Pair"})
    assert replies[-1] is None and len(asked) == 4
