"""The lock while the compositor is busy or stands still: tools/local run OUT --lock-busy [quick]

A phone that is asked to lock and does not is open to whoever finds it. So the compositor is stopped (SIGSTOP) before
kite-lock starts and at every moment of its start, for a moment or for longer than anybody waits, or gets hardly any of the
processor; then the lock has to be there soon after it goes on, by itself, and the right PIN has to open it."""
import os
import re
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "fluid"))
sys.path.insert(1, os.path.dirname(HERE))
sys.path.insert(2, HERE)
import film  # noqa: E402
import inside  # noqa: E402
import locks  # noqa: E402

LOCK = "/usr/lib/kite/shell/kite-lock"
SOON = 6                        # s after the compositor goes on that the lock may take on a busy test machine


class Busy:
    def __init__(self, out, check):
        self.out, self.check = out, check
        self.s = s = locks.start()
        s.env["XDG_STATE_HOME"] = s.home + "/.local/state"
        self.number = 0
        app = s.app("kite-mobile-gallery settings", {"KITE_PROBE_TOUCH": ""})      # something to be seen, and not to be
        app.quiet(800)
        s.picture(os.path.join(out, "open.png"))
        self.open = self.size("open.png")

    def size(self, name):
        from PIL import Image
        with Image.open(os.path.join(self.out, name)) as p:
            return p.convert("RGB").resize((90, 185))

    def stop(self):
        os.kill(self.s.wayfire.pid, signal.SIGSTOP)

    def go_on(self):
        os.kill(self.s.wayfire.pid, signal.SIGCONT)

    def ask(self):
        """kite-lock as the power button starts it."""
        return subprocess.Popen(["python3", "-X", "faulthandler", LOCK], env=self.s.env, stdin=subprocess.DEVNULL,
                                stdout=self.s.log, stderr=subprocess.STDOUT, cwd=self.s.home)

    def locked(self):
        """What the lock screen says of itself (its "locked" action)."""
        said = subprocess.run(["gdbus", "call", "--session", "--timeout", "2", "--dest", "org.kiteos.Lock", "--object-path", "/org/kiteos/Lock",
                               "--method", "org.gtk.Actions.Describe", "locked"], env=self.s.env, capture_output=True, text=True)
        return "<true>" in said.stdout

    def stands(self):
        """The screen shows the lock and nothing of the app."""
        from PIL import ImageChops, ImageStat
        name = "now.png"
        self.s.picture(os.path.join(self.out, name))
        other = ImageStat.Stat(ImageChops.difference(self.open, self.size(name)).convert("L")).mean[0]
        return other > 8 and locks.seen(os.path.join(self.out, name), 100, 85, 160, 55)

    def once(self, what, work):
        """WORK() asks for the lock and troubles the compositor -> the kite-locks it started, when it goes on again."""
        self.number += 1
        log = self.s.env["XDG_STATE_HOME"] + "/kite/lock.log"
        before = os.path.getsize(log) if os.path.exists(log) else 0
        began = time.monotonic()
        asked = work()
        since = time.monotonic()
        end = since + SOON
        while time.monotonic() < end and not (self.locked() and self.stands()):
            time.sleep(.1)
        took = time.monotonic() - since
        there = self.locked() and self.stands()
        self.check("%s: locked" % what, there, "%.1f s after it went on, %.1f s after it was asked" % (took, time.monotonic() - began))
        codes = []
        for child in asked:
            try:
                codes.append(child.wait(4))
            except subprocess.TimeoutExpired:
                codes.append(None)
        with open(log, encoding="utf-8", errors="replace") as f:
            f.seek(before if os.path.getsize(log) >= before else 0)
            said = f.read()
        self.check("... and it said so when it was drawn, not before", "covered, drawn" in said, said.strip()[-200:])
        if not there:
            os.replace(os.path.join(self.out, "now.png"), os.path.join(self.out, "bad-%d.png" % self.number))
            self.say()
            return codes
        self.unlock(what)
        return codes

    def say(self):
        try:
            with open(self.s.env["XDG_STATE_HOME"] + "/kite/lock.log", encoding="utf-8", errors="replace") as f:
                print("     lock.log: %s" % " | ".join(line.strip() for line in f.read().splitlines()[-12:]), flush=True)
        except OSError as e:
            print("     lock.log: %s" % e, flush=True)
        print(subprocess.run(["ps", "-eo", "pid,etimes,stat,args"], capture_output=True, text=True).stdout.replace("\n", "\n     ")[:3000], flush=True)

    def broken(self):
        """The phone's page has a fault that comes each time: when it is made, or when somebody wants to type the PIN. It
        locks all the same, and the PIN opens it, on the plain page."""
        path = "/usr/lib/kite/mobile/phonelock/screen.py"   # lay-over.sh has made it ours
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for number, (what, was, now) in enumerate((
                ("the phone's page cannot be made", "        self.login = prompts\n", "        self.login = prompts\n        raise ValueError('made to fail')\n"),
                ("its page for the PIN fails", "            self.card.use(self.card.length)\n", "            raise ValueError('made to fail')\n"))):
            assert text.count(was) == 1, was
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.replace(was, now))
            child = self.ask()
            end = time.monotonic() + 25
            while time.monotonic() < end and not self.locked():
                time.sleep(.2)
            self.check("%s: locked" % what, self.locked())
            if number:
                for _try in range(2):                       # two faults, then the plain one
                    self.s.drag(180, 560, 180, 200, 180)
                    time.sleep(6)
            time.sleep(1)
            self.s.tap(180, 200)
            time.sleep(1.5)
            self.s.picture(os.path.join(self.out, "plain-%d.png" % number))
            self.s.tap(279, 697)                            # its keyboard: by itself on a phone, which has no keys
            time.sleep(1.2)
            self.s.picture(os.path.join(self.out, "plain-%d-keys.png" % number))
            for digit in locks.PIN:
                self.s.key("KEY_" + digit)
                time.sleep(.15)
            self.s.picture(os.path.join(self.out, "plain-%d-typed.png" % number))
            self.s.key("KEY_ENTER")
            end = time.monotonic() + 8
            while time.monotonic() < end and subprocess.run(["pgrep", "-f", "kite-lock --watch"], stdout=subprocess.DEVNULL).returncode == 0:
                time.sleep(.1)
            opened = subprocess.run(["pgrep", "-f", "kite-lock --watch"], stdout=subprocess.DEVNULL).returncode != 0
            self.check("%s: the PIN opens it" % what, opened and child.wait(5) is not None)
            with open(self.s.env["XDG_STATE_HOME"] + "/kite/lock.log", encoding="utf-8", errors="replace") as f:
                self.check("... and it did fail", f.read().count("made to fail") >= 2)
            os.unlink(self.s.env["XDG_STATE_HOME"] + "/kite/lock.log")
            if not opened:
                self.say()
                subprocess.run(["pkill", "-f", "kite-lock"])
                time.sleep(1)
        # the sign-in the same: greetd would start it again and again, and nobody ever got in
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace("        self.login = prompts\n", "        self.login = prompts\n        raise ValueError('made to fail')\n"))
        greetd = locks.Greetd(os.path.join(self.s.dir, "greetd.sock"))
        greetd.start()
        page = self.s.start(["/usr/lib/kite/shell/kite-greeter", "--window"], GREETD_SOCK=os.path.join(self.s.dir, "greetd.sock"))
        time.sleep(8)
        self.check("the sign-in's page cannot be made: it stands", page.poll() is None and greetd.asked[:1] == ["kite"], "%s %s" % (page.poll(), greetd.asked))
        for digit in locks.PIN:
            self.s.key("KEY_" + digit)
            time.sleep(.15)
        self.s.picture(os.path.join(self.out, "plain-sign-in.png"))
        self.s.key("KEY_ENTER")
        end = time.monotonic() + 8
        while greetd.started is None and time.monotonic() < end:
            time.sleep(.1)
        self.check("... and the PIN starts the session", bool(greetd.started), str(greetd.started))
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def unlock(self, what):
        s = self.s
        for _try in range(3):
            s.drag(180, 560, 180, 200, 180)
            time.sleep(.8)
            locks.type_pin(s, locks.PIN)
            end = time.monotonic() + 6
            while time.monotonic() < end and subprocess.run(["pgrep", "-f", "kite-lock --watch"], stdout=subprocess.DEVNULL).returncode == 0:
                time.sleep(.1)
            if subprocess.run(["pgrep", "-f", "kite-lock --watch"], stdout=subprocess.DEVNULL).returncode:
                time.sleep(.6)
                return
        self.check("%s: the PIN opens it" % what, False)
        self.say()


