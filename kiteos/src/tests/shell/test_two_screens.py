"""A second screen: never a computer without a picture (kiteshell/lid.py), the
arranging that Settings and Super+P share (kitesettings/arrange.py, randr.py)
and Super+P's card (kiteshell/project.py), against a model of the compositor
(screens_model.py). Most cases are from the audit of 2026-12-23."""
import importlib.machinery
import importlib.util
import multiprocessing
import os
import random
import sys

import pytest

pytest.importorskip("gi")

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))
sys.path.insert(0, HERE)

try:
    from kitesettings import arrange, randr
    from kiteshell import lid, project
    from screens_model import DELL, EPSON, MSI, World
except (ImportError, ValueError) as e:
    pytest.skip(str(e), allow_module_level=True)

BOTH = {"eDP-1": {}, "HDMI-A-1": MSI}
CHOICES = [c[0] for c in project.CHOICES]
PICTURES = {"first-only": ["eDP-1"], "second-only": ["HDMI-A-1"]}


@pytest.fixture
def computer(tmp_path, monkeypatch):
    def make(screens=BOTH, **how):
        w = World(tmp_path, monkeypatch, screens, **how)
        w.sign_in()
        w.dark.clear()
        w.writes = 0
        return w
    return make


# ------------------------------------------------ never without a picture --
def test_only_the_second_screen_and_its_cable_is_pulled(computer):
    w = computer()
    w.choose("second-only")
    assert w.seen() == ["HDMI-A-1"]
    w.unplug("HDMI-A-1")
    assert w.seen() == ["eDP-1"]
    w.plug("DP-3", MSI)                                     # the same screen, another connector
    assert w.seen() == ["DP-3"]
    w.unplug("DP-3")
    w.plug("HDMI-A-1", EPSON)                               # another screen: nobody chose that one alone
    assert w.seen() == ["HDMI-A-1", "eDP-1"] and not w.overlap()
    w.unplug("HDMI-A-1")
    w.plug("HDMI-A-1", MSI)                                 # and at the first one's desk it is as it was there
    assert w.seen() == ["HDMI-A-1"]


def test_the_laptop_showed_the_other_screens_picture(computer):
    w = computer()
    w.set(("output:eDP-1", "mode"), "mirror HDMI-A-1")      # as Settings could do before 2026.12.13
    w.rest()
    w.unplug("HDMI-A-1")
    assert w.seen() == ["eDP-1"]
    w.plug("DP-3", MSI)
    assert w.modes() == {"eDP-1": "mirror DP-3"} and w.seen() == ["DP-3", "eDP-1"]


def test_the_built_in_screen_gets_the_mode_it_had(computer):
    w = computer()
    w.set(("output:eDP-1", "mode"), "1920x1200@120000")
    w.choose("second-only")
    w.unplug("HDMI-A-1")
    assert w.modes() == {"eDP-1": "1920x1200@120000"}


def test_a_choice_made_meanwhile_stands(computer):
    w = computer()
    w.choose("second-only")
    w.unplug("HDMI-A-1")
    w.set(("output:eDP-1", "mode"), "1280x800")
    w.plug("HDMI-A-1", MSI)
    assert w.modes() == {"eDP-1": "1280x800"} and w.seen() == ["HDMI-A-1", "eDP-1"]


def test_signing_in_without_the_screen_and_with_it_again(computer):
    w = computer()
    w.choose("second-only")
    w.sign_out()
    w.unplug("HDMI-A-1", rest=False)
    w.sign_in()
    assert w.seen() == ["eDP-1"]
    w.sign_out()
    w.plug("HDMI-A-1", MSI, rest=False)
    w.sign_in()
    assert w.seen() == ["HDMI-A-1"]                         # the choice outlives the session


def test_a_computer_without_a_built_in_screen(computer):
    w = computer({"DP-1": MSI, "DP-2": DELL})
    w.set(("output:DP-1", "mode"), "off")
    w.rest()
    w.unplug("DP-2")
    assert w.seen() == ["DP-1"]


@pytest.mark.parametrize("command", ["--json", "list", "unset"])
def test_one_failed_command_does_not_leave_it_dark(computer, command):
    w = computer()
    w.choose("second-only")
    w.fail = [command]
    w.unplug("HDMI-A-1")
    assert w.seen() == ["eDP-1"] and not w.fail


@pytest.mark.parametrize("command", ["--json", "list", "set", "unset"])
@pytest.mark.parametrize("start", ["extend", "mirror"])
def test_one_failed_command_at_the_lid(computer, start, command):
    """The note went before the command: the laptop stayed dark, lid open."""
    for closing in (True, False):
        w = computer()
        w.choose(start)
        if closing:
            w.fail = [command]
        w.lid(True)
        assert w.seen() == ["HDMI-A-1"]
        if not closing:
            w.fail = [command]
        w.lid(False)
        assert w.seen() == ["HDMI-A-1", "eDP-1"] and w.card()["now"] == start, closing


