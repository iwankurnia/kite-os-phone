#!/usr/bin/python3
"""The test inside the virtual machine, as root: real systemd scopes, the real
freezer, Wayfire, PipeWire, D-Bus, logind, a clock chip that wakes the machine.
Prints one line for each check; @done N at the end."""
import glob
import os
import re
import signal
import subprocess
import sys
import time
import traceback
import wave

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/shell"]
from gi.repository import Gio, GLib  # noqa: E402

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
    return max(found, key=lambda p: os.stat(p).st_ctime_ns) if found else None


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


# ------------------------------------------------------------------- the tests --
def session():
    subprocess.run(["systemctl", "start", "life-session.service"], check=False)
    ok = wait(lambda: os.path.exists("/tmp/life-session-ready"), 60)
    check("a login session with Wayfire", ok)
    ok = wait(lambda: daemon_pid() and "kite-life: running" in journal(), 30)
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
    for n in range(3000):
        bus().emit_signal(None, "/a", "a.b", "Noise", GLib.Variant("(s)", ("x" * 200,)))
    bus().flush_sync(None)
    time.sleep(1)
    check("signals to everybody wake nobody", frozen("life-bus"))
    end("life-bus")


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
    for name in names:
        window(name, args=("--memory", "350"))
        time.sleep(1)
    ask(LIFE, "SetPolicy", "ss", "life-m1", "checkin")
    focus("life-b")
    for name in names:
        check("(%s paused)" % name, wait(lambda: frozen(name), 30))
    say("     free: %d MB" % (prop(LIFE, "MemoryFree") >> 20))
    info = app_info("life-m2")
    check("the memory of an app", 350 <= info["memory"] >> 20 <= 480, info["memory"] >> 20)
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
ALONE = ("test_sleep", "test_check_in_asleep", "test_clock_rings", "test_woken_early")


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
    ended = [p.wait(5) for p in started.pop("life-a")]
    check("signing out with a paused app", took < 15 and not any(os.path.exists("/proc/%d" % p) for p in pids),
          "%.1f s" % took)
    check("... which went on and ended by itself, not killed", -signal.SIGKILL not in ended, ended)
    for f in ("/tmp/life-session-ready",):
        if os.path.exists(f):
            os.unlink(f)
    subprocess.run(["systemctl", "start", "life-session.service"])
    ok = wait(lambda: os.path.exists("/tmp/life-session-ready"), 60) and wait(
        lambda: "kite-life: running" in journal(time.time() - 30), 30)
    check("signing in again", ok)
    bus.kept = None


def shutdown():
    window("life-a")
    window("life-b")
    check("(paused for the shutdown)", paused_now("life-a"))


def main():
    only = [t for t in re.findall(r"life=(\S+)", read("/proc/cmdline"))]
    tests = [test_pause, test_show, test_without_the_plugin, test_dbus, test_clipboard, test_messages_pile_up, test_close,
             test_second_start, test_locks, test_commands_and_transfers,
             test_asked_to_go_on, test_sound, test_shared_check_in,
             test_idle_cost, test_ended_by_the_kernel, test_memory, test_crash, test_hang, test_calls, test_event_while_asking,
             test_sleep, test_check_in_asleep, test_clock_rings, test_woken_early, test_accounts, test_sign_out, shutdown]
    try:
        session()
        for test in tests:
            if test is not test_pause and (test.__name__ not in only[0].split(",") if only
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
    if not only:
        say("@shutdown")
        subprocess.run(["systemctl", "poweroff"])


main()
