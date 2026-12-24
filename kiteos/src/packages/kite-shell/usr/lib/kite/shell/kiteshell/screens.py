"""The main screen: the one with the taskbar, Start, notifications, the
volume pop-up and the desktop icons (Windows' "Make this my main display").

The choice is the compositor output's name (HDMI-A-1, eDP-1), saved by
Settings > Display with `kite-shell-config set kite-shell main_output NAME`
in ~/.config/kite/shell.ini (kite-shell-config keeps the `kite-shell`
section out of the file Wayfire reads). Without a choice, or when the chosen
screen is not connected or switched off, the main screen is the first one
the compositor lists.

    screens.main_monitor()          the Gdk.Monitor to use (None: no screen)
    screens.watch(callback)         CALLBACK() when the main screen may have
                                    changed (choice, screens added or taken
                                    away, a screen moved)

GTK on Wayland does not tell a monitor's connector name, so the compositor's
output list (`window-rules/list-outputs`) is matched to the GDK monitors by
their position in the layout.

Costs while idle: one Gio file monitor on shell.ini (inotify) and the
display's monitor signals; the compositor is asked only when something
changed and a part asks again (the answer is kept until then).
"""
import os

SECTION = "kite-shell"
KEY = "main_output"


def choices_path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "shell.ini")


