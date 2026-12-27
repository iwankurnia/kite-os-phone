#!/usr/bin/env python3
"""Films KiteOS's desktop and checks it by numbers: movements do not jump, begin
and end exactly on the desktop, and what is behind something never shows; and
what the compositor promises beside that (the lock screen, a dark screen, X11
windows, the on-screen keyboard's news).

    scenes.py OUT [NAME ...]      in a running Wayfire (run.sh); NAME*30: thirty times
"""
import os
import subprocess
import sys
import tempfile
import time
import traceback

import ends
import film as F
import puppet as P
from film import H, S, W, bounds, differs, share

sys.path.insert(0, "/usr/lib/kite/shell")
RED, GREEN, BLUE, GREY = (200, 40, 40), (40, 160, 60), (50, 80, 200), (70, 70, 74)
PLAIN = (27, 42, 58)            # [core] background_color, and kitelock.ui.PLAIN
BAR = 48
CLOSE = 1.0 / S + 0.01          # one pixel of the screen


class Stage:
    """The desktop: a wallpaper and a taskbar; windows as asked."""

    def __init__(self, out):
        self.out = out
        self.path = os.environ["WAYFIRE_SOCKET"]
        self.ipc = F.Ipc(self.path)
        self.ipc.ask("film/start", dir="")
        self.park()                             # (and stipc's devices are known)
        self.c = P.Client(out)
        self.ipc.each = self.c.sync             # who hears nothing for a while is "Not responding" (kite-hang)
        self.checks, self.bad, self.scene = 0, [], ""
        self.paper = P.Layer(self.c, "wallpaper", "background")
        self.paper.draw(P.wallpaper(W, H))
        self.bar = P.Layer(self.c, "kite-panel-stand-in", "top", size=(0, BAR), anchor=2 | 4 | 8, zone=BAR)
        self.bar.draw(P.plain(W, BAR, GREY))
        self.windows = {}

    def park(self):
        """The pointer into the corner that the camera leaves out."""
        self.ipc.ask("stipc/move_cursor", x=W - 1, y=H - 1)

    def film(self, name):
        return F.Film(self.ipc, self.out, name)

    def ok(self, what, true, note=""):
        self.checks += 1
        if not true:
            self.bad.append(f"{self.scene}: {what} {note}")
            print(f"FAIL {self.scene}: {what} {note}", flush=True)
        return true

    def window(self, name, rgb, place=None, **more):
        """A window, open and still. PLACE: x, y, width, height."""
        w = P.Window(self.c, name, rgb, **more)
        self.windows[name] = w
        self.settle()
        w.id = self.view(name)["id"]
        if place:
            x, y, width, height = place
            self.ipc.ask("window-rules/configure-view", id=w.id, geometry=dict(x=x, y=y, width=width, height=height))
            self.settle()
        return w

    def view(self, title):
        return next((v for v in self.ipc.ask("window-rules/list-views") if v["title"] == title), None)

    def answer(self):
        """Every window draws what it was asked for."""
        for w in list(self.windows.values()):
            w.answer()

    def settle(self, n=120):
        f = self.film("-")
        for i in range(n):
            f.step(keep=False)
            time.sleep(0.004)       # Wayfire's own timers run on the real clock
            self.answer()
            if i > 8 and not any(f.painted[-4:]):
                break

    def wait(self, until, seconds=3.0):
        """In real time, with frames."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.film("-").step(keep=False)
            self.answer()
            if until():
                return True
            time.sleep(0.01)
        return False

    def reset(self):
        for w in list(self.windows.values()):
            w.gone()
        self.windows = {}
        self.settle()

    def desktop(self, x):
        self.ipc.ask("vswitch/set-workspace", x=x, y=0, **{"output-id": self.ipc.ask("window-rules/list-outputs")[0]["id"]})

    def picture(self):
        """The screen as it is, still."""
        self.c.sync()
        return self.film("-").step()

    def even(self, what, values, most):
        """No jump: from frame to frame it moves by at most MOST more or less than the frame before."""
        steps = [b - a for a, b in zip(values, values[1:])]
        jumps = [(i + 1, round(b - a, 2)) for i, (a, b) in enumerate(zip(steps, steps[1:])) if abs(b - a) > most]
        self.ok(f"{what} without a jump", not jumps, f"{jumps[:4]} of {[round(v, 1) for v in values]}")


def beside(a, b, by=CLOSE):
    return a is not None and b is not None and all(abs(p - q) <= by for p, q in zip(a, b))


# ------------------------------------------------------------------ scenes --

def windows_move(s):
    """A window grows as it opens, shrinks as it closes and flies to the taskbar and back: evenly, and it ends exactly."""
    desktop = s.picture()
    w = P.Window(s.c, "red", RED, size=(480, 320))
    s.windows["red"] = w
    f = s.film("open")
    f.step(1)
    n = f.until_still()
    whole = bounds(f.frames[-1], (100, 20, 20), 3)            # its dark bar at the top
    s.ok("open within a quarter of a second", 9 <= n <= 14, f"{n} frames")
    s.ok("at full size in the end", whole and abs(whole[2] - whole[0] - 480) <= CLOSE, str(whole))
    after = f.frames[-1]
    f.sheet()
    w.id = s.view("red")["id"]

    s.ipc.ask("kite-animate/frames", clear=True)
    f = s.film("minimise")
    f.step(1)
    s.ipc.ask("wm-actions/set-minimized", view_id=w.id, state=True)
    n = f.until_still()
    s.ok("minimised within a quarter of a second", 11 <= n <= 17, f"{n} frames")
    s.ok("nothing is left of it", differs(f.frames[-1], desktop)[0] <= 2, str(differs(f.frames[-1], desktop)))
    s.ok("its frames are counted", [r["name"] for r in s.ipc.ask("kite-animate/frames")["runs"]] == ["minimise"],
         str(s.ipc.ask("kite-animate/frames")))
    f.mark("back")
    s.ipc.ask("wm-actions/set-minimized", view_id=w.id, state=False)
    f.until_still()
    s.ok("back exactly where it was", differs(f.frames[-1], after)[0] <= 2, str(differs(f.frames[-1], after)))
    f.sheet()

    f = s.film("turned-back")           # taken back half way: from where it is, without a jump
    f.step(1)
    s.ipc.ask("wm-actions/set-minimized", view_id=w.id, state=True)
    f.step(5)
    f.mark("turned back")
    s.ipc.ask("wm-actions/set-minimized", view_id=w.id, state=False)
    f.until_still()
    here = f.marks["turned back"]
    a, b = (bounds(f.frames[i], RED, 60, 20) for i in (here - 1, here))
    s.ok("no jump where it turns", a is None or b is None or max(abs(p - q) for p, q in zip(a, b)) < 160, f"{a} {b}")
    s.ok("and it is back", differs(f.frames[-1], after)[0] <= 2, str(differs(f.frames[-1], after)))
    f.sheet()

    f = s.film("close")
    f.step(1)
    s.windows.pop("red").gone()
    n = f.until_still()
    s.ok("closed within a quarter of a second", 7 <= n <= 13, f"{n} frames")
    s.ok("the desktop as it was", differs(f.frames[-1], desktop)[0] <= 2, str(differs(f.frames[-1], desktop)))
    f.sheet()


def task_view(s):
    """Task view begins and ends as the desktop is, pixel for pixel, and what is in it moves evenly."""
    s.window("red", RED, (60, 60, 480, 320))
    s.window("green", GREEN, (400, 200, 500, 360))
    s.window("blue", BLUE, (700, 80, 300, 240))
    desktop = s.picture()
    s.ipc.ask("kite-overview/frames", clear=True)
    f = s.film("task-view")
    f.step(2)
    f.mark("open")
    s.ipc.ask("kite-overview/open")
    f.step(1, still=True)               # its very beginning
    s.ok("it begins as the desktop is, to the pixel", differs(f.frames[-1], desktop)[0] <= 3, str(differs(f.frames[-1], desktop)))
    f.step(1)
    first = differs(f.frames[-1], desktop)
    n = f.until_still()
    s.ok("open within 0.4 s", 8 <= n <= 24, f"{n} frames")
    open_ = f.frames[-1]
    begin, end = f.marks["open"], len(f.frames)
    s.ok("it does not jump away from the desktop", first[1] < 0.2 * F.PW * F.PH, str(first))
    boxes = [[bounds(p, c, 6, 90) for p in f.frames[begin:end]] for c in (RED, GREEN, BLUE)]
    s.ok("every window is seen in every frame", all(all(b) for b in boxes))
    for name, one in zip(("red", "green", "blue"), boxes):
        for side in range(4):
            s.even(f"{name}'s side {side}", [b[side] for b in one if b], 45)
    last = [one[-1] for one in boxes]
    apart = all(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1] for i, a in enumerate(last) for b in last[i + 1:])
    s.ok("side by side in the end", apart, str(last))
    s.ok("nothing is copied that is one surface", not any(w["copied"] for w in s.ipc.ask("kite-overview/state")["windows"]))
    s.ok("smaller than they are", all(b[2] - b[0] < w for b, w in zip(last, (480, 500, 300.5))), str(last))
    f.sheet()
    f = s.film("task-view-close")
    f.step(1)
    s.ipc.ask("kite-overview/close")
    f.until_still()
    s.ok("shut, the desktop is as it was", differs(f.frames[-1], desktop)[0] <= 2, str(differs(f.frames[-1], desktop)))
    before = next(i for i in reversed(range(len(f.frames))) if differs(f.frames[i], desktop)[0] > 2)
    s.ok("its last step is a small one", differs(f.frames[before], desktop)[1] < 0.1 * F.PW * F.PH, str(differs(f.frames[before], desktop)))
    s.ok("and so is the first", differs(f.frames[1], open_)[1] < 0.35 * F.PW * F.PH, str(differs(f.frames[1], open_)))
    runs = [r["name"] for r in s.ipc.ask("kite-overview/frames")["runs"]][:2]
    s.ok("its frames are counted", runs == ["open", "close"], str(runs))
    f.sheet()


def locked(s):
    """The lock screen's one picture is there at once, and nothing of the desktop before, between or after."""
    s.window("red", RED, (100, 100, 480, 320))
    s.c.lock()                          # it has asked for its surface and drawn nothing
    s.wait(lambda: s.c.locked)
    f = s.film("locked")
    f.step(3)
    s.ok("locked before it has drawn: the plain colour, no desktop", share(f.frames[-1], PLAIN, 3) > 0.999, str(share(f.frames[-1], PLAIN, 3)))
    s.c.lock_page.draw(P.plain(W, H, BLUE))
    f.mark("drawn")
    f.step(2)
    s.ok("its first picture is there at once", share(f.frames[-1], BLUE, 3) > 0.999, str(share(f.frames[-1], BLUE, 3)))
    s.c.unlock()
    f.mark("unlocked")
    f.step(3)
    s.ok("and the desktop after it", bounds(f.frames[-1], RED) is not None)
    f.sheet()


