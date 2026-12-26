#!/usr/bin/python3
"""The power key and the dark screen: tools/local run OUT --power [TIMES].
Whatever else is going on or has crashed, one press on a dark screen lights it within 300 ms, by the compositor alone if
need be, and it stays lit; a press on a lit one darkens it, and it stays dark. In every state the screen is dark
for either reason: switched off (as the button does), or the idle timer."""
import os
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(1, HERE)
sys.path.insert(2, "/repo/kiteos/src/tests/calls")
import together  # noqa: E402

os.environ["KITE_DEMO_SERVICES"] = "power"      # the shell listens to the button, as on a phone
SOON = 300                      # ms


class Button:
    def __init__(self, run):
        self.run, self.s = run, run.s
        self.config = os.path.join(self.s.dir, "wayfire.ini")
        with open(self.config, encoding="utf-8") as f:
            self.settings = f.read()

    def dark(self):
        return self.s.call("kite-power-key/state")["screen_off"]

    def idle(self, seconds):
        with open(self.config, "w", encoding="utf-8") as f:
            f.write(self.settings + "\n[idle]\ndpms_timeout = %d\nscreensaver_timeout = -1\n" % seconds)

    def darken(self, how):
        if how == "switched off":
            self.s.call("kite-power-key/screen-off")
            time.sleep(.35)                     # its grace: a finger that comes off the button
        else:
            self.s.wait(self.dark, 8, "it does not go dark by itself")
            time.sleep(.2)
        if not self.dark():
            raise RuntimeError("not dark before the press")

    def press(self):
        self.s.call("stipc/feed_key", key="KEY_POWER", state=True)
        time.sleep(.09)
        self.s.call("stipc/feed_key", key="KEY_POWER", state=False)

    def until(self, wanted, limit):
        began = time.monotonic()
        while time.monotonic() - began < limit:
            if self.dark() == wanted:
                return (time.monotonic() - began) * 1000
            time.sleep(.004)
        return None

    def once(self, how, meanwhile=None):
        """ms until it was lit, or a word on what went wrong."""
        self.darken(how)
        if meanwhile:
            meanwhile()
        began = time.monotonic()
        self.press()
        if self.until(False, 1.5) is None:
            self.s.call("kite-power-key/screen-on")
            return "it stays dark"
        took = (time.monotonic() - began) * 1000
        if self.until(True, 1.0) is not None:
            return "lit and dark again"
        return took

    def many(self, name, times, meanwhile=None, before=None):
        for how in ("switched off", "idle"):
            took, bad = [], []
            if how == "idle":                   # two seconds: more than it is watched for after the press
                self.idle(2)
            for _i in range(times):
                if before:
                    before()
                said = self.once(how, meanwhile)
                (bad if isinstance(said, str) else took).append(said)
            if how == "idle":
                if self.dark():
                    self.s.call("kite-power-key/screen-on")
                self.idle(-1)
                time.sleep(.3)
            late = [t for t in took if t > SOON]
            self.run.check("%s, %s: a press lights it %d times of %d" % (name, how, len(took), times), not bad and not late,
                           "%d to %d ms%s" % (min(took), max(took), "; %s" % sorted(set(bad)) if bad else "") if took else str(sorted(set(bad))))


def video():
    """An app that fills the screen at SIGUSR1 and lets go of it at SIGUSR2, as one that plays a video."""
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    window = Gtk.Window(title="Video")
    window.add(Gtk.Label(label="A video"))
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, lambda: window.fullscreen() or True)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, lambda: window.unfullscreen() or True)
    window.show_all()
    Gtk.main()


