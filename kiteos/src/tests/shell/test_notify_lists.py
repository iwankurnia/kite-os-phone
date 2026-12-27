"""Which cards make way for an open list or pop-up, and which never do
(kiteshell.notify): an alarm that rings would fall silent with its card."""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
from kiteshell import notify  # noqa: E402

FOLDER = os.path.dirname(notify.__file__)


def test_an_alarm_and_a_call_ring():
    ring = notify.Note(urgency=notify.CRITICAL, category="x-kite.clock")
    assert ring.ringing and notify.Note(urgency=notify.CRITICAL, category="call.incoming").ringing
    assert not notify.Note(urgency=notify.CRITICAL, category="device").ringing                 # battery very low
    assert not notify.Note(urgency=notify.NORMAL, category="x-kite.clock").ringing             # "Missed alarm"


def test_the_clock_says_so():
    with open(os.path.join(FOLDER, "..", "..", "apps", "kiteapps", "clockring.py"), encoding="utf-8") as f:
        assert '"category": GLib.Variant("s", "x-kite.clock")' in f.read()


def test_nothing_closes_a_ringing_card_by_itself():
    with open(notify.__file__, encoding="utf-8") as f:
        text = f.read()
    for name in ("shade", "suppress", "put"):
        body = re.search(r"        def %s\(self, \w+\):.*?(?=\n        def )" % name, text, re.S).group(0)
        for call in re.finditer(r"self\.close\(", body):
            before = body[:call.start()].splitlines()[-3:]
            assert any("stays_up" in line or "ringing" in line for line in before), name


def test_the_calendar_puts_cards_away_and_lets_them_come_again():
    with open(os.path.join(FOLDER, "clock.py"), encoding="utf-8") as f:
        text = f.read()
    assert text.count("popup.shade_toasts(True)") == 1 and text.count("popup.shade_toasts(False)") == 1
