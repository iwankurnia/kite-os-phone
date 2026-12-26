"""Automatic brightness, for computers with an ambient light sensor.

On by default only where a sensor exists (an iio device with an illuminance
channel, read from sysfs); `auto_brightness = false` in the `[kite-shell]`
section of ~/.config/kite/shell.ini (kite-shell-config; the Auto brightness
tile and Settings > Display write it) turns it off. Where there is no sensor
(the Chromebook, a VM) nothing here starts: no monitor, no D-Bus call.

The light comes from iio-sensor-proxy (net.hadess.SensorProxy): ClaimLight
only while Auto is on AND the screen is in use, ReleaseLight otherwise; the
LightLevel arrives in PropertiesChanged. LightLevelUnit is "lux" or "vendor";
the Fujitsu ARROWS Tab reports very coarse vendor values (0, 8, 16 ...), so
the curve is a few anchors on a log scale and learns the owner's own.

Learning (like Android's adaptive brightness): the owner's moves of the
slider and brightness keys (media.Brightness user hooks) while Auto is on are
remembered as (light, brightness) points, in
~/.local/state/kite/autobrightness.json. The automatic changes use
Brightness.set_auto and never reach the hooks.

Costs on battery: nothing without a sensor or with Auto off. With Auto on
there is no timer and no polling: the sensor is claimed only while the
screen is on, unlocked, not idle-dimmed and the computer not asleep (the
sensor is read by the kernel driver/iio-sensor-proxy only while claimed, at
its own slow rate); the only wake-ups are the sensor's changes, logind's
PrepareForSleep, the lock screen appearing or going, the dim state file, a
check every 2 s while the newest reading is outside the band round the
light being followed (stopped as soon as it is back inside or the change
is taken), and a fade after a real change (1 s up, 3 s down). A one-shot
1.5 s timer follows each owner adjustment to store the final value.
"""
import json
import math
import os
import re
import sys

KEY = "auto_brightness"
SOURCE_KEY = "auto_brightness_source"   # "sensor" or "camera:NAME" (camlight.named_cameras)
SENSOR_READ_MS = 1500   # Calibrate reads a sensor that is not in use: claimed this long
SENSOR = "net.hadess.SensorProxy"
SENSOR_PATH = "/net/hadess/SensorProxy"
LOCK_NAME = "org.kiteos.Lock"

HYSTERESIS = 3          # per cent: smaller moves of the target are ignored
# Light smoothing as Android's AutomaticBrightnessController does it (owner,
# 2026-12-04: the Fujitsu's sensor flips between 0 and 8 lux every few seconds
# and the screen followed every flip). The light that counts ("ambient") moves
# only when the readings stay past a dead band round it long enough:
SHORT_S = 2.0           # the short and long time-weighted means of the readings
LONG_S = 60.0           # (Android: 10 s; owner, 2026-12-04: a minute, sum(lux x s) / s.
                        # The Fujitsu's 0/8 lux flicker: replayed on a recorded trace,
                        # 9 swings in 12 minutes with the raw readings, 1 with means)
BRIGHTEN_BAND = 0.10    # brighten when the light is 10 % above the ambient...
DARKEN_BAND = 0.20      # ...dim when it is 20 % below (Android's defaults)
MIN_BAND = 1.0          # and at least this far, so a dark room's 0 is not "20 % of 0"
BRIGHTEN_HOLD_S = 4.0   # ...and both means have stayed there this long (Android: 4 s, 8 s)
DARKEN_HOLD_S = 8.0
STEP_S = 0.5            # how finely the hold is checked back in time
POLL_S = 2.0            # look again this often while the light is past the band (the
                        # means move with no new reading): a wake-up every 2 s, only then
MAX_POINTS = 8
SIMILAR = 0.5           # log2 distance: points this close count as the same light
MIN_PERCENT = 5         # automatic brightness never goes to a dark screen
FADE_MS = 1000          # brightening fades in 1 s...
FADE_STEPS = 10
DARKEN_FADE_MS = 3000   # ...dimming slowly, over 3 s, as Android ramps down
DARKEN_FADE_STEPS = 15
LEARN_DELAY_MS = 1500