def lock_page_dies(s):
    """It is killed: the plain colour, and nobody reaches the desktop until the next one is there and unlocks."""
    w = s.window("red", RED, (100, 100, 480, 320))
    before = s.picture()
    p = subprocess.Popen([sys.executable, "-B", os.path.join(os.path.dirname(os.path.abspath(__file__)), "locker.py"), s.out],
                         stdout=subprocess.PIPE, text=True)
    try:
        s.wait(lambda: share(s.picture(), BLUE, 3) > 0.99, 10)
        s.ok("another program's lock screen", share(s.picture(), BLUE, 3) > 0.999)
    finally:
        p.kill()
        p.wait()
    f = s.film("lock-dies")
    for _ in range(12):
        f.step()
        time.sleep(0.02)
    s.ok("no frame of the desktop", all(bounds(i, RED) is None for i in f.frames))
    s.ok("the plain colour alone", share(f.frames[-1], PLAIN, 3) > 0.999, str(share(f.frames[-1], PLAIN, 3)))
    s.c.keys.clear()
    s.c.presses.clear()
    s.ipc.ask("stipc/move_cursor", x=300, y=300)
    for state in ("press", "release"):
        s.ipc.ask("stipc/feed_button", combo="BTN_LEFT", mode=state)
    for state in (True, False):
        s.ipc.ask("stipc/feed_key", key="KEY_A", state=state)
    s.c.sync()
    s.ok("no key and no click gets through", not s.c.keys and not s.c.presses and s.c.focus is None,
         f"{s.c.keys} {s.c.presses} {s.c.focus}")
    s.c.lock()
    s.c.lock_page.draw(P.plain(W, H, GREEN))
    s.wait(lambda: s.c.locked)
    f.step(2)
    s.ok("the next lock screen is seen", share(f.frames[-1], GREEN, 3) > 0.999, str(share(f.frames[-1], GREEN, 3)))
    f.sheet()
    s.c.unlock()
    s.settle()
    s.park()
    s.settle()
    s.ok("unlocked, the desktop is as it was", differs(s.picture(), before)[0] <= 2, str(differs(s.picture(), before)))
    s.ok("the window has the keyboard again", s.c.focus == w.name, str(s.c.focus))