def test_a_failed_put_back_is_tried_again(computer):
    w = computer()
    w.choose("second-only")
    w.unplug("HDMI-A-1")
    w.fail = ["set"]
    w.plug("HDMI-A-1", MSI)
    assert w.seen() == ["HDMI-A-1"]


def test_a_monitor_that_comes_back_and_will_not_light_up(computer):
    """Bad cable, a dock without the bandwidth: the laptop stays on."""
    w = computer()
    w.choose("second-only")
    w.unplug("HDMI-A-1")
    w.broken = {"HDMI-A-1"}
    w.plug("HDMI-A-1", MSI)
    assert w.seen() == ["eDP-1"]
    w.sign_in()
    assert w.seen() == ["eDP-1"]


def test_signing_in_to_a_monitor_that_will_not_light_up(computer):
    w = computer()
    w.choose("second-only")
    w.broken = {"HDMI-A-1"}
    w.sign_in()
    assert w.seen() == ["eDP-1"]
    w.writes = 0
    w.rest(60000)
    assert w.writes == 0                                    # and that is that


def test_notes_that_cannot_be_written(computer, monkeypatch):
    w = computer()
    w.choose("second-only")

    def refuse(_data, _path=None):
        raise PermissionError("not yours")
    monkeypatch.setattr(lid, "write_state", refuse)
    w.unplug("HDMI-A-1")
    assert w.seen() == ["eDP-1"]


def test_a_monitor_that_drops_off_its_cable_when_it_sleeps(computer):
    """The laptop's screen need not shine in an empty room."""
    w = computer()
    w.choose("second-only")
    w.idle()
    w.unplug("HDMI-A-1")
    assert w.modes().get("eDP-1") != "off" and w.seen() == []
    w.wake()
    assert w.seen() == ["eDP-1"]


def test_somebody_back_before_it_is_darkened_again(computer):
    w = computer()
    w.choose("second-only")
    w.idle()
    w.unplug("HDMI-A-1", rest=False)
    w.run_until(w.now + 1200)
    w.power = "active"
    w.rest()
    assert w.seen() == ["eDP-1"]


def test_the_lid_closed_in_the_dark_counts_when_the_screens_are_lit(computer):
    """Woken from another keyboard, the closed screen stayed in the desktop."""
    w = computer()
    w.idle()
    w.lid(True)
    assert w.seen() == []
    w.wake()
    assert w.seen() == ["HDMI-A-1"]
    w.lid(False)
    assert w.seen() == ["HDMI-A-1", "eDP-1"]


@pytest.mark.parametrize("before", ("extend", "mirror"))
def test_second_screen_only_chosen_in_settings_under_the_closed_lid_stays(computer, before):
    w = computer()
    w.choose(before)
    w.lid(True)
    card = w.card()
    shown = arrange.behind_the_lid(card["pair"], card["settings"], lid.read_state())
    assert project.current(*shown) == before                # the page shows what counts when the lid opens
    back = arrange.apply(*arrange.plan(*card["pair"], "second-only", card["settings"]))
    w.rest()
    assert w.seen() == ["HDMI-A-1"]
    w.lid(False)
    assert w.seen() == ["HDMI-A-1"] and w.card()["now"] == "second-only"
    w.lid(True)
    arrange.apply(back)                                     # Go back
    w.lid(False)
    assert w.seen() == ["HDMI-A-1", "eDP-1"] and w.card()["now"] == before


def test_screens_darkened_by_the_idle_timer_are_left_alone(computer):
    w = computer()
    w.choose("second-only")
    modes = w.modes()
    w.idle()
    w.part.changed()                                        # any monitor event
    w.rest()
    assert w.modes() == modes and w.seen() == []
    w.lid(True)
    assert w.modes() == modes
    w.wake()
    w.lid(False)
    assert w.seen() == ["HDMI-A-1"]


def test_one_screen_costs_one_question(computer):
    w = computer({"eDP-1": {}})
    w.asked.clear()
    w.part.changed()
    w.rest()
    assert w.asked == ["wlr-randr --json"]


def test_it_rests_when_changes_do_not_help(computer, monkeypatch):
    """However wrong the picture it gets, a few changes and then a pause."""
    w = computer()
    monkeypatch.setattr(lid.Look, "decide", lambda s: (s.changes.append(("eDP-1", "mode", "off" if w.writes % 2 else None)),
                                                       s)[1])
    w.part.changed()
    w.rest(30000)
    assert w.writes <= 4 * lid.BUSY


def test_a_broken_note_is_no_harm(computer):
    for text in ('{"name": "eDP-1", "had": 5, "on": true, "screens": 7}', '{"name": "eDP-1", "copies": 5, "had": "off"}',
                 '{"name": "eDP-1"}', '{"name": "eDP-1", "on": true}', '{"name": 7}', "[]", "{", '{"name": "gone", "on": true}'):
        w = computer()
        for path in (lid.STATE, lid.ONLY):
            with open(path, "w") as f:
                f.write(text)
        w.sign_in()
        w.choose("second-only")
        w.unplug("HDMI-A-1")
        assert w.seen() == ["eDP-1"], text


