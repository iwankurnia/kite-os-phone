"""Task Manager (kite-tasks in kite-shell): the GTK-free part on a fake /proc,
the compositor's window list instead of X11, the new desktop's launchers and
start-up rules. No display needed."""
import importlib.machinery
import importlib.util
import json
import os
import socket
import struct
import subprocess
import sys
import types
import threading

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KT = os.path.join(REPO, "packages", "kite-shell", "usr", "bin", "kite-tasks")
SHELL_LIB = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")


def mk(proc, pid, comm, ppid, uid, exe, argv, ticks=0, anon=1000):
    d = os.path.join(proc, str(pid))
    os.makedirs(d)
    with open(d + "/stat", "w") as f:
        f.write("%d (%s) S %d 0 0 0 0 0 0 0 0 0 %d 0 0 0 20 0 1 0 %d 0 0" % (pid, comm, ppid, ticks, 100 + pid))
    with open(d + "/status", "w") as f:
        f.write("Name:\t%s\nUid:\t%d\t%d\t%d\t%d\nRssAnon:\t%d kB\n" % (comm, uid, uid, uid, uid, anon))
    with open(d + "/cmdline", "w") as f:
        f.write("\0".join(argv) + "\0")
    if exe:                     # "": another account's process, whose program cannot be read
        os.symlink(exe, d + "/exe")


