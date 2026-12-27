"""The compositor's death of 27 December 2026, provoked: tools/local run OUT --dies [SEED [ROUNDS]]

It died twice in some 80 sessions of the image's test (52092111093: the first sheet with a field, 52137245690: App Centre left for
Home, Calculator opened a second later), without a trace. Here the real shell, Home, the app host and the small apps run on KiteOS's
own Wayfire, all of it with the address sanitiser (tools/local sanitised makes it; without that Debian's runs, and only a death counts).
A round: an app, Home, another app at any moment around it, now and then Home once more in the middle, a sheet, the keyboard.
The first report of the sanitiser ends it."""
import glob
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
SMALL = ("kite-calc", "kite-clock", "kite-settings", "kite-files", "kite-contacts", "kite-firewall", "kite-drivers", "kite-calendar")
SAN = "/sanitised"
OPEN = """
import sys
from gi.repository import Gio
sys.path.insert(0, "/usr/lib/kite/shell")
from kiteshell import appscope
info = Gio.DesktopAppInfo.new(sys.argv[1])
info.launch([], appscope.launch_context(info))
"""                             # as tests/vm/otherwise.py


def main():
    out, seed = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 1
    rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 40
    os.makedirs(out, exist_ok=True)
    env = {"KITE_APPHOST": "1", "KITE_PROBE_TOUCH": ""}
    import inside
    if os.path.isdir(SAN):
        # of the compositor alone: it takes the variable out again for what it starts, and here it starts nothing
        real = inside.Session.start

        def start(self, command, **more):
            if command[0] == "wayfire":
                more.update(LD_PRELOAD=SAN + "/libasan.so", ASAN_OPTIONS="detect_leaks=0:new_delete_type_mismatch=0:max_free_fill_size=4096:"
                            "free_fill_byte=221:quarantine_size_mb=64:log_path=%s/asan" % out)
            return real(self, command, **more)
        inside.Session.start = start
    import together
    whole = inside.Session.__init__
    inside.Session.__init__ = lambda self, *a, **k: whole(self, *a, **dict(k, env=dict(k.get("env") or {}, **env)))
    rnd, r = random.Random(seed), together.Run(out)
    s = r.s

    def lives():
        return s.wayfire.poll() is None and not glob.glob(out + "/asan.*")

    def state():
        try:
            return s.call("kite-mobile/state")
        except (OSError, ValueError, RuntimeError):
            return {}

    def front(what, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end and lives():
            if state().get("base") == what:
                return True
            time.sleep(.05)
        return False

    def home():
        if lives():
            s.call("kite-mobile/home")

    def launch(app):
        s.start([sys.executable, "-c", OPEN, app + ".desktop"])
    done = 0
    try:
        if os.path.isdir(SAN):
            with open("/proc/%d/maps" % s.wayfire.pid, encoding="utf-8") as f:
                assert "libasan" in f.read(), "the sanitiser is not there"
        for n in range(rounds):
            if rnd.random() < .5:               # a process of their own again, as the first time
                os.system("pkill -KILL -f 'kite-apphost$|kite-store$' 2>/dev/null")
            home()
            time.sleep(rnd.choice((.2, 1)))
            first = "kite-apps" if rnd.random() < .5 else rnd.choice(SMALL)
            launch(first)
            seen = front("app", 25)
            stay = rnd.choice((0, .1, .3, 1, 3))
            time.sleep(stay)
            if rnd.random() < .3 and lives():
                s.ask_keyboard("Show")
                time.sleep(rnd.choice((.05, .3, .8)))
                if rnd.random() < .5:
                    s.ask_keyboard("Hide")
            home()
            pause = rnd.choice((0, .05, .2, .5, 1, 1.5))
            time.sleep(pause)
            then = "kite-calc" if rnd.random() < .4 else rnd.choice(SMALL)
            launch(then)
            if rnd.random() < .4:
                time.sleep(rnd.uniform(.05, 1))
                home()
                time.sleep(rnd.uniform(0, .5))
                launch(then)
            came = front("app", 25)
            time.sleep(rnd.choice((.05, .3, 1)))
            done = n + 1
            print("%3d %s %s, %.1f s, home, %.2f s, %s %s" % (done, first, "there" if seen else "NOT", stay, pause, then, "there" if came else "NOT"), flush=True)
            if not lives():
                break
    finally:
        with open(out + "/log.txt", "w", encoding="utf-8") as f:
            f.write(s.log_text())
        good = lives()
        s.close()
    print("%s %d rounds with seed %d: the compositor %s" % ("ok  " if good else "FAIL", done, seed, "lives" if good else "DIED"))
    for path in glob.glob(out + "/asan.*"):
        with open(path, encoding="utf-8", errors="replace") as f:
            print(f.read()[:9000])
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
