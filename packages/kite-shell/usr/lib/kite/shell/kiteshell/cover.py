"""The cover over the screen while something behind it is made ready (compositor plug-in kite-cover).

    cover.ready(done)           the shell: fade the sign-in picture away once the desktop is drawn
    cover.goodbye()             before the session ends: "Signing out" over everything
    cover.last()                right before it does: the same where the console will be
    cover.farewell()            before the computer switches off: the start screen's picture (kiteshell/farewell.py)
    cover.hold()                keep the screen as it is; True once it is held
    cover.release(delay, fade)  fade it into what is behind it now

Everything fails soft: without the plug-in (an older kite-wayfire-plugins, another compositor) nothing is covered
and nothing waits. The plug-in takes every cover away by itself after its limit, so a program that dies while
one is up cannot leave the screen covered.

Costs nothing between uses.
"""
import os
import sys
import time

from . import wf

SETTLE_FRAMES = 2           # frames each of the shell's windows has drawn before the desktop is shown
SETTLE_LIMIT = 2500         # ms after they are started: shown however far the rest is
FADE = 250
WORD = "Signing out"
FAREWELL_FADE = 250             # ms
SPLASH = "/usr/lib/kite/compositor/kite-splash"


def ask(what, data=None, timeout=0.5):
    """The answer, or None. A "release" is done all the same when a busy compositor answers too late."""
    try:
        return (wf.ask if what == "release" else wf.call)("kite-cover/" + what, data, timeout=timeout)
    except wf.Error:
        return None


def covered(wait=0.0):
    """Whether every screen is covered now, or within WAIT seconds."""
    end = time.monotonic() + wait
    while True:
        state = ask("state")
        if not state or state.get("covered"):
            return bool(state)
        if not state.get("active") or time.monotonic() >= end:
            return False
        time.sleep(0.01)


def hold(limit=700, wait=0.12):
    """A screen that is off draws no frame to keep: after WAIT seconds it is given up."""
    if ask("hold", {"limit": limit}) is None:
        return False
    if covered(wait):
        return True
    release(0, 0)
    return False


def release(delay=0, fade=FADE):
    return ask("release", {"delay": delay, "fade": fade}) is not None


def gone():
    """Whether nothing is over the screen any more (True without the plug-in, too)."""
    state = ask("state")
    return state is None or not state.get("active")


# ------------------------------------------------------------ signing in --
class Settle:
    """Calls DONE() once: when every window in WINDOWS has drawn SETTLE_FRAMES frames, or after LIMIT ms."""

    def __init__(self, windows, done, limit=SETTLE_LIMIT, frames=SETTLE_FRAMES):
        from gi.repository import GLib
        self.done = done
        self.left = {}
        self.timer = GLib.timeout_add(limit, self.on_limit)
        for window in windows:
            self.left[window] = frames
            window.add_tick_callback(self.on_frame)
            window.queue_draw()
        if not self.left:
            GLib.idle_add(self.finish)

    def on_frame(self, window, _clock):
        if window not in self.left:
            return False
        self.left[window] -= 1
        if self.left[window] > 0:
            return True
        del self.left[window]
        if not self.left:
            self.finish()
        return False

    def on_limit(self):
        self.timer = 0
        self.finish()
        return False

    def finish(self):
        from gi.repository import GLib
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        done, self.done = self.done, None
        self.left = {}
        if done:
            done()
        return False


def ready(done=None):
    """Called by the shell when what can be seen of it is started. The wallpaper, the taskbar and the desktop's
    icons are its windows: when they have drawn, the desktop can be seen. Then DONE() is called; None, and it
    never is, when there is no picture to take away."""
    try:
        state = ask("state")
        if state is None:
            release()                   # no answer: no plug-in, or a compositor that is busy; this may still arrive
        if not state or not state.get("active"):
            return None                 # the shell started again in a running session, or no cover
        from gi.repository import Gtk
        windows = [w for w in Gtk.Window.list_toplevels() if w.get_mapped()]

        def show():
            release()
            if done:                    # the rest starts after the fade: both at once made it stutter on a slow computer
                from gi.repository import GLib
                GLib.timeout_add(FADE + 50, lambda: done() and False)
        return Settle(windows, show)
    except Exception as e:              # the desktop must be seen whatever happens here
        print("kiteshell.cover: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        release()
        return None


# ----------------------------------------------------------- signing out --
def goodbye_files(word=WORD):
    """The login page's picture for each screen that has one, with WORD under the spinner, in this session's own
    runtime folder; the boot splash's look where nobody has signed in at the login page yet (an automatic sign-in).
    Returns the pattern, or None when there is none."""
    from kitelock import cover as pictures
    folder = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent", "kite", "cover")
    made = False
    try:
        there = [n for n in os.listdir(pictures.FOLDER) if n.endswith(".cover")]
        kind = "login" if any(n.startswith("login-") for n in there) else "boot"
        if kind == "login" and not pictures.person_is_there():
            return None                 # of somebody whose account is gone
        names = [n for n in there if n.startswith(kind + "-")]
        os.makedirs(folder, mode=0o700, exist_ok=True)
    except OSError:
        return None
    for name in names:
        found = pictures.read(os.path.join(pictures.FOLDER, name))
        if not found:
            continue
        width, height, still, spin, frames, step = found
        scale = spin[2] / float(pictures.RING + 4) if kind == "login" else max(1, spin[2] // 32)
        pictures.words(still, spin, scale, word)
        made = pictures.write(os.path.join(folder, "goodbye" + name[len(kind):]), width, height, still, spin,
                              frames, step) or made
    return pictures.pattern("goodbye", folder) if made else None


def goodbye(word=WORD, fade=200, limit=8000):
    """"Signing out" over everything. Returns when it covers the screen, or at once when it cannot."""
    try:
        if ask("state") is None:
            return False
        files = goodbye_files(word)
        if not files or ask("show", {"file": files, "fade": fade, "limit": limit}) is None:
            return False
        return covered(fade / 1000.0 + 0.4)
    except Exception as e:              # signing out goes on without it
        print("kiteshell.cover: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return False


def farewell(fade=FAREWELL_FADE, limit=20000):
    """The start screen's look over everything, as the shutdown screen has it: the computer switches off or starts
    again. (It does not wait; `covered()` says when the screen is covered.) False when there is no such picture."""
    from kitelock import cover as pictures
    try:
        if not any(n.startswith("boot-") and n.endswith(".cover") for n in os.listdir(pictures.FOLDER)):
            return False
    except OSError:
        return False
    if ask("show", {"file": pictures.pattern("boot"), "fade": fade, "limit": limit, "black": True}) is None:
        return False
    return bool((ask("state") or {}).get("active"))     # (a plug-in from before knows no "black")


def last():
    """The session ends now: "Signing out" stays on the console too, until the login screen's own picture is there.
    kite-splash runs under the user's service manager, because everything in the session is ended with it."""
    import subprocess
    from kitelock import cover as pictures
    folder = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent", "kite", "cover")
    try:
        if not os.access(SPLASH, os.X_OK) or not any(n.startswith("goodbye-") for n in os.listdir(folder)):
            return False
        command = ["systemd-run", "--user", "--quiet", "--collect", "--property=Type=forking"]
        if os.environ.get("XDG_VTNR"):
            command.append("--setenv=XDG_VTNR=" + os.environ["XDG_VTNR"])
        return subprocess.run(command + [SPLASH, pictures.pattern("goodbye", folder)], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