def desktop(folder, name, body):
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name + ".desktop"), "w") as f:
        f.write("[Desktop Entry]\nType=Application\n" + body + "\n")


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A KiteOS Wayland session on a fake /proc: the compositor, the shell
    that launched the apps, the session scripts, and the apps."""
    proc = str(tmp_path / "proc")
    apps = str(tmp_path / "apps")
    mk(proc, 1, "systemd", 0, 0, "/usr/lib/systemd/systemd", ["/sbin/init"])
    mk(proc, 40, "systemd", 1, 1000, "/usr/lib/systemd/systemd", ["/usr/lib/systemd/systemd", "--user"])
    mk(proc, 50, "dbus-run-sessio", 1, 1000, "/usr/bin/dbus-run-session", ["dbus-run-session", "--", "kite-session"])
    mk(proc, 60, "wayfire", 50, 1000, "/usr/bin/wayfire", ["wayfire", "-c", "/home/k/.config/kite/wayfire.ini"])
    mk(proc, 61, "Xwayland", 60, 1000, "/usr/bin/Xwayland", ["Xwayland", ":0"])
    mk(proc, 100, "kite-shell", 40, 1000, "/usr/bin/python3.13",
       ["/usr/bin/python3", "/usr/lib/kite/shell/kite-shell"], anon=40000)
    mk(proc, 110, "swayidle", 40, 1000, "/usr/bin/swayidle", ["swayidle", "-w"])
    # apps started from the taskbar or Start: children of the shell
    mk(proc, 200, "code", 100, 1000, "/usr/share/code/code", ["/usr/share/code/code"], anon=200000)
    mk(proc, 201, "code", 200, 1000, "/usr/share/code/code", ["/usr/share/code/code", "--type=renderer"], anon=300000)
    mk(proc, 300, "brave-browser-s", 100, 1000, "/usr/bin/bash", ["/bin/bash", "/usr/bin/brave-browser-stable.distrib"])
    mk(proc, 301, "brave", 300, 1000, "/opt/brave.com/brave/brave", ["/opt/brave.com/brave/brave"])
    mk(proc, 400, "mousepad", 100, 1000, "/usr/bin/mousepad", ["mousepad"])
    mk(proc, 450, "Thunar", 40, 1000, "/usr/bin/thunar", ["thunar", "--daemon"])
    mk(proc, 460, "kite-text", 100, 1000, "/usr/bin/python3.13", ["/usr/bin/python3", "/usr/bin/kite-text"])
    mk(proc, 470, "xfce4-terminal", 61, 1000, "/usr/bin/xfce4-terminal", ["xfce4-terminal"])
    mk(proc, 500, "NetworkManager", 1, 0, "/usr/sbin/NetworkManager", ["/usr/sbin/NetworkManager"])
    with open(proc + "/meminfo", "w") as f:
        f.write("MemTotal: 4000 kB\nMemAvailable: 1000 kB\nZswap: 10 kB\nZswapped: 40 kB\n")
    with open(proc + "/200/io", "w") as f:
        f.write("rchar: 9\nwchar: 9\nread_bytes: 4096\nwrite_bytes: 8192\n")
    with open(proc + "/stat", "w") as f:
        f.write("cpu  100 0 100 700 100 0 0 0 0 0\n")
    desktop(apps, "code", "Name=Visual Studio Code\nExec=/usr/share/code/code %F\nIcon=vscode")
    desktop(apps, "brave-browser", "Name=Brave Web Browser\nExec=/usr/bin/brave-browser-stable %U\nIcon=brave-browser")
    desktop(apps, "thunar-bulk-rename", "Name=Bulk Rename\nExec=thunar --bulk-rename %F")
    desktop(apps, "thunar", "Name=Thunar File Manager\nExec=thunar %F")
    desktop(apps, "org.xfce.mousepad-settings", "Name=Mousepad Settings\nExec=mousepad --preferences")
    desktop(apps, "org.xfce.mousepad", "Name=Mousepad\nExec=mousepad %U\nIcon=org.xfce.mousepad")
    desktop(apps, "kite-text", "Name=Text Editor\nExec=kite-text %F\nIcon=kite-text\nStartupWMClass=kite-text")
    desktop(apps, "xfce4-terminal", "Name=Xfce Terminal\nExec=xfce4-terminal\nIcon=org.xfce.terminal")
    monkeypatch.setenv("KITE_PROC", proc)
    monkeypatch.setenv("KITE_SYS", str(tmp_path / "sys"))
    monkeypatch.setenv("KITE_APP_DIRS", apps)
    monkeypatch.setenv("KITE_SHELL_LIB", SHELL_LIB)
    monkeypatch.setenv("KITE_AUTOSTART_SYSTEM", str(tmp_path / "xdg"))
    monkeypatch.setenv("KITE_AUTOSTART_KITE", str(tmp_path / "kite-xdg"))
    monkeypatch.setenv("KITE_AUTOSTART_USER", str(tmp_path / "user"))
    monkeypatch.setenv("KITE_AUTOSTART_SKIP", str(tmp_path / "skip"))
    monkeypatch.setenv("WAYFIRE_SOCKET", str(tmp_path / "no-compositor.socket"))
    return tmp_path


def load():
    loader = importlib.machinery.SourceFileLoader("kite_tasks_under_test", KT)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    kt = importlib.util.module_from_spec(spec)
    loader.exec_module(kt)
    return kt


def groups(kt, windows=None, admin=False, window_apps=None):
    procs = kt.list_procs()
    return {g["name"]: g for g in kt.group_processes(procs, 1000, kt.AppIndex(), windows, admin, window_apps)}


# ---------------------------------------------------------------- grouping --
def test_app_with_its_children_is_one_row(world):
    kt = load()
    g = groups(kt, {201})["Visual Studio Code"]
    assert g["kind"] == "app" and g["pids"] == [200, 201]
    assert sum(kt.list_procs()[p].mem for p in g["pids"]) == 500000 * 1024


def test_the_new_desktop_launches_apps(world):
    """Apps started by kite-shell stop the walk at the shell: each is its own
    group, the shell is not part of it."""
    kt = load()
    gs = groups(kt, {301, 400})
    assert gs["Brave Web Browser"]["pids"] == [300, 301]
    assert gs["Mousepad"]["pids"] == [400]
    assert gs["kite-shell"]["pids"] == [100]


def test_desktop_processes_cannot_be_ended(world):
    kt = load()
    gs = groups(kt, set())
    for name in ("kite-shell", "wayfire", "Xwayland", "swayidle", "dbus-run-session"):
        assert not gs[name]["endable"], name
    assert gs["NetworkManager"]["kind"] == "system" and not gs["NetworkManager"]["endable"]
    admin = groups(kt, set(), admin=True)
    assert admin["NetworkManager"]["endable"] and not admin["systemd"]["endable"]
    assert not admin["kite-shell"]["endable"]


def test_zombies_are_not_listed(world):
    proc = os.environ["KITE_PROC"]
    mk(proc, 900, "endme", 100, 1000, "/usr/bin/sleep", ["sleep"])
    stat = os.path.join(proc, "900", "stat")
    with open(stat) as f:
        text = f.read().replace(") S ", ") Z ")
    with open(stat, "w") as f:
        f.write(text)
    assert 900 not in load().list_procs() and 200 in load().list_procs()


def test_no_window_means_background(world):
    kt = load()
    assert groups(kt, set())["Visual Studio Code"]["kind"] == "background"


def test_window_app_id_names_the_group(world):
    """mousepad's window says "mousepad": Mousepad, not Mousepad Settings
    (both run the same program); XWayland windows give their X11 class."""
    kt = load()
    by_program = groups(kt, {400})
    assert "Mousepad" in by_program and "Mousepad Settings" not in by_program
    gs = groups(kt, {400, 470}, window_apps={400: "mousepad", 470: "Xfce4-terminal"})
    assert gs["Mousepad"]["kind"] == "app" and "Mousepad Settings" not in gs
    assert gs["Xfce Terminal"]["kind"] == "app" and gs["Xfce Terminal"]["pids"] == [470]


def test_thunar_is_thunar(world):
    kt = load()
    gs = groups(kt, {450})
    assert "Thunar File Manager" in gs and "Bulk Rename" not in gs


def test_python_app_by_its_script(world):
    kt = load()
    assert groups(kt, {460}, window_apps={460: "kite-text"})["Text Editor"]["icon"] == "kite-text"


def test_the_app_host_is_named_for_what_it_holds(world):
    """kite-apphost (started by D-Bus, under the session bus) serves Files,
    Text Editor ... in one process: one row that says so, whatever window
    the compositor names first."""
    mk(os.environ["KITE_PROC"], 480, "kite-apphost", 50, 1000, "/usr/bin/python3.13",
       ["/usr/bin/python3", "/usr/lib/kite/apps/kite-apphost"])
    kt = load()
    g = [g for g in kt.group_processes(kt.list_procs(), 1000, kt.AppIndex(), {480}, False, {480: "kite-files"})
         if 480 in g["pids"]][0]
    assert g["name"].startswith("KiteOS apps") and g["kind"] == "app" and g["endable"]


# ------------------------------------------------------------- window list --
def test_app_windows_from_views():
    kt = load()
    views = [{"id": 3, "pid": 9, "app-id": "kite-wallpaper", "role": "desktop-environment"},
             {"id": 5, "pid": 200, "app-id": "code", "role": "toplevel"},
             {"id": 6, "pid": 200, "app-id": "code", "role": "toplevel"},
             {"id": 7, "pid": -1, "app-id": "Xfce4-terminal", "role": "toplevel"},
             {"id": 8, "pid": "x", "role": "toplevel"},
             {"id": 9, "pid": 470, "app-id": None, "role": "toplevel"},
             {"id": 10, "pid": 0, "role": "unmanaged"}, "junk"]
    assert kt.app_windows(views) == {200: "code", 470: ""}
    assert kt.app_windows(None) == {}


class FakeWayfire:
    """Answers window-rules/list-views on a Unix socket, as Wayfire's IPC does."""

    def __init__(self, path, views):
        self.views = views
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(path)
        self.server.listen(4)
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn:
                size = struct.unpack("<I", conn.recv(4))[0]
                request = json.loads(conn.recv(size).decode())
                answer = self.views if request["method"] == "window-rules/list-views" else {"error": "no"}
                data = json.dumps(answer).encode()
                conn.sendall(struct.pack("<I", len(data)) + data)

    def close(self):
        self.server.close()


