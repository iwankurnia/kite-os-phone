"""The three projection modes, as Windows' Win+P has them:

    duplicate  the display shows the screen you are using (the one with the
               focus, usually the laptop's own), scaled to fit with bars
    extend     a new screen, made in the compositor for the display
               (wayfire/create-headless-output) at the display's size, 30 Hz,
               to the right of the rightmost real screen, scale 1
    second     extend, then every real screen switched off (wlr-randr --off);
               they come back on at any end

Changes go through the restore file first (restore.py), so a crash is
undone. A mode change touches only what differs: duplicate -> extend makes
the cast screen, extend -> second switches the real screens off, and so on.

Reads with wlr-randr --json (kitesettings.randr parses it) and Wayfire IPC
(window-rules/get-focused-output). Costs: nothing while idle; a headless
output in extend and second mode is drawn by the compositor only when
something on it changes, at 30 Hz at most.
"""
import json

from kitesettings import randr

MODES = ("duplicate", "extend", "second")
REFRESH = 30


def mode_string(mode):
    """A wlr-randr --mode value for a mode from its --json listing."""
    if not mode:
        return None
    if mode.get("refresh"):
        return "%dx%d@%.3fHz" % (mode["width"], mode["height"], mode["refresh"])
    return "%dx%d" % (mode["width"], mode["height"])


def physical_size(out):
    """The pixels wf-recorder copies from OUTPUT: its mode, turned."""
    mode = randr.current_mode(out)
    if not mode:
        return 0, 0
    w, h = mode["width"], mode["height"]
    if out.get("transform") in ("90", "270", "flipped-90", "flipped-270"):
        w, h = h, w
    return w, h


def place_beside(outputs):
    """(x, y) just right of the rightmost enabled screen, at its top, so that
    the pointer gets across (logical pixels)."""
    boxes = [randr.box(out) for out in outputs if out.get("enabled", True)]
    if not boxes:
        return 0, 0
    x, y, w, _h = max(boxes, key=lambda b: b[0] + b[2])
    return x + w, y


def saved_mode(out):
    """The mode to restore: just WxH when the screen has one mode of that
    size (a refresh written as %.3f Hz may not match wlr-randr's exactly),
    else with its rate."""
    mode = randr.current_mode(out)
    if not mode:
        return None
    same = [m for m in out.get("modes", []) if (m["width"], m["height"]) == (mode["width"], mode["height"])]
    if len(same) <= 1:
        return "%dx%d" % (mode["width"], mode["height"])
    return mode_string(mode)


def off_entry(out):
    """What restoring a screen needs, for the restore file."""
    return {"name": out["name"], "mode": saved_mode(out),
            "position": list(out["position"]), "scale": out.get("scale", 1.0),
            "transform": out.get("transform", "normal")}


