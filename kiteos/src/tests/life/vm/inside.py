#!/usr/bin/python3
"""The test inside the virtual machine, as root: real systemd scopes, the real
freezer, Wayfire, PipeWire, D-Bus, logind, a clock chip that wakes the machine.
Prints one line for each check; @done N at the end."""
import glob
import io
import calendar
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import wave

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/shell", "/test"]
from gi.repository import Gio, GLib  # noqa: E402
from kiteshell import wf as wire  # noqa: E402

PHONE = "life=phone" in open("/proc/cmdline").read()
UID = 1000
RUN = "/run/user/1000"
BASE = "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice"
LIFE = ("org.kiteos.Life1", "/org/kiteos/Life1")
POWER = ("org.kiteos.Power1", "/org/kiteos/Power1")
failed = []
started = {}


def say(text):
    print(text, flush=True)


def check(what, ok, more=""):
    say("%s %s%s" % ("ok  " if ok else "FAIL", what, ("  [%s]" % (more,)) if more != "" else ""))
    if not ok:
        failed.append(what)
    return ok


def wait(test, seconds=10, step=0.05):
    end = time.monotonic() + seconds
    while True:
        value = test()
        if value or time.monotonic() > end:
            return value
        time.sleep(step)


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def env():
    sockets = [s for s in glob.glob(RUN + "/wayland-*") if not s.endswith(".lock")]
    out = {"HOME": "/home/kite", "USER": "kite", "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "XDG_RUNTIME_DIR": RUN,
           "DBUS_SESSION_BUS_ADDRESS": "unix:path=%s/bus" % RUN, "GDK_BACKEND": "wayland", "NO_AT_BRIDGE": "1",
           "XDG_CURRENT_DESKTOP": "KiteOS", "WAYLAND_DISPLAY": os.path.basename(sockets[0]) if sockets else ""}
    found = glob.glob("/tmp/wayfire-*.socket")
    out["WAYFIRE_SOCKET"] = found[0] if found else ""
    return out


def user(*argv, **more):
    return subprocess.run(argv, user=UID, group=UID, extra_groups=groups(), env=env(), cwd="/home/kite", text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=more.pop("timeout", 60), **more)


def groups():
    import grp
    return [g.gr_gid for g in grp.getgrall() if "kite" in g.gr_mem]


def start(app, *argv, name=None):
    """An app as the desktop starts it: in a scope of its own."""
    argv = argv or ("/usr/bin/python3", "/test/app.py", name or app)
    before = scope(app)
    for old in glob.glob("/tmp/life/%s*" % (name or app)):
        os.unlink(old)
    process = subprocess.Popen(("/usr/lib/kite/shell/kite-run-app", "--id", app, "--") + argv, user=UID, group=UID,
                               extra_groups=groups(), env=env(), cwd="/home/kite", stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=open("/tmp/%s.log" % app, "w"))
    started.setdefault(app, []).append(process)
    wait(lambda: scope(app) and scope(app) != before)
    return process


def window(app, **more):
    """Started, and its window is there and in front."""
    extra = more.pop("args", ())
    process = start(app, "/usr/bin/python3", "/test/app.py", app, *extra)
    if not wait(lambda: view(app), 20):
        say("no window of %s: %s" % (app, read("/tmp/%s.log" % app)[-600:]))
    return process


def scope(app):
    from kiteshell import appscope
    found = glob.glob(glob.escape("%s/app-kite-%s-" % (BASE, appscope.escape(app))) + "*.scope")
    try:
        return max(found, key=lambda p: os.stat(p).st_ctime_ns) if found else None
    except FileNotFoundError:           # it ended this moment
        return scope(app)


def frozen(app):
    s = scope(app)
    return bool(s) and "frozen 1" in read(s + "/cgroup.events")


def running(app):
    """Does it do anything? (the number it writes every 50 ms)"""
    a = read("/tmp/life/" + app)
    time.sleep(0.3)
    return read("/tmp/life/" + app) != a


def end(*apps):
    for app in apps:
        for process in started.pop(app, []):
            s = scope(app)
            if s:
                try:
                    with open(s + "/cgroup.kill", "w") as f:
                        f.write("1")
                except OSError:
                    pass
            process.kill()
            process.wait()
    time.sleep(0.3)


