"""The restore file: $XDG_RUNTIME_DIR/kite/cast.json. The engine writes it
BEFORE each change it makes to the desktop, so whatever happens (a crash,
SIGKILL, the shell gone) `kite-cast --restore` can undo it:

    {"pid": 1234, "display": {"id": "AA:BB:..", "name": "Living room TV"},
     "outputs": [{"name": "HEADLESS-1", "display": "Living room TV"}],
     "creating_output": ["eDP-1"],          # names that were there before
     "screens_off": [{"name": "eDP-1", "mode": "1920x1080@60.000Hz",
                      "position": [0, 0], "scale": 1.25, "transform": "normal"}],
     "sink": {"old_default": "alsa_output.pci-...", "module": 42}}

"outputs" is also how Settings > Display names the cast screen. Restoring
switches the screens back on first (never a moment with no screen), then
removes the cast screens, then puts the sound back, then the file goes.
It can run any number of times.
"""
import json
import os

NULL_SINK = "kite_cast"


def path():
    run = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return os.path.join(run, "kite", "cast.json")


def lock_path():
    return os.path.join(os.path.dirname(path()), "cast.lock")


def take_lock(wait=0.0, file_path=None):
    """One engine at a time owns the restore file: an flock on cast.lock,
    held for the life of the process. Waits up to WAIT seconds for it.
    The open file (keep it) or None."""
    import fcntl
    import time
    file_path = file_path or lock_path()
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    f = open(file_path, "a")
    end = time.monotonic() + wait
    while True:
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except OSError:
            if time.monotonic() >= end:
                f.close()
                return None
            time.sleep(0.1)


def read(file_path=None):
    try:
        with open(file_path or path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return None


class RestoreFile:
    """The engine's copy of the file, written atomically on every change."""

    def __init__(self, file_path=None, pid=None):
        self.path = file_path or path()
        self.data = {"pid": pid or os.getpid(), "outputs": [], "screens_off": []}

    def reload(self):
        """Take up what the file on disk still lists (a restore that could
        not undo everything keeps it there); empty when there is no file."""
        data = read(self.path) or {}
        self.reset()
        for key in ("outputs", "screens_off"):
            if isinstance(data.get(key), list):
                self.data[key] = data[key]
        for key in ("sink", "creating_output", "display"):
            if key in data:
                self.data[key] = data[key]

    def reset(self):
        """Empty again (the file itself is removed by the caller)."""
        self.data = {"pid": self.data.get("pid") or os.getpid(), "outputs": [], "screens_off": []}

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def set_display(self, ident, name):
        self.data["display"] = {"id": ident, "name": name}
        self.save()

    def creating_output(self, existing):
        self.data["creating_output"] = sorted(existing)
        self.save()

    def add_output(self, name, display):
        self.data.pop("creating_output", None)
        if not any(o.get("name") == name for o in self.data["outputs"]):
            self.data["outputs"].append({"name": name, "display": display})
        self.save()

    def remove_output(self, name):
        self.data["outputs"] = [o for o in self.data["outputs"] if o.get("name") != name]
        self.save()

    def screen_off(self, entry):
        self.data["screens_off"] = [s for s in self.data["screens_off"] if s.get("name") != entry["name"]]
        self.data["screens_off"].append(entry)
        self.save()

    def screen_on(self, name):
        self.data["screens_off"] = [s for s in self.data["screens_off"] if s.get("name") != name]
        self.save()

    def set_sink(self, old_default, module=None):
        self.data["sink"] = {"old_default": old_default, "module": module}
        self.save()

    def clear_sink(self):
        self.data.pop("sink", None)
        self.save()

    def is_empty(self):
        return not (self.data["outputs"] or self.data["screens_off"] or self.data.get("sink")
                    or self.data.get("creating_output"))

    def ours(self):
        """Is the file on disk (if any) this engine's?"""
        data = read(self.path)
        return data is None or data.get("pid") == self.data.get("pid")

    def remove(self):
        if not self.ours():
            return
        for p in (self.path, self.path + ".tmp"):
            try:
                os.unlink(p)
            except OSError:
                pass


# -------------------------------------------------------------- undoing --
def screen_on_command(entry, with_mode=True):
    """wlr-randr arguments that bring a screen back as it was. A field that cannot
    be read is left out (the screen still comes on)."""
    cmd = ["wlr-randr", "--output", str(entry["name"]), "--on"]
    if with_mode and isinstance(entry.get("mode"), str) and entry["mode"]:
        cmd += ["--mode", entry["mode"]]
    try:
        pos = entry.get("position")
        if pos and len(pos) == 2:
            cmd += ["--pos", "%d,%d" % (int(pos[0]), int(pos[1]))]
    except (TypeError, ValueError):
        pass
    try:
        if entry.get("scale"):
            cmd += ["--scale", "%g" % float(entry["scale"])]
    except (TypeError, ValueError):
        pass
    if isinstance(entry.get("transform"), str) and entry["transform"]:
        cmd += ["--transform", entry["transform"]]
    return cmd


def read_outputs(run):
    """wlr-randr --json as a list, or None when it cannot be read."""
    rc, out = run(["wlr-randr", "--json"])
    if rc != 0:
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    return [o for o in data if isinstance(o, dict)] if isinstance(data, list) else None


def is_enabled(outputs, name):
    return any(o.get("name") == name and o.get("enabled", True) for o in outputs or [])


def screen_on(entry, run, log=None):
    """Switch one screen back on as it was; if that is refused, or says yes
    but the screen stays off (a mode that no longer matches), plain --on.
    True when it is on (or when that cannot be checked and wlr-randr said yes)."""
    log = log or (lambda text: None)
    name = entry["name"]
    for with_mode in ((True, False) if entry.get("mode") else (False,)):
        rc, _ = run(screen_on_command(entry, with_mode))
        if rc != 0:
            log("wlr-randr --on %s%s failed (%s)" % (name, " with its mode" if with_mode else "", rc))
            continue
        outputs = read_outputs(run)
        if outputs is None or is_enabled(outputs, name):
            return True
        log("%s is still off after wlr-randr --on" % name)
    return False


def a_screen_is_on(run, ours):
    """Is any screen other than our cast screens on? (Never take the last
    screen away.) True when it cannot be checked."""
    outputs = read_outputs(run)
    if outputs is None:
        return True
    return any(o.get("enabled", True) and o.get("name") not in ours for o in outputs)


def null_sink_modules(listing):
    """Module ids of our null sink in `pactl list short modules`."""
    out = []
    for line in listing.splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[1] == "module-null-sink" and "sink_name=%s" % NULL_SINK in parts[2]:
            try:
                out.append(int(parts[0]))
            except ValueError:
                pass
    return out


def sink_index(listing, name):
    """The index of sink NAME in `pactl list short sinks`, or None."""
    for line in listing.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1] == name:
            return parts[0]
    return None