def test_window_list_asks_the_compositor(world, monkeypatch):
    path = str(world / "wf.sock")
    server = FakeWayfire(path, [{"pid": 201, "app-id": "code", "role": "toplevel"},
                                {"pid": 100, "app-id": "kite-panel", "role": "desktop-environment"}])
    monkeypatch.setenv("WAYFIRE_SOCKET", path)
    try:
        kt = load()
        assert kt.window_list() == {201: "code"}
        assert kt.window_pids() == {201}
    finally:
        server.close()


def test_no_compositor_no_window_list(world):
    kt = load()
    assert kt.window_list() is None and kt.window_pids() is None


def test_no_x11_left():
    with open(KT, encoding="utf-8") as f:
        text = f.read()
    for word in ("libX11", "_NET_CLIENT_LIST", "_NET_WM_PID", "XOpenDisplay", "GdkX11", "Wnck", "xprop", "wmctrl"):
        assert word not in text, word


# --------------------------------------------------------------- figures --
def test_figures(world):
    kt = load()
    m = kt.meminfo()
    assert m["MemTotal"] == 4096000 and m["Zswapped"] == 40960 and kt.cpu_ticks() == (200, 1000)
    assert kt.io_bytes(200) == 12288 and kt.io_bytes(201) is None
    assert [kt.fmt_net(v) for v in (0, 0.4, 942, 1536)] == ["0 KB/s", "0 KB/s", "942 B/s", "1.5 KB/s"]
    assert kt.uncounted(5000.0, {1: 1200.0, 2: 800.0}) == 3000.0 and kt.uncounted(100.0, {1: 400.0}) == 0.0
    s = ("0  0  10.0.0.2:5000  1.2.3.4:443 users:((\"brave\",pid=301,fd=68))\n"
         "\t cubic bytes_sent:500 bytes_acked:400 bytes_received:7000 segs_out:9\n"
         "0 0 127.0.0.1:5000 127.0.0.1:6000 users:((\"x\",pid=9,fd=1))\n\t bytes_sent:500\n")
    assert kt.parse_ss(s) == {("10.0.0.2:5000", "1.2.3.4:443"): (301, 500, 7000)}