def chosen_name(path=None):
    """The saved main screen's output name, or None. shell.ini is
    kite-shell-config's file: '[section]' and 'key = value' lines."""
    section = None
    try:
        with open(path or choices_path(), encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if line.startswith("[") and line.endswith("]"):
                    section = line[1:-1].strip()
                elif section == SECTION and "=" in line and not line.startswith("#"):
                    key, value = line.split("=", 1)
                    if key.strip() == KEY:
                        return value.strip() or None
    except (OSError, UnicodeDecodeError):
        pass
    return None


def main_position(outputs, name):
    """(x, y) of the main screen in the compositor's layout, from
    OUTPUTS (window-rules/list-outputs: [{"name", "geometry": {"x", "y",
    ...}}]): the one named NAME, else the first. None with no outputs."""
    found = [o for o in outputs or [] if isinstance(o, dict) and isinstance(o.get("geometry"), dict)]
    if not found:
        return None
    pick = next((o for o in found if name and o.get("name") == name), found[0])
    geo = pick["geometry"]
    return int(geo.get("x", 0)), int(geo.get("y", 0))


def output_name_at(outputs, x, y):
    """The name of the output at (X, Y) in the layout (a GDK monitor's
    position), from OUTPUTS as main_position() takes them; None if none."""
    for o in outputs or []:
        geo = o.get("geometry") if isinstance(o, dict) else None
        if isinstance(geo, dict) and int(geo.get("x", 0)) == x and int(geo.get("y", 0)) == y:
            return o.get("name") or None
    return None


def pick_index(positions, wanted):
    """The index in POSITIONS ([(x, y)] of the GDK monitors) of the one at
    WANTED, else 0 (the first). -1 when there is no monitor."""
    if not positions:
        return -1
    if wanted is not None:
        for i, pos in enumerate(positions):
            if tuple(pos) == tuple(wanted):
                return i
    return 0


def leads_down(box, others):
    """Does the pointer get from the screen BOX (x, y, width, height) down
    into one of OTHERS?"""
    x, y, w, h = box
    return any(oy == y + h and ox < x + w and x < ox + ow for ox, oy, ow, _oh in others)


# ---------------------------------------------------------------- GTK

def screen_below(monitor):
    """leads_down() for a Gdk.Monitor."""
    if monitor is None:
        return False
    display = monitor.get_display()
    boxes = [(g.x, g.y, g.width, g.height) for g in
             (display.get_monitor(i).get_geometry() for i in range(display.get_n_monitors()))]
    own = monitor.get_geometry()
    return leads_down((own.x, own.y, own.width, own.height), boxes)


_state = None


class _State:
    def __init__(self):
        from gi.repository import Gdk, Gio, GLib
        self.callbacks = []
        self.cached = None           # the Gdk.Monitor worked out last
        self.valid = False
        self.display = Gdk.Display.get_default()
        self.geometry_handlers = {}
        self.outputs = None          # the compositor's output list, asked once per change
        self.below = None            # does another screen lie below the main one? (as last told)
        # The shell's one watch on shell.ini (kiteshell/shellconf.py).
        from . import shellconf
        shellconf.watch(self.on_choices)
        self.name = chosen_name()
        if self.display is not None:
            self.display.connect("monitor-added", self.on_added)
            self.display.connect("monitor-removed", self.on_removed)
            for i in range(self.display.get_n_monitors()):
                self.follow_geometry(self.display.get_monitor(i))

    def follow_geometry(self, monitor):
        if monitor is not None and monitor not in self.geometry_handlers:
            self.geometry_handlers[monitor] = monitor.connect("notify::geometry", lambda *_a: self.changed())

    def on_added(self, _display, monitor):
        self.follow_geometry(monitor)
        self.changed()

    def on_removed(self, _display, monitor):
        handler = self.geometry_handlers.pop(monitor, None)
        if handler:
            try:
                monitor.disconnect(handler)
            except TypeError:
                pass
        if self.cached == monitor:
            self.cached = None
        self.changed()

    def on_choices(self, keys):
        if KEY not in keys:
            return
        name = chosen_name()
        if name != self.name:
            self.name = name
            self.changed()

    def changed(self):
        from gi.repository import GLib
        before = self.cached if self.valid else None
        self.valid = False
        self.outputs = None
        # After the compositor has settled (a screen added is listed by GDK
        # and the compositor at slightly different moments).
        GLib.idle_add(self.tell, before)

    def tell(self, before):
        main = self.main()
        below = screen_below(main)
        if main is before and before is not None and below == self.below:
            return False
        self.below = below
        for callback in list(self.callbacks):
            try:
                callback()
            except Exception as e:                   # one part must not stop the others
                print("kiteshell.screens: %s" % e)
        return False

    def main(self):
        if self.valid:
            return self.cached
        display = self.display
        count = display.get_n_monitors() if display is not None else 0
        if not count:
            self.cached, self.valid = None, True
            return None
        monitors = [display.get_monitor(i) for i in range(count)]
        positions = []
        for m in monitors:
            geo = m.get_geometry()
            positions.append((geo.x, geo.y))
        wanted = None
        if count > 1:
            wanted = main_position(self.list_outputs(), self.name)
        self.cached = monitors[pick_index(positions, wanted)]
        self.valid = True
        return self.cached

    def list_outputs(self):
        """The compositor's outputs, asked once after each change."""
        if self.outputs is None:
            from . import wf
            try:
                outputs = wf.call("window-rules/list-outputs")
            except wf.Error:
                outputs = []
            self.outputs = outputs if isinstance(outputs, list) else []
        return self.outputs

    def name_of(self, monitor):
        """MONITOR's connector name (HDMI-A-1), or None when the compositor
        cannot tell."""
        if monitor is None:
            return None
        geo = monitor.get_geometry()
        return output_name_at(self.list_outputs(), geo.x, geo.y)


def state():
    global _state
    if _state is None:
        _state = _State()
    return _state


def main_monitor(display=None):
    """The Gdk.Monitor of the main screen, or None while there is none."""
    return state().main()


def output_name(monitor):
    """A Gdk.Monitor's connector name (HDMI-A-1, eDP-1), or None."""
    return state().name_of(monitor)


def watch(callback):
    """Call CALLBACK() (no arguments) when the main screen may have changed."""
    state().callbacks.append(callback)


def unwatch(callback):
    if _state is not None and callback in _state.callbacks:
        _state.callbacks.remove(callback)
