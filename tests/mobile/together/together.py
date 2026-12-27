#!/usr/bin/python3
"""The phone's shell and the compositor's plug-in together, in a headless
Wayfire: a finger opens and closes everything, a picture after each step, and
what must be true is checked (state of the compositor, not pixels). At the end:
memory of the shell with everything ready, and its wake-ups while nothing happens.

    together.py OUT [again]"""
import os
import re
import signal
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, "/usr/lib/kite/mobile/kitemobile")
sys.path.insert(1, HERE)
import inside  # noqa: E402
import keymodel as K  # noqa: E402

W, H = 360, 740
failed = []


class Run:
    def __init__(self, out, stop=0):
        self.out = out
        self.s = inside.Session()
        self.s.settings("light", 1.0)
        self.number = 0
        self.names = []
        env = {"KITE_DEMO_STOP": "%d:%d" % (self.s.wayfire.pid, stop)} if stop else {}
        self.shell = self.s.start(["python3", "/repo/tests/mobile/shell/demo.py", "together"], KITE_KEYBOARD_LOG="1", **env,
                                  **({"WAYLAND_DEBUG": "client"} if os.environ.get("KITE_DEBUG") else {}))
        self.s.wait(lambda: "demo: ready" in self.s.log_text(), 120 if stop else 30, "the shell did not come up")
        self.s.wait(lambda: self.s.ask_keyboard("org.freedesktop.DBus.Peer.Ping") == 0, 20, "the shell did not start the keyboard")
        time.sleep(1.2)

    def shot(self, name):
        self.number += 1
        file = "%02d-%s" % (self.number, name)
        self.s.picture(os.path.join(self.out, file + ".png"))
        self.names.append(file)

    def state(self):
        return self.s.call("kite-mobile/state")

    def there(self, name):
        """A surface of the shell with this name is on the screen."""
        return any(v.get("app-id") == name and v.get("mapped") for v in self.s.call("window-rules/list-views"))

    def check(self, name, true, more=""):
        print("%s %s %s" % ("ok  " if true else "FAIL", name, more), flush=True)
        if not true:
            failed.append(name)

    def action(self, name):
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.kiteos.Shell", "--object-path", "/org/kiteos/Shell",
                        "--method", "org.gtk.Actions.Activate", name, "[]", "{}"], env=self.s.env, stdout=subprocess.DEVNULL)

    def note(self, app, title, body, urgency=1):
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                        "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.Notify", app, "0", "", title,
                        body, "['default', '', 'inline-reply', 'Reply']", "{'x-kite-lasting': <true>, 'desktop-entry': <'%s'>, 'urgency': <byte %d>}" % (
                            app.lower(), urgency), "int32 -1"], env=self.s.env, stdout=subprocess.DEVNULL)

    def type(self, words, purpose=K.NORMAL):
        """WORDS on the keyboard on the screen, with a finger."""
        top = self.s.keyboard_top()
        for c in words:
            for line in K.places(K.layout(K.first_page(purpose), purpose), W):
                for key, x, y, w, h in line:
                    if key.kind == K.CHAR and key.text == c:
                        self.s.tap(x + w / 2, top + y + h / 2)
            time.sleep(.15)

    def pid(self):
        return self.shell.pid

    def maps(self):
        """What the memory is, the largest first (Pss in MB)."""
        sizes, name = {}, ""
        with open("/proc/%d/smaps" % self.pid(), encoding="utf-8") as f:
            for line in f:
                head = re.match(r"[0-9a-f]+-[0-9a-f]+ \S+ \S+ \S+ \d+\s*(.*)", line)
                if head:
                    name = re.sub(r"[0-9a-f-]{8,}|\d{4,}", "*", head.group(1)) or "anonymous"
                elif line.startswith("Pss:"):
                    sizes[name] = sizes.get(name, 0) + int(line.split()[1])
        return ", ".join("%s %.1f" % (os.path.basename(k), v / 1024) for k, v in
                         sorted(sizes.items(), key=lambda p: -p[1])[:22])

    def threads(self):
        found = {}
        for task in os.listdir("/proc/%d/task" % self.pid()):
            with open("/proc/%d/task/%s/status" % (self.pid(), task), encoding="ascii") as f:
                text = f.read()
            found[re.search(r"^Name:\s+(.*)", text, re.M).group(1) + " " + task] = int(
                re.search(r"^voluntary_ctxt_switches:\s+(\d+)", text, re.M).group(1))
        return found

    def wakes(self):
        total = 0
        for task in os.listdir("/proc/%d/task" % self.pid()):
            with open("/proc/%d/task/%s/status" % (self.pid(), task), encoding="ascii") as f:
                total += int(re.search(r"^voluntary_ctxt_switches:\s+(\d+)", f.read(), re.M).group(1))
        return total

    def memory(self):
        with open("/proc/%d/smaps_rollup" % self.pid(), encoding="ascii") as f:
            return {k: int(v) // 1024 for k, v in re.findall(r"^(Rss|Pss|Private_Dirty|Private_Clean|Shared_Clean|Pss_Shmem|Pss_Anon):"
                                                             r"\s+(\d+) kB", f.read(), re.M)}


