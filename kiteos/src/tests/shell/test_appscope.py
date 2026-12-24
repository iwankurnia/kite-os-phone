"""Apps in scopes of their own, apart from the desktop's protected memory
(kiteshell.appscope, kite-run-app, kite-autostart, wayfire.ini, kite-apphost),
and the desktop's Python programs under their own process names
(kiteshell.procname) for earlyoom's --avoid list, Task Manager and
kite-desktop-restart. Fake buses, a fake /proc and fake launch contexts: no
real scope is made, except by the opt-in test at the end
(KITE_TEST_LIVE_SCOPE=1, a `sleep` of its own)."""
import ast
import importlib.machinery
import importlib.util
import os
import re
import subprocess
import sys
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
APPS = os.path.join(PKG, "usr", "lib", "kite", "apps")
BIN = os.path.join(PKG, "usr", "bin")
KSH = os.path.join(SHELL, "kiteshell")
WAYFIRE_INI = os.path.join(PKG, "usr", "share", "kite", "shell", "wayfire.ini")
EARLYOOM = os.path.join(ROOT, "packages", "kite-system", "usr", "lib", "systemd", "system",
                        "earlyoom.service.d", "kite.conf")
sys.path.insert(0, SHELL)
sys.path.insert(0, HERE)

from gi.repository import GLib  # noqa: E402

from kiteshell import appscope, procname  # noqa: E402


