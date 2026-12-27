"""The first start done otherwise, on a copy of the phone's storage (phonevm.py calls it): in German, gone back from the
PIN, the battery taken out in the middle, another name. Then what needs the real system: every app of Start opens, a
printer in the house prints, a card is there by itself, an app is installed from the network, aeroplane mode and back."""
import os
import random
import re
import shlex
import subprocess
import time

ACCOUNT, PIN = "alex", "730518"
SLOW = 2                        # emulated: as phonevm's
APPS = """
from gi.repository import Gio
for a in sorted((a.get_id() for a in Gio.AppInfo.get_all() if a.should_show() and not a.get_id().startswith("yad"))):
    print(a)
"""
OPEN = """
import sys
from gi.repository import Gio
sys.path.insert(0, "/usr/lib/kite/shell")
from kiteshell import appscope
info = Gio.DesktopAppInfo.new(sys.argv[1])
print(info.launch([], appscope.launch_context(info)))
"""
MOUNTS = """
import time
from gi.repository import Gio, GLib
m = Gio.VolumeMonitor.get()
for _i in range(100):
    while GLib.MainContext.default().iteration(False):
        pass
    time.sleep(.02)
for v in m.get_volumes():
    print(v.get_identifier("unix-device"), "mounted" if v.get_mount() else "closed", v.get_name())
"""


def owner(command):
    return ("runuser -u %s -- env HOME=/home/%s XDG_RUNTIME_DIR=/run/user/$(id -u %s) DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u %s)/bus "
            "WAYLAND_DISPLAY=$(ls /run/user/$(id -u %s) | grep -m 1 -x 'wayland-[0-9]') XDG_CURRENT_DESKTOP=KiteOS LANG=de_DE.UTF-8 KITE_SESSION=wayland %s"
            % (ACCOUNT, ACCOUNT, ACCOUNT, ACCOUNT, ACCOUNT, command))


def page(vm):
    _code, text = vm.run("sed -n 's/.*\"page\": \"\\([a-z]*\\)\".*/\\1/p' /var/lib/kite/setup/state.json")
    return text or "hello"


def walk(vm, seen, until, back):
    """From page to page to the page UNTIL. BACK: gone back once from the PIN."""
    named, same, last = "name" in seen, 0, ""
    end = time.time() + 420 * SLOW
    while time.time() < end:
        now = page(vm)
        same = same + 1 if now == last else 0
        if now != last:
            seen.append(now)
        last = now
        if now == until or vm.run("[ ! -e /var/lib/kite/setup/pending ]")[0] == 0:
            return True
        if same > 14:
            raise RuntimeError("stays at " + now)
        if now == "hello":
            if not same:
                time.sleep(3 * SLOW)
                vm.touch(180, 433, 3)               # Deutsch
                vm.shot("20-hello", 2, 12)
            vm.touch(180, 672)
        elif now == "name" and not named:
            named = True
            time.sleep(2 * SLOW)
            vm.touch(180, 491, 2.5 * SLOW)
            vm.type(ACCOUNT)
            vm.type("\n")
        elif now == "pin" and back:
            back = False
            time.sleep(2 * SLOW)
            vm.touch(24, 88)
        elif now == "pin":
            if not same:
                time.sleep(2 * SLOW)
            vm.pin(PIN, (92, 180, 268), (361, 441, 521, 601))
        elif now == "wifi" and same > 2:
            vm.touch(180, 616)
        else:
            vm.touch(180, 672)
        time.sleep(2.5 * SLOW)
    return False


