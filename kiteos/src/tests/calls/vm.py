#!/usr/bin/python3
"""A call, a text and an alarm while every app is paused and the memory is short: in the
virtual machine of tests/life/vm, as its user, with the units as they are installed, the
real systemd, compositor and kitelife. Only the modem, vibration and notifications are
stand-ins. One line for each check, as inside.py prints them."""
import glob
import json
import os
import subprocess
import sys
import time

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), "/usr/lib/kite/shell", "/usr/lib/kite/apps"]
from gi.repository import GLib  # noqa: E402

from rig import Rig  # noqa: E402

APPS = "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice"
OWN = os.path.expanduser("~/.config/systemd/user/")
CLOCK = os.path.expanduser("~/.config/kite/clock.json")
SHORT = 130 << 10               # kB left: under kitelife's 10 % of two gigabytes
HOG = """
import os, time
open("/proc/self/oom_score_adj", "w").write("1000")
kept = []
while True:
    left = next(int(l.split()[1]) for l in open("/proc/meminfo") if l.startswith("MemAvailable"))
    if left > %d:
        kept.append(os.urandom(4 << 20))
    else:
        time.sleep(0.1)
""" % SHORT
bad = 0


def check(what, ok, more=""):
    global bad
    bad += not ok
    print("%s %s%s" % ("ok  " if ok else "FAIL", what, "  [%s]" % (more,) if more != "" else ""), flush=True)
    return ok


