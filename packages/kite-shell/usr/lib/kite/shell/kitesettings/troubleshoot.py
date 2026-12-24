"""Settings > Troubleshoot without the screen: what each repair button runs,
and the runner that runs it (recovery audit, fix I).

Every repair is a list of steps, run one after the other; the first one that
fails stops the rest. A step is a command (run with Gio.Subprocess, never
blocking the window), a short pause, or a quick check done in this process.

    ACTIONS[key]             the steps of one repair
    Runner(steps, on_line, on_done).start()
                             on_line(text): the command's latest output line
                             on_done(ok, reason): reason says why it failed
    reason_for(...)          the words for a command that failed

Nothing here runs until a button is pressed: no timer and no listener while
the page only sits there. A command that may hang (a stuck service) has a
time limit; the one-shot timer for it exists only while the command runs.
"""
import os
import re

from gi.repository import Gio, GLib

# ---------------------------------------------------------------- commands --
# The contract (docs/notes/recovery-audit.md, fix I). Do not rename: other
# parts provide kite-desktop-restart and kite-update --repair / --previous.
WIFI_OFF = ["nmcli", "radio", "wifi", "off"]
WIFI_ON = ["nmcli", "radio", "wifi", "on"]
WIFI_SERVICE = ["pkexec", "systemctl", "restart", "NetworkManager"]
SOUND = ["systemctl", "--user", "restart", "wireplumber", "pipewire", "pipewire-pulse"]
# The KiteOS sound helpers are bound to PipeWire and come back with it;
# "start" makes sure (a helper that is already running is left alone, one
# with nothing to do on this computer exits again at once).
SOUND_HELPERS = ["systemctl", "--user", "start", "kite-speaker.service", "kite-mic.service",
                 "kite-headphones.service"]
BLUETOOTH_OFF = ["bluetoothctl", "--timeout", "10", "power", "off"]
BLUETOOTH_ON = ["bluetoothctl", "--timeout", "10", "power", "on"]
BLUETOOTH_SERVICE = ["pkexec", "systemctl", "restart", "bluetooth"]
DESKTOP = ["kite-desktop-restart"]
REPAIR = ["pkexec", "kite-update", "--repair"]
PREVIOUS = ["pkexec", "kite-update", "--previous"]

# pkexec's own exit statuses (pkexec(1))
PKEXEC_DISMISSED = 126
PKEXEC_REFUSED = 127


class Step:
    """One step of a repair: ARGV to run (with SAYS shown while it runs and
    a time limit of TIMEOUT seconds, 0 for none), or PAUSE seconds, or
    CHECK(), a quick function that returns None or why it cannot go on.
    QUIET: the command's output is not read (for a command whose children
    may outlive it and must not write into a pipe that is gone)."""

    def __init__(self, argv=None, says="", timeout=0, pause=0, check=None, quiet=False):
        self.argv = list(argv) if argv else None
        self.says = says
        self.timeout = timeout
        self.pause = pause
        self.check = check
        self.quiet = quiet

    def __repr__(self):
        return "Step(%r)" % (self.argv or self.pause or self.check)


def _flight():
    """kiteshell.flight (rfkill), beside kitesettings; None if it cannot be
    loaded (the repair then goes on without the check)."""
    try:
        from kiteshell import flight
        return flight
    except Exception:
        return None


def wifi_check():
    flight = _flight()
    if flight is not None and flight.rfkill_blocks("wlan")[1]:
        return "Wi-Fi is switched off by a switch or key on this computer. Switch it on there first."
    return None


def bluetooth_check():
    """Lift the kernel's soft block first: bluetoothctl cannot power an
    adapter that is blocked (as the Bluetooth page does, see flight.unblock)."""
    flight = _flight()
    if flight is not None and flight.unblock("bluetooth") == "hard":
        return "Bluetooth is switched off by a switch or key on this computer. Switch it on there first."
    return None


ACTIONS = {
    "wifi": (Step(check=wifi_check),
             Step(WIFI_OFF, "Turning Wi-Fi off…", timeout=30),
             Step(pause=2),                        # let the adapter really power down
             Step(WIFI_ON, "Turning Wi-Fi on…", timeout=30)),
    "wifi-service": (Step(WIFI_SERVICE, "Restarting the Wi-Fi service…"),),
    "sound": (Step(SOUND, "Restarting sound…", timeout=60),
              Step(SOUND_HELPERS, "Starting the KiteOS sound helpers…", timeout=30)),
    "bluetooth": (Step(check=bluetooth_check),
                  Step(BLUETOOTH_OFF, "Switching Bluetooth off…", timeout=20),
                  Step(pause=1),
                  Step(BLUETOOTH_ON, "Switching Bluetooth on…", timeout=20)),
    "bluetooth-service": (Step(BLUETOOTH_SERVICE, "Restarting the Bluetooth service…"),),
    "desktop": (Step(DESKTOP, "Starting the desktop again…", timeout=90, quiet=True),),
    "repair": (Step(REPAIR, "Repairing updates…"),),
    "previous": (Step(PREVIOUS, "Going back to the previous version…"),),
}


def commands(key):
    """The commands one repair runs, in order (for the tests and the docs)."""
    return [step.argv for step in ACTIONS[key] if step.argv]


# ------------------------------------------------------------------- words --
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")