def go(r):
    s = r.s
    r.shot("home")
    st = r.state()
    r.check("Home is in front", st["base"] == "home", str(st))
    print("memory with everything ready:", r.memory(), flush=True)
    print("made of:", r.maps(), flush=True)

    s.tap(48, 540)                              # the first tile: the test app
    time.sleep(.25)
    r.shot("opening")
    s.wait(lambda: r.state()["base"] == "app" and any(t["view"] for t in r.state()["tasks"]), 15, "the app did not open")
    time.sleep(1.5)
    r.shot("app")

    s.touch(180, 736)                           # half way up: the app is a card under the finger
    for i in range(20):
        s.touch(180, 736 - i * 12)
        time.sleep(.008)
    r.shot("app-held")
    for i in range(10):
        s.touch(180, 496 - i * 24)
        time.sleep(.008)
    s.lift()
    time.sleep(.9)
    r.shot("home-again")
    r.check("a throw up leads Home", r.state()["base"] == "home", r.state()["base"])

    s.drag(180, 736, 180, 300, 160)
    time.sleep(.9)
    r.shot("start")
    r.check("from Home up: Start", r.state()["panel"] == "start", r.state()["panel"])
    s.drag(180, 500, 180, 250, 250)
    time.sleep(1.2)
    r.shot("start-scrolled")
    s.drag(2, 400, 120, 402, 160)
    time.sleep(.9)
    r.check("Back closes Start", r.state()["panel"] == "", r.state()["panel"])

    s.drag(180, 736, 180, 300, 160)             # the search field, with the shell's keyboard
    time.sleep(.5)
    s.caught_up()                               # in software the tap else waits behind the last frames, and is a long press
    s.tap(180, 619)
    time.sleep(1.2)
    r.shot("search-keyboard")
    r.check("a tap into Start's search opens the keyboard", bool(s.keyboard_top()), str(r.state()))
    if s.keyboard_top():
        r.type("cal")
        time.sleep(.6)
        r.shot("search-typed")
    s.drag(2, 200, 120, 202, 160)
    time.sleep(.9)
    r.check("Back closes the keyboard first", not s.keyboard_top() and r.state()["panel"] == "start", str(r.state()))
    s.drag(2, 200, 120, 202, 160)
    time.sleep(.9)
    if r.state()["panel"] == "start":           # what was typed goes first
        s.drag(2, 200, 120, 202, 160)
        time.sleep(.9)
    r.check("then Start", r.state()["panel"] == "", r.state()["panel"])
    r.action("demo-password")
    time.sleep(1.6)
    r.shot("password")
    r.check("the password question brings the keyboard", bool(s.keyboard_top()), str(r.state()))
    if s.keyboard_top():
        r.type("20411", K.PIN)          # the account here has a PIN: the number pad
        time.sleep(.4)
        r.shot("password-typed")
    r.check("the number pad types into it", "demo: 5 digits" in s.log_text())
    s.start(["kite-calc"])                      # an app that opens behind the question does not take the words from it
    s.wait(lambda: any(t["app_id"] == "kite-calc" and t["view"] for t in r.state()["tasks"]), 20, "the calculator did not open")
    time.sleep(1.5)
    s.caught_up()
    r.shot("password-over-new-app")
    r.check("the keyboard is still up", bool(s.keyboard_top()), str(r.state()))
    if s.keyboard_top():
        r.type("8", K.PIN)
        time.sleep(.4)
    r.check("and types into the question", "demo: 6 digits" in s.log_text())
    s.drag(80, 4, 80, 420, 200)
    time.sleep(.8)
    r.check("no shade comes over a question", r.state()["panel"] == "", r.state()["panel"])
    s.drag(2, 200, 120, 202, 160)
    time.sleep(.8)
    r.check("Back closes the keyboard, not the question", s.keyboard_top() is None and r.there("kite-dialog"))
    s.drag(2, 200, 120, 202, 160)
    time.sleep(.8)
    r.shot("password-gone")
    r.check("the next Back the question", not r.there("kite-dialog"))

    s.touch(80, 4)
    for i in range(24):
        s.touch(80, 4 + i * 14)
        time.sleep(.008)
    r.shot("shade-held")
    for i in range(10):
        s.touch(80, 340 + i * 20)
        time.sleep(.008)
    s.lift()
    time.sleep(.9)
    r.shot("shade")
    r.check("down on the left: notifications", r.state()["panel"] == "shade_left", r.state()["panel"])
    s.drag(180, 700, 180, 200, 160)
    time.sleep(.9)
    s.drag(2, 400, 120, 402, 160)
    time.sleep(.8)
    r.check("and away again", r.state()["panel"] == "", r.state()["panel"])

    s.drag(280, 4, 280, 420, 200)
    time.sleep(.9)
    r.shot("quick")
    r.check("down on the right: Quick settings", r.state()["panel"] == "shade_right", r.state()["panel"])
    s.tap(146, 210)                             # the second half of the Wi-Fi tile
    time.sleep(.9)
    r.shot("quick-wifi")
    s.drag(2, 400, 120, 402, 160)
    time.sleep(.9)
    r.shot("quick-after-back")
    r.action("home")
    time.sleep(.8)
    r.check("Home closes every panel", r.state()["panel"] == "" and r.state()["base"] == "home", str(r.state()))

    s.tap(48, 540)
    time.sleep(1.2)
    r.check("the app is still there", r.state()["base"] == "app", r.state()["base"])
    with open(s.home + "/.config/kite/shell.ini", "a", encoding="utf-8") as f:
        f.write("osk_auto = false\n")           # "Open it by itself" off: the button on the gesture bar
    time.sleep(.8)
    r.shot("keyboard-button")
    s.tap(336, 730)
    time.sleep(1)
    r.shot("keyboard-by-button")
    r.check("the gesture bar's button opens the keyboard", bool(s.keyboard_top()), str(r.state()))
    s.drag(2, 200, 120, 202, 160)
    time.sleep(.8)
    r.note("WhatsApp", "Rina", "Are we still on for lunch?")
    time.sleep(.7)
    r.shot("heads-up")
    r.action("volume-up")
    time.sleep(.6)
    r.shot("volume")
    time.sleep(3.5)
    r.action("task-view")
    time.sleep(1.0)
    r.shot("task-view")
    r.check("Task view", r.state()["base"] == "tasks", r.state()["base"])
    r.action("home")
    time.sleep(.9)
    r.action("power-menu")
    time.sleep(.7)
    r.shot("power-menu")
    r.check("the power menu", r.there("kite-power-menu"))
    s.drag(2, 400, 120, 402, 160)
    time.sleep(.7)
    r.shot("power-menu-gone")
    r.check("Back closes the power menu", not r.there("kite-power-menu"))
    r.action("power-menu")
    time.sleep(.7)
    s.drag(180, 736, 180, 400, 160)
    time.sleep(.8)
    r.check("a swipe up too, and Start stays away", not r.there("kite-power-menu") and r.state()["panel"] == "", str(r.state()))

    asked_again(r)
    safety(r)
    s.touch(180, 330)                           # a long press on the wallpaper
    time.sleep(.75)
    s.lift()
    time.sleep(.5)
    r.shot("edit")
    r.action("home")
    time.sleep(.6)

    began = time.monotonic()                    # a flood: the shell must answer
    for i in range(200):
        r.note("Mail", "Message %d" % i, "The %dth message of today" % i) if i % 20 == 0 else None
    script = ("import gi\nfrom gi.repository import Gio, GLib\nb=Gio.bus_get_sync(Gio.BusType.SESSION,None)\n"
              "for i in range(200):\n b.call_sync('org.freedesktop.Notifications','/org/freedesktop/Notifications',"
              "'org.freedesktop.Notifications','Notify',GLib.Variant('(susssasa{sv}i)',('App %d'%(i%30),0,'','Message %d'%i,"
              "'Words of the message',['default',''],{},-1)),None,0,20000,None)\n")
    subprocess.run(["python3", "-c", script], env=s.env, check=True)
    print("200 notifications taken in %.1f s" % (time.monotonic() - began), flush=True)
    time.sleep(1)
    s.drag(80, 4, 80, 420, 200)
    time.sleep(1.2)
    r.shot("shade-200")
    r.action("home")
    time.sleep(6)
    print("memory after 200 notifications:", r.memory(), flush=True)
    print("made of:", r.maps(), flush=True)
    before, threads = r.wakes(), r.threads()
    os.kill(r.pid(), signal.SIGUSR1)            # the demo starts to count what its main loop calls
    time.sleep(20)
    wakes = r.wakes() - before
    print("wake-ups in 20 s with nothing happening:", wakes, flush=True)
    print("by thread:", {k: v - threads.get(k, 0) for k, v in r.threads().items() if v != threads.get(k, 0)}, flush=True)
    os.kill(r.pid(), signal.SIGUSR2)
    time.sleep(.5)
    print("\n".join(line for line in s.log_text().splitlines() if line.startswith("called:")), flush=True)
    r.check("nothing wakes it", wakes < 20, str(wakes))
    if wakes >= 20:
        try:
            seen = subprocess.run(["timeout", "6", "strace", "-f", "-r", "-yy", "-s", "160", "-p", str(r.pid())], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE, text=True, env=dict(s.env, LD_PRELOAD="")).stderr
            print("what it does in six seconds:\n" + "\n".join(v[:300] for v in seen.splitlines()[:70]), flush=True)
        except OSError as e:
            print("no strace:", e)
    r.check("the shell still runs", r.shell.poll() is None)
    r.check("under 120 MB", r.memory()["Pss"] < 120, str(r.memory()))
    r.shell.kill()                              # a crash: the next shell starts a keyboard of its own
    try:
        s.wait(lambda: s.ask_keyboard("org.freedesktop.DBus.Peer.Ping") != 0, 4, "")
        gone = True
    except RuntimeError:
        gone = False
    r.check("the keyboard ends with a shell that crashed", gone)
    r.check("and the compositor goes on", r.state()["base"] == "home", str(r.state()))


