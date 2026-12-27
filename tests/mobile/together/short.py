"""An app that is slow to draw as the keyboard goes has the whole screen again afterwards: tools/local run OUT --short

On 27 December 2026 Settings stood there as high as the keyboard had left it, Home under it, for good (image run
52137664378). Wayfire waits a tenth of a second for a program to take its new size. Whoever draws the old one once more
after that is taken to wish for it and is told so, and the plug-in's word that follows is too late in the same way. Here a
window takes long over each picture for a while, just as the keyboard goes."""
import os
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))


def window():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    w, field, state = Gtk.Window(title="slow"), Gtk.Entry(), {"until": 0, "ms": 0}
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    box.pack_start(field, False, False, 80)
    w.add(box)
    w.maximize()

    def draw(widget, _cr):
        if time.monotonic() < state["until"]:
            time.sleep(state["ms"] / 1000)
            GLib.idle_add(lambda: widget.queue_draw() and False)
        return False

    def busy(ms):
        state.update(until=time.monotonic() + 3, ms=ms)
        w.queue_draw()
        return True
    w.connect("draw", draw)
    for number, ms in ((signal.SIGUSR1, 130), (signal.SIGUSR2, 900)):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, busy, ms)
    w.connect("destroy", Gtk.main_quit)
    w.show_all()
    field.grab_focus()
    Gtk.main()


def main():
    import inside
    failed, s = [], inside.Session()

    def height():
        return max((v["geometry"]["height"] for v in s.call("window-rules/list-views") if v.get("mapped") and v.get("title") == "slow"), default=0)
    try:
        s.keyboard()
        app = s.start(["python3", os.path.abspath(__file__), "window"])
        s.wait(lambda: s.call("kite-mobile/state")["base"] == "app", 20, "the window did not come")
        s.still()
        whole = height()
        for turn in range(3):
            for number, words in ((signal.SIGUSR1, "130 ms"), (signal.SIGUSR2, "900 ms")):
                s.ask_keyboard("Show")
                s.wait(lambda: s.keyboard_top() and height() < whole - 150, 8, "the window made no room")
                time.sleep(.4)
                os.kill(app.pid, number)
                time.sleep(.05 * turn)
                s.ask_keyboard("Hide")
                time.sleep(3.5)
                end = time.monotonic() + 6
                while height() != whole and time.monotonic() < end:
                    time.sleep(.1)
                good = height() == whole
                print("%s %s a picture, turn %d: %d of %d" % ("ok  " if good else "FAIL", words, turn, height(), whole), flush=True)
                failed += [words] * (not good)
    finally:
        s.close()
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(window() if sys.argv[1:] == ["window"] else main())
