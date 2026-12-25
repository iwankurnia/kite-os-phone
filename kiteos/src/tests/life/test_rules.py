"""The rules of kitelife (policy.py, usage.py, windows.py): no clock, no bus,
no control group. Runs anywhere: python3 -m unittest discover tests/life"""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../packages/kite-mobile/usr/lib/kite/mobile"))
from kitelife import policy, usage, windows  # noqa: E402
from kitelife.policy import Facts, verdict  # noqa: E402


class Pausing(unittest.TestCase):
    def test_ten_seconds_after_it_left(self):
        self.assertEqual(verdict(Facts(left=100), 100), ("wait", 110))
        self.assertEqual(verdict(Facts(left=100), 109.9), ("wait", 110))
        self.assertEqual(verdict(Facts(left=100), 110), ("pause", None))

    def test_let_go_for_a_call_it_gets_its_time(self):
        self.assertEqual(verdict(Facts(left=100, grace=500), 495), ("wait", 500))

    def test_what_keeps_it_running(self):
        for facts, why in ((Facts(shown=True, left=0), "open"), (Facts(left=0, policy="always"), "always"),
                           (Facts(left=0, reasons=["sound"]), "sound"), (Facts(left=0, checking=True), "check-in"),
                           (Facts(left=0, had_window=False), "helper"), (Facts(left=0, shared_host=True), "helper")):
            self.assertEqual(verdict(facts, 1000), ("run", why))

    def test_somebody_chose_for_a_program_without_a_window(self):
        self.assertEqual(verdict(Facts(left=0, had_window=False, policy="paused"), 1000)[0], "pause")

    def test_web_apps_follow_their_browser(self):
        for app, owner in (("org.kiteos.Browser.app-mail.test", "org.kiteos.Browser"), ("org.kiteos.Browser", "org.kiteos.Browser"),
                           ("brave-hnpfjngllnobngcgfapefoaidbinmjnm-Default", "brave-browser"),
                           ("brave-web.whatsapp.com__-Default", "brave-browser"), ("brave-browser", "brave-browser"),
                           ("chrome-agimnkijcaahngcdmfeangaknmldooml-Profile_1", "google-chrome"),
                           ("google-chrome-stable", "google-chrome-stable"), ("kite-files", "kite-files"),
                           ("", "")):
            self.assertEqual(policy.owner(app), owner, app)

    def test_apps_in_one_process(self):
        self.assertEqual(policy.strongest(["paused", "always", None]), "always")
        self.assertEqual(policy.strongest([None, "checkin"]), "checkin")
        self.assertEqual(policy.strongest([]), "paused")


class CheckIns(unittest.TestCase):
    def test_growing_to_an_hour_in_the_dark(self):
        self.assertEqual([policy.gap("normal", n) for n in range(6)], [900, 900, 1800, 3600, 3600, 3600])

    def test_battery_saver_only_makes_it_longer(self):
        self.assertEqual(policy.gap("often", 0, saver=True), 3600)
        self.assertEqual(policy.gap("rarely", 0, saver=True), 7200)
        self.assertIsNone(policy.gap("never", 0, saver=True))

    def test_never_closer_than_chosen_and_on_the_shared_grid(self):
        for mode in ("often", "normal", "rarely"):
            for saver in (False, True):
                for last in range(900000, 900000 + 1800, 37):
                    due = policy.next_checkin(last, mode, 0, saver)
                    self.assertEqual(due % 900, 0)
                    gap = policy.gap(mode, 0, saver)
                    self.assertGreaterEqual(due - last, gap * 0.75 if gap == 900 else gap - 225)
                    self.assertLess(due - last, gap + 900)

    def test_a_late_one_does_not_skip_the_next(self):
        self.assertEqual(policy.next_checkin(900000 + 40, "often"), 900900)

    def test_overdue_is_now(self):
        self.assertEqual(policy.next_checkin(900000, "often", now=999999), 999999)

    def test_a_night(self):
        last, n, times = 0, 0, []
        while last < 8 * 3600:
            last = policy.next_checkin(last, "normal", n)
            n += 1
            times.append(last)
        self.assertEqual(times[:4], [900, 1800, 3600, 7200])
        self.assertLessEqual(len(times), 11)

    def test_riding_along(self):
        rides = policy.rides_along
        self.assertTrue(rides(1000, 300, 1200, "normal"))                   # nearly due
        self.assertFalse(rides(1000, 300, 3600, "normal"))                  # woken by a text at night
        self.assertTrue(rides(1000, 300, 3600, "normal", person=True))      # somebody looks
        self.assertFalse(rides(1000, 900, 3600, "normal", person=True))     # there was one just now
        self.assertFalse(rides(1000, 300, 3600, "normal", saver=True, person=True))
        self.assertFalse(rides(1000, 0, None, "never", person=True))