def load_script(name, path):
    loader = importlib.machinery.SourceFileLoader(name, path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def source(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def function_source(path, name, cls=None):
    """The source of function NAME (in class CLS, at any depth) of PATH."""
    text = source(path)
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ClassDef) and cls and node.name != cls:
            continue
        holders = [node] if isinstance(node, ast.ClassDef) or cls is None else []
        for holder in holders:
            for item in ast.walk(holder):
                if isinstance(item, ast.FunctionDef) and item.name == name:
                    return ast.get_source_segment(text, item)
    raise AssertionError("no %s in %s" % (name, path))


# ------------------------------------------------------------------ names --
class Info:
    def __init__(self, ident=None, filename=None, exe=None):
        self.ident, self.filename, self.exe = ident, filename, exe

    def get_id(self):
        return self.ident

    def get_filename(self):
        return self.filename

    def get_executable(self):
        return self.exe


def test_app_id_from_desktop_ids_infos_and_paths():
    assert appscope.app_id("kite-files.desktop") == "kite-files"
    assert appscope.app_id("org.kiteos.Files") == "org.kiteos.Files"
    assert appscope.app_id("/usr/share/applications/brave-browser.desktop") == "brave-browser"
    assert appscope.app_id(Info("org.gnome.Calculator.desktop")) == "org.gnome.Calculator"
    assert appscope.app_id(Info(None, "/home/k/Desktop/my app.desktop")) == "my app"
    assert appscope.app_id(Info(None, None, "/usr/bin/gimp")) == "gimp"
    assert appscope.app_id(None) == appscope.app_id("") == "app"


def test_unit_names_are_escaped_like_systemd_escape():
    assert appscope.unit_name("kite-files.desktop", 42) == "app-kite-kite\\x2dfiles-42.scope"
    assert appscope.unit_name("org.kiteos.Files", 7) == "app-kite-org.kiteos.Files-7.scope"
    assert appscope.escape(".a b/c") == "\\x2ea\\x20b-c"
    assert appscope.unit_name("apphost", 5) == "app-kite-apphost-5.scope"


def test_unit_name_matches_kite_run_app_for_the_same_id():
    """The shell and kite-run-app name a launcher's scope the same way."""
    if subprocess.run(["sh", "-c", "command -v systemd-escape"], capture_output=True).returncode:
        pytest.skip("no systemd-escape")
    for ident in ("kite-files", "org.kiteos.Files", "Visual Studio Code"):
        made = subprocess.run(["systemd-escape", "--", ident], capture_output=True, text=True).stdout.strip()
        assert appscope.escape(ident) == made


# --------------------------------------------------------- out-of-memory --
def fake_proc(tmp_path, pid, score):
    d = tmp_path / "proc" / str(pid)
    d.mkdir(parents=True)
    (d / "oom_score_adj").write_text("%d\n" % score)
    return str(tmp_path / "proc")


def test_oom_score_is_raised_never_lowered(tmp_path):
    proc = fake_proc(tmp_path, 10, 0)
    assert appscope.raise_oom(10, proc=proc)
    assert (tmp_path / "proc" / "10" / "oom_score_adj").read_text().strip() == "200"
    fake_proc(tmp_path, 11, 300)                     # a browser tab's own, higher score stays
    assert appscope.raise_oom(11, proc=proc)
    assert (tmp_path / "proc" / "11" / "oom_score_adj").read_text().strip() == "300"
    assert not appscope.raise_oom(12, proc=proc)     # gone already


# ------------------------------------------------------------- the move --
class FakeBus:
    """Records StartTransientUnit calls; answers at once (or fails)."""

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def call(self, name, path, iface, method, params, reply, flags, timeout, cancellable, callback, *data):
        self.calls.append({"name": name, "path": path, "iface": iface, "method": method,
                           "params": params.unpack(), "timeout": timeout})
        callback(self, "result", *data)

    def call_finish(self, result):
        if self.fail:
            raise GLib.Error("no such process")
        return GLib.Variant("(o)", ("/org/freedesktop/systemd1/job/1",))


@pytest.fixture
def scoped(tmp_path, monkeypatch):
    """A fake /proc with process 4242 and a systemd marker folder."""
    proc = fake_proc(tmp_path, 4242, 0)
    (tmp_path / "systemd").mkdir()
    monkeypatch.setattr(appscope, "PROC", proc)
    monkeypatch.setattr(appscope, "SYSTEMD_RUN", str(tmp_path / "systemd"))
    return tmp_path


def test_move_asks_the_user_manager_once_for_a_scope_in_app_slice(scoped):
    bus, outcome = FakeBus(), []
    assert appscope.move(4242, "kite-files.desktop", bus=bus, done=outcome.append)
    assert len(bus.calls) == 1
    call = bus.calls[0]
    assert (call["name"], call["path"], call["iface"], call["method"]) == (
        "org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
        "StartTransientUnit")
    unit, mode, props, aux = call["params"]
    assert unit == "app-kite-kite\\x2dfiles-4242.scope" and mode == "fail" and aux == []
    assert dict(props) == {"PIDs": [4242], "Slice": "app.slice", "CollectMode": "inactive-or-failed",
                           "OOMPolicy": "continue",
                           "Description": "kite-files"}
    assert outcome == [unit]
    assert (scoped / "proc" / "4242" / "oom_score_adj").read_text().strip() == "200"


def test_move_failure_leaves_the_app_where_it_is(scoped):
    outcome = []
    assert appscope.move("4242", "x", bus=FakeBus(fail=True), done=outcome.append)
    assert outcome == [None]


def test_move_without_systemd_or_a_pid_does_nothing(scoped, monkeypatch):
    bus = FakeBus()
    assert not appscope.move(None, "x", bus=bus) and not appscope.move(0, "x", bus=bus)
    assert not appscope.move(1, "x", bus=bus) and not appscope.move("nope", "x", bus=bus)
    monkeypatch.setattr(appscope, "SYSTEMD_RUN", str(scoped / "none"))
    assert not appscope.move(4242, "x", bus=bus)
    assert bus.calls == []
    # the score is still raised (as kite-run-app --pid does without a manager)
    assert (scoped / "proc" / "4242" / "oom_score_adj").read_text().strip() == "200"


def test_move_survives_a_bus_that_raises(scoped):
    class Broken:
        def call(self, *_a):
            raise RuntimeError("bus gone")
    assert not appscope.move(4242, "x", bus=Broken())


# ---------------------------------------------------- the launch context --
class FakeContext:
    def __init__(self):
        self.handlers = []

    def connect(self, signal, handler):
        assert signal == "launched"
        self.handlers.append(handler)

    def emit_launched(self, info, platform):
        for handler in self.handlers:
            handler(self, info, platform)


def test_hook_moves_each_launched_pid(monkeypatch):
    moved = []
    monkeypatch.setattr(appscope, "move", lambda pid, app, **_kw: moved.append((pid, app)))
    ctx = FakeContext()
    assert appscope.hook(ctx) is ctx
    data = GLib.Variant("a{sv}", {"pid": GLib.Variant("i", 31337),
                                  "startup-notification-id": GLib.Variant("s", "x")})
    info = Info("brave-browser.desktop")
    ctx.emit_launched(info, data)
    assert moved == [(31337, info)]
    # a D-Bus activated app has no pid: nothing to move
    ctx.emit_launched(info, GLib.Variant("a{sv}", {}))
    ctx.emit_launched(info, None)
    assert len(moved) == 1
    # a given id wins over the launched app's
    moved.clear()
    ctx2 = appscope.hook(FakeContext(), "kite-files")
    ctx2.emit_launched(info, data)
    assert moved == [(31337, "kite-files")]
    assert appscope.hook(None) is None


def test_platform_pid_reads_variants_and_dicts():
    assert appscope.platform_pid(GLib.Variant("a{sv}", {"pid": GLib.Variant("i", 9)})) == 9
    assert appscope.platform_pid({"pid": 8}) == 8
    assert appscope.platform_pid({"pid": 0}) is None and appscope.platform_pid(None) is None


def test_spawned_takes_spawn_async_results(monkeypatch):
    moved = []
    monkeypatch.setattr(appscope, "move", lambda pid, app, **_kw: moved.append((pid, app)) or True)
    appscope.spawned((77, None, None, None), "kite-files")
    appscope.spawned(78, "gio")
    assert moved == [(77, "kite-files"), (78, "gio")]


def test_glib_spawn_reports_the_app_not_its_middle_process():
    """GLib.spawn_async without DO_NOT_REAP_CHILD forks twice: the pid it
    gives (and "launched" gives) is the program's own, so the move is right."""
    pid = GLib.spawn_async(["sleep", "5"], flags=GLib.SpawnFlags.SEARCH_PATH)[0]
    try:
        for _ in range(100):                         # until it has exec'd
            with open("/proc/%d/cmdline" % pid, "rb") as f:
                argv0 = f.read().split(b"\0")[0]
            if argv0 == b"sleep":
                break
            time.sleep(0.02)
        assert argv0 == b"sleep"
        with open("/proc/%d/stat" % pid) as f:
            assert int(f.read().rsplit(")", 1)[1].split()[1]) != os.getpid()   # not our child
    finally:
        try:
            os.kill(pid, 9)
        except OSError:
            pass


# ----------------------------------------------------- the launch points --
def test_shell_launch_points_use_appscope():
    start = function_source(os.path.join(KSH, "start.py"), "launch")
    assert "appscope.hook(" in start and "launch_uris_as_manager" in start
    taskbar = function_source(os.path.join(KSH, "taskbar.py"), "launch")
    assert "appscope.hook(" in taskbar and taskbar.index("appscope.hook(") < taskbar.index("self.info.launch(")
    hang = function_source(os.path.join(KSH, "hang.py"), "launch")
    assert "appscope.launch_context(" in hang and "get_app_launch_context" not in hang
    notify = source(os.path.join(KSH, "notify.py"))
    assert "from . import appscope" in notify
    assert "launch_default_for_uri(uri, None)" not in notify
    assert "get_uri(), None)" not in notify
    assert "info.launch([], appscope.launch_context(info))" in notify
    open_file = function_source(os.path.join(KSH, "notify.py"), "open_file")
    assert "appscope.spawned(GLib.spawn_async(" in open_file
    assert open_file.count("appscope.launch_context()") == 1
    # every Gio launch in these files goes through a hooked context
    for name in ("start.py", "taskbar.py", "notify.py", "hang.py"):
        text = source(os.path.join(KSH, name))
        assert not re.search(r"\.launch\(\[\], (Gdk|display|self\.window)", text), name


def test_hang_reopen_launches_in_a_scope(monkeypatch):
    """kiteshell.hang reopens an app through a hooked context."""
    from kiteshell import hang
    seen = {}

    class FakeInfo:
        def launch(self, files, context):
            seen["context"] = context

    fake_gio = types.SimpleNamespace(DesktopAppInfo=types.SimpleNamespace(new=lambda _d: FakeInfo()))
    fake_gdk = types.SimpleNamespace(Display=types.SimpleNamespace(get_default=lambda: None))
    import gi.repository
    monkeypatch.setattr(gi.repository, "Gio", fake_gio, raising=False)
    monkeypatch.setattr(gi.repository, "Gdk", fake_gdk, raising=False)
    marker = object()
    monkeypatch.setattr(appscope, "launch_context",
                        lambda app=None, display=None: (seen.setdefault("app", app), marker)[1])
    part, launch = None, None
    for value in vars(hang).values():
        if isinstance(value, type) and "launch" in vars(value) and "watch_exit" in vars(value):
            launch = vars(value)["launch"]
            part = value.__new__(value)
    assert launch is not None
    launch(part, "brave-browser.desktop")
    assert seen["context"] is marker and isinstance(seen["app"], FakeInfo)


# ---------------------------------------------------------- kite-run-app --
RUN_APP = os.path.join(SHELL, "kite-run-app")


def test_kite_run_app_runs_the_command_when_no_manager(tmp_path):
    env = dict(os.environ, DBUS_SESSION_BUS_ADDRESS="", XDG_RUNTIME_DIR=str(tmp_path))
    r = subprocess.run([RUN_APP, "--id", "kite-files.desktop", "--", "sh", "-c", "echo ran $0", "x"],
                       capture_output=True, text=True, env=env, timeout=10)
    assert r.returncode == 0 and r.stdout.strip() == "ran x"
    assert subprocess.run([RUN_APP], capture_output=True, timeout=10).returncode == 2
    assert subprocess.run([RUN_APP, "--pid", "abc"], capture_output=True, timeout=10).returncode == 2


# --------------------------------------------------------- kite-autostart --
@pytest.fixture
def autostart(tmp_path, monkeypatch):
    lib = tmp_path / "lib"
    lib.mkdir()
    run_app = lib / "kite-run-app"
    run_app.write_text("#!/bin/sh\nexit 0\n")
    run_app.chmod(0o755)
    monkeypatch.setenv("KITE_SHELL_LIB", str(lib))
    return load_script("kite_autostart_scope_test", os.path.join(SHELL, "kite-autostart"))


def test_autostart_entries_run_in_scopes_but_not_the_desktop(autostart, monkeypatch):
    ra = autostart.RUN_APP
    assert autostart.in_scope("print-applet.desktop", ["system-config-printer-applet"]) == \
        [ra, "--id", "print-applet", "--", "system-config-printer-applet"]
    # the session's own helpers stay in the session
    assert autostart.in_scope("gnome-keyring-ssh.desktop", ["gnome-keyring-daemon"]) == ["gnome-keyring-daemon"]
    assert autostart.in_scope("polkit-gnome-authentication-agent-1.desktop", ["a"]) == ["a"]
    spawned = []
    monkeypatch.setattr(autostart, "spawn", lambda argv: spawned.append(argv) or True)
    monkeypatch.setattr(autostart, "entries", lambda: [("x.desktop", ["xapp", "--tray"])])
    monkeypatch.setattr(autostart.shutil, "which", lambda _n: None)
    assert autostart.main([]) == 0
    assert [ra, "--id", "x", "--", "xapp", "--tray"] in spawned
    # the desktop's parts (PARTS) are never wrapped
    assert all(argv[0] != ra for argv in spawned if "xapp" not in argv)
    for choices in autostart.PARTS:
        for _need, argv in choices:
            assert ra not in argv


def test_autostart_without_kite_run_app_starts_entries_plainly(autostart, monkeypatch):
    monkeypatch.setattr(autostart, "RUN_APP", "/nonexistent/kite-run-app")
    assert autostart.in_scope("x.desktop", ["xapp"]) == ["xapp"]


# ------------------------------------------------------------ wayfire.ini --
def ini_commands():
    out = {}
    section = None
    for line in source(WAYFIRE_INI).splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]")
        elif section == "command" and line.startswith("command_") and "=" in line:
            key, value = line.split("=", 1)
            out[key.strip()] = value.strip()
    return out


