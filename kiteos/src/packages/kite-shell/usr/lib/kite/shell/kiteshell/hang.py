"""Programs that stop responding, as in Windows: "Files is not responding".
Part of kite-shell.

The compositor's kite-hang plug-in (compositor/kite-wayfire/src/kite-hang.cpp)
notices a program that no longer answers (it pings a program only when its
windows are used, never on a timer), dims its windows with a "Not responding"
pill and drops the clicks and keys meant for them. This module watches it
(`kite-hang/watch`):

* `hung` / `responding` / `gone`: which windows are marked now;
* `close-asked`: the person tried to close a marked window (its close
  button, Alt+F4, the taskbar's Close window) or clicked into one. The shell
  then shows its dialog (kiteshell/hangdialog.py):

      Files is not responding
      If you close it, Text Editor and Settings will close too, and any work
      in them that is not saved will be lost.
      [Wait for the program to respond]  (the default; Escape, a click beside it)
      [Close the program]
      [Close and reopen]

  The dialog closes itself when the program responds again.

Closing ends the program's process (the pid kite-hang reports): SIGUSR2
first to KiteOS's own Python programs that catch it (faulthandler writes their
stacks to the session log, so a hang can be looked into afterwards), then
SIGTERM, then SIGKILL after 3 s if the same process (same start time in
/proc) is still there. SIGKILL also ends a stopped process. Only the person's
own processes are ended, never the shell's. kite-apphost's apps (Files, Text
Editor, Calculator, Screenshot, Settings) share one process: closing one
closes all, and the dialog names the others. "Close and reopen" starts the
app again from its desktop file once the old process has gone (a fresh
start: no tabs or folders come back); the desktop file is found from the
window's app id with Task Manager's own index (kite-tasks: desktop id, then
StartupWMClass, then a reverse-DNS id's last part).

The taskbar's Close window asks first (`close_checks`): a window whose
program does not respond gets the dialog instead of a close request; every
other one is pinged with the close, so a close it never answers leads to the
dialog too.

The data code (events, names, wording, the kill sequence) needs no GTK and
no compositor; tests/shell/test_shell_hang.py runs it on a fake /proc
(KITE_PROC).

    python3 -m kiteshell.hang          this module on its own

Costs while idle: one open socket to the compositor, silent until a window
stops responding. While a process is being ended: one 3 s timer and a pidfd
watch for its exit (for "Close and reopen"). Nothing at all without the
plug-in.
"""
import importlib.machinery
import importlib.util
import os
import signal
import sys

PLUGIN = "kite-hang"
WATCH = PLUGIN + "/watch"
STATE = PLUGIN + "/state"
PING = PLUGIN + "/ping"
EVENT = PLUGIN
STATES = ("hung", "responding", "close-asked", "gone")
TERM_GRACE_MS = 3000                 # SIGTERM, then SIGKILL after this
REOPEN_DELAY_MS = 250                # after the old process has gone (the bus name follows)
REOPEN_FALLBACK_MS = TERM_GRACE_MS + 1000   # without a pidfd
KITE_PROGRAMS = "/usr/lib/kite/"     # KiteOS's own programs (faulthandler on SIGUSR2)

TITLE = "%s is not responding"
UNKNOWN_APP = "This program"
SUB_ALONE = "If you close it, any work that is not saved will be lost."
SUB_SHARED = "If you close it, %s will close too, and any work in them that is not saved will be lost."
SUB_NO_PID = "KiteOS cannot tell which program this window belongs to, so you can only wait for it."
WAIT = "Wait for the program to respond"
CLOSE = "Close the program"
REOPEN = "Close and reopen"


def log(text):
    print("kiteshell.hang: %s" % text, flush=True)


def proc_root():
    return os.environ.get("KITE_PROC", "/proc")


def tasks_bin():
    return os.environ.get("KITE_TASKS_BIN", "/usr/bin/kite-tasks")


# ------------------------------------------------------------------ events --
def parse_event(event):
    """(state, view, reason) for a kite-hang event, else None. VIEW is a
    dict with an int "id" and "pid", and "app-id" and "title" as text."""
    if not isinstance(event, dict) or event.get("event") != EVENT:
        return None
    state = event.get("state")
    view = event.get("view")
    if state not in STATES or not isinstance(view, dict):
        return None
    try:
        vid = int(view.get("id"))
        pid = int(view.get("pid") or 0)
    except (TypeError, ValueError):
        return None
    clean = {"id": vid, "pid": max(pid, 0), "app-id": str(view.get("app-id") or ""),
             "title": str(view.get("title") or "")}
    return state, clean, str(event.get("reason") or "")