def tidy_line(raw):
    """The words of one output line as a person should see them: no colour
    codes, only the last part of a line that redraws itself (\\r), no blank
    edges. "" for nothing worth showing."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    text = _ANSI.sub("", raw or "")
    parts = [p.strip() for p in text.split("\r") if p.strip()]
    return parts[-1] if parts else ""


def reason_for(argv, status=None, signal=None, last_line="", missing=False, timeout=0):
    """Why a command failed, in words: it is not installed, the password
    question was cancelled or refused, it took too long, or what it said
    last."""
    program = argv[1] if argv and argv[0] == "pkexec" and len(argv) > 1 else (argv[0] if argv else "")
    if missing:
        return "%s is not installed on this computer." % program
    if timeout:
        return "It did not finish within %d seconds." % timeout
    if argv and argv[0] == "pkexec" and status == PKEXEC_DISMISSED:
        return "The password question was cancelled."
    if argv and argv[0] == "pkexec" and status == PKEXEC_REFUSED:
        return last_line or "It was not allowed, or the password was not accepted."
    if signal:
        return "It was stopped (signal %d)." % signal
    if last_line:
        return last_line if last_line.endswith((".", "!", "?")) else last_line + "."
    return "It stopped with error %s." % status


# ------------------------------------------------------------------ runner --
class Runner:
    """Runs STEPS one after the other on the GLib main loop."""

    DRAIN_MS = 500           # after a command exits, read what it left in the pipe for this long

    def __init__(self, steps, on_line=None, on_done=None, launcher=None):
        self.steps = list(steps)
        self.on_line = on_line or (lambda text: None)
        self.on_done = on_done or (lambda ok, reason: None)
        self.launcher = launcher            # a Gio.SubprocessLauncher (tests set the environment)
        self.index = -1
        self.running = False
        self.proc = None
        self.last = ""
        self._timer = 0
        self._timed_out = 0
        self._exit = None
        self._eof = False
        self._cancel = None

    def start(self):
        self.running = True
        self.index = -1
        self._next()

    # -- steps --
    def _next(self):
        self.index += 1
        if self.index >= len(self.steps):
            self._finish(True, None)
            return False
        step = self.steps[self.index]
        if step.check is not None:
            try:
                reason = step.check()
            except Exception as e:              # a check that breaks must not stop the repair
                print("kite-settings: troubleshoot check: %s" % e)
                reason = None
            if reason:
                self._finish(False, reason)
            else:
                GLib.idle_add(self._next)
            return False
        if step.pause:
            GLib.timeout_add(int(step.pause * 1000), self._next)
            return False
        self._spawn(step)
        return False

    def _spawn(self, step):
        if step.says:
            self.on_line(step.says)
        self.last = ""
        self._exit = None
        self._eof = step.quiet
        self._timed_out = 0
        flags = (Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE if step.quiet
                 else Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        try:
            if self.launcher is not None:
                self.launcher.set_flags(flags)
                self.proc = self.launcher.spawnv(step.argv)
            else:
                self.proc = Gio.Subprocess.new(step.argv, flags)
        except GLib.Error as e:
            missing = e.matches(GLib.spawn_error_quark(), GLib.SpawnError.NOENT)
            self._finish(False, reason_for(step.argv, missing=missing) if missing else str(e.message))
            return
        if step.timeout:
            self._timer = GLib.timeout_add_seconds(step.timeout, self._on_timeout, step)
        self._cancel = Gio.Cancellable()
        if not step.quiet:
            stream = Gio.DataInputStream.new(self.proc.get_stdout_pipe())
            stream.read_line_async(GLib.PRIORITY_DEFAULT, self._cancel, self._on_line, (stream, step))
        self.proc.wait_async(None, self._on_exit, step)

    def _on_line(self, stream, result, data):
        stream, step = data
        try:
            line, _length = stream.read_line_finish(result)
        except GLib.Error:                       # cancelled after the drain, or the pipe broke
            line = None
        if line is None:
            self._eof = True
            self._maybe_done(step)
            return
        text = tidy_line(bytes(line))
        if text:
            self.last = text
            self.on_line(text)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, self._cancel, self._on_line, (stream, step))

    def _on_exit(self, proc, result, step):
        try:
            proc.wait_finish(result)
        except GLib.Error:
            pass
        if proc.get_if_exited():
            self._exit = (proc.get_exit_status(), 0)
        else:
            self._exit = (None, proc.get_term_sig() if proc.get_if_signaled() else 0)
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        if not self._eof:
            # A child it left behind may hold the pipe open: read what is
            # there for a moment, then stop reading.
            cancel = self._cancel
            GLib.timeout_add(self.DRAIN_MS, lambda: (cancel.cancel(), False)[1])
        self._maybe_done(step)

    def _maybe_done(self, step):
        if self._exit is None or not self._eof or not self.running or self.steps[self.index] is not step:
            return
        status, sig = self._exit
        self.proc = None
        if self._timed_out:
            self._finish(False, reason_for(step.argv, timeout=self._timed_out))
        elif status == 0:
            GLib.idle_add(self._next)
        else:
            self._finish(False, reason_for(step.argv, status=status, signal=sig, last_line=self.last))

    def _on_timeout(self, step):
        self._timer = 0
        self._timed_out = step.timeout
        if self.proc is not None:
            self.proc.force_exit()
        return False

    def _finish(self, ok, reason):
        if not self.running:
            return
        self.running = False
        self.on_done(ok, reason)


def have(program):
    """Whether PROGRAM can be found on PATH (for the page's notes)."""
    return GLib.find_program_in_path(program) is not None or os.path.isabs(program) and os.access(program, os.X_OK)
