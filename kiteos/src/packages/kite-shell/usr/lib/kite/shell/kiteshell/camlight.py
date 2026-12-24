#!/usr/bin/python3
"""How bright the room is, read from the front camera, for computers without
an ambient light sensor (kiteshell.autobright).

Run as a program it opens the colour camera for a moment, fixes the exposure,
aims the picture at mid grey and prints the light as a log2 value:
light = log2(mean / exposure seconds), mean of the luma 0..1. A lit room reads
about 4 to 6; a dark one below 0. Cameras differ, which is what Settings >
Display > Calibrate is for. The camera's own settings are put back afterwards,
also when the reading is stopped: they are noted in $XDG_RUNTIME_DIR first, and
the next reading puts back what a killed one left (a camera left on manual
exposure looks dark in every other app). One reading of a camera at a time: a
second one (autobright's calibration reads every camera) waits for the first,
or it would note the first one's manual exposure as the camera's own. A camera
found on manual exposure gets its default mode back, not manual: KiteOS never
leaves one there on purpose, and the camera keeps its controls through a
sign-out or restart while the note in $XDG_RUNTIME_DIR does not.

Usage: camlight.py [NAME], NAME a camera as named_cameras() gives it.
       camlight.py --unstick /dev/videoN: put a camera left on manual exposure
       back on its default mode, nothing else (the udev rule
       73-kite-camera.rules runs it when a camera appears, at boot too).
Exit status: 0 printed a value, 1 no usable camera, 3 the camera is busy
(another app has it: it is never disturbed).

Uses v4l2-ctl (v4l-utils, on the ISO). Nothing runs in between measurements:
autobright starts this only at sign-in, unlock, wake and "Measure now".
"""

import fcntl
import json
import math
import os
import re
import signal
import subprocess
import sys
import time

WIDTH, HEIGHT = 320, 240
AIM = 110               # luma 0..255 the exposure aims at
GOOD = (40, 200)        # a frame in this range is measured as it is
TRIES = 4
SKIP = 3                # frames dropped after a change, so it has settled
LOCK_WAIT = 15.0        # s a reading waits for another reading of its camera
MANUAL = 1              # V4L2_EXPOSURE_MANUAL, the auto exposure menu's manual mode
IR_WORDS = re.compile(r"(^|[^a-z])(ir|infrared)([^a-z]|$)", re.I)
FRONT_WORDS = re.compile(r"(^|[^a-z])(front|user)([^a-z]|$)", re.I)
REAR_WORDS = re.compile(r"(^|[^a-z])(rear|back|world)([^a-z]|$)", re.I)


def log(text):
    print("camlight: %s" % text, file=sys.stderr, flush=True)


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def _usb_attr(folder, attr):
    """ATTR of the camera's device (the interface, then the USB device above
    it): physical_location/panel or removable. "" when not there."""
    device = os.path.join(folder, "device")
    for where in (device, os.path.join(device, "..")):
        value = _read(os.path.join(where, attr))
        if value:
            return value
    return ""


def cameras(root=None):
    """[(/dev/videoN, label, sysfs folder)] of the colour cameras, in node
    order: the first node (index 0) of each, infrared ones (Windows Hello)
    left out. From sysfs only, so cheap enough for the shell."""
    base = os.path.join(root or os.environ.get("KITE_SYS", "/sys"), "class", "video4linux")
    try:
        names = sorted(os.listdir(base), key=lambda n: int(re.sub(r"\D", "", n) or 0))
    except OSError:
        return []
    found = []
    for name in names:
        if not name.startswith("video"):
            continue
        folder = os.path.join(base, name)
        if _read(os.path.join(folder, "index")) not in ("", "0"):
            continue
        label = _read(os.path.join(folder, "name"))
        if IR_WORDS.search(label):
            continue
        found.append(("/dev/" + name, label, folder))
    return found


def camera_name(label, node):
    """The name shown for a camera: its label up to the first colon ("FJ
    Camera: FJ Camera" -> "FJ Camera"), or the node when it has none."""
    return label.split(":", 1)[0].strip() or node


