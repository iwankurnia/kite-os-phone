"""kitelife's part of web apps: whose turn it is, how a round goes, what a night costs. The browser is played: it says how long
each look took. The real one is in tests/browser/webapps_test.py (kite-os-phone) and vm/inside.py."""
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGES = os.path.join(HERE, "../../packages")
sys.path.insert(0, os.path.join(PACKAGES, "kite-mobile/usr/lib/kite/mobile"))
sys.path.insert(0, os.path.join(PACKAGES, "kite-shell/usr/lib/kite/shell"))
sys.path.insert(0, os.path.join(PACKAGES, "kite-shell/usr/lib/kite/webapps"))
os.environ["KITE_WEBAPPS_LIB"] = os.path.join(PACKAGES, "kite-shell/usr/lib/kite/webapps")
os.environ["KITE_WEBAPPS_HOST"] = os.path.join(PACKAGES, "kite-browser/usr/share/kite/webapps/host.json")
from kitelife import policy, webapps  # noqa: E402
from kitewebapps import rules, store  # noqa: E402

MIDNIGHT = 1_800_000_000 // 900 * 900


class World:
    """Time that goes when it is told to; a phone in the dark, on battery."""

    def __init__(self, test):
        folder = tempfile.TemporaryDirectory()
        test.addCleanup(folder.cleanup)
        for name in ("CONFIG", "DATA", "STATE", "CACHE"):
            os.environ["XDG_%s_HOME" % name] = os.path.join(folder.name, name)
        self.now, self.up, self.asked, self.took, self.cut, self.wakes = MIDNIGHT, 5000.0, [], {}, [], 0
        self.life = types.SimpleNamespace(settings={"checkins": "normal"}, screen=False, stopped=False, system=None, bus=None,
                                          daemon=types.SimpleNamespace(power_state="balanced"), find=lambda _n: [], changed=lambda *_a: None)
        self.metered = 0
        self.sleeper = types.SimpleNamespace(life=self.life, dark_checks=0, saver=lambda: self.life.daemon.power_state == "saving", web_checked=lambda: None,
                                             call=lambda *a, **_k: a[-1]((self.metered,)), plan_checkin=lambda: None, look=lambda: None)
        clock, webapps.time = webapps.time, types.SimpleNamespace(time=lambda: self.now)
        test.addCleanup(lambda: setattr(webapps, "time", clock))
        real, store.now = store.now, lambda: self.now
        test.addCleanup(lambda: setattr(store, "now", real))
        self.webs = webapps.WebApps(self.sleeper, clock=lambda: self.up)
        self.webs.store, self.webs.rules, self.webs._ask = store, rules, self.ask

    def go(self, seconds):
        self.now += seconds
        self.up += seconds

    def ask(self, method, what, _seconds, answer):
        ident = what.unpack()[0]
        began = self.now
        self.asked.append((ident, began - MIDNIGHT))
        self.go(self.took.get(ident, 25))
        if ident in self.cut:
            self.cut.remove(ident)
            store.note(ident, running="check")
            return answer(None)
        state = store.state(ident)
        store.note(ident, when=began, took=self.now - began, result="ok", usual=rules.usual(state, self.now - began), running="")
        return answer("ok")

    def add(self, name, **more):
        ident = store.new_id(name, store.ids())
        store.save(dict(store.DEFAULTS, id=ident, name=name, url="https://%s.test/" % name, created=self.now - 86400, **{"background": "times", **more}))
        return ident

    def run(self, hours):
        """The phone sleeps until the next look, again and again."""
        self.webs.read()
        end = self.now + hours * 3600
        while True:
            due = self.webs.next()
            if due is None or due > end:
                self.go(max(0, end - self.now))
                return
            self.go(max(0, due - self.now))
            idents = self.webs.due()
            self.wakes += 1
            self.sleeper.dark_checks += 1
            if self.wakes > 500:
                raise AssertionError("it never rests: %r" % self.asked[-5:])
            if idents:
                self.webs.round(idents, None)