def test_heat_follows_the_theme():
    kt = load()
    assert kt.heat_colour(0.0) is None
    light = kt.heat_colour(0.5, (1.0, 1.0, 1.0))
    dark = kt.heat_colour(0.5, (0.1, 0.1, 0.1))
    assert light != dark and light.startswith("#") and len(light) == 7
    assert kt.heat_colour(2.0, (1, 1, 1)) == kt.heat_colour(1.0, (1, 1, 1))


# ---------------------------------------------------------------- start-up --
def test_startup_entries_for_the_kiteos_session(world):
    xdg, kite, skip = world / "xdg", world / "kite-xdg", world / "skip"
    desktop(str(xdg), "blueman", "Name=Blueman Applet\nExec=blueman-applet")
    desktop(str(xdg), "xfce-only", "Name=Xfce thing\nExec=x\nOnlyShowIn=XFCE;")
    desktop(str(xdg), "kite-only", "Name=Kite thing\nExec=x\nOnlyShowIn=KiteOS;")
    desktop(str(xdg), "not-kite", "Name=Not here\nExec=x\nNotShowIn=KiteOS;")
    desktop(str(xdg), "gone", "Name=Gone\nExec=x\nTryExec=/nonexistent/program")
    desktop(str(xdg), "polkit-mate-authentication-agent-1", "Name=Password prompts\nExec=x")
    desktop(str(xdg), "picom", "Name=picom\nExec=picom")
    desktop(str(kite), "picom", "Name=picom\nExec=picom\nHidden=true")       # switched off by KiteOS
    desktop(str(xdg), "xfsettingsd", "Name=Xfce Settings Daemon\nExec=xfsettingsd")
    skip.write_text("# helpers of the X11 session\nxfsettingsd.desktop\n")
    kt = load()
    e = {x["file"]: x for x in kt.startup_entries()}
    assert set(e) == {"blueman.desktop", "kite-only.desktop", "polkit-mate-authentication-agent-1.desktop"}, e
    assert e["polkit-mate-authentication-agent-1.desktop"]["essential"] and not e["blueman.desktop"]["essential"]


def test_switching_a_startup_app(world):
    xdg, user = world / "xdg", world / "user"
    desktop(str(xdg), "blueman", "Name=Blueman Applet\nExec=blueman-applet\nX-GNOME-Autostart-enabled=true")
    kt = load()
    kt.set_startup("blueman.desktop", False)
    text = (user / "blueman.desktop").read_text()
    assert "Hidden=true" in text.splitlines() and "Name=Blueman Applet" in text
    assert "X-GNOME-Autostart-enabled" not in text
    assert not {x["file"]: x for x in kt.startup_entries()}["blueman.desktop"]["enabled"]
    kt.set_startup("blueman.desktop", True)
    lines = (user / "blueman.desktop").read_text().splitlines()
    assert lines.count("Hidden=false") == 1 and not any(ln.startswith("Hidden=true") for ln in lines)
    assert {x["file"]: x for x in kt.startup_entries()}["blueman.desktop"]["enabled"]