def busy_start(out, seconds):
    """The compositor stands still for SECONDS each time a part of the shell asks it something for the first time: nothing may
    be missing afterwards (docs/FUNCTIONS.md)."""
    before = os.environ.get("KITE_DEMO_SERVICES")
    os.environ["KITE_DEMO_SERVICES"] = "power hang stickykeys"
    r = Run(out, stop=seconds)
    name = "after a start with a compositor that stood still for %d s at each question: " % seconds
    s = r.s
    try:
        def parts():
            r.action("demo-parts")
            time.sleep(.3)
            found = re.findall(r"demo: (power .*)", s.log_text())
            return found[-1] if found else ""
        try:
            s.wait(lambda: "False" not in (parts() or "False"), 90, "")
        except RuntimeError:
            pass
        r.check(name + "power key, hung apps, sticky keys, gestures", parts() == "power True, hang True, sticky True, gestures True", parts())
        r.check(name + "it stood still", s.log_text().count("the compositor stops as") >= 4, str(re.findall("stops as (.*) asks", s.log_text())))
        r.action("task-view")
        time.sleep(1.5)
        r.check(name + "Task view by order", r.state()["base"] == "tasks", r.state()["base"])
        r.action("home")
        time.sleep(1)
        s.tap(48, 540)
        time.sleep(2.5)
        r.check(name + "an app out of its icon", r.state()["base"] == "app", r.state()["base"])
        s.touch(180, 736)
        for i in range(36):
            s.touch(180, 736 - i * 8)
            time.sleep(.012)
        for _i in range(12):
            s.touch(180, 448)
            time.sleep(.03)
        s.lift()
        time.sleep(1.2)
        r.check(name + "Task view by a finger", r.state()["base"] == "tasks", r.state()["base"])
        r.action("home")
        time.sleep(1)
        r.check(name + "Home, and never by the way without the plug-in", r.state()["base"] == "home" and "No such method" not in s.log_text())
        import power
        button = power.Button(r)
        button.press()
        r.check(name + "the power key darkens the screen", button.until(True, 6) is not None)
        r.check(name + "and locks", s.wait(lambda: subprocess.run(["pgrep", "-f", "kite-lock"], stdout=subprocess.DEVNULL).returncode == 0, 6, "") or False)
    except RuntimeError as e:
        r.check(name + "%s" % e, False, s.log_text()[-600:])
    finally:
        s.close()
        subprocess.run(["pkill", "-f", "kite-lock"], check=False)
        if before is None:
            os.environ.pop("KITE_DEMO_SERVICES", None)
        else:
            os.environ["KITE_DEMO_SERVICES"] = before