def test_wayfire_app_keys_open_apps_in_scopes():
    cmds = ini_commands()
    for key, desktop_id, program in (("command_files", "kite-files", "kite-files"),
                                     ("command_settings", "kite-settings", "kite-settings")):
        assert cmds[key] == "/usr/lib/kite/shell/kite-run-app --id %s -- %s" % (desktop_id, program)
        assert os.path.exists(os.path.join(PKG, "usr", "share", "applications", desktop_id + ".desktop"))
    # the desktop's own parts are not wrapped, nor the two rescue keys
    # (Terminal, Task Manager: protected, as the safety screen starts them)
    for key in ("command_lock", "command_safety", "command_start", "command_quick", "command_volume_up",
                "command_terminal", "command_tasks"):
        assert "kite-run-app" not in cmds[key], key
    assert cmds["command_terminal"] == "kite-terminal" and cmds["command_tasks"] == "kite-tasks"


# ------------------------------------------------------------ kite-apphost --
def test_apphost_moves_itself_once_into_its_own_scope(monkeypatch):
    host = load_script("kite_apphost_scope_test", os.path.join(APPS, "kite-apphost"))
    moved = []
    monkeypatch.setattr(appscope, "move", lambda pid, app, **_kw: moved.append((pid, app)) or True)
    assert host.in_scope() is True
    assert moved == [(os.getpid(), "apphost")]
    assert appscope.unit_name("apphost", 1).startswith("app-kite-apphost-")
    main = function_source(os.path.join(APPS, "kite-apphost"), "main")
    # once, as the host starts (after the root check, before GTK)
    assert main.count("in_scope()") == 1
    assert main.index("geteuid() == 0") < main.index("in_scope()") < main.index("Gtk.init_check")