def inputs_on(run, name):
    """Indexes of the playing streams (sink inputs) on sink NAME."""
    rc, sinks = run(["pactl", "list", "short", "sinks"])
    index = sink_index(sinks, name) if rc == 0 else None
    if index is None:
        return []
    rc, out = run(["pactl", "list", "short", "sink-inputs"])
    if rc != 0:
        return []
    return [p[0] for p in (line.split("\t") for line in out.splitlines()) if len(p) >= 2 and p[1] == index]


def headless_names(outputs):
    return [o["name"] for o in outputs if str(o.get("name", "")).startswith("HEADLESS-")]


def undo(data, run, ipc, log=None):
    """Undo what DATA lists; the steps taken. See undo_all."""
    return undo_all(data, run, ipc, log)[0]


def undo_all(data, run, ipc, log=None):
    """Undo what DATA (the file's contents) lists. RUN(argv) -> (rc, out);
    IPC(method, data) -> answer or raises. Returns (steps, left): LEFT is
    what could not be undone, in the file's own form ({} when all is done).
    Every entry is handled on its own: a malformed one is skipped, the rest
    still undone. The cast screens are removed only when another screen is
    on: never a desktop with no screen at all."""
    log = log or (lambda text: None)
    steps, left = [], {}
    data = data if isinstance(data, dict) else {}

    def guarded(what, fn):
        try:
            return fn()
        except Exception as e:                        # noqa: BLE001 - one bad entry must not stop the rest
            log("restore: %s: %s" % (what, e))
            steps.append("skipped %s (%s)" % (what, e))
            return None

    entries = [e for e in data.get("screens_off") or [] if isinstance(e, dict) and isinstance(e.get("name"), str)]
    still_off = []
    for entry in entries:
        ok = guarded("screen %s" % entry["name"], lambda e=entry: screen_on(e, run, log))
        steps.append("on %s" % entry["name"] if ok else "%s stays off" % entry["name"])
        if not ok:
            still_off.append(entry)

    names = []
    for o in data.get("outputs") or []:
        if isinstance(o, dict) and isinstance(o.get("name"), str) and o["name"] not in names:
            names.append(o["name"])
    before = data.get("creating_output")
    if isinstance(before, list):
        # Made, but the engine stopped before it wrote the name down: the
        # headless outputs that were not there before.
        now = headless_names(read_outputs(run) or [])
        names += [n for n in now if n not in before and n not in names]

    kept = []
    if names and not guarded("checking the screens", lambda: a_screen_is_on(run, names)):
        # Not one other screen on: once more without modes, then keep the
        # cast screen rather than leave nothing to see.
        for entry in still_off:
            guarded("screen %s" % entry["name"], lambda e=entry: run(screen_on_command(e, False)))
        if not guarded("checking the screens", lambda: a_screen_is_on(run, names)):
            kept = list(names)
            steps.append("kept %s: no other screen came on" % ", ".join(kept))
            log("no other screen is on: the cast screen stays (%s)" % ", ".join(kept))
    for name in names:
        if name in kept:
            continue

        def destroy(n=name):
            ipc("wayfire/destroy-headless-output", {"output": n})
            return True
        if guarded("removing %s" % name, destroy):
            steps.append("removed %s" % name)
    if still_off:
        left["screens_off"] = still_off
    if kept:
        left["outputs"] = [o for o in data.get("outputs") or [] if isinstance(o, dict) and o.get("name") in kept] \
            or [{"name": n} for n in kept]
    guarded("the sound", lambda: _undo_sink(data.get("sink"), run, steps))
    return steps, left