def named_cameras(root=None):
    """[(name, /dev/videoN)] of the colour cameras, sysfs only. The name is
    what Settings shows and what the owner's choice stores (node numbers can
    change between starts); two cameras of one name get " 2", " 3" ..."""
    out, seen = [], {}
    for dev, label, _folder in cameras(root):
        name = camera_name(label, os.path.basename(dev))
        seen[name] = seen.get(name, 0) + 1
        out.append((name if seen[name] == 1 else "%s %d" % (name, seen[name]), dev))
    return out


def any_camera(root=None):
    """True when there is a colour camera to measure with (no v4l2-ctl run)."""
    return bool(cameras(root))


def max_pixels(dev):
    """Width x height of DEV's largest picture, or 0 when v4l2-ctl cannot tell."""
    try:
        out = run(["-d", dev, "--list-formats-ext"]).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    return max((int(w) * int(h) for w, h in re.findall(r"Size: \w+ (\d+)x(\d+)", out)), default=0)


def find_camera(root=None, pixels=None, name=None):
    """/dev/videoN of the camera that faces the user, or None.

    A tablet has a second colour camera on its back, which reads whatever it
    points at (often the table). In order: a name saying front/user wins and
    rear/back/world loses (Surface-style names); then the firmware's panel
    location (front wins, back loses); then built in over plugged in. When
    more than one is still level, the one with the smallest largest picture
    wins: the rear camera is the high-resolution one (Fujitsu FARQ27011: rear
    "FJ 5M Camera" 1920x1440, front "FJ Camera" 1280x720). Only then is
    v4l2-ctl asked (PIXELS, for tests).

    NAME (from named_cameras): that camera, when it is still here."""
    if name:
        for shown, dev in named_cameras(root):
            if shown == name:
                return dev
    found = cameras(root)
    if len(found) < 2:
        return found[0][0] if found else None

    def rank(entry):
        _dev, label, folder = entry
        named = -1 if FRONT_WORDS.search(label) else 1 if REAR_WORDS.search(label) else 0
        panel = _usb_attr(folder, os.path.join("physical_location", "panel"))
        placed = {"front": -1, "back": 1}.get(panel, 0)
        built_in = 1 if _usb_attr(folder, "removable") == "removable" else 0
        return (named, placed, built_in)

    best = min(rank(e) for e in found)
    level = [e for e in found if rank(e) == best]
    if len(level) == 1:
        return level[0][0]
    pixels = pixels or max_pixels
    sizes = [(pixels(dev) or float("inf"), i, dev) for i, (dev, _l, _f) in enumerate(level)]
    return min(sizes)[2]


CTRL = re.compile(r"^\s*(\w+)\s+0x[0-9a-f]+\s+\((\w+)\)\s*:\s*(.*)$")


def parse_ctrls(text):
    """`v4l2-ctl --list-ctrls` -> {name: {min, max, value, ...}}."""
    out = {}
    for line in text.splitlines():
        m = CTRL.match(line)
        if not m:
            continue
        fields = dict(re.findall(r"(\w+)=(-?\d+)", m.group(3)))
        out[m.group(1)] = {k: int(v) for k, v in fields.items()}
    return out


def luma_mean(frame):
    """Mean luma (0..255) of a YUYV frame: every other byte."""
    luma = frame[0::2]
    return sum(luma) / len(luma) if luma else 0.0


def light_value(mean, exposure):
    """log2(mean 0..1 / seconds); EXPOSURE in V4L2's 100 µs units."""
    return math.log2(max(mean, 0.5) / 255.0 / (max(exposure, 1) * 1e-4))


def next_exposure(exposure, mean, low, high):
    """The exposure that should bring MEAN to AIM, within LOW..HIGH."""
    factor = AIM / max(mean, 1.0)
    factor = min(8.0, max(0.125, factor))
    return int(min(high, max(low, round(exposure * factor))))


def is_good(mean):
    return GOOD[0] <= mean <= GOOD[1]


# ------------------------------------------------------------ the camera --
def run(args, binary=False):
    return subprocess.run(["v4l2-ctl"] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=10, check=False, text=not binary)


def set_ctrl(dev, name, value):
    """True when v4l2-ctl took the value."""
    return run(["-d", dev, "--set-ctrl=%s=%d" % (name, value)]).returncode == 0


# ------------------------------------------- the settings a reading found --
def state_dir():
    """Where a reading notes the camera's own settings: the user's runtime
    folder, emptied at sign-out and shutdown."""
    return os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()


