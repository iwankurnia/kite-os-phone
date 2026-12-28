"""kitelife's service with a stand-in compositor, bus and control group tree: what
it says to Task view, what it does when memory runs short, that it leaves
nothing paused. The real ones are in vm/inside.py."""
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../packages/kite-mobile/usr/lib/kite/mobile"))
sys.path.insert(0, os.path.join(HERE, "../../packages/kite-shell/usr/lib/kite/shell"))
from kitelife import cgroups, policy, service, sleeper  # noqa: E402

MB = 1 << 20


class Compositor:
    Error = OSError

    def __init__(self):
        self.asked = []

    def call(self, method, data=None, timeout=0):
        self.asked.append((method, data))
        return {"result": "ok"}


class Hold:
    def __init__(self, kind, app_id, sender=":1.5", reason="r"):
        self.kind, self.app_id, self.sender, self.reason = kind, app_id, sender, reason


class Daemon:
    """kite-powerd's side of it."""
    session = system = scheduler = machine = None
    power_state = "balanced"

    def __init__(self, *holds):
        self.registry = type("Registry", (), {"holds": dict(enumerate(holds))})()
        self.fed = 0

    def feed_holds(self):
        self.fed += 1


class Bus:
    def __init__(self):
        self.signals = []

    def emit_signal(self, _to, _path, _interface, member, params):
        self.signals.append((member, params.unpack()))

    def call(self, *args):
        pass


def view(number, app, focus, **more):
    return dict({"id": number, "app-id": app, "title": "T " + app, "pid": number, "role": "toplevel", "mapped": True,
                 "output-id": 1, "wset-index": 1, "parent": -1, "tiled-edges": 15, "minimized": False,
                 "last-focus-timestamp": focus, "geometry": {"x": 0, "y": 0, "width": 360, "height": 740}}, **more)


OUT = [{"id": 1, "wset-index": 1, "geometry": {"width": 360, "height": 740}, "workarea": {"width": 360, "height": 740}}]


