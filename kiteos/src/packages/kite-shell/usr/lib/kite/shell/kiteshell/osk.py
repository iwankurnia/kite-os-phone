"""The on-screen keyboard's switch (part of kite-shell): the Keyboard tile in
quick settings, and the program `kite-osk` that shows the keyboard.

The choice is one key of ~/.config/kite/shell.ini, section [kite-shell]:

    osk    true | false          (missing: off)

written with `kite-shell-config set kite-shell osk true`. Wayfire's
`input-method-v1` plug-in (what tells the keyboard that a text field has the
focus) is in the compositor's plug-in list whenever kite-osk is installed,
not only while the choice is on: programs bind the text-input interface when
they start, so one started before the plug-in was loaded would never show the
keyboard (kite-shell-config's osk_plugin says more). It does nothing until
kite-osk binds the input method.

While the choice is on, this module keeps `kite-osk` running (restarting it
if it dies, at most three times a minute); when it is off, or the shell
ends, `kite-osk` is stopped. While it is off there is no keyboard process, no
timer and no animation; only the idle plug-in above stays loaded.

Automatic (2026-12-04): a second key, `osk_auto` (missing: true), says that on a
computer with a touch screen the keyboard follows what is plugged in:

    osk_auto  true | false         (missing: on)

While Automatic is on and the computer has a touch screen (kiteshell/tablet.py
looks: nothing runs on a computer without one), the keyboard is shown whenever
no physical keyboard is attached (USB and Bluetooth keyboards count as
attached; a laptop's own keyboard is always attached) and in tablet mode
(kiteshell/tablet.py calls `set_condition("tablet", True/False)` for the
switch or tablet chassis, `set_condition("detached", ...)` for no keyboard on
a touch screen). The saved tile (`osk`) still turns it on beside that, so a
laptop with a touch screen and a keyboard behaves as it always did.
Tapping the Keyboard tile forces it on or off for the session; the next
keyboard attach or detach, or tablet mode coming or going, hands control back
to Automatic. With Automatic off, or on a computer with no touch screen, the
tile works as it always did (the saved `osk`, written by kite-shell-config).
Any other named condition is still an extra "and": the keyboard runs only
while it is wanted AND every such condition is true.

    kite-shell-action osk-toggle        (the shell's action) switch it
    python3 -m kiteshell.osk status     on | off

Costs while idle: the shell's shared file monitor on shell.ini (already
there); one child process while on (about 35 MB of memory for Python and
GTK, no wake-ups: it sleeps in poll until the compositor sends a focus
change).
"""
import os
import sys
import time

KEY = "osk"
AUTO_KEY = "osk_auto"
AUTO_CONDITIONS = ("tablet", "detached")     # set_condition() names that mean "Automatic: on"
PROGRAM = os.environ.get("KITE_OSK_BIN", "/usr/lib/kite/shell/kite-osk")
SHELL_CONFIG = os.environ.get("KITE_SHELL_CONFIG_BIN", "kite-shell-config")
TITLE = "Keyboard"
TOOLTIP = "On-screen keyboard"
ICON = "input-keyboard-symbolic"
MAX_RESTARTS, WINDOW_S = 3, 60.0


# ------------------------------------------------------------ pure logic --
def chosen(values):
    """Whether the tile is on, from the shell.ini section VALUES."""
    return str((values or {}).get(KEY, "")).strip().lower() in ("true", "1", "yes", "on")


def auto_chosen(values):
    """Whether Automatic is on (missing: on)."""
    value = str((values or {}).get(AUTO_KEY, "")).strip().lower()
    return value not in ("false", "0", "no", "off")


_conditions = {}
_override = None            # the tile, tapped while Automatic is in force: True, False or None (follow it)
_watching = False           # the touch screen / keyboard watch is running (kiteshell/tablet.py)


def set_condition(name, ok):
    """The hook (see the module text). Returns the new state of wanted().
    A change of an Automatic condition ("tablet", "detached") hands control
    back to Automatic; a change reaches the keyboard process at once."""
    global _override
    if name in AUTO_CONDITIONS and bool(ok) != bool(_conditions.get(name)):
        _override = None
        fresh_start()                          # a keyboard came or went: not a crash loop
    _conditions[name] = bool(ok)
    if _runner is not None:
        _runner.apply()
    for fn in list(listeners):
        fn()
    return wanted()


def fresh_start():
    """A change someone made (not a crash) gives kite-osk a fresh restart allowance."""
    if _runner is not None:
        _runner.backoff = Backoff()


listeners = []              # called when a condition changes (the quick settings tile)


def set_watching(on):
    """tablet.py: whether it is watching for a keyboard (Automatic is in
    force). Without it the tile only writes the saved choice."""
    global _watching, _override
    if bool(on) != _watching:
        _watching = bool(on)
        _override = None
    for fn in list(listeners):
        fn()