# (light, per cent). Lux: dark room, dim lamp, office, bright room, daylight.
# Vendor units are unknown and coarse, so only their order is assumed.
DEFAULT_LUX = ((0, 15), (10, 30), (50, 45), (200, 60), (1000, 80), (5000, 100))
DEFAULT_VENDOR = ((0, 20), (8, 40), (16, 55), (32, 70), (64, 85), (128, 100))
# The front camera's light (kiteshell.camlight) as 2 ** value: a lit room is
# about 16 to 64. Cameras differ by a constant factor: Calibrate slides it.
DEFAULT_CAMERA = ((0, 10), (4, 25), (16, 45), (64, 65), (256, 85), (1024, 100))
CAMERA = "camera"       # a camera's unit is "camera:NAME"; plain "camera" is the older one-camera curve


def is_camera(unit):
    return unit == CAMERA or str(unit).startswith(CAMERA + ":")


def log(text):
    print("kiteshell.autobright: %s" % text, flush=True)


# ------------------------------------------------------------ pure logic --
def sys_root():
    return os.environ.get("KITE_SYS", "/sys")


def has_sensor(root=None):
    """An iio device with an illuminance channel, or named like a light
    sensor (als, acpi-als, ...light...). Read from sysfs; nothing is started."""
    base = os.path.join(root or sys_root(), "bus", "iio", "devices")
    try:
        names = os.listdir(base)
    except OSError:
        return False
    for name in names:
        folder = os.path.join(base, name)
        try:
            files = os.listdir(folder)
        except OSError:
            continue
        if any(f.startswith("in_illuminance") for f in files):
            return True
        try:
            with open(os.path.join(folder, "name"), encoding="utf-8", errors="replace") as f:
                label = f.read().strip().lower()
        except OSError:
            continue
        if "light" in label or re.search(r"(^|[-_])als($|[-_0-9])", label):
            return True
    return False


def chosen(values, default=True):
    """Is Auto on? Missing: DEFAULT (on with a light sensor; off with only the
    camera, which the owner switches on himself)."""
    value = (values or {}).get(KEY)
    return default if value is None else str(value).strip().lower() in ("true", "1", "yes", "on")


def source_for(values, sensor, cameras, default_camera=None):
    """The light source in use: "sensor", "camera:NAME" or None.

    SENSOR: is there one; CAMERAS: the camera names (camlight.named_cameras).
    The owner's choice (SOURCE_KEY) when it is here. Else the sensor (it
    follows the light all the time), else the camera that faces the user
    (DEFAULT_CAMERA(), called only then: it may ask v4l2-ctl), read at
    sign-in, unlock and wake only. A plain "camera" (the older setting) or a
    camera that has gone means that camera too."""
    want = str((values or {}).get(SOURCE_KEY) or "").strip()
    cameras = list(cameras or [])
    if want.lower() == "sensor" and sensor:
        return "sensor"
    if want.startswith(CAMERA + ":") and want[len(CAMERA) + 1:] in cameras:
        return want
    if sensor and not is_camera(want.lower()):
        return "sensor"
    if not cameras:
        return "sensor" if sensor else None
    name = default_camera() if default_camera else None
    return CAMERA + ":" + (name if name in cameras else cameras[0])


def to_x(level):
    """The log scale: one step is a doubling of the light."""
    return math.log2(1.0 + max(0.0, float(level)))


def clamp(value, low=0, high=100):
    return max(low, min(high, value))


def default_curve(unit):
    if is_camera(unit):
        return DEFAULT_CAMERA
    return DEFAULT_LUX if unit == "lux" else DEFAULT_VENDOR


def default_x_for(percent, unit):
    """Where on the default curve's light scale it gives PERCENT (the ends
    for anything beyond them)."""
    anchors = [(to_x(level), p) for level, p in default_curve(unit)]
    if percent <= anchors[0][1]:
        return anchors[0][0]
    for (x0, p0), (x1, p1) in zip(anchors, anchors[1:]):
        if p0 <= percent <= p1:
            return x0 if p1 == p0 else x0 + (x1 - x0) * (percent - p0) / (p1 - p0)
    return anchors[-1][0]


def knots(points, unit):
    """The curve's anchors [(x, per cent)], x ascending, per cent never
    falling: the owner's points as they are, and the default curve's anchors
    squeezed between the owner's neighbouring points (so the default shape
    carries on where the owner has said nothing)."""
    owner = sorted((float(x), float(p)) for x, p in points)
    out = list(owner)
    for level, percent in default_curve(unit):
        x = to_x(level)
        if any(abs(x - ox) < SIMILAR for ox, _ in owner):
            continue
        low = max([p for ox, p in owner if ox < x] or [0])
        high = min([p for ox, p in owner if ox > x] or [100])
        out.append((x, float(clamp(percent, low, high))))
    out.sort()
    best, fixed = 0.0, []
    for x, p in out:                    # never darker in brighter light
        best = max(best, p)
        fixed.append((x, best))
    return fixed