def test_apphost_runs_when_the_move_fails(monkeypatch):
    host = load_script("kite_apphost_scope_test2", os.path.join(APPS, "kite-apphost"))

    def broken(*_a, **_k):
        raise RuntimeError("no bus")
    monkeypatch.setattr(appscope, "move", broken)
    assert host.in_scope() is False


# ---------------------------------------------------------- process names --
PROGRAMS = {"kite-shell": "kite-shell", "kite-lock": "kite-lock", "kite-greeter": "kite-greeter",
            "kite-safety": "kite-safety"}


def test_set_name_sets_comm_and_cuts_it_to_15_bytes():
    code = ("import sys; sys.path.insert(0, %r)\n"
            "from kiteshell import procname\n"
            "assert procname.set_name('kite-test-a-very-long-name')\n"
            "print(procname.name())" % SHELL)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "kite-test-a-ver"


def test_set_name_falls_back_to_prctl(monkeypatch):
    code = ("import builtins, sys; sys.path.insert(0, %r)\n"
            "real = builtins.open\n"
            "def no_comm(path, *a, **k):\n"
            "    if path == '/proc/self/comm' and a and 'w' in a[0]:\n"
            "        raise PermissionError(path)\n"
            "    return real(path, *a, **k)\n"
            "builtins.open = no_comm\n"
            "from kiteshell import procname\n"
            "assert procname.set_name('kite-prctl')\n"
            "builtins.open = real\n"
            "print(procname.name())" % SHELL)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "kite-prctl"


