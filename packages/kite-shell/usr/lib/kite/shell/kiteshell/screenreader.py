"""The screen reader: Orca, started and stopped by the shell.

The switch is the desktops' usual one, GSettings
org.gnome.desktop.a11y.applications screen-reader-enabled (Settings >
Accessibility > Screen reader writes it; GNOME and Orca read the same key).
The shell follows it: on (and Orca installed) it starts `orca --replace`,
off it ends Orca. It is remembered in the user's settings, so the shell
starts Orca again at the next sign-in. Ctrl+Windows key+Enter
(`kite-shell-action screen-reader`) switches it from anywhere, as on Windows
(Narrator); without Orca it opens Settings > Accessibility, where it can be
installed.

Orca is not on the ISO: with its voice it is about 80 MB on disk (orca,
speech-dispatcher, espeak-ng and their parts; 18 MB to download). Settings
installs it on demand through kite-storage, App Centre's root tool
(`pkexec /usr/sbin/kite-storage install orca speech-dispatcher-espeak-ng`;
KiteOS installs no Recommends, so the voice is named).

Orca runs in the session as one of the desktop's parts (not in an app's
scope, so it is not ended first when memory runs short). Apps speak to it
over AT-SPI (at-spi2-core is a dependency of kite-shell, and the session
does not set NO_AT_BRIDGE; only the login screen does).

Costs: while off, one GSettings watch (a D-Bus signal when the key changes)
and nothing else. While on, Orca and speech-dispatcher run: what they cost
is Orca's own (it waits for AT-SPI events; speech only while it speaks).
"""
import os
import shutil
import signal

SCHEMA = "org.gnome.desktop.a11y.applications"
KEY = "screen-reader-enabled"
ORCA = os.environ.get("KITE_ORCA", "orca")
STORAGE = os.environ.get("KITE_STORAGE", "/usr/sbin/kite-storage")
PACKAGES = ("orca", "speech-dispatcher-espeak-ng")
INSTALL_WORDS = "Install (about 80 MB)"
SETTINGS = ["/usr/lib/kite/shell/kite-run-app", "--id", "kite-settings", "--", "kite-settings", "accessibility"]
MISSING, OFF, ON = "missing", "off", "on"


def installed(which=shutil.which):
    return which(ORCA) is not None


def state(is_installed, enabled):
    """What the Settings card shows: MISSING (offer to install), OFF or ON."""
    if not is_installed:
        return MISSING
    return ON if enabled else OFF


def card_words(card_state):
    """(subtitle, button label or None) of the card in CARD_STATE."""
    if card_state == MISSING:
        return ("Reads out what is on the screen and what you type. Orca is not installed yet; it "
                "comes with its voice from the internet.", INSTALL_WORDS)
    if card_state == ON:
        return ("Orca is reading the screen. Ctrl + Windows key + Enter turns it off", None)
    return ("Reads out what is on the screen and what you type. Ctrl + Windows key + Enter turns it "
            "on and off from anywhere", None)


def install_argv():
    return ["pkexec", STORAGE, "install"] + list(PACKAGES)


def settings():
    """The GSettings object for the key, or None without the schema."""
    from gi.repository import Gio
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(SCHEMA, True) is None:
        return None
    return Gio.Settings.new(SCHEMA)


def enabled(gsettings):
    return bool(gsettings is not None and gsettings.get_boolean(KEY))


def is_orca(cmdline, comm=""):
    """Whether a process with these /proc words is Orca (it renames itself
    "orca"; it is also a Python script, python3 /usr/bin/orca)."""
    args = [a for a in (cmdline or []) if a]
    if comm.strip() == "orca":
        return True
    if not args:
        return False
    first = os.path.basename(args[0])
    if first == "orca":
        return True
    return first.startswith("python") and len(args) > 1 and os.path.basename(args[1]) == "orca"


def orca_pids(proc="/proc", uid=None):
    """This user's Orca processes."""
    uid = os.getuid() if uid is None else uid
    found = []
    try:
        names = os.listdir(proc)
    except OSError:
        return found
    for name in names:
        if not name.isdigit():
            continue
        folder = os.path.join(proc, name)
        try:
            if os.stat(folder).st_uid != uid:
                continue
            with open(os.path.join(folder, "cmdline"), "rb") as f:
                args = [a.decode("utf-8", "replace") for a in f.read().split(b"\0")]
            try:
                with open(os.path.join(folder, "comm"), encoding="utf-8") as f:
                    comm = f.read()
            except OSError:
                comm = ""
        except OSError:
            continue
        if is_orca(args, comm):
            found.append(int(name))
    return found


def stop_orca(pids=None, kill=os.kill):
    """End Orca (it also ends itself when the key goes off)."""
    ended = 0
    for pid in (orca_pids() if pids is None else pids):
        try:
            kill(pid, signal.SIGTERM)
            ended += 1
        except OSError:
            pass
    return ended


class Reader:
    """The shell's side: follows the key, starts and ends Orca."""

    def __init__(self, app):
        self.app = app
        self.gsettings = settings()
        self.proc = None
        if self.gsettings is not None:
            self.gsettings.connect("changed::" + KEY, lambda *_a: self.apply())

    def apply(self):
        if enabled(self.gsettings):
            self.start_orca()
        else:
            stop_orca()

    def start_orca(self):
        if not installed() or orca_pids():
            return False
        from gi.repository import Gio, GLib
        try:
            self.proc = Gio.Subprocess.new([ORCA, "--replace"], Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            print("kiteshell.screenreader: %s" % e.message, flush=True)
            return False
        self.proc.wait_async(None, lambda p, r: self.reaped(p, r))
        return True

    def reaped(self, proc, result):
        try:
            proc.wait_finish(result)
        except Exception:
            pass
        if proc is self.proc:
            self.proc = None

    def toggle(self):
        """Ctrl+Windows key+Enter: switch the key (the change starts or ends
        Orca); without Orca, Settings > Accessibility opens to install it."""
        if not installed() or self.gsettings is None:
            open_settings()
            return
        self.gsettings.set_boolean(KEY, not self.gsettings.get_boolean(KEY))


def open_settings():
    from gi.repository import Gio, GLib
    argv = SETTINGS if os.access(SETTINGS[0], os.X_OK) else SETTINGS[4:]
    try:
        Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE).wait_async(None, None)
    except GLib.Error as e:
        print("kiteshell.screenreader: %s" % e.message, flush=True)


def start(app):
    """The action `screen-reader`; Orca at sign-in when the key is on."""
    from gi.repository import Gio
    reader = Reader(app)
    action = Gio.SimpleAction.new("screen-reader", None)

    def activate(*_a):
        try:
            reader.toggle()
        except Exception as e:
            print("kiteshell.screenreader: %s: %s" % (type(e).__name__, e), flush=True)
    action.connect("activate", activate)
    app.add_action(action)
    if enabled(reader.gsettings):
        reader.start_orca()
    return reader
