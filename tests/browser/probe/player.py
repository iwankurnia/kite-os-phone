#!/usr/bin/env python3
"""Does player.js still do on the real YouTube what it is made for? player.py OUT [FILM...] (root, in the test container, with the
internet). By hand, when adverts come back or a film does not play; no test runs it, as YouTube answers machines of a data centre as it likes.
For each film, with Shields up and down: what the player was told, and whether the film runs."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
PACKAGE = os.path.join(HERE, "../../../kiteos/src/packages/kite-browser/usr")
FILMS = ("jNQXAC9IVRw", "aqz-KE-bpKQ", "9bZkp7q19f0")           # the first one there ever was, Big Buck Bunny, one that very many have seen
ASK = """JSON.stringify((() => { const r = window.ytInitialPlayerResponse || {}, v = document.querySelector('video');
return {told: Object.keys(r).filter(k => /ad/i.test(k)), says: (r.playabilityStatus || {}).status, reason: (r.playabilityStatus || {}).reason,
advert: !!document.querySelector('.ad-showing, .ad-interrupting'), at: v ? +v.currentTime.toFixed(1) : null, stands: v ? v.paused : null, page: location.host, title: document.title.slice(0, 60)} })())"""


def main():
    import wayfire
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    with open(sys.argv[1] + "/player.log", "w", encoding="utf-8") as log:
        subprocess.run(["timeout", "400"] + wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside", *sys.argv[2:]],
                       env=wayfire.env(WAYLAND_DISPLAY=screen.display), check=False, stderr=log)
    with open(sys.argv[1] + "/player.log", encoding="utf-8") as log:
        print("".join(line for line in log if "Error" in line or "File" in line)[-2000:])
    screen.picture(sys.argv[1] + "/player.png")


def inside(films):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    sys.path.insert(0, PACKAGE + "/lib/kite/browser")
    os.environ["KITE_BROWSER_SHARE"] = PACKAGE + "/share/kite/browser"
    from kitebrowser import engine as eng, filters, store
    loop = GLib.MainContext.default()

    def until(condition, seconds=30):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not condition():
            loop.iteration(False) or time.sleep(0.005)
        return condition()
    home = "/tmp/player-profile"
    rules = filters.Filters(home + "/filters")
    rules.start()
    until(lambda: rules.main and not rules.building, 200)
    e = eng.Engine(store.Store(home + "/data"), home + "/data", home + "/cache", rules)
    window, stack = Gtk.Window(), Gtk.Stack()
    window.add(stack)
    window.show_all()
    for film in films:
        for shields in (True, False):
            tab = eng.Tab(e, "https://m.youtube.com/watch?v=" + film)
            tab.keep("shields", None if shields else False)
            view = tab.show()
            stack.add(view)
            view.show()
            stack.set_visible_child(view)
            until(lambda: tab.progress >= 1 and not tab.loading, 40)
            until(lambda: False, 4)
            answer = []

            def ask(script):
                answer.clear()

                def said(v, result):
                    try:
                        answer.append(v.evaluate_javascript_finish(result).to_string())
                    except GLib.Error as why:
                        answer.append(json.dumps({"error": why.message, "page": tab.there, "trouble": str(tab.trouble)}))
                view.evaluate_javascript(script, -1, None, None, None, said)
                until(lambda: answer, 10)
                return answer[0] if answer else json.dumps({"silent": tab.url, "trouble": str(tab.trouble), "progress": tab.progress})
            ask("(() => { const v = document.querySelector('video'); if (v) { v.muted = true; v.play(); } return '' })()")
            until(lambda: False, 10)
            print(film, "Shields up  " if shields else "Shields down", json.dumps(json.loads(ask(ASK)), ensure_ascii=False), flush=True)
            tab.close()
    os._exit(0)


if __name__ == "__main__":
    inside(sys.argv[2:] or FILMS) if sys.argv[1] == "--inside" else main()