def dark_screen(s):
    """What keeps the screen awake and what does not: only somebody at the computer lights a dark screen."""
    w = s.window("red", RED)

    def dark():
        return s.ipc.ask("kite-power-key/state")["screen_off"]

    def key(name="KEY_A"):
        for state in (True, False):
            s.ipc.ask("stipc/feed_key", key=name, state=state)

    def idle(seconds):
        s.ipc.ask("wayfire/set-config-options", **{"idle/dpms_timeout": seconds})
    try:
        idle(1)
        s.ok("dark in its time", s.wait(dark))
        video = s.c.inhibitors.create_inhibitor(w.surface)
        s.c.sync()
        s.ok("a video that begins in the dark leaves it dark", dark())
        key()
        s.ok("a key lights it all the same", not dark())
        s.ok("and it stays lit while the video is on", not s.wait(dark, 1.6))
        video.destroy()
        s.c.sync()
        s.ok("dark in its time after the video", s.wait(dark))
        video = s.c.inhibitors.create_inhibitor(w.surface)
        s.c.sync()
        video.destroy()
        s.c.sync()
        s.ok("a video that ends in the dark lights nothing", dark())
        idle(2)
        s.ok("nor does another time", dark())
        key("KEY_POWER")
        s.ok("the power button lights it", not dark())
        idle(-1)
        s.ipc.ask("kite-power-key/screen-off")
        s.ok("off by the button", dark())
        time.sleep(0.4)
        video = s.c.inhibitors.create_inhibitor(w.surface)
        s.c.sync()
        key("KEY_POWER")
        s.ok("and on by it, whatever keeps the screen awake", not dark())
        video.destroy()
    finally:
        idle(-1)
        s.ipc.ask("kite-power-key/screen-on")


def field_kinds(s):
    """KiteOS's on-screen keyboard hears with the field what it is for."""
    from kiteshell import oskwl
    s.window("red", RED)
    heard = []
    k = oskwl.ImeClient(lambda hint, purpose: heard.append(("field", purpose)), lambda: heard.append(("left",)))
    k.on_content = lambda hint, purpose: heard.append(("kind", purpose, hint))
    try:
        def listen():
            k.lib.wl_display_roundtrip(k.display)
            now, heard[:] = heard[:], []
            return now
        listen()
        s.c.sync()
        s.c.enter_field(2)              # digits
        got = listen()
        s.ok("a field for digits says so at once", got[:1] == [("field", 0)] and got[-1] == ("kind", 2, 0), str(got))
        s.c.leave_field()
        s.c.enter_field(8, 0x40)        # a password, hidden
        got = listen()
        s.ok("so does the next one", got[-1] == ("kind", 8, 0x40), str(got))
        k.close()                       # the keyboard is restarted: it hears of the field that has the focus
        k = oskwl.ImeClient(lambda hint, purpose: heard.append(("field", purpose)), lambda: None)
        k.on_content = lambda hint, purpose: heard.append(("kind", purpose, hint))
        got = listen()
        s.ok("a keyboard that starts later as well", k.purpose == 8 or got[-1:] == [("kind", 8, 0x40)], f"{k.purpose} {got}")
        s.c.leave_field()
    finally:
        k.close()


