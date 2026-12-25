#!/usr/bin/python3
"""kite-browser that tells, on SIGUSR2, what its main loop is waiting for: every source with its name and how often
it has run since the signal before. For app_test.py."""
import collections
import signal
import sys

for folder in ("/usr/lib/kite/ui", "/usr/lib/kite/mobile", "/usr/lib/kite/browser"):
    sys.path.insert(0, folder)
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

counts = collections.Counter()
for name in ("timeout_add", "timeout_add_seconds", "idle_add"):
    real = getattr(GLib, name)

    def counted(*args, _real=real, _name=name, **more):
        args = list(args)
        spot = 0 if _name == "idle_add" else 1
        call = args[spot]
        where = getattr(call, "__qualname__", repr(call))
        code = getattr(call, "__code__", None)
        where += " %s:%d" % (code.co_filename.rsplit("/", 1)[-1], code.co_firstlineno) if code else ""

        def run(*a):
            counts[_name + " " + where] += 1
            return call(*a)
        args[spot] = run
        return _real(*args, **more)
    setattr(GLib, name, counted)
ticks = Gtk.Widget.add_tick_callback


def tick(widget, call, *data):
    def run(*a):
        counts["tick %s %s" % (type(widget).__name__, getattr(call, "__qualname__", call))] += 1
        return call(*a)
    return ticks(widget, run, *data)


Gtk.Widget.add_tick_callback = tick


def tell():
    context = GLib.MainContext.default()
    now = GLib.get_monotonic_time()
    print("SOURCES", dict(counts), flush=True)
    counts.clear()
    for number in range(1, 200000):
        source = context.find_source_by_id(number)
        if source is not None:
            ready = source.get_ready_time()
            print("SOURCE", number, source.get_name(), "in %d ms" % ((ready - now) // 1000) if ready >= 0 else "", source.get_priority(), flush=True)
    for window in Gtk.Window.list_toplevels():
        clock = window.get_frame_clock()
        print("CLOCK", type(window).__name__, window.get_mapped(), clock and clock.get_frame_counter(), flush=True)
    return True


GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, tell)
from kitebrowser.app import main  # noqa: E402

sys.exit(main())