class Sleeping(unittest.TestCase):
    def setUp(self):
        self.s = policy.Sleep()
        self.s.allowed = True

    def test_five_seconds_after_the_screen(self):
        self.s.set_screen(False, 100)
        self.assertEqual(self.s.wait(100, 0), 5)
        self.assertEqual(self.s.wait(105, 0), 0)
        self.s.set_screen(True, 106)
        self.assertIsNone(self.s.wait(200, 0))

    def test_what_holds_it(self):
        self.s.set_screen(False, 0)
        self.s.set_holders([("call", "", "")], 1)
        self.assertIsNone(self.s.wait(100, 0))
        self.assertEqual(self.s.state(), "held")
        self.s.set_holders([], 100)
        self.assertEqual(self.s.wait(100, 0), policy.SETTLE)

    def test_the_charger(self):
        self.s.set_screen(False, 0)
        self.s.set_charging(True, 0)
        self.assertIsNone(self.s.wait(100, 0))
        self.assertEqual(self.s.state(), "charging")
        self.s.set_charging(False, 100)
        self.assertEqual(self.s.wait(100, 0), 5)

    def test_masked(self):
        self.s.allowed = False
        self.s.set_screen(False, 0)
        self.assertIsNone(self.s.wait(100, 0))
        self.assertEqual(self.s.state(), "off")

    def test_nothing_soon(self):
        self.s.set_screen(False, 0)
        self.s.due = 1010
        self.assertEqual(self.s.wait(100, 1000), 10.5)
        self.s.due = 2000
        self.assertEqual(self.s.wait(100, 1000), 0)

    def test_refusals_back_off_and_a_change_starts_anew(self):
        self.s.set_screen(False, 0)
        waits = []
        for _ in range(9):
            self.s.going = True
            self.s.woke("unknown", 1000, False)
            waits.append(self.s.wait(1000, 0))
        self.assertEqual(waits, [5, 10, 20, 40, 80, 160, 320, 600, 600])
        self.s.set_charging(True, 1000)
        self.assertEqual(self.s.failures, 0)

    def test_awake_long_enough_for_a_call_to_be_seen(self):
        self.s.set_screen(False, 0)
        self.s.woke("modem", 1000, True)
        self.assertEqual(self.s.wait(1000, 0), 5)


    def test_the_clock_chip_is_early_for_an_alarm(self):
        self.assertEqual(policy.wake_at([]), (None, ""))
        self.assertEqual(policy.wake_at([(5000, "alarm"), (4995, "check-in")]), (5000 - policy.ALARM_LEAD, "alarm"))
        self.assertEqual(policy.wake_at([(5000, "alarm"), (4000, "check-in")]), (4000, "check-in"))
        # woken for it the phone stays up until it rings, and for a while after
        self.assertLess(policy.ALARM_LEAD, policy.SOON)
        self.s.set_screen(False, 0)
        self.s.woke("alarm", 100, True)
        self.s.due = 5000
        self.assertGreater(self.s.wait(100, 5000 - policy.ALARM_LEAD), policy.ALARM_LEAD)
        self.s.due = None
        self.assertGreaterEqual(self.s.wait(100 + policy.ALARM_LEAD, 5000), 15)

    def test_a_modem_that_starts(self):
        busy = policy.radio_busy
        self.assertTrue(busy([], True) and busy([0], True) and busy([1], False) and busy([5], False) and busy([3], False))
        self.assertFalse(busy([], False))           # no modem at all
        for state in (-1, 2, 6, 7, 8, 11):          # no SIM card, its PIN, on, looking for a network, in one, connected
            self.assertFalse(busy([state], True), state)