# ---------------------------------------------------------------- the lid --
def test_the_lid_with_both_screens_on(computer):
    w = computer()
    w.set(("output:eDP-1", "mode"), "1920x1200@120000")
    w.lid(True)
    assert w.modes()["eDP-1"] == "off" and w.seen() == ["HDMI-A-1"]
    w.lid(False)
    assert w.modes() == {"eDP-1": "1920x1200@120000"} and w.seen() == ["HDMI-A-1", "eDP-1"]
    w.lid(True)
    w.unplug("HDMI-A-1")
    w.lid(False)
    assert w.seen() == ["eDP-1"]


def test_duplicate_and_the_lid_closed(computer):
    """The copy got dark with the screen it copied: on and off without end."""
    w = computer()
    w.choose("mirror")
    w.dark.clear()
    w.writes = 0
    w.lid(True)
    assert w.seen() == ["HDMI-A-1"] and w.dark == [] and w.writes == 2
    w.lid(False)
    assert w.card()["now"] == "mirror" and w.seen() == ["HDMI-A-1", "eDP-1"]


@pytest.mark.parametrize("choice", ["extend", "mirror", "second-only"])
def test_choosing_with_the_lid_closed_counts_when_it_opens(computer, choice):
    w = computer()
    w.set(("output:eDP-1", "mode"), "1920x1200@120000")
    w.choose("mirror" if choice == "extend" else "extend")
    w.lid(True)
    assert w.card()["closed"] and w.card()["now"] != "second-only"      # the lid is not a choice
    w.choose(choice)
    assert w.seen() == ["HDMI-A-1"]
    w.lid(False)
    assert w.card()["now"] == choice
    w.choose("extend")
    assert w.modes().get("eDP-1") == "1920x1200@120000"


def test_duplicate_left_in_the_meeting_room(computer):
    w = computer()
    w.choose("mirror")
    w.lid(True)
    w.unplug("HDMI-A-1")
    w.lid(False)
    assert w.seen() == ["eDP-1"]
    w.plug("HDMI-A-1", MSI)
    assert w.card()["now"] == "mirror"


def test_second_only_chosen_under_the_lid_and_the_cable_pulled(computer):
    w = computer()
    w.lid(True)
    w.choose("second-only")
    w.unplug("HDMI-A-1")
    w.lid(False)
    assert w.seen() == ["eDP-1"]
    w.plug("HDMI-A-1", MSI)
    assert w.seen() == ["HDMI-A-1"]


def test_pc_screen_only_from_a_card_older_than_the_closed_lid(computer):
    w = computer()
    card = w.card()
    w.lid(True)
    assert project.use(card, "first-only") is None and w.seen() == ["HDMI-A-1"]


# ------------------------------------------------------------ arranging --
def test_the_built_in_screen_is_the_first_however_they_are_listed(computer):
    w = computer()
    assert [o["name"] for o in randr.read_outputs()] == ["HDMI-A-1", "eDP-1"]
    first, second = w.card()["pair"]
    assert (first["name"], second["name"]) == ("eDP-1", "HDMI-A-1")
    assert arrange.pair([first]) is None
    assert arrange.pair([first, second], skip={"HDMI-A-1": "TV"}) is None


def settled(w):
    """What was chosen. Places count while both show their own picture; two
    that are lit for a moment only have theirs written down too."""
    conf = {k: v for k, v in w.conf.items() if k[1] != "position" or len(w.boxes()) > 1}
    return conf, w.off, w.seen_sides


def test_every_choice_from_every_other_one_and_back(computer):
    """Duplicate, then Second screen only, used to leave both dark. At no
    moment is there no picture, however slow the commands are."""
    for ms in (30, 250):
        w = computer(cmd_ms=ms)
        for start in CHOICES:
            for choice in CHOICES:
                w.choose(start)
                old, seen = settled(w), w.seen()
                w.dark.clear()
                before = w.choose(choice)
                assert w.card()["now"] == choice, (start, choice)
                assert w.seen() == PICTURES.get(choice, ["HDMI-A-1", "eDP-1"]) and not w.overlap(), (start, choice)
                if before:
                    project.go_back(before)
                    w.rest()
                    assert w.seen() == seen and settled(w) == old, (start, choice)
                assert w.dark == [], (start, choice)


def test_duplicate_makes_the_monitor_the_copy(computer):
    w = computer()
    w.choose("mirror")
    assert w.modes() == {"HDMI-A-1": "mirror eDP-1"}


def test_out_of_a_duplicate_made_the_other_way_round(computer):
    w = computer()
    w.set(("output:eDP-1", "mode"), "mirror HDMI-A-1")
    assert w.card()["now"] == "mirror"
    w.choose("extend")
    assert w.card()["now"] == "extend" and w.modes() == {}


