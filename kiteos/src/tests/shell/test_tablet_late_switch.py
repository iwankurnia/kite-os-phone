"""A tablet-mode switch that appears after the shell started (owner,
2026-12-09: on the Fujitsu, intel-hid adds "Intel HID switches" only when the
keyboard is first detached, so tablet mode and the on-screen keyboard never
came). No screen, no devices: fakes stand in."""
import os
import sys
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell import tablet  # noqa: E402


class IO:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a: self.calls.append((name,) + a)


def part_with(policy):
    unwatched = []
    part = SimpleNamespace(policy=policy, watcher=None, keyboard_unwatch=unwatched.append)
    part.switch_appeared = lambda paths: tablet.Part.switch_appeared(part, paths)
    return part, unwatched


def test_a_late_switch_becomes_the_source_and_tablet_mode_follows_it(monkeypatch):
    class Watcher:
        def __init__(self, paths, on_state):
            self.paths, self.on_state = paths, on_state

        def start(self):
            return True                                    # detached right now
    monkeypatch.setattr(tablet, "SwitchWatcher", Watcher)
    io = IO()
    policy = tablet.Policy(io, True, True)                 # chassis fallback: a source already
    part, unwatched = part_with(policy)
    assert part.switch_appeared(["/dev/input/event6"]) is True
    assert policy.tablet and ("osk", True) in io.calls     # the on-screen keyboard comes
    assert unwatched == [policy.set_tablet]                # the keyboard fallback is let go
    assert part.watcher.paths == ["/dev/input/event6"]


def test_a_switch_not_readable_yet_is_tried_again(monkeypatch):
    class Watcher:
        def __init__(self, paths, on_state):
            pass

        def start(self):
            return None                                    # udev has not opened it to us yet
    monkeypatch.setattr(tablet, "SwitchWatcher", Watcher)
    policy = tablet.Policy(IO(), True, True)
    part, unwatched = part_with(policy)
    assert part.switch_appeared(["/dev/input/event6"]) is False
    assert not policy.tablet and unwatched == [] and part.watcher is None


def test_the_scan_stops_once_a_switch_is_taken(monkeypatch):
    found, taken = [[], ["/dev/input/event6"], ["/dev/input/event6"]], []
    monkeypatch.setattr(tablet, "switch_devices", lambda root=None: found.pop(0))
    answers = [False, True]
    scan = tablet.SwitchScan(lambda paths: taken.append(paths) or answers.pop(0))
    stopped = []
    scan.stop = lambda: stopped.append(True)
    scan.look()                                            # no switch yet
    assert taken == [] and not stopped
    scan.look()                                            # one, not readable yet
    assert taken == [["/dev/input/event6"]] and not stopped
    scan.look()                                            # taken: the watch ends
    assert len(taken) == 2 and stopped == [True]
