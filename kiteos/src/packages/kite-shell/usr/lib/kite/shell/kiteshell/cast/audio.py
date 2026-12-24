"""Sound goes to the display while casting, as on Windows: a null sink named
after the display becomes the default output (playing streams move to it),
and wf-recorder records its monitor into the stream. At the end the old
default comes back and the sink is removed (restore.undo does that part, so
a crash is undone the same way).

pactl talks to PipeWire's PulseAudio server (pipewire-pulse) as to
PulseAudio itself. Costs: none while not casting.
"""
from . import restore

MONITOR = restore.NULL_SINK + ".monitor"


def description(name):
    """The display's name as a module argument value: quotes and characters
    the argument parser would trip on taken out."""
    clean = "".join(ch for ch in (name or "") if ch.isprintable() and ch not in "\"'\\=")
    return clean.strip()[:60] or "Wireless display"


def load_command(name):
    return ["pactl", "load-module", "module-null-sink", "sink_name=%s" % restore.NULL_SINK,
            "sink_properties=device.description=\"%s\"" % description(name)]


class CastAudio:
    def __init__(self, restore_file, run, log=None):
        self.file = restore_file
        self.run = run
        self.log = log or (lambda text: None)
        self.active = False

    def start(self, display_name):
        """Make the display the sound output. Returns the device wf-recorder
        records (the null sink's monitor), or None when sound stays here."""
        rc, old = self.run(["pactl", "get-default-sink"])
        old = old.strip() if rc == 0 else ""
        if not old:
            self.log("no sound server: the sound stays on this computer")
            return None
        if old == restore.NULL_SINK:              # left by a crash that was not restored
            restore.undo({"sink": {"old_default": None, "module": None}}, self.run, None, self.log)
            rc, old = self.run(["pactl", "get-default-sink"])
            old = old.strip()
        self.file.set_sink(old, None)
        rc, out = self.run(load_command(display_name))
        try:
            module = int(out.strip())
        except ValueError:
            module = None
        if rc != 0 or module is None:
            self.log("the cast sound output could not be made (%s)" % out.strip())
            self.file.clear_sink()
            return None
        self.file.set_sink(old, module)
        self.active = True
        self.run(["pactl", "set-default-sink", restore.NULL_SINK])
        # Streams already playing follow, as they do on Windows.
        rc, sinks = self.run(["pactl", "list", "short", "sinks"])
        old_index = restore.sink_index(sinks, old) if rc == 0 else None
        if old_index is not None:
            rc, out = self.run(["pactl", "list", "short", "sink-inputs"])
            for line in out.splitlines() if rc == 0 else []:
                parts = line.split("\t")
                if len(parts) >= 2 and parts[1] == old_index:
                    self.run(["pactl", "move-sink-input", parts[0], restore.NULL_SINK])
        return MONITOR

    def stop(self):
        if not self.active and not self.file.data.get("sink"):
            return
        restore.undo({"sink": self.file.data.get("sink") or {}}, self.run, None, self.log)
        self.active = False
        self.file.clear_sink()


class TestAudio:
    """KITE_CAST_TEST=1: sound "goes to the display" without touching any
    sound server (the test source makes its own tone)."""

    def __init__(self, restore_file=None, run=None, log=None):
        self.active = False

    def start(self, display_name):
        self.active = True
        return "test.monitor"

    def stop(self):
        self.active = False
