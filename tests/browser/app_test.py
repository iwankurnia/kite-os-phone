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
session = Session(env={"KITE_MEMINFO": "/tmp/meminfo"})
subprocess.run("mkdir -p $HOME/.cache && cp -a /tmp/profile/.cache/. $HOME/.cache/", shell=True, env=session.env, check=True)
session.settings("light", 1.0)
app = session.app("/repo/tests/browser/watched.py https://kitefestival.test/")
app.quiet(2000)
for name in ("harbour", "weather", "recipes"):
    subprocess.run(["kite-browser", "https://%s.test/" % name], env=session.env, check=False, timeout=20)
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


def turns(pid):
    """How often the main loop of PID went to sleep and was woken."""
    with open("/proc/%d/status" % pid, encoding="utf-8") as f:
        return sum(int(line.split()[1]) for line in f if line.startswith("voluntary"))


time.sleep(5)
os.kill(app.child.pid, signal.SIGUSR2)
time.sleep(1)
others = turns(other.child.pid)
first, woken = work(), turns(app.child.pid)
time.sleep(30)
print("     in 30 s the browser (%d) was woken %d times; the other app is %d" % (
    app.child.pid, turns(app.child.pid) - woken, other.child.pid))
print("     the other app was woken", turns(other.child.pid) - others, "times")
os.kill(app.child.pid, signal.SIGUSR2)
time.sleep(1)
print("\n".join("     " + line for line in session.log_text().splitlines() if line.startswith(("SOURCE", "CLOCK")))[-4000:])
spent = {k: v - first[k] for k, v in work().items() if k in first and v > first[k]}
check("left, it does next to nothing in 30 s", sum(v for k, v in spent.items() if "python3" not in k) <= 60, spent)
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
print("\n".join(line for line in session.log_text().splitlines() if "Traceback" in line or "Error" in line or "File" in line)[-3000:])
again.end()
other.end()
session.close()
print("app: all good" if not bad else "app: FAILED: " + "; ".join(bad))
sys.exit(1 if bad else 0)