def target_for(level, points, unit, shift=0.0):
    """Brightness (whole per cent, MIN_PERCENT..100) for this light. SHIFT
    (from Calibrate) slides the light scale: the owner's points are kept on
    the slid scale too."""
    anchors = knots(points, unit)
    x = to_x(level) + shift
    if x <= anchors[0][0]:
        value = anchors[0][1]
    elif x >= anchors[-1][0]:
        value = anchors[-1][1]
    else:
        value = anchors[-1][1]
        for (x0, p0), (x1, p1) in zip(anchors, anchors[1:]):
            if x0 <= x <= x1:
                value = p0 if x1 == x0 else p0 + (p1 - p0) * (x - x0) / (x1 - x0)
                break
    return int(clamp(round(value), MIN_PERCENT, 100))


def learn(points, level, percent, shift=0.0):
    """POINTS with the owner's PERCENT for LEVEL added: points of similar
    light go, points of brighter light are at least as bright and of dimmer
    light at most as bright (the curve stays monotonic), the oldest go when
    there are too many. Returns a new list [[x, per cent], ...], oldest first."""
    x, percent = to_x(level) + shift, float(clamp(percent, MIN_PERCENT, 100))
    kept = []
    for ox, op in points:
        if abs(ox - x) < SIMILAR:
            continue
        if ox > x:
            op = max(op, percent)
        elif ox < x:
            op = min(op, percent)
        kept.append([ox, op])
    kept.append([x, percent])
    return kept[-MAX_POINTS:]


def parse_curves(text):
    """{unit: {"points": .., "shift": ..}} from the JSON text: one curve per
    light source (lux, vendor, camera), so each keeps its own calibration.
    The older file held one curve, {"unit": .., "points": .., "shift": ..}."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return {}
    if not isinstance(data, dict):
        return {}
    if isinstance(data.get("curves"), dict):
        return {u: c for u, c in data["curves"].items() if isinstance(c, dict)}
    if data.get("unit"):
        return {data["unit"]: data}
    return {}


def curve_for(text, unit):
    """UNIT's saved curve; a camera with none yet starts from the older
    one-camera curve."""
    curves = parse_curves(text)
    if unit in curves:
        return curves[unit]
    return curves.get(CAMERA, {}) if is_camera(unit) else {}


def parse_points(text, unit):
    """The saved points for UNIT from the JSON text; [] for anything else."""
    try:
        out = [[float(x), float(p)] for x, p in curve_for(text, unit).get("points", [])]
    except (ValueError, TypeError):
        return []
    return out[-MAX_POINTS:]


def parse_shift(text, unit):
    """Calibrate's slide for UNIT from the JSON text; 0 for anything else."""
    try:
        return float(curve_for(text, unit).get("shift", 0.0))
    except (ValueError, TypeError):
        return 0.0


def dump_points(points, unit, shift=0.0, text=""):
    """The JSON text with UNIT's curve set to POINTS and SHIFT; the other
    curves in TEXT (the file as it was) are kept."""
    curves = parse_curves(text)
    curve = {"points": [[round(x, 3), round(p, 1)] for x, p in points]}
    if shift:
        curve["shift"] = round(shift, 3)
    curves[unit] = curve
    return json.dumps({"curves": curves})


def calibration(light, percent, unit):
    """(points, shift) that make PERCENT right at LIGHT for UNIT: no learnt
    points, the default curve slid along the light scale, and one point to
    hold it beyond the curve's ends."""
    percent = clamp(percent, MIN_PERCENT, 100)
    shift = default_x_for(percent, unit) - to_x(light)
    points = []
    if target_for(light, [], unit, shift) != round(percent):
        points = learn([], light, percent, shift)
    return points, shift


def fade_values(start, end, steps=FADE_STEPS):
    """The per cents to set on the way from START to END (END last); one
    value when they are the same or the move is a single step."""
    start, end = int(start), int(end)
    if start == end:
        return [end]
    n = max(1, min(steps, abs(end - start)))
    values = [int(round(start + (end - start) * i / n)) for i in range(1, n + 1)]
    values[-1] = end
    return [v for i, v in enumerate(values) if i == 0 or v != values[i - 1]]


def wants_claim(on, sensor, awake, locked, dimmed):
    """Claim the light sensor now? Only while Auto is on, there is a sensor,
    the computer is awake, the screen unlocked and not dimmed for idleness."""
    return bool(on and sensor and awake and not locked and not dimmed)


