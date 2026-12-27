"""Screenshot: file names, window rectangles and command lines (no GTK)."""
import json
import os
import shutil
import subprocess
import time

OWN_APP_IDS = {"kite-screenshot", "kite-wallpaper", "kite-panel", "kite-popup", "kite-start", "kite-notify",
               "kite-osd", "kite-greeter", "kite-lock"}
DELAYS = (0, 3, 10)


def user_dir(key, fallback, env=None, home=None):
    """The XDG user folder KEY (PICTURES, VIDEOS): $XDG_<KEY>_DIR, else what
    xdg-user-dir says, else ~/FALLBACK."""
    env = os.environ if env is None else env
    home = home or os.path.expanduser("~")
    base = env.get("XDG_%s_DIR" % key)
    if not base:
        try:
            out = subprocess.run(["xdg-user-dir", key], capture_output=True, text=True, timeout=3).stdout.strip()
            base = out if out and out != home else None
        except (OSError, subprocess.SubprocessError):
            base = None
    return base or os.path.join(home, fallback)


def pictures_dir(env=None, home=None):
    return os.path.join(user_dir("PICTURES", "Pictures", env, home), "Screenshots")


def unique_name(folder, now=None, word="Screenshot", ext=".png"):
    """'Screenshot 2026-12-01 10-30-00.png' in FOLDER, never overwriting
    (a second in the same second gets ' (2)'). Screen recordings use
    WORD "Screen recording" and EXT ".mp4"."""
    stamp = time.strftime("%Y-%m-%d %H-%M-%S", time.localtime(now))
    path = os.path.join(folder, "%s %s%s" % (word, stamp, ext))
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, "%s %s (%d)%s" % (word, stamp, n, ext))
        n += 1
    return path


def window_rects(views, outputs=None, skip_app_ids=OWN_APP_IDS):
    """Rectangles (x, y, w, h, title) of ordinary visible windows from the
    list Wayfire's `window-rules/list-views` returns. Panels, wallpaper,
    minimised windows and those on another desktop are left out. A window's
    place counts from its own screen's corner; OUTPUTS (`list-outputs`) say
    where that is, for slurp and grim count over all screens."""
    rects = []
    screens = {o.get("id"): o["geometry"] for o in outputs or []
               if isinstance(o, dict) and isinstance(o.get("geometry"), dict)}
    for v in views or []:
        if not isinstance(v, dict) or v.get("app-id") in skip_app_ids:
            continue
        if v.get("layer") not in (None, "workspace") or not v.get("mapped", True) or v.get("minimized"):
            continue
        if v.get("role") not in (None, "toplevel"):
            continue
        g = v.get("geometry") or {}
        w, h = int(g.get("width", 0)), int(g.get("height", 0))
        if w <= 0 or h <= 0:
            continue
        x, y = int(g.get("x", 0)), int(g.get("y", 0))
        screen = screens.get(v.get("output-id"))
        if screen:
            if not 0 <= x + w // 2 < int(screen.get("width", 0)):
                continue                        # on another desktop
            x, y = x + int(screen.get("x", 0)), y + int(screen.get("y", 0))
        rects.append((x, y, w, h, str(v.get("title") or v.get("app-id") or "")))
    return rects


def slurp_input(rects):
    """The lines slurp reads to let the person pick one of the rectangles."""
    return "".join("%d,%d %dx%d\n" % (x, y, w, h) for x, y, w, h, _t in rects or ())


def parse_geometry(text):
    """'10,20 300x200' -> (10, 20, 300, 200) or None."""
    try:
        pos, size = text.strip().split(" ")
        x, y = pos.split(",")
        w, h = size.split("x")
        x, y, w, h = int(x), int(y), int(w), int(h)
    except ValueError:
        return None
    return (x, y, w, h) if w > 0 and h > 0 else None


def grim_command(out_path, geometry=None):
    cmd = ["grim"]
    if geometry:
        cmd += ["-g", "%d,%d %dx%d" % geometry]
    return cmd + [out_path]


def tools_missing():
    """Names of the programs needed that are not installed."""
    return [t for t in ("grim", "slurp") if shutil.which(t) is None]


def list_windows(kite_wf="kite-wf"):
    """Ask the compositor for its windows; None when it cannot say."""
    exe = shutil.which(kite_wf) or "/usr/bin/kite-wf"
    try:
        views, outputs = (json.loads(subprocess.run([exe, "call", "window-rules/" + what], capture_output=True,
                                                    text=True, timeout=4).stdout)
                          for what in ("list-views", "list-outputs"))
        return window_rects(views, outputs)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