def test_session_folders_without_overrides(world, monkeypatch):
    monkeypatch.delenv("KITE_AUTOSTART_SYSTEM")
    monkeypatch.delenv("KITE_AUTOSTART_KITE")
    monkeypatch.setenv("XDG_CONFIG_DIRS", "/a:/b")
    assert load().autostart_dirs() == ["/a/autostart", "/b/autostart"]
    monkeypatch.delenv("XDG_CONFIG_DIRS")
    assert load().autostart_dirs()[-1] == "/etc/xdg/autostart"


# ----------------------------------------------------- run as administrator --
def test_session_arguments(world, monkeypatch):
    kt = load()
    assert kt.parse_session_args([]) == {}
    assert kt.parse_session_args(["--wayland", "/run/user/1000/wayland-1", "--wayfire", "/tmp/w.sock"]) == \
        {"wayland": "/run/user/1000/wayland-1", "wayfire": "/tmp/w.sock"}
    assert kt.parse_session_args(["--wayland"]) is None
    assert kt.parse_session_args(["--other"]) is None
    env = {"WAYLAND_DISPLAY": "wayland-1", "XDG_RUNTIME_DIR": "/run/user/1000", "WAYFIRE_SOCKET": "/tmp/w.sock"}
    assert kt.session_args(env) == ["--wayland", "/run/user/1000/wayland-1", "--wayfire", "/tmp/w.sock"]


def test_sockets_must_belong_to_the_person(world):
    kt = load()
    path = str(world / "s.sock")
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(path)
    try:
        assert kt.owned_socket(path, os.getuid())
        assert not kt.owned_socket(path, os.getuid() + 1)
        assert not kt.owned_socket(str(world / "missing"), os.getuid())
        (world / "plain").write_text("x")
        assert not kt.owned_socket(str(world / "plain"), os.getuid())
    finally:
        s.close()


@pytest.mark.skipif(os.geteuid() == 0, reason="checks what an ordinary user gets")
def test_not_root_takes_no_session(world, monkeypatch):
    monkeypatch.setenv("PKEXEC_UID", str(os.getuid()))
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-9")
    kt = load()
    assert kt.adopt_session({"wayland": "/run/user/1/wayland-1"}) == {}
    assert os.environ["WAYLAND_DISPLAY"] == "wayland-9"


def test_admin_refusal_says_why(world):
    """pkexec 126 (prompt dismissed): nothing to say; 127 (refused): "not
    given", with the sign-out hint when no password prompt could be shown."""
    kt = load()
    assert kt.admin_refusal(126, "") is None
    assert kt.admin_refusal(0, "") is None                    # the administrator window ran
    assert kt.admin_refusal(1, "Traceback ...") is None
    assert kt.admin_refusal(127, "Error executing command as another user: Not authorized\n") == \
        "Administrator rights weren't given."
    no_tty = ("Error creating textual authentication agent: Error opening current controlling terminal "
              "for the process (`/dev/tty'): No such device or address\n")
    no_agent = "Error executing command as another user: No authentication agent found.\n"
    for err in (no_tty, no_agent):
        text = kt.admin_refusal(127, err)
        assert text.startswith("Administrator rights weren't given.")
        assert text.endswith("No password prompt is available. Try signing out and in again.")
    assert kt.admin_refusal(127, None) == "Administrator rights weren't given."


def test_run_as_admin_reports_a_refusal():
    """The window keeps pkexec's error output and says it in its note (not
    silently in the title), and comes back for 126 and 127 only."""
    with open(KT, encoding="utf-8") as f:
        src = f.read()
    body = src[src.index("def on_run_as_admin"):src.index("# --------------------------------------------------------- pages --")]
    assert "STDERR_PIPE" in body and "communicate_async" in body
    assert "self.say(admin_refusal(status, err)" in body
    assert "(PKEXEC_DISMISSED, PKEXEC_REFUSED)" in body
    assert "set_title(" not in body