def tablet():
    return bool(_conditions.get("tablet"))


def automatic(values=None):
    """Whether Automatic is in force now: on in shell.ini and a watch is running."""
    if values is None:
        from . import shellconf
        values = shellconf.values()
    return _watching and auto_chosen(values)


def wanted(values=None, conditions=None, dismissed=None, override=None):
    """Whether kite-osk should be running. OVERRIDE (True/False) is the tile
    tapped while Automatic is in force; DISMISSED=True is the same as
    OVERRIDE=False."""
    if values is None:
        from . import shellconf
        values = shellconf.values()
    conds = _conditions if conditions is None else conditions
    if override is None:
        override = False if dismissed else (_override if conditions is None and dismissed is None else None)
    others = all(v for k, v in conds.items() if k not in AUTO_CONDITIONS)
    if auto_chosen(values):
        if override is not None:
            return override and others
        return (any(conds.get(k) for k in AUTO_CONDITIONS) or chosen(values)) and others
    return chosen(values) and others


def next_value(command, now_on):
    """The value to write for COMMAND (on, off, toggle), or None."""
    if command == "toggle":
        return "false" if now_on else "true"
    if command in ("on", "off"):
        return "true" if command == "on" else "false"
    return None


class Backoff:
    """At most MAX_RESTARTS starts inside WINDOW_S seconds: a keyboard that
    cannot start does not spin."""

    def __init__(self, limit=MAX_RESTARTS, window=WINDOW_S):
        self.limit, self.window, self.times = limit, window, []

    def allow(self, now):
        self.times = [t for t in self.times if now - t < self.window]
        if len(self.times) >= self.limit:
            return False
        self.times.append(now)
        return True