X_ONCE = """
import ctypes, ctypes.util, sys, time
X = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
X.XOpenDisplay.restype = ctypes.c_void_p
X.XCreateSimpleWindow.restype = ctypes.c_ulong
X.XCreateSimpleWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong] + [ctypes.c_int] * 2 + [ctypes.c_uint] * 3 + [ctypes.c_ulong] * 2
for f in (X.XMapWindow, X.XDefaultRootWindow, X.XFlush, X.XSync, X.XStoreName, X.XClearWindow): f.argtypes = [ctypes.c_void_p]
X.XDefaultRootWindow.restype = ctypes.c_ulong
X.XMapWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
X.XStoreName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_char_p]
d = X.XOpenDisplay(None)
w = X.XCreateSimpleWindow(d, X.XDefaultRootWindow(d), 0, 0, 300, 200, 0, 0, 0x3250c8)   # a background and nothing more
X.XStoreName(d, w, b"once")
X.XMapWindow(d, w)
X.XFlush(d)
print("there", flush=True)
sys.stdin.readline()
"""


def x_draws_once(s):
    """An X11 program that draws once is seen, however its picture and its announcement cross."""
    display = s.ipc.ask("stipc/get_xwayland_display")["display"]
    seen, n, wide = 0, 12, 0
    for _ in range(n):
        p = subprocess.Popen([sys.executable, "-c", X_ONCE], env=dict(os.environ, DISPLAY=display), text=True,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        try:
            p.stdout.readline()
            seen += s.wait(lambda: s.view("once") is not None and share(s.picture(), BLUE, 6) > 0.02)
            s.settle()
            g = bounds(s.picture(), BLUE, 6, 40)
            wide = (g[2] - g[0]) * S if g else 0
        finally:
            p.kill()
            p.wait()
        s.wait(lambda: s.view("once") is None)
    s.ok("seen each time", seen == n, f"{seen} of {n}")
    s.ok("one pixel of it is one of the screen's, at any scale", abs(wide - 300) <= 2, str(wide))


GLOBALS = """
from pywayland.client import Display
names = []
d = Display()
d.connect()
d.get_registry().dispatcher["global"] = lambda r, name, interface, version: names.append(interface)
d.roundtrip()
print(" ".join(names))
"""


def sandboxed(s):
    """A program in a sandbox made as Flatpak makes it is not shown what is for the shell, the lock screen and the portals."""
    def ask(*sandbox):
        out = subprocess.run([*sandbox, sys.executable, "-B", "-c", GLOBALS], capture_output=True, text=True)
        s.ok("the program ran", out.returncode == 0, out.stderr[-400:])
        return set(out.stdout.split())
    private = ("zwlr_", "zwf_", "ext_session_lock", "zwp_virtual_keyboard", "zwp_input_method", "zwp_input_panel")
    free = ask()
    s.ok("a program of the session is shown all", sum(n.startswith(private) for n in free) >= 8, str(sorted(free)))
    run = os.environ["XDG_RUNTIME_DIR"]
    with open(os.path.join(s.out, "flatpak-info"), "w") as f:
        f.write("[Application]\nname=org.example.App\n")
    shut = ask("bwrap", "--unshare-user", "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", "--symlink", "usr/bin", "/bin",
               "--proc", "/proc", "--ro-bind", run, run, "--ro-bind", os.path.join(s.out, "flatpak-info"), "/.flatpak-info")
    s.ok("one in a sandbox nothing of that", not any(n.startswith(private) for n in shut), str(sorted(shut)))
    s.ok("and all the rest", {n for n in free if not n.startswith(private)} == shut, str(sorted(free ^ shut)))
    s.ok("what an app needs is there", {"xdg_wm_base", "wl_seat", "zwp_text_input_manager_v3", "zwp_idle_inhibit_manager_v1"} <= shut)


def minimised_video(s):
    """Who keeps the screen on does so while its window can be seen."""
    w = s.window("red", RED, (100, 100, 480, 320))

    def dark():
        return s.ipc.ask("kite-power-key/state")["screen_off"]

    def goes_dark():
        s.ipc.ask("kite-power-key/screen-on")
        s.ipc.ask("wayfire/set-config-options", **{"idle/dpms_timeout": 1})
        try:
            return s.wait(dark, 1.8)
        finally:
            s.ipc.ask("wayfire/set-config-options", **{"idle/dpms_timeout": -1})
            s.ipc.ask("kite-power-key/screen-on")
    s.ipc.ask("kite-overview/desktops", names=["One", "Two"])
    s.settle()
    s.c.inhibitors.create_inhibitor(w.surface)
    s.c.sync()
    s.ok("a video that is seen keeps the screen on", not goes_dark())
    s.ipc.ask("wm-actions/set-minimized", view_id=w.id, state=True)
    s.settle()
    s.ok("minimised it does not", goes_dark())
    s.ipc.ask("wm-actions/set-minimized", view_id=w.id, state=False)
    s.settle()
    s.ok("back again it does", not goes_dark())
    s.desktop(1)
    s.settle()
    s.ok("on another desktop it does not", goes_dark())
    s.desktop(0)
    s.settle()
    s.ok("on this one again it does", not goes_dark())
    free = s.c.compositor.create_surface()
    s.c.inhibitors.create_inhibitor(free)
    s.windows.pop("red").gone()
    s.settle()
    s.ok("one that belongs to no window (kite-powerd's) always", not goes_dark())
    free.destroy()
    s.c.sync()
    s.ok("and nothing is left over", goes_dark())
    s.ipc.ask("kite-overview/desktops", names=["One"])


def task_view_lives(s):
    """In Task view a window draws, is one with a video's surface, and closes: what is shown is what is there."""
    for name, rgb, x in (("red", RED, 60), ("green", GREEN, 700)):
        s.window(name, rgb, (x, 60, 480, 320))
    s.ipc.ask("kite-overview/open")
    s.settle()
    red, green = s.windows["red"], s.windows["green"]
    before = s.picture()
    red.draw(P.app(480, 320, BLUE))
    f = s.film("drawn")
    f.step(3)
    s.ok("what a window draws is seen", share(f.frames[-1], BLUE, 6) > 0.9 * share(before, RED, 6), str(share(f.frames[-1], BLUE, 6)))
    copied = lambda: {w["id"]: w["copied"] for w in s.ipc.ask("kite-overview/state")["windows"]}       # noqa: E731
    s.ok("without a copy", not copied()[red.id])
    part = P.Part(red, 100, 100, P.plain(200, 150, GREY))
    red.surface.damage_buffer(0, 0, 9, 9)
    red.surface.commit()
    s.c.sync()
    f.step(3)
    grey = share(f.frames[-1], GREY, 3) - share(before, GREY, 3)
    s.ok("a surface that comes into it is seen as well", grey > 0.005, str(grey))
    s.ok("by a copy", copied()[red.id] and not copied()[green.id], str(copied()))
    part.gone()
    red.surface.commit()
    f.step(3)
    s.ok("and goes again", share(f.frames[-1], GREY, 3) - share(before, GREY, 3) < 0.0005)
    f = s.film("closes")
    f.step(1)
    s.windows.pop("green").gone()
    f.until_still()
    there = [differs(p, f.frames[-1])[1] / F.PW / F.PH for p in f.frames]
    s.ok("a window that closes fades, it is not cut off", there[2] > 0.02 and share(f.frames[2], GREEN, 6) < share(f.frames[0], GREEN, 6),
         str([round(t, 3) for t in there]))
    f.sheet()
    s.ipc.ask("kite-overview/close")
    s.settle()
    red.draw(P.app(480, 320, RED))
    s.ok("and the desktop after it is right", bounds(s.picture(), RED) is not None)


def in_time(s, f, n):
    """N frames in real time, for what fades by the real clock."""
    for _ in range(n):
        f.step()
        time.sleep(0.015)


def cards(s):
    """Alt+Tab's card and the taskbar's previews come and go, and leave the desktop as it was."""
    a, b = s.window("red", RED, (60, 60, 480, 320)), s.window("green", GREEN, (400, 200, 500, 360))
    desktop = s.picture()
    mid = slice(int(F.PH * .4), int(F.PH * .6)), slice(int(F.PW * .5), int(F.PW * .68))
    f = s.film("alt-tab")
    f.step(1)
    s.ipc.ask("kite-switcher/next")
    in_time(s, f, 14)
    s.ok("the card is there", differs(f.frames[-1], desktop)[1] > 0.05 * F.PW * F.PH)
    s.ok("with a picture of the one behind", share(f.frames[-1][mid], RED) > share(desktop[mid], RED) + 0.05)
    s.ipc.ask("kite-switcher/cancel")
    in_time(s, f, 16)
    s.ok("cancelled, the desktop is as it was", differs(f.frames[-1], desktop)[0] <= 2, str(differs(f.frames[-1], desktop)))
    s.ipc.ask("kite-switcher/next")
    in_time(s, f, 8)
    s.ipc.ask("kite-switcher/commit")
    in_time(s, f, 16)
    s.c.sync()
    s.ok("the other window has the keyboard", s.c.focus == "red", str(s.c.focus))
    f.sheet()
    desktop = s.picture()
    f = s.film("previews")
    f.step(1)
    s.ipc.ask("kite-peek/show", view_ids=[a.id, b.id], anchor=dict(x=W // 2 - 20, y=H - BAR, width=40, height=BAR))
    in_time(s, f, 16)
    s.ok("the previews are there", differs(f.frames[-1], desktop)[1] > 0.02 * F.PW * F.PH)
    s.ipc.ask("kite-peek/hide")
    in_time(s, f, 60)
    s.ok("and go without a trace", differs(f.frames[-1], desktop)[0] <= 2, str(differs(f.frames[-1], desktop)))
    f.sheet(every=4)


def snapped(s):
    """A window goes to a half, to the whole of the screen and to the other half: never a frame without it, and exactly."""
    s.window("red", RED, (200, 120, 500, 360))
    f = s.film("snap")
    f.step(1)
    where = {"left": (0, 0, W / 2, H - BAR), "whole": (0, 0, W, H - BAR), "right": (W / 2, 0, W, H - BAR)}
    for name, key in (("left", "KEY_LEFT"), ("whole", "KEY_UP"), ("right", "KEY_RIGHT")):
        f.mark(name)
        for k, down in (("KEY_LEFTMETA", True), (key, True), (key, False), ("KEY_LEFTMETA", False)):
            s.ipc.ask("stipc/feed_key", key=k, state=down)
        for _ in range(30):
            f.step()
            time.sleep(0.015)
            s.answer()
        g = bounds(f.frames[-1], RED, 6, 60)
        x, y, right, bottom = where[name]
        s.ok(f"{name}: its place", beside(g, (x, y + 40, right, bottom), 2 * CLOSE), str(g))
    s.ok("seen in every frame", all(share(p, RED, 60) > 0.03 for p in f.frames))
    f.sheet(every=3)


rounds = 0


def hostile(s):
    """Windows, Task view, cards, desktops, a lock screen and clicks in no order at all: it stands, and works afterwards."""
    import random
    ask = s.ipc.ask

    def soft(method, **data):
        """Refused is an answer too."""
        try:
            return ask(method, **data)
        except RuntimeError:
            return None
    global rounds
    count = int(os.environ.get("SEEDS", "3"))
    first, rounds = rounds, rounds + count             # hostile*5: other ones each time
    out = ask("window-rules/list-outputs")[0]["name"]
    for seed in range(first, first + count):
        r = random.Random(seed)
        f = s.film("-")
        parts, locked, n = [], False, 0
        inhibitors = []
        for turn in range(260):
            names = list(s.windows)
            w = s.windows[r.choice(names)] if names else None
            what = r.randrange(25)
            if what < 4 and len(names) < 7:
                n += 1
                w = P.Window(s.c, f"h{seed}.{n}", (r.randrange(256), 90, 90), size=(r.randrange(60, 900), r.randrange(60, 600)))
                w.id = (s.view(w.name) or {}).get("id", 0)
                s.windows[w.name] = w
            elif what < 6 and w:
                for p in [p for p in parts if p.over is w]:
                    parts.remove(p)
                    p.gone()
                for i in [i for i in inhibitors if i[0] is w]:
                    inhibitors.remove(i)
                    i[1].destroy()
                s.windows.pop(w.name).gone()
            elif what == 6:
                soft("kite-overview/" + r.choice(["open", "open", "close", "add", "close-selected", "activate"]))
            elif what == 7:
                soft("kite-overview/step", by=r.choice([-1, 1]))
            elif what == 8:
                soft("kite-overview/desktops", names=[""] * r.randrange(1, 5))
            elif what == 9:
                soft("kite-switcher/" + r.choice(["next", "next", "prev", "commit", "cancel"]))
            elif what == 10 and names:
                soft("kite-peek/show", view_ids=[v.id for v in s.windows.values()], anchor=dict(x=r.randrange(W), y=H - BAR, width=40, height=BAR))
            elif what == 11:
                soft("kite-peek/hide")
            elif what == 12 and w:
                soft("wm-actions/set-minimized", view_id=w.id, state=r.random() < 0.6)
            elif what == 13 and w:
                soft("wm-actions/set-fullscreen", view_id=w.id, state=r.random() < 0.5)
            elif what == 14 and w:
                soft("window-rules/configure-view", id=w.id, geometry=dict(
                    x=r.randrange(-200, W), y=r.randrange(-50, H), width=r.randrange(60, W), height=r.randrange(60, H)))
            elif what == 15 and w and len(parts) < 6:
                p = P.Part(w, r.randrange(-50, 200), r.randrange(-50, 200), P.plain(120, 80, (90, r.randrange(256), 90)))
                p.over = w
                parts.append(p)
            elif what == 16 and parts:
                parts.pop(r.randrange(len(parts))).gone()
            elif what == 17 and w:
                w.draw(P.app(*w.drawn, (90, 90, r.randrange(256))))
            elif what == 18:
                soft("stipc/move_cursor", x=r.randrange(W), y=r.randrange(H))
                soft("stipc/feed_button", combo="BTN_LEFT", mode=r.choice(["press", "release", "full"]))
            elif what == 19:
                for k in r.sample(["KEY_LEFTMETA", "KEY_TAB", "KEY_ESC", "KEY_LEFT", "KEY_UP", "KEY_A"], 2):
                    soft("stipc/feed_key", key=k, state=True)
                    f.step(keep=False)
                    soft("stipc/feed_key", key=k, state=False)
            elif what == 20:
                if locked:
                    s.c.unlock()
                else:
                    s.c.lock()
                    if r.random() < 0.7:
                        s.c.lock_page.draw(P.plain(*s.c.lock_size, BLUE))
                locked = not locked
            elif what == 21 and w:
                inhibitors.append((w, s.c.inhibitors.create_inhibitor(w.surface)))
            elif what == 22:
                soft("kite-power-key/" + r.choice(["screen-off", "screen-on"]))
            elif what == 23:
                soft("kite-cover/" + r.choice(["show", "hold", "release"]))
            elif what == 24:            # turned, as a tablet is: announced and at once done, or only one of the two
                if r.random() < 0.8:
                    soft("kite-rotate/prepare")
                    f.step(r.randrange(3), keep=False)
                if r.random() < 0.8:
                    soft("wayfire/set-config-options", **{f"output:{out}/transform": r.choice(["normal", "90", "180", "270"])})
            f.step(r.randrange(4), keep=False)
            if r.random() < 0.8:
                s.answer()
        soft("stipc/feed_button", combo="BTN_LEFT", mode="release")
        soft("wayfire/set-config-options", **{f"output:{out}/transform": "normal"})
        soft("kite-cover/release")
        soft("kite-power-key/screen-on")
        soft("kite-switcher/cancel")
        soft("kite-peek/hide")
        soft("kite-overview/close")
        if locked:
            s.c.unlock()
        for p in parts:
            p.gone()
        for _, i in inhibitors:
            i.destroy()
        s.reset()
        soft("kite-overview/desktops", names=[""])
        s.park()
        s.wait(lambda: False, 1.2)
        s.window("after", GREEN, (100, 100, 480, 320))
        g = bounds(s.picture(), GREEN, 6, 60)
        s.ok(f"seed {seed}: a window opens as ever", beside(g, (100, 140, 580, 420)), str(g))
        s.reset()


X_DIALOG = """
import sys
from Xlib import X, Xatom, display
d = display.Display()
root = d.screen().root
def window(name, over=None):
    w = root.create_window(200, 200, 300, 200, 0, X.CopyFromParent, background_pixel=0x3250c8, event_mask=X.StructureNotifyMask)
    w.set_wm_name(name)
    w.set_wm_class(name, name)
    w.change_property(d.intern_atom("_NET_WM_WINDOW_TYPE"), Xatom.ATOM, 32, [d.intern_atom("_NET_WM_WINDOW_TYPE_" + ("DIALOG" if over else "NORMAL"))])
    if over:
        w.set_wm_transient_for(over)
    w.map()
    d.sync()
    return w
main = window("x-main")
print("main", flush=True)
sys.stdin.readline()
question = window("x-question", main)
print("question", flush=True)
sys.stdin.readline()
question.destroy()
d.sync()
sys.stdin.readline()
"""


def dialog_closes(s):
    """A question that closes with the keyboard gives it to its own window, and to nobody else's; one without it changes nothing."""
    def has():
        info = s.ipc.ask("window-rules/get-focused-view")["info"]
        return info and info["title"]

    def turn(w):
        s.ipc.ask("window-rules/focus-view", id=w.id)
        s.settle()

    def away(name):
        s.windows.pop(name).gone()
        s.settle()

    def keyboard(what, name):
        s.ok(what, has() == name and s.c.focus == name, f"{has()} / {s.c.focus}, not {name}")

    def three(parent="main"):
        """The window used longest ago has the question; the question has just been brought forward again."""
        s.reset()
        main = s.window("main", RED, (60, 60, 500, 400))
        s.window("question", BLUE, parent=main, size=(300, 200))
        s.window("other", GREEN, (600, 100, 500, 400))
        keyboard("the window opened last has the keyboard", "other")
        turn(main)
        keyboard("a window with a question open over it gives it the keyboard", "question")
        return main

    three()
    away("question")
    keyboard("the question closes: its window has the keyboard", "main")
    away("main")
    keyboard("and then the one used before", "other")

    three()
    s.ipc.ask("kite-switcher/next")
    s.ipc.ask("kite-switcher/commit")
    s.settle()
    keyboard("Alt+Tab goes to the window used before, not to the question's own", "other")

    main = three()
    s.window("sure?", GREY, parent=s.windows["question"], size=(200, 120))
    turn(s.windows["other"])
    turn(main)
    keyboard("a question of a question comes first", "sure?")
    away("sure?")
    keyboard("the inner one closes: the outer one", "question")
    away("question")
    keyboard("the outer one closes: the window", "main")

    main = three()
    s.window("second", GREY, parent=main, size=(200, 120))
    turn(s.windows["other"])
    turn(main)
    front = has()
    away(front)
    keyboard("of two questions the one that is left", "question" if front == "second" else "second")

    three()
    turn(s.windows["other"])
    away("question")
    keyboard("a question without the keyboard closes: nothing changes", "other")
    away("other")
    keyboard("and the window is next", "main")

    three()
    s.windows.pop("question").gone(sync=False)
    away("main")
    keyboard("a window that goes with its question", "other")

    main = three()
    s.ipc.ask("wm-actions/set-minimized", view_id=main.id, state=True)
    s.settle()
    away("question")
    keyboard("the question of a minimised window", "other")
    s.ok("the window stays minimised", s.view("main")["minimized"])

    # The window on another desktop, its question on this one
    s.ipc.ask("kite-overview/desktops", names=["", ""])
    main = three()
    s.ipc.ask("window-rules/configure-view", id=main.id, geometry=dict(x=W + 60, y=60, width=500, height=400))
    s.ipc.ask("window-rules/configure-view", id=s.windows["question"].id, geometry=dict(x=100, y=100, width=300, height=200))
    s.settle()
    turn(s.windows["other"])
    s.ipc.ask("window-rules/focus-view", id=s.windows["question"].id)
    s.settle()
    away("question")
    keyboard("the window is on another desktop: the one used last on this", "other")
    s.ok("and the desktop stays", s.ipc.ask("window-rules/list-outputs")[0]["workspace"]["x"] == 0)
    s.reset()
    s.ipc.ask("kite-overview/desktops", names=[""])

    # Start, Quick settings: whoever has the keyboard keeps it
    three()
    panel = P.Layer(s.c, "kite-start", "top", size=(300, 300), anchor=0, zone=0, keyboard=1)
    panel.draw(P.plain(300, 300, GREY))
    s.settle()
    s.ok("a panel takes the keyboard", s.c.focus == "kite-start", str(s.c.focus))
    away("question")
    s.ok("a question closes under it: it keeps the keyboard", s.c.focus == "kite-start", str(s.c.focus))
    panel.gone()
    s.settle()
    keyboard("the panel closes: the question's window", "main")

    # A whole-screen window with a question
    main = three()
    s.ipc.ask("wm-actions/set-fullscreen", view_id=main.id, state=True)
    s.settle()
    away("question")
    keyboard("a window that fills the screen", "main")

    # X11
    s.reset()
    s.window("other", GREEN, (600, 100, 500, 400))
    p = subprocess.Popen([sys.executable, "-c", X_DIALOG], env=dict(os.environ, DISPLAY=s.ipc.ask("stipc/get_xwayland_display")["display"]),
                         text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def next_step():
        p.stdin.write("\n")
        p.stdin.flush()
    try:
        p.stdout.readline()
        s.wait(lambda: has() == "x-main")
        next_step()
        p.stdout.readline()
        s.ok("X11: a question gets the keyboard", s.wait(lambda: has() == "x-question"), str(has()))
        turn(s.windows["other"])
        s.ipc.ask("window-rules/focus-view", id=s.view("x-main")["id"])
        s.ok("X11: its window brought forward again", s.wait(lambda: has() == "x-question"), str(has()))
        next_step()
        s.wait(lambda: s.view("x-question") is None)
        s.ok("X11: the question closes: its window has the keyboard", s.wait(lambda: has() == "x-main"), str(has()))
    finally:
        p.kill()
        p.wait()
    s.wait(lambda: s.view("x-main") is None)


def crowd(s):
    """Badly behaved programs, five at a time and X11 ones, killed at random, with input, requests, screens that come and go: it stands."""
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crowd")
    seconds = os.environ.get("CROWD", "25")
    s.ipc.ask("film/end")                       # in real time
    env = dict(os.environ, DISPLAY=s.ipc.ask("stipc/get_xwayland_display")["display"])
    try:
        for seed in range(1, int(os.environ.get("CROWD_SEEDS", "3")) + 1):      # (half a minute each)
            many = [subprocess.Popen(argv + [str(seed), seconds] + more, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    for argv, more in (([os.environ["CROWD_BIN"]], ["5"]), ([sys.executable, "-B", here + "/xcrowd.py"], []))]
            with tempfile.TemporaryFile("w+") as said:
                asked = subprocess.Popen([sys.executable, "-B", here + "/drive.py", str(seed), seconds], env=env, stdout=said, stderr=said)
                while asked.poll() is None:     # (who reads nothing for minutes is cut off, and so would this program be)
                    try:
                        s.c.sync()
                    except EOFError:
                        break
                    time.sleep(0.2)
                asked.wait()
                said.seek(0)
                words = said.read()[-1800:]
            for p in many:
                p.kill()
                p.wait()
            s.ok(f"seed {seed}: it stands", asked.returncode == 0, words)
            if asked.returncode:
                raise EOFError("the compositor has gone")
    finally:
        s.ipc = F.Ipc(s.path)
        s.ipc.each = s.c.sync
        s.ipc.ask("film/start", dir="")
    s.wait(lambda: False, 1.5)
    s.park()
    ends.stands(s, "windows open as ever")


def slow_answer(s):
    """A program that needs 0.3 s to draw the size it was asked for gets that size, and is not asked for the old one again."""
    w = s.window("red", RED, (100, 100, 600, 500))
    s.ok("it has its place", w.drawn == (600, 500), str(w.drawn))
    s.windows.pop("red")                    # nobody answers for it
    w.asked.clear()
    s.ipc.ask("window-rules/configure-view", id=w.id, geometry=dict(x=100, y=100, width=600, height=300))
    for i in range(6):
        s.wait(lambda: False, 0.05)
        s.c.sync()
        if i == 2:
            w.surface.damage_buffer(0, 0, 10, 10)       # a frame that was on its way, at the old size
            w.surface.commit()
    w.answer()
    s.windows["red"] = w
    s.settle()
    s.ok("asked for the new size alone", {a[1] for a in w.asked} == {300}, str(w.asked))
    g = s.view("red")["geometry"]
    s.ok("and it has it", (g["width"], g["height"]) == (600, 300), str(g))


def copies_wait(s):
    """A window that goes on drawing while the screen is dark: the driver does not collect its pictures."""
    pid = subprocess.run(["pgrep", "-x", "wayfire"], capture_output=True, text=True).stdout.split()[0]

    def memory():
        """MB of the compositor's own and, where the driver says so, the graphics chip's for it."""
        total, seen = 0, set()
        with open(f"/proc/{pid}/statm") as f:
            total += int(f.read().split()[1]) * 4096
        for fd in os.listdir(f"/proc/{pid}/fdinfo"):
            try:
                with open(f"/proc/{pid}/fdinfo/{fd}") as f:
                    info = dict(line.split(":", 1) for line in f.read().splitlines() if ":" in line)
            except OSError:
                continue
            if info.get("drm-client-id") not in seen | {None}:
                seen.add(info["drm-client-id"])
                total += sum(int(v.split()[0]) * 1024 for k, v in info.items() if k.startswith("drm-total") and v.strip().endswith("KiB"))
        return total / 1e6
    w = s.window("red", RED, (0, 0, W, H - BAR))
    pictures = [P.app(*w.drawn, (r, 40, 40)) for r in (200, 210)]
    for i in range(20):
        w.draw(pictures[i % 2])
    s.settle()
    s.ipc.ask("kite-power-key/screen-off")
    try:
        before, most = memory(), 0
        for i in range(400):
            w.draw(pictures[i % 2])
            most = max(most, memory()) if i % 20 == 0 else most
        print(f"     {before:.0f} MB, at most {most:.0f} while it drew 400 pictures in the dark")
        s.ok("the memory stays", most - before < 120, f"{before:.0f} MB, then {most:.0f}")
    finally:
        s.ipc.ask("kite-power-key/screen-on")


SCENES = [windows_move, dialog_closes, task_view, task_view_lives, cards, snapped, slow_answer, minimised_video, copies_wait, sandboxed, locked, lock_page_dies, dark_screen, field_kinds, x_draws_once, *ends.ENDS, hostile, crowd]


def quiet(e):
    # pywayland complains of every event for a surface the test has destroyed.
    if "may already be destroyed" not in str(e.exc_value):
        sys.__unraisablehook__(e)


def main():
    out, only = sys.argv[1], sys.argv[2:]
    sys.unraisablehook = quiet
    s = Stage(out)
    s.settle()
    often = {o.split("*")[0]: int(o.split("*")[1]) for o in only if "*" in o}
    only = [o.split("*")[0] for o in only]
    for scene in [scene for scene in SCENES for _ in range(often.get(scene.__name__, 1))]:
        if only and scene.__name__ not in only:
            continue
        s.scene = scene.__name__
        began, before = time.time(), len(s.bad)
        try:
            s.reset()
            scene(s)
        except EOFError as e:
            s.bad.append(f"{s.scene}: {e}")
            print("FAIL", s.scene, e, flush=True)
            break
        except Exception:
            s.bad.append(f"{s.scene}: stopped")
            traceback.print_exc(limit=-4)
        print(f"{'ok  ' if len(s.bad) == before else 'BAD '} {s.scene} ({time.time() - began:.1f} s)", flush=True)
    print(f"{s.checks} checks, {len(s.bad)} failed", flush=True)
    sys.stdout.flush()
    os._exit(1 if s.bad or not s.checks else 0)     # pywayland's own tidying up can crash


if __name__ == "__main__":
    main()