def test_gtk_settings_of_the_person(tmp_path):
    kt = load()
    (tmp_path / ".config/gtk-3.0").mkdir(parents=True)
    (tmp_path / ".config/gtk-3.0/settings.ini").write_text(
        "[Settings]\ngtk-theme-name=KiteOS-Accent-A\ngtk-icon-theme-name=KiteOS\n")
    assert kt.read_gtk_settings(str(tmp_path)) == {"gtk-theme-name": "KiteOS-Accent-A", "gtk-icon-theme-name": "KiteOS"}
    assert kt.read_gtk_settings(str(tmp_path / "nobody")) == {}


# -------------------------------------------------------------- command line --
def run_kt(args, env):
    return subprocess.run([sys.executable, KT] + args, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          universal_newlines=True, timeout=60)


def test_command_line(world):
    env = dict(os.environ)
    r = run_kt(["--help"], env)
    assert r.returncode == 0 and "kite-tasks --dump" in r.stdout
    assert run_kt(["--nonsense"], env).returncode == 2
    r = run_kt(["--dump"], env)
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    # no compositor: a .desktop file makes an app (of the fake person, uid 1000)
    if os.getuid() == 1000:
        assert any(ln.startswith("app") and "Visual Studio Code" in ln and "2 proc" in ln for ln in lines), lines
    assert any("NetworkManager" in ln for ln in lines), lines


def test_launcher_and_policy():
    base = os.path.join(REPO, "packages", "kite-shell", "usr", "share")
    with open(os.path.join(base, "applications", "kite-tasks.desktop")) as f:
        launcher = f.read().splitlines()
    assert "Exec=kite-tasks" in launcher and "Icon=kite-tasks" in launcher
    with open(os.path.join(base, "polkit-1", "actions", "org.kiteos.tasks.policy")) as f:
        policy = f.read()
    assert '"org.freedesktop.policykit.exec.path">/usr/bin/kite-tasks<' in policy
    assert 'exec.allow_gui">true<' in policy
    assert os.path.isfile(os.path.join(base, "kite", "apps", "tasks.css"))


# --------------------------------------- containers and virtual machines --
WEB, DB, DOCK = "a1" * 32, "b2" * 32, "c3" * 32
USER_SLICE = "0::/user.slice/user-1000.slice/user@1000.service/user.slice/"
SUBUID = 100998                 # an account inside a container, outside


def cgroup(proc, pid, path):
    with open(os.path.join(proc, str(pid), "cgroup"), "w") as f:
        f.write(path + "\n")


def conmon(proc, pid, cid, name, bundles, *more):
    mk(proc, pid, "conmon", 1, 1000, "/usr/bin/conmon",
       ["/usr/bin/conmon", "--api-version", "1", "-c", cid, "-u", cid, "-b", "%s/%s/userdata" % (bundles, cid),
        "-n", name, *more, "--exit-command", "/usr/bin/podman", "--exit-command-arg", "-n"])
    cgroup(proc, pid, USER_SLICE + "libpod-conmon-%s.scope" % cid)


