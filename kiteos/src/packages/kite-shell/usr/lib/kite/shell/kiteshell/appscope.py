"""Apps the desktop starts run in a scope of their own, apart from the desktop.

The shell lives in the login session's scope (session-N.scope), whose memory
KiteOS protects (kite-system: session-.scope.d/60-kite-memory.conf), so the
pointer, the taskbar and the lock screen keep answering when memory runs
short. An app the shell starts would inherit that place, and with it the
protection; so each one is moved, as it starts, into a transient scope
app-kite-<desktop id>-<pid>.scope in the user's app.slice (the freedesktop.org
naming, as /usr/lib/kite/shell/kite-run-app makes them), and its
out-of-memory score is raised to 200, so the kernel, earlyoom and
Alt+SysRq+F end an app before any part of the desktop.

    ctx = appscope.hook(display.get_app_launch_context())   # GIO launches
    info.launch([], ctx)
    appscope.move(pid, "kite-files")                        # a pid of our own

How: GLib's AppLaunchContext emits "launched" with the new process's pid
(the app itself: GLib reports the grandchild of its double fork) right after
it is started; one asynchronous D-Bus call, StartTransientUnit on the user's
service manager, then moves it (the manager asks the system's manager when
the process sits in the session's scope, which belongs to root). In-process
rather than running kite-run-app --pid: no fork and exec of a shell and
busctl per launch, so the move lands within a millisecond or two, mostly
before the app has started children of its own (those would stay behind),
and nothing depends on PATH. The call never blocks the shell; when anything
fails (no user service manager, no session bus, the app already gone) the app
simply stays where it is, as before.

Costs: one D-Bus call per app launch, nothing while idle.
"""
import os
import sys

BUS_NAME = "org.freedesktop.systemd1"
BUS_PATH = "/org/freedesktop/systemd1"
MANAGER = "org.freedesktop.systemd1.Manager"
SLICE = "app.slice"
OOM_SCORE = 200                     # as kite-run-app; browser tabs set 300 or more themselves
CALL_MS = 5000
PROC = os.environ.get("KITE_PROC", "/proc")
SYSTEMD_RUN = os.environ.get("KITE_SYSTEMD_RUN", "/run/systemd/system")
DEBUG = bool(os.environ.get("KITE_SHELL_DEBUG"))


def log(text):
    if DEBUG:
        print("kiteshell.appscope: %s" % text, file=sys.stderr, flush=True)


def app_id(app):
    """The application id: a desktop id ("kite-files.desktop", a
    Gio.DesktopAppInfo or a path) without its folder and ".desktop"."""
    name = None
    if isinstance(app, str):
        name = app
    elif app is not None:
        for getter in ("get_id", "get_filename", "get_executable"):
            try:
                name = getattr(app, getter)()
            except (AttributeError, TypeError):
                name = None
            if name:
                break
    name = os.path.basename(name or "")
    if name.endswith(".desktop"):
        name = name[:-len(".desktop")]
    return name or "app"


def escape(text):
    """A valid unit name part, as `systemd-escape` makes it ("-" -> "\\x2d")."""
    out = []
    for i, byte in enumerate(text.encode("utf-8", "replace")):
        c = chr(byte)
        if (c.isascii() and c.isalnum()) or c in ":_" or (c == "." and i > 0):
            out.append(c)
        elif c == "/":
            out.append("-")
        else:
            out.append("\\x%02x" % byte)
    return "".join(out)


def unit_name(app, pid):
    return "app-kite-%s-%d.scope" % (escape(app_id(app)), int(pid))


def raise_oom(pid, score=OOM_SCORE, proc=None):
    """Raise (never lower) the out-of-memory score of a process of ours."""
    path = os.path.join(proc or PROC, str(int(pid)), "oom_score_adj")
    try:
        with open(path) as f:
            now = int(f.read().strip())
        if now < score:
            with open(path, "w") as f:
                f.write("%d\n" % score)
        return True
    except (OSError, ValueError):
        return False