def test_extend_goes_back_to_the_side_it_was_on(computer):
    w = computer()
    first, second = w.card()["pair"]
    arrange.apply(*arrange.plan(first, second, "left", {}))
    assert w.where() == "left" and w.boxes()["eDP-1"][:2] == (1920, 0)
    for choice in ("second-only", "extend", "mirror", "extend", "first-only", "extend"):
        w.choose(choice)
    assert w.where() == "left" and w.boxes()["eDP-1"][:2] == (1920, 0)


def test_no_answer_is_not_a_choice_to_come_back_to(computer):
    w = computer()
    before = w.choose("second-only", rest=False)
    w.unplug("HDMI-A-1")
    project.go_back(before)
    w.rest()
    w.plug("HDMI-A-1", MSI)
    assert w.seen() == ["HDMI-A-1", "eDP-1"]


def test_another_scale_away_from_the_desk_ends_no_choice(computer):
    w = computer()
    w.choose("second-only")
    w.unplug("HDMI-A-1")
    arrange.apply({"output:eDP-1": {"scale": "1.5"}})       # Settings > Display
    w.plug("HDMI-A-1", MSI)
    assert w.seen() == ["HDMI-A-1"]


@pytest.mark.parametrize("ms", [40, 350])
@pytest.mark.parametrize("event", ["lid", "cable", "cable out and in", "look"])
def test_something_happens_in_the_middle_of_a_change(computer, event, ms):
    """Before every other command of every choice, and going back after it."""
    def happen(w):
        if event == "lid":
            w.lid(True, rest=False)
        elif event == "look":
            w.part.changed()
        else:
            w.unplug("HDMI-A-1", rest=False)
            if event != "cable":
                w.run_until(w.now + 700)
                w.plug("HDMI-A-1", MSI, rest=False)
    for start in ("extend", "mirror", "second-only"):
        for choice in CHOICES:
            for at in range(1, 26, 2):
                w = computer(cmd_ms=ms)
                w.choose(start)
                w.inject = (at, lambda w=w: happen(w))
                before = w.choose(choice, rest=False)
                if before and at % 4 == 1:
                    project.go_back(before)
                w.inject = None
                w.rest(30000)
                writes = w.writes
                w.rest(30000)
                where = (start, choice, at, w.modes())
                assert w.seen() or (w.closed and w.lit("eDP-1")), where
                assert w.writes == writes and not w.overlap(), where
                if w.closed:
                    w.lid(False)
                    assert w.seen(), where


def test_a_card_for_screens_that_are_gone_does_nothing(computer):
    w = computer()
    card = w.card()
    w.unplug("HDMI-A-1")
    w.writes = 0
    assert project.use(card, "second-only") is None and w.seen() == ["eDP-1"]
    w.plug("DP-9", DELL)
    w.writes = 0
    assert project.use(card, "second-only") is None and w.writes == 0


# ------------------------------------------------- where the second one is --
def test_the_four_places_touch_whatever_the_sizes():
    sizes = [(1536, 960), (1920, 1080), (1366, 768), (1092, 614), (1080, 1920), (2560, 1440), (1097, 617), (640, 480)]
    for one in sizes:
        for two in sizes:
            for side in randr.SIDES:
                (ax, ay), (bx, by) = randr.places(one, two, side)
                a, b = (ax, ay) + one, (bx, by) + two
                assert min(ax, ay, bx, by) == 0 and randr.side_of(a, b) == side and not randr.overlap(a, b)
                if side in ("above", "below"):              # in the middle, to a pixel
                    assert abs((ax + one[0] / 2.0) - (bx + two[0] / 2.0)) <= 1
                else:                                       # at the top
                    assert ay == by == 0


def test_a_gap_or_a_corner_is_not_touching():
    a = (0, 0, 100, 100)
    assert randr.side_of(a, (100, 0, 50, 50)) == "right" and randr.side_of(a, (101, 0, 50, 50)) is None
    assert randr.side_of(a, (100, 100, 50, 50)) is None and randr.side_of(a, (50, 50, 100, 100)) is None
    assert randr.side_of(a, (0, 100, 50, 50)) == "below" and randr.side_of(a, (0, -50, 50, 50)) == "above"


@pytest.mark.parametrize("pixels, scale, turned, size", [
    ((1366, 768), 1.25, "normal", (1092, 614)),             # rounded, the next screen was a pixel too far
    ((2560, 1440), 1.5, "normal", (1706, 960)), ((1920, 1200), 1.25, "normal", (1536, 960)),
    ((1920, 1080), 1.75, "90", (617, 1097)), ((3840, 2160), 1.2, "normal", (3199, 1799))])       # 1.2 is a little more in single precision