def first_start(vm_class, folder, out, r, sign_in, only=None):
    disk = os.path.join(folder, "otherwise.qcow2")
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b", os.path.join(folder, "disk.img"), disk], check=True)
    try:
        vm = vm_class(folder, out, "otherwise", disk=disk)
        if not r.check("a second new phone starts", vm.wait("pgrep -f /usr/lib/kite/setup/kite-setup$", "the first-start setup", 300)):
            return
        vm.run("modprobe usb-storage; sleep 4; mkfs.exfat -L PHOTOS /dev/sda1; udevadm trigger -s block; udevadm settle", 60)      # a card from a camera
        time.sleep(5 * SLOW)
        seen = []
        walk(vm, seen, "battery", True)
        r.check("gone back from the PIN to the name, and on again", seen.count("name") == 2 and seen.count("pin") == 2 and seen[-1] == "battery", " ".join(seen))
        time.sleep(3 * SLOW)
        vm.touch(180, 556, 3)                       # Often
        vm.shot("21-battery", 2, 12)
        vm.run("sync")
        vm.kill()                                   # the battery is taken out
        vm = vm_class(folder, out, "otherwise-again", disk=disk)
        ok = vm.wait("pgrep -f /usr/lib/kite/setup/kite-setup$", "the first-start setup again", 300)
        time.sleep(6 * SLOW)
        now = page(vm)
        vm.shot("22-after-the-cut", 2, 12)
        code, _text = vm.run("id %s" % ACCOUNT)
        r.check("after a power cut in the middle the first start goes on where it was, with the account", ok and now == "battery" and code == 0, now)
        walk(vm, seen, "none", False)
        r.check("and gets to its end", vm.wait("[ ! -e /var/lib/kite/setup/pending ]", "the end of the first start", 240), " ".join(seen))
        # The PIN was only in the memory: the sign-in asks for it
        if not vm.wait("pgrep -u %s -x wayfire" % ACCOUNT, "Home", 30):
            vm.wait("pgrep -f shell/kite-greeter$", "the login page", 120)
            time.sleep(10 * SLOW)
            vm.shot("23-login", 2, 12)
            vm.touch(180, 60)
            vm.pin(PIN, (84, 180, 276), (319, 407, 495, 583))
        r.check("the PIN from before the cut signs in", vm.wait("pgrep -u %s -f kite-mobile-shell$" % ACCOUNT, "Home", 240))
        sign_in(vm)
        vm.shot("24-home")
        _code, text = vm.run("cat /etc/default/locale; readlink /etc/localtime; cat /etc/default/keyboard | grep LAYOUT; kite-crypt status %s; hostname" % ACCOUNT)
        r.check("language, time zone and encryption are as chosen", "LANG=de_DE.UTF-8" in text and "Europe/Berlin" in text and "encrypted=yes" in text, " ".join(text.split()))
        ok = vm.wait(owner("busctl --user get-property org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 Settings") + " | grep -q '\"checkins\" s \"often\"'",
                     "the check-ins", 90)
        r.check("how often to look for messages, too", ok, vm.run(owner("busctl --user get-property org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 Settings"))[1])
        for part in only or (every_app, printer, card, backup, installing, aeroplane):
            try:
                part(vm, r)
            except Exception as e:                  # noqa: BLE001 - the others still tell something
                r.check(part.__name__, False, "%s: %s" % (type(e).__name__, e))
        x11(vm, r)
        if not only:                            # (the parts by name end programs in the middle of things)
            faults(vm, r)
        vm.off()
    finally:
        if vm_class.running.process.poll() is None:
            vm_class.running.kill()
        os.unlink(disk)


FRONT = "kite-wf call kite-mobile/state"
# What a program that shows no window is doing: each process of the session's apps, stopped or not, in which call of the kernel;
# its Python stacks, where it writes them on SIGUSR2; what kitelife says; calls on the bus that wait.
STUCK = """
date '+%%T'; uptime
cd /sys/fs/cgroup/user.slice/user-$(id -u %(who)s).slice/user@$(id -u %(who)s).service/app.slice
grep -H . */cgroup.freeze */cgroup.events 2>/dev/null | grep -E 'freeze:1|frozen 1'
ps -u %(who)s -o pid,ppid,stat,wchan:24,etimes,cputimes,args --sort=pid | grep -v '[]] *$' | cut -c1-150
"""
STACKS = """
for p in $(pgrep -u %(who)s -f 'kite-apphost$'); do kill -USR2 $p; done; sleep 2
"""


def stuck(vm, r, what):
    """Everything there is to know when a window has not come: asked for before anything is touched."""
    _code, now = vm.run(STUCK % {"who": ACCOUNT}, 60)
    _code, life = vm.run(owner("kite-life status"), 60)
    _code, front = vm.run(owner(FRONT), 30)
    vm.run(STACKS % {"who": ACCOUNT}, 30)
    _code, said = vm.run("journalctl -b --no-pager -q -o short-precise --since -4min | tail -n 120 | cut -c1-240; tail -n 40 /home/%s/.cache/kite/shell.log" % ACCOUNT, 60)
    r.note(what + " did not come", "\n\n".join((now, front[:600], life, said)))


