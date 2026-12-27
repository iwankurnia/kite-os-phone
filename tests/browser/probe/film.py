#!/usr/bin/env python3
"""Why a page with a film opens slowly: film.py OUT (root, in the test container). Each page says when it was drawn; GStreamer
writes down what it did meanwhile (OUT/film-*.log)."""
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
PACKAGE = os.path.join(HERE, "../../../kiteos/src/packages/kite-browser/usr")
DONE = ("<script>const m=(n)=>performance.mark(n);const v=document.querySelector('video');"
        "if(v)for(const k of ['loadstart','loadedmetadata','loadeddata','canplay','playing'])v.addEventListener(k,()=>m(k));"
        "addEventListener('load',()=>requestAnimationFrame(()=>requestAnimationFrame(()=>{m('painted');"
        "document.title='done '+[...performance.getEntriesByType('paint'),...performance.getEntriesByType('mark')].map(e=>e.name+' '+Math.round(e.startTime)).join(', ')})))</script>")
FILM = "<video src='/film.webm' muted autoplay playsinline controls style='width:100%%'></video>"
PAGES = {"plain": "", "film": FILM, "waits": FILM.replace(" autoplay", " preload=none"),
         "bare": FILM.replace(" autoplay", " preload=none").replace(" controls", ""), "silent": FILM.replace(" controls", "")}


def make(path):
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import Gst
    Gst.init(None)
    line = Gst.parse_launch("videotestsrc num-buffers=300 pattern=ball ! video/x-raw,width=1280,height=720,framerate=30/1 ! vp8enc deadline=1 cpu-used=8 "
                            "target-bitrate=1500000 keyframe-max-dist=60 ! webmmux name=m ! filesink location=%s "
                            "audiotestsrc num-buffers=430 samplesperbuffer=1024 ! audioconvert ! audioresample ! vorbisenc ! m." % path)
    line.set_state(Gst.State.PLAYING)
    message = line.get_bus().timed_pop_filtered(120 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    print("film:", message.type if message else None, message.parse_error() if message and message.type == Gst.MessageType.ERROR else "", flush=True)
    line.set_state(Gst.State.NULL)


def main():
    import engine_test
    import wayfire
    make("/tmp/film.webm")
    with open("/tmp/film.webm", "rb") as f:
        film = f.read()
    page = engine_test.page

    def answer(host, path, headers, form=None):
        if path.startswith("/film.webm"):
            return film, [("Content-Type", "video/webm")], 200
        if path.startswith("/page-"):
            return "<!doctype html><meta charset=utf-8><title>x</title><h1>x</h1>" + PAGES[path[6:].split("?")[0]].replace("%%", "%") + DONE, [], 200
        return page(host, path, headers, form)
    engine_test.page = answer
    engine_test.servers()
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    quiet = {"GST_PLUGIN_FEATURE_RANK": "jackaudiosink:NONE,oss4sink:NONE,openalsink:NONE,osssink:NONE"}     # (no sound server here)
    for name, more in (("first", {}), ("the package's list", {}), ("again", {}), ("no useless sinks", quiet), ("told", {"GST_DEBUG": os.environ.get("GST_DEBUG") or
                       "2,GST_REGISTRY:4,GST_PLUGIN_LOADING:4,GST_STATES:3,GST_ELEMENT_FACTORY:4,webkit*:4,pulse:5", "GST_DEBUG_NO_COLOR": "1"})):
        if name == "the package's list":       # nothing in the account, and what DEBIAN/postinst makes
            subprocess.run("rm -rf /home/kite/.cache/gstreamer-1.0 /tmp/film-profile", shell=True, check=True)
            subprocess.run(["sh", PACKAGE + "/../DEBIAN/postinst", "triggered"], check=True)
            print("     the package's list:", os.listdir("/var/cache/kite-browser"), flush=True)
        with open("%s/film-%s.log" % (sys.argv[1], re.sub("[^a-z]+", "-", name)), "w", encoding="utf-8") as log:
            subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside", name],
                           env=wayfire.env(WAYLAND_DISPLAY=screen.display, **more), timeout=300, check=False, stderr=log)


def inside(name):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    sys.path.insert(0, PACKAGE + "/lib/kite/browser")
    os.environ["KITE_BROWSER_SHARE"] = PACKAGE + "/share/kite/browser"
    from kitebrowser import engine as eng, store
    loop = GLib.MainContext.default()

    def until(condition, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not condition():
            loop.iteration(False) or time.sleep(0.002)
    home = "/tmp/film-profile"
    e = eng.Engine(store.Store(home + "/data"), home + "/data", home + "/cache")
    print("== %s; lists of codecs: %s" % (name, os.listdir(eng.media_folder())), flush=True)
    window = Gtk.Window()
    stack = Gtk.Stack()
    window.add(stack)
    window.show_all()
    n = 0
    for kind in ("plain", "film", "film", "waits", "bare", "silent", "plain", "film", "bare"):
        n += 1
        tab = eng.Tab(e, "https://s%d.test/page-%s" % (n, kind))
        began = time.monotonic()
        view = tab.show()
        stack.add(view)
        view.show()
        stack.set_visible_child(view)
        until(lambda: re.match("done", view.get_title() or ""))
        print("%-6s %4d ms from the command; %s" % (kind, 1000 * (time.monotonic() - began), view.get_title()), flush=True)
        print("-------- %s" % kind, file=sys.stderr, flush=True)
        until(lambda: False, 1.5)
        tab.close()
    made = []
    eng.media_register(lambda: made.append(1))
    until(lambda: made)
    os._exit(0)


if __name__ == "__main__":
    inside(sys.argv[2]) if sys.argv[1] == "--inside" else main()