def test_sizes_are_the_compositors(pixels, scale, turned, size):
    out = dict(randr._output("DP-1"), scale=scale, transform=turned, modes=[
        {"width": pixels[0], "height": pixels[1], "refresh": 60.0, "preferred": True, "current": True}])
    assert randr.logical_size(out) == size


@pytest.mark.parametrize("side", randr.SIDES)
def test_the_side_chosen_stays(computer, side):
    w = computer()
    w.choose(side)
    assert w.where() == side and w.card()["now"] == "extend"
    for choice in ("mirror", "extend", "second-only", "extend", "first-only", "extend"):
        w.choose(choice)
    assert w.where() == side
    w.unplug("HDMI-A-1")
    w.plug("DP-3", MSI)                                     # another connector
    assert w.where() == side
    w.lid(True)
    w.lid(False)
    assert w.where() == side
    w.sign_in()
    assert w.where() == side and not w.overlap()


def test_every_screen_has_its_own_side(computer):
    w = computer()
    w.choose("above")
    w.unplug("HDMI-A-1")
    w.plug("DP-2", DELL)                                    # not seen yet: the side chosen last
    assert w.where() == "above"
    w.choose("left")
    w.unplug("DP-2")
    w.plug("HDMI-A-1", MSI)
    assert w.where() == "above"
    w.unplug("HDMI-A-1")
    w.plug("DP-1", DELL)
    assert w.where() == "left"


@pytest.mark.parametrize("side", randr.SIDES)
def test_another_size_and_they_still_touch(computer, side):
    w = computer()
    w.choose(side)
    for name, size in (("eDP-1", (960, 1536)), ("HDMI-A-1", (1097, 617)), ("eDP-1", (1920, 1200)), ("HDMI-A-1", (1080, 1920))):
        w.resize(name, size)
        assert w.where() == side and not w.overlap(), (name, size)


def test_going_back_from_another_side(computer):
    w = computer()
    w.choose("left")
    old = (w.conf.copy(), w.seen_sides)
    before = w.choose("below", rest=False)
    project.go_back(before)
    w.rest()
    assert (w.conf, w.seen_sides) == old and w.where() == "left"


def test_a_place_made_by_hand_on_the_chosen_side_is_left(computer):
    w = computer()
    w.choose("right")
    w.set(("output:HDMI-A-1", "position"), "1536,300")
    w.writes = 0
    w.part.changed()
    w.rest()
    assert w.writes == 0 and w.boxes()["HDMI-A-1"][:2] == (1536, 300)


def places_of(w):
    return {n: b[:2] for n, b in w.boxes().items()}


@pytest.mark.parametrize("side", ("above", "right"))
def test_a_third_screen_does_not_take_the_second_ones_place(computer, side):
    w = computer()
    w.choose(side)
    before = places_of(w)
    w.plug("DP-1", DELL)                                    # an earlier name than HDMI-A-1
    assert {n: p for n, p in places_of(w).items() if n != "DP-1"} == before
    assert not w.overlap() and not w.apart()
    assert [o["name"] for o in w.card()["pair"]] == ["eDP-1", "HDMI-A-1"]


def test_three_screens_nobody_arranged_stay(computer):
    w = computer()
    w.plug("DP-1", DELL)
    w.writes = 0
    before = places_of(w)
    w.part.changed()
    w.rest()
    w.sign_in()
    assert places_of(w) == before and w.writes == 0


def test_the_first_of_three_shrinks_and_the_others_follow(computer):
    w = computer()
    w.plug("DP-1", DELL)
    w.set(("output:eDP-1", "position"), "0,0")
    w.set(("output:HDMI-A-1", "position"), "1536,0")
    w.resize("eDP-1", (1097, 617))
    assert places_of(w) == {"eDP-1": (0, 0), "HDMI-A-1": (1097, 0), "DP-1": (3017, 0)}


def test_the_lid_moves_no_other_screen(computer):
    w = computer()
    w.choose("above")
    w.plug("DP-1", DELL)
    before = places_of(w)
    w.lid(True)
    assert places_of(w) == {n: p for n, p in before.items() if n != "eDP-1"}
    w.lid(False)
    assert places_of(w) == before


def test_an_old_gap_of_a_pixel_is_closed_on_the_side_it_is_on(computer):
    """Sizes were rounded up before 2026.12.13; `screen_side` may say another side."""
    w = computer()
    w.size["HDMI-A-1"] = (1706, 960)
    for places, side in ((("0,960", "0,-1"), "above"), (("1707,0", "0,0"), "left"), (("0,0", "1537,0"), "right")):
        w.conf[("kite-shell", "screen_side")] = "below"
        w.conf[("output:eDP-1", "position")], w.conf[("output:HDMI-A-1", "position")] = places
        w.sign_in()
        assert w.where() == side and not w.apart(), places