def others(view, hung_views):
    """The app ids of the other apps whose windows share VIEW's process
    (kite-apphost's apps), in the order given, without VIEW's own app."""
    pid = view.get("pid") or 0
    own = (view.get("app-id") or "").lower()
    out = []
    if pid <= 0:
        return out
    for v in hung_views:
        app = v.get("app-id") or ""
        if (v.get("pid") or 0) == pid and app and app.lower() != own and app not in out:
            out.append(app)
    return out


def join_names(names):
    """"Files", "Files and Settings", "Files, Text Editor and Settings"."""
    names = [n for n in names if n]
    if len(names) <= 1:
        return names[0] if names else ""
    return ", ".join(names[:-1]) + " and " + names[-1]


def wording(name, other_names=(), known_pid=True):
    """(title, line under it) for the dialog."""
    title = TITLE % (name or UNKNOWN_APP)
    if not known_pid:
        return title, SUB_NO_PID
    shared = [n for n in other_names if n and n != name]
    # One name once ("Text Editor" with two windows is not "Text Editor and Text Editor").
    unique = []
    for n in shared:
        if n not in unique:
            unique.append(n)
    if unique:
        return title, SUB_SHARED % join_names(unique)
    return title, SUB_ALONE


# ------------------------------------------------------------- app names --
def load_tasks(path=None):
    """Task Manager's code as a module (kite-tasks has no .py name), or None.
    Only its data part runs on import; its window is built when it runs."""
    path = path or tasks_bin()
    if not os.path.isfile(path):
        return None
    try:
        loader = importlib.machinery.SourceFileLoader("kite_tasks_for_hang", path)
        spec = importlib.util.spec_from_loader(loader.name, loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        return module
    except Exception as e:                       # Task Manager missing or broken: app ids only
        log("kite-tasks: %s: %s" % (type(e).__name__, e))
        return None


class AppNames:
    """An app id's name and desktop file, from Task Manager's index (built
    once, when first asked: it reads every .desktop file)."""

    def __init__(self, index=None, tasks_path=None):
        self._index = index
        self.tasks_path = tasks_path

    def index(self):
        if self._index is None:
            module = load_tasks(self.tasks_path)
            self._index = module.AppIndex() if module is not None else False
        return self._index or None

    def find(self, app_id):
        index = self.index()
        return index.find_id(app_id) if index is not None and app_id else None

    def name(self, app_id):
        app = self.find(app_id)
        return app["name"] if app else (app_id or "")

    def icon(self, app_id):
        app = self.find(app_id)
        return app.get("icon") if app else None

    def desktop_id(self, app_id):
        """The desktop file to start the app again with ("kite-files.desktop"), or None."""
        app = self.find(app_id)
        return app["id"] + ".desktop" if app else None


# --------------------------------------------------------- ending a process --
def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return None


def start_time(pid, proc=None):
    """The process's start time (field 22 of /proc/PID/stat), or None when
    there is no such process. Same pid, other start time: another process."""
    text = _read(os.path.join(proc or proc_root(), str(int(pid)), "stat"))
    if not text or ")" not in text:
        return None
    fields = text.rsplit(")", 1)[1].split()
    try:
        return int(fields[19])                   # fields[0] is field 3 (state)
    except (IndexError, ValueError):
        return None


def status_fields(pid, proc=None):
    out = {}
    for line in (_read(os.path.join(proc or proc_root(), str(int(pid)), "status")) or "").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            out[key.strip()] = value.strip()
    return out


def owner(pid, proc=None):
    """The real uid of the process, or None."""
    try:
        return int(status_fields(pid, proc).get("Uid", "").split()[0])
    except (IndexError, ValueError):
        return None


def catches(pid, signum, proc=None):
    """Whether the process has its own handler for SIGNUM (SigCgt)."""
    try:
        mask = int(status_fields(pid, proc).get("SigCgt", "0"), 16)
    except ValueError:
        return False
    return bool(mask & (1 << (int(signum) - 1)))


def is_kite_program(pid, proc=None):
    """KiteOS's own Python programs (the app host, Files): they dump their
    stacks on SIGUSR2 (faulthandler)."""
    cmdline = (_read(os.path.join(proc or proc_root(), str(int(pid)), "cmdline")) or "").split("\0")
    return any(part.startswith(KITE_PROGRAMS) for part in cmdline)


def may_end(pid, proc=None, uid=None, own_pid=None):
    """Whether the shell may end PID: a real process of the person's own,
    not init and not the shell itself."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 1 or pid == (own_pid if own_pid is not None else os.getpid()):
        return False
    if start_time(pid, proc) is None:
        return False
    return owner(pid, proc) == (uid if uid is not None else os.getuid())


def end_program(pid, kill=os.kill, later=None, proc=None, uid=None, own_pid=None):
    """Ask PID to end: SIGUSR2 first when it is a KiteOS program that catches
    it (its stacks go to the session log), then SIGTERM, then, after
    TERM_GRACE_MS, SIGKILL if the same process is still there. LATER(ms, fn)
    runs fn after ms ms (a GLib timeout in the shell; None: no SIGKILL).
    The signals sent, in order (empty when it may not be ended)."""
    if not may_end(pid, proc, uid, own_pid):
        return []
    pid = int(pid)
    start = start_time(pid, proc)
    sent = []
    if catches(pid, signal.SIGUSR2, proc) and is_kite_program(pid, proc):
        try:
            kill(pid, signal.SIGUSR2)
            sent.append(signal.SIGUSR2)
        except OSError:
            pass
    try:
        kill(pid, signal.SIGTERM)
        sent.append(signal.SIGTERM)
    except ProcessLookupError:
        return sent
    except OSError as e:
        log("cannot end %d: %s" % (pid, e))
        return sent
    if later is not None:
        later(TERM_GRACE_MS, lambda: force_end(pid, start, kill, proc))
    return sent


def force_end(pid, start, kill=os.kill, proc=None):
    """SIGKILL for PID if it is still the process that started at START
    (a stopped process too). True when it was sent."""
    if start is None or start_time(pid, proc) != start:
        return False
    try:
        kill(pid, signal.SIGKILL)
        return True
    except OSError:
        return False


# ------------------------------------------------------------ the taskbar --
def ask_before_close(view_id, call=None):
    """kite-hang/ping with close for one window: True when its program does
    not respond (kite-hang then asks for the dialog; the window must not get
    a close request). False without the plug-in."""
    from . import wf
    try:
        answer = (call or wf.call)(PING, {"id": int(view_id), "close": True}, timeout=0.5)
    except (wf.Error, TypeError, ValueError):
        return False
    return bool(isinstance(answer, dict) and answer.get("hung"))


def close_checks(facts):
    """For the taskbar's Close window: one bool per window of FACTS
    ([(app ids, title, pid)], as the taskbar gives them), True where the
    window's program does not respond. All False without kite-hang."""
    part = _part
    if part is None:
        return [False] * len(facts)
    if part.watch is None and not part.connect():
        return [False] * len(facts)
    from . import taskbar, wf
    try:
        views = wf.views()
    except wf.Error:
        return [False] * len(facts)
    ids = taskbar.match_views(facts, views, aligned=True)
    return [bool(i is not None and ask_before_close(i)) for i in ids]


# ----------------------------------------------------------- the shell part --
class Hang:
    def __init__(self, app, kill=os.kill):
        self.app = app
        self.kill = kill
        self.watch = None
        self.hung = {}                         # view id -> view (from the events)
        self.dialog = None
        self.dialog_view = None
        self.exits = {}                        # pid -> GLib source of its pidfd watch

    def start(self):
        self.connect()
        return self

    def stop(self):
        self.disconnect()
        self.close_dialog()
        from gi.repository import GLib
        for source in list(self.exits.values()):
            GLib.source_remove(source)
        self.exits.clear()

    # ---- the watch ----
    def connect(self):
        """Watch the plug-in when it is loaded. True when watching."""
        from . import wf
        self.disconnect()
        known = wf.knows(WATCH)
        if known is None:                       # busy just now: as soon as it says so
            wf.when_known(WATCH, lambda yes: yes and self.watch is None and self.connect())
        if not known:
            return False
        try:
            answer = wf.call(STATE)
        except wf.Error:
            answer = {}
        self.hung = {}
        for view in (answer.get("views") or []) if isinstance(answer, dict) else []:
            parsed = parse_event({"event": EVENT, "state": "hung", "view": view})
            if parsed:
                self.hung[parsed[1]["id"]] = parsed[1]
        self.watch = wf.Watch(self.on_event, method=WATCH, again=self.look_again)
        if self.watch.sock is None:
            self.watch = None
            wf.when_known(WATCH, lambda yes: yes and self.watch is None and self.connect())
        return self.watch is not None

    def look_again(self):
        """After a cut connection: the marks as they are now."""
        self.connect()
        if self.dialog_view is not None:
            self.after_change(self.dialog_view)

    def disconnect(self):
        if self.watch is not None:
            self.watch.close()
            self.watch = None

    def on_event(self, event):
        parsed = parse_event(event)
        if parsed is None:
            return
        state, view, reason = parsed
        if state == "hung":
            self.hung[view["id"]] = view
        elif state in ("responding", "gone"):
            self.hung.pop(view["id"], None)
            self.after_change(view)
        elif state == "close-asked":
            self.hung.setdefault(view["id"], view)
            self.ask(view, reason)

    def after_change(self, view):
        """A window responds again or went away: the dialog goes when no
        window of its program is still marked."""
        shown = self.dialog_view
        if shown is None or self.dialog is None:
            return
        same = (shown["id"] == view["id"] or
                (shown["pid"] > 0 and shown["pid"] == view["pid"]))
        if not same:
            return
        left = [v for v in self.hung.values()
                if v["id"] == shown["id"] or (shown["pid"] > 0 and v["pid"] == shown["pid"])]
        if not left:
            self.close_dialog()

    # ---- the dialog ----
    def ask(self, view, reason=""):
        if self.dialog is not None and self.dialog.is_open():
            return                             # one at a time; it is asked again on the next try
        names = AppNames()
        name = names.name(view["app-id"])
        other_names = [names.name(a) for a in others(view, list(self.hung.values()))]
        title, sub = wording(name, other_names, view["pid"] > 0)
        from . import hangdialog
        self.dialog_view = view
        self.dialog = hangdialog.HangDialog(
            self.app, title, sub, icon=names.icon(view["app-id"]),
            can_close=view["pid"] > 0,
            can_reopen=view["pid"] > 0 and names.desktop_id(view["app-id"]) is not None,
            on_wait=self.on_wait,
            on_close=lambda: self.on_close(False, names),
            on_reopen=lambda: self.on_close(True, names))
        self.dialog.present()

    def close_dialog(self):
        if self.dialog is not None:
            self.dialog.close()
        self.dialog = None
        self.dialog_view = None

    def on_wait(self):
        self.dialog = None
        self.dialog_view = None

    def on_close(self, reopen, names):
        view = self.dialog_view
        self.close_dialog()
        if view is None or view["pid"] <= 0:
            return
        desktop = names.desktop_id(view["app-id"]) if reopen else None
        self.end(view["pid"], desktop)

    # ---- ending and starting again ----
    def end(self, pid, desktop=None):
        """End PID; with DESKTOP, start that app again once PID has gone."""
        from gi.repository import GLib
        if not may_end(pid):
            log("did not end %d (not yours, or gone)" % pid)
            return
        # The exit watch before the signals: the process may be gone at once.
        watching = self.watch_exit(pid, desktop) if desktop else False
        end_program(pid, self.kill, later=self.later)
        if desktop and not watching:
            GLib.timeout_add(REOPEN_FALLBACK_MS, lambda: (self.launch(desktop), False)[1])

    @staticmethod
    def later(ms, fn):
        from gi.repository import GLib
        GLib.timeout_add(ms, lambda: (fn(), False)[1])

    def watch_exit(self, pid, desktop):
        """A pidfd that becomes readable when PID exits (Linux 5.3+): no
        polling. False when one cannot be had (then a timer stands in)."""
        from gi.repository import GLib
        try:
            fd = os.pidfd_open(int(pid))
        except (AttributeError, OSError):
            return False

        def exited(_fd, _condition, *_data):
            self.exits.pop(pid, None)
            try:
                os.close(fd)
            except OSError:
                pass
            GLib.timeout_add(REOPEN_DELAY_MS, lambda: (self.launch(desktop), False)[1])
            return False

        old = self.exits.pop(pid, None)
        if old:
            GLib.source_remove(old)
        self.exits[pid] = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, fd, GLib.IOCondition.IN, exited)
        return True

    def launch(self, desktop):
        from gi.repository import Gdk, Gio, GLib
        try:
            info = Gio.DesktopAppInfo.new(desktop)
        except TypeError:
            info = None
        if info is None:
            log("cannot reopen %s: no such app" % desktop)
            return
        from . import appscope
        # Started again in a scope of its own, apart from the desktop.
        context = appscope.launch_context(info, Gdk.Display.get_default())
        try:
            info.launch([], context)
        except GLib.Error as e:
            log("cannot reopen %s: %s" % (desktop, e.message))


_part = None


def start(app):
    global _part
    _part = Hang(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    from . import app as shell_app
    sys.exit(shell_app.run_alone("hang"))