def asked_again(r):
    """An app that is open behind Home and is asked for once more from somewhere else (a notification of a service, a link):
    it comes to the front, with the page that was asked for. Nobody gives the second process a token of the first touch."""
    s = r.s

    def front():
        state = r.state()
        return state["app_id"] if state["base"] == "app" else state["base"]
    for command, app_id in ((["kite-calc"], "kite-calc"), (["kite-settings", "about"], "kite-settings"), (["kite-files"], "kite-files")):
        for time_ in ("opens", "comes forward when it is asked for again"):
            r.action("home")
            time.sleep(1)
            s.caught_up()
            s.start(command, DISPLAY="", XDG_ACTIVATION_TOKEN="", DESKTOP_STARTUP_ID="")
            try:
                s.wait(lambda: front() == app_id, 15, "")
                there = True
            except RuntimeError:
                there = False
            r.check("%s %s" % (app_id, time_), there, front())
            time.sleep(1)
    r.action("home")
    time.sleep(.8)


def safety(r):
    """"Hold Power and Volume up for 4 seconds", says the power menu, "even when the phone does not answer": the shell stands still here."""
    s = r.s

    def keys(down, *names):
        for name in names:
            s.call("stipc/feed_key", key=name, state=down)
    keys(True, "KEY_POWER", "KEY_VOLUMEUP")
    time.sleep(2)
    keys(False, "KEY_VOLUMEUP", "KEY_POWER")
    os.kill(r.pid(), signal.SIGSTOP)
    try:
        time.sleep(3)
        r.check("two seconds are no four", not r.there("kite-safety"))
        keys(True, "KEY_POWER", "KEY_VOLUMEUP")
        time.sleep(4.3)
        try:
            s.wait(lambda: r.there("kite-safety"), 8, "")
            came = True
        except RuntimeError:
            came = False
        keys(False, "KEY_VOLUMEUP", "KEY_POWER")
        time.sleep(1)
        r.shot("safety")
        r.check("Power and Volume up open the safety options, without the shell", came)
        if came:
            s.tap(180, 652)                     # Cancel
            time.sleep(1)
            r.check("and Cancel closes them", not r.there("kite-safety"))
    finally:
        os.kill(r.pid(), signal.SIGCONT)
    time.sleep(1)
    r.action("home")
    time.sleep(.8)