def named_in(path):
    """The names a program gives itself with procname.set_name (string constants)."""
    found = set()
    for node in ast.walk(ast.parse(source(path))):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "set_name" \
                and getattr(node.func.value, "id", None) == "procname":
            arg = node.args[0]
            for sub in (arg.body, arg.orelse) if isinstance(arg, ast.IfExp) else (arg,):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    found.add(sub.value)
    return found


def test_the_desktops_python_programs_name_themselves():
    for program, name in PROGRAMS.items():
        assert name in named_in(os.path.join(SHELL, program)), program
        assert len(name.encode()) <= 15
    assert named_in(os.path.join(SHELL, "kite-lock")) == {"kite-lock", "kite-lock-prep"}
    # in main(), not at import: loading a script (as the tests do) renames nothing
    for program in PROGRAMS:
        assert "set_name" in function_source(os.path.join(SHELL, program), "main"), program


def test_lock_screen_names_itself_before_any_mode_runs():
    main = function_source(os.path.join(SHELL, "kite-lock"), "main")
    assert main.index("set_name") < main.index("watch(fd)") < main.index("call()")


def avoid_pattern():
    text = source(EARLYOOM)
    m = re.search(r"--avoid (\^\S+)", text)
    return re.compile(m.group(1))


def test_earlyoom_avoids_the_desktop_by_its_new_names_only():
    avoid = avoid_pattern()
    for name in list(PROGRAMS.values()) + ["wayfire", "kite-session", "pipewire"]:
        assert avoid.fullmatch(name), name
    for name in ("python3", "kite-lock-prep", "kite-apphost", "brave", "sh"):
        assert not avoid.fullmatch(name), name