def _undo_sink(sink, run, steps):
    if not isinstance(sink, dict):
        return
    old = sink.get("old_default")
    if isinstance(old, str) and old and old != NULL_SINK:
        run(["pactl", "set-default-sink", old])
        for index in inputs_on(run, NULL_SINK):
            run(["pactl", "move-sink-input", index, old])
        steps.append("sound to %s" % old)
    modules = []
    try:
        if sink.get("module") is not None:
            modules.append(int(sink["module"]))
    except (TypeError, ValueError):
        pass
    rc, out = run(["pactl", "list", "short", "modules"])
    if rc == 0:
        modules += [m for m in null_sink_modules(out) if m not in modules]
    for m in modules:
        run(["pactl", "unload-module", str(m)])
        steps.append("unloaded %d" % m)


def pid_alive(pid, me=None):
    """A running kite-cast other than this process?"""
    if not pid or pid == (me or os.getpid()):
        return False
    try:
        with open("/proc/%d/cmdline" % int(pid), "rb") as f:
            cmd = f.read().replace(b"\0", b" ")
    except (OSError, ValueError):
        return False
    return b"kite-cast" in cmd and b"--restore" not in cmd


def restore(file_path=None, run=None, ipc=None, log=None, force=False):
    """`kite-cast --restore`: undo what the file lists and remove it.
    Leaves a running engine's file alone unless FORCE. Returns the steps,
    or None when there was nothing to do."""
    file_path = file_path or path()
    data = read(file_path)
    if data is None:
        return None
    if not force and pid_alive(data.get("pid")):
        if log:
            log("kite-cast %s is still running; its file is left alone" % data.get("pid"))
        return None
    steps, left = undo_all(data, run or default_run, ipc or default_ipc, log)
    if left:
        # Kept for another go (the next start, or kite-cast --restore).
        keep = {k: data[k] for k in ("pid", "display") if k in data}
        keep.update(left)
        try:
            tmp = file_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(keep, f, indent=1)
            os.replace(tmp, file_path)
        except OSError:
            pass
        return steps
    leftovers = [file_path, file_path + ".tmp"]
    if data.get("pid"):
        # wf-recorder's log of a killed engine (the recorder itself ends on
        # its own: its pipe has no reader any more).
        leftovers.append(os.path.join(os.path.dirname(file_path), "cast-recorder-%s.log" % data["pid"]))
    for p in leftovers:
        try:
            os.unlink(p)
        except OSError:
            pass
    return steps


def default_run(argv, timeout=10):
    import subprocess
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def default_ipc(method, data=None):
    from .. import wf
    return wf.call(method, data)