def speed(vm):
    """Seconds this machine needs for a fixed piece of work (1.2 to 2.5 on GitHub's): two kinds of processor run these tests."""
    _code, text = vm.run("python3 -c \"import time; t = time.process_time(); sum(i * i for i in range(3000000)); print('%.1f' % (time.process_time() - t))\"", 60)
    return text


def stays_lit(vm):
    vm.run("systemd-run --quiet --unit=kite-test-lit --uid=%s --setenv=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u %s)/bus python3 -c \""
           "from gi.repository import Gio, GLib; b = Gio.bus_get_sync(Gio.BusType.SESSION, None); b.call_sync('org.kiteos.Power1', '/org/kiteos/Power1', "
           "'org.kiteos.Power1', 'KeepScreenOn', GLib.Variant('(ss)', ('kite-settings', 'A test')), None, 0, -1, None); GLib.MainLoop().run()\"" % (ACCOUNT, ACCOUNT))


def opens(vm, r):
    """Not in the ordinary run (only=opens). Settings from the process it shares with KiteOS's small apps, first time in that process,
    asked for at every moment around the one when that process is paused, ten seconds after its last window has gone."""
    vm.run("cat > /run/open.py <<'E'\n%s\nE" % OPEN)
    stays_lit(vm)
    times = []
    lines, dead = ["the machine's fixed piece of work: %s s" % speed(vm)], 0
    for n in range(16):
        vm.run("pkill -KILL -u %s -f 'kite-apphost$'" % ACCOUNT)
        vm.run(owner("kite-shell-action home"), 20)
        vm.run(owner("python3 /run/open.py kite-calc.desktop"), 40)
        front = owner(FRONT) + " | grep -q '\"base\": *\"app\"'"
        there = vm.wait(front, "the first app", 45)
        time.sleep(2 * SLOW)
        vm.run(owner("kite-shell-action home"), 20)
        began = time.time()
        time.sleep(n % 8 * 1.5)
        vm.run(owner("python3 /run/open.py kite-settings.desktop"), 40)
        asked = time.time()
        ok = vm.wait(front, "Settings, time %d" % (n + 1), 45)
        lines.append("%2d  %s asked %4.1f s after Home, %s %4.1f s later" % (n + 1, "    " if there else "(no Calculator)", asked - began, "there" if ok else "NOT there",
                                                                                                time.time() - asked))
        times.append(time.time() - asked)
        print(lines[-1], flush=True)
        if not ok:
            dead += 1
            if dead < 3:
                stuck(vm, r, "Settings, time %d," % (n + 1))
                vm.shot("26-none-%02d" % (n + 1), 1, 4)
    r.note("Settings, again and again", "\n".join(lines))
    r.check("Settings comes each time", not dead, "%d of 16 did not" % dead)
    # paused halfway it came after all, when its starter had given up after 30 s and asked once more: 44 to 50 s and not 10
    usual = sorted(times)[len(times) // 2]
    r.check("and none takes much longer than the others", max(times) < 2.5 * usual, "%.0f s usually, %.0f s at most" % (usual, max(times)))


# In the session, with its own clock: what every_app did as the compositor died on 27 December (App Centre, Home, a second later
# Calculator), at every moment around it, and with others. Ends as soon as the compositor is another one.
DIES = r"""
import os, random, subprocess, sys, time
sys.path.insert(0, "/usr/lib/kite/shell")
from gi.repository import Gio
from kiteshell import appscope
import json
seed, rounds = int(sys.argv[1]), int(sys.argv[2])
rnd = random.Random(seed)
pid = subprocess.run(["pidof", "-s", "wayfire"], capture_output=True, text=True).stdout.strip()
SMALL = ["kite-calc", "kite-calendar", "kite-clock", "kite-settings", "kite-files", "kite-contacts", "kite-firewall", "kite-drivers"]
said = open("/tmp/dies.log", "w", buffering=1)

def lives():
    return os.path.exists("/proc/%s/exe" % pid) or os.path.isdir("/proc/" + pid)

def call(*words):
    try:
        subprocess.run(words, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    except subprocess.TimeoutExpired:           # (a busy machine: the next round is one all the same)
        print("   %s took over a minute" % " ".join(words)[:60], file=said)

def home():
    call("kite-shell-action", "home")

def launch(app):
    info = Gio.DesktopAppInfo.new(app + ".desktop")
    if info is not None:
        info.launch([], appscope.launch_context(info))

def front(what, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and lives():
        try:
            state = json.loads(subprocess.run(["kite-wf", "call", "kite-mobile/state"], capture_output=True, text=True, timeout=30).stdout or "{}")
        except (ValueError, subprocess.TimeoutExpired):
            state = {}
        if state.get("base") == what:
            return True
        time.sleep(.3)
    return False

first_ever = len(sys.argv) > 3
for n in range(rounds):
    fresh = not first_ever and rnd.random() < .7
    if fresh:                                   # as it was: the first time App Centre and the small apps are opened
        call("busctl", "--user", "call", "org.kiteos.Life1", "/org/kiteos/Life1", "org.kiteos.Life1", "CloseAll")
        time.sleep(1)
        for name in ("kite-apphost$", "kite-store$"):
            call("pkill", "-KILL", "-u", str(os.getuid()), "-f", name)
    home()
    time.sleep(1)
    first = "kite-apps" if rnd.random() < .7 else rnd.choice(SMALL)
    launch(first)
    seen = front("app", 60)
    stay = rnd.choice((0, .3, 1, 3, 6, 12))
    time.sleep(stay)
    home()
    pause = rnd.choice((0, .2, .5, 1, 1, 1.5, 2))
    time.sleep(pause)
    then = "kite-calc" if rnd.random() < .5 else rnd.choice(SMALL)
    launch(then)
    if rnd.random() < .3:                       # Home at the wrong moment
        wrong = rnd.uniform(.2, 2)
        time.sleep(wrong)
        home()
        time.sleep(rnd.uniform(.1, 1))
        launch(then)
    else:
        wrong = 0
    came = front("app", 60)
    time.sleep(rnd.choice((.2, 1, 3)))
    print("%2d %s%s %s, %.1f s, home, %.1f s, %s %s%s" % (n + 1, "fresh " if fresh else "", first, "there" if seen else "NOT", stay, pause, then,
          "there" if came else "NOT", ", home after %.1f" % wrong if wrong else ""), file=said)
    if not lives():
        print("DEAD in round %d" % (n + 1), file=said)
        break
print("(over)", file=said)
"""


def dies(vm, r, seed, _out, rounds=40):
    """Not in the ordinary run (only=dies:SEED): the compositor's death of 27 December, provoked."""
    vm.run("cat > /run/dies.py <<'E'\n%s\nE\nchmod 644 /run/dies.py" % DIES)
    stays_lit(vm)
    vm.run("systemd-run --quiet --unit=kite-test-dies /bin/bash -c %s" % shlex.quote(owner("python3 /run/dies.py %d %d" % (seed, rounds))))
    end, shown = time.time() + 105 * 60, 0
    lines = []
    while time.time() < end:
        time.sleep(15)
        lines = vm.run("cat /tmp/dies.log 2>/dev/null", 20)[1].splitlines()
        for line in lines[shown:]:
            print("     " + line, flush=True)
        shown = max(shown, len(lines))
        # (a machine that is busy answers late or not at all: that is no end)
        if lines and lines[-1] == "(over)" or vm.run("systemctl is-active kite-test-dies", 20)[1].split()[-1:] in (["inactive"], ["failed"]):
            break
    vm.run("systemctl stop kite-test-dies; true")
    done, died = [v for v in lines if v[:2].strip().isdigit()], [v for v in lines if v.startswith("DEAD")]
    said = vm.run("journalctl -b --no-pager -u kite-test-dies | tail -n 40", 60)[1]
    r.note("Seed %d" % seed, "\n".join(lines) + "\n\n" + said)
    if not died and len(done) < rounds:         # not a word about the compositor: the test itself came to nothing
        print(said, flush=True)
    r.check("the provocation made its %d rounds" % rounds, bool(died) or len(done) == rounds, "%d of them" % len(done))
    r.check("%d rounds, and the compositor is the same" % len(done), done and not died, " ".join(died))
    time.sleep(6)                               # (crashes.WATCH writes)


def signs_in(vm, sign_in):
    """From the login page to Home. True when it is there."""
    home = "pgrep -u %s -f kite-mobile-shell$" % ACCOUNT
    if not vm.wait("pgrep -f shell/kite-greeter$", "the login page", 120):
        return False
    time.sleep(8 * SLOW)
    for _again in range(3):
        vm.touch(180, 60)
        vm.pin(PIN, (84, 180, 276), (319, 407, 495, 583))
        if vm.wait(home, "Home", 60):
            if sign_in is not None:
                sign_in(vm)
            return True
    return False


def anew(vm, r, seed, _out):
    """Not in the ordinary run (only=anew:SEED): both deaths of 27 December came within the first minutes of a session. So a new one each
    time: signed in, App Centre as the first app (or a small one), Home, the second; and out again."""
    rnd, end = random.Random(seed), time.time() + 100 * 60
    vm.run("cat > /run/dies.py <<'E'\n%s\nE\nchmod 644 /run/dies.py" % DIES)
    sessions, rounds, wrong = 0, 0, []
    stays_lit(vm)
    while time.time() < end:
        pid = vm.run("pidof -s wayfire")[1].split()[-1:]
        time.sleep(rnd.choice((0, 2, 8, 20, 45)))   # everything of the session is ready, or not yet
        vm.run("rm -f /tmp/dies.log; systemctl reset-failed kite-test-dies 2>/dev/null; systemd-run --quiet --collect --unit=kite-test-dies /bin/bash -c %s"
               % shlex.quote(owner("python3 /run/dies.py %d 2 first" % rnd.randrange(10 ** 6))))
        until, lines = time.time() + 400, []
        while time.time() < until:
            time.sleep(6)
            lines = vm.run("cat /tmp/dies.log 2>/dev/null", 20)[1].splitlines()
            if lines and lines[-1] == "(over)" or vm.run("pidof -s wayfire", 20)[1].split()[-1:] not in (pid, ["wayfire"]):
                break
        now = vm.run("pidof -s wayfire")[1].split()[-1:]
        sessions += 1
        rounds += sum(v[:2].strip().isdigit() for v in lines)
        print("     session %d (%s): %s" % (sessions, " ".join(pid), " / ".join(v.strip() for v in lines if v[:2].strip().isdigit()) or "nothing"), flush=True)
        if now != pid:
            wrong.append("session %d: %s became %s" % (sessions, pid, now))
            break
        vm.run("systemctl stop kite-test-dies 2>/dev/null; touch /run/kite-test-ends; loginctl terminate-user %s" % ACCOUNT, 60)
        if not signs_in(vm, None):
            wrong.append("no sign-in after session %d" % sessions)
            break
        stays_lit(vm)
    r.check("the provocation has made some sessions", sessions >= 8 or bool(wrong), "%d sessions, %d rounds" % (sessions, rounds))
    r.check("%d sessions, %d rounds: the compositor lived in each" % (sessions, rounds), not wrong, "; ".join(wrong))
    time.sleep(6)


def crash_is_kept(vm, r, _seed, out):
    """Not in the ordinary run: that a compositor which dies leaves its trace with us (crashes.py)."""
    import crashes
    stays_lit(vm)
    vm.run(owner("python3 -c 'pass'"))
    vm.run("kill -SEGV $(pidof -s wayfire)")
    end = time.time() + 90
    known = []
    quiet = type("Quiet", (), {"check": lambda *_a: None, "note": lambda _s, title, text: r.note(title, text)})()
    while not known and time.time() < end:
        time.sleep(3)
        known = crashes.look(out, quiet, "being killed on purpose")
    text = known[0] if known else ""
    r.check("a compositor that dies leaves its record", "segmentation fault" in text and "/usr/bin/wayfire + 0x" in text, text[:400])
    r.check("and which memory it was in", re.search(r"the place: 0x[0-9a-f]+ in [0-9a-f]+-[0-9a-f]+ r-xp .*\nthe instruction there: 0x[0-9a-f]{8}", text) is not None, text[:900])
    r.check("the open files, and what each epoll set waits for", "anon_inode:[eventpoll]" in text and
            re.search(r"waits for tfd: +\d+ events: +\w+ +data: +[0-9a-f]+", text) is not None, text[-1500:])
    r.check("with the lines of the source", re.search(r"main\.cpp:\d+", text) is not None, text[:1500])


def every_app(vm, r):
    """Each app that Start shows, opened as Start does: a window, and no exception on the way. In German, where what programs
    say to each other must not be taken for English."""
    vm.run("cat > /run/apps.py <<'E'\n%s\nE\ncat > /run/open.py <<'E'\n%s\nE" % (APPS, OPEN))
    _code, text = vm.run(owner("python3 /run/apps.py"), 60)
    apps = [a for a in text.split() if a.endswith(".desktop")]
    r.note("What Start shows", "\n".join(apps))
    r.check("Notes and the browser are among the apps", {"org.kiteos.Notes.desktop", "org.kiteos.Browser.desktop"} <= set(apps), " ".join(apps))
    stays_lit(vm)
    dead, took = [], ["the machine's fixed piece of work: %s s" % speed(vm)]
    for app in apps:
        vm.run(owner("kite-shell-action home"), 20)
        time.sleep(1)
        vm.run(owner("python3 /run/open.py " + app), 40)
        asked = time.time()
        there = vm.wait(owner("kite-wf call kite-mobile/state") + " | grep -q '\"base\": *\"app\"'", app, 45)
        took.append("%5.1f s  %s" % (time.time() - asked, app))
        if there:
            time.sleep(3 * SLOW)
            vm.shot("25-" + app[:-8], 2, 10)
        else:
            dead.append(app)
            stuck(vm, r, app)
            vm.shot("25-none-" + app[:-8], 1, 4)
    r.note("How long each app took to its window", "\n".join(took))
    r.check("every app of Start opens", apps and not dead, " ".join(dead) or "%d of them" % len(apps))
    vm.run(owner("kite-shell-action home"), 20)
    vm.run(owner("busctl --user call org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 CloseAll"), 30)
    vm.run("systemctl stop kite-test-lit")


def printer(vm, r):
    """CUPS's own printer in software, announced in the network as a real one is, and what the share sheet does with it."""
    vm.run("mkdir -p /run/paper && chmod 777 /run/paper; systemd-run -p Restart=on-failure -p RestartSec=5 --quiet --unit=kite-test-printer ippeveprinter -d /run/paper -k "
           "-f application/pdf,image/jpeg,image/pwg-raster 'Hall printer'")
    ok = vm.wait(owner("lpstat -e") + " | grep -q Hall", "the printer in the network", 60)
    _code, text = vm.run(owner("lpstat -e") + "; systemctl is-active cups avahi-daemon; journalctl -b --no-pager -u kite-test-printer | tail -n 5", 60)
    r.check("a printer in the house is found by itself", ok, text)
    vm.run("printf 'A letter\\n' > /home/%s/letter.txt; chown %s: /home/%s/letter.txt" % (ACCOUNT, ACCOUNT, ACCOUNT))
    code, text = vm.run(owner("lp -d \"$(%s | grep -m 1 Hall)\" -- /home/%s/letter.txt" % (owner("lpstat -e"), ACCOUNT)), 60)
    ok = vm.wait("ls -A /run/paper | grep -q .", "the paper", 120)
    r.check("and prints a letter", code == 0 and ok, text + " " + vm.run("ls -l /run/paper; lpstat -W all -o; tail -n 5 /var/log/cups/error_log", 30)[1][-600:])
    vm.run("systemctl stop kite-test-printer")


def card(vm, r):
    vm.run("cat > /run/mounts.py <<'E'\n%s\nE" % MOUNTS)
    _code, text = vm.run(owner("python3 /run/mounts.py"), 60)
    lines = text.splitlines()
    r.check("a memory card opens by itself", any("/dev/sd" in v and " mounted " in v for v in lines), text)
    r.check("and none of the phone's own partitions", not any("/dev/vd" in v and " mounted " in v for v in lines), text)


def backup(vm, r):
    """Settings > Backup's engine, onto that card, as "Back up now" starts it."""
    home = "/home/" + ACCOUNT
    vm.run("d=$(findmnt -rno SOURCE,TARGET | grep '^/dev/sd' | head -n 1 | cut -d' ' -f1); mkdir -p %s/.config/kite; "
           "printf '{\"uuid\": \"%%s\", \"subpath\": \"\", \"label\": \"Card\", \"auto\": false}\\n' \"$(blkid -s UUID -o value $d)\" > %s/.config/kite/backup.json; "
           "printf 'the letter\\n' > %s/kept.txt; chown %s: %s/.config/kite/backup.json %s/kept.txt" % (home, home, home, ACCOUNT, home, home))
    code, text = vm.run(owner("/usr/lib/kite/kite-backup run"), 300)
    found = vm.run("find $(findmnt -rno TARGET,SOURCE | grep '/dev/sd' | cut -d' ' -f1 | head -n 1) -name kept.txt | xargs -d '\\n' cat")[1]
    r.check("a backup onto the card has the person's files", code == 0 and "the letter" in found, "%d %s; %s" % (code, text[-300:], found[-200:]))


def installing(vm, r):
    """As App Centre's helper does it; the question for the PIN is tested elsewhere."""
    code, text = vm.run("kite-storage refresh", 300)
    r.check("App Centre's lists come from the network", code == 0, text[-300:])
    code, text = vm.run("kite-storage install sl 2>&1", 300)
    ok = vm.run("test -x /usr/games/sl")[0] == 0
    r.check("an app is installed", code == 0 and ok, text[-300:])
    code, text = vm.run("kite-storage remove sl 2>&1", 200)
    r.check("and uninstalled", vm.run("test -x /usr/games/sl")[0] != 0, text[-300:])
    code, text = vm.run("NO_COLOR=1 flatpak remotes --columns=name,url; flatpak remote-ls --app flathub --columns=application | wc -l", 300)
    r.check("Flathub answers", code == 0 and "flathub" in text and int(text.split()[-1]) > 1000, text[-200:])


def aeroplane(vm, r):
    look = "nmcli -c no -t -f WIFI,WWAN radio; rfkill -n -r -o TYPE,SOFT 2>/dev/null; cat /home/%s/.config/kite/*flight* 2>/dev/null; true" % ACCOUNT
    before = vm.run(look)[1]
    vm.run(owner("kite-shell-action flight-mode"), 30)
    time.sleep(6 * SLOW)
    there = vm.run(look)[1]
    vm.run(owner("kite-shell-action flight-mode"), 30)
    time.sleep(6 * SLOW)
    after = vm.run(look)[1]
    r.check("aeroplane mode switches the radios off, and on again", there.startswith("disabled:disabled") and
            after.splitlines()[:1] == before.splitlines()[:1], "%s | %s | %s" % tuple(" ".join(t.split()) for t in (before, there, after)))


def x11(vm, r):
    """How often Xwayland came and went in this session: the compositor died of its end (docs/OPEN.md). A run in which it never
    ended says nothing about that."""
    _code, text = vm.run("grep -h 'xwayland/server.c' /home/%s/.local/state/kite/session.log" % ACCOUNT, 30)
    said = "Xwayland was started %d times and ended %d times in this session" % (text.count("Starting Xwayland"), text.count("Restarting Xwayland"))
    print("     " + said, flush=True)
    r.note(said, text)


def faults(vm, r):
    _code, text = vm.run("cat /home/%s/.cache/kite/shell.log /home/%s/.local/state/kite/session.log; journalctl -b --no-pager -o cat _UID=$(id -u %s)" % (
        ACCOUNT, ACCOUNT, ACCOUNT), 60)
    lines = text.splitlines()
    found = [i for i, v in enumerate(lines) if "Traceback (most recent call last)" in v]
    r.check("no program had an exception", not found, "%d" % len(found))
    if found:
        r.note("Exceptions", "\n----\n".join("\n".join(lines[max(0, i - 2):i + 24]) for i in found[:12]))