def test_a_place_made_by_hand_outlives_another_setting_and_going_back(computer):
    w = computer()
    w.choose("right")
    hand = {"eDP-1": (0, 0), "HDMI-A-1": (1536, 300)}
    w.set(("output:HDMI-A-1", "position"), "1536,300")

    def change(section, key, value, size=None):
        card = w.card()
        if size:
            w.size[section[7:]] = size
        return arrange.apply({section: {key: value}}, arrange.together(*card["pair"], card["settings"]))
    change("output:HDMI-A-1", "mode", "1920x1080@50000")    # another refresh rate
    w.rest()
    assert places_of(w) == hand
    before = change("output:eDP-1", "scale", "1.00", (1920, 1200))
    w.rest()
    assert w.where() == "right" and not w.apart()
    w.size["eDP-1"] = (1536, 960)
    arrange.apply(before)
    w.rest()
    assert places_of(w) == hand


def test_two_monitors_without_a_built_in_screen(computer):
    w = computer(screens={"DP-1": DELL, "DP-2": MSI})
    before = places_of(w)
    w.part.changed()
    w.rest()
    assert places_of(w) == before                           # nothing chosen: as the compositor has them
    w.choose("left")
    msi = w.where()
    assert msi == "left"
    w.unplug("DP-1")
    w.unplug("DP-2")
    w.plug("DP-1", MSI)                                     # the cables swapped
    w.plug("DP-2", DELL)
    boxes = w.boxes()
    assert randr.side_of(boxes["DP-2"], boxes["DP-1"]) == "left" and w.where() == "left"


def test_an_edge_that_leads_to_a_screen_below():
    from kiteshell import autohide, screens
    top, below = (0, 0, 1920, 1080), (192, 1080, 1536, 960)
    assert screens.leads_down(top, [top, below]) and not screens.leads_down(below, [top, below])
    assert not screens.leads_down(top, [top, (1920, 0, 1536, 960), (1920, 1080, 100, 100)])
    assert autohide.strip(False) == autohide.TRIGGER < autohide.strip(True)


def test_a_cast_screen_is_put_beside_the_others_again(monkeypatch):
    asked = []
    monkeypatch.setattr(lid, "run", lambda cmd: asked.append(cmd) or (0, ""))
    def screens(*boxes):
        return [{"name": n, "enabled": True, "screen": n, "box": b} for n, b in boxes]
    lid.place_cast(screens(("eDP-1", (0, 0, 1536, 960)), ("HEADLESS-1", (1536, 0, 1920, 1080))), {"HEADLESS-1"})
    assert asked == []                                      # it touches
    for box in ((1920, 0, 1920, 1080), (900, 0, 1920, 1080)):          # apart after a turn; on top
        lid.place_cast(screens(("eDP-1", (0, 1080, 960, 1536)), ("HDMI-A-1", (0, 0, 1366, 1080)),
                               ("HEADLESS-1", box)), {"HEADLESS-1"})
        assert asked.pop() == ["wlr-randr", "--output", "HEADLESS-1", "--pos", "1366,0"] and not asked
    lid.place_cast(screens(("HEADLESS-1", (1920, 0, 1920, 1080))), {"HEADLESS-1"})
    assert asked == []                                      # second screen only: it is alone


def test_super_p_goes_to_the_cast_page_while_casting(monkeypatch):
    """Casting without a cable: its own four choices are there."""
    from kiteshell import castui
    opened, casting = [], type("Model", (), {"casting": True})
    monkeypatch.setattr(castui, "controller", lambda: type("C", (), {"model": casting}))
    monkeypatch.setattr(castui, "open_page", opened.append)
    part = project.Project("the shell")
    part.show({"pair": None, "settings": {}, "now": None, "closed": False, "more": False})
    assert opened == ["the shell"] and part.dialog is None


def test_a_cast_screen_is_beside_the_rightmost_one():
    from kiteshell.cast import screens as cast
    def out(name, x, y, w, h):
        return dict(randr._output(name), enabled=True, position=(x, y), scale=1.0, modes=[
            {"width": w, "height": h, "refresh": 60.0, "preferred": True, "current": True}])
    for outs in ([out("a", 277, 0, 1366, 768), out("b", 0, 768, 1920, 1080)], [out("a", 0, 0, 1920, 1200)],
                 [out("a", 0, 0, 2560, 1440), out("b", 512, 1440, 1536, 960)]):
        x, y = cast.place_beside(outs)
        boxes = [randr.box(o) for o in outs]
        assert "right" in [randr.side_of(b, (x, y, 1920, 1080)) for b in boxes]
        assert not any(randr.overlap(b, (x, y, 1920, 1080)) for b in boxes)
    assert cast.place_beside([]) == (0, 0)


