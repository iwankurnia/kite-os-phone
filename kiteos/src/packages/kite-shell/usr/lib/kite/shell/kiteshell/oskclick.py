"""The on-screen keyboard's key sound (owner, 2026-12-10: "Play sound when
clicking on osk"): a short soft tap (/usr/share/kite/sounds/osk-key.wav, made
by artwork/render-sounds.py) each time a finger or the mouse goes down on a
key, on the desktop's keyboard and on the lock and login screens' (the same
oskview.Board).

Each tap is one `pw-play` (as the sticky keys' ticks are played): PipeWire
starts pulling the sound only once its stream is linked, so a tap is never
cut by the time the speaker enhancement or headphone correction filter takes
to link (a GStreamer pulsesink player lost its taps that way).

The sound card sleeps after one second of silence (snd_hda_intel power_save
1, KiteOS's TLP settings), and waking it eats the start of whatever plays: a
30 ms tap is all start. So while the board is used, a silent stream keeps
the sound path awake (`pw-cat` reading /dev/zero): from when the board opens
(prepare()) until AWAKE_S after the last key, or the board going (close()).
A key with the path asleep starts it and plays its tap WAKE_MS later.

It plays to the default output (role Notification), so the system's mute
silences it. Settings > Keyboard > Key sounds switches it (`osk_sound` in
shell.ini, missing: on); the login screen has no person yet and plays it
(there may be no sound server for the login screen's account: then nothing
is heard and nothing fails).

Costs: nothing while the board is hidden. While it is used and up to
AWAKE_S after the last key, the sound path runs: one pw-cat, PipeWire's
graph and the speaker enhancement on silence (about 1 % of one core; only
the device can tell the battery cost), and the sound card stays powered.
A key: one short pw-play process. One one-shot timer. Where feedbackd
runs (kiteshell/feedback.py), a key is also its "key-pressed" event at the
quiet level (a buzz, no second sound); without it, nothing more.
"""
import os
import shutil

SOUND = os.environ.get("KITE_OSK_SOUND", "/usr/share/kite/sounds/osk-key.wav")
KEY = "osk_sound"
PLAY = ["pw-play", "--media-role=Notification"]
AWAKE = ["pw-cat", "--playback", "--raw", "--format=s16", "--rate=22050", "--channels=1",
         "--media-role=Notification", "-"]
SILENCE = "/dev/zero"
AWAKE_S = 10          # the sound path stays awake this long after the last key
WAKE_MS = 250         # a key that wakes the sound path plays its tap this much later


def chosen(values):
    """Whether key sounds are on, from the shell.ini section VALUES (missing: on);
    None (the login screen, no person yet): on."""
    if values is None:
        return True
    return str(values.get(KEY, "")).strip().lower() not in ("false", "0", "no", "off")


def wanted():
    """The person's choice now (the desktop and the lock screen run as that person)."""
    try:
        from . import shellconf
        return chosen(shellconf.values())
    except Exception:
        return True


def haptic():
    """Where feedbackd runs (phones, tablets with a vibration motor; not
    installed by KiteOS), a key also buzzes: its "key-pressed" event at the
    "quiet" level, so no second sound. Without it: one test of a stored
    answer (kiteshell/feedback.py)."""
    try:
        from . import feedback
    except ImportError:
        return False
    return feedback.trigger("key-pressed", profile="quiet")


class Click:
    """The key sound of one board: prepare() when it opens, play() at every key,
    close() when it goes."""

    def __init__(self, path=None, values_known=True, which=None, buzz=None):
        self.path = path or SOUND
        self.buzz = buzz or haptic    # feedbackd's buzz with each tap, where it runs
        self.ask = values_known       # read the person's choice (False at the login screen)
        self.which = which or shutil.which
        self.on = None                # the choice, read once per showing of the board
        self.awake = None             # the silent pw-cat keeping the sound path awake
        self.sleep_timer = 0

    def usable(self):
        if self.on is None:
            self.on = wanted() if self.ask else True
        return self.on and os.path.isfile(self.path) and bool(self.which(PLAY[0]))

    def prepare(self):
        """The board opened: wake the sound path now, so the first key is heard at once."""
        if self.usable():
            self.keep_awake()

    def play(self):
        if not self.usable():
            return False
        self.buzz()
        from gi.repository import GLib
        if self.keep_awake():
            GLib.timeout_add(WAKE_MS, lambda: self.spawn(PLAY + [self.path]) and False)
        else:
            self.spawn(PLAY + [self.path])
        return True

    def keep_awake(self):
        """Keep the silent stream running until AWAKE_S from now. True when it had
        to be started (the sound path was asleep)."""
        from gi.repository import GLib
        if self.sleep_timer:
            GLib.source_remove(self.sleep_timer)
        self.sleep_timer = GLib.timeout_add_seconds(AWAKE_S, self.let_sleep)
        if self.awake is not None or not self.which(AWAKE[0]):
            return False
        from gi.repository import Gio
        try:
            launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_SILENCE
                                                  | Gio.SubprocessFlags.STDERR_SILENCE)
            launcher.set_stdin_file_path(SILENCE)
            self.awake = launcher.spawnv(AWAKE)
        except Exception as e:
            print("kiteshell.oskclick: the sound path cannot be kept awake (%s)" % e, flush=True)
            return False
        return True

    def let_sleep(self):
        """AWAKE_S without a key: the sound card may sleep again."""
        self.sleep_timer = 0
        if self.awake is not None:
            self.awake.send_signal(15)
            self.awake = None
        return False

    def spawn(self, argv):
        from gi.repository import Gio
        try:
            Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
        except Exception as e:
            print("kiteshell.oskclick: no key sound (%s)" % e, flush=True)
        return True

    def close(self):
        """The board went: the sound path may sleep (and the choice is read again next time)."""
        self.on = None
        if self.sleep_timer:
            from gi.repository import GLib
            GLib.source_remove(self.sleep_timer)
        self.let_sleep()