def mean_light(samples, now, horizon):
    """The time-weighted mean of the readings over the last HORIZON seconds.
    SAMPLES are (time, light) in order; a reading holds until the next one
    (iio-sensor-proxy only sends changes). None without readings."""
    if not samples:
        return None
    start = now - horizon
    total = weight = 0.0
    for i, (t, light) in enumerate(samples):
        end = samples[i + 1][0] if i + 1 < len(samples) else now
        a, b = max(t, start), min(end, now)
        if b > a:
            total += light * (b - a)
            weight += b - a
    if weight <= 0:
        return samples[-1][1]
    return total / weight


def bands(ambient):
    """(brighten above, dim below) round the ambient light."""
    up = max(ambient * (1 + BRIGHTEN_BAND), ambient + MIN_BAND)
    down = min(ambient * (1 - DARKEN_BAND), ambient - MIN_BAND)
    return up, down


class Brain:
    """What to do with a light reading or an owner's adjustment. No I/O; time
    is passed in (NOW, seconds, monotonic) so it can be tested.

    After on_light() or tick(), next_check is the time to call tick() again
    (a hold that may complete with no new reading), or None."""

    def __init__(self, points=None, unit="lux", shift=0.0):
        self.unit = unit
        self.points = [list(p) for p in (points or [])]
        self.shift = float(shift)
        self.level = None           # the last light reading
        self.ambient = None         # the light the brightness follows
        self.samples = []           # (time, reading), the last LONG_S seconds
        self.target = None          # the per cent last aimed at
        self.next_check = None

    def set_unit(self, unit, points=None, shift=0.0):
        if unit != self.unit:
            self.unit = unit
            self.points = [list(p) for p in (points or [])]
            self.shift = float(shift)
            self.target = None
            self.ambient = None
            self.samples = []

    @staticmethod
    def _now(now):
        if now is None:
            import time
            now = time.monotonic()
        return now

    def on_light(self, level, now=None):
        """A reading: the new target per cent, or None to leave things (the
        first reading after a claim always counts)."""
        now = self._now(now)
        self.level = float(level)
        self.samples.append((now, self.level))
        if self.ambient is None:
            self.ambient = self.level
            self.next_check = None
            return self._aim(force=True)
        return self.tick(now)

    def tick(self, now=None):
        """Look again whether the light has moved past its band for long
        enough: the new target per cent or None. Sets next_check.

        Both the short and the long mean must be past the band, and must have
        been for the whole hold. Brightening then follows the short mean (a
        room lit up is bright at once); dimming the long one (slowly, in
        steps, as the long mean comes down)."""
        now = self._now(now)
        self.next_check = None
        if self.ambient is None or not self.samples:
            return None
        # keep what the long mean needs over the longest hold
        keep = now - LONG_S - DARKEN_HOLD_S - STEP_S
        while len(self.samples) > 1 and self.samples[1][0] <= keep:
            self.samples.pop(0)
        up, down = bands(self.ambient)

        def means(t):
            return mean_light(self.samples, t, SHORT_S), mean_light(self.samples, t, LONG_S)

        for brighter, hold in ((True, BRIGHTEN_HOLD_S), (False, DARKEN_HOLD_S)):
            def past(m):
                return (m[0] >= up and m[1] >= up) if brighter else (m[0] <= down and m[1] <= down)
            if not past(means(now)):
                continue
            since = now
            while since > now - hold and past(means(since - STEP_S)):
                since -= STEP_S
            if now - since >= hold - 1e-9:
                short, long_ = means(now)
                self.ambient = short if brighter else long_
                self._watch_latest(now)            # dimming goes on in steps
                return self._aim()
            self.next_check = now + POLL_S
            return None
        self._watch_latest(now)
        return None

    def _watch_latest(self, now):
        """The newest reading is past the band round the light followed but
        the means are not (yet): they move without a new reading, so look again."""
        up, down = bands(self.ambient)
        latest = self.samples[-1][1]
        if latest >= up or latest <= down:
            self.next_check = now + POLL_S

    def _aim(self, force=False):
        want = target_for(self.ambient, self.points, self.unit, self.shift)
        if not force and self.target is not None and abs(want - self.target) < HYSTERESIS:
            return None
        self.target = want
        return want

    def on_user(self, percent):
        """The owner set PERCENT: remember it for the light now (the smoothed
        light, not the last flicker). False when no light has been read yet."""
        if self.level is None:
            return False
        light = self.ambient if self.ambient is not None else self.level
        self.points = learn(self.points, light, percent, self.shift)
        self.target = int(percent)
        return True

    def calibrate(self, percent):
        """Calibrate: PERCENT is right for the light now. The learnt points
        go and the whole default curve slides along the light scale so that
        it gives PERCENT here (as a camera that reads darker or brighter than
        another needs). False when no light has been read yet."""
        if self.level is None:
            return False
        light = self.ambient if self.ambient is not None else self.level
        self.points, self.shift = calibration(light, percent, self.unit)
        self.target = int(round(clamp(percent, MIN_PERCENT, 100)))
        return True

    def reset(self):
        """Forget the learnt points and Calibrate's slide; the target for
        the light now, or None."""
        self.points = []
        self.shift = 0.0
        if self.level is None:
            return None
        light = self.ambient if self.ambient is not None else self.level
        self.target = target_for(light, [], self.unit)
        return self.target

    def released(self):
        """The sensor was let go: the next reading counts afresh."""
        self.target = None
        self.level = None
        self.ambient = None
        self.samples = []
        self.next_check = None


