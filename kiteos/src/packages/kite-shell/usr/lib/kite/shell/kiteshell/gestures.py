"""Swipes in from the touch screen's edges, for the Wayland session.

Three fingers on the touchpad are not read here: the compositor's plug-ins
follow them by themselves (kite-overview up and down: Task view; Wayfire's
vswipe sideways: the desktops, [vswipe] in wayfire.ini).

Touch screen edge swipes (kite-edge, compositor/kite-wayfire): the shell
watches kite-edge/watch and gets {"event": "edge-swipe", "edge", "phase",
"distance", "speed"}:

    bottom, begin       a hidden taskbar comes up (auto-hide, owner 2026-12-10);
                        with the taskbar up, Task view opens under the finger
                        and follows it (not closed: a swipe only opens). From
                        then on the compositor's plug-ins talk to each other
    right, begin/move   the notification centre and calendar slide in from
                        the right with the finger (kiteshell/clock.py's
                        Calendar, popup.Popup's drag_* methods)
    right, end          it opens all the way or goes back, by how far and
                        how fast the finger went; cancel: it goes back
    top, begin          the tablet layout's status bar comes in over a
                        full-screen app (statusbar.reveal), as on Android; a
                        second swipe down, on the bar, opens a shade. kite-edge
                        reports the top edge only while the shell asks for it
                        (kite-edge/top, on while the tablet layout is in force
                        and the bar is not already showing) and only over a
                        full-screen window, so title bars keep their touch
    left                Back, Android style: the floating Back indicator
                        (kiteshell/backbubble.py) follows the finger on
                        begin/move and leaves on end/cancel; the
                        compositor alone decides Back and sends XF86Back
                        on a committed lift

Costs nothing while idle: two open sockets to the compositor that are silent
until a plug-in starts or stops, or a finger swipes in from an edge. The Back
indicator's surface is made on the first left-edge swipe and unmapped between
swipes.
"""
from . import wf

EDGE_METHOD = "kite-edge/watch"
TOP_METHOD = "kite-edge/top"


class Edges:
    """kite-edge's touch screen edge swipes (see the top)."""

    def __init__(self, app, gestures):
        self.app = app
        self.gestures = gestures
        self.watch = None
        self.top_sent = None
        methods = wf.methods()
        if EDGE_METHOD in methods:
            self.watch = wf.Watch(self.on_event, method=EDGE_METHOD)
        self.has_top = TOP_METHOD in methods
        from . import tabletlayout
        tabletlayout.listeners.append(self.follow_layout)
        self.follow_layout()

    def statusbar(self):
        panel = getattr(self.app, "parts", {}).get("panel")
        return getattr(panel, "statusbar", None)

    def follow_layout(self):
        """The top edge is wanted while the tablet layout is in force and its
        status bar is not already showing over a full-screen app."""
        from . import tabletlayout
        bar = self.statusbar()
        self.set_top(tabletlayout.active() and not (bar is not None and bar.revealed()))

    def set_top(self, on):
        on = bool(on)
        if not self.has_top or self.watch is None or on == self.top_sent:
            return
        try:
            wf.call(TOP_METHOD, {"on": on})
            self.top_sent = on
        except wf.Error as e:
            print("kiteshell.gestures: top edge: %s" % e)

    def calendar(self):
        try:
            from . import clock
            return clock.calendar(self.app)
        except Exception as e:
            print("kiteshell.gestures: calendar: %s" % e)
            return None

    def back_bubble(self):
        try:
            from . import backbubble
            return backbubble.get()
        except Exception as e:
            print("kiteshell.gestures: Back indicator: %s" % e)
            return None

    def on_event(self, event):
        if not isinstance(event, dict) or event.get("event") != "edge-swipe":
            return
        edge, phase = event.get("edge"), event.get("phase")
        distance = float(event.get("distance") or 0)
        speed = float(event.get("speed") or 0)
        if edge == "bottom" and phase == "begin":
            from . import autohide
            if autohide.reveal_by_touch():
                return                  # a hidden taskbar came up: this swipe is used up
            if not self.gestures.task_view(True, follow=True) and not self.gestures.scale_on:
                wf.call("scale/toggle")
        elif edge == "right":
            cal = self.calendar()
            if cal is None:
                return
            if phase == "begin":
                cal.drag_begin(distance)
            elif phase == "move":
                cal.drag_to(distance)
            elif phase == "end":
                cal.drag_end(distance, speed)
            elif phase == "cancel":
                cal.drag_end(0, -1.0)
        elif edge == "top" and phase == "begin":
            bar = self.statusbar()
            if bar is not None:
                bar.reveal()
        elif edge == "left":
            bubble = self.back_bubble()     # only draws: Back is the compositor's
            if bubble is not None:
                try:
                    bubble.on_event(event)
                except Exception as e:      # never let drawing stop the gestures
                    print("kiteshell.gestures: Back indicator: %s" % e)


class Gestures:
    """What the edge swipes ask of Task view: the shell's own, or the
    compositor's scale alone; whether that is on is heard from the
    compositor's events, so closing it with a click is noticed."""

    def __init__(self, app=None):
        self.app = app
        self.scale_on = False
        self.watch = wf.Watch(self.on_event, ["plugin-activation-state-changed"])

    def on_event(self, event):
        if event.get("event") == "plugin-activation-state-changed" and event.get("plugin") == "scale":
            self.scale_on = bool(event.get("state"))

    def task_view(self, on, follow=False):
        """Task view on or off. True when the shell's own Task view did it.
        FOLLOW: a finger from the screen's edge takes it along."""
        app = self.app
        view = (getattr(app, "parts", None) or {}).get("taskview") if app is not None else None
        if view is None or app.lookup_action("task-view") is None:
            return False
        if bool(getattr(view, "open", False)) != on:
            if follow and hasattr(view, "start_open"):
                view.start_open(follow=True)
            else:
                app.activate_action("task-view", None)
        return True


_state = None


def start(app):
    """Follow the touch screen's edge swipes."""
    global _state
    _state = Gestures(app)
    try:
        _state.edges = Edges(app, _state)
    except Exception as e:                   # the edge swipes are extra: never stop the shell
        print("kiteshell.gestures: edge swipes: %s" % e)
        _state.edges = None
    return _state


if __name__ == "__main__":
    import sys
    from gi.repository import Gtk
    test = Gtk.Application(application_id="org.kiteos.Shell.GesturesTest")
    test.connect("activate", lambda a: (a.hold(), start(a)))
    sys.exit(test.run(sys.argv))


def top_edge_changed():
    """kiteshell.statusbar: it came in over a full-screen app or went back;
    the top edge is asked for again (or not) to match."""
    edges = getattr(_state, "edges", None) if _state is not None else None
    if edges is not None:
        edges.follow_layout()