# ------------------------------------------------------------ the process --
class Runner:
    def __init__(self):
        self.proc = None
        self.backoff = Backoff()
        self.stopping = False

    def running(self):
        return self.proc is not None

    def start(self):
        if self.proc is not None:
            return True
        if not os.access(PROGRAM, os.X_OK):
            print("kiteshell.osk: %s is not installed" % PROGRAM, flush=True)
            return False
        if not self.backoff.allow(time.monotonic()):
            print("kiteshell.osk: kite-osk keeps ending, left off until the tile is switched again", flush=True)
            return False
        from gi.repository import Gio, GLib
        try:
            self.proc = Gio.Subprocess.new([PROGRAM], Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            print("kiteshell.osk: %s" % e.message, flush=True)
            return False
        self.stopping = False
        proc = self.proc
        proc.wait_async(None, lambda p, r: self.on_exit(p, r))
        available(True)
        return True

    def on_exit(self, proc, result):
        try:
            proc.wait_finish(result)
        except Exception:
            pass
        if proc is not self.proc:
            return
        self.proc = None
        available(False)
        if _app is not None:
            follow(_app, oskmodel_line("hidden"))     # a keyboard that ended mid-slide must not leave the bar lifted
        if not self.stopping and wanted():
            self.start()                       # it died: once more (Backoff limits it)

    def ask_hide(self):
        """The taskbar's Hide button: SIGUSR1 to kite-osk, which slides away as the
        old on-board chevron did. False when it is not running."""
        if self.proc is None:
            return False
        import signal
        try:
            self.proc.send_signal(int(signal.SIGUSR1))
            return True
        except Exception:
            return False

    def ask_toggle(self):
        """The taskbar's keyboard button: SIGUSR2 to kite-osk, which opens the board
        (no text field needed) or closes it. False when it is not running."""
        if self.proc is None:
            return False
        import signal
        try:
            self.proc.send_signal(int(signal.SIGUSR2))
            return True
        except Exception:
            return False

    def stop(self):
        self.stopping = True
        proc, self.proc = self.proc, None
        available(False)
        if proc is not None:
            import signal
            try:
                proc.send_signal(int(signal.SIGTERM))
            except Exception:
                pass

    def apply(self):
        if wanted():
            self.start()
        else:
            self.stop()


_runner = None
_app = None


def switch(command="toggle", done=None):
    """Set the tile without blocking the shell; DONE(bool on) afterwards.
    While Automatic is in force the tile forces the keyboard for this session
    only (the saved choice is left as it was); otherwise it writes the saved
    choice (kite-shell-config set kite-shell osk ...). False for a bad command."""
    global _override
    from . import shellconf
    value = next_value(command, wanted())          # what is on screen now
    if value is None:
        return False
    if automatic(shellconf.values()):
        _override = value == "true"
        fresh_start()
        if _runner is not None:
            _runner.apply()
        for fn in list(listeners):
            fn()
        if done is not None:
            done(value == "true")
        return True
    from gi.repository import Gio, GLib
    try:
        proc = Gio.Subprocess.new([SHELL_CONFIG, "set", "kite-shell", KEY, value],
                                  Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
    except GLib.Error as e:
        print("kiteshell.osk: %s" % e.message, flush=True)
        return False
    proc.wait_async(None, lambda *_a: done(value == "true") if done is not None else None)
    return True


def is_on():
    return wanted()


def start(app):
    """The shell's actions `osk` (a string: on, off, toggle) and `osk-toggle`;
    and the process while the choice is on."""
    global _runner, _app
    from gi.repository import Gio, GLib
    from . import shellconf
    _app = app
    _runner = Runner()

    def on_keys(keys):
        if AUTO_KEY in keys:
            global _override
            _override = None                   # a new Automatic choice starts afresh
            _runner.apply()
        if KEY in keys:
            _runner.backoff = Backoff()        # a new switch gets a fresh start
            _runner.apply()
    shellconf.watch(on_keys)
    action = Gio.SimpleAction.new("osk", GLib.VariantType.new("s"))
    action.connect("activate", lambda _a, p: switch(p.get_string() if p is not None else "toggle"))
    app.add_action(action)
    plain = Gio.SimpleAction.new("osk-toggle", None)
    plain.connect("activate", lambda *_a: switch("toggle"))
    app.add_action(plain)
    _runner.apply()
    watch_order(app)
    tell_layout()
    try:
        from . import tabletlayout
        tabletlayout.listeners.append(tell_layout)
    except Exception as e:
        print("kiteshell.osk: %s" % e, flush=True)
    return _runner


def tell_layout():
    """Tell kite-osk which layout is in force ("tablet" or "desktop",
    oskmodel.layout_path), so that its floating-keyboard switch sits above the
    board only where no taskbar is (owner, 2026-12-13: "please mind the right
    taskbar content when we're not in tablet mode"). Written at start and on
    each change of kiteshell/tabletlayout; kite-osk watches the file."""
    from . import oskmodel
    try:
        from . import tabletlayout
        word = oskmodel.TABLET if tabletlayout.active() else oskmodel.DESKTOP
    except Exception:
        word = oskmodel.DESKTOP
    path = oskmodel.layout_path(os.environ)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path, encoding="utf-8") as f:
                if f.read().strip() == word:
                    return                   # unchanged: no write, no wake in kite-osk
        except OSError:
            pass
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(word + "\n")
        os.replace(path + ".tmp", path)
    except OSError as e:
        print("kiteshell.osk: layout: %s" % e, flush=True)


def watch_order(app):
    """When kite-osk says it is on screen (its state file, see oskmodel), the
    taskbar registers its space again so that it sits above the keyboard.
    One inotify watch; no timer while idle."""
    global _state_monitor
    from gi.repository import Gio, GLib
    from . import oskmodel
    path = oskmodel.state_path(os.environ)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(oskmodel.HIDDEN + "\n")
        _state_monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
    except (OSError, GLib.Error) as e:
        print("kiteshell.osk: no keyboard order watch (%s)" % e, flush=True)
        return

    def changed(_m, _f, _o, event):
        if event not in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED):
            return
        try:
            with open(path, encoding="utf-8") as f:
                line = oskmodel.parse_line(f.read())
        except OSError:
            return
        follow(app, line)
    _state_monitor.connect("changed", changed)

    def first_look():
        """A shell that starts while the keyboard is already up (a shell restart) shows the button."""
        if _runner is not None and _runner.running():
            try:
                with open(path, encoding="utf-8") as f:
                    follow(app, oskmodel.parse_line(f.read()))
            except OSError:
                pass
        return GLib.SOURCE_REMOVE
    GLib.idle_add(first_look)


_state_monitor = None


def oskmodel_line(text):
    from . import oskmodel
    return oskmodel.parse_line(text)


def follow(app, line):
    """Tell the taskbar what the keyboard is doing (a Line, see oskmodel): it lifts with
    the keyboard and carries its space."""
    panel = app.parts.get("panel")
    if panel is not None and hasattr(panel, "follow_keyboard"):
        panel.follow_keyboard(line)


def hide_keyboard():
    """Hide the keyboard."""
    return _runner is not None and _runner.ask_hide()


def toggle_keyboard():
    """Open or close the keyboard (the taskbar's keyboard button)."""
    return _runner is not None and _runner.ask_toggle()


def available(on):
    """Tell the taskbar whether the keyboard is switched on (kite-osk running):
    its keyboard button shows only then (owner, 2026-12-10)."""
    panel = _app.parts.get("panel") if _app is not None else None
    if panel is not None and hasattr(panel, "keyboard_available"):
        panel.keyboard_available(on)


def stop(_app):
    if _runner is not None:
        _runner.stop()


def main(argv):
    if len(argv) == 2 and argv[1] == "status":
        from . import shellconf
        print("on" if chosen(shellconf.read()) else "off")
        return 0
    print(__doc__.strip())
    return 0 if len(argv) == 2 and argv[1] in ("-h", "--help") else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
