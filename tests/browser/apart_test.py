#!/usr/bin/env python3
"""What a page's process is kept from (kitebrowser/shut.py, kite-web.c, kite-browser-sound): apart_test.py OUT (root, test container).

A second extension runs in the same process and sandbox as the page and does what somebody would who has found a hole in
the engine (taken_over.c): opens cameras and sound chips, records the microphone and what others play. With a real
PipeWire, its Pulse server and WirePlumber. And what a private tab tells the lock screen while it plays."""
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
LIB = REPO + "/kiteos/src/packages/kite-browser/usr/lib/kite/browser"
SHARE = REPO + "/kiteos/src/packages/kite-browser/usr/share/kite/browser"
MINE = "/tmp/lib"                               # the browser's own parts, and the intruder beside them
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True

PLAYS = ("<!doctype html><meta charset=utf-8><title>The secret film</title><video id=v src=/film.webm loop playsinline></video><script>"
         "if(location.search)navigator.mediaSession.metadata=new MediaMetadata({title:'The secret song',artist:'Somebody',album:'An album',"
         "artwork:[{src:'https://news.test/secret.png'}]})</script>")


def main():
    import engine_test
    import wayfire
    from probe import film
    out = sys.argv[1]
    film.make("/tmp/film.webm")
    with open("/tmp/film.webm", "rb") as f:
        data = f.read()
    page = engine_test.page

    def answer(host, path, headers, form=None):
        if path.startswith("/film.webm"):
            return data, [("Content-Type", "video/webm")], 200
        return (PLAYS, [], 200) if path.startswith("/plays") else page(host, path, headers, form)
    engine_test.page = answer
    engine_test.servers()
    shutil.copytree(LIB, MINE, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    subprocess.run("gcc -Wall -Wextra -Werror -Wno-deprecated-declarations -shared -fPIC %s/taken_over.c -o %s/extension/taken-over.so "
                   "$(pkg-config --cflags --libs webkit2gtk-web-extension-4.1 libpulse-simple)" % (HERE, MINE), shell=True, check=True)
    # Devices as WebKit looks for them, by name; files do as well, what counts is who may open them
    os.makedirs("/dev/snd", exist_ok=True)
    for name in ("video7", "video8", "media3", "v4l-subdev0", "snd/pcmC9D0c"):
        with open("/dev/" + name, "w", encoding="ascii"):
            pass
        os.chmod("/dev/" + name, 0o666)
    screen = wayfire.Wayfire(out + "/wayfire.log")
    env = wayfire.env(WAYLAND_DISPLAY=screen.display, KITE_BROWSER_LIB=MINE, KITE_BROWSER_SHARE=SHARE, PYTHONUNBUFFERED="1", RESULT=out)
    sys.exit(subprocess.run(["timeout", "-k", "5", "400"] + wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside"],
                            env=env, check=False).returncode)


def inside():
    sys.path.insert(0, MINE)
    log = open("/tmp/sound.log", "w", encoding="utf-8")
    if os.path.exists("/tmp/sound.first"):
        os.environ.update(GST_DEBUG="webkitpipewire*:5,webkit*capture*:4", GST_DEBUG_FILE="/tmp/gst.log", GST_DEBUG_NO_COLOR="1")
    open("/tmp/sound.first", "a", encoding="ascii").close()
    for program in ("pipewire", "wireplumber", "pipewire-pulse"):
        subprocess.Popen([program], stdout=log, stderr=log)
        time.sleep(1)
    subprocess.run(["pactl", "load-module", "module-null-sink", "sink_name=out"], check=True, stdout=log)
    subprocess.run(["pactl", "load-module", "module-null-sink", "media.class=Audio/Source/Virtual", "sink_name=mic", "channel_map=front-left,front-right"], check=True, stdout=log)
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gio, GLib, Gtk
    GLib.set_prgname("org.kiteos.Browser")
    app = Gtk.Application(application_id="org.kiteos.Browser", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    from kitebrowser import engine as eng, shut, store
    from gi.repository import WebKit2
    shut.decoders = lambda folder="/dev": ["video8"]
    loop, bad = GLib.MainContext.default(), []

    def until(condition, seconds=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not condition():
            loop.iteration(False) or time.sleep(0.005)
        return bool(condition())

    def check(name, good, *facts):
        print("ok  " if good else "FAIL", name, *(str(f)[:700] for f in facts if not good), flush=True)
        if not good:
            bad.append(name)
    home = "/tmp/apart"
    remembered = store.Store(home + "/data")
    e = eng.Engine(remembered, home + "/data", home + "/cache")
    window, stack = Gtk.Window(), Gtk.Stack()
    window.add(stack)
    window.show_all()
    answers, events = [], []

    def new(url, private=False):
        tab = eng.Tab(e, url, private=private)

        def on(name, *args):
            events.append((name, *args))
            return True
        tab.on = on
        view = tab.show()
        view.connect("user-message-received", lambda _v, m: m.get_name() == "tried" and (answers.append(dict(
            w.split("=", 1) for w in m.get_parameters().unpack().replace("Connection ", "Connection-").split())) or True))
        stack.add(view)
        view.show()
        stack.set_visible_child(view)
        until(lambda: not tab.loading and tab.there and tab.process and tab.progress >= 1)
        return tab

    def tried(tab):
        answers.clear()
        tab.view.send_message_to_page(WebKit2.UserMessage.new("try", None), None, None)
        until(lambda: answers, 30)
        return answers[0] if answers else {}

    def js(tab, script):
        answer = []
        tab.view.evaluate_javascript(script, -1, None, None, None, lambda v, r: answer.append(v.evaluate_javascript_finish(r).to_string()))
        until(lambda: answer)
        return answer[0] if answer else None

    page = new("https://news.test/")
    got = tried(page)
    print("     a page's process that tries:", got, flush=True)
    shut_away = [n for n in ("/dev/video7", "/dev/media3", "/dev/v4l-subdev0", "/dev/snd/pcmC9D0c") if got.get(n) != "shut"]
    check("the cameras and the sound chips are shut away from it", got and not shut_away, shut_away, got)
    check("the film decoder, and everything else, is not", all(got.get(n) == "open" for n in ("/dev/video8", "/dev/null", "/usr/lib/os-release", "/proc/self/status")), got)
    check("it cannot record the microphone, nor what others play", got.get("microphone") == "refused" and got.get("others") == "refused", got)
    check("but it can play", got.get("play") == "yes", got)

    # with a yes
    WANTS = "navigator.mediaDevices.getUserMedia({audio:true}).then(s=>{window.s=s;document.title='hears '+s.getAudioTracks()[0].readyState},e=>{document.title='no: '+e});''"
    js(page, WANTS)
    until(lambda: [v for v in events if v[0] == "permission"])
    asked = [v for v in events if v[0] == "permission"]
    check("a page that asks for the microphone is asked about", asked and asked[0][1] == "microphone", events[-4:])
    if asked:
        asked[0][2](True)
        until(lambda: page.title.startswith(("hears", "no")))
        check("with a yes it hears", page.title == "hears live", page.title)
        until(lambda: page.captures(), 5)
        check("and that is known", page.captures())
        got = tried(page)
        check("(its process may, then)", got.get("microphone") == "heard", got)
        other = new("https://shop.test/")
        check("another page still may not", tried(other).get("microphone") == "refused", answers)
        page.go("https://news.test/later")
        until(lambda: not page.captures() and not page.listens and not page.loading)
        got = tried(page)
        check("nor the same one when it has gone on", got.get("microphone") == "refused", got.get("microphone"), page.process, e.sound.may)
        other.close()

    with open("/proc/%s/smaps_rollup" % e.sound.child.get_identifier(), encoding="ascii") as f:
        print("     what stands between takes", next(line.split()[1] for line in f if line.startswith("Pss:")), "kB")
    # the helper falls over
    os.kill(int(e.sound.child.get_identifier()), 9)
    until(lambda: False, 2.5)
    check("sound comes back after a crash of what stands between", tried(page).get("play") == "yes", answers)
    # a camera: PipeWire's, by the portal, which keeps one answer for the whole browser
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def portal_says():
        try:
            found = bus.call_sync("org.freedesktop.impl.portal.PermissionStore", "/org/freedesktop/impl/portal/PermissionStore",
                                  "org.freedesktop.impl.portal.PermissionStore", "Lookup", GLib.Variant("(ss)", ("devices", "camera")), None, 0, 3000, None).unpack()
            return found[0].get(shut.PAGES)
        except GLib.Error as why:
            return why.message
    subprocess.Popen(["gst-launch-1.0", "-q", "videotestsrc", "is-live=true", "!", "video/x-raw,format=YUY2,width=640,height=480,framerate=30/1", "!", "pipewiresink", "mode=provide",
                      "stream-properties=props,media.class=Video/Source,media.role=Camera,node.name=testcam,node.description=Test"], stdout=log, stderr=log)
    until(lambda: False, 3)
    # the browser itself has been let look for cameras, as the shell's card does it the first time ("" is its name here: no scope)
    bus.call_sync("org.freedesktop.impl.portal.PermissionStore", "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore",
                  "SetPermission", GLib.Variant("(sbssas)", ("devices", True, "camera", "", ["yes"])), None, 0, 3000, None)
    from kitebrowser import memory
    with open("/proc/%d/root/.flatpak-info" % memory.processes()[page.process], encoding="utf-8") as f:
        said = f.read()
    check("pages have a name of their own for the portals", "name=%s\n" % shut.PAGES in said, said)
    check("and the browser has kept its", GLib.get_prgname() == "org.kiteos.Browser" and Gio.Application.get_default() is app, GLib.get_prgname())
    events.clear()
    films = new("https://shop.test/")

    def bus_of(tab):
        pid = memory.processes().get(tab.process)
        with open("/proc/%s/environ" % pid, "rb") as f:
            env = dict(line.partition("=")[::2] for line in f.read().decode(errors="replace").split("\0"))
        address = env.get("DBUS_SESSION_BUS_ADDRESS", "")
        path = address.partition("path=")[2].partition(",")[0]
        there = os.path.exists("/proc/%s/root%s" % (pid, path))
        print("     its bus:", address, there, "proxies", subprocess.run("ps -eo pid,stat,args | grep -c [x]dg-dbus-proxy", shell=True, capture_output=True, text=True, check=False).stdout.strip(),
              os.listdir(os.environ["XDG_RUNTIME_DIR"]), {k: v for k, v in env.items() if k.startswith(("GST", "XDG_R"))}, flush=True)
    bus_of(page)
    bus_of(films)
    js(films, WANTS.replace("audio:true", "video:true").replace("getAudioTracks", "getVideoTracks").replace("hears", "sees"))
    until(lambda: [v for v in events if v[0] == "permission"], 10)
    asked = [v for v in events if v[0] == "permission"]
    check("a page asks for the camera", asked and asked[0][1] == "camera", events[-3:], films.title)
    if not asked:
        subprocess.run("gdbus call --session -d org.freedesktop.portal.Desktop -o /org/freedesktop/portal/desktop -m org.freedesktop.DBus.Properties.Get org.freedesktop.portal.Camera IsCameraPresent;"
                       "pw-dump | grep -E 'media.role|media.class|node.name|testcam'; tail -n 25 /tmp/sound.log; tail -n 25 /tmp/gst.log", shell=True, check=False)
    if asked:
        asked[0][2](True)
        until(lambda: films.title.startswith(("sees", "no")), 15)
        check("with a yes it sees", films.title == "sees live", films.title)
        check("while a page films the portal says yes for pages", portal_says() == ["yes"], portal_says(), films.title)
        films.go("https://shop.test/later")
        until(lambda: not films.films and not films.loading)
        until(lambda: portal_says() == ["no"], 3)
    check("and no when it has gone", portal_says() == ["no"], portal_says())
    films.close()
    page.close()

    # --- what plays, in the shade and on the lock screen

    def players():
        names = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", None, None, 0, 2000, None).unpack()[0]
        return [n for n in names if n.startswith("org.mpris.MediaPlayer2.")]
    sys.path[:0] = [REPO + "/kiteos/src/packages/kite-shell/usr/lib/kite/shell"]
    from kiteshell import mpris                 # what the shell and the lock screen ask with
    heard = []
    listen = mpris.Players(lambda: heard.append(json.dumps(listen.players)))
    listen.start()
    for private in (False, True):
        for path in ("/plays", "/plays?named"):
            heard.clear()
            tab = new("https://news.test" + path, private=private)
            js(tab, "v.play();''")
            bus_of(tab)
            until(lambda: listen.current() is not None, 8)
            until(lambda: False, 1)
            now = listen.current()
            print("     %s%s: %s" % ("private " if private else "", path, now and {k: now[k] for k in ("title", "artist", "album", "art", "status")}), flush=True)
            if path == "/plays":                # KiteOS pauses no app that plays (kitelife): it has to know whose sound this is
                e.facts()
                sys.path[:0] = [REPO + "/kiteos/src/packages/kite-mobile/usr/lib/kite/mobile"]
                from kitelife import activity
                playing = activity.streams(subprocess.run(["pw-dump"], capture_output=True, text=True, check=False).stdout) or []
                check("its sound is known as this page's" + (", in a private tab" if private else ""), [s[1] for s in playing if s[0] == "sound"] == [tab.pid], playing, tab.pid)
            if not private:
                check("what plays has its name" + path[6:], now and now["title"] in ("The secret film", "The secret song", "news.test"), now, players(), tab.title)
            else:                               # (WebKit names nothing of a private session, and so tells of no player at all)
                told = [h for h in heard if "secret" in h or "Somebody" in h or "An album" in h or "news.test" in h]
                check("but none in a private tab" + path[6:], not told and js(tab, "String(v.paused)") == "false", told[:1], js(tab, "String(v.paused)"))
            tab.close()
            until(lambda: not players(), 8)
    e.close()
    print("apart: " + ("all good" if not bad else "FAILED: " + "; ".join(bad)), flush=True)
    os._exit(1 if bad else 0)


if __name__ == "__main__":
    inside() if sys.argv[1] == "--inside" else main()
