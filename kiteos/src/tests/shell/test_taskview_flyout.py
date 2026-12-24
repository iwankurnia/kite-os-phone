"""The taskbar's desktops flyout (kiteshell/deskflyout.py): when it shows and
goes, where it sits, what its clicks do, and Task view's part in them. Runs
without a screen or a compositor (the compositor's calls are recorded)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))

import pytest  # noqa: E402

taskview = pytest.importorskip("kiteshell.taskview")
deskflyout = pytest.importorskip("kiteshell.deskflyout")


class Model:
    def __init__(self, count=3, current=0):
        self.count = count
        self.here = current
        self.switched = []

    def current(self):
        return self.here

    def switch(self, index):
        self.switched.append(index)
        return True

    def can_close(self, index):
        return 0 <= index < self.count and self.count > 1


def test_go_to_switches_to_another_desktop_only():
    view = taskview.TaskView.__new__(taskview.TaskView)
    view.model = Model(count=3, current=1)
    assert view.go_to(2) and view.model.switched == [2]
    assert not view.go_to(1) and not view.go_to(5) and not view.go_to(-1)
    assert view.model.switched == [2]


def test_cards_click_through_on_card_click():
    import inspect
    assert "on_card_click" in inspect.getsource(taskview.Card.on_release)


def test_flyout_pictures_may_be_larger():
    assert taskview.thumb_size(1366, 768, 2, True)[0] == 128
    assert taskview.thumb_size(1366, 768, 2, True, largest=160)[0] == 160
    w, h = taskview.thumb_size(1366, 768, 8, False, largest=160)
    cards = 8
    assert cards * w + (cards - 1) * 12 <= 1366 * 0.9    # still fits at 1366 px


def test_no_pictures_without_the_plugin():
    assert taskview.desktop_pictures(Model(), (128, 72), 1, set()) == {}


# ------------------------------------------------------------- the flyout --

class Clock:
    """GLib.timeout_add / source_remove stand-ins: fire() runs what is due."""

    def __init__(self):
        self.pending = {}
        self.next = 1

    def add(self, ms, fn):
        self.next += 1
        self.pending[self.next] = (ms, fn)
        return self.next

    def remove(self, source):
        del self.pending[source]

    def fire(self):
        due, self.pending = self.pending, {}
        return [(ms, fn()) for ms, fn in due.values()]


def hover(show_result=True):
    clock = Clock()
    log = []

    def show():
        log.append("show")
        return show_result

    def hide():
        log.append("hide")
        h.gone()
    h = deskflyout.Hover(show, hide, clock.add, clock.remove)
    return h, clock, log


def test_resting_on_the_button_shows_it():
    h, clock, log = hover()
    h.enter_button()
    assert [ms for ms, _fn in clock.pending.values()] == [deskflyout.SHOW_MS]
    clock.fire()
    assert log == ["show"] and h.shown and not clock.pending


def test_passing_over_the_button_shows_nothing():
    h, clock, log = hover()
    h.enter_button()
    h.leave_button()
    assert not clock.pending and log == []


def test_moving_from_the_button_to_the_card_keeps_it():
    h, clock, log = hover()
    h.enter_button()
    clock.fire()
    h.leave_button()
    assert [ms for ms, _fn in clock.pending.values()] == [deskflyout.GRACE_MS]
    h.enter_card()                                      # within the grace
    assert not clock.pending and h.shown
    h.leave_card()
    clock.fire()
    assert log == ["show", "hide"] and not h.shown


def test_leaving_the_card_back_to_the_button_keeps_it():
    h, clock, log = hover()
    h.enter_button()
    clock.fire()
    h.leave_button()
    h.enter_card()
    h.leave_card()
    h.enter_button()
    assert not clock.pending and h.shown and log == ["show"]


def test_leaving_both_hides_after_the_grace():
    h, clock, log = hover()
    h.enter_button()
    clock.fire()
    h.leave_button()
    assert log == ["show"]                              # not at once
    clock.fire()
    assert log == ["show", "hide"] and not h.shown and not clock.pending


def test_a_press_hides_it_at_once_and_not_again_until_the_pointer_leaves():
    h, clock, log = hover()
    h.enter_button()
    clock.fire()
    h.pressed()                                         # the click opens Task view
    assert log == ["show", "hide"] and not clock.pending
    h.enter_button()                                    # e.g. a crossing from the grab
    assert not clock.pending
    h.leave_button()
    h.enter_button()
    assert clock.pending                                # a new rest shows it again


def test_a_press_before_it_shows_cancels_it():
    h, clock, log = hover()
    h.enter_button()
    h.pressed()
    assert not clock.pending and log == []


def test_refused_show_stays_hidden():
    # Task view open: show() says no
    h, clock, log = hover(show_result=False)
    h.enter_button()
    clock.fire()
    assert log == ["show"] and not h.shown
    h.leave_button()
    assert not clock.pending


def test_card_left_centres_on_the_button_and_keeps_off_the_edges():
    s = taskview.SHADOW
    # a card of 300 px (window 340) centred on 683 on a 1366 px screen
    assert deskflyout.card_left(683, 300 + 2 * s, 1366) == 683 - 150 - s
    # near the left edge: GAP from it
    assert deskflyout.card_left(40, 300 + 2 * s, 1366) == deskflyout.GAP - s
    # near the right edge
    assert deskflyout.card_left(1350, 300 + 2 * s, 1366) == 1366 - 300 - deskflyout.GAP - s


class FakeView:
    def __init__(self, open_=False):
        self.open = open_
        self.went = []

    def go_to(self, index):
        self.went.append(index)
        return True


def make_flyout(view):
    fly = deskflyout.Flyout.__new__(deskflyout.Flyout)
    fly.app = type("App", (), {"parts": {"taskview": view}})()
    fly.model = Model(count=3, current=0)
    fly.hidden = []
    fly.hide = lambda: fly.hidden.append(True)
    return fly


def test_flyout_click_hides_and_goes_through_task_view():
    view = FakeView()
    fly = make_flyout(view)
    fly.on_card_click(2)
    assert fly.hidden == [True] and view.went == [2]


def test_flyout_without_task_view_switches_itself():
    fly = make_flyout(None)
    fly.on_card_click(1)
    fly.on_card_click(0)                                # the one on screen: nothing
    assert fly.hidden == [True, True] and fly.model.switched == [1]


def test_flyout_new_desktop_adds_without_switching():
    fly = make_flyout(FakeView())
    added = []
    fly.model.add = lambda then_switch=False: added.append(then_switch) or 3
    fly.on_new_desktop()
    assert added == [False] and fly.model.switched == [] and fly.hidden == []


def test_flyout_does_not_show_over_task_view():
    fly = make_flyout(FakeView(open_=True))
    assert fly.show() is False


class FakeButton:
    def __init__(self):
        self.tip = None

    def set_tooltip_text(self, text):
        self.tip = text


class Crossing:
    def __init__(self, grab=False):
        from gi.repository import Gdk
        self.detail = Gdk.NotifyType.NONLINEAR
        self.mode = Gdk.CrossingMode.GRAB if grab else Gdk.CrossingMode.NORMAL


def test_tooltip_comes_back_only_once_the_pointer_leaves_the_button():
    # a click on the button hides the flyout with the pointer still on it:
    # its tooltip must not pop up over Task view
    fly = deskflyout.Flyout.__new__(deskflyout.Flyout)
    view = FakeView(open_=True)                         # the click opened Task view
    fly.app = type("App", (), {"parts": {"taskview": view}})()
    fly.model = type("M", (), {"disconnect": lambda _s, _cb: None})()
    fly.window = None
    fly.button = FakeButton()
    fly.tip_due = False
    fly.hover = deskflyout.Hover(lambda: False, fly.hide, lambda *_a: 1, lambda _s: None)
    fly.hover.on_button, fly.hover.shown = True, True
    fly.hide()
    assert fly.button.tip is None and fly.tip_due
    fly.on_button_crossing(fly.button, Crossing(grab=True), False)    # the press's grab
    assert fly.button.tip is None and fly.tip_due
    fly.on_button_crossing(fly.button, Crossing(), False)             # scale's grab, Task view open
    fly.on_button_crossing(fly.button, Crossing(), True)
    assert fly.button.tip is None and fly.tip_due
    view.open = False                                   # Task view closed, the pointer leaves
    fly.on_button_crossing(fly.button, Crossing(), False)
    assert fly.button.tip == deskflyout.TIP and not fly.tip_due


def test_tooltip_comes_back_at_once_when_the_pointer_is_elsewhere():
    fly = deskflyout.Flyout.__new__(deskflyout.Flyout)
    fly.model = type("M", (), {"disconnect": lambda _s, _cb: None})()
    fly.window = None
    fly.button = FakeButton()
    fly.tip_due = False
    fly.hover = deskflyout.Hover(lambda: True, fly.hide, lambda *_a: 1, lambda _s: None)
    fly.hover.shown = True
    fly.hide()
    assert fly.button.tip == deskflyout.TIP and not fly.tip_due