def real(out):
    """The shell as a phone starts it, with all of KiteOS's services: none may
    be left out for a reason of ours (there is no battery, Wi-Fi or sound here)."""
    s = inside.Session()
    s.settings("light", 1.0)
    s.env["KITE_SHELL_DEBUG"] = "1"
    shell = s.start(["python3", "/repo/tests/mobile/shell/demo.py", "real"])
    try:
        s.wait(lambda: "demo: ready" in s.log_text(), 40, "the shell with its services did not come up")
        time.sleep(3)
        s.picture(os.path.join(out, "real.png"))
        if shell.poll() is not None:
            failed.append("the shell with its services ended")
    except Exception as e:
        failed.append("real: %s" % e)
    text = s.log_text()
    with open(os.path.join(out, "real.txt"), "w", encoding="utf-8") as f:
        f.write(text)
    lines = [v for v in text.splitlines() if "kite-shell" in v or "left out" in v or "ready after" in v or "Home after" in v]
    print("with all services:", "\n".join(lines[:40]), flush=True)
    # (the test's container has no file indexer; the image has)
    if "Traceback" in text or [v for v in text.splitlines() if "left out" in v and "indexer: not installed" not in v]:
        failed.append("a service was left out")
        print("FAIL a service was left out", flush=True)
    s.close()