# --------------------------------------------- docks, casts, three screens --
@pytest.mark.parametrize("order", [("DP-1", "DP-2"), ("DP-2", "DP-1")])
def test_a_dock_with_two_screens_that_come_one_after_the_other(computer, order):
    w = computer({"eDP-1": {}, "DP-1": MSI, "DP-2": DELL})
    w.set(("output:eDP-1", "mode"), "off")
    w.rest()
    w.unplug("DP-1", rest=False)
    w.unplug("DP-2")
    assert w.seen() == ["eDP-1"]
    for name in order:
        w.plug(name, {"DP-1": MSI, "DP-2": DELL}[name], rest=False)
        w.rest(900)
    w.rest()
    assert w.seen() == ["DP-1", "DP-2"] and not w.overlap()


def test_a_cast_is_no_screen_to_count_on(computer):
    w = computer()
    w.choose("second-only")
    w.plug("HEADLESS-1", {})
    w.unplug("HDMI-A-1")
    assert "eDP-1" in w.seen()                              # not only the cast
    w.unplug("HEADLESS-1")
    w.plug("HDMI-A-1", MSI)
    assert w.seen() == ["HDMI-A-1"]                         # and it forgets nothing


def test_a_saved_duplicate_on_the_connector_it_comes_back_on(computer):
    w = computer()
    w.choose("mirror")
    w.unplug("HDMI-A-1")
    w.plug("DP-1", MSI)
    w.choose("second-only")
    w.unplug("DP-1")
    w.writes = 0
    w.plug("HDMI-A-1", MSI)
    w.sign_in()
    w.rest(30000)
    assert w.seen() and w.writes < 6


@pytest.mark.parametrize("seeds", [range(i, i + 40) for i in range(0, 240, 40)], ids=lambda r: "seeds %d on" % r[0])
def test_whatever_is_plugged_chosen_closed_and_signed_in(computer, seeds):
    """At rest there is a picture, nothing overlaps and nothing goes on
    changing. (Lid closed and no other screen, or one that "PC screen only"
    switched off: the picture is there when the lid opens.)"""
    for seed in seeds:
        r = random.Random(seed)
        builtin = r.random() < 0.8
        w = computer({"eDP-1": {}} if builtin else {"DP-9": DELL}, cmd_ms=r.choice((20, 60, 250)))
        trail = []
        for _ in range(14):
            if r.random() < 0.15:
                w.fail = [r.choice(("--json", "list", "set", "unset"))]
            others = [n for n in w.plugged if n != "eDP-1"]
            can = ["sign in"] + ["plug"] * 3 * (len(others) < 3) + ["choose"] * 4 * (len(w.plugged) > 1)
            can += ["size"] + ["unplug"] * 2 * (len(w.plugged) > 1 and bool(others)) + ["lid"] * 2 * builtin
            step, rest = r.choice(can), r.random() < 0.7
            if step == "plug":
                name = r.choice([n for n in ("HDMI-A-1", "DP-1", "DP-2") if n not in w.plugged])
                w.plug(name, r.choice((MSI, DELL, EPSON)), rest)
            elif step == "unplug":
                name = r.choice(others)
                w.unplug(name, rest)
            elif step == "choose":
                name = r.choice(CHOICES + list(randr.SIDES))    # PC screen only does nothing with the lid closed
                w.choose(name, rest)
            elif step == "size":
                name = r.choice(list(w.plugged))
                w.resize(name, r.choice(((1536, 960), (960, 1536), (1097, 617), (2560, 1440))), rest)
            elif step == "lid":
                name = "open" if w.closed else "closed"
                w.lid(not w.closed, rest)
            else:
                name = ""
                w.sign_in()
            trail.append("%s %s%s" % (step, name, "" if rest else " (at once)"))
            if not rest:
                w.run_until(w.now + r.choice((50, 300, 500, 900)))
        w.rest(30000)
        writes = w.writes
        w.rest(30000)
        assert w.writes == writes, (seed, trail)
        assert w.seen() or (w.closed and w.lit("eDP-1")), (seed, trail, w.modes())
        assert not w.overlap() and not w.apart(), (seed, trail, w.conf)


# ----------------------------------------------------------- the countdown --
class Widget:
    """Any widget: remembers what a click does."""

    def __init__(self, *_a, **_k):
        self.clicked = None

    def connect(self, _signal, call):
        self.clicked = call

    def get_style_context(self):
        return self

    def __getattr__(self, _name):
        return lambda *_a, **_k: None


