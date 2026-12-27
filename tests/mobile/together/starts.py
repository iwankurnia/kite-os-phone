"""An app opened at every moment around the one when its process is paused: tools/local run OUT --starts [TIMES [WITHOUT]]

    tools/local run OUT --starts              sixteen times, three phones side by side (two minutes)
    SLOWER=60 tools/local run OUT --starts    the same on slow processors
    tools/local run OUT --starts 16 without   the proof of the test: the app host does not say that it works on a window, and nobody
                                              looks whether it does

The real compositor, app host, Calculator, Settings and kitelife, with a stand-in for what a container on the laptop has not: systemd's
scopes and the kernel's freezer (a folder and SIGSTOP). An app is paused after 0.6 s here and not after 10, so that a slow start and
the pause meet on a fast computer, too. The real freezer: kiteos/src/tests/life/vm, test_opens_slowly; the whole image: only=opens."""
import concurrent.futures
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LEAVE = 0.6                     # s until an app out of sight is paused, and that one gets for a call
SIDE_BY_SIDE = 3
LIMIT = 45                      # as the image's test
HOST = "/usr/lib/kite/apps/kite-apphost"


# ----------------------------------------------------- kitelife, a process of its own --
def life(without):
    sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/shell"]
    from gi.repository import Gio, GLib
    from kitelife import cgroups, policy, service
    policy.LEAVE = policy.GRACE = LEAVE
    if without:                                 # as it was before 27 December 2026
        service.BREATH_MS, service.WORKING = 1, 1e9
        service.Life.do_SetOpening = lambda _life, _sender, _call, _opening: None

    def pids(group):
        return [cgroups.scope_pid(k) for k in group.keys]

    def freeze(group):
        for path, pid in zip(group.paths, pids(group)):
            os.kill(pid, signal.SIGSTOP)
            cgroups.write(path + "/cgroup.freeze", "1")
        return True

    def thaw(group):
        for path, pid in zip(group.paths, pids(group)):
            if cgroups.read(path + "/cgroup.freeze").strip() == "1":
                cgroups.write(path + "/cgroup.freeze", "0")
                os.kill(pid, signal.SIGCONT)
        return True

    def key_of_pid(pid, _base=None):
        return next((k for k in cgroups.units() if cgroups.scope_pid(k) == pid), None)

    def used(group):
        total = 0
        for pid in pids(group):
            words = cgroups.read("/proc/%d/stat" % pid).rsplit(")", 1)[-1].split()
            total += int(words[11]) + int(words[12]) if words else 0
        return total / os.sysconf("SC_CLK_TCK")
    cgroups.Group.freeze, cgroups.Group.thaw, cgroups.Group.cpu_seconds, cgroups.Group.pids = freeze, thaw, used, pids
    cgroups.key_of_pid = key_of_pid
    it = service.Life()
    it.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    it.start()
    Gio.bus_own_name_on_connection(it.bus, service.NAME, Gio.BusNameOwnerFlags.NONE, None, None)
    GLib.MainLoop().run()


# --------------------------------------------------------------------------- the test --
def phone(number, out, times, without):
    """[(s after Home that Settings was asked for, s until its window, or None)] for the TIMES, on a phone of its own."""
    import inside
    s = inside.Session(env={"KITE_APPHOST": "1", "KITE_PROBE_TOUCH": "", "KITE_LIFE_DEBUG": "1"})
    groups = os.path.join(s.dir, "groups")
    slice_ = "%s/user.slice/user-%d.slice/user@%d.service/app.slice" % (groups, os.getuid(), os.getuid())
    os.makedirs(slice_)
    s.env["KITE_CGROUP"] = groups
    rows, host = [], None

    def shown(app):
        return any(v.get("app-id") == app and v.get("mapped") for v in s.call("window-rules/list-views"))

    def end():
        if host is not None:
            os.kill(host.pid, signal.SIGKILL)   # stopped or not
            host.wait()
            for name in os.listdir(slice_):
                subprocess.run(["rm", "-r", os.path.join(slice_, name)], check=True)
    try:
        s.settings("light", 1.0)
        s.start([sys.executable, os.path.abspath(__file__), "life"] + (["without"] if without else []))
        s.wait(lambda: subprocess.run(["gdbus", "introspect", "--session", "-d", "org.kiteos.Life1", "-o", "/org/kiteos/Life1"], env=s.env,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0, 20, "kitelife does not start")
        for after in times:
            end()
            host = s.start([HOST])
            place = os.path.join(slice_, "app-kite-apphost-%d.scope" % host.pid)
            os.makedirs(place + ".new")
            for name, text in (("cgroup.freeze", "0\n"), ("cgroup.events", "populated 1\nfrozen 0\n")):
                with open(os.path.join(place + ".new", name), "w", encoding="ascii") as f:
                    f.write(text)
            os.rename(place + ".new", place)
            s.wait(lambda: subprocess.run([HOST, "--status"], env=s.env, stdout=subprocess.DEVNULL).returncode == 0, 30, "no app host")
            s.start(["kite-calc"])
            s.wait(lambda: shown("kite-calc"), 40, "no Calculator")
            time.sleep(.5)
            s.call("kite-mobile/home")
            time.sleep(after)
            asked = time.monotonic()
            s.start(["kite-settings"])
            try:
                s.wait(lambda: shown("kite-settings"), LIMIT, "")
                rows.append((after, time.monotonic() - asked))
            except RuntimeError:
                rows.append((after, None))
            print("     phone %d: asked %.1f s after Home, %s" % (number, after, "NOT there after %d s" % LIMIT if rows[-1][1] is None else
                                                                  "there %.1f s later" % rows[-1][1]), flush=True)
    finally:
        with open(os.path.join(out, "starts-%d.txt" % number), "w", encoding="utf-8") as f:
            f.write(s.log_text())
        end()
        s.close()
    return rows


def main():
    out = sys.argv[1]
    times = int(sys.argv[2]) if len(sys.argv) > 2 else 16
    without = "without" in sys.argv[3:]
    moments = [round(LEAVE - 0.5 + 1.8 * n / times, 2) for n in range(times)]   # from half a second before the pause until it is long there
    with concurrent.futures.ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
        rows = sorted(sum(pool.map(lambda n: phone(n + 1, out, moments[n::SIDE_BY_SIDE], without), range(SIDE_BY_SIDE)), []))
    took = sorted(t for _after, t in rows if t is not None)
    usual = took[len(took) // 2] if took else 0
    late = [(after, t and round(t, 1)) for after, t in rows if t is None or t > max(2.5 * usual, usual + 3)]
    print("%s %d of %d starts of Settings, %.1f s usually; never or late: %s" % ("FAIL" if late else "ok  ", times - len(late), times, usual, late))
    print("%d failed" % len(late))
    return 1 if late else 0


if __name__ == "__main__":
    sys.exit(life("without" in sys.argv[2:]) if sys.argv[1] == "life" else main())
