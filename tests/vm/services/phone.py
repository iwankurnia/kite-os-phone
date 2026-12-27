"""The phone in QEMU as the tests of tests/vm/services use it: a finger that finds what it presses by its name, the words on
the screen, the machine's own shell for what lies behind them, and the world around it (guest/world.sh)."""
import json
import os
import shlex
import time

HERE = "/usr/share/kite-test/"
SLOW = 2                        # emulated: as phonevm's


class Lost(RuntimeError):
    """What was to be pressed is not there."""


class Phone:
    def __init__(self, vm, r, account, pin):
        self.vm, self.r, self.account, self.pin = vm, r, account, pin
        self.home = "/home/" + account
        self.shots, self.short, self.touched, self.compositor = 0, "", "nothing", 0

    # -- behind the screen
    def run(self, command, timeout=60):
        return self.vm.run(command, timeout)

    def out(self, command, timeout=60):
        return self.vm.run(command, timeout)[1]

    def ok(self, command, timeout=60):
        return self.vm.run(command, timeout)[0] == 0

    def user(self, command):
        """COMMAND as the person, with what the shell gives its apps (DISPLAY, the buses, the compositor)."""
        return "%sas-person.py %s sh -c %s" % (HERE, self.account, shlex.quote(command))

    def world(self, words, timeout=120):
        return self.vm.run("%sworld.sh %s" % (HERE, words), timeout)

    def until(self, command, what, limit=60):
        return self.vm.wait(command, what, limit)

    # -- the screen
    def ask(self, what, words="", timeout=50):
        _code, text = self.vm.run("python3 -S -E %sask.py %s %s %s" % (HERE, self.account, what, shlex.quote(words)), timeout)
        try:
            return json.loads(text.splitlines()[-1])
        except (ValueError, IndexError):
            return {"error": text[-300:]}

    def state(self):
        found = self.ask("state")
        return found if "error" not in found else {}

    def words(self):
        found = self.ask("words")
        return found if isinstance(found, list) else ["(%s)" % found.get("error")]

    def find(self, words, limit=30):
        """(x, y, on) of the control called WORDS, once it is there."""
        end = time.time() + limit * SLOW
        while True:
            found = self.ask("find", words)
            if isinstance(found, list):
                return found
            if time.time() > end:
                self.shot("lost-" + "".join(c if c.isalnum() else "-" for c in words)[:30])
                raise Lost(found.get("error", ""))
            time.sleep(1)

    def tap(self, words, rest=1.0, limit=30, hold=0.15):
        x, y, _on = self.find(words, limit)
        for _again in range(6):                 # a page that slides in, or fills: where it has come to rest
            time.sleep(.5 * SLOW)
            again = self.ask("find", words)
            if not isinstance(again, list) or again[:2] == [x, y]:
                break
            x, y = again[:2]
        self.touched = "%s at %d, %d" % (words, x, y)
        self.vm.touch(x, y, rest * SLOW, hold)

    def tile(self, name, rest=2.0):
        """A tile of Quick settings: its button ("Hotspot, off"), not its name under it, which is no part of it."""
        found = next((c for c in self.ask("controls") if c.lower().startswith(name.lower()) and "," in c), None)
        if found is None:
            raise Lost("no tile called %s: %s" % (name, self.ask("controls")))
        self.tap(found, rest)

    def long(self, words, rest=1.0):
        self.tap(words, rest, hold=1.0 * SLOW)

    def here(self, words, limit=0):
        """Is a control of that name, or are those words, on the screen?"""
        try:
            self.find(words, limit)
            return True
        except Lost:
            return False

    def on(self, words):
        """The state of the switch called WORDS."""
        return self.find(words)[2]

    def type(self, text):
        found = self.ask("type", text)
        if "error" in found:
            raise Lost(found["error"])

    def over(self, now, text):
        """The field that says NOW gets TEXT in its place."""
        self.tap(now, .5)
        self.vm.key("ctrl", "a")                # a keyboard is there (QEMU's), as one by cable
        time.sleep(1)
        found = self.ask("over", text)
        if "error" in found:
            raise Lost(found["error"])

    def pin_asked(self, pin=None, limit=20):
        """The phone's question for the PIN before something is done as root, if one comes."""
        if not self.see("PIN", limit=limit):
            return False
        self.shot("pin-asked")
        self.type(pin or self.pin)
        self.vm.key("ret")
        return True

    def fill(self, field, text, rest=2):          # (the keyboard comes, and the page makes room for it)
        self.tap(field, rest)
        self.type(text)

    def see(self, *any_of, limit=60):
        """Until one of these words can be read somewhere on the screen -> the line that has them, or ""."""
        end = time.time() + limit * SLOW
        while True:
            for line in self.words():
                if any(w.lower() in line.lower() for w in any_of):
                    return line
            if time.time() > end:
                return ""
            time.sleep(1.5)

    def gone(self, words, limit=30):
        end = time.time() + limit * SLOW
        while time.time() < end:
            if not any(words.lower() in line.lower() for line in self.words()):
                return True
            time.sleep(1.5)
        return False

    def shot(self, name):
        self.shots += 1
        self.vm.shot("s%02d-%s" % (self.shots, name), 2, 10)
        if self.short:                          # said once
            return
        for _again in range(4):
            self.short = self.ask("whole")
            if not isinstance(self.short, str) or not self.short:
                self.short = ""
                return
            time.sleep(4)
        self.r.check("the app in front has the whole screen (picture %d)" % self.shots, False, self.short)

    def on_wifi(self):
        """On Harbour, by whatever way: where Wi-Fi is only needed. What the phone sees of it is wifi.py's."""
        said = ""
        for _again in range(5):
            if self.ok("nmcli -t -f NAME,DEVICE,STATE con show --active | grep -q ^Harbour:wlan0:activated"):
                return True
            _code, said = self.run("nmcli --wait 60 con up Harbour 2>/dev/null || { nmcli dev wifi list --rescan yes ifname wlan0 | cut -c1-60; "
                                   "nmcli --wait 60 dev wifi connect Harbour password mapleharbour; }", 150)
            time.sleep(3 * SLOW)
        self.check("the phone is on the Wi-Fi network that this needs", False, said + self.out("nmcli dev; nmcli radio; rfkill; iw dev"))
        return False

    def start_again(self):
        """After something was lost: no question on the screen, no app open, so that what comes next begins where it thinks."""
        if self.here("Cancel"):
            self.tap("Cancel", 2)
        self.go_home()
        self.run(self.user("pkill -KILL -f 'kite-apphost|kite-(settings|files|store|firewall)( |$)'; true"), 20)   # (a paused one hears nothing milder)
        time.sleep(2 * SLOW)

    def remember_compositor(self):
        """The one of this sign-in, which leaves a core when it dies (alive)."""
        self.compositor = self.out("pgrep -u %s -x wayfire" % self.account).split("\n")[0] or "0"
        self.run("sysctl -q -w kernel.core_pattern=/var/tmp/core.%%e fs.suid_dumpable=2; prlimit --core=unlimited --pid %s" % self.compositor)

    def unlock(self):
        """After a sleep: light, a swipe up, the PIN; until the lock screen has gone."""
        locked = "pgrep -u %s -f kite-lock" % self.account
        for _again in range(3):
            if not self.ok(locked):
                return True
            if self.vm.look()[2] <= 1:
                self.vm.key("power")
                time.sleep(3 * SLOW)
            self.vm.drag(180, 560, 180, 200)
            time.sleep(2 * SLOW)
            self.vm.pin(self.pin, (84, 180, 276), (319, 407, 495, 583))
            self.until("! " + locked, "the phone unlocked", 30)
        self.check("the phone is unlocked again", not self.ok(locked), "")
        return False

    def go_home(self):
        self.run(self.user("kite-shell-action home"), 20)
        time.sleep(1.5 * SLOW)

    def back(self, rest=1.5):
        """The Back gesture, from the left edge."""
        self.vm.drag(1, 300, 150, 300, rest)

    def settings(self, page):
        """Settings at PAGE, opened as Start's search opens it."""
        self.open("kite-settings " + page, "kite-settings")

    def files(self, folder=""):
        self.open("kite-files " + (folder and shlex.quote(folder)), "kite-files")

    def open(self, command, app_id, limit=40):
        """An app, or the page of it that COMMAND names, as another part of KiteOS asks for it: open already or not, it comes to the front."""
        self.run(self.user("setsid -f %s >/dev/null 2>&1" % command), 30)
        end = time.time() + limit * SLOW
        while time.time() < end:
            state = self.state()
            if state.get("base") == "app" and state.get("app_id") == app_id and not state.get("panel"):
                time.sleep(1.5 * SLOW)
                return True
            time.sleep(1)
        self.check("%s comes to the front when it is asked for" % command, False, "%s | %s" % (
            {k: v for k, v in state.items() if k in ("base", "app_id", "panel", "tasks")},
            self.out(self.user("kite-wf views; busctl --user --json=short call org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 GetApp s %s" % app_id) +
                     "; pgrep -af 'kite-files|kite-settings|apphost'")))
        return False

    def choose(self, name, folder="Downloads"):
        """A file in the kit's chooser, by its place."""
        for _again in range(3):                 # (the chooser may still be on its way up when it is touched)
            if self.here(name, 4):
                break
            self.tap(folder, 2)
        self.tap(name, 2)
        for button in ("Choose", "Import", "Open"):         # with a button of its own when several may be chosen
            if button in self.ask("controls") and self.here(name):      # (not a row that says "Choose a file")
                self.tap(button, 2)
                break

    # -- what is said about it
    def check(self, what, good, detail=""):
        """As the report's, and a picture with the words on the screen when it is not so."""
        good = self.r.check(what, bool(good), str(detail)[-700:])
        if not good:
            self.shot("not-" + "".join(c if c.isalnum() else "-" for c in what)[:40])
            print("     touched last: " + self.touched, flush=True)
            print("     on the screen: " + " | ".join(self.words())[:900], flush=True)
            print("     said meanwhile:\n" + self.out("journalctl -b --no-pager -q -o short-monotonic --since -2min | grep -vE 'kite-test-shell|became a monitor|Monitoring conn|audit' "
                                                      "| tail -n 22 | cut -c1-260; tail -n 4 %s/.cache/kite/shell.log" % self.home)[-4500:], flush=True)
        return good


