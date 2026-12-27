"""Task Manager's GPU column and Performance > GPU page, built for real with
GTK on a fake /proc and /sys (one Intel chip, one app using it). Needs a
display (Wayland or X11, e.g. a headless cage); skipped without one."""
import importlib.machinery
import importlib.util
import os

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

if not Gtk.init_check()[0]:
    pytest.skip("no display", allow_module_level=True)

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KT = os.path.join(REPO, "packages", "kite-shell", "usr", "bin", "kite-tasks")
SHELL = os.path.join(REPO, "packages", "kite-shell")
SLOT = "0000:00:02.0"


def fdinfo(render=0):
    return ("pos:\t0\ndrm-driver:\ti915\ndrm-client-id:\t83\ndrm-pdev:\t%s\n"
            "drm-total-system0:\t150 MiB\ndrm-shared-system0:\t0\ndrm-resident-system0:\t150 MiB\n"
            "drm-engine-render:\t%d ns\ndrm-engine-copy:\t0 ns\ndrm-engine-video:\t0 ns\n"
            "drm-engine-capacity-video:\t2\ndrm-engine-video-enhance:\t0 ns\n" % (SLOT, render))


def mk(proc, pid, comm, ppid, uid, exe, argv):
    d = os.path.join(proc, str(pid))
    os.makedirs(os.path.join(d, "fd"))
    os.makedirs(os.path.join(d, "fdinfo"))
    with open(d + "/stat", "w") as f:
        f.write("%d (%s) S %d 0 0 0 0 0 0 0 0 0 0 0 0 0 20 0 1 0 %d 0 0" % (pid, comm, ppid, 100 + pid))
    with open(d + "/status", "w") as f:
        f.write("Name:\t%s\nUid:\t%d\t%d\t%d\t%d\nRssAnon:\t1000 kB\n" % (comm, uid, uid, uid, uid))
    with open(d + "/cmdline", "w") as f:
        f.write("\0".join(argv) + "\0")
    os.symlink(exe, d + "/exe")


@pytest.fixture
def world(tmp_path, monkeypatch):
    proc, sys_, apps = str(tmp_path / "proc"), str(tmp_path / "sys"), str(tmp_path / "apps")
    uid = os.getuid()
    mk(proc, 1, "systemd", 0, 0, "/usr/lib/systemd/systemd", ["/sbin/init"])
    os.rmdir(os.path.join(proc, "1", "fd"))       # another user's: its open files cannot be listed
    mk(proc, 100, "kite-shell", 1, uid, "/usr/bin/python3", ["/usr/bin/python3", "/usr/lib/kite/shell/kite-shell"])
    mk(proc, 300, "glxgears", 100, uid, "/usr/bin/glxgears", ["glxgears"])
    os.symlink("/dev/dri/renderD128", os.path.join(proc, "300", "fd", "5"))
    with open(os.path.join(proc, "300", "fdinfo", "5"), "w") as f:
        f.write(fdinfo())
    for name, text in (("meminfo", "MemTotal: 4000000 kB\nMemAvailable: 2000000 kB\n"),
                       ("stat", "cpu  100 0 100 700 100 0 0 0 0 0\n"), ("loadavg", "0.1 0.1 0.1 1/90 300\n"),
                       ("cpuinfo", "processor\t: 0\nmodel name\t: Test CPU\n"), ("uptime", "100.0 50.0\n")):
        with open(os.path.join(proc, name), "w") as f:
            f.write(text)
    dev = os.path.join(sys_, "devices", "pci0000:00", SLOT)
    os.makedirs(os.path.join(dev, "power"))
    os.makedirs(os.path.join(sys_, "bus", "pci", "drivers", "i915"))
    os.symlink(os.path.join(sys_, "bus", "pci", "drivers", "i915"), os.path.join(dev, "driver"))
    with open(os.path.join(dev, "vendor"), "w") as f:
        f.write("0x8086\n")
    for card in ("card0", "renderD128"):
        os.makedirs(os.path.join(sys_, "class", "drm", card))
        os.symlink(dev, os.path.join(sys_, "class", "drm", card, "device"))
    os.makedirs(apps)
    for k, v in (("KITE_PROC", proc), ("KITE_SYS", sys_), ("KITE_APP_DIRS", apps),
                 ("KITE_UDEV", str(tmp_path / "udev")), ("KITE_POWER_STATE", str(tmp_path / "power")),
                 ("KITE_SHELL_LIB", os.path.join(SHELL, "usr/lib/kite/shell")),
                 ("KITE_UI_LIB", os.path.join(SHELL, "usr/lib/kite/ui")),
                 ("KITE_UI_CSS", os.path.join(SHELL, "usr/share/kite/ui/kite-ui.css")),
                 ("KITE_UI_SHARE", os.path.join(SHELL, "usr/share/kite/ui")),
                 ("KITE_TASKS_CSS", os.path.join(SHELL, "usr/share/kite/apps/tasks.css")),
                 ("KITE_AUTOSTART_SYSTEM", str(tmp_path / "xdg")), ("KITE_AUTOSTART_USER", str(tmp_path / "user")),
                 ("KITE_AUTOSTART_SKIP", str(tmp_path / "skip")), ("XDG_CONFIG_HOME", str(tmp_path / "config")),
                 ("WAYFIRE_SOCKET", str(tmp_path / "no-compositor.socket"))):
        monkeypatch.setenv(k, v)
    return proc


def load():
    loader = importlib.machinery.SourceFileLoader("kite_tasks_gpu_window_test", KT)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    kt = importlib.util.module_from_spec(spec)
    loader.exec_module(kt)
    return kt


def settle():
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)


def test_gpu_column_and_page(world):
    kt = load()
    win = kt.main_ui({})()
    try:
        win.show_all()
        win.on_page()
        settle()
        titles = [c.get_title() for c in win.tree.get_columns()]
        assert titles[-2:] == ["GPU", "GPU engine"], titles
        key = "gpu:" + SLOT
        r = win.res[key]
        assert list(r["engine"]) == ["3D", "Copy", "Video", "Video Enhance"]
        # the tile sits after the drives and the network, before the battery
        assert [row.key for row in win.tiles.get_children()][-1] == key
        win.refresh_processes()                       # the list of processes
        win.tick_gpu()                                # the first reading
        with open(os.path.join(world, "300", "fdinfo", "5"), "w") as f:
            f.write(fdinfo(render=10 ** 15))          # far more than the interval: 100 %
        # in one go: a tick of the window's own in between (a busy computer) counts in the mean
        win.gpu_acc.clear()
        win.gpu_acc_t = 0.0
        win.tick_gpu()
        win.refresh_processes()
        rows = {}

        def walk(it):
            while it is not None:
                rows[win.store[it][2]] = (win.store[it][19], win.store[it][21])
                walk(win.store.iter_children(it))
                it = win.store.iter_next(it)
        walk(win.store.get_iter_first())
        assert r["value"].get_text().startswith("100%")
        assert r["engine"]["3D"][1].get_text() == "100%" and r["engine"]["Video"][1].get_text() == "0%"
        assert win.res[key]["stats"]["Processes using it"].get_text() == "1"
        assert win.res[key]["stats"]["Shared GPU memory"].get_text() == "150 MB"
        assert r["note"].get_visible() == (os.geteuid() != 0)      # own apps only, unless administrator
        assert rows["glxgears"] == ("100.0%", "3D"), rows
        assert rows["kite-shell"] == ("0.0%", "")
        assert rows["systemd"][0] == "—"              # another user's process: not known
    finally:
        win.destroy()
        settle()