def test_the_named_shell_runs_as_kite_shell_in_a_subprocess(tmp_path):
    """kite-shell names itself before importing the shell (a fake kiteshell.app
    that prints the name stands in for the real one)."""
    lib = tmp_path / "lib"
    pkg = lib / "kiteshell"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    with open(os.path.join(KSH, "procname.py")) as f:
        (pkg / "procname.py").write_text(f.read())
    (pkg / "app.py").write_text("def main(argv):\n    print(open('/proc/self/comm').read().strip())\n    return 0\n")
    script = lib / "kite-shell"
    script.write_text(source(os.path.join(SHELL, "kite-shell")).replace('LIB = "/usr/lib/kite/shell"',
                                                                          'LIB = %r' % str(lib)))
    env = dict(os.environ, XDG_CACHE_HOME=str(tmp_path / "cache"))
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=env, timeout=20)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "kite-shell"


# ------------------------------------------------- finding them by name --
def test_desktop_restart_finds_the_shell_by_either_name(tmp_path, monkeypatch):
    from test_recovery import GUARD_ARGV, ME, SHELL_ARGV, mkproc
    proc = str(tmp_path / "proc")
    os.makedirs(proc)
    monkeypatch.setenv("KITE_PROC", proc)
    kdr = load_script("kite_desktop_restart_names", os.path.join(BIN, "kite-desktop-restart"))
    mkproc(proc, 40, "sh", 1, 1000, GUARD_ARGV)
    mkproc(proc, 41, "kite-shell", 40, 1000, SHELL_ARGV)          # named itself
    guard, shell = kdr.find(mine=ME)
    assert guard["pid"] == 40 and shell["pid"] == 41
    # an older shell still called python3 is found by its script
    mkproc(proc, 50, "sh", 1, 1000, GUARD_ARGV, session="4")
    mkproc(proc, 51, "python3", 50, 1000, SHELL_ARGV, session="4")
    guard, shell = kdr.find(mine=dict(ME, session="4"))
    assert guard["pid"] == 50 and shell["pid"] == 51


def test_task_manager_counts_named_desktop_parts_as_desktop():
    from test_existing_tasks import load as load_tasks
    kt = load_tasks()

    def p(comm, argv, exe="/usr/bin/python3.13"):
        return types.SimpleNamespace(comm=comm, argv=argv, exe=exe, uid=1000, pid=10)

    for name in PROGRAMS.values():
        script = "/usr/lib/kite/shell/" + name
        assert kt.is_desktop(p(name, ["/usr/bin/python3", script])), name     # named
        assert kt.is_desktop(p("python3", ["/usr/bin/python3", script])), name  # not yet
    assert kt.restart_command(p("kite-shell", ["/usr/bin/python3", "/usr/lib/kite/shell/kite-shell"]), 1000) == \
        ["kite-desktop-restart"]
    assert not kt.is_desktop(p("kite-apphost", ["/usr/bin/python3", "/usr/lib/kite/apps/kite-apphost"]))
    assert not kt.is_desktop(p("brave", ["/opt/brave.com/brave/brave"], exe="/opt/brave.com/brave/brave"))


# ------------------------------------------ the real thing, on request --
@pytest.mark.skipif(os.environ.get("KITE_TEST_LIVE_SCOPE") != "1" or os.geteuid() == 0,
                    reason="moves a sleep of its own into a scope of the user's service manager:"
                           " KITE_TEST_LIVE_SCOPE=1")
def test_live_move_into_a_scope():
    child = subprocess.Popen(["sleep", "30"])
    try:
        loop = GLib.MainLoop()
        got = {}

        def done(unit):
            got["unit"] = unit
            loop.quit()
        monkey_proc, appscope.PROC = appscope.PROC, "/proc"
        try:
            assert appscope.move(child.pid, "kite-test-live", done=done)
        finally:
            appscope.PROC = monkey_proc
        GLib.timeout_add(5000, loop.quit)
        loop.run()
        assert got.get("unit") == "app-kite-kite\\x2dtest\\x2dlive-%d.scope" % child.pid
        time.sleep(0.1)
        with open("/proc/%d/cgroup" % child.pid) as f:
            assert "/app.slice/" + got["unit"] in f.read()
        with open("/proc/%d/oom_score_adj" % child.pid) as f:
            assert f.read().strip() == "200"
    finally:
        child.kill()
        child.wait()