def _state_path(dev):
    return os.path.join(state_dir(), "kite-camlight-%s.json" % os.path.basename(dev))


def _camera_label(dev):
    return _read(os.path.join(os.environ.get("KITE_SYS", "/sys"), "class", "video4linux",
                              os.path.basename(dev), "name"))


def _note(dev, saved):
    """Note SAVED ({exposure name: value, auto name: value}, exposure first)
    before the camera is changed. A note that cannot be written is logged:
    the reading still puts the settings back unless it is killed."""
    path = _state_path(dev)
    try:
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump({"camera": _camera_label(dev), "controls": list(saved.items())}, f)
        os.replace(path + ".new", path)
    except OSError as e:
        log("cannot note the camera's settings: %s" % e)


def _put_back(dev, saved):
    """Write SAVED back in its order; forget the note only when every value
    was taken, so a failed write is tried again by the next reading."""
    ok = all([set_ctrl(dev, name, value) for name, value in saved.items()])
    if ok:
        try:
            os.unlink(_state_path(dev))
        except OSError:
            pass
    return ok


def _lock(dev):
    """Hold DEV's reading lock until the returned file is closed (or the
    process ends, killed too). Waits up to LOCK_WAIT s for another reading of
    the camera, then raises LookupError. None when the lock file cannot be
    opened: the reading goes on unguarded, as before."""
    path = os.path.join(state_dir(), "kite-camlight-%s.lock" % os.path.basename(dev))
    try:
        f = open(path, "a")
    except OSError as e:
        log("cannot open %s: %s" % (path, e))
        return None
    deadline = time.monotonic() + LOCK_WAIT
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except BlockingIOError:
            if time.monotonic() >= deadline:
                f.close()
                raise LookupError("another reading of this camera did not finish")
            time.sleep(0.1)


def heal(dev):
    """Put back what a reading that was stopped (killed, signed out mid-way)
    left on DEV. True when there was a note and it was put back."""
    path = _state_path(dev)
    try:
        with open(path, encoding="utf-8") as f:
            note = json.load(f)
        saved = {str(name): int(value) for name, value in note["controls"]}
        camera = note.get("camera", "")
    except FileNotFoundError:
        return False
    except (OSError, ValueError, TypeError, KeyError):
        log("dropping an unreadable note %s" % path)
        try:
            os.unlink(path)
        except OSError:
            pass
        return False
    if camera != _camera_label(dev):
        # Another camera has this node now: the note is not about it.
        log("dropping the note for %r: %s is %r now" % (camera, dev, _camera_label(dev)))
        try:
            os.unlink(path)
        except OSError:
            pass
        return False
    log("%s: putting back the settings a stopped reading left" % dev)
    return _put_back(dev, saved)


def grab(dev, skip):
    """The last frame as bytes, or None (busy, or no YUYV)."""
    fmt = run(["-d", dev, "--set-fmt-video=width=%d,height=%d,pixelformat=YUYV" % (WIDTH, HEIGHT),
               "--get-fmt-video"])
    if fmt.returncode != 0 or "YUYV" not in fmt.stdout:
        return None
    w = re.search(r"Width/Height\s*:\s*(\d+)/(\d+)", fmt.stdout)
    size = int(w.group(1)) * int(w.group(2)) * 2 if w else WIDTH * HEIGHT * 2
    got = run(["-d", dev, "--stream-mmap=2", "--stream-skip=%d" % skip, "--stream-count=1",
               "--stream-to=-"], binary=True)
    if got.returncode != 0 or len(got.stdout) < size:
        return None
    return got.stdout[-size:]


def measure(dev):
    """The light value, or raises LookupError (busy or unusable)."""
    lock = _lock(dev)
    try:
        return _measure(dev)
    finally:
        if lock is not None:
            lock.close()


def exposure_names(ctrls):
    """(exposure name, auto exposure name) of CTRLS, or None when the camera
    has no settable exposure. Newer kernels name them exposure_time_absolute
    and auto_exposure, older ones exposure_absolute and exposure_auto."""
    exp_name = next((n for n in ("exposure_time_absolute", "exposure_absolute") if n in ctrls), None)
    auto_name = next((n for n in ("auto_exposure", "exposure_auto") if n in ctrls), None)
    if exp_name is None or auto_name is None:
        return None
    return exp_name, auto_name


