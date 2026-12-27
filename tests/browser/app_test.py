#!/usr/bin/python3
"""The program as a whole, from outside: tabs out of sight stand still, leaving it gives memory back, being
ended loses nothing, links from other apps come in. app_test.py OUT (in screens.sh's container)"""
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, "/tmp/mobile")
from inside import Session  # noqa: E402

bad = []


def check(name, good, *facts):
    print("ok  " if good else "FAIL", name, *facts, flush=True)
    if not good:
        bad.append(name)


def tabs():
    """{process: running state} of the pages' processes."""
    found = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/stat" % pid, encoding="utf-8", errors="replace") as f:
                name, _, rest = f.read().partition("(")[2].rpartition(")")
        except OSError:
            continue
        if name.startswith("tab-"):
            found[int(pid)] = rest.split()[0]
    return found


def wait(what, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if what():
            return True
        time.sleep(0.5)
    return False


# A small phone, so that four plain pages are more than there is room for.
with open("/tmp/meminfo", "w", encoding="ascii") as f:
    f.write("MemTotal: 1228800 kB\nMemAvailable: 716800 kB\n")
# Without the harness's own watch for a busy program (KITE_PROBE_TOUCH): it wakes every app 20 times a second.
# And without the machine's own shortage of memory, which on the laptop is somebody else's.
session = Session(env={"KITE_MEMINFO": "/tmp/meminfo", "KITE_PROBE_TOUCH": "", "MEMORY_PRESSURE_WATCH": "/dev/null"})
subprocess.run("mkdir -p $HOME/.cache && cp -a /tmp/profile/.cache/. $HOME/.cache/", shell=True, env=session.env, check=True)
session.settings("light", 1.0)
app = session.app("/repo/tests/browser/watched.py https://kitefestival.test/")
app.quiet(2000)
for name in ("harbour", "weather", "recipes"):
    began = time.monotonic()
    subprocess.run(["kite-browser", "https://%s.test/" % name], env=session.env, check=False, timeout=20)
    print("     handed over in %d ms" % (1000 * (time.monotonic() - began)))
    time.sleep(2)
app.quiet(500)
check("links from other apps open as tabs", len(tabs()) == 4, tabs())
check("no empty tab is left beside them", app.find("Tabs, 4 open") is not None)
check("three out of sight stand still, the one in front does not", wait(lambda: sorted(tabs().values()).count("T") == 3, 50), tabs())
session.tap(*app.find("Tabs, "))
time.sleep(1.2)
app.quiet()
session.picture(sys.argv[1] + "/app-tabs.png")
session.key("KEY_ESC")
time.sleep(0.5)
before = len(tabs())
other = session.app("kite-mobile-gallery rows")
other.quiet(500)
check("left for another app, it lets pages go", wait(lambda: len(tabs()) <= 2 < before, 25), before, tabs())


def work():
    """ms of processor time each process of the browser has had."""
    out = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/stat" % pid, encoding="utf-8", errors="replace") as f:
                name, _, rest = f.read().partition("(")[2].rpartition(")")
        except OSError:
            continue
        if name.startswith(("tab-", "WebKit", "python3", "kite-browser")):
            for task in os.listdir("/proc/%s/task" % pid):
                try:
                    with open("/proc/%s/task/%s/stat" % (pid, task), encoding="utf-8", errors="replace") as f:
                        thread, _, rest = f.read().partition("(")[2].rpartition(")")
                except OSError:
                    continue
                key = "%s %s/%s" % (pid, name, thread)
                out[key] = out.get(key, 0) + (int(rest.split()[11]) + int(rest.split()[12])) * 10
    return out


def turns(root):
    """{process and thread: how often it went to sleep, that is was woken} of ROOT and all it has started."""
    parents, names, out = {}, {}, {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/stat" % pid, encoding="utf-8", errors="replace") as f:
                name, _, rest = f.read().partition("(")[2].rpartition(")")
        except OSError:
            continue
        parents[int(pid)], names[int(pid)] = int(rest.split()[1]), name

    def ours(pid):
        while pid and pid != root:
            pid = parents.get(pid)
        return pid == root
    for pid, name in names.items():
        if not ours(pid):
            continue
        for task in os.listdir("/proc/%d/task" % pid):
            try:
                with open("/proc/%d/task/%s/status" % (pid, task), encoding="utf-8", errors="replace") as f:
                    lines = dict(line.rstrip("\n").split(":\t", 1) for line in f if ":\t" in line)
            except OSError:
                continue
            key = "%d %s/%s" % (pid, name, lines["Name"])
            out[key] = out.get(key, 0) + int(lines["voluntary_ctxt_switches"])
    return out


def more(after, before):
    return {k: v - before.get(k, 0) for k, v in sorted(after.items()) if v > before.get(k, 0)}


check("and all that are left stand still, the one in front too", wait(lambda: set(tabs().values()) <= {"T"}, 15), tabs())
time.sleep(5)
os.kill(app.child.pid, signal.SIGUSR2)
time.sleep(1)
others = turns(other.child.pid)
first, woken = work(), turns(app.child.pid)
time.sleep(60)
woken = more(turns(app.child.pid), woken)
spent = {k: v - first[k] for k, v in work().items() if k in first and v > first[k]}
check("and is hardly woken, with all its processes", sum(woken.values()) < 120, sum(woken.values()), "times in 60 s", woken)
print("     the other app was woken", more(turns(other.child.pid), others))
os.kill(app.child.pid, signal.SIGUSR2)
time.sleep(1)
told = [line for line in session.log_text().splitlines() if line.startswith("SOURCES") or line.startswith("CLOCK") or " ms " in line and line.startswith("SOURCE ")]
print("\n".join("     " + line for line in told)[-4000:])
check("left, it does next to nothing in 60 s", sum(v for k, v in spent.items() if not k.startswith(str(other.child.pid))) <= 60, spent)
other.end()
check("in front again, its page goes on", wait(lambda: "S" in tabs().values() or "R" in tabs().values(), 15), tabs())
app.quiet(500)
session.picture(sys.argv[1] + "/app-back.png")
os.killpg(app.child.pid, signal.SIGTERM)
check("asked to end, it ends", wait(lambda: app.child.poll() is not None, 5), app.child.poll())
again = session.app("kite-browser")
again.quiet(2500)
names = [w.get("name") or "" for win in again.tree()["windows"] for w in win["widgets"]]
check("and comes back with all tabs", any(n.startswith("Tabs, 4 open") for n in names) and any("recipes.test" in n for n in names),
      [n for n in names if "Tabs" in n or ".test" in n])
session.tap(*again.find("Tabs, "))
time.sleep(1.2)
again.quiet()
session.picture(sys.argv[1] + "/app-tabs-again.png")
again.end()


# --- a web app and the browser: a link to another site opens in the browser, which comes forward; Back leads home again
def front():
    """The title of the window in front."""
    return next((w["title"] for w in both.tree()["windows"] if w["active"]), None)


subprocess.run("mkdir -p $HOME/.local/share/kite-browser && cp -a /tmp/profile/.local/share/kite-browser/apps $HOME/.local/share/kite-browser/",
               shell=True, env=session.env, check=True)
both = session.app("kite-browser https://weather.test/")
both.quiet(2000)
subprocess.run(["kite-browser", "--app=" + "org.kiteos.Browser.app-e78d4e109fcd"], env=session.env, check=False, timeout=20)
check("a web app has its own window", wait(lambda: front() == "Kite Festival 2027", 10), front())
named = [v.get("app-id") for v in session.call("window-rules/list-views") if v.get("mapped") and v.get("title") == "Kite Festival 2027"]
check("which has its own name for the compositor: Task view and Start know it by its icon", named == ["org.kiteos.Browser.app-e78d4e109fcd"], named)
time.sleep(1.5)
session.tap(80, 442)                            # "Get tickets", on another site
check("its link to another site brings the browser forward", wait(lambda: front() == "How a town learnt to fly", 10), front())
time.sleep(1)
session.back()
check("and Back leads to the web app again", wait(lambda: front() == "Kite Festival 2027", 10), front())
session.picture(sys.argv[1] + "/app-web-app.png")
print("\n".join(line for line in session.log_text().splitlines() if "Traceback" in line or "Error" in line or "File" in line)[-3000:])
both.end()
session.close()
print("app: all good" if not bad else "app: FAILED: " + "; ".join(bad))
sys.exit(1 if bad else 0)