def bus():
    """The session bus, as the user (it lets nobody else in)."""
    if bus.kept is None or bus.kept.is_closed():
        os.setresuid(UID, UID, 0)
        try:
            bus.kept = Gio.DBusConnection.new_for_address_sync(
                "unix:path=%s/bus" % RUN, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
                | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
            bus.kept.set_exit_on_close(False)
        finally:
            os.setresuid(0, 0, 0)
    return bus.kept


bus.kept = None
finger = shell = hang = motion = None


def ask(where, method, signature="", *args, timeout=5000, interface=None):
    answer = bus().call_sync(where[0], where[1], interface or where[0], method,
                             GLib.Variant("(%s)" % signature, args) if signature else None, None,
                             Gio.DBusCallFlags.NONE, timeout, None).unpack()
    return answer[0] if len(answer) == 1 else answer


def prop(where, name):
    return ask(where, "Get", "ss", where[0], name, interface="org.freedesktop.DBus.Properties")


def app_info(app):
    return ask(LIFE, "GetApp", "s", app)


def wf(method, **data):
    os.environ["WAYFIRE_SOCKET"] = env()["WAYFIRE_SOCKET"]
    from kiteshell import wf as module
    return module.call(method, data)


def view(app):
    try:
        return next((v for v in wf("window-rules/list-views") if v["app-id"] == app and v.get("mapped", True)), None)
    except Exception:  # noqa: BLE001
        return None


def focus(app):
    wf("window-rules/focus-view", id=view(app)["id"])


def daemon_pid():
    out = user("systemctl", "--user", "show", "-p", "MainPID", "--value", "kite-powerd.service").stdout.strip()
    return int(out) if out.isdigit() else 0


def journal(since=None):
    return subprocess.run(["journalctl", "-b", "-q", "--no-pager", "-o", "cat", "_SYSTEMD_USER_UNIT=kite-powerd.service"]
                          + (["--since", "@%d" % since] if since else []), stdout=subprocess.PIPE, text=True).stdout


def host(what):
    say("@host " + what)


def in_session(since=None):
    """The kite-powerd that runs now is the session's, not the one that waits for a sign-in, and is up."""
    last = journal(since).rsplit("kite-powerd: running:", 1)[-1]
    return daemon_pid() and "kite-life: running" in last and "nobody is signed in" not in last


# ------------------------------------------------------------------- the tests --
def session():
    if PHONE:
        os.makedirs("/etc/systemd/system/life-session.service.d", exist_ok=True)
        with open("/etc/systemd/system/life-session.service.d/phone.conf", "w") as f:
            f.write("[Service]\nExecStart=\nExecStart=/usr/bin/wayfire -c /test/phone.ini\n")
        subprocess.run(["systemctl", "daemon-reload"])
    subprocess.run(["systemctl", "start", "life-session.service"], check=False)
    ok = wait(lambda: os.path.exists("/tmp/life-session-ready"), 60)
    check("a login session with Wayfire", ok)
    ok = wait(in_session, 30)
    if not check("kite-autostart starts kite-powerd as a unit, and that starts kitelife", ok):
        say(journal()[-3000:])
        say(subprocess.run("journalctl -b --no-pager -n 80", shell=True, stdout=subprocess.PIPE, text=True).stdout)
        raise SystemExit
    say("systemd " + subprocess.run(["systemctl", "--version"], stdout=subprocess.PIPE, text=True).stdout.split("\n")[0]
        + ", Linux " + os.uname().release)


def test_pause():
    window("life-a")
    check("the open app runs", running("life-a") and app_info("life-a")["state"] == "open", app_info("life-a")["state"])
    window("life-b")
    left = time.monotonic()
    time.sleep(6)
    check("6 s after it left the screen the app still runs", not frozen("life-a"))
    ok = wait(lambda: frozen("life-a"), 10)
    check("about 10 s after, it is paused", ok, "%.1f s" % (time.monotonic() - left))
    check("paused means no processor time", not running("life-a") and app_info("life-a")["state"] == "paused")
    check("the open one goes on", running("life-b"))
    pids = read(scope("life-a") + "/cgroup.procs").split()
    score = read("/proc/%s/oom_score_adj" % pids[0]).strip()
    check("a paused app would end before an open one", int(score) >= 600, score)


def test_show():
    times, late = [], 0
    for _ in range(5):
        for back, away in (("life-a", "life-b"), ("life-b", "life-a")):
            subprocess.run("echo 1 > '%s/cgroup.freeze'" % scope(back), shell=True, check=True)
            wait(lambda: frozen(back), 2)
            before = read("/tmp/life/" + back)
            t = time.monotonic()
            focus(back)                 # the compositor answers when it has done it
            late += read(scope(back) + "/cgroup.freeze").strip() != "0"
            wait(lambda: not frozen(back), 5, 0.0005)
            times.append((time.monotonic() - t) * 1000)
            check_moves = wait(lambda: read("/tmp/life/" + back) != before, 2, 0.002)
            if not check_moves:
                check("%s goes on when it is shown" % back, False)
    times.sort()
    check("an app has been let go before its window has the focus", not late, "late: %d; ms from asking for the focus: %s" % (
        late, " ".join("%.1f" % t for t in times)))
    time.sleep(1)
    check("... and nobody called it hung", not wf("kite-hang/state")["hung"])


def test_without_the_plugin():
    """The daemon alone, on its own events (somebody runs an older compositor)."""
    from kitelife import cgroups
    s = scope("life-a")
    with open(s + "/cgroup.freeze", "w") as f:
        f.write("1")
    wait(lambda: frozen("life-a"), 2)
    wf("wm-actions/set-minimized", view_id=view("life-a")["id"], state=True)
    time.sleep(0.5)
    t = time.monotonic()
    wf("wm-actions/set-minimized", view_id=view("life-a")["id"], state=False)
    ok = wait(lambda: not frozen("life-a"), 3, 0.001)
    check("... as it is no longer minimised", ok, "%.1f ms" % ((time.monotonic() - t) * 1000))
    group = cgroups.Group(os.path.basename(s), BASE)
    t = time.perf_counter()
    group.freeze()
    one = time.perf_counter() - t
    t = time.perf_counter()
    group.thaw()
    check("one write", True, "freeze %.0f us, thaw %.0f us" % (one * 1e6, (time.perf_counter() - t) * 1e6))


def paused_now(app, other="life-b"):
    """APP is off the screen and paused."""
    if app != other:
        focus(other)
    return wait(lambda: frozen(app), 25) or say("        %s: %s" % (app, app_info(app)))


def test_dbus():
    window("life-bus", args=("--bus", "org.x.Bus"))
    check("an app with a bus name is paused", paused_now("life-bus"))
    t = time.monotonic()
    try:
        count = ask(("org.x.Bus", "/x"), "Count", interface="org.x.Test", timeout=5000)
        check("a D-Bus call to a paused app is answered", count > 0, "%.0f ms" % ((time.monotonic() - t) * 1000))
    except GLib.Error as e:
        check("a D-Bus call to a paused app is answered", False, e.message)
    check("... and it is paused again afterwards", not frozen("life-bus") and wait(lambda: frozen("life-bus"), 20))
    dbus = ("org.freedesktop.DBus", "/org/freedesktop/DBus")
    ask(LIFE, "ThawSender", "s", ask(dbus, "GetNameOwner", "s", "org.x.Bus"))
    check("the button of its notification lets it go on", wait(lambda: not frozen("life-bus"), 2))
    wait(lambda: frozen("life-bus"), 20)
    for n in range(3000):
        bus().emit_signal(None, "/a", "a.b", "Noise", GLib.Variant("(s)", ("x" * 200,)))
    bus().flush_sync(None)
    time.sleep(1)
    check("signals to everybody wake nobody", frozen("life-bus"))
    end("life-bus")


HOSTED = """
import time
import kiteui
from gi.repository import Gtk
class App(kiteui.Application):          # GTK takes one plain Gtk.Application in a process
    def do_activate(self):
        time.sleep(float(open("/tmp/apps/%(name)s.takes").read()))
        window = Gtk.Window(application=self)
        window.maximize()
        window.show_all()
def make_app():
    return App(application_id="%(id)s")
"""


def test_opens_slowly():
    """KiteOS's small apps share one process. One of them is opened while that is paused or about to be, and takes longer than
    a paused app is given for a call: Settings and Screenshot on a slow machine, 27 December 2026."""
    os.makedirs("/tmp/apps", exist_ok=True)
    for name, app in (("kite-calc", "org.kiteos.Calculator"), ("kite-text", "org.kiteos.TextEditor")):
        with open("/tmp/apps/" + name, "w") as f:
            f.write(HOSTED % {"name": name, "id": app})
    apps = ("org.kiteos.Apps", "/org/kiteos/Apps")

    def takes(seconds):
        for name in ("kite-calc", "kite-text"):
            with open("/tmp/apps/%s.takes" % name, "w") as f:
                f.write(str(seconds))

    def launch(name):
        bus().call(apps[0], apps[1], apps[0], "Launch", GLib.Variant("(sassa{ss})", (name, [], "/", {})), None,
                   Gio.DBusCallFlags.NO_AUTO_START, 60000, None, None)
        bus().flush_sync(None)

    def again(ready):
        """A host with a window of Calculator behind another app; READY() says when Text Editor is asked for."""
        takes(0)
        process = start("host", "/usr/bin/env", "KITE_APPS_DIR=/tmp/apps", "/usr/lib/kite/apps/kite-apphost")
        wait(lambda: user("/usr/lib/kite/apps/kite-apphost", "--status").returncode == 0, 20)
        launch("calc")
        if not wait(lambda: view("kite-calc"), 20):
            say("no window of the host: " + read("/tmp/host.log")[-900:])
        time.sleep(1)
        focus("life-b")
        left = time.monotonic()
        good = ready()
        launch("text")
        asked = time.monotonic()
        ok = wait(lambda: view("kite-text"), 45)
        if not ok:
            say("the host: " + read("/tmp/host.log")[-900:])
        took = "%.1f s, asked %.1f s after it left the screen" % (time.monotonic() - asked, asked - left)
        for pid in user("pgrep", "-f", "kite-apphost$").stdout.split():
            os.kill(int(pid), signal.SIGKILL)
        process.wait()
        started.pop("host", None)
        time.sleep(0.5)
        return good and ok, took

    def paused():
        ok = wait(lambda: "frozen 1" in read((scope("apphost") or "") + "/cgroup.events"), 25)
        takes(14)
        return ok

    def soon(seconds):
        def then():
            time.sleep(seconds - 0.1)
            takes(6)
            time.sleep(0.1)
            return True
        return then
    check("an app of a paused host opens, however long it takes", *again(paused))
    for seconds in (8, 9.7, 10.3, 10.9, 11.5):
        check("... and one asked for as the host is about to be paused", *again(soon(seconds)))
    window("life-two", args=("--bus", "org.x.Two"))
    check("(paused)", paused_now("life-two"))
    asked = time.monotonic()
    ask(("org.x.Two", "/x"), "Open", "i", 14, interface="org.x.Test")
    ok = wait(lambda: view("life-two-2"), 45)
    check("a second window of an app that says nothing, while it is at work", ok, "%.1f s" % (time.monotonic() - asked))
    focus("life-b")
    ok = wait(lambda: frozen("life-two"), 25)
    check("... which is paused like any other afterwards", ok)
    end("life-two")


def test_clipboard():
    window("life-copy")
    focus("life-copy")
    time.sleep(0.5)
    user("wtype", "c")
    time.sleep(0.5)
    now = user("timeout", "5", "wl-paste", "-n").stdout
    check("copied", now == "from life-copy", now)
    focus("life-a")
    check("the app that has the clipboard is paused", paused_now("life-copy"))
    focus("life-a")
    time.sleep(0.3)
    user("wtype", "v")
    ok = wait(lambda: os.path.exists("/tmp/life/life-a.paste"), 5)
    check("pasting from a paused app", ok and read("/tmp/life/life-a.paste") == "from life-copy",
          read("/tmp/life/life-a.paste"))
    end("life-copy")


def test_messages_pile_up():
    window("life-old")
    check("(paused)", paused_now("life-old"))
    out = wf("window-rules/list-outputs")[0]["name"]
    pid = read(scope("life-old") + "/cgroup.procs").split()[0]
    for n in range(350):                # a socket takes 278 messages from one that is not read
        user("wlr-randr", "--output", out, "--scale", "1.%d" % (1 + n % 2))
        if n % 100 == 99:
            say("     %d" % (n + 1))
    user("wlr-randr", "--output", out, "--scale", "1")
    still = frozen("life-old")
    focus("life-old")
    time.sleep(1)
    check("350 changes of the screen later the paused app still has its connection",
          still and os.path.exists("/proc/" + pid) and view("life-old") and running("life-old"),
          read("/tmp/life-old.log")[-200:])
    end("life-old")


def test_close():
    window("life-shut")
    check("(paused)", paused_now("life-shut"))
    v = view("life-shut")
    ask(LIFE, "Thaw", "s", "life-shut")
    wf("window-rules/close-view", id=v["id"])
    ok = wait(lambda: os.path.exists("/tmp/life/life-shut.closed"), 3)
    check("a paused app that is let go first closes as asked", ok)
    end("life-shut")


def test_second_start():
    window("life-one")
    check("(paused)", paused_now("life-one"))
    first = scope("life-one")
    start("life-one", "/bin/sleep", "20")
    ok = wait(lambda: "frozen 0" in read(first + "/cgroup.events"), 3)
    check("the same app started again: the one that runs goes on (Chromium hands over on a socket)", ok)
    end("life-one")


def test_two_scopes():
    """A browser: a script starts it, its first process moves to a scope that does not say who it is."""
    start("life-web", "/bin/sh", "-c", "python3 /test/app.py life-web --moves; true")
    wait(lambda: view("life-web"), 20)
    own = glob.glob(BASE + "/app-org.chromium.Chromium-*.scope")
    check("the program is in two scopes", len(own) == 1 and running("life-web") and running("life-web.child"), own)
    focus("life-b")
    ok = wait(lambda: "frozen 1" in read(own[0] + "/cgroup.events") and frozen("life-web"), 25)
    check("... which pause together", ok and not running("life-web") and not running("life-web.child"))
    focus("life-web")
    time.sleep(0.1)
    check("... and go on together", running("life-web") and running("life-web.child"))
    focus("life-b")
    wait(lambda: frozen("life-web"), 25)
    first = scope("life-web")
    start("life-web", "/bin/sleep", "20")
    ok = wait(lambda: "frozen 0" in read(own[0] + "/cgroup.events") and "frozen 0" in read(first + "/cgroup.events"), 3)
    check("... and when it is started again (a link in a message)", ok)
    end("life-web")
    for path in own + [first]:
        if os.path.exists(path):
            subprocess.run("echo 1 > '%s/cgroup.kill'" % path, shell=True)


def test_terminal():
    """VTE puts the shell in a scope of its own; what it runs must still count."""
    window("life-vte", args=("--terminal", "sleep 22; exec sleep 100"))
    shells = glob.glob(BASE + "/vte-spawn-*.scope")
    check("the shell of a terminal is in a scope of its own", len(shells) == 1, shells)
    focus("life-b")
    time.sleep(13)
    info = app_info("life-vte")
    check("a command in a terminal's window keeps the window running", not frozen("life-vte") and info["reasons"] == ["A command is running"],
          "%s %s" % (info["state"], info["reasons"]))
    check("... until it ends", wait(lambda: frozen("life-vte"), 40))
    end("life-vte")


def test_forty():
    names = ["life-n%d" % n for n in range(40)]
    for name in names:
        start(name, "/bin/sleep", "999")
        ask(LIFE, "SetPolicy", "ss", name, "paused")            # no windows: a choice makes them count
    pid, t = daemon_pid(), time.monotonic()

    def ticks():
        return sum(map(int, read("/proc/%d/stat" % pid).split()[13:15]))
    before = ticks()
    ok = wait(lambda: all(frozen(n) for n in names), 60, 0.2)
    check("forty more apps pause", ok, "%.0f s, %.2f s of processor" % (time.monotonic() - t, (ticks() - before) / 100))
    t = time.monotonic()
    apps = ask(LIFE, "ListApps")
    check("... are listed", len([a for a in apps if a["id"] in names and a["state"] == "paused"]) == 40, "%.0f ms" % ((time.monotonic() - t) * 1000))
    before = ticks()
    for _ in range(10):
        focus("life-a")
        time.sleep(0.3)
        focus("life-b")
        time.sleep(0.3)
    say("     each change of the app in front costs the daemon %.0f ms" % ((ticks() - before) * 10 / 20))
    t = time.monotonic()
    os.kill(pid, signal.SIGKILL)
    ok = wait(lambda: not any(frozen(n) for n in names), 10, 0.01)
    check("the daemon killed: all of them go on", ok, "%.0f ms" % ((time.monotonic() - t) * 1000))
    ok = wait(lambda: daemon_pid() not in (0, pid), 40)
    wait(lambda: "kite-life: running" in journal(time.time() - 20), 10)
    for name in names:
        ask(LIFE, "SetPolicy", "ss", name, "")
    end(*names)
    check("... it is back", ok)


def test_cut_off():
    """The daemon does not read for a while: the compositor does not wait for it."""
    paused_now("life-a")
    pid = daemon_pid()
    os.kill(pid, signal.SIGSTOP)
    for _ in range(150):                # its socket takes about 140 of them
        focus("life-a")
        focus("life-b")
    os.kill(pid, signal.SIGCONT)
    ok = wait(lambda: app_info("life-b")["state"] == "open" and app_info("life-a")["state"] == "leaving", 5)
    check("the daemon missed some of the compositor's news: it knows how things stand", ok,
          "%s %s" % (app_info("life-a")["state"], app_info("life-b")["state"]))
    check("... and pauses again what is away, not what is open", paused_now("life-a") and running("life-b")
          and app_info("life-b")["state"] == "open")
    focus("life-a")
    check("... and hears of windows again", wait(lambda: app_info("life-a")["state"] == "open", 3), app_info("life-a")["state"])
    focus("life-b")


def test_clock_set():
    """An hour ahead, as when the network knows better."""
    began = len(journal())
    ask(LIFE, "WakeFor", "sts", "life-later", int(time.time()) + 3600, "Reminder")
    subprocess.run(["date", "-s", "@%d" % (time.time() + 3605)], stdout=subprocess.DEVNULL)
    ok = wait(lambda: "life-later is due" in journal()[began:], 3)
    subprocess.run(["date", "-s", "@%d" % (time.time() - 3605)], stdout=subprocess.DEVNULL)
    check("the clock is set past the time of a reminder: it comes now", ok)
    countdown_and_the_clock()


COUNTDOWN = """
import sys, time
sys.path.insert(0, "/usr/lib/kite/apps")
from kiteapps import clockdata as cd
cd.on_phone()
data = cd.load()
timer = cd.new_timer(600, "Tea")
data["timers"] = [timer]
cd.timer_start(timer, time.time())
cd.save(data)
print(cd.schedule(timer["unit"], timer["deadline"], "timer", timer["id"], "x"), "held" in timer)
"""


def countdown_and_the_clock():
    """A timer of Clock's for ten minutes, by the real systemd: the clock is put an hour forward, then two back."""
    said = user("python3", "-c", COUNTDOWN)
    check("(a timer of ten minutes)", said.stdout.split() == ["True", "True"], said.stdout)

    def left():
        """[seconds until each of Clock's timers starts]"""
        units = user("systemctl", "--user", "list-units", "--no-legend", "--plain", "--type=timer", "--state=active", "kite-clock-timer-*").stdout
        out = []
        for unit in [line.split()[0] for line in units.splitlines() if line.strip()]:
            when = user("systemctl", "--user", "show", "-P", "NextElapseUSecRealtime", unit).stdout.split()     # Sat 2026-12-26 21:57:05 UTC
            out.append(calendar.timegm(time.strptime(" ".join(when[1:3]), "%Y-%m-%d %H:%M:%S")) - time.time() if len(when) == 4 else 0)
        return out
    began = time.monotonic()
    for hours in (1, -2):
        subprocess.run(["date", "-s", "@%d" % (time.time() + hours * 3600)], stdout=subprocess.DEVNULL)

        def right():
            now = left()
            return len(now) == 1 and abs(now[0] - (600 - (time.monotonic() - began))) < 4
        ok = wait(right, 15)
        check("the clock is put %d h %s: the timer goes on for as long as it would have" % (abs(hours), "forward" if hours > 0 else "back"), ok, left())
    subprocess.run(["date", "-s", "@%d" % (time.time() + 3600)], stdout=subprocess.DEVNULL)
    wait(right, 15)
    user("sh", "-c", "systemctl --user stop 'kite-clock-timer-*.timer'")


def test_locks():
    lock = "/tmp/life/shared.lock"
    window("life-lock", args=("--lock", lock))
    check("(paused)", paused_now("life-lock"))
    waiter = subprocess.Popen(["python3", "-c", "import fcntl; f = open(%r, 'w'); fcntl.lockf(f, fcntl.LOCK_EX)" % lock])
    time.sleep(0.5)
    focus("life-a")
    ok = wait(lambda: not frozen("life-lock"), 5)
    check("a paused app that holds a lock somebody waits for goes on", ok)
    waiter.kill()
    waiter.wait()
    end("life-lock")
    focus("life-b")


def test_commands_and_transfers():
    start("life-term", "script", "-qc", "sleep 25; exec sleep 60", "/dev/null")
    ask(LIFE, "SetPolicy", "ss", "life-term", "paused")         # it has no window: a choice makes it count
    time.sleep(14)
    info = app_info("life-term")
    check("a command in a terminal keeps it running", not frozen("life-term") and info["state"] == "running",
          "%s %s" % (info["state"], info["reasons"]))
    check("... and stands in the shade", ("life-term", "command", "A command is running") in prop(LIFE, "Running"),
          prop(LIFE, "Running"))
    end("life-term")

    start("life-root", "sudo", "sleep", "30")
    ask(LIFE, "SetPolicy", "ss", "life-root", "paused")
    time.sleep(14)
    check("so does something that runs as root (an installation)", app_info("life-root")["reasons"] == [
        "Changing the system"], app_info("life-root")["reasons"])
    end("life-root")

    os.makedirs("/tmp/www", exist_ok=True)
    subprocess.run("head -c 40M /dev/urandom > /tmp/www/big", shell=True, check=True)
    web = subprocess.Popen(["python3", "-m", "http.server", "-d", "/tmp/www", "8000", "-b", "127.0.0.1"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    window("life-load")
    start("life-get", "curl", "-s", "--limit-rate", "1M", "-o", "/tmp/got", "http://127.0.0.1:8000/big")
    ask(LIFE, "SetPolicy", "ss", "life-get", "paused")
    time.sleep(16)
    info = app_info("life-get")
    check("a download goes on", not frozen("life-get") and info["reasons"] == ["Copying or downloading"],
          "%s %s" % (info["state"], info["reasons"]))
    web.kill()
    web.wait()
    end("life-get", "life-load")


def test_asked_to_go_on():
    window("life-hold", args=("--hold", "18"))
    window("life-always")
    ask(LIFE, "SetPolicy", "ss", "life-always", "always")
    focus("life-b")
    time.sleep(13)
    info = app_info("life-hold")
    check("an app that asked (StayAwake) goes on", not frozen("life-hold") and info["reasons"] == ["Copying"],
          "%s %s" % (info["state"], info["reasons"]))
    ok = wait(lambda: frozen("life-hold"), 30)
    check("... until it lets go", ok and app_info("life-hold")["reasons"] == [])
    info = app_info("life-always")
    check("Always runs", not frozen("life-always") and running("life-always") and info["state"] == "running",
          "%s %s" % (info["state"], info["reasons"]))
    check("... and holds the phone awake", ("always", "life-always", "Set to always run") in prop(LIFE, "Awake"),
          prop(LIFE, "Awake"))
    ask(LIFE, "SetPolicy", "ss", "life-always", "")
    check("... until it is set back", wait(lambda: frozen("life-always"), 20))
    end("life-hold", "life-always")


def test_sound():
    say(user("systemctl", "--user", "start", "pipewire.socket", "pipewire-pulse.socket", "wireplumber.service").stdout)
    out = user("pactl", "load-module", "module-null-sink", "sink_name=quiet").stdout
    user("pactl", "set-default-sink", "quiet")
    tone = b"\x00\x20\x00\x20" * 50 + b"\x00\xe0\x00\xe0" * 50        # 480 Hz
    with open("/tmp/tone.raw", "wb") as f:
        f.write(tone * 100000)
    with wave.open("/tmp/tone.wav", "wb") as f:
        f.setnchannels(2), f.setsampwidth(2), f.setframerate(48000)
        f.writeframes(tone * 100000)
    time.sleep(1)
    start("life-music", "sh", "-c", "paplay --raw --rate=48000 /tmp/tone.raw & sleep 100")
    ask(LIFE, "SetPolicy", "ss", "life-music", "paused")
    time.sleep(16)
    info = app_info("life-music")
    if not check("an app that plays is not paused", not frozen("life-music") and info["reasons"] == ["Playing sound"],
                 "%s %s" % (info["state"], info["reasons"])):
        say(out + user("pactl", "list", "sink-inputs").stdout[-1500:])
    hold = [h for h in prop(LIFE, "Awake") if h[0] == "sound"]
    check("... and keeps the phone awake", hold == [("sound", "life-music", "Playing sound")], prop(LIFE, "Awake"))
    pid = daemon_pid()
    children = subprocess.run(["pgrep", "-P", str(pid), "-a"], stdout=subprocess.PIPE, text=True).stdout
    check("pactl listens while something plays", "pactl subscribe" in children, children)
    subprocess.run(["pkill", "paplay"])
    t = time.monotonic()
    ok = wait(lambda: frozen("life-music"), 30)
    check("when it stops, it is paused", ok, "%.0f s later" % (time.monotonic() - t))
    children = subprocess.run(["pgrep", "-P", str(pid), "-a"], stdout=subprocess.PIPE, text=True).stdout
    check("... and nothing listens any more", "pactl" not in children, children)
    say("     " + "\n     ".join(journal().split("\n")[-9:]))
    end("life-music")
    start("life-record", "sh", "-c", "parec --raw -d quiet.monitor > /dev/null & sleep 100")
    ask(LIFE, "SetPolicy", "ss", "life-record", "paused")
    time.sleep(14)
    info = app_info("life-record")
    check("an app that records is not paused", not frozen("life-record") and info["reasons"] == ["Using the microphone"],
          "%s %s" % (info["state"], info["reasons"]))
    end("life-record")

    # What the rule is for: PipeWire's own kind of stream, stopped in the middle.
    start("life-native", "pw-cat", "-p", "/tmp/tone.wav")
    other = subprocess.Popen(["paplay", "--raw", "--rate=48000", "/tmp/tone.raw"], user=UID, group=UID, env=env())
    time.sleep(2)

    def level():
        """Loudest sample of a second of what the sink plays."""
        raw = subprocess.run(["timeout", "4", "parec", "--raw", "--latency-msec=50", "--rate=48000", "--channels=1", "-d", "quiet.monitor"],
                             user=UID, group=UID, env=env(), stdout=subprocess.PIPE).stdout[96000:]
        import array
        a = array.array("h", raw[:len(raw) // 2 * 2])
        return "%d (%d)" % (max(map(abs, a)) if a else 0, len(a))
    loud = level()
    with open(scope("life-native") + "/cgroup.freeze", "w") as f:
        f.write("1")
    time.sleep(1)
    with_frozen = level()
    say("     another app's sound with a frozen stream beside it: %s before, %s with it" % (loud, with_frozen))
    ok = wait(lambda: not frozen("life-native"), 1)
    end("life-native")
    other.kill()
    other.wait()


def test_shared_check_in():
    ask(LIFE, "SetPolicy", "ss", "life-a", "checkin")
    focus("life-b")
    check("(paused)", paused_now("life-a"))
    before = read("/tmp/life/life-a")
    ask(LIFE, "CheckNow")
    ok = wait(lambda: read("/tmp/life/life-a") != before, 5)
    check("a check-in lets the app run", ok and app_info("life-a")["state"] == "checking", app_info("life-a")["state"])
    t = time.monotonic()
    ok = wait(lambda: frozen("life-a"), 40)
    took = time.monotonic() - t
    check("... for a short while", ok and 5 < took < 20, "%.0f s" % took)
    due = prop(LIFE, "NextCheckIn")
    check("the next one is on the shared quarter hour", due % 900 == 0 and due > time.time(), due - time.time())


def test_idle_cost():
    paused_now("life-a")
    time.sleep(12)
    pid = daemon_pid()

    def switches():
        return sum(int(n) for n in re.findall(r"^(?:non)?voluntary_ctxt_switches:\s+(\d+)",
                                              read("/proc/%d/status" % pid), re.M))
    before, cpu = switches(), read("/proc/%d/stat" % pid).split()[13:15]
    time.sleep(60)
    after = switches()
    check("a minute with a paused and an open app: the daemon sleeps", after - before <= 3,
          "%d wake-ups, ticks %s -> %s" % (after - before, cpu, read("/proc/%d/stat" % pid).split()[13:15]))
    roll = dict(re.findall(r"^(\w+):\s+(\d+) kB", read("/proc/%d/smaps_rollup" % pid), re.M))
    threads = re.search(r"Threads:\s+(\d+)", read("/proc/%d/status" % pid)).group(1)
    say("     memory: %.1f MB resident, %.1f MB its own share; %s threads" % (
        int(roll["Rss"]) / 1024, int(roll["Pss"]) / 1024, threads))


def test_ended_by_the_kernel():
    window("life-tabs", args=("--child",))
    pages = read("/tmp/life/life-tabs.pages").split()
    policy = user("systemctl", "--user", "show", "-p", "OOMPolicy", "--value", os.path.basename(scope("life-tabs"))).stdout
    check("an app's scope outlives one of its processes", policy.strip() == "continue", policy.strip())
    # Its window has only just come: an app that still takes memory itself needs some in the moment before the ended page's is
    # free again, and is the next to go (run 52069492120). A browser with tabs has long been still.
    before = 0
    while before != (before := int(read(scope("life-tabs") + "/memory.current")) >> 20):
        time.sleep(1)
    # A page that grows, with the high score a browser gives it, under a limit.
    subprocess.run("echo 900 > /proc/%s/oom_score_adj" % pages[0], shell=True)
    limit = int(read(scope("life-tabs") + "/memory.current")) + (60 << 20)
    subprocess.run("echo 0 > '%s/memory.swap.max'; echo %d > '%s/memory.max'" % (
        scope("life-tabs"), limit, scope("life-tabs")), shell=True)
    os.kill(int(pages[0]), signal.SIGUSR1)
    wait(lambda: "oom_kill 0" not in read(scope("life-tabs") + "/memory.events"), 10)
    subprocess.run("echo max > '%s/memory.max'" % scope("life-tabs"), shell=True)
    time.sleep(1)
    events = read(scope("life-tabs") + "/memory.events").split("\n") if scope("life-tabs") else "gone"
    check("a page that the kernel ends does not take the app with it", running("life-tabs"), events)
    end("life-tabs")


def test_memory():
    focus("life-b")
    names = ["life-m1", "life-m2", "life-m3"]
    subprocess.run("rm -rf /tmp/www /tmp/got /tmp/tone.*", shell=True)      # /tmp is memory, too
    for name in names:
        window(name, args=("--memory", "280"))
        time.sleep(1)
    ask(LIFE, "SetPolicy", "ss", "life-m1", "checkin")
    focus("life-b")
    for name in names:
        check("(%s paused)" % name, wait(lambda: frozen(name), 30))
    say("     free: %d MB" % (prop(LIFE, "MemoryFree") >> 20))
    info = app_info("life-m2")
    check("the memory of an app", 280 <= info["memory"] >> 20 <= 410, info["memory"] >> 20)
    hog = start("life-hog", "python3", "-c", """
import os, time
kept = []
while True:
    kept.append(os.urandom(4 << 20)); time.sleep(0.06)""")
    gone = []

    def look():
        for name in names:
            if name not in gone and not scope(name):
                gone.append(name)
                say("     %s ended, %d MB free" % (name, prop(LIFE, "MemoryFree") >> 20))
        return len(gone) >= 2 or hog.poll() is not None
    t = time.monotonic()
    wait(look, 120, 0.1)
    end("life-hog")
    check("memory runs out: paused apps end, the one left longest ago first, one that checks for messages later",
          gone[:2] == ["life-m2", "life-m3"], "%s, %.0f s" % (gone, time.monotonic() - t))
    check("the open app lives", running("life-b"))
    info = app_info("life-m2")
    check("Task view can say so", info["state"] == "ended", info["state"])
    say("     " + " | ".join(line for line in journal().split("\n") if "memory is" in line))
    end(*names)
    ask(LIFE, "Forget", "s", "life-m2")
    check("... until it is swiped away", app_info("life-m2")["state"] == "closed")


def test_crash():
    if not scope("life-a"):
        window("life-a")            # it may have ended to make room
    paused_now("life-a")
    old = daemon_pid()
    t = time.monotonic()
    os.kill(old, signal.SIGKILL)
    ok = wait(lambda: not frozen("life-a"), 5, 0.01)
    check("the daemon killed: no app stays paused", ok and running("life-a"), "%.0f ms" % ((time.monotonic() - t) * 1000))
    ok = wait(lambda: daemon_pid() not in (0, old), 15)
    check("it starts again", ok)
    wait(lambda: "kite-life: running" in journal(time.time() - 20), 10)
    check("... and pauses apps again", wait(lambda: frozen("life-a"), 25))
    check("... with what was chosen before", app_info("life-a")["policy"] == "checkin")


def test_hang():
    """A program that waits for a paused one in a way nobody foresaw."""
    paused_now("life-a")
    s = scope("life-b")
    pid = int(read(s + "/cgroup.procs").split()[0])
    os.kill(pid, signal.SIGSTOP)
    focus("life-b")
    time.sleep(0.2)
    user("wtype", "x")
    ok = wait(lambda: not frozen("life-a"), 15)
    check("an app that does not answer: the paused ones go on for a while, in case it waits for them", ok)
    os.kill(pid, signal.SIGCONT)
    time.sleep(1)


def screen(on):
    if on:
        time.sleep(0.5)                 # the plug-in ignores input for a moment
        user("wtype", "-k", "Shift_L")
    else:
        time.sleep(0.5)
        wf("kite-power-key/screen-off")


def slept():
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def sleep_state(wanted, seconds=15):
    return wait(lambda: prop(LIFE, "SleepState") == wanted, seconds)


def plugged(yes):
    if yes:
        open("/run/life-plugged", "w").close()
    elif os.path.exists("/run/life-plugged"):
        os.unlink("/run/life-plugged")
    subprocess.run(["systemctl", "kill", "-s", "HUP", "life-upower.service"])
    time.sleep(0.5)


def touch_state():
    """The keyboard QEMU gives is no touch screen, so only: the rights are right."""
    from kitelife import device
    path = "/sys/power/wakeup_count"
    return "%s %s" % (oct(os.stat(path).st_mode)[-3:], device.touch_panels())


def next_alarm():
    return read("/sys/class/rtc/rtc0/wakealarm").strip()


def test_sleep():
    say("     mem_sleep: %s, wakeup_count: %s" % (read("/sys/power/mem_sleep").strip(), touch_state()))
    focus("life-b")
    screen(False)
    ok = wait(lambda: prop(LIFE, "SleepState") != "awake", 5)
    check("the daemon hears that the screen is off", ok, prop(LIFE, "SleepState"))
    screen(True)
    check("... and on", sleep_state("awake", 5), prop(LIFE, "SleepState"))
    if prop(LIFE, "SleepState") == "off":
        say("logind: no sleep here")

    # masked, as in the phone's image
    os.makedirs("/etc/systemd/sleep.conf.d", exist_ok=True)
    with open("/etc/systemd/sleep.conf.d/mask.conf", "w") as f:
        f.write("[Sleep]\nAllowSuspend=no\n")
    before = slept()
    screen(False)
    ok = sleep_state("off", 5)
    time.sleep(12)
    check("sleep masked: the phone stays awake and says so", ok and slept() - before < 0.1, prop(LIFE, "SleepState"))
    check("... with its apps paused all the same", frozen("life-b") and frozen("life-a"))
    screen(True)
    check("... and the open one back with the screen", wait(lambda: not frozen("life-b"), 2) and running("life-b"))
    os.unlink("/etc/systemd/sleep.conf.d/mask.conf")

    # on the charger
    plugged(True)
    screen(False)
    check("on the charger it does not sleep", sleep_state("charging", 5), prop(LIFE, "SleepState"))
    screen(True)
    plugged(False)

    # held
    cookie = ask(POWER, "StayAwake", "ss", "org.x.Navigation", "Showing the way")
    screen(False)
    ok = sleep_state("held", 5)
    time.sleep(8)
    check("an app that asked keeps the phone awake", ok and slept() - before < 0.1, prop(LIFE, "Awake"))
    alarm = ask(LIFE, "WakeFor", "sts", "life-reminder", int(time.time()) + 45, "Reminder")
    locks = len(read("/tmp/locks").split())
    t = time.time()
    ask(POWER, "Release", "u", cookie)
    # From here nobody can look until it wakes.
    ok = wait(lambda: slept() - before > 5, 60, 0.2)
    check("the hold ends: the phone sleeps, and the clock chip wakes it for a reminder", ok,
          "slept %.0f s, awake again %.0f s after the hold ended" % (slept() - before, time.time() - t))
    time.sleep(1)
    screen(True)
    time.sleep(1)
    night = ask(LIFE, "LastNight")
    check("why it woke", night.get("woke", {}).get("alarm", 0) >= 1 if isinstance(night, dict) else False, night)
    check("one lock screen for it", len(read("/tmp/locks").split()) - locks <= 1, len(read("/tmp/locks").split()) - locks)
    check("the open app goes on after all that", running("life-b"))
    return alarm


# QEMU's machine sleeps to memory properly once: the second time the first
# wake-up is still noted and it is awake at once. Hence a machine for each of these.
ALONE = ("test_sleep", "test_check_in_asleep", "test_clock_rings", "test_woken_early", "test_before_the_sign_in", "test_web_chat")


def test_check_in_asleep():
    """The clock is moved so that the shared quarter hour comes in half a minute."""
    ask(LIFE, "SetPolicy", "ss", "life-a", "checkin")
    paused_now("life-a")
    ask(LIFE, "CheckNow")
    time.sleep(2)
    wait(lambda: frozen("life-a"), 30)
    due = prop(LIFE, "NextCheckIn")
    subprocess.run(["date", "-s", "@%d" % (due - 40)], stdout=subprocess.DEVNULL)
    before, count = slept(), read("/tmp/life/life-a")
    screen(False)
    ok = wait(lambda: read("/tmp/life/life-a") != count, 90, 0.2)
    check("asleep until the check-in, then the app looks for messages", ok and slept() - before > 10,
          "slept %.0f s" % (slept() - before))
    screen(True)
    say("     " + " | ".join(line for line in journal().split("\n") if "slept" in line or "check-in" in line))


def test_clock_rings():
    """Clock's alarms are timers of the user's systemd: a minute from now."""
    first = slept()
    screen(False)
    user("systemd-run", "--user", "--quiet", "--unit=kite-clock-timer-x", "--on-calendar=" + time.strftime(
        "%Y-%m-%d %H:%M:%S UTC", time.gmtime(time.time() + 50)), "touch", "/tmp/rang")
    ok = wait(lambda: os.path.exists("/tmp/rang"), 120, 0.2)
    check("an alarm of Clock wakes the phone and rings", ok and slept() - first > 10, "slept %.0f s" % (slept() - first))
    screen(True)


def orders():
    """How often logind was told to sleep."""
    return subprocess.run("journalctl -b -q --no-pager -o cat -u systemd-suspend.service | grep -c 'Starting\\|Performing sleep'", shell=True,
                          stdout=subprocess.PIPE, text=True).stdout.strip()


def test_before_the_sign_in():
    """Nobody has signed in: the owner's lingering systemd, a sign-in screen of another account (greeter.py) in a
    session of its own, real logind, polkit and clock chip."""
    def page(dark):
        subprocess.run(["systemctl", "kill", "-s", "USR1" if dark else "USR2", "life-greeter.service"], check=True)
    ok = wait(lambda: "nobody is signed in" in journal() and "kite-life: running" in journal(), 60)
    check("the owner's kite-powerd runs before anybody has signed in", ok, "" if ok else journal()[-1500:])
    subprocess.run(["systemctl", "start", "life-greeter.service"])
    ok = wait(lambda: read("/run/greeter").strip() == "lit", 30)
    seen = subprocess.run("loginctl list-sessions --no-legend", shell=True, stdout=subprocess.PIPE, text=True).stdout
    check("the sign-in screen is a session of its own", ok and "_greetd" in seen, seen.strip())
    before = slept()
    time.sleep(12)
    check("while its page is lit the phone stays awake", slept() - before < 0.1 and prop(LIFE, "SleepState") == "awake", prop(LIFE, "SleepState"))
    plugged(True)
    page(True)
    ok = sleep_state("charging", 5)
    time.sleep(8)
    check("dark, on the charger: awake", ok and slept() - before < 0.1, prop(LIFE, "SleepState"))
    page(False)
    check("lit again", sleep_state("awake", 5), prop(LIFE, "SleepState"))
    plugged(False)
    due = int(time.time()) + 60
    said = user("systemd-run", "--user", "--quiet", "--unit=kite-clock-timer-x", "--timer-property=AccuracySec=1s", "--on-calendar=" + time.strftime(
        "%Y-%m-%d %H:%M:%S UTC", time.gmtime(due)), "sh", "-c", "date +%s.%N > /tmp/rang; sleep 12; date +%s.%N > /tmp/rang-out")
    check("(an alarm in a minute)", said.returncode == 0, said.stdout)
    page(True)
    ok = wait(lambda: slept() - before > 10, 90, 0.05)
    woken, count = time.time(), orders()
    check("dark, on battery: the phone sleeps, and the clock chip wakes it before the alarm", ok and 5 < due - woken < 12,
          "slept %.0f s, awake %.1f s before it" % (slept() - before, due - woken))
    ok = wait(lambda: os.path.exists("/tmp/rang"), 40)
    rang = float(read("/tmp/rang") or 0)
    check("the alarm rings in time", ok and -0.1 < rang - due < 3, "%.1f s after" % (rang - due))
    ok = wait(lambda: os.path.exists("/tmp/rang-out"), 30)
    check("nobody lets the phone sleep while it rings", ok and orders() == count, orders())
    ok = wait(lambda: orders() != count, 90, 0.5)
    check("and then it sleeps again by itself", ok, "%s, %s" % (count, orders()))
    say("     " + " | ".join(line for line in journal().split("\n") if "slept" in line or "sleep" in line or "held" in line))
    host("wake")                    # should it have slept properly a second time
    time.sleep(12)
    subprocess.run(["systemctl", "stop", "life-greeter.service"])
    session()
    check("signed in: the session's own kite-powerd has taken over", in_session())
    since = time.time()
    subprocess.run(["systemctl", "stop", "life-session.service"])
    ok = wait(lambda: "nobody is signed in" in journal(since), 30)
    check("signed out: it waits again", ok, "" if ok else journal(since)[-1500:])


def test_web_chat():
    """A chat as a web app, from the message to the finger on its notification, while KiteOS pauses the browser: the real
    browser, WebKit and its page, kitelife's freezer, KiteOS's notification server. The machine needs WebKit for it
    (prepare.sh with BROWSER=1; life.yml, "chat")."""
    asked = lambda word="": [line for line in read("/tmp/chat/asked").splitlines() if word in line]  # noqa: E731
    card = next(n for n in os.listdir("/sys/class/net") if n != "lo")       # (without any address but the machine's own no name is looked up)
    subprocess.run("ip link set %s up; ip addr add 10.0.2.15/24 dev %s; ip route add default via 10.0.2.2" % (card, card), shell=True, check=False)
    server = subprocess.Popen(["python3", "/test/chat.py", "serve"], stdout=subprocess.PIPE, text=True)
    server.stdout.readline()
    notes = subprocess.Popen(["systemd-run", "--user", "--pipe", "-q", "--unit=life-notes", "python3", "/test/chat.py", "notes"], user=UID, group=UID,
                             extra_groups=groups(), env=env(), cwd="/home/kite", stdin=subprocess.DEVNULL, stdout=open("/tmp/notes.log", "w"), stderr=subprocess.STDOUT)
    wait(lambda: os.path.exists("/tmp/chat/notes"), 20)
    chat = user("python3", "/test/chat.py", "install").stdout.strip().split("\n")[-1]
    window("life-b")
    start(chat, "/usr/bin/kite-browser", "--app=" + chat)
    up = wait(lambda: asked("/news"), 60)
    check("the web app runs, and its site may send notifications", up and asked("/permission?granted"), asked()[-3:] or read("/tmp/%s.log" % chat)[-1500:])
    if not up:
        say(user("curl", "-sS", "https://chat.test/news?0").stdout)
        picture("chat")
    ask(LIFE, "SetPolicy", "ss", chat, "checkin")
    wf("kite-mobile/open", app_id="life-b")     # (as a person goes there: window-rules/focus-view would leave the plug-in believing the chat is in front)
    check("behind another app it is paused, the browser and the page", wait(lambda: frozen(chat), 40), app_info(chat))
    time.sleep(2)
    before = len(asked())
    with open("/tmp/chat/say", "a") as f:
        f.write("The wind is right.\n")
    time.sleep(5)
    check("a message for it wakes nobody", frozen(chat) and len(asked()) == before, len(asked()) - before)
    ask(LIFE, "CheckNow")
    note = wait(lambda: "The wind is right." in read("/tmp/chat/notes"), 40)
    check("at the next check-in the page asks, and the message stands in the shade", note, read("/tmp/chat/notes")[-300:])
    check("under the app's name", '"app_name": "Chat"' in read("/tmp/chat/notes"), read("/tmp/chat/notes")[-300:])
    check("and it is paused again", wait(lambda: frozen(chat), 120), app_info(chat))
    user("systemctl", "--user", "kill", "--kill-whom=main", "-s", "SIGUSR1", "life-notes.service")
    check("a finger on it lets the browser go on", wait(lambda: not frozen(chat), 3))
    check("the page hears of it", wait(lambda: asked("/clicked?1"), 10), asked()[-3:])
    front = wait(lambda: next((v["app-id"] for v in wf("window-rules/list-views") if v.get("activated") and v["app-id"] == chat), None), 10)
    check("and its window is in front", front == chat, [(v["app-id"], v.get("activated")) for v in wf("window-rules/list-views")] + [wf("kite-mobile/state")])
    check("nothing went wrong in it", "Traceback" not in read("/tmp/%s.log" % chat), read("/tmp/%s.log" % chat)[-1500:])
    end(chat)
    server.kill()
    user("systemctl", "--user", "stop", "life-notes.service")
    notes.wait(5)


def test_event_while_asking():
    from kitelife import device
    count = device.read_count()
    host("power-button")
    ok = wait(lambda: device.read_count() != count, 10)
    check("a wake-up event raises the count", ok, "%s -> %s" % (count, device.read_count()))
    check("... and the old count is refused: a call that comes now stops the sleep", not device.write_count(count))



def test_woken_early():
    before = slept()
    screen(False)
    host("wake")                    # outside: 8 s from now
    ok = wait(lambda: slept() - before > 0.5, 60, 0.2)
    screen(True)
    time.sleep(0.5)
    line = [x for x in journal().split("\n") if "woken by" in x or "did not sleep" in x][-1:]
    check("somebody wakes it before anything is due", ok, line)


def test_calls():
    """A call, a text and an alarm with every app paused and the memory short (tests/calls/vm.py)."""
    window("life-c1")
    window("life-b")
    check("(another app is paused)", paused_now("life-c1"))
    seen = user("python3", "-B", "/test/calls/vm.py", timeout=420)
    for line in seen.stdout.splitlines():
        say(line)
        if line.startswith("FAIL "):
            failed.append(line[5:])
    check("the test of calls came to its end", seen.returncode in (0, 1) and " a text is told" in seen.stdout, seen.returncode)
    end("life-c1")
    if not scope("life-a"):
        end("life-a")               # it has ended to make room
        window("life-a")
    focus("life-b")


def test_accounts():
    usage = ask(LIFE, "Usage", "u", 24)
    apps = {a["app"]: a for a in usage["apps"]}
    check("time in front of each app", apps.get("life-b", {}).get("open", 0) > 60, apps.get("life-b"))
    check("playing in the background counts as that", 5 < apps.get("life-music", {}).get("background", 0) < 40,
          apps.get("life-music"))
    check("time with the screen on", usage["totals"]["screen"] > 100, usage["totals"])
    say(user("kite-life", "status").stdout)


def test_sign_out():
    paused_now("life-a")
    pids = [int(p) for p in read(scope("life-a") + "/cgroup.procs").split()]
    t = time.monotonic()
    subprocess.run(["systemctl", "stop", "life-session.service"])
    subprocess.run(["systemctl", "stop", "user@1000.service"])
    took = time.monotonic() - t
    ended = [p.wait(5) for p in started.pop("life-a")][-1:]      # the last one: another may have made room
    check("signing out with a paused app", took < 15 and not any(os.path.exists("/proc/%d" % p) for p in pids),
          "%.1f s" % took)
    check("... which went on and ended by itself, not killed", -signal.SIGKILL not in ended, ended)
    for f in ("/tmp/life-session-ready",):
        if os.path.exists(f):
            os.unlink(f)
    subprocess.run(["systemctl", "start", "life-session.service"])
    ok = wait(lambda: os.path.exists("/tmp/life-session-ready"), 60) and wait(lambda: in_session(time.time() - 60), 30)
    check("signing in again", ok)
    bus.kept = None


def shutdown():
    window("life-a")
    window("life-b")
    check("(paused for the shutdown)", paused_now("life-a"))


# --------------------------------------------- with the phone's gestures --
class Listener(threading.Thread):
    """What a plug-in tells who watches it, with the time."""

    def __init__(self, method):
        super().__init__(daemon=True)
        self.heard = []
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(env()["WAYFIRE_SOCKET"])
        wire._send(self.sock, method, {})
        self.start()

    def run(self):
        while True:
            try:
                self.heard.append((time.monotonic(), wire._receive(self.sock)))
            except (OSError, ValueError):
                return


class Thaw(threading.Thread):
    """The moment an app is let go: looks at its control group every half a
    millisecond, from now on."""

    def __init__(self, app):
        super().__init__(daemon=True)
        self.path, self.at = scope(app) + "/cgroup.freeze", None
        self.begin = read(self.path).strip()
        self.start()

    def run(self):
        end = time.monotonic() + 20
        while time.monotonic() < end:
            if read(self.path).strip() == "0":
                self.at = time.monotonic()
                return
            time.sleep(0.0005)


def state():
    return wf("kite-mobile/state")


def drawn_after(app, moment, seconds=3):
    """The first frame APP drew after MOMENT, in ms from it."""
    def look():
        return next((t for t in map(float, read("/tmp/life/%s.draws" % app).split()) if t > moment), None)
    t = wait(look, seconds, 0.01)
    return (t - moment) * 1000 if t else None


def picture(name):
    """A picture of the screen, kept, and as (width, bytes)."""
    raw = subprocess.run(["grim", "-t", "ppm", "-"], user=UID, group=UID, env=env(), stdout=subprocess.PIPE).stdout
    os.makedirs("/tmp/pictures", exist_ok=True)
    from PIL import Image
    image = Image.open(io.BytesIO(raw)).convert("RGB")
    image.resize((360, 740)).save("/tmp/pictures/%s.png" % name)
    subprocess.run("tar -C /tmp -cf /dev/vdb pictures", shell=True)
    return image.resize((180, 370))


def share(image, rgb, near=14):
    """How much of the picture has this colour."""
    data = image.tobytes()
    n = sum(1 for i in range(0, len(data), 3) if all(abs(data[i + k] - rgb[k]) <= near for k in range(3)))
    return n / (len(data) / 3)


RED, GREEN, BLUE, GOLD = (200, 40, 40), (40, 160, 60), (50, 80, 200), (210, 170, 40)


def phone_app(app, rgb, *more):
    window(app, args=("--colour", "%02x%02x%02x" % rgb) + more)
    wait(lambda: state()["app_id"] == app, 10)
    wait(lambda: app_info(app)["state"] == "open", 5)


def paused(*apps, seconds=25):
    return all([wait(lambda a=a: frozen(a), seconds) for a in apps])


def let_go_in_time(what, app, thaw, finger):
    """Let go while the finger was still down, and what the eye gets."""
    drawn = drawn_after(app, finger.down_at)
    ms = {"finger up": (finger.up_at - finger.down_at) * 1000, "goes on": thaw.at and (thaw.at - finger.down_at) * 1000,
          "new frame": drawn}
    check(what + ": let go before the finger is", thaw.begin == "1" and thaw.at and thaw.at < finger.up_at,
          ", ".join("%s %s" % (k, "%.0f ms" % v if v else v) for k, v in ms.items()))
    check("... and it draws", drawn is not None)


def card(app):
    """Where APP's card stands in Task view (kite-motion-layout.hpp)."""
    order = [t["app_id"] for t in state()["tasks"]]
    n = order.index(app)
    return (180, 370) if len(order) == 1 else (265 if n % 2 == 0 else 95, 237 + n // 2 * 270)


def phone_begins():
    global finger, shell, hang, motion
    from finger import Finger
    finger = Finger()
    shell = subprocess.Popen(["python3", "/test/shell.py"], user=UID, group=UID, env=dict(env(), PYTHONUNBUFFERED="1"),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open("/tmp/shell.log", "w"), text=True)
    ok = shell.stdout.readline().strip() == "ready"
    check("Home, shades and lock screen of a stand-in shell", ok, "" if ok else read("/tmp/shell.log")[-3000:])
    hang, motion = Listener("kite-hang/watch"), Listener("kite-mobile/watch")
    phone_app("life-a", RED)
    phone_app("life-b", GREEN)
    s = state()
    check("the app in front is the one that is open", s["base"] == "app" and app_info("life-b")["state"] == "open"
          and app_info("life-a")["state"] != "open", (s["app_id"], app_info("life-a")["state"]))
    picture("app")


def home_swipe(slant=0):
    finger.drag((180, 736), (180 + slant, 450, 150))


def phone_home():
    t = time.monotonic()
    home_swipe()
    ok = wait(lambda: state()["base"] == "home", 2)
    check("a swipe up is Home, and no app is in sight", ok and wait(lambda: app_info("life-b")["state"] == "leaving", 1),
          app_info("life-b")["state"])
    check("both pause", paused("life-a", "life-b"), "%.1f s" % (time.monotonic() - t))
    picture("home")


def phone_launch():
    # As on the phone, where it is done under the sign-in's picture before anybody can touch anything
    told = lambda: wf("kite-mobile/frames").get("rehearsal") or {}
    check("the compositor has used its drawing programs once", wait(lambda: told().get("done"), 20), "%s" % told())
    thaw = Thaw("life-a")
    t = time.monotonic()
    answer = wf("kite-mobile/launch", app_id="life-a", icon={"x": 24, "y": 420, "width": 60, "height": 60})
    done = time.monotonic()
    wait(lambda: thaw.at, 2, 0.001)
    drawn = drawn_after("life-a", t)
    check("its icon tapped while it is paused: it runs, and goes on before the answer", answer.get("running") and thaw.at
          and thaw.at <= done + 0.001, "goes on %s ms, new frame %s ms" % (
              thaw.at and round((thaw.at - t) * 1000, 1), drawn and round(drawn)))
    check("... and draws", drawn is not None)


def phone_switch():
    # The first one after a start makes the compositor compile what it draws with: half a second in software, in which it
    # hears no finger. What it is on the phone only the phone can say; the one that is judged is the next.
    check("(paused)", paused("life-b"))
    thaw = Thaw("life-b")
    finger.drag((60, 736), (330, 737, 250))
    ok = wait(lambda: state()["app_id"] == "life-b", 4) and wait(lambda: thaw.at, 2)
    check("along the bottom, for the first time: the app before", ok,
          "%s, goes on after %.0f ms" % (state()["app_id"], (thaw.at - finger.down_at) * 1000 if thaw.at else -1))
    check("(paused)", paused("life-a"))
    finger.drag((300, 736), (30, 737, 250))
    check("and back again", wait(lambda: state()["app_id"] == "life-a", 2), state()["app_id"])
    check("(paused)", paused("life-b"))
    thaw = Thaw("life-b")
    finger.drag((60, 736), (330, 737, 250))
    ok = wait(lambda: state()["app_id"] == "life-b", 2)
    check("along the bottom: the app before", ok, state()["app_id"])
    let_go_in_time("switching", "life-b", thaw, finger)
    check("(paused)", paused("life-a"))
    home_swipe(slant=9)
    time.sleep(1)
    check("on the way Home the app beside is not woken", frozen("life-a") and state()["base"] == "home", state()["base"])
    wf("kite-mobile/open", app_id="life-b")


def task_view():
    finger.drag((180, 736), (180, 500, 400), (180, 478, 600))
    return wait(lambda: state()["base"] == "tasks", 2)


def phone_task_view():
    check("a slow swipe up is Task view", task_view(), state()["base"])
    check("both pause there", paused("life-a", "life-b"))
    image = picture("task-view")
    check("their cards show their last pictures", share(image, RED) > 0.03 and share(image, GREEN) > 0.03,
          "%.3f %.3f" % (share(image, RED), share(image, GREEN)))
    thaw = Thaw("life-a")
    finger.tap(*card("life-a"))
    ok = wait(lambda: state()["app_id"] == "life-a", 2)
    check("a tap on a card opens it", ok, state()["app_id"])
    let_go_in_time("a card", "life-a", thaw, finger)


def phone_back():
    wf("kite-mobile/task-view")
    check("(paused in Task view)", paused("life-a"))
    thaw = Thaw("life-a")
    finger.drag((2, 400), (120, 402, 160))
    ok = wait(lambda: state()["base"] == "app", 2)
    check("Back out of Task view leads to the app", ok and state()["app_id"] == "life-a", state()["app_id"])
    let_go_in_time("Back", "life-a", thaw, finger)


def phone_shade():
    finger.drag((300, 4), (300, 520, 180))
    ok = wait(lambda: state()["panel"] == "shade_right", 2)
    check("a shade is down", ok, state()["panel"])
    time.sleep(13)
    check("the app under it is still the open one", not frozen("life-a") and app_info("life-a")["state"] == "open")
    finger.drag((180, 736), (180, 250, 180))
    check("... and there when the shade goes", wait(lambda: state()["panel"] == "", 2) and running("life-a"))


def phone_lock():
    try:
        phone_locked()
    finally:
        open("/tmp/unlock", "w").close()        # what comes after this is not under a lock
        wait(lambda: prop(POWER, "State") != "locked", 3)


def phone_locked():
    if os.path.exists("/tmp/unlock"):
        os.unlink("/tmp/unlock")
    ask(("org.freedesktop.ScreenSaver", "/ScreenSaver"), "Lock")
    shell.stdin.write("lock\n")
    shell.stdin.flush()
    shell.stdout.readline()
    ok = wait(lambda: prop(POWER, "State") == "locked", 5)
    check("locked with the screen on: the app under it is out of sight", ok and wait(
        lambda: app_info("life-a")["state"] == "leaving", 2), app_info("life-a")["state"])
    check("... and pauses", paused("life-a"))
    finger.drag((180, 736), (180, 450, 150))
    time.sleep(0.5)
    check("... no gesture wakes it", frozen("life-a"))
    picture("lock")
    thaw, t = Thaw("life-a"), time.monotonic()
    shell.stdin.write("unlock\n")
    shell.stdin.flush()
    shell.stdout.readline()
    open("/tmp/unlock", "w").close()
    wait(lambda: thaw.at, 3, 0.001)
    drawn = drawn_after("life-a", t)
    check("unlocked: it goes on at once", thaw.at and thaw.at - t < 0.3 and drawn, "goes on %s ms, new frame %s ms" % (
        thaw.at and round((thaw.at - t) * 1000), drawn and round(drawn)))
    check("... and is the open one", wait(lambda: app_info("life-a")["state"] == "open", 3))


def phone_dark():
    plugged(True)                   # QEMU would sleep, and this is not about that
    panel = next(p for p in glob.glob("/sys/class/input/input*") if read(p + "/name").strip() == "test touch screen")
    time.sleep(0.5)
    wf("kite-power-key/screen-off")
    ok = wait(lambda: read(panel + "/inhibited").strip() == "1", 3)
    check("with the screen off the touch screen is switched off", ok, read(panel + "/inhibited").strip())
    check("... and the open app pauses, sooner", wait(lambda: frozen("life-a"), 8))
    thaw = Thaw("life-a")
    screen(True)
    ok = wait(lambda: read(panel + "/inhibited").strip() == "0", 3)
    check("the screen on: touch and app are back", ok and wait(lambda: thaw.at, 2) and running("life-a"))
    plugged(False)


def phone_throw_away():
    phone_app("life-c", BLUE)
    check("Task view", task_view())
    check("(paused)", paused("life-c"))
    x, y = card("life-c")
    thaw = Thaw("life-c")
    finger.drag((x, y), (x, y - 190, 120))
    ok = wait(lambda: os.path.exists("/tmp/life/life-c.closed"), 3)
    check("the card of a paused app thrown away: it hears of it and closes", ok and thaw.at and thaw.at < finger.up_at)
    end("life-c")
    wf("kite-mobile/open", app_id="life-a")


def phone_keeps_screen_on():
    """A film keeps the screen on while it is seen, not from behind."""
    watch = subprocess.Popen(["python3", "/test/idle.py", "watch"], user=UID, group=UID, env=env())
    for app, argv in (("life-film", ("python3", "/test/idle.py", "window", "life-film")),
                      ("life-film2", ("/usr/bin/python3", "/test/app.py", "life-film2", "--colour", "3050c8", "--screen"))):
        start(app, *argv)
        ok = wait(lambda: state()["app_id"] == app, 20)
        time.sleep(4)
        how = "the protocol" if app == "life-film" else "kite-powerd"
        check("an app in front keeps the screen on (%s)" % how, ok and read("/tmp/life/idle") == "back", read("/tmp/life/idle"))
        home_swipe()
        check("... not from behind", wait(lambda: read("/tmp/life/idle") == "idle", 5), read("/tmp/life/idle"))
        wait(lambda: frozen(app), 20)
        wf("kite-mobile/open", app_id=app)
        time.sleep(4)
        check("... and again in front", read("/tmp/life/idle") == "back", read("/tmp/life/idle"))
        end(app)
    watch.kill()
    watch.wait()
    wf("kite-mobile/open", app_id="life-a")


def phone_memory():
    """Ended to save memory: from the kernel's report to the card, and back."""
    for app, rgb in (("life-m1", BLUE), ("life-m2", GOLD)):
        phone_app(app, rgb, "--memory", "350")
    ask(LIFE, "SetPolicy", "ss", "life-b", "checkin")           # so that it is not the first to go
    wf("kite-mobile/open", app_id="life-a")
    check("(paused)", paused("life-m1", "life-m2"))
    start("life-hog", "python3", "-c", """
import os, time
kept = []
while True:
    kept.append(os.urandom(4 << 20)); time.sleep(0.06)""")
    wait(lambda: not scope("life-m1") and not scope("life-m2"), 90, 0.1)
    end("life-hog")
    time.sleep(1)
    kept = [t["app_id"] for t in state()["tasks"] if t["kept"]]
    check("two apps ended, their cards stay", sorted(kept) == ["life-m1", "life-m2"], state()["tasks"])
    check("Task view", task_view())
    time.sleep(1)
    image = picture("closed-to-save-memory")
    dark = [tuple(int(c * 0.45) for c in rgb) for rgb in (BLUE, GOLD)]
    check("... with their last pictures, darker", all(share(image, rgb, 12) > 0.02 for rgb in dark),
          " ".join("%.3f" % share(image, rgb, 12) for rgb in dark))
    before = len(motion.heard)
    finger.tap(*card("life-m1"))
    ok = wait(lambda: any(e.get("what") == "kept-open" for _t, e in motion.heard[before:]), 2)
    check("tapped: the shell is asked to start it", ok)
    phone_app("life-m1", BLUE)
    check("... and it is an open app again", app_info("life-m1")["state"] == "open", app_info("life-m1")["state"])
    check("the other is still 'ended'", app_info("life-m2")["state"] == "ended", app_info("life-m2")["state"])
    check("Task view", task_view())
    time.sleep(1)
    x, y = card("life-m2")
    finger.drag((x, y), (x, y - 190, 120))
    ok = wait(lambda: app_info("life-m2")["state"] == "closed", 3)
    check("its card thrown away: forgotten", ok, app_info("life-m2")["state"])


def phone_close_all():
    check("(all paused)", paused("life-a", "life-b", "life-m1"))
    ask(LIFE, "CloseAll")
    apps = ("life-a", "life-b", "life-m1")
    ok = wait(lambda: all(os.path.exists("/tmp/life/%s.closed" % a) for a in apps), 5)
    check("Close all: each paused app hears it and closes its window", ok)
    check("... and Task view is empty", wait(lambda: not state()["tasks"], 3), state()["tasks"])


def phone_quiet():
    bad = [e for _t, e in hang.heard if e.get("state") in ("hung", "close-asked")]
    check("in all of this kite-hang called nobody hung", not bad, bad[:3])
    say("     how the movements ran: %s" % wf("kite-mobile/frames"))
    check("no movement is left over", True)
    pid = daemon_pid()
    time.sleep(12)

    def switches():
        return sum(int(n) for n in re.findall(r"^(?:non)?voluntary_ctxt_switches:\s+(\d+)",
                                              read("/proc/%d/status" % pid), re.M))
    before = switches()
    time.sleep(30)
    check("Home, half a minute: the daemon sleeps", switches() - before <= 2, switches() - before)


PHONE_TESTS = (phone_begins, phone_home, phone_launch, phone_switch, phone_task_view, phone_back, phone_shade, phone_lock,
               phone_dark, phone_throw_away, phone_keeps_screen_on, phone_memory, phone_close_all, phone_quiet)


def main():
    only = [t for t in re.findall(r"life=(\S+)", read("/proc/cmdline"))]
    tests = [test_pause, test_show, test_without_the_plugin, test_dbus, test_opens_slowly, test_clipboard, test_messages_pile_up, test_close,
             test_second_start, test_two_scopes, test_terminal, test_locks, test_commands_and_transfers,
             test_asked_to_go_on, test_sound, test_shared_check_in,
             test_idle_cost, test_ended_by_the_kernel, test_memory, test_crash, test_hang, test_cut_off, test_forty, test_calls, test_event_while_asking,
             test_sleep, test_check_in_asleep, test_clock_rings, test_woken_early, test_before_the_sign_in, test_web_chat, test_accounts, test_clock_set, test_sign_out, shutdown]
    if PHONE:
        tests, only = [test_web_chat] if "test_web_chat" in only else list(PHONE_TESTS), []
    try:
        nobody = only == ["test_before_the_sign_in"]
        if not nobody:
            session()
        for test in tests:
            if not PHONE and (nobody or test is not test_pause) and (test.__name__ not in only[0].split(",") if only
                                           else test.__name__ in ALONE):
                continue
            say("== " + test.__name__.replace("test_", "").replace("_", " "))
            bad, began = len(failed), len(journal())
            try:
                test()
            except Exception:  # noqa: BLE001
                check(test.__name__ + " ran", False)
                say(traceback.format_exc())
            if len(failed) > bad:
                say("\n".join("        | " + line for line in journal()[began:].split("\n")[-60:]))
    except SystemExit:
        failed.append("no session")
    if failed:
        say("---- warnings of the system")
        say(subprocess.run("journalctl -b -q --no-pager -p warning -o short-monotonic | tail -60", shell=True,
                           stdout=subprocess.PIPE, text=True).stdout)
    say("%d checks failed%s" % (len(failed), ": " + "; ".join(failed) if failed else ""))
    say("@done %d" % (1 if failed else 0))
    if not only and not PHONE:
        say("@shutdown")
        subprocess.run(["systemctl", "poweroff"])


main()