def own_settings(ctrls, exp_name, auto_name):
    """The settings to put back after a reading, exposure first (once auto
    exposure is back on, the driver marks the exposure inactive and ignores
    the write): what the camera has now, unless that is manual exposure where
    the camera's default is not. Then something left it there (a reading
    whose note went with a sign-out or restart, as the Fujitsu's front camera
    showed on 2026-12-22, or another program) and the camera's defaults go
    back instead, or every app would keep seeing a dark picture."""
    exp, auto = ctrls[exp_name], ctrls[auto_name]
    default = auto.get("default", auto["value"])
    if auto["value"] == MANUAL and default != MANUAL:
        value = exp.get("default", exp["value"])
        return {exp_name: max(exp["min"], min(exp["max"], value)), auto_name: default}
    return {exp_name: exp["value"], auto_name: auto["value"]}


def unstick(dev):
    """Put DEV back on its default exposure mode when it was left on manual
    (own_settings); nothing else is touched. True when it was changed and
    the camera took it."""
    ctrls = parse_ctrls(run(["-d", dev, "--list-ctrls"]).stdout)
    names = exposure_names(ctrls)
    if names is None:
        return False
    exp_name, auto_name = names
    want = own_settings(ctrls, exp_name, auto_name)
    if want[auto_name] == ctrls[auto_name]["value"]:
        return False
    log("%s was left on manual exposure: putting back its default" % dev)
    return all([set_ctrl(dev, name, value) for name, value in want.items()])


def _measure(dev):
    """measure(), with DEV's reading lock held."""
    heal(dev)                       # before reading the controls it would save
    ctrls = parse_ctrls(run(["-d", dev, "--list-ctrls"]).stdout)
    names = exposure_names(ctrls)
    first = grab(dev, 1)            # fails at once if another app streams
    if first is None:
        raise LookupError("busy")
    if names is None:
        # No fixed exposure here: the auto-exposed picture's mean alone
        # would read every room as mid grey, so it is no measure of light.
        raise LookupError("this camera's exposure cannot be set")
    exp_name, auto_name = names
    exp = ctrls[exp_name]
    saved = own_settings(ctrls, exp_name, auto_name)
    if saved[auto_name] != ctrls[auto_name]["value"]:
        log("%s was left on manual exposure: its default goes back afterwards" % dev)
    exposure = max(exp["min"], min(exp["max"], exp["value"] or 100))
    _note(dev, saved)
    try:
        set_ctrl(dev, auto_name, 1)                 # manual
        mean = 0.0
        for _ in range(TRIES):
            set_ctrl(dev, exp_name, exposure)
            frame = grab(dev, SKIP)
            if frame is None:
                raise LookupError("busy")
            mean = luma_mean(frame)
            if is_good(mean):
                break
            better = next_exposure(exposure, mean, exp["min"], exp["max"])
            if better == exposure:
                break                               # at the end of its range
            exposure = better
        return light_value(mean, exposure)
    finally:
        _put_back(dev, saved)


def _stop(signum, _frame):
    # SIGTERM and SIGHUP end Python without running `finally`; leave through
    # SystemExit instead, so measure() puts the camera's settings back.
    raise SystemExit(128 + signum)


def main(argv):
    """camlight.py [NAME]: measure with the camera of that name (as
    named_cameras gives it), or the one that faces the user."""
    if len(argv) > 1 and argv[1] == "--unstick":
        if len(argv) != 3 or not re.fullmatch(r"/dev/video\d+", argv[2]):
            log("usage: camlight.py --unstick /dev/videoN")
            return 2
        try:
            unstick(argv[2])
        except (OSError, subprocess.SubprocessError) as e:
            log("%s: %s" % (argv[2], e))
            return 1
        return 0
    for signum in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, _stop)
    dev = find_camera(name=argv[1] if len(argv) > 1 else None)
    if dev is None:
        log("no colour camera")
        return 1
    try:
        print("%.3f" % measure(dev), flush=True)
    except LookupError as e:
        log("%s: %s" % (dev, e))
        return 3
    except (OSError, subprocess.SubprocessError) as e:
        log("%s: %s" % (dev, e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