def _bus():
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def move(pid, app, bus=None, done=None):
    """Move process PID (an app just started) into a scope of its own and
    raise its out-of-memory score. Asynchronous; DONE(unit or None) is called
    with the outcome when given. False when it was not even tried."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 1:
        return False
    raise_oom(pid)
    if not os.path.isdir(SYSTEMD_RUN):          # no systemd: nowhere to make a scope
        return False
    unit = unit_name(app, pid)
    try:
        from gi.repository import Gio, GLib
        bus = bus or _bus()
        props = [("PIDs", GLib.Variant("au", [pid])),
                 ("Slice", GLib.Variant("s", SLICE)),
                 ("CollectMode", GLib.Variant("s", "inactive-or-failed")),
                 # systemd would end the whole app when the kernel ends one of
                 # its processes for want of memory: one tab, not all of Brave
                 ("OOMPolicy", GLib.Variant("s", "continue")),
                 ("Description", GLib.Variant("s", app_id(app)))]
        params = GLib.Variant("(ssa(sv)a(sa(sv)))", (unit, "fail", props, []))
    except Exception as e:                      # noqa: BLE001 - no bus: the app stays where it is
        log("%s: %s" % (unit, e))
        return False

    def finished(conn, result, *_data):
        try:
            conn.call_finish(result)
            log("%d is in %s" % (pid, unit))
            ok = unit
        except Exception as e:                  # noqa: BLE001 - gone already, no manager...
            log("%d stays where it is (%s)" % (pid, getattr(e, "message", e)))
            ok = None
        if done is not None:
            done(ok)

    try:
        bus.call(BUS_NAME, BUS_PATH, MANAGER, "StartTransientUnit", params,
                 GLib.VariantType.new("(o)"), Gio.DBusCallFlags.NO_AUTO_START, CALL_MS, None, finished)
    except Exception as e:                      # noqa: BLE001
        log("%s: %s" % (unit, e))
        return False
    return True


def platform_pid(platform_data):
    """The pid in a "launched" signal's platform data (a{sv}), or None."""
    if platform_data is None:
        return None
    try:
        value = platform_data.lookup_value("pid", None)
        pid = value.unpack() if value is not None else None
    except (AttributeError, TypeError):
        try:
            pid = dict(platform_data).get("pid")
        except (TypeError, ValueError):
            pid = None
    try:
        return int(pid) if pid else None
    except (TypeError, ValueError):
        return None


def note_use(info):
    """Opened from the desktop, a notification ...: Start's Recent begins with it, also when the app runs
    already and only comes to the front (a new window is told of by the taskbar)."""
    try:
        name = info.get_id() if info is not None else None
        start = sys.modules.get(__package__ + ".start") if __package__ else None
        if name and start is not None:
            start.note_use(name)
    except Exception as e:                      # noqa: BLE001 - never in the way of a launch
        log("Recent: %s" % e)


def hook(context, app=None):
    """CONTEXT (a Gio.AppLaunchContext, may be None) moves each app it starts
    into a scope of its own. APP names it; else the launched app's desktop id.
    Returns CONTEXT."""
    if context is None:
        return None

    def launched(_ctx, info, platform_data):
        note_use(info)
        pid = platform_pid(platform_data)
        if pid:
            move(pid, app if app is not None else info)

    try:
        context.connect("launched", launched)
    except Exception as e:                      # noqa: BLE001 - launching still works
        log("cannot follow launches: %s" % e)
    return context


def launch_context(app=None, display=None):
    """A launch context of the default display, hooked (None without one)."""
    try:
        if display is None:
            from gi.repository import Gdk
            display = Gdk.Display.get_default()
        context = display.get_app_launch_context() if display is not None else None
    except Exception:                           # noqa: BLE001
        context = None
    return hook(context, app)


def spawned(result, app):
    """Move what GLib.spawn_async started (its result tuple or a pid)."""
    pid = result[0] if isinstance(result, (tuple, list)) else result
    return move(pid, app)