class Service(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.keep(cgroups, "ROOT", self.root + "/cg")
        self.keep(cgroups, "PROC", self.root + "/proc")
        self.keep(os, "environ", dict(os.environ, XDG_CONFIG_HOME=self.root, XDG_STATE_HOME=self.root,
                                      XDG_RUNTIME_DIR=self.root, XDG_DATA_HOME=self.root, XDG_DATA_DIRS=self.root))
        self.put("applications/two.desktop", "[Desktop Entry]\nIcon=two-icon\n")
        self.life = service.Life(base=self.root + "/cg/app.slice")
        self.life.bus, self.life.wf, self.life.chips = Bus(), Compositor(), {}
        self.life.watcher = None
        self.ended = []
        self.life.end = lambda app, at_once=False: (self.ended.append((app.name, at_once)), setattr(app, "ending", True))
        for number, app in enumerate(("one", "two", "three"), 10):
            key = "app-kite-%s-%d.scope" % (app, number)
            self.put("cg/app.slice/%s/cgroup.freeze" % key, "0")
            self.put("cg/app.slice/%s/cgroup.procs" % key, "")
            self.put("proc/%d/cgroup" % number, "0::/app.slice/%s\n" % key)
        self.life.look_at_units()

    def keep(self, where, name, value):
        self.addCleanup(setattr, where, name, getattr(where, name))
        setattr(where, name, value)

    def put(self, path, text):
        path = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def app(self, name):
        return next(a for a in self.life.apps.values() if a.name == name)

    def show(self, *order):
        """The first in front, the others under it."""
        self.life.set_windows([view(10 + ("one", "two", "three").index(n), n, 100 - i) for i, n in enumerate(order)], OUT)

    def pause(self, *names):
        for n in names:
            self.app(n).paused = self.app(n).cg.freeze()

    def test_home_and_back(self):
        self.show("one", "two")
        self.assertEqual([self.app(n).shown for n in ("one", "two")], [True, False])
        self.life.on_motion({"event": "mobile", "what": "state", "base": "home"})
        self.assertFalse(self.app("one").shown)
        self.pause("one")
        self.life.on_motion({"event": "mobile", "what": "state", "base": "app", "app_id": "one"})
        self.assertTrue(self.app("one").shown)
        self.assertFalse(self.app("one").cg.asked_to_freeze())

    def test_one_that_opens_behind_another_has_its_time_too(self):
        self.show("one", "two")
        self.assertNotEqual(self.app("two").timer, 0)
        self.assertEqual(self.app("one").timer, 0)

    def test_a_thrown_away_card_is_heard(self):
        self.show("one", "two")
        self.pause("two")
        self.life.on_motion({"event": "mobile", "what": "closing", "app_id": "two"})
        self.assertFalse(self.app("two").cg.asked_to_freeze())

    def test_words_at_the_cards(self):
        self.show("one", "two", "three")
        self.pause("two")
        self.app("three").reasons = {"sound": []}
        self.life.tell_task_view()
        self.assertEqual(self.life.wf.asked[-1], ("kite-mobile/chips", {"chips": {"two": "Paused", "three": "Playing"}}))
        count = len(self.life.wf.asked)
        self.life.tell_task_view()
        self.assertEqual(len(self.life.wf.asked), count)

    def test_memory(self):
        self.show("one", "two", "three")
        self.pause("two", "three")
        self.app("two").left, self.app("three").left = 5, 9
        memory = {"MemTotal": 4000 * MB, "MemAvailable": 1500 * MB, "SwapTotal": 0, "SwapFree": 0}
        self.keep(cgroups, "meminfo", lambda: memory)
        self.life.make_room()
        self.assertEqual(self.ended, [])
        memory["MemAvailable"] = 300 * MB
        self.life.make_room()
        self.life.make_room()                           # one at a time
        self.assertEqual(self.ended, [("two", False)])
        self.assertIn(("kite-mobile/keep", {"app_id": "two", "title": "T two", "words": "Closed to save memory", "image": "two-icon"}),
                      self.life.wf.asked)
        self.assertIn(("Ended", ("two", "memory")), self.life.bus.signals)
        memory["MemAvailable"] = 100 * MB
        self.life.gone(self.app("two"))                 # it has gone, and it was not enough
        self.assertEqual(self.ended, [("two", False), ("three", True)])
        self.assertEqual(self.life.info("two")["state"], "ended")
        self.life.on_motion({"event": "mobile", "what": "kept-closed", "app_id": "two"})
        self.assertEqual(self.life.info("two")["state"], "closed")

    def scope(self, key, *pids, **files):
        for name, text in dict({"cgroup.freeze": "0", "cgroup.procs": "\n".join(map(str, pids))}, **files).items():
            self.put("cg/app.slice/%s/%s" % (key, name), text)

    def test_a_browser_that_moved_away(self):
        """Its first process is in a scope that does not say Brave. Started again,
        the old one must go on: the new one would wait 20 s and then end it."""
        self.put("proc/3788/status", "Name:\tbash\nPPid:\t1\n")
        self.put("proc/3797/status", "Name:\tbrave\nPPid:\t3788\n")
        self.scope("app-kite-brave\\x2dbrowser-3788.scope", 3788)
        self.scope("app-org.chromium.Chromium-3797.scope", 3797)
        self.life.look_at_units()
        brave = self.app("brave-browser")
        self.assertEqual(len(brave.cg.keys), 2)
        self.assertIs(self.life.app_of("app-org.chromium.Chromium-3797.scope"), brave)
        brave.paused = brave.cg.freeze()
        self.assertTrue(brave.paused)
        self.scope("app-kite-brave\\x2dbrowser-4000.scope", 4000)
        self.life.look_at_units()
        self.assertFalse(brave.paused or brave.cg.asked_to_freeze())
        shutil.rmtree(self.root + "/cg/app.slice/app-org.chromium.Chromium-3797.scope")
        self.life.look_at_units()
        self.assertEqual(len(brave.cg.keys), 1)
        shutil.rmtree(self.root + "/cg/app.slice/app-kite-brave\\x2dbrowser-3788.scope")
        self.life.look_at_units()
        self.assertNotIn(brave, self.life.apps.values())

    def test_a_part_let_go_by_the_compositor(self):
        self.scope("app-two-11.scope", 11)              # Electron: the same number
        self.life.look_at_units()
        two = self.app("two")
        self.assertEqual(len(two.cg.keys), 2)
        self.pause("two")
        cgroups.write(self.root + "/cg/app.slice/app-two-11.scope/cgroup.freeze", "0")
        self.life.on_cgroup("app-two-11.scope")
        self.assertFalse(two.paused or cgroups.Group("app-kite-two-11.scope", self.life.base).asked_to_freeze())

    def test_no_part_of_the_desktop_is_an_app(self):
        for unit, app in (("xdg-desktop-portal-gtk.service", False), ("dbus-:1.2-org.freedesktop.impl.portal.desktop.x@0.service", False),
                          ("app-org.x.Y@autostart.service", True), ("dbus-:1.2-org.x.Y@0.service", True), ("app-a-1.scope", True)):
            self.assertEqual(service.Life.may_rest("a.slice/" + unit), app, unit)

    def test_who_keeps_it_awake(self):
        """KeepScreenOn counts while the app is seen, StayAwake always."""
        self.life.daemon = Daemon(Hold("screen", "one"), Hold("awake", "two"), Hold("wake", "two"))
        self.assertEqual([h.kind for h in self.life.holds()], ["awake"])
        screen = self.life.daemon.registry.holds[0]
        self.show("one", "two")
        self.assertTrue(self.life.keeps_screen_on(screen))
        self.life.on_motion({"event": "mobile", "what": "state", "base": "home"})
        self.assertFalse(self.life.keeps_screen_on(screen))
        self.assertTrue(self.life.keeps_screen_on(Hold("screen", "a-call", ":1.9")))    # no app: somebody calls

    def test_the_compositor_is_told_who_is_hidden(self):
        self.life.watches = {"kite-rest/watch": None}
        self.show("one", "two")
        self.assertIn(("kite-rest/hidden", {"pids": [11]}), self.life.wf.asked)
        self.show("two", "one")
        self.assertEqual([d for m, d in self.life.wf.asked if m == "kite-rest/hidden"][-1], {"pids": [10]})

    def test_no_news_from_the_compositor(self):
        """Cut off: nobody is paused who may be in sight."""
        self.show("one", "two")
        self.pause("two")
        closing = []

        class Watch:
            sock = 1

            def __init__(self, callback, events=None, method=None, on_close=None):
                closing.append(on_close)

            def close(self):
                pass
        self.life.wf.Watch = Watch
        self.life.listen_to("kite-hang/watch")
        self.assertTrue(self.life.pausing())
        closing[0]()
        self.assertFalse(self.life.pausing() or self.app("two").paused)
        self.life.stop()

    def test_heard_again_but_not_looked_yet(self):
        """The compositor that has cut us off is a busy one: until it has said how things stand, what came in front
        meanwhile still counts as off the screen, and must not be paused."""
        self.show("one", "two")
        self.app("two").left = self.life.clock() - 60
        closing, later, busy = [], [], [True]           # True: with everything; "home": with the first question only

        class Watch:
            sock = 1

            def __init__(self, callback, events=None, method=None, on_close=None):
                closing.append(on_close)

            def close(self):
                pass

        class Busy(OSError):
            pass

        def call(method, data=None, timeout=0):
            if busy[0] is True or busy[0] and method == "kite-mobile/state":
                raise Busy("no time")
            if method == "window-rules/list-views":
                return [view(11, "two", 100), view(10, "one", 99)]
            return OUT if method == "window-rules/list-outputs" else {"base": "app"}
        self.life.wf.Watch, self.life.wf.Busy, self.life.wf.call = Watch, Busy, call
        self.keep(service.GLib, "timeout_add", lambda _ms, then: later.append(then) or len(later))
        self.keep(service.GLib, "source_remove", lambda _n: None)
        inspected = []
        self.life.inspect = lambda app: inspected.append(app.name)
        self.life.listen_to("kite-rest/watch")
        closing[0]()
        for then in [later.pop() for _ in range(len(later))]:
            then()                                      # connected again; what it is asked it has no time for
        self.assertFalse(self.life.pausing() or inspected)
        busy[0] = "home"
        self.life.look_at_windows()                     # (a window came or went)
        self.assertFalse(self.life.pausing() or inspected)      # Home may lie over them all
        busy[0] = False
        self.app("one").left = self.life.clock() - 60
        while not self.life.pausing() and later:
            later.pop(0)()
        self.assertTrue(self.life.pausing() and self.app("two").shown and not self.app("one").shown)
        self.assertEqual(inspected, ["one"])            # and whose time is up is looked at, without another word from anybody
        self.life.stop()

    def test_a_watch_that_is_cut_off(self):
        """The real wf.Watch on a real socket: half a message, then the next one."""
        import socket
        import struct
        import threading
        from gi.repository import GLib
        from kiteshell import wf
        heard, closed = [], []
        for wrong in (b"", struct.pack("<I", 90) + b'{"event": "x"}' * 20, struct.pack("<I", 0x7b226576) + b"ent"):
            path = self.root + "/wf"
            server = socket.socket(socket.AF_UNIX)
            server.bind(path)
            server.listen(1)
            os.environ["WAYFIRE_SOCKET"] = path
            answer = b'{"result": "ok"}'
            far = []

            def serve():
                conn, _ = server.accept()
                conn.recv(4096)
                conn.sendall(struct.pack("<I", len(answer)) + answer)
                conn.sendall(struct.pack("<I", 14) + b'{"event": "a"}')
                far.append(conn)
            thread = threading.Thread(target=serve)
            thread.start()
            watch = wf.Watch(heard.append, method="x/watch", on_close=lambda: closed.append(1))
            thread.join()
            context = GLib.MainContext.default()
            while not heard:
                context.iteration(True)
            far[0].sendall(wrong) if wrong else far[0].close()
            while not closed:
                context.iteration(True)
            self.assertEqual((heard, closed, watch.sock), ([{"event": "a"}], [1], None))
            heard.clear(), closed.clear()
            far[0].close()
            server.close()
            os.unlink(path)

    def test_seen_since_it_was_let_go(self):
        """Unlocked and switched off again at once: no ten seconds of grace on top."""
        self.show("one", "two")
        self.life.on_motion({"event": "mobile", "what": "state", "base": "home"})
        self.pause("one")
        cgroups.write(self.app("one").cg.paths[0] + "/cgroup.freeze", "0")
        self.life.on_cgroup(self.app("one").key)        # the compositor was first
        self.assertGreater(self.app("one").grace, 0)
        self.life.on_motion({"event": "mobile", "what": "state", "base": "app", "app_id": "one"})
        self.assertEqual(self.app("one").grace, 0)

    def test_a_notification_answered(self):
        self.pause("two")
        self.life.pids_on_bus[":1.7"] = 11
        self.life.do_ThawSender(None, None, "")
        self.assertTrue(self.app("two").paused)
        self.life.do_ThawSender(None, None, ":1.7")
        self.assertFalse(self.app("two").paused)

    def test_paused_for_hours(self):
        self.pause("one", "two")
        for app in self.life.apps.values():
            app.since = self.life.clock() - 60
        self.app("two").since -= service.AIR_AFTER
        self.life.air()
        self.assertEqual([self.app(n).paused for n in ("one", "two")], [True, False])
        self.assertLess(self.app("two").grace, self.life.clock() + service.AIR_FOR + 1)

    def test_ended_by_the_kernel_while_paused(self):
        self.show("one", "two")
        self.pause("two")
        self.put("cg/app.slice/memory.events", "oom_kill 1\n")
        shutil.rmtree(self.root + "/cg/app.slice/app-kite-two-11.scope")
        self.life.on_cgroup("app-kite-two-11.scope")
        self.life.look_at_units()
        self.assertEqual(self.life.info("two")["state"], "ended")

    def test_one_that_does_not_die_keeps_no_other(self):
        self.show("one", "two", "three")
        self.pause("two", "three")
        self.app("two").left, self.app("three").left = 5, 9
        self.keep(cgroups, "meminfo", lambda: {"MemTotal": 4000 * MB, "MemAvailable": 100 * MB, "SwapTotal": 0, "SwapFree": 0})
        self.life.make_room()
        self.app("two").ending = "slow"
        self.life.make_room()
        self.assertEqual([name for name, _once in self.ended], ["two", "three"])

    def test_a_page_that_loads_for_ever(self):
        """In the dark it is paused after two hours; a file on its way is not."""
        self.show("one", "two")
        two, now = self.app("two"), [self.life.clock()]
        self.life.clock = lambda: now[0]
        self.life.ask_streams = lambda answer: answer([])
        self.life.pause = lambda app: paused.append(app.name)
        self.keep(service.activity, "moved", lambda _pids: (now[0] * 1e6, 0))
        for unfinished, expected in ((False, ["two"]), (True, [])):
            self.keep(service.activity, "unfinished", lambda _pids, yes=unfinished: yes)
            paused = []
            self.life.screen = False
            two.reasons, two.sample, two.grace = {}, (now[0], (now[0] * 1e6, 0)), 0
            for _ in range(service.ENDLESS // 15 + 4):
                now[0] += 15
                if paused:
                    break
                self.life.inspect(two)
                two.grace = 0
            self.assertEqual(paused[:1], expected)
        self.life.drop_timers(two)

    def test_a_bus_that_does_not_answer(self):
        """Somebody whose number is not known is asked for again."""
        asked = []
        self.life.ask_pid = lambda name, then: (asked.append(name), then())
        done = []
        self.life.with_pids([":1.1", ":1.2"], lambda: done.append(1))
        self.life.pids_on_bus[":1.1"] = 10
        self.life.with_pids([":1.1", ":1.2"], lambda: done.append(2))
        self.assertEqual((asked, done), ([":1.1", ":1.2", ":1.2"], [1, 2]))

    def test_the_clock_is_set_back(self):
        """A check-in is due after its gap, not in the year the clock thought it was."""
        import time
        self.life.policies = {"two": "checkin"}
        self.pause("two")
        self.life.sleeper.last_checkin = time.time() + 40 * 86400
        self.assertLess(self.life.sleeper.next_checkin() - time.time(), 1800)

    def test_an_app_that_is_called_all_the_time(self):
        """It is never paused; the phone sleeps all the same."""
        self.show("one")
        self.life.on_motion({"event": "mobile", "what": "state", "base": "home"})
        self.assertTrue(self.life.sleeper.undecided())
        self.life.sleeper.awake_since -= sleeper.UNDECIDED
        self.assertFalse(self.life.sleeper.undecided())

    def about_to_pause(self, name):
        """The bus has said who NAME is; the second before it is stopped runs."""
        waits = []
        self.keep(service.GLib, "timeout_add", lambda ms, call, *args: waits.append((ms, call, args)) or 1)
        self.keep(service.GLib, "source_remove", lambda _source: None)
        self.life.names_of = lambda app, answer: answer({":1.9"})
        self.life.listen = lambda _names: True
        self.life.pause(self.app(name))
        return next(lambda: call(*args) for ms, call, args in waits if ms == service.BREATH_MS)

    def test_wanted_as_it_is_about_to_be_paused(self):
        """What was asked for the moment before is done, not stopped halfway."""
        stop = self.about_to_pause("one")
        self.assertFalse(self.app("one").paused)
        self.assertTrue(self.app("one").listened)
        self.life.wanted(self.app("one"))
        stop()
        self.assertFalse(self.app("one").paused)
        self.assertGreater(self.app("one").grace, self.life.clock() + policy.GRACE - 1)
        self.about_to_pause("one")()
        self.assertTrue(self.app("one").paused)

    def test_at_work_on_what_it_was_asked_for(self):
        app, used = self.app("one"), [0.0]
        app.cg.cpu_seconds = lambda: used[0]
        for asked, work, paused in ((5, 0.9, False), (5, 0.01, True), (service.OPENING + 1, 0.9, True)):
            app.asked, app.paused = self.life.clock() - asked, False
            stop = self.about_to_pause("one")
            used[0] += work
            stop()
            self.assertEqual(app.paused, paused, (asked, work))

    def test_a_host_that_opens_a_window(self):
        """It has a minute, or until it says that it is done, or has left the bus."""
        app, now = self.app("one"), self.life.clock()
        app.had_window, app.left = True, now - 100
        self.assertEqual(policy.verdict(self.life.facts(app), now)[0], "pause")
        app.opening[":1.9"] = [now]
        self.assertEqual(policy.verdict(self.life.facts(app), now + 55)[0], "wait")
        self.assertEqual(policy.verdict(self.life.facts(app), now + 61)[0], "pause")

    def test_two_windows_at_once(self):
        """The first that is done does not take the other's minute away."""
        app, now = self.app("one"), [100.0]
        self.life.clock = lambda: now[0]
        self.life.ask_pid = lambda _name, then: then()
        self.life.pids_on_bus[":1.9"] = 10
        self.life.follow_name = lambda _name: None
        call = type("Call", (), {"return_value": lambda *_a: None})()
        for opening, at_work in ((True, 1), (True, 2), (False, 1), (False, 0), (False, 0)):
            self.life.do_SetOpening(":1.9", call, opening)
            self.assertEqual(len(app.opening.get(":1.9", ())), at_work)
        self.life.do_SetOpening(":1.9", call, True)     # one that never said it was done
        now[0] += service.OPENING + 1
        self.life.do_SetOpening(":1.9", call, True)
        self.assertEqual(app.opening[":1.9"], [now[0]])
        for _ in range(500):
            self.life.do_SetOpening(":1.9", call, True)
        self.assertLess(len(app.opening[":1.9"]), 30)

    def test_a_reason_that_comes_as_it_is_about_to_be_paused(self):
        """A download, a call, "keep going": paused with it, the app would stand still and the phone stay awake for it."""
        app = self.app("one")
        stop = self.about_to_pause("one")
        app.reasons = {"sound": []}
        stop()
        self.assertFalse(app.paused)
        app.reasons = {}
        stop = self.about_to_pause("one")
        self.life.pids_on_bus[":1.5"] = 10
        self.life.daemon, self.life.review = Daemon(Hold("sleep", "one")), lambda _app: None      # (its look takes a moment)
        self.life.holds_changed()
        stop()
        self.assertFalse(app.paused)

    def test_started_again_while_it_still_runs(self):
        """The one that runs is asked over a socket of its own: it has its ten seconds from now."""
        app = self.app("one")
        self.show("two")
        turn = app.turn
        self.put("cg/app.slice/app-kite-one-77.scope/cgroup.freeze", "0")
        self.life.look_at_units()
        self.assertGreater(app.turn, turn)
        self.assertGreater(app.grace, self.life.clock() + policy.GRACE - 1)

    def test_the_end_of_a_call(self):
        """ModemManager keeps the ones that are over, and may go itself."""
        heard = {}

        class System(Bus):
            def signal_subscribe(self, _name, interface, member, _path, _about, _flags, callback):
                if interface != sleeper.MODEM + ".Modem":       # the modem's own StateChanged
                    heard[member] = callback

            def signal_unsubscribe(self, _signal):
                pass
        from gi.repository import GLib
        self.life.system, s = System(), self.life.sleeper
        s.start()

        def say(member, kind, *values):
            heard[member](None, None, "/Call/1", None, member, GLib.Variant(kind, values))
        say("CallAdded", "(o)", "/Call/1")
        self.assertEqual(s.holders(), [("call", "", "In a call")])
        say("StateChanged", "(iiu)", 2, 4, 0)
        self.assertTrue(s.calls)
        say("StateChanged", "(iiu)", 4, 7, 4)
        self.assertFalse(s.calls)
        say("CallAdded", "(o)", "/Call/2")
        say("NameOwnerChanged", "(sss)", sleeper.MODEM, ":1.3", "")
        self.assertEqual(s.holders(), [])
        s.stop()

    def test_clocks_timers(self):
        """What systemd says of them, and what it does not say."""
        import time
        s, now = self.life.sleeper, time.time()
        rows = [("kite-clock-alarm-a.timer", "", "loaded", "active", "waiting", "", "/a", 0, "", "/"),
                ("kite-clock-alarm-b.timer", "", "loaded", "inactive", "dead", "", "/b", 0, "", "/"),
                ("kite-clock-restore.service", "", "loaded", "inactive", "dead", "", "/c", 0, "", "/")]
        self.assertEqual(s.clock_units(rows), (["/a"], False))
        self.assertTrue(s.clock_units(rows + [("kite-clock-alarm-a.service", "", "loaded", "activating", "start", "", "/d", 0, "", "/")])[1])
        s.clock_said([now + 90, now + 50], False)
        self.assertEqual((s.clock_alarm, s.found), (now + 50, []))
        s.clock_said([now - 1, now + 90], False)            # due, and systemd has not started it yet
        self.assertEqual((s.clock_alarm, [k for k, _a, _t in s.found]), (now + 90, ["alarm"]))
        s.found = []
        s.clock_said([now - 3600], False)
        self.assertEqual((s.clock_alarm, s.found), (None, []))
        s.clock_said([], False, whole=False)
        self.assertEqual([k for k, _a, _t in s.found], ["alarm"])

    def test_an_answer_that_comes_too_late(self):
        """An attempt to sleep was given up, and the next one has found an alarm that rings. Then the first one's answers come."""
        s, late = self.life.sleeper, []
        self.life.ask_streams = lambda answer: late.append(answer)
        s.call = lambda *args, **more: next(a for a in reversed(args) if callable(a))(None)
        done, trying = [], [1]
        for number in (1, 2):
            trying[0] = number
            s.gather(lambda number=number: done.append(number), lambda number=number: trying[0] == number)
        late[1]([])
        s.clock_said([], True)
        self.assertEqual([k for k, _a, _t in s.found], ["alarm"])
        late[0]([])
        self.assertEqual(([k for k, _a, _t in s.found], done), (["alarm"], [2]))
        s.error = "org.freedesktop.DBus.Error.ServiceUnknown"
        s.next_clock_alarm(lambda: done.append(3), lambda: False)
        self.assertEqual(done, [2])

    def test_nobody_knows_the_time(self):
        """After an empty battery the clock may be wrong, and an alarm with it: the network says it soon, but not to a phone that sleeps."""
        from kitelife import device
        s, up, asked = self.life.sleeper, [100], []
        self.keep(device, "TIMESYNC", self.root + "/timesync")
        self.keep(device, "boot_clock", lambda: up[0])
        self.keep(device, "clock_unsure", device.clock_unsure)
        self.life.ask_streams = lambda answer: answer([])
        s.call = lambda *args, **more: next(a for a in reversed(args) if callable(a))(None)
        self.life.front = type("Front", (), {"told": lambda self, rows: None, "stop": lambda self: None})()

        def held():
            asked.clear()
            s.gather(lambda: asked.append([k for k, _a, _t in s.found]))
            return asked[0]
        self.assertEqual(held(), [])                    # no timesyncd: nobody to wait for
        os.mkdir(self.root + "/timesync")
        self.assertEqual(held(), ["clock"])
        up[0] = policy.CLOCK_WAIT + 1
        self.assertEqual(held(), [])
        up[0] = 100
        self.put("timesync/synchronized", "")
        self.assertEqual(held(), [])

    def test_an_alarm_or_a_check_in_without_a_clock_chip(self):
        import time
        from kitelife import device
        self.keep(device, "set_alarm", lambda when, now=None: when is None)
        s = self.life.sleeper
        self.assertTrue(s.arm())
        s.wakes = {1: (":1.1", "x", time.time() + 900, "")}
        self.assertFalse(s.arm())
        s.wakes, s.next_checkin = {}, lambda: time.time() + 900
        self.assertTrue(s.arm())            # messages can wait

    def test_the_sign_in_screen(self):
        from kitelife import front
        self.keep(front, "ACCOUNT", "root")
        heard = []
        self.life.sleeper.inhibitors = heard.append
        self.life.set_screen = lambda on: setattr(self, "lit", on)
        f = front.Front(self.life)
        self.addCleanup(f.stop)
        dark = ("handle-power-key:idle", "Sign-in", "", "block", 0, 7)
        f.ask()
        heard[1](([dark],))
        self.assertIs(self.lit, False)
        heard[0](([],))                     # the older answer comes last
        self.assertIs(self.lit, False)
        for one in (("handle-power-key", "Sign-in", "", "block", 1000, 7), ("handle-power-key", "Sign-in", "", "delay", 0, 7),
                    ("sleep", "Sign-in", "", "block", 0, 7)):
            f.told([one])
            self.assertIs(self.lit, True)
        f.told([one, dark])
        self.assertIs(self.lit, False)
        f.told(None)                        # logind says nothing: awake, and asked again
        self.assertTrue(self.lit and f.timer)

    def test_a_sound_server_that_hangs(self):
        from gi.repository import GLib
        self.put("hangs", "#!/bin/sh\nexec sleep 60\n")
        os.chmod(self.root + "/hangs", 0o755)
        self.keep(service, "PWDUMP", self.root + "/hangs")
        loop, said = GLib.MainLoop(), []
        self.life.deaf = service.DEAF - 2

        def heard(streams):
            said.append(streams)
            self.life.ask_streams(heard) if len(said) < 2 else loop.quit()
        self.life.ask_streams(heard)
        GLib.timeout_add_seconds(15, loop.quit)
        loop.run()
        self.assertEqual(said, [None, []])

    def test_nothing_stays_paused(self):
        self.show("one", "two", "three")
        self.pause("two", "three")
        self.life.stop()
        self.assertFalse(any(cgroups.Group(k, self.life.base).asked_to_freeze() for k in cgroups.units(self.life.base)))

    def test_settings(self):
        from gi.repository import GLib
        self.life.do_SetPolicy(None, None, "brave-web.whatsapp.com__-Default", "checkin")
        self.assertEqual(self.life.policies, {"brave-browser": "checkin"})
        self.life.do_SetSetting(None, None, "checkins", "rarely")
        for name, value in (("checkins", "x"), ("checkins", 3), ("pause", 1), ("x", True)):
            self.assertRaises(ValueError, self.life.do_SetSetting, None, None, name, value)
        self.assertRaises(ValueError, self.life.do_SetPolicy, None, None, "one", "x")
        self.assertEqual(self.life.do_RequestBackground(None, None, "brave-browser", "always"), GLib.Variant("(b)", (False,)))
        self.assertEqual(self.life.do_RequestBackground(None, None, "two", "always"), GLib.Variant("(b)", (True,)))
        self.assertEqual(self.life.do_RequestBackground(None, None, "two", "always"), GLib.Variant("(b)", (False,)))
        again = service.Life(base=self.life.base)
        again.load()
        self.assertEqual((again.policies, again.settings["checkins"], "two" in again.asked),
                         ({"brave-browser": "checkin"}, "rarely", True))


if __name__ == "__main__":
    unittest.main()