def in_a_call(run, b, times):
    from rig import Rig
    s = run.s
    rig = Rig(session=s.env["DBUS_SESSION_BUS_ADDRESS"], env=dict(s.env, KITE_CALL_SCREEN="/usr/lib/kite/mobile/kite-call-screen"))
    rig.wait(lambda: rig.get("Line")["calls"], "the network")
    rig.world("ring", number="+6281200004417")
    rig.wait(lambda: rig.talk(ringing=True), "ringing")
    s.wait(lambda: run.state()["app_id"] == "kite-call-screen", 15, "the call's page does not come")
    # while it rings the key silences it, and does nothing else
    rig.wait(lambda: rig.get("Sounding"), "a sound")
    time.sleep(.7)
    b.press()
    run.check("it rings: a press silences it", rig.wait(lambda: not rig.get("Sounding"), "quiet"))
    run.check("and the screen stays lit, with the call on it", b.until(True, 1.5) is None and run.state()["app_id"] == "kite-call-screen")
    rig.calls("Answer", "(us)", rig.talk(ringing=True)["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the call")
    time.sleep(1)
    b.many("during a call", times)
    rig.calls("HangUp", "(u)", rig.talk(state="active")["id"])
    time.sleep(1)
    rig.close()


def everywhere(run, b, times):
    s = run.s
    b.many("Home", times)
    run.check("and the shell heard it", s.log_text().count("the screen comes on") >= 2 * times, str(s.log_text().count("the screen comes on")))
    s.drag(180, 736, 180, 300, 160)
    time.sleep(1)
    s.tap(180, 619)
    s.wait(lambda: run.state()["keyboard"], 8, "no keyboard")
    b.many("the keyboard up", times)
    run.action("home")
    time.sleep(.6)
    s.tap(48, 540)
    s.wait(lambda: any(t["view"] for t in run.state()["tasks"]), 15, "the app did not open")
    time.sleep(1)
    b.many("an app in front", times)
    film = s.start(["python3", os.path.abspath(__file__), "--video"])
    s.wait(lambda: len([t for t in run.state()["tasks"] if t["view"]]) > 1, 15, "the video did not open")
    time.sleep(1)

    def full(on):
        film.send_signal(signal.SIGUSR1 if on else signal.SIGUSR2)
        s.wait(lambda: run.state()["fullscreen"] == on, 5, "it does not %s the screen" % ("fill" if on else "leave"))
        time.sleep(.1)
    # as a video that begins, or a call that fills the screen: from then on Wayfire's idle timer hears nothing
    b.many("an app fills the screen in the dark", times, meanwhile=lambda: full(True), before=lambda: full(False))
    full(False)
    # and when it lets go again: a dark screen stays dark (nobody is there), and a lit one goes dark in its time
    self_lit = stays_lit = 0
    for _i in range(times):
        b.idle(2)
        s.wait(b.dark, 8, "it does not go dark by itself")
        full(True)
        full(False)
        self_lit += b.until(False, .6) is not None
        if b.dark():
            full(True)
            b.press()
            full(False)
            stays_lit += b.until(True, 4) is None
        b.idle(-1)
        s.call("kite-power-key/screen-on")
        time.sleep(.3)
    run.check("the end of a video does not light a dark screen", not self_lit, "%d times of %d" % (self_lit, times))
    run.check("and a screen lit during one goes dark after it", not stays_lit, "%d times of %d not" % (stays_lit, times))
    film.terminate()
    in_a_call(run, b, times)

    lock = s.start(["/usr/lib/kite/shell/kite-lock", "--foreground"])
    time.sleep(3)
    b.many("locked", times)
    # the other way round: the shell is there and does what the button is for
    good = 0
    for _i in range(times):
        if b.dark():
            b.press()
            b.until(False, 1)
        time.sleep(.7)                      # not the second of two presses
        b.press()
        good += b.until(True, 1.5) is not None and b.until(False, .8) is None
    run.check("locked and lit: a press darkens it, and it stays dark, %d times of %d" % (good, times), good == times)
    s.call("kite-power-key/screen-on")
    lock.send_signal(signal.SIGTERM)


def main():
    if sys.argv[1:] == ["--video"]:
        return video()
    out = sys.argv[1]
    times = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    shell_only = sys.argv[3:] == ["shell"]      # only with the shell dead, and just back: --power 20 shell
    call_only = sys.argv[3:] == ["call"]
    run = together.Run(out)
    s, b = run.s, Button(run)
    try:
        if call_only:
            in_a_call(run, b, times)
            return 1 if together.failed else 0
        if not shell_only:
            everywhere(run, b, times)
        shell = run.shell
        os.kill(shell.pid, signal.SIGKILL)
        shell.wait()
        time.sleep(.5)
        b.many("the shell is dead", times)

        def back():
            """A new shell, asked at the moment it is there."""
            if back.shell is not None:
                back.shell.kill()
                back.shell.wait()
            said = s.log_text().count("demo: ready")
            back.shell = s.start(["python3", "/repo/tests/mobile/shell/demo.py", "together"])
            s.wait(lambda: s.log_text().count("demo: ready") > said, 30, "the shell did not come up")
        back.shell = None
        b.many("the shell has just come back", times if shell_only else max(2, times // 5), before=back)
        text = s.log_text()
        with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        run.check("nothing went wrong", "Traceback" not in text, text[text.find("Traceback"):][:1500] if "Traceback" in text else "")
    except Exception as e:
        run.check("%s: %s" % (type(e).__name__, e), False)
        with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
            f.write(s.log_text())
    finally:
        s.close()
    return 1 if together.failed else 0


if __name__ == "__main__":
    sys.exit(main())
