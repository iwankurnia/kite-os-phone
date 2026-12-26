"""The lock screen says "covered" (and kite-lock lets the computer sleep) only
once the compositor has locked AND every lock window has a frame on the
screen, or LIMIT seconds after "locked" (kitelock/covered.py)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kitelock import covered  # noqa: E402


def gate():
    said = []
    return covered.Covered(said.append), said


def test_locked_alone_is_not_covered():
    g, said = gate()
    g.add("eDP-1")
    g.locked()
    assert said == []


def test_a_drawn_frame_alone_is_not_covered():
    g, said = gate()
    g.add("eDP-1")
    g.presented("eDP-1")
    assert said == []


def test_locked_then_drawn():
    g, said = gate()
    g.add("eDP-1")
    g.locked()
    g.presented("eDP-1")
    assert said == ["drawn"]


def test_drawn_then_locked():
    g, said = gate()
    g.add("eDP-1")
    g.presented("eDP-1")
    g.locked()
    assert said == ["drawn"]


def test_every_monitor_must_be_drawn():
    g, said = gate()
    g.add("eDP-1")
    g.add("HDMI-A-1")
    g.locked()
    g.presented("eDP-1")
    assert said == []
    g.presented("HDMI-A-1")
    assert said == ["drawn"]


def test_an_unplugged_monitor_is_not_waited_for():
    g, said = gate()
    g.add("eDP-1")
    g.add("HDMI-A-1")
    g.locked()
    g.presented("eDP-1")
    g.forget("HDMI-A-1")
    assert said == ["drawn"]


def test_limit_after_locked_covers_a_dark_screen():
    g, said = gate()
    g.add("eDP-1")
    g.locked()
    g.expire()
    assert said == ["limit"]


def test_limit_before_locked_does_nothing():
    """The timer runs from "locked"; without it nothing is covered."""
    g, said = gate()
    g.add("eDP-1")
    g.expire()
    assert said == []


def test_said_once_only():
    g, said = gate()
    g.add("eDP-1")
    g.locked()
    g.presented("eDP-1")
    g.expire()
    g.presented("eDP-1")
    g.locked()
    assert said == ["drawn"]


def test_a_monitor_plugged_in_after_covered_changes_nothing():
    g, said = gate()
    g.add("eDP-1")
    g.locked()
    g.presented("eDP-1")
    g.add("HDMI-A-1")
    g.check()
    assert said == ["drawn"]
    assert g.waiting == set()


def test_no_monitor_at_all_is_covered_at_locked():
    g, said = gate()
    g.locked()
    assert said == ["drawn"]


def test_limit_is_short():
    """swayidle holds sleep up while it waits; logind allows 5 s in all."""
    assert 0 < covered.LIMIT <= 2.5


# -- presented_since: GTK's frame timings, as (complete, presentation time) --
def test_a_compositor_without_time_is_no_dark_screen():
    """It was covered two seconds after "locked", whatever: with a busy compositor the desktop was still on the screen, and the
    phone was let go to sleep with it (27 December 2026)."""
    p = covered.Patience(100.0)
    assert p.wait(102.0, lambda: False) == 0                    # it answers and draws nothing: the screen is off
    p = covered.Patience(100.0)
    now, looks = 102.0, 0
    while now < 106.0:                                          # stands still for four seconds
        again = p.wait(now, lambda: True)
        assert again > 0
        now, looks = now + again, looks + 1
    assert looks < 20
    assert p.wait(now, lambda: False) > 0                       # it goes on: time for the frame it owes
    assert p.wait(now + p.AFTER + .1, lambda: False) == 0
    assert covered.Patience(100.0).wait(100.0 + p.MOST, lambda: True) == 0      # not for ever


def test_presented_frame_found():
    timings = {3: (True, 0), 4: (True, 123456)}
    assert covered.presented_since(timings.get, 3, 5)


def test_complete_without_a_presentation_time_is_not_drawn():
    """A frame that committed nothing, or no presentation feedback."""
    timings = {3: (True, 0), 4: (True, 0)}
    assert not covered.presented_since(timings.get, 3, 4)


def test_incomplete_frame_is_not_drawn():
    timings = {3: (False, 0)}
    assert not covered.presented_since(timings.get, 3, 3)


def test_frames_before_the_start_do_not_count():
    timings = {1: (True, 999), 5: (True, 0)}
    assert not covered.presented_since(timings.get, 2, 5)


def test_negative_start_is_clamped():
    timings = {0: (True, 7)}
    assert covered.presented_since(timings.get, -4, 0)


def kite_lock_source():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell", "kite-lock"),
              encoding="utf-8") as f:
        return f.read()


def test_an_unplugged_screens_window_is_kept():
    """Destroying it is a protocol error (gtk-session-lock takes the surface
    away before its lock surface): the compositor ended kite-lock, and the
    screen that was left showed the desktop until the next one had drawn
    (2026-12-24). Wayfire patch 11 makes keeping it safe."""
    import ast
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.join(here, "..", "..")
    method = next(n for n in ast.walk(ast.parse(kite_lock_source())) if isinstance(n, ast.FunctionDef) and n.name == "remove_monitor")
    called = {n.func.attr for n in ast.walk(method) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert "destroy" not in called and {"append", "forget", "freeze_updates"} <= called
    assert os.path.isfile(os.path.join(root, "patches", "wayfire", "11-lock-surface-of-a-screen-that-goes.patch"))


def test_an_unplugged_screens_window_draws_no_more():
    """A session that was updated while it runs has a Wayfire without patch
    11. The caret blinked on in the kept window, that Wayfire used the screen
    it had freed, and the first pulled cable ended the session. Frozen, the
    window sends nothing more (seen with WAYLAND_DEBUG)."""
    import ast
    import textwrap
    source = kite_lock_source()
    method = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == "remove_monitor")
    scope = {}
    lines = source.splitlines()[method.lineno - 1:method.end_lineno]
    exec(textwrap.dedent("\n".join(lines)), scope)
    done = []

    class Window:
        def __init__(self, name, realised):
            self.name, self.realised = name, realised

        def get_window(self):
            surface = type("Surface", (), {"freeze_updates": lambda _s: done.append("frozen " + self.name)})()
            return surface if self.realised else None

    shown, never = Window("shown", True), Window("never", False)
    lock = type("Lock", (), {})()
    lock.views, lock.unplugged = {"DP-1": (shown, None), "DP-2": (never, None)}, []
    lock.covered = type("Covered", (), {"forget": lambda _s, monitor: done.append("forgot " + monitor)})()
    for monitor in ("DP-1", "DP-2", "DP-3"):                # DP-3: gone before it had a window
        scope["remove_monitor"](lock, monitor)
    assert done == ["frozen shown", "forgot DP-1", "forgot DP-2", "forgot DP-3"]
    assert lock.unplugged == [shown, never] and not lock.views


def test_a_lock_screen_that_is_gone_for_good_is_noticed(tmp_path, monkeypatch):
    """Killed with its watcher: the compositor stays locked, and kite-powerd starts kite-lock again."""
    import fcntl
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_SESSION_ID", "3")
    assert not covered.left_locked()
    covered.note_locked(True)
    assert covered.left_locked()
    with open(tmp_path / "kite" / "lock-watch.lock", "w") as watcher:
        fcntl.flock(watcher, fcntl.LOCK_EX)
        assert not covered.left_locked()                    # its watcher brings it back
    assert covered.left_locked()
    monkeypatch.delenv("XDG_SESSION_ID")                    # kite-powerd on a phone: a unit of systemd
    assert covered.left_locked()
    with open(os.path.join(os.path.dirname(covered.__file__), "..", "kite-session"), encoding="utf-8") as f:
        assert '/kite/locked"' in f.read()                  # a new session begins without an old one's note
    covered.note_locked(False)
    assert not covered.left_locked()