class Screens:
    def __init__(self, restore_file, run, ipc, log=None):
        self.file = restore_file
        self.run = run
        self.ipc = ipc
        self.log = log or (lambda text: None)
        self.mode = None
        self.on_screen = lambda name: None          # set by the engine: "screen" events

    # ----------------------------------------------------------- reading
    def outputs(self):
        rc, text = self.run(["wlr-randr", "--json"])
        if rc != 0:
            return []
        try:
            return randr.parse_json(text)
        except (ValueError, TypeError, AttributeError, json.JSONDecodeError):
            return []

    def ours(self):
        return [o["name"] for o in self.file.data.get("outputs", [])]

    def focused(self, outputs):
        """The output with the focus, else the first real screen that is on."""
        try:
            info = self.ipc("window-rules/get-focused-output", None)
            name = (info.get("info") or {}).get("name") if isinstance(info, dict) else None
        except Exception:                             # noqa: BLE001
            name = None
        real = [o for o in outputs if o["name"] not in self.ours() and o.get("enabled", True)]
        for o in real:
            if o["name"] == name:
                return o
        return real[0] if real else None

    # ---------------------------------------------------------- changing
    def apply(self, mode, size, display_name):
        """Put the desktop in MODE for a display of SIZE (w, h). Returns
        (output to capture, its size in pixels); raises RuntimeError with a
        sentence for the person when it cannot."""
        if mode not in MODES:
            raise ValueError(mode)
        outputs = self.outputs()
        if not outputs:
            raise RuntimeError("The screens could not be read.")
        if mode == "duplicate":
            self._screens_on()
            self._remove_cast_screen()
            outputs = self.outputs()
            src = self.focused(outputs)
            if src is None:
                raise RuntimeError("There is no screen to show.")
            self.mode = mode
            return src["name"], physical_size(src)
        name = self._ensure_cast_screen(size, display_name, outputs)
        if mode == "second":
            self._screens_off()
        else:
            self._screens_on()
        self.mode = mode
        return name, tuple(size)

    def _ensure_cast_screen(self, size, display_name, outputs):
        mine = self.ours()
        if mine:
            return mine[0]
        before = [o["name"] for o in outputs]
        self.file.creating_output(before)
        try:
            answer = self.ipc("wayfire/create-headless-output", {"width": int(size[0]), "height": int(size[1])})
            name = answer["output"]["name"]
        except Exception as e:                        # noqa: BLE001
            self.log("create-headless-output: %s" % e)
            self._remove_strays(before)
            raise RuntimeError("The extra screen could not be made.")
        self.file.add_output(name, display_name)
        x, y = place_beside(outputs)
        rc, _ = self.run(["wlr-randr", "--output", name, "--custom-mode", "%dx%d@%dHz" % (size[0], size[1], REFRESH),
                          "--pos", "%d,%d" % (x, y), "--scale", "1"])
        if rc != 0:
            self.log("wlr-randr could not set %s to %dx%d@%d" % (name, size[0], size[1], REFRESH))
        self.on_screen(name)
        return name

    def _remove_strays(self, before):
        """A create that failed (a timeout, say) may still have made the
        screen: remove headless outputs that were not there BEFORE. The
        marker stays in the restore file until that has worked."""
        from . import restore
        strays = [n for n in restore.headless_names(self.outputs()) if n not in before]
        gone = True
        for name in strays:
            try:
                self.ipc("wayfire/destroy-headless-output", {"output": name})
            except Exception as e:                    # noqa: BLE001
                self.log("could not remove the stray %s: %s" % (name, e))
                gone = False
        if gone:
            self.file.data.pop("creating_output", None)
            self.file.save()

    def _remove_cast_screen(self):
        """Remove our cast screens, but only when another screen is on:
        never leave nothing to see. False when they were kept."""
        from . import restore
        mine = self.ours()
        if not mine:
            return True
        if not restore.a_screen_is_on(self.run, mine):
            for entry in list(self.file.data.get("screens_off", [])):
                self.run(restore.screen_on_command(entry, False))
            if not restore.a_screen_is_on(self.run, mine):
                self.log("no other screen is on: the cast screen stays")
                return False
            self._screens_on()
        for name in mine:
            try:
                self.ipc("wayfire/destroy-headless-output", {"output": name})
            except Exception as e:                    # noqa: BLE001
                self.log("destroy-headless-output %s: %s" % (name, e))
            self.file.remove_output(name)
            self.on_screen(None)
        return True

    def _screens_off(self):
        outputs = self.outputs()
        mine = self.ours()
        for out in outputs:
            if out["name"] in mine or not out.get("enabled", True):
                continue
            self.file.screen_off(off_entry(out))          # written before the change
            rc, _ = self.run(["wlr-randr", "--output", out["name"], "--off"])
            if rc != 0:
                self.log("could not switch %s off" % out["name"])
                self.file.screen_on(out["name"])

    def _screens_on(self):
        """Every screen we switched off back on; an entry stays in the
        restore file until its screen really is on."""
        from . import restore
        for entry in list(self.file.data.get("screens_off", [])):
            try:
                ok = restore.screen_on(entry, self.run, self.log)
            except Exception as e:                    # noqa: BLE001
                self.log("screen %s: %s" % (entry.get("name"), e))
                ok = False
            if ok:
                self.file.screen_on(entry["name"])

    def end(self):
        """Everything back as before (screens on first)."""
        self._screens_on()
        self._remove_cast_screen()
        self.mode = None


class TestScreens(Screens):
    """KITE_CAST_TEST=1: the modes without a compositor. Extend and second
    write a pretend cast screen into the restore file, as the real ones do,
    and capture nothing real (the test source stands in)."""

    def apply(self, mode, size, display_name):
        if mode not in MODES:
            raise ValueError(mode)
        if mode == "duplicate":
            for name in self.ours():
                self.file.remove_output(name)
                self.on_screen(None)
            self.mode = mode
            return "TEST-1", (1920, 1080)
        if not self.ours():
            self.file.add_output("HEADLESS-TEST", display_name)
            self.on_screen("HEADLESS-TEST")
        self.mode = mode
        return "HEADLESS-TEST", tuple(size)

    def end(self):
        for name in self.ours():
            self.file.remove_output(name)
            self.on_screen(None)
        self.mode = None