class Memory(unittest.TestCase):
    def test_shortage(self):
        self.assertIsNone(policy.shortage(4000, 1000))
        self.assertEqual(policy.shortage(4000, 390), "low")
        self.assertEqual(policy.shortage(4000, 190), "very low")
        self.assertEqual(policy.shortage(4000, 700, 2000, 100), "low")
        self.assertEqual(policy.shortage(4000, 390, 2000, 100), "very low")
        self.assertIsNone(policy.shortage(0, 0))

    def test_who_ends_first(self):
        r = policy.Resting
        order = policy.ending_order([r("new", 90), r("chat", 5, "checkin"), r("old", 10), r("letter", 1, unsaved=True)])
        self.assertEqual(order, ["old", "new", "chat", "letter"])
        scores = policy.oom_scores(order)
        self.assertEqual(sorted(scores, key=scores.get, reverse=True), order)
        self.assertTrue(all(600 <= s <= 950 for s in policy.oom_scores([str(i) for i in range(40)]).values()))


class Windows(unittest.TestCase):
    OUT = {"id": 1, "wset-index": 1, "geometry": {"x": 0, "y": 0, "width": 360, "height": 740},
           "workarea": {"x": 0, "y": 36, "width": 360, "height": 704}}

    def view(self, n, **more):
        out = {"id": n, "role": "toplevel", "mapped": True, "output-id": 1, "wset-index": 1, "parent": -1,
               "geometry": {"x": 0, "y": 36, "width": 360, "height": 704}, "last-focus-timestamp": n}
        out.update(more)
        return out

    def test_the_one_on_top(self):
        self.assertEqual(windows.shown([self.view(1), self.view(2)], [self.OUT]), {2})
        self.assertEqual(windows.shown([self.view(1), self.view(2, minimized=True)], [self.OUT]), {1})
        self.assertEqual(windows.shown([self.view(1, minimized=True)], [self.OUT]), set())

    def test_small_windows_hide_nothing_and_parents_stay(self):
        small = {"x": 20, "y": 200, "width": 200, "height": 100}
        self.assertEqual(windows.shown([self.view(1), self.view(2, geometry=small)], [self.OUT]), {1, 2})
        self.assertEqual(windows.shown([self.view(1), self.view(5), self.view(9, parent=1)], [self.OUT]), {9, 1})

    def test_another_workspace_or_set(self):
        away = {"x": 360, "y": 0, "width": 360, "height": 740}
        self.assertEqual(windows.shown([self.view(1, geometry=away), self.view(2, **{"wset-index": 2})], [self.OUT]),
                         set())


