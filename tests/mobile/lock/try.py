#!/usr/bin/python3
"""A call and an alarm while the phone is locked and its screen dark: does it light up, show the
call over the lock, take the answer from a finger, and go back to the lock?
try.py OUT, in the container of run.sh; pictures lock-*.png."""
import json
import os
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), "/repo/kiteos/src/tests/calls"]
import conftest  # noqa: E402,F401
import inside  # noqa: E402
from gi.repository import GLib  # noqa: E402
from rig import Rig  # noqa: E402

out = sys.argv[1]
LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")


def lit(session):
    """Is any screen on? (grim fails for one that is off)"""
    try:
        session.picture(os.path.join(out, "lock-now.png"))
        return True
    except Exception:                                   # noqa: BLE001
        return False


def buttons(host, path):
    before = os.stat(path).st_mtime_ns if os.path.exists(path) else 0
    os.kill(host.pid, signal.SIGUSR1)
    inside.Session.wait(lambda: os.path.exists(path) and os.stat(path).st_mtime_ns != before, 5, "the lock screen answers nothing")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def how_long():
    """First pictures, on this machine: for comparing, not for the phone."""
    session = inside.Session()
    try:
        session.settings("light", 1.0)
        rig = Rig(session=session.env["DBUS_SESSION_BUS_ADDRESS"], env=session.env, service=False)
        os.environ["XDG_DATA_HOME"] = session.env["XDG_DATA_HOME"]
        from kitecalls import contacts, vcard
        people = contacts.Contacts()
        people.save_all([vcard.Person("%s Number %d" % (chr(65 + i % 26), i), [["Mobile", "0855%08d" % i]]) for i in range(2000)])
        began = time.perf_counter()
        found = len(people.search("number 19", 20)) + (people.who("+6285500000007") is not None)
        print("2,000 contacts: a search and a caller's name %.1f ms (%d found)" % ((time.perf_counter() - began) * 1000, found))
        rig.start_service()
        rig.wait(lambda: rig.get("Line")["calls"], "the network")
        rig.world("ring", number="+6285500000007")
        rig.wait(lambda: rig.talk(ringing=True), "ringing")
        for name in ("/usr/lib/kite/mobile/kite-call-screen", "kite-contacts", "kite-calls", "kite-messages"):
            began = time.perf_counter()
            app = session.app(name)
            app.quiet()
            stats = app.ask("stats")
            print("%s: first frame %d ms after GTK, quiet after %d ms in all, %d MB of its own" % (
                os.path.basename(name), stats["first_frame_ms"], (time.perf_counter() - began) * 1000,
                (stats["Private_Dirty"] + stats["Private_Clean"]) // 1024), flush=True)
            app.end()
        rig.close()
    finally:
        session.close()


def among_apps():
    """The phone's own plug-ins: a call while Messages is in front and a finger has its card in
    hand. The call is in front as soon as the finger is gone, and Messages after the call."""
    session = inside.Session()
    try:
        session.settings("light", 1.0)
        rig = Rig(session=session.env["DBUS_SESSION_BUS_ADDRESS"],
                  env=dict(session.env, KITE_CALL_SCREEN="/usr/lib/kite/mobile/kite-call-screen"))
        rig.wait(lambda: rig.get("Line")["calls"], "the network")

        def front():
            state = session.call("kite-mobile/state")
            return state["app_id"] if state["base"] == "app" else state["base"]

        def there(name):
            return any(v["app-id"] == name and v.get("mapped") for v in session.call("window-rules/list-views"))
        app = session.app("kite-messages")
        app.quiet()
        session.wait(lambda: front() == "kite-messages", 10, "Messages is not in front")
        session.still()
        session.touch(180, 736)
        for y in range(732, 640, -8):
            session.touch(180, y)
            time.sleep(0.016)
        rig.world("ring", number="+6281200004417")
        rig.wait(lambda: there("kite-call-screen"), "the call's window", 20)
        time.sleep(0.5)
        print("     with the card in hand: %s" % front())
        for y in range(640, 737, 8):
            session.touch(180, y)
            time.sleep(0.016)
        session.lift()
        began = time.monotonic()
        session.wait(lambda: front() == "kite-call-screen", 10, "the call stays behind")
        print("ok: a call comes to the front %.1f s after the finger has gone" % (time.monotonic() - began))
        session.still()
        session.picture(os.path.join(out, "lock-among-apps.png"))
        rig.world("hang_up")
        rig.wait(lambda: not rig.get("Calls"), "the end", 15)
        session.wait(lambda: not there("kite-call-screen"), 10, "its window stays")
        session.wait(lambda: front() == "kite-messages", 5, "Messages is not in front again, but " + front())
        print("ok: after it Messages is in front again")
        log = session.log_text()
        assert "Traceback" not in log, log[-3000:]
        app.end()
        rig.close()
    except BaseException:
        session.tell()
        print(session.log_text()[-3000:])
        raise
    finally:
        session.close()


def doors(session):
    folder = os.path.join(session.dir, "doors")
    os.makedirs(os.path.join(folder, str(os.getuid())), exist_ok=True)
    return folder


def an_alarm(session, rig):
    """A real one rings (kite-clock --ring), and the sign-in screen, which may not ask its owner's service, stops it, and
    the next one, snoozes one and stops one more."""
    file = os.path.join(session.home, ".config/kite/clock.json")
    os.makedirs(os.path.dirname(file), exist_ok=True)
    now = time.gmtime(time.time() + 7 * 3600)     # inside.py's TZ, not this program's
    for what in ("stop", "stop", "snooze", "stop"):      # more than once: a slide worked once in each program and never again
        with open(file, "w", encoding="utf-8") as f:
            json.dump({"alarms": [{"id": "a1", "hour": now.tm_hour, "minute": now.tm_min, "name": "Nobody may see this", "days": list(range(7)),
                                   "sound": "chimes", "snooze": 10, "on": True}], "timers": [], "snoozed": {}}, f)
        child = session.start(["/usr/bin/kite-clock", "--ring", "alarm", "a1"], KITE_ALARM_DOORS=doors(session), KITE_MOBILE="1")
        folder = os.path.join(doors(session), str(os.getuid()))
        session.wait(lambda: any(n.isdigit() for n in os.listdir(folder)), 15, "no door")
        time.sleep(1.5)
        session.caught_up()
        session.picture(os.path.join(out, "signin-alarm.png"))
        if what == "snooze":
            session.tap(180, 560)
        else:
            session.drag(40, 660, 320, 660, ms=400)
        session.wait(lambda: child.poll() is not None or not os.listdir(folder), 10, "the sign-in screen does not %s it" % what)
        def saved():                            # the door closes first, then it is written down
            with open(file, encoding="utf-8") as f:
                return "a1" in (json.load(f).get("snoozed") or {})
        if what == "snooze":
            session.wait(saved, 5, "it is not snoozed")
            child.terminate()                   # without systemd it waits for the ten minutes itself
        child.wait(10)
        assert saved() == (what == "snooze")
        time.sleep(0.8)
    print("ok: an alarm snoozed, and stopped twice, on the sign-in screen")


def other_ways(session, said):
    """The page of an alarm that nobody gets away by sliding: a volume key snoozes, the arrow leads to the PIN while it
    rings, and there the volume key still works."""
    file = os.path.join(session.home, ".config/kite/clock.json")
    folder = os.path.join(doors(session), str(os.getuid()))

    def ring():
        now = time.gmtime(time.time() + 7 * 3600)
        with open(file, "w", encoding="utf-8") as f:
            json.dump({"alarms": [{"id": "a2", "hour": now.tm_hour, "minute": now.tm_min, "name": "x", "days": list(range(7)),
                                   "sound": "chimes", "snooze": 10, "on": True}], "timers": [], "snoozed": {}}, f)
        child = session.start(["/usr/bin/kite-clock", "--ring", "alarm", "a2"], KITE_ALARM_DOORS=doors(session), KITE_MOBILE="1")
        session.wait(lambda: any(n.isdigit() for n in os.listdir(folder)), 15, "no door")
        time.sleep(1.5)
        session.caught_up()
        return child

    def snoozed(child, how):
        session.wait(lambda: not os.listdir(folder), 10, "%s does not snooze it" % how)
        child.terminate()
        child.wait(10)
        time.sleep(0.8)
    child = ring()
    session.key("KEY_VOLUMEDOWN")
    snoozed(child, "a volume key")
    child = ring()
    session.tap(40, 56)
    time.sleep(0.5)
    session.caught_up()
    session.picture(os.path.join(out, "signin-alarm-left.png"))
    for _digit in "111111":
        session.tap(84, 319)
        time.sleep(0.12)
    session.wait(lambda: os.path.exists(said) and open(said, encoding="utf-8").read() == "111111", 5, "the PIN cannot be typed while it rings")
    assert os.listdir(folder), "the arrow has stopped the alarm"
    session.key("KEY_VOLUMEUP")
    snoozed(child, "a volume key, at the PIN,")
    child = ring()                              # the next one has its page again
    session.drag(40, 660, 320, 660, ms=400)
    session.wait(lambda: not os.listdir(folder), 10, "the page of the next alarm does not come")
    child.wait(10)
    time.sleep(0.8)
    print("ok: a volume key snoozes on the sign-in screen, and the PIN can be typed while an alarm rings")


def by_itself_dark(session, rig, sources):
    """Nobody touches the sign-in screen: it goes black, tells logind so (that is what kite-powerd waits for before the
    phone may sleep, kitelife/front.py), and a touch only brings it back. What wakes the phone lights nothing, but the button."""
    from PIL import Image
    path = os.path.join(out, "signin-dark.png")

    def light():
        session.picture(path)
        with Image.open(path) as picture:
            return max(high for _low, high in picture.convert("RGB").getextrema())
    session.wait(lambda: light() == 0, 20, "the sign-in screen stays bright")
    session.tap(180, 407)                       # where the 5 is
    time.sleep(1)
    session.caught_up()
    assert light() > 200, "a touch does not bring the sign-in screen back"
    session.picture(os.path.join(out, "signin-light-again.png"))
    print("ok: the sign-in screen goes dark, and comes back with a touch")

    def dots():
        session.picture(path)
        with Image.open(path) as picture:
            scale = picture.width / 360
            return picture.convert("L").crop([int(v * scale) for v in (60, 225, 300, 270)]).tobytes()
    empty = dots()
    session.tap(180, 407)                       # now it is a digit
    time.sleep(.5)
    assert dots() != empty, "the 5 is no digit"
    session.wait(lambda: light() == 0, 20, "the sign-in screen stays bright")
    session.tap(180, 407)
    session.wait(lambda: light() > 200, 5, "a touch does not bring it back")
    time.sleep(.5)
    assert dots() == empty, "half a PIN is still there after the dark: the next whole one would be wrong"
    print("ok: half a PIN is forgotten in the dark")

    def says_dark():
        rows = rig.buses["system"].call_sync(*LOGIND, "ListInhibitors", None, None, 0, 3000, None).unpack()[0]
        return any(row[0] == "handle-power-key" and row[3] == "block" for row in rows)
    assert not says_dark(), "lit, it still says that it is dark"
    session.key("KEY_POWER")
    session.wait(lambda: light() == 0, 5, "the button does not darken it")
    session.wait(says_dark, 5, "dark, it does not say so")

    def sleep(source=None):
        rig.buses["system"].call_sync(*LOGIND, "Suspend", GLib.Variant("(b)", (False,)), None, 0, 3000, None)
        time.sleep(0.5)
        if source:
            with open(os.path.join(sources, "class/wakeup", source, "event_count"), "w", encoding="ascii") as f:
                f.write("%d" % time.time())
        rig.world("wake")
        time.sleep(1)
        session.caught_up()
    count = len(rig.seen("asleep")) + 2
    sleep("modem")
    assert light() == 0 and says_dark(), "a text lights the sign-in screen"
    sleep("button")
    assert light() > 200 and not says_dark(), "woken by the button it stays dark"
    session.key("KEY_POWER")                    # the press itself comes a moment later
    time.sleep(0.6)
    assert light() > 200, "the press that woke the phone darkens the page"
    time.sleep(2)
    session.key("KEY_POWER")
    session.wait(lambda: light() == 0, 5, "the next press does not darken it")
    session.key("KEY_POWER")
    session.wait(lambda: light() > 200, 5, "nor does one more light it")
    session.wait(lambda: light() == 0, 20, "lit by the button, it stays bright")
    assert len(rig.seen("asleep")) == count, "the page itself puts the phone to sleep"
    print("ok: dark it says so, a text lights nothing, the button does, and sleep is left to kite-powerd")


def at_sign_in():
    """After a restart, before anybody has signed in: the owner's service rings, and the sign-in screen, which can only
    ask ModemManager (phonelock/ringing.py), answers and declines."""
    session = inside.Session(without=("kite-power-key",))       # it runs in cage, where the button is a key as others
    try:
        session.settings("dark", 1.0)
        rig = Rig(session=session.env["DBUS_SESSION_BUS_ADDRESS"], env=session.env)
        rig.wait(lambda: rig.get("Line")["calls"], "the network")
        sources = os.path.join(session.dir, "sys")
        for folder, name in (("modem", "modem"), ("button", "s2mps18-power-keys")):
            os.makedirs(os.path.join(sources, "class/wakeup", folder))
            for file, text in (("name", name), ("event_count", "0")):
                with open(os.path.join(sources, "class/wakeup", folder, file), "w", encoding="ascii") as f:
                    f.write(text)
        page = session.start(["python3", "/repo/tests/mobile/shell/demo.py", "login"], DBUS_SYSTEM_BUS_ADDRESS=rig.addresses["system"],
                             KITE_ALARM_DOORS=doors(session), KITE_SIGN_IN_DARK_S="7", KITE_SYS=sources,
                             KITE_DEMO_SAID=os.path.join(session.dir, "said"))
        time.sleep(4)
        session.caught_up()
        session.picture(os.path.join(out, "signin-before.png"))
        for finger, meant in ((275, "active"), (84, "")):           # Answer, Decline
            rig.world("ring", number="+6281200004417")
            rig.wait(lambda: rig.talk(ringing=True), "ringing")
            time.sleep(1.5)
            session.caught_up()
            session.picture(os.path.join(out, "signin-ringing.png"))
            session.tap(finger, 603)
            if meant:
                rig.wait(lambda: rig.talk(state="active"), "the owner's service sees that the sign-in screen has answered")
                time.sleep(1.2)
                session.caught_up()
                session.picture(os.path.join(out, "signin-talking.png"))
                session.tap(180, 603)
            rig.wait(lambda: not rig.get("Calls"), "the end", 15)
            time.sleep(0.8)
        session.picture(os.path.join(out, "signin-after.png"))
        an_alarm(session, rig)
        other_ways(session, os.path.join(session.dir, "said"))
        by_itself_dark(session, rig, sources)
        assert page.poll() is None, "the sign-in screen is gone"
        log = session.log_text()
        assert "Traceback" not in log, log[-3000:]
        print("ok: answered, ended and declined on the sign-in screen")
        rig.close()
    except BaseException:
        print(session.log_text()[-3000:])
        raise
    finally:
        session.close()


def main():
    os.makedirs(out, exist_ok=True)
    if sys.argv[2:] == ["signin"]:              # this part alone: tools/local run OUT --lock signin
        return at_sign_in()
    how_long()
    among_apps()
    at_sign_in()
    session = inside.Session()
    try:
        config = os.path.join(session.dir, "wayfire.ini")
        session.settings("dark", 1.0)
        rig = Rig(session=session.env["DBUS_SESSION_BUS_ADDRESS"], env=session.env)
        rig.wait(lambda: rig.get("Line")["calls"], "the network")
        spots = os.path.join(session.dir, "spots")
        host = session.start(["python3", os.path.join(HERE, "host.py"), spots])
        session.wait(lambda: os.path.exists(spots), 20, "no lock screen")
        time.sleep(1)
        with open(config, "a", encoding="utf-8") as f:              # dark after a second without a touch
            f.write("[idle]\ndpms_timeout = 1\nscreensaver_timeout = -1\n")
        session.wait(lambda: not lit(session), 20, "the screen does not go dark")
        print("ok: locked and dark")
        with open(config, encoding="utf-8") as f:                   # and stays on from now on, as KeepScreenOn has it
            text = f.read()
        rig.world("ring", number="+6281200004417")
        rig.wait(lambda: rig.talk(ringing=True), "ringing")
        with open(config, "w", encoding="utf-8") as f:
            f.write(text.replace("dpms_timeout = 1", "dpms_timeout = -1"))
        session.wait(lambda: lit(session), 10, "the screen stays dark while it rings")
        print("ok: the screen lights up by itself")
        time.sleep(1.2)
        found = buttons(host, spots)
        assert "Answer" in found and "Decline" in found, "no call over the lock: %s" % found
        session.picture(os.path.join(out, "lock-ringing.png"))
        session.tap(*found["Answer"])
        rig.wait(lambda: rig.talk(state="active"), "a finger answers over the lock")
        print("ok: answered over the lock")
        time.sleep(0.8)
        session.picture(os.path.join(out, "lock-talking.png"))
        rig.world("near", near=True)
        rig.wait(lambda: rig.get("Near"), "near")
        time.sleep(0.4)
        found = buttons(host, spots)
        session.tap(*found["End call"])                             # a cheek
        time.sleep(0.5)
        assert rig.talk(state="active"), "a cheek has ended the call"
        print("ok: no touch counts at the ear")
        rig.world("near", near=False)
        time.sleep(0.8)
        session.tap(*found["End call"])
        rig.wait(lambda: not rig.talk(state="active"), "a finger ends it")
        rig.wait(lambda: not rig.get("Calls"), "the end", 10)
        time.sleep(0.4)
        assert not buttons(host, spots), "something is left over the lock"
        assert host.poll() is None, "the lock is gone"
        session.picture(os.path.join(out, "lock-after.png"))
        print("ok: back at the lock")
        rig.calls("AlarmBegin", "(a{sv})", {"kind": GLib.Variant("s", "alarm"), "title": GLib.Variant("s", "Work"),
                                           "time": GLib.Variant("s", "06:30"), "snooze": GLib.Variant("i", 10)})
        time.sleep(1.2)
        found = buttons(host, spots)
        assert "Snooze, 10 minutes" in found, found
        session.picture(os.path.join(out, "lock-alarm.png"))
        answers = []
        rig.buses["session"].signal_subscribe(None, "org.kiteos.Calls1", "AlarmAnswered", None, None, 0, lambda *a: answers.append(a[5].unpack()[1]))
        session.drag(40, 660, 320, 660, ms=400)                     # slide to stop
        rig.wait(lambda: answers == ["dismiss"], "the slide stops it: %s" % answers)
        print("ok: an alarm over the lock, stopped by the slide")
        log = session.log_text()
        assert "Traceback" not in log, log[-3000:]
        rig.close()
    except BaseException:
        print(session.log_text()[-4000:])
        raise
    finally:
        session.close()


if __name__ == "__main__":
    main()