@pytest.fixture
def machines(world, monkeypatch):
    """Podman (rootless, the docker command's too) with two containers, one of
    them a whole desktop; a Docker engine with one; a virtual machine."""
    proc, bundles = os.environ["KITE_PROC"], str(world / "storage" / "overlay-containers")
    import pwd                      # as root (CI) an engine is asked as its owner: account 1000 is there
    known = pwd.getpwuid
    monkeypatch.setattr(pwd, "getpwuid", lambda uid: types.SimpleNamespace(pw_name="kite") if uid == 1000 else known(uid))
    os.makedirs(bundles)
    for file, cid, image in (("containers.json", WEB, "docker.io/library/nginx:latest"),
                             ("volatile-containers.json", DB, "localhost/desk:1")):
        with open(os.path.join(bundles, file), "w") as f:
            json.dump([{"id": cid, "metadata": json.dumps({"image-name": image})}], f)
    # Podman: its service, a command in the terminal, the network, the pause process
    mk(proc, 600, "podman", 40, 1000, "/usr/bin/podman", ["/usr/bin/podman", "system", "service"])
    mk(proc, 601, "bash", 470, 1000, "/usr/bin/bash", ["bash"])
    mk(proc, 602, "podman", 601, 1000, "/usr/bin/podman", ["podman", "run", "--name", "desk", "localhost/desk:1"])
    mk(proc, 603, "pasta.avx2", 40, 1000, "/usr/bin/pasta.avx2", ["/usr/bin/pasta", "--netns", "/run/n"])
    mk(proc, 604, "catatonit", 40, 1000, "/usr/libexec/podman/catatonit", ["catatonit", "-P"])
    conmon(proc, 610, WEB, "web", bundles)
    mk(proc, 611, "nginx", 610, 1000, "/usr/sbin/nginx", ["nginx: master process"], anon=2000)
    mk(proc, 612, "nginx", 611, SUBUID, "", ["nginx: worker process"], anon=3000)
    for pid in (611, 612):
        cgroup(proc, pid, USER_SLICE + "libpod-%s.scope/container" % WEB)
    conmon(proc, 620, DB, "desk", bundles, "-t")
    mk(proc, 621, "wayfire", 620, 1000, "/usr/bin/wayfire", ["wayfire"])
    mk(proc, 622, "kite-shell", 621, SUBUID, "", ["/usr/bin/python3", "/usr/lib/kite/shell/kite-shell"])
    cgroup(proc, 621, USER_SLICE + "libpod-%s.scope/container" % DB)
    cgroup(proc, 622, USER_SLICE + "libpod-%s.scope/container/docker/%s" % (DB, WEB))        # a container in it
    # a Docker engine
    mk(proc, 700, "dockerd", 1, 0, "", ["/usr/bin/dockerd", "-H", "fd://"])
    mk(proc, 701, "containerd-shim", 1, 0, "", ["/usr/bin/containerd-shim-runc-v2", "-namespace", "moby", "-id", DOCK])
    mk(proc, 702, "redis-server", 701, 999, "", ["redis-server", "*:6379"])
    cgroup(proc, 702, "0::/system.slice/docker-%s.scope" % DOCK)
    # a virtual machine of the session's libvirt; the Android emulator is an app of its own
    mk(proc, 800, "libvirtd", 40, 1000, "/usr/sbin/libvirtd", ["/usr/sbin/libvirtd", "--timeout", "120"])
    mk(proc, 801, "qemu-system-x86", 40, 1000, "/usr/bin/qemu-system-x86_64",
       ["/usr/bin/qemu-system-x86_64", "-name", "guest=Windows 11,, work,debug-threads=on", "-S"])
    mk(proc, 802, "qemu-system-x86", 100, 1000, "/home/k/Android/Sdk/emulator/qemu/linux-x86_64/qemu-system-x86_64",
       ["/home/k/Android/Sdk/emulator/qemu/linux-x86_64/qemu-system-x86_64", "-avd", "Pixel"])
    return world


def test_containers_and_virtual_machines_are_one_row(machines):
    kt = load()
    listed = kt.group_processes(kt.list_procs(), 1000, kt.AppIndex(), {470}, False, {470: "xfce4-terminal"})
    g = [g for g in listed if g["key"] == kt.MACHINES_KEY]
    assert len(g) == 1 and g[0]["name"] == "Containers and virtual machines" and g[0]["kind"] == "background"
    g = g[0]
    inside = {600, 602, 603, 604, 610, 611, 612, 620, 621, 622, 700, 701, 702, 800, 801}
    assert set(g["pids"]) == inside
    others = {p for x in listed if x is not g for p in x["pids"]}
    assert not inside & others and others | inside == set(kt.list_procs())
    assert {470, 601} <= next(set(x["pids"]) for x in listed if x["name"] == "Xfce Terminal")
    assert [(m["name"], m["about"], m["pids"]) for m in g["machines"]] == [
        (DOCK[:12], "redis-server", [701, 702]), ("desk", "desk:1", [620, 621, 622]),
        ("web", "nginx:latest", [610, 611, 612]), ("Windows 11, work", "", [801])]
    assert g["loose"] == [600, 602, 603, 604, 700, 800]
    # the desktop in the container is not this computer's
    assert next(x for x in listed if x["name"] == "wayfire")["pids"] == [60]