# ------------------------------------------------------------- the glue --
def state_path():
    home = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(home, "kite", "autobrightness.json")


def dim_state_path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "kite-idle-dim")


class Part:
    def __init__(self, app):
        self.app = app
        self.sensor_here = False
        self.on = False
        self.awake = True
        self.locked = False
        self.dimmed = False
        self.claimed = False
        self.bus = None
        self.sub = 0
        self.sleep_sub = 0
        self.dim_monitor = None
        self.lock_watch = 0
        self.brain = Brain()
        self.unit = None
        self.fade_id = 0
        self.check_id = 0
        self.learn_id = 0
        self.pending = None
        self.level = None
        self.camera_here = False
        self.sensor_found = False           # what the computer has...
        self.camera_names = []              # ...(camlight.named_cameras)
        self.camera = None                  # the camera in use, by name
        self.measuring = None               # the camlight process while it runs
        self.after_measure = None           # "calibrate" waiting for a reading

    @property
    def here(self):
        return self.sensor_here or self.camera_here

    # ---- start / stop ----
    def start(self):
        from . import shellconf, camlight
        self.sensor_found = has_sensor()
        self.camera_names = [name for name, _dev in camlight.named_cameras()]
        # The sensor follows the light all the time; the front camera is read
        # only at sign-in, unlock, wake and on "Measure now". Where both are
        # here the owner chooses (Settings > Display), else the one there is.
        self.choose_source(shellconf.read())
        if not self.here:
            return self                         # neither: nothing runs
        from . import media
        self.on = chosen(shellconf.read(), default=self.sensor_found)
        shellconf.watch(self.on_keys)
        self.add_action()
        media.brightness().add_user_hook(self.on_user)
        self.watch_system()
        self.watch_dim()
        self.watch_lock()
        self.update()
        return self

    def stop(self):
        from gi.repository import Gio, GLib
        self.cancel_fade()
        if self.learn_id:
            GLib.source_remove(self.learn_id)
            self.learn_id = 0
        if self.claimed:
            self.release()
        if self.bus is not None and self.sleep_sub:
            self.bus.signal_unsubscribe(self.sleep_sub)
        if self.dim_monitor is not None:
            self.dim_monitor.cancel()
        if self.lock_watch:
            Gio.bus_unwatch_name(self.lock_watch)

    def choose_source(self, values):
        from . import camlight

        def facing():
            dev = camlight.find_camera()
            return next((name for name, d in camlight.named_cameras() if d == dev), None)
        source = source_for(values, self.sensor_found, self.camera_names, facing)
        self.sensor_here = source == "sensor"
        self.camera_here = bool(source) and is_camera(source)
        self.camera = source[len(CAMERA) + 1:] if self.camera_here else None

    def on_keys(self, keys):
        from . import shellconf
        if SOURCE_KEY in keys:
            if self.claimed:
                self.release()                  # let go of the old source first
            self.choose_source(shellconf.read())
            self.unit = None                    # the new source's own curve is read
            self.brain = Brain()
            self.update()
        if KEY in keys:
            self.on = chosen(shellconf.read(), default=self.sensor_found)
            self.update()

    # ---- the shell action: kite-shell-action auto-brightness calibrate|reset|measure ----
    def add_action(self):
        from gi.repository import Gio, GLib
        action = Gio.SimpleAction.new("auto-brightness", GLib.VariantType.new("s"))
        action.connect("activate", lambda _a, value: self.on_action(value.get_string()))
        self.app.add_action(action)

    def on_action(self, what):
        if not (self.on and self.claimed):
            log("%s: automatic brightness is off" % what)
            return
        if what == "measure":
            if self.camera_here:
                self.measure()
        elif what == "calibrate":
            from . import media
            if self.brain.level is None and self.camera_here:
                self.after_measure = "calibrate"
                self.measure()
            else:
                percent = media.brightness().percent
                if self.brain.calibrate(percent):
                    self.save()
                    self.calibrate_others(percent)
        elif what == "reset":
            target = self.brain.reset()
            self.save(only=True)                # every source's curve is forgotten
            if target is not None:
                self.fade_to(target)

    # ---- Calibrate every source: the others are read once, now ----
    def calibrate_others(self, percent):
        """PERCENT is right for the light now, for every source: the sensor,
        when not in use, is claimed for SENSOR_READ_MS; every camera not in
        use takes one reading (1 to 2 s each, one after another) and each
        curve is slid to match."""
        def done(unit, level):
            points, shift = calibration(level, percent, unit)
            self.save_curve(unit, points, shift)
            log("calibrated %s too: light %.2f, %d%%" % (unit, level, percent))
        if self.sensor_found and not self.sensor_here:
            self.read_sensor_once(done)
        queue = [name for name in self.camera_names if name != self.camera]

        def next_camera(*_a):
            if queue:
                self.read_camera_once(queue.pop(0), done, next_camera)
        next_camera()

    def read_camera_once(self, name, done, then=None):
        """One reading of the camera NAME: done(unit, light), then THEN()."""
        from gi.repository import Gio, GLib
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "camlight.py")

        def finished(proc, result):
            try:
                _ok, out, _err = proc.communicate_utf8_finish(result)
                done("%s:%s" % (CAMERA, name), 2.0 ** float((out or "").strip()))
            except (GLib.Error, ValueError):
                log("calibrate: no reading from %s (exit %s)" % (name, proc.get_exit_status()))
            if then:
                then()
        try:
            proc = Gio.Subprocess.new([sys.executable, script, name], Gio.SubprocessFlags.STDOUT_PIPE)
        except GLib.Error as e:
            log("calibrate: camera: %s" % e.message)
            if then:
                then()
            return
        proc.communicate_utf8_async(None, None, finished)

    def read_sensor_once(self, done):
        """Claim the sensor, give it SENSOR_READ_MS to report, read, let go."""
        from gi.repository import Gio, GLib
        if self.bus is None:
            return
        bus = self.bus

        def let_go():
            bus.call(SENSOR, SENSOR_PATH, SENSOR, "ReleaseLight", None, None,
                     Gio.DBusCallFlags.NO_AUTO_START, 2000, None, self.on_quiet)

        def got_all(_bus, result):
            try:
                props = bus.call_finish(result).unpack()[0]
            except GLib.Error as e:
                log("calibrate: light sensor: %s" % e.message)
                props = {}
            let_go()
            if props.get("HasAmbientLight") is not False and props.get("LightLevelUnit") \
                    and "LightLevel" in props:
                done(props["LightLevelUnit"], props["LightLevel"])

        def read():
            bus.call(SENSOR, SENSOR_PATH, "org.freedesktop.DBus.Properties", "GetAll",
                     GLib.Variant("(s)", (SENSOR,)), GLib.VariantType.new("(a{sv})"),
                     Gio.DBusCallFlags.NO_AUTO_START, 2000, None, got_all)
            return False

        def claimed(_bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error as e:
                log("calibrate: light sensor: %s" % e.message)
                return
            GLib.timeout_add(SENSOR_READ_MS, read)
        bus.call(SENSOR, SENSOR_PATH, SENSOR, "ClaimLight", None, None,
                 Gio.DBusCallFlags.NONE, 5000, None, claimed)

    # ---- the conditions ----
    def update(self):
        # The camera is not read while dimmed anyway; undimming is no reason
        # to read it again (only sign-in, unlock, wake and Measure now are).
        dimmed = self.dimmed if self.sensor_here else False
        want = wants_claim(self.on, self.here, self.awake, self.locked, dimmed)
        if want and not self.claimed:
            self.claim()
        elif not want and self.claimed:
            self.release()

    def watch_system(self):
        from gi.repository import Gio

        def got(_source, result):
            try:
                self.bus = Gio.bus_get_finish(result)
            except Exception as e:
                log("no system bus: %s" % e)
                return
            self.sleep_sub = self.bus.signal_subscribe(
                "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
                "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, self.on_sleep)
            if self.claimed and not self.camera_here:
                self.send_claim()
        Gio.bus_get(Gio.BusType.SYSTEM, None, got)

    def on_sleep(self, _bus, _sender, _path, _iface, _signal, params):
        self.awake = not params.unpack()[0]
        self.update()

    def watch_dim(self):
        from gi.repository import Gio, GLib
        path = dim_state_path()
        self.dimmed = os.path.exists(path)
        try:
            self.dim_monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self.dim_monitor.connect("changed", self.on_dim)
        except GLib.Error as e:
            log("dim state: %s" % e.message)

    def on_dim(self, *_args):
        self.dimmed = os.path.exists(dim_state_path())
        self.update()

    def watch_lock(self):
        """The lock screen is a session-bus name that is there only while it
        is locked ("nothing stays in memory" after unlocking)."""
        from gi.repository import Gio

        def appeared(*_a):
            self.locked = True
            self.update()

        def vanished(*_a):
            self.locked = False
            self.update()
        self.lock_watch = Gio.bus_watch_name(Gio.BusType.SESSION, LOCK_NAME, Gio.BusNameWatcherFlags.NONE,
                                             appeared, vanished)

    # ---- the sensor ----
    def claim(self):
        self.claimed = True
        if self.camera_here:
            self.measure()
        elif self.bus is not None:
            self.send_claim()

    # ---- the camera: one reading, about 1 to 2 s with the camera light on ----
    def measure(self):
        from gi.repository import Gio, GLib
        if self.measuring is not None:
            return
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "camlight.py")
        try:
            self.measuring = Gio.Subprocess.new([sys.executable, script, self.camera or ""],
                                                Gio.SubprocessFlags.STDOUT_PIPE)
        except GLib.Error as e:
            log("camera: %s" % e.message)
            return
        self.measuring.communicate_utf8_async(None, None, self.on_measured)

    def on_measured(self, proc, result):
        from gi.repository import GLib
        self.measuring = None
        then, self.after_measure = self.after_measure, None
        try:
            _ok, out, _err = proc.communicate_utf8_finish(result)
            value = float((out or "").strip())
        except (GLib.Error, ValueError):
            log("camera: no reading (exit %s)" % proc.get_exit_status())
            return
        if not self.claimed:
            return
        self.brain.released()               # each reading counts afresh
        self.read({"LightLevelUnit": "%s:%s" % (CAMERA, self.camera), "LightLevel": 2.0 ** value})
        if then == "calibrate":
            self.on_action("calibrate")

    def send_claim(self):
        from gi.repository import Gio
        if not self.sub:
            self.sub = self.bus.signal_subscribe(SENSOR, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                                 SENSOR_PATH, SENSOR, Gio.DBusSignalFlags.NONE, self.on_signal)
        self.bus.call(SENSOR, SENSOR_PATH, SENSOR, "ClaimLight", None, None,
                      Gio.DBusCallFlags.NONE, 5000, None, self.on_claimed)

    def on_claimed(self, bus, result):
        from gi.repository import Gio, GLib
        try:
            bus.call_finish(result)
        except GLib.Error as e:
            log("light sensor: %s" % e.message)
            return
        if not self.claimed:
            self.release()
            return
        bus.call(SENSOR, SENSOR_PATH, "org.freedesktop.DBus.Properties", "GetAll",
                 GLib.Variant("(s)", (SENSOR,)), GLib.VariantType.new("(a{sv})"),
                 Gio.DBusCallFlags.NO_AUTO_START, 2000, None, self.on_all)

    def on_all(self, bus, result):
        from gi.repository import GLib
        try:
            props = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            return
        if not self.claimed:
            return
        if props.get("HasAmbientLight") is False:
            log("iio-sensor-proxy says there is no ambient light sensor")
            return
        self.read(props)

    def on_signal(self, _bus, _sender, _path, _iface, _signal, params):
        if self.claimed:
            changed = params.unpack()[1]
            if "LightLevel" in changed or "LightLevelUnit" in changed:
                self.read(changed)

    def read(self, props):
        unit = props.get("LightLevelUnit")
        if unit is not None and unit != self.unit:
            self.unit = unit
            text = ""
            try:
                with open(state_path(), encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                pass
            self.brain.set_unit(unit, parse_points(text, unit), parse_shift(text, unit))
        if "LightLevel" in props and self.unit:
            self.level = props["LightLevel"]
            self.decided(self.brain.on_light(self.level))

    def decided(self, want):
        """Act on the brain's answer and wait for its next look, if any: a
        one-shot timer only while a change of light is being held."""
        from gi.repository import GLib
        import time
        if want is not None:
            self.fade_to(want)
        if self.check_id:
            GLib.source_remove(self.check_id)
            self.check_id = 0
        if self.brain.next_check is not None and self.claimed:
            delay = max(0.05, self.brain.next_check - time.monotonic())
            self.check_id = GLib.timeout_add(int(delay * 1000) + 1, self.on_check)

    def on_check(self):
        self.check_id = 0
        if self.claimed:
            self.decided(self.brain.tick())
        return False

    def release(self):
        from gi.repository import Gio, GLib
        self.claimed = False
        self.cancel_fade()
        if self.check_id:
            GLib.source_remove(self.check_id)
            self.check_id = 0
        self.brain.released()
        if self.bus is None or self.camera_here:
            return
        if self.sub:
            self.bus.signal_unsubscribe(self.sub)
            self.sub = 0
        self.bus.call(SENSOR, SENSOR_PATH, SENSOR, "ReleaseLight", None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 2000, None, self.on_quiet)

    @staticmethod
    def on_quiet(bus, result):
        from gi.repository import GLib
        try:
            bus.call_finish(result)
        except GLib.Error:
            pass

    # ---- the fade: a timer only while it runs ----
    def cancel_fade(self):
        from gi.repository import GLib
        if self.fade_id:
            GLib.source_remove(self.fade_id)
            self.fade_id = 0

    def fade_to(self, target):
        from gi.repository import GLib
        from . import media
        self.cancel_fade()
        light = media.brightness()
        if not light._usable():
            return
        darker = target < light.percent
        steps = fade_values(light.percent, target, DARKEN_FADE_STEPS if darker else FADE_STEPS)
        if len(steps) == 1:
            light.set_auto(steps[0])
            return
        queue = list(steps)

        def tick():
            light.set_auto(queue.pop(0))
            if queue:
                return True
            self.fade_id = 0
            return False
        tick()
        self.fade_id = GLib.timeout_add((DARKEN_FADE_MS // DARKEN_FADE_STEPS) if darker
                                        else (FADE_MS // FADE_STEPS), tick)

    # ---- learning ----
    def on_user(self, percent):
        """The owner moved the slider or pressed a brightness key."""
        from gi.repository import GLib
        if not (self.on and self.claimed and not self.dimmed):
            return
        self.cancel_fade()
        self.pending = percent
        if self.learn_id:
            GLib.source_remove(self.learn_id)
        self.learn_id = GLib.timeout_add(LEARN_DELAY_MS, self.store)

    def store(self):
        self.learn_id = 0
        if self.pending is not None and self.brain.on_user(self.pending):
            self.save()
        self.pending = None
        return False

    def save(self, only=False):
        """The source in use's curve; ONLY: and no other source's (Reset)."""
        if self.unit:
            self.save_curve(self.unit, self.brain.points, self.brain.shift, only)

    @staticmethod
    def save_curve(unit, points, shift, only=False):
        path = state_path()
        text = ""
        if not only:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            except OSError:
                pass
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                f.write(dump_points(points, unit, shift, text))
            os.replace(path + ".tmp", path)
        except OSError as e:
            log("could not save: %s" % e)


_part = None


def start(app):
    global _part
    _part = Part(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


# ----------------------------------------------- for the quick settings tile --
def available():
    """Whether the Auto brightness tile and Settings switch are shown."""
    return _part is not None and _part.here


def uses_camera():
    return _part is not None and _part.camera_here


def enabled():
    return available() and _part.on


def toggle():
    """Write the choice; the shell.ini watch does the rest."""
    if available():
        import subprocess
        subprocess.Popen(["kite-shell-config", "set", "kite-shell", KEY, "false" if _part.on else "true"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main(argv):
    from . import camlight
    from . import shellconf
    print("light sensor: %s" % has_sensor())
    print("camera: %s" % camlight.find_camera())
    names = [name for name, _dev in camlight.named_cameras()]
    print("cameras: %s" % ", ".join(names))
    print("in use: %s" % source_for(shellconf.read(), has_sensor(), names, lambda: next(
        (n for n, d in camlight.named_cameras() if d == camlight.find_camera()), None)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