class Rounds(unittest.TestCase):
    def setUp(self):
        self.world = World(self)

    def test_a_night_with_four_chats(self):
        w = self.world
        for name, seconds in (("whatsapp", 70), ("telegram", 95), ("teams", 45), ("mail", 40)):
            w.took[w.add(name)] = seconds
        w.run(8)
        busy = sum(w.took[i] for i, _t in w.asked)
        print("\n     a night of 8 hours, four chats: woken %d times, %d looks, %d minutes of work" % (w.wakes, len(w.asked), busy // 60))
        self.assertLessEqual(w.wakes, 9)
        self.assertEqual({n for n in (sum(i == a for a, _t in w.asked) for i in w.took)}, {w.wakes})        # all at each waking up
        self.assertLessEqual(busy, 8 * 3600 * 0.08)

    def test_chosen_often_it_still_rests(self):
        w = self.world
        for n in range(4):
            w.took[w.add("chat%d" % n, every=15)] = 90
        w.life.settings["checkins"] = "often"
        w.run(8)
        busy = sum(w.took[i] for i, _t in w.asked)
        print("\n     the same four every 15 minutes: woken %d times, %d minutes of work" % (w.wakes, busy // 60))
        self.assertLessEqual(busy, 8 * 3600 / 10)            # a rest of ten times a round
        counts = [sum(i == a for a, _t in w.asked) for i in w.took]
        self.assertLessEqual(max(counts) - min(counts), 1)

    def test_no_waking_up_into_its_own_rest(self):
        """The rest after a round that ends a little after a quarter hour: the phone woke at that quarter hour and asked every second whether it was over."""
        for seconds in (*range(20, 420, 20), 92, 97, 180, 271):
            w = World(self)
            w.took[w.add("chat", every=15)] = seconds
            w.life.settings["checkins"] = "often"
            w.run(8)
            self.assertEqual(w.wakes, len(w.asked), seconds)

    def test_with_the_phones_other_check_ins(self):
        """On the quarter hours everything else uses."""
        w = self.world
        w.add("one", every=15)
        w.run(3)
        self.assertTrue(all((t - MIDNIGHT % 900) % 900 < 30 for _i, t in w.asked[1:]), w.asked)

    def test_cut_off_is_done_once_more_after_the_others(self):
        w = self.world
        one, two = w.add("one"), w.add("two")
        w.cut = [one, one, one]
        w.webs.read()
        done = []
        w.webs.round([one, two], lambda: done.append(1))
        self.assertEqual([i for i, _t in w.asked], [one, two, one])
        self.assertEqual((done, w.webs.busy), ([1], False))

    def test_the_clock_is_set(self):
        for by in (-30 * 86400, 30 * 86400, -4000):
            w = World(self)
            w.add("one")
            w.run(2)
            before = len(w.asked)
            w.now += by
            w.run(6)
            self.assertTrue(5 <= len(w.asked) - before <= 7, (by, w.asked))

    def test_battery_saver_paid_and_never(self):
        w = self.world
        ident = w.add("one")
        w.life.daemon.power_state = "saving"
        w.run(8)
        self.assertLessEqual(len(w.asked), 5)
        stay = w.add("chat", background="always")
        w.webs.read()
        self.assertFalse(w.webs.wants_browser())            # disconnected in Battery saver
        w.life.daemon.power_state = "balanced"
        self.assertTrue(w.webs.wants_browser())
        store.change(stay, background="off")
        store.change(ident, metered=False)
        w.metered, before = 1, len(w.asked)
        w.run(4)
        self.assertEqual(len(w.asked), before)              # and it did not ask again and again (World.run says so)
        w.metered = 0
        w.life.settings["checkins"] = "never"
        w.webs.read()
        self.assertIsNone(w.webs.next())

    def test_connected_is_looked_at_only_when_it_sleeps(self):
        w = self.world
        w.add("chat", background="always")
        w.webs.read()
        self.assertIsNotNone(w.webs.next())
        w.life.screen = True
        self.assertIsNone(w.webs.next())

    def test_settings(self):
        w = self.world
        ident = w.add("chat", background="off", notifications=False)
        name = "kite-webapp-" + ident
        self.assertEqual(w.webs.way(name), policy.PAUSED)
        self.assertTrue(w.webs.set_way(name, policy.CHECKIN))
        app = store.load(ident)
        self.assertEqual((app["background"], app["notifications"], w.webs.way(name)), ("times", True, policy.CHECKIN))
        self.assertFalse(w.webs.set_way("org.kiteos.Browser", policy.CHECKIN))
        self.assertIsNone(w.webs.way("kite-webapp-../../x"))
        self.assertEqual(policy.owner(name), "org.kiteos.Browser")

    def test_a_connected_browser_goes_on_and_holds_nothing(self):
        facts = policy.Facts(left=0, connected=True, policy=policy.PAUSED)
        self.assertEqual(policy.verdict(facts, 100), ("run", "connected"))
        self.assertEqual(policy.verdict(policy.Facts(left=0, policy=policy.PAUSED), 100), ("pause", None))

    def test_a_browser_that_ends_is_not_started_at_once_for_ever(self):
        w = self.world
        w.add("chat", background="always")
        w.webs.read()
        waits = []
        w.webs.connect_later = waits.append
        for _n in range(6):
            w.webs.since = w.up
            w.webs.browser_gone()
        self.assertEqual(waits, [10, 60, 600, 1800, 1800, 1800])
        w.webs.browser_gone(by_a_person=True)
        self.assertEqual(waits[-1], 1800)


if __name__ == "__main__":
    unittest.main()