def systemctl(*words):
    return subprocess.run(["systemctl", "--user", *words], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout.strip()


def left():
    with open("/proc/meminfo", encoding="ascii") as f:
        return next(int(line.split()[1]) for line in f if line.startswith("MemAvailable")) >> 10


def freeze(yes):
    """Everything in app.slice, whatever it is: harder than kitelife ever is."""
    names = []
    for folder in glob.glob(APPS + "/*/"):
        if "dbus" in folder:
            continue
        try:
            with open(folder + "cgroup.freeze", "w", encoding="ascii") as f:
                f.write("1" if yes else "0")
            names.append(os.path.basename(folder[:-1]))
        except OSError:                             # it has ended to make room
            pass
    return names


def running():
    """What is in app.slice and not frozen. kitelife lets the app in front go on: it has the last word."""
    out = []
    for path in glob.glob(APPS + "/*/cgroup.events"):
        try:
            with open(path, encoding="ascii") as f:
                if "dbus" not in path and "frozen 0" in f.read():
                    out.append(os.path.basename(os.path.dirname(path)))
        except OSError:                             # ended meanwhile
            pass
    return out


def view():
    from kiteshell import wf
    try:
        found = wf.call("window-rules/list-views", {})
    except Exception:  # noqa: BLE001 - the compositor is as slow as everything else
        return None
    return next((v for v in found if v["app-id"] == "kite-call-screen" and v.get("mapped", True)), None)


def main():
    rig = Rig(session=os.environ["DBUS_SESSION_BUS_ADDRESS"], service=False)
    hog = None
    unit = "kite-clock-timer-vm"
    drop = OWN + "kite-calls.service.d"

    def timed(ready, what, seconds=30):
        began = time.monotonic()
        try:
            found = rig.wait(ready, what, seconds)
        except AssertionError:
            found = None
        return found, "%.1f s, %d MB left" % (time.monotonic() - began, left())

    def awake(app):
        held = rig.calls("KeptAwake", name="org.kiteos.Life1", path="/org/kiteos/Life1", timeout=15000)[0]
        return [row for row in held if app in str(row)]
    try:
        os.makedirs(drop, exist_ok=True)
        with open(drop + "/test.conf", "w", encoding="utf-8") as f:
            f.write("[Service]\n" + "".join('Environment="%s=%s"\n' % (k, rig.env[k]) for k in (
                "DBUS_SYSTEM_BUS_ADDRESS", "KITE_EMERGENCY_TEST", "KITE_MODEM_EVENTS", "KITE_PACTL", "KITE_PHONE_SINK")))
        systemctl("daemon-reload")
        systemctl("restart", "kite-calls.service")
        if not check("the service for calls runs as its unit, in session.slice", timed(
                lambda: rig.owned("session", "org.kiteos.Calls1") and rig.get("Line")["calls"], "the network")[0]
                and systemctl("show", "-p", "Slice", "--value", "kite-calls") == "session.slice"):
            print(systemctl("status", "-n", "40", "kite-calls"))
            return
        pid = systemctl("show", "-p", "MainPID", "--value", "kite-calls")
        names = freeze(True)
        rig.spin(0.5)
        check("every app is paused", names and not running(), "%s; runs: %s" % (", ".join(names), running()))
        hog = subprocess.Popen([sys.executable, "-c", HOG])
        short, how = timed(lambda: left() < 150, "short memory", 90)
        check("the memory is short", short, how)
        rig.spin(5)                                         # what is not used goes to the compressed swap

        freeze(True)
        rig.world("ring", number="+6281200004417")
        rung, how = timed(lambda: any(e["event"] == "phone-incoming-call" for e in rig.seen("buzz", "session")), "the ring")
        check("a call: it vibrates and rings", rung and rig.talk(ringing=True), how)
        shown, how = timed(view, "its window", 60)
        check("... and has its window", shown, how)
        check("... and holds the phone awake", awake("kite-calls"), awake("kite-calls"))
        call = rig.talk(ringing=True)
        rig.calls("Answer", "(us)", call["id"], "")
        check("it is answered", *timed(lambda: rig.talk(state="active"), "the call"))
        rig.world("hang_up")
        check("the other side ends it", *timed(lambda: not rig.get("Calls") and not view(), "the end"))
        check("... and the phone may sleep", *timed(lambda: not awake("kite-calls"), "no hold"))

        freeze(True)
        rig.world("text", text="Are you there?")
        check("a text is told", *timed(lambda: any(n["category"] == "im.received" for n in rig.notes()), "the text"))

        from kiteapps import clockdata
        due = time.time() + 4
        os.makedirs(os.path.dirname(CLOCK), exist_ok=True)
        with open(CLOCK, "w", encoding="utf-8") as f:
            json.dump({"alarms": [], "timers": [{"id": "vm", "name": "Tea", "total": 4, "left": 4, "deadline": due, "unit": unit}]}, f)
        check("a timer is set with systemd", clockdata.schedule(unit, due, "timer", "vm", "KiteOS Clock: timer Tea"),
              "WakeSystem=" + systemctl("show", "-p", "WakeSystem", "--value", unit + ".timer"))
        freeze(True)
        ringing, how = timed(lambda: rig.get("Alarm"), "the timer", 45)
        check("it rings", ringing and ringing["title"] == "Tea", "%s; %.1f s late" % (how, time.time() - due))
        where = systemctl("show", "-p", "Slice", "--value", unit + ".service")
        check("... from session.slice, and holds the phone awake", where == "session.slice" and awake("kite-clock"), where)
        shown, how = timed(view, "its window", 60)
        check("... and has its window", shown, how)
        if ringing:
            rig.calls("AlarmAnswer", "(us)", ringing["id"], "dismiss")
            check("it is stopped", *timed(lambda: not rig.get("Alarm") and not awake("kite-clock"), "the end"))
        check("the service is the one from before", pid == systemctl("show", "-p", "MainPID", "--value", "kite-calls"),
              "%d MB left, runs: %s" % (left(), ", ".join(running())))
        with open("/proc/%s/status" % pid, encoding="ascii") as f:
            print("     the service: " + ", ".join(" ".join(line.split()) for line in f if line.startswith(("VmRSS", "VmSwap"))))
    except (GLib.Error, AssertionError, OSError, KeyError) as e:
        check("calls with paused apps ran", False, "%s: %s" % (type(e).__name__, e))
    finally:
        if bad:
            print(subprocess.run("journalctl --user -b -q --no-pager -o short-monotonic -n 60 -u kite-calls -u kite-call-screen -u '%s*'" % unit,
                                 shell=True, stdout=subprocess.PIPE, text=True).stdout)
        if hog is not None:
            hog.kill()
            hog.wait()
        freeze(False)
        for name in (drop + "/test.conf", CLOCK):
            if os.path.exists(name):
                os.unlink(name)
        systemctl("daemon-reload")
        systemctl("stop", "kite-calls.service", "kite-call-screen.service")
        rig.close()


main()
sys.exit(1 if bad else 0)