@pytest.fixture
def question(monkeypatch):
    """project.ask() with a stand-in card and clock."""
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib, Gtk
        from kiteshell import sysdialog
    except (ImportError, ValueError) as e:
        pytest.skip(str(e))
    timers, buttons, undone = {}, {}, []

    class Dialog:
        def __init__(self, *_a):
            self.on_cancel, self.open, self.focus = None, False, None

        def set_content(self, _box):
            pass

        def present(self, focus=None):
            self.open, self.focus = True, focus

        def is_open(self):
            return self.open

        def close(self):
            self.open = False

        def cancel(self):
            self.close()
            if self.on_cancel:
                self.on_cancel()

    def button(text, accent=False):
        buttons[text] = Widget()
        return buttons[text]

    def timer(_seconds, call):
        timers[len(timers) + 1] = call
        return len(timers)
    monkeypatch.setattr(sysdialog, "Dialog", Dialog)
    monkeypatch.setattr(sysdialog, "heading", lambda *_a: Widget())
    monkeypatch.setattr(sysdialog, "button", button)
    monkeypatch.setattr(Gtk, "Box", Widget)
    monkeypatch.setattr(Gtk, "Label", Widget)
    monkeypatch.setattr(GLib, "timeout_add_seconds", timer)
    monkeypatch.setattr(GLib, "source_remove", timers.pop)
    monkeypatch.setattr(project, "go_back", undone.append)
    part = project.Project(None)
    part.work = lambda job, done: (job(), setattr(part, "busy", False), done(None))
    part.ask({"before": {}})

    def seconds(n):
        for _ in range(n):
            for ident, call in list(timers.items()):
                if not call():
                    timers.pop(ident, None)
    return part, buttons, undone, timers, seconds


def test_no_answer_goes_back_once(question):
    part, buttons, undone, timers, seconds = question
    assert part.dialog.focus is buttons["Go back"]          # Enter alone does not keep it
    seconds(project.KEEP_S - 1)
    part.pressed()                                          # Super+P meanwhile: nothing
    assert part.dialog.is_open() and not undone
    seconds(30)
    assert undone == [{"before": {}}] and not timers and not part.dialog.is_open() and not part.busy


@pytest.mark.parametrize("how, back", [("Keep", 0), ("Go back", 1), ("the screen goes", 1), ("the shell stops", 0)])
def test_every_answer_ends_the_countdown(question, monkeypatch, how, back):
    part, buttons, undone, timers, seconds = question
    if how == "the screen goes":
        part.dialog.cancel()
    elif how == "the shell stops":
        monkeypatch.setattr(project, "_part", part)
        project.stop(None)
    else:
        buttons[how].clicked()
    seconds(30)
    assert len(undone) == back and not timers and not part.dialog.is_open()


# ----------------------------------------------------------- Super+P itself --
def test_super_p_goes_round_the_choices():
    assert [project.next_choice(n) for n in CHOICES] == CHOICES[1:] + CHOICES[:1]
    assert project.next_choice(None) == "first-only"
    assert project.next_choice("second-only", CHOICES[1:]) == "mirror"      # the lid is closed


def test_screens_that_cannot_be_read_are_not_one_screen(computer, monkeypatch):
    computer()
    monkeypatch.setattr(randr, "read_outputs", lambda: [])
    with pytest.raises(RuntimeError):
        project.look()


def test_super_p_and_the_keyboards_own_key_are_bound_once():
    with open(os.path.join(PKG, "usr", "share", "kite", "shell", "wayfire.ini"), encoding="utf-8") as f:
        ini = f.read()
    assert "binding_project = <super> KEY_P\ncommand_project = kite-shell-action project\n" in ini
    assert "binding_project_key = KEY_SWITCHVIDEOMODE\ncommand_project_key = kite-shell-action project\n" in ini
    assert ini.count("<super> KEY_P\n") == 1
    with open(os.path.join(PKG, "usr", "lib", "kite", "shell", "kiteshell", "app.py"), encoding="utf-8") as f:
        assert '"project",' in f.read()


def test_the_icons_are_in_the_theme():
    theme = os.path.join(PKG, "usr", "share", "icons", "KiteOS")
    have = {f for _d, _s, files in os.walk(theme) for f in files}
    for _choice, icon, _label in project.CHOICES:
        assert icon + ".svg" in have


# ------------------------------------------------- settings at the same time --
def config_tool():
    path = os.path.join(PKG, "usr", "bin", "kite-shell-config")
    loader = importlib.machinery.SourceFileLoader("kite_shell_config_at_once", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def write_some(start, name):
    tool = config_tool()
    start.wait()
    for i in range(40):                                 # a key of its own each time: a lost one stays lost
        tool.main(["set", "output:%s" % name, "key%d" % i, "1"])
        tool.main(["get", "output:%s" % name, "key%d" % i])


def test_settings_written_at_the_same_time_are_all_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("KITE_SHELL_DATA", os.path.join(PKG, "usr", "share", "kite", "shell"))
    monkeypatch.setenv("KITE_SHELL_LIB", os.path.join(PKG, "usr", "lib", "kite", "shell"))
    ctx = multiprocessing.get_context("fork")
    start = ctx.Event()
    names = ["eDP-1", "HDMI-A-1", "DP-1"]
    parts = [ctx.Process(target=write_some, args=(start, n)) for n in names]
    for p in parts:
        p.start()
    start.set()
    for p in parts:
        p.join(60)
        assert p.exitcode == 0
    for file in ("shell.ini", "wayfire.ini"):
        with open(str(tmp_path / "kite" / file), encoding="utf-8") as f:
            text = f.read()
        assert text.count("\nkey") == len(names) * 40, file
