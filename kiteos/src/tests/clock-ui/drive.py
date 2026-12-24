"""Drive the real Clock window inside a headless cage (run by run.sh, with a
sandboxed HOME): every tab with timers, alarms, laps and cities in it, the
add and edit dialogs, light and dark, normal and small, text at 125 %.

systemd is never touched: the calls that would make units (sync_units,
schedule, cancel) are replaced by stand-ins that say they worked, so the
pages look as they do on a desktop with a user manager."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
APPS = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
OUT = sys.argv[1]
ONLY = sys.argv[2] if len(sys.argv) > 2 else ""

from kiteapps import clockdata as cd  # noqa: E402

cd.sync_units = lambda alarms, *a, **k: ([], [], True)
cd.schedule = lambda *a, **k: True
cd.cancel = lambda *a, **k: None

# -- what is in the window: a lived-in Clock --
now = time.time()
data = cd.load(cd.settings_path())
data["timers"] = [cd.new_timer(300, "Tea"), cd.new_timer(1500, "Focus"), cd.new_timer(600, "10 min"),
                  cd.new_timer(90, "Eggs"), cd.new_timer(5400, "Bread")]
cd.timer_start(data["timers"][1], now - 400)
data["timers"][2]["left"] = 222.0
data["alarms"] = [cd.new_alarm(6, 45, "Wake up", days=cd.WEEKDAYS),
                  cd.new_alarm(8, 30, "Weekend", days=cd.WEEKEND, on=False),
                  cd.new_alarm(14, 0, "Pick up the kids"),
                  cd.new_alarm(22, 15, "Bedtime", days=range(7))]
sw = data["stopwatch"]
cd.sw_start(sw, now - 200)
for t in (now - 171.2, now - 140.9, now - 102.33, now - 70.0, now - 39.5):
    cd.sw_lap(sw, t)
cd.sw_pause(sw, now - 12.34)
data["cities"] = [{"zone": "Europe/London", "name": "London"}, {"zone": "America/New_York", "name": "New York"},
                  {"zone": "Asia/Tokyo", "name": "Tokyo"}]
data["tab"] = "timer"
os.makedirs(os.path.dirname(cd.settings_path()), exist_ok=True)
cd.save(data, cd.settings_path())

loader = importlib.machinery.SourceFileLoader("kite_clock_app", os.path.join(APPS, "kite-clock"))
spec = importlib.util.spec_from_loader(loader.name, loader)
clock_app = importlib.util.module_from_spec(spec)
loader.exec_module(clock_app)
app = clock_app.make_app()

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

results = []


def check(label, cond):
    results.append((label, bool(cond)))
    print(("ok   " if cond else "FAIL ") + label, flush=True)


def pump(ms=60):
    end = time.time() + ms / 1000.0
    while True:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if time.time() >= end:
            break
        time.sleep(0.004)


def shot(name):
    pump(300)
    subprocess.run(["grim", os.path.join(OUT, name + ".png")], check=False)


def output(width, height, scale=1.0):
    subprocess.run(["wlr-randr", "--output", "HEADLESS-1", "--custom-mode", "%dx%d" % (width, height),
                    "--scale", "%g" % scale], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    pump(700)


def theme(mode):
    path = os.path.join(os.environ["XDG_CONFIG_HOME"], "kite", "shell.ini")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("[kite-shell]\ntheme_mode = %s\n" % mode)
    pump(900)


def with_dialog(open_it, name):
    """Open a modal dialog (OPEN_IT runs it), shoot it, cancel it."""
    def later():
        pump(400)
        for w in Gtk.Window.list_toplevels():
            if isinstance(w, Gtk.Dialog) and w.get_visible():
                # cage does not show a dialog over its window: draw it ourselves
                import cairo
                alloc = w.get_allocation()
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width, alloc.height)
                w.draw(cairo.Context(surface))
                surface.write_to_png(os.path.join(OUT, name + ".png"))
                w.response(Gtk.ResponseType.CANCEL)
        return False
    GLib.timeout_add(300, later)
    open_it()
    pump(100)


TABS = ("timer", "alarm", "stopwatch", "world")


def scenario(win):
    try:
        win.maximize()
        pump(800)
        for mode in ("light", "dark"):
            theme(mode)
            for i, tab in enumerate(TABS):
                win.show_tab(tab)
                shot("%02d-%s-%s" % (i + 1 + (0 if mode == "light" else 4), tab, mode))
        theme("light")
        win.show_tab("timer")
        cards = win.pages["timer"].cards
        focus, paused, bread = (cards[data["timers"][i]["id"]] for i in (1, 2, 4))
        check("a timer under an hour shows minutes and seconds (%s)" % paused.left.get_text(),
              paused.left.get_text() == "03:42")
        check("an hour-long timer keeps its hours (%s)" % bread.left.get_text(), bread.left.get_text() == "01:30:00")
        check("a running timer says when it rings (%s)" % focus.status_text.get_text(),
              ":" in focus.status_text.get_text() and focus.status_icon.get_visible())
        check("a paused timer says so", paused.status_text.get_text() == "Paused")
        check("only the running timer's card is marked running",
              focus.get_style_context().has_class("running") and not paused.get_style_context().has_class("running"))
        win.show_tab("stopwatch")
        sw_page = win.pages["stopwatch"]
        check("the lap table has its heading and five rows",
              sw_page.lap_head.get_visible() and len(sw_page.laps.get_children()) == 5)
        sw_page.do_reset()
        check("no laps, no heading", not sw_page.lap_head.get_visible() and not sw_page.laps.get_visible())
        win.show_tab("world")
        faces = [c.face for c in win.pages["world"].cards]
        check("every city has a clock face (%d)" % len(faces),
              len(faces) == 4 and all(f.get_allocated_width() >= 60 for f in faces))
        win.show_tab("alarm")
        with_dialog(lambda: win.pages["alarm"].edit(data["alarms"][0]["id"]), "09-alarm-edit")
        win.show_tab("timer")
        with_dialog(lambda: win.pages["timer"].add(), "10-timer-add")
        win.show_tab("world")
        with_dialog(lambda: win.pages["world"].add(), "11-city-add")
        win.unmaximize()
        output(400, 640)
        for i, tab in enumerate(TABS):
            win.show_tab(tab)
            shot("%02d-small-%s" % (12 + i, tab))
        output(1366, 768, 1.25)
        Gtk.Settings.get_default().set_property("gtk-xft-dpi", int(96 * 1.25 * 1024))
        win.maximize()
        pump(600)
        for i, tab in enumerate(TABS):
            win.show_tab(tab)
            shot("%02d-scale125-%s" % (16 + i, tab))
        check("no exception while driving", True)
    except Exception:
        traceback.print_exc()
        check("no exception while driving", False)
    failed = sum(1 for _l, ok in results if not ok)
    print("%d checks, %d failed" % (len(results), failed), flush=True)
    app.quit()
    return False


def main():
    GLib.timeout_add(1500, lambda: scenario(app.get_active_window()))
    app.run(["kite-clock"])


main()