def test_the_machines_app_gives_the_row_its_name(machines):
    apps = os.environ["KITE_APP_DIRS"]
    desktop(apps, "org.kiteos.Machines", "Name=Machines\nExec=kite-machines\nIcon=kite-machines")
    mk(os.environ["KITE_PROC"], 900, "kite-machines", 100, 1000, "/usr/bin/python3.13",
       ["/usr/bin/python3", "/usr/lib/kite/machines/kite-machines"])
    kt = load()
    g = groups(kt, {900}, window_apps={900: "org.kiteos.Machines"})["Machines"]
    assert g["icon"] == "kite-machines" and g["kind"] == "app" and 900 in g["loose"] and 611 in g["pids"]


def test_no_containers_no_row(world):
    kt = load()
    assert kt.MACHINES_KEY not in {g["key"] for g in kt.group_processes(kt.list_procs(), 1000, kt.AppIndex())}


def test_ending_a_container_goes_through_its_engine(machines, monkeypatch):
    kt = load()
    monkeypatch.setattr(kt.os, "access", lambda *_: False)
    g = groups(kt)["Containers and virtual machines"]
    m = {x["name"]: x for x in g["machines"]}
    if os.geteuid() != 0:
        assert m["web"]["stop"] == ["podman", "stop", "-t", "3", WEB]
    assert m["web"]["endable"] and m["Windows 11, work"]["endable"] and m["Windows 11, work"]["stop"] is None
    assert not m[DOCK[:12]]["endable"]              # the system's Docker, which does not let this account in
    assert kt.machines_question(g)[0] == "End 2 containers and 1 virtual machine?"
    monkeypatch.setattr(kt.os, "access", lambda *_: True)
    g = groups(kt)["Containers and virtual machines"]
    m = {x["name"]: x for x in g["machines"]}
    assert m[DOCK[:12]]["stop"] == ["docker", "-H", "unix:///run/docker.sock", "stop", "-t", "3", DOCK]
    title, text = kt.machines_question(g)
    assert title == "End 3 containers and 1 virtual machine?" and "web" in text and "is lost" in text
    assert kt.machines_question(dict(g, machines=[])) is None


def test_ending_the_row_leaves_roots_containers_alone(machines, monkeypatch):
    """Without a way into root's Docker its container's processes stay, though
    one of them runs under this account's number (1000 is common in images)."""
    kt = load()
    monkeypatch.setattr(kt.os, "access", lambda *_: False)
    proc = os.environ["KITE_PROC"]
    mk(proc, 703, "node", 701, 1000, "", ["node", "server.js"])
    cgroup(proc, 703, "0::/system.slice/docker-%s.scope" % DOCK)
    pids = kt.endable_pids(groups(kt)["Containers and virtual machines"])
    assert not {701, 702, 703} & set(pids)
    assert {600, 611, 801} <= set(pids)
    assert kt.endable_pids({"pids": [5, 6]}) == [5, 6]


def test_a_process_that_only_calls_itself_conmon(machines, tmp_path):
    """Its word for a container's number is not passed on to an engine, and a
    pipe in the place of Podman's list does not hold the window."""
    kt = load()
    proc = os.environ["KITE_PROC"]
    mk(proc, 710, "conmon", 40, 1000, "/usr/bin/conmon", ["/usr/bin/conmon", "-c", "--all", "-n", "web"])
    g = groups(kt)["Containers and virtual machines"]
    assert 710 in g["loose"] and not any("--all" in (m["stop"] or []) for m in g["machines"])
    os.mkfifo(str(tmp_path / "containers.json"))
    assert kt.container_image("d4" * 32, str(tmp_path / ("d4" * 32) / "userdata")) == ""


def test_a_container_of_an_account_that_is_gone(machines, monkeypatch):
    """As the administrator: the list is there, that container cannot be ended."""
    kt = load()
    import pwd

    def nobody(uid):
        raise KeyError(uid)
    monkeypatch.setattr(pwd, "getpwuid", nobody)
    monkeypatch.setattr(kt.os, "geteuid", lambda: 0)
    g = groups(kt, admin=True)["Containers and virtual machines"]
    assert not {m["name"]: m for m in g["machines"]}["web"]["endable"]