def main():
    out = os.path.abspath(sys.argv[1])
    r = Run(out)
    if sys.argv[2:] == ["again"]:               # this part alone
        asked_again(r)
        r.s.close()
        for seconds in (4, 10):
            busy_start(out, seconds)
        return 1 if failed else 0
    try:
        go(r)
        import power
        button = power.Button(r)                # all of its states: tools/local run OUT --power
        button.many("the power key", 3)
    except Exception as e:
        failed.append("%s: %s" % (type(e).__name__, e))
        print("FAIL", failed[-1], flush=True)
        try:
            r.shot("failed")
        except Exception:
            pass
    text = "\n".join(line for line in r.s.log_text().splitlines() if "text_input" in line or not re.match(r"\[[ \d.:]+\]", line))
    with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
        f.write(text)
    print("\n".join(line for line in text.splitlines() if "kite-mobile-keyboard" in line or "text_input" in line)[:30000])
    bad = [line for line in text.splitlines() if re.search(r"Traceback|Error|CRITICAL|Gtk-WARNING|left out", line)]
    print("\n".join(bad[:40]))
    from PIL import Image
    pictures = [Image.open(os.path.join(out, n + ".png")).convert("RGB").resize((270, 555)) for n in r.names]
    columns = 7
    rows = (len(pictures) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * 278, rows * 563), (255, 0, 160))
    for i, picture in enumerate(pictures):
        sheet.paste(picture, ((i % columns) * 278, (i // columns) * 563))
    sheet.save(os.path.join(out, "sheet.webp"), quality=88)
    r.s.close()
    for seconds in (4, 10):
        busy_start(out, seconds)
    real(out)
    import locks
    locks.both(out, r.check)
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