class Accounts(unittest.TestCase):
    def book(self, ledger, t, level, screen=True, asleep=False, open_apps=(), back=(), used=None, total=0.0,
             charging=False, resting=None):
        ledger.book(1000000 + t, t, level, charging, screen, asleep, open_apps, back, used or {}, total, resting)

    def test_time_open_and_in_the_background(self):
        ledger = usage.Ledger()
        self.book(ledger, 0, 80.0, open_apps=["a"])
        self.book(ledger, 60, 80.0, open_apps=["b"], back=["a"], used={"a": 6.0}, total=8.0)
        self.book(ledger, 100, 78.0, screen=False, used={"a": 1.0, "b": 4.0}, total=5.0)
        self.book(ledger, 160, 78.0, screen=True, asleep=False)
        r = ledger.report(1000160)
        self.assertEqual(r["apps"]["a"][:4], [60, 40, 6.0, 1.0])
        self.assertEqual(r["apps"]["b"][:3], [40, 0, 4.0])
        self.assertEqual((r["totals"]["screen"], r["totals"]["dark"], r["totals"]["drop"]), (100, 60, 2.0))
        self.assertAlmostEqual(sum(row[usage.PERCENT] for row in r["apps"].values()), 2.0)

    def test_the_charger_is_not_a_use(self):
        ledger = usage.Ledger()
        self.book(ledger, 0, 50.0, charging=True, open_apps=["a"])
        self.book(ledger, 60, 55.0, open_apps=["a"], used={"a": 5.0}, total=5.0)
        self.assertEqual(ledger.report(1000060)["totals"]["drop"], 0)

    def test_over_the_hour_and_forgotten_after_two_days(self):
        ledger = usage.Ledger()
        self.book(ledger, 0, 50.0, screen=False, asleep=True)
        self.book(ledger, 7200, 49.0, screen=False, asleep=True)
        self.assertGreaterEqual(len(ledger.hours), 3)
        self.assertAlmostEqual(ledger.report(1007200)["totals"]["asleep"], 7200)
        self.book(ledger, 80 * 3600, 20.0)
        self.assertTrue(all(h >= (1000000 + 80 * 3600) // 3600 - 48 for h in ledger.hours))

    def test_a_noisy_gauge(self):
        ledger = usage.Ledger()
        for t, level in enumerate((50.0, 49.0, 49.5, 49.0, None, 48.0)):
            self.book(ledger, t * 10, level)
        self.assertAlmostEqual(ledger.report(1000050)["totals"]["drop"], 2.0)

    def test_a_night(self):
        ledger = usage.Ledger()
        start = time.mktime((2026, 12, 25, 23, 10, 0, 0, 0, -1))
        ledger.screen_off(start - 20000, 90.0)
        ledger.screen_on(start - 19000, 89.0)
        ledger.screen_off(start, 80.0)
        ledger.slept(start + 5, start + 900, "check-in")
        ledger.slept(start + 910, start + 27000, "alarm")
        ledger.screen_on(start + 27010, 77.0)
        night = ledger.last_night(start + 28000)
        self.assertEqual((night["from"], night["level"], night["end"], len(night["parts"])), (start, 80.0, 77.0, 2))
        other = usage.Ledger()
        other.load(ledger.saved(), start + 28000)
        self.assertEqual(other.last_night(start + 28000), night)

    def test_the_clock_is_set(self):
        """From 1970, where a phone with an empty battery begins, to now, during one minute in the dark."""
        now = 1798176000
        ledger = usage.Ledger()
        ledger.screen_off(3600, 80.0, clock=100)
        ledger.screen_on(now, 80.0, clock=160)
        self.assertEqual((ledger.dark[-1]["from"], ledger.dark[-1]["to"]), (now - 60, now))
        for hour in range(300):
            ledger._hour(now // 3600 - 200 + hour)
        ledger.book(now, 200, 80.0, False, True, False, [], [], {}, 0.0)
        ledger.book(now, 201, 80.0, False, True, False, [], [], {}, 0.0)
        self.assertLessEqual(len(ledger.hours), 192)
        self.assertLessEqual(ledger.report(now, 48)["totals"]["screen"], 2)

    def test_a_damaged_file(self):
        now = 1000000
        for bad in (None, [], {"version": 1, "hours": [1], "levels": {}, "dark": "x"},
                    {"version": 1, "hours": {"277": {"totals": {"screen": "x"}, "apps": {"a": [1]}}, "-1": 3},
                     "levels": [[1], [float("nan"), 2]], "dark": [{"from": 5, "to": 1, "parts": []}, 3]}):
            ledger = usage.Ledger()
            ledger.load(bad, now)
            ledger.report(now)
            self.assertIsNone(ledger.last_night(now))


if __name__ == "__main__":
    unittest.main()