def main():
    out, quick, only, failed = sys.argv[1], "quick" in sys.argv[2:], "broken" in sys.argv[2:], []
    os.makedirs(out, exist_ok=True)

    def check(name, true, more=""):
        print("%s %s %s" % ("ok  " if true else "FAIL", name, more), flush=True)
        if not true:
            failed.append(name)
    b = Busy(out, check)
    try:
        if only:
            b.broken()
            return 1 if failed else 0

        def plain():
            return [b.ask()]
        codes = b.once("nothing the matter", plain)
        check("... and kite-lock says so", codes == [0], str(codes))

        for seconds in ((1.5, 24) if quick else (.4, 1.5, 3, 7, 12, 24)):
            def before():
                b.stop()
                child = b.ask()
                time.sleep(seconds)
                b.go_on()
                return [child]
            codes = b.once("stopped %.1f s, from before it is asked" % seconds, before)
            check("... and kite-lock says so", codes == [0], str(codes))

        for ms in (range(200, 1500, 400) if quick else range(100, 1700, 100)):
            for seconds in ((3,) if quick else (1.2, 3.5)):
                def amid():
                    child = b.ask()
                    time.sleep(ms / 1000)
                    b.stop()
                    time.sleep(seconds)
                    b.go_on()
                    return [child]
                codes = b.once("stopped %.1f s, %d ms after it is asked" % (seconds, ms), amid)
                check("... and kite-lock says so", codes == [0], str(codes))

        def hardly():
            end = film.busy(b.s.wayfire.pid, .12)
            child = b.ask()
            time.sleep(5)
            end()
            return [child]
        codes = b.once("an eighth of the processor for 5 s", hardly)
        check("... and kite-lock says so", codes == [0], str(codes))

        def often():
            b.stop()
            children = []
            for _ in range(4):                  # the button, the idle time and the lid at once, and once more
                children.append(b.ask())
                time.sleep(.7)
            threading.Timer(9, b.go_on).start()
            time.sleep(9.2)
            return children
        codes = b.once("asked four times while it stands still for 12 s", often)
        check("... and all of them say so", codes == [0] * 4, str(codes))

        def killed():
            """The lock screen's own program ends before it has locked: the watcher has to try again."""
            b.stop()
            child = b.ask()
            end = time.monotonic() + 5
            while time.monotonic() < end and subprocess.run(["pkill", "-KILL", "-f", "kite-lock --screen"]).returncode:
                time.sleep(.02)
            time.sleep(.5)
            b.go_on()
            return [child]
        codes = b.once("its lock screen is killed before it could lock", killed)
        check("... and kite-lock says so", codes == [0], str(codes))
        b.broken()
    finally:
        b.go_on()
        log = locks.keep_log(b.s, out, "lock-busy")
        log = re.sub(r"Traceback \(most(?:(?!Traceback).)*?made to fail\n", "", log, flags=re.S)           # (broken() did that)
        check("nothing else went wrong in the lock screen", "Traceback" not in log)
        b.s.close()
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