def alive(phone):
    """Is the compositor of the sign-in still there? If not, everything that says why, once: no other part has a phone to work with."""
    if phone.ok("kill -0 %s" % phone.compositor):
        return True
    phone.check("the compositor lives", False, "it was process %s" % phone.compositor)
    phone.r.note("The compositor died", phone.out(
        "for f in /var/tmp/core.*; do [ -e $f ] && gdb -nx -batch -ex 'bt 40' -ex 'info sharedlibrary' -ex 'thread apply all bt 12' /usr/bin/wayfire $f 2>&1 | tail -n 200; done", 300))
    phone.r.note("Its own words", phone.out("d={0}/.local/state/kite; for f in $d/wayfire-crash-*.log $d/session.log.old $d/session.log; do [ -e $f ] || continue; echo \"== $f\"; tail -n 90 $f; done".format(phone.home), 60))
    phone.r.note("The journal then", phone.out("journalctl -b --no-pager -o short-monotonic | grep -vE 'supplicant|NetworkManager' | tail -n 160", 60))
    return False


def each(phone, tests):
    """The parts of a group, one after the other: one that is lost does not take the others with it."""
    for test in tests:
        if not alive(phone):
            break
        began = time.time()
        try:
            test(phone)
        except Exception as e:                  # noqa: BLE001
            phone.check(test.__name__.replace("_", " "), False, "%s: %s" % (type(e).__name__, e))
            phone.start_again()
        print("     %s: %d s" % (test.__name__, time.time() - began), flush=True)


def card(vm, folder, name, megabytes):
    """An empty image for a card or a stick."""
    path = os.path.join(folder, name + ".img")
    if os.path.exists(path):
        os.unlink(path)
    with open(path, "wb") as f:
        f.truncate(megabytes << 20)
    return path
