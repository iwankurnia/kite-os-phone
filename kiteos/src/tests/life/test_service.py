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
from kitelife import cgroups, service  # noqa: E402

MB = 1 << 20


class Compositor:
    Error = OSError

    def __init__(self):
        self.asked = []

    def call(self, method, data=None, timeout=0):
        self.asked.append((method, data))
        return {"result": "ok"}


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
