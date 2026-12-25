#!/usr/bin/python3
"""An app that uses the kit wrongly: in the tests it hears of it at once
(KITE_KIT_STRICT=1, an exception), a person's app goes on. Needs a Wayland
session; exit 1 when one of the two is not so."""
import os
import sys
import threading
import time

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/ui", "/usr/lib/kite/shell"]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402
import kitemobile as km  # noqa: E402
from kitemobile import metrics  # noqa: E402

km.Label("")                            # the toolkit is there
PAIR = [("a", "One"), ("b", "Two")]


def twice(window):
    page = window.push(km.Page("Twice"))
    window.push(page)


def used_sheet(window):
    sheet = km.Sheet(window, "Once").open()
    sheet.close()
    sheet.open()


def from_a_thread(window):
    said = []

    def work():
        try:
            window.push(km.Page.__new__(km.Page))
        except RuntimeError as e:
            said.append(e)
    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    if said:
        raise said[0]


CASES = {
    "a page that is open already": twice,
    "no page at all": lambda w: w.push(None),
    "back to a page that is not there": lambda w: w.pop(km.Page("Another")),
    "a state there is not": lambda w: km.Page("State").set_state("lost"),
    "a button without a name": lambda w: km.IconButton("list-add-symbolic", ""),
    "a choice there is not": lambda w: km.Chips(PAIR, active="c"),
    "a tab there is not": lambda w: w.show_tab("nowhere"),
    "two tabs of one name": lambda w: w.set_tabs([("a", "One"), ("a", "Two")]),
    "a sheet used twice": used_sheet,
    "GTK from a thread": from_a_thread,
}


def main(window):
    bad = 0
    for strict in (True, False):
        metrics.STRICT = strict
        for name, case in CASES.items():
            if not strict and case is from_a_thread:
                continue                # (an empty page: only the word about it counts)
            try:
                case(window)
                heard = ""
            except Exception as e:
                heard = "%s: %s" % (type(e).__name__, e)
            good = heard.startswith("RuntimeError") if strict else not heard
            bad += not good
            print("%-4s %-34s %-7s %s" % ("ok" if good else "FAIL", name, "tests" if strict else "people", heard), flush=True)
            end = time.monotonic() + 0.3
            while time.monotonic() < end:
                Gtk.main_iteration_do(False)
            while len(window.stack.pages) > 1:
                window.pop()
    window.push(km.Page("It goes on"))
    bad += len(window.stack.pages) != 2
    sys.stdout.flush()
    os._exit(1 if bad else 0)


if __name__ == "__main__":
    WINDOW = km.PhoneWindow(title="Wrong")
    WINDOW.push(km.Page("First"))
    WINDOW.show_all()
    GLib.timeout_add(400, main, WINDOW)
    Gtk.main()
