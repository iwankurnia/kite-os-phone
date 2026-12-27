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
import types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PACKAGES = REPO + "/kiteos/src/packages"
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
    env = wayfire.env(WAYLAND_DISPLAY=screen.display, KITE_BROWSER_LIB=MINE, KITE_BROWSER_SHARE=SHARE, PYTHONUNBUFFERED="1", RESULT=out, XDG_CURRENT_DESKTOP="KiteOS")
    shutil.copy(PACKAGES + "/kite-mobile/usr/share/xdg-desktop-portal/portals/kite-phone.portal", "/usr/share/xdg-desktop-portal/portals/")
    # The portal offers a camera only where somebody can ask for it (the interface "Access"): KiteOS's own list says who
    subprocess.run(wayfire.USER + ["install", "-D", "-t", "/home/kite/.config/xdg-desktop-portal", REPO + "/kiteos/src/packages/kite-shell/usr/share/xdg-desktop-portal/kiteos-portals.conf"], check=True)
    sys.exit(subprocess.run(["timeout", "-k", "5", "400"] + wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside"],
                            env=env, check=False).returncode)


def inside():
    sys.path.insert(0, MINE)
    log = open("/tmp/sound.log", "w", encoding="utf-8")
    os.environ.update(GST_DEBUG="webkitpipewire*:5", GST_DEBUG_NO_COLOR="1")
    for program in ("pipewire", "wireplumber", "pipewire-pulse"):
        subprocess.Popen([program], stdout=log, stderr=log, env=dict(os.environ, WIREPLUMBER_DEBUG="3,s-client:4,m-portal*:4"))
        time.sleep(1)
    subprocess.run(["pactl", "load-module", "module-null-sink", "sink_name=out"], check=True, stdout=log)
    subprocess.run(["pactl", "load-module", "module-null-sink", "media.class=Audio/Source/Virtual", "sink_name=mic", "channel_map=front-left,front-right"], check=True, stdout=log)
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gio, GLib, Gtk
    GLib.set_prgname("org.kiteos.Browser")
    app = Gtk.Application(application_id="org.kiteos.Browser", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    # The phone's shell, as far as the portal asks it
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    os.environ.update(KITE_SHELL_LIB=PACKAGES + "/kite-shell/usr/lib/kite/shell", KITE_UI_DIR=PACKAGES + "/kite-shell/usr/lib/kite/ui",
                      KITE_MOBILE_SHARE=PACKAGES + "/kite-mobile/usr/share/kite/mobile")
    sys.path.append(PACKAGES + "/kite-mobile/usr/lib/kite/mobile")
    from phoneshell import ask
    ask.Access(types.SimpleNamespace(locked=False), bus)
    Gio.bus_own_name_on_connection(bus, "org.kiteos.Browser", Gio.BusNameOwnerFlags.NONE, None, None)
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
    shut.listen(bus, e.may_film)
    e.camera_asks()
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
    # a camera: PipeWire's, by the portal, which asks the shell, which asks us. WebKit goes there before it asks anybody
    def portal_says():
        try:
            found = bus.call_sync("org.freedesktop.impl.portal.PermissionStore", "/org/freedesktop/impl/portal/PermissionStore",
                                  "org.freedesktop.impl.portal.PermissionStore", "Lookup", GLib.Variant("(ss)", ("devices", "camera")), None, 0, 3000, None).unpack()
            return found[0].get(shut.PAGES)
        except GLib.Error as why:
            return why.message
    # (this one does not outlive those who have looked through it: a new one then)
    camera = subprocess.Popen(["sh", "-c", "while :; do gst-launch-1.0 -q videotestsrc is-live=true ! video/x-raw,format=YUY2,width=640,height=480,framerate=30/1 ! pipewiresink mode=provide "
                               "stream-properties=props,media.class=Video/Source,media.role=Camera,node.name=testcam,node.description=Test; sleep .2; done"],
                              stdout=log, stderr=log, env={k: v for k, v in os.environ.items() if k != "GST_DEBUG"}, start_new_session=True)

    def camera_there():
        return "testcam" in subprocess.run(["pw-cli", "ls", "Node"], capture_output=True, text=True, check=False).stdout
    until(lambda: False, 3)
    from kitebrowser import memory
    with open("/proc/%d/root/.flatpak-info" % memory.processes()[page.process], encoding="utf-8") as f:
        said = f.read()
    check("pages have a name of their own for the portals", "name=%s\n" % shut.PAGES in said, said)
    check("and the browser has kept its", GLib.get_prgname() == "org.kiteos.Browser" and Gio.Application.get_default() is app, GLib.get_prgname())

    def wishes(tab, touched, answer=None):
        """The page wants the camera; what was asked, and what came of it. ANSWER: what a person says."""
        events.clear()
        if touched:
            tab.ime.touched = GLib.get_monotonic_time() // 1000
        js(tab, "window.s&&s.getTracks().forEach(t=>t.stop());document.title='-';''")
        until(lambda: False, 1)
        until(camera_there, 10)
        js(tab, WANTS.replace("audio:true", "video:true").replace("getAudioTracks", "getVideoTracks").replace("hears", "sees"))
        until(lambda: tab.title.startswith(("sees", "no")) or any(v[0] == "permission" for v in events), 15)
        questions = [v for v in events if v[0] == "permission"]
        if questions and answer is not None:
            questions[0][2](answer)
            until(lambda: tab.title.startswith(("sees", "no")), 15)
        return [v[1] for v in events if v[0] == "permission"], tab.title
    films = new("https://shop.test/")
    got = wishes(films, False)
    check("a page that nobody has touched hears of no camera, and nobody is asked", got[0] == [] and got[1].startswith("no"), got)
    got = wishes(films, True, True)
    check("one that was touched is asked about, once, and sees with a yes", got == (["camera"], "sees live"), got)
    if got[1] != "sees live":
        subprocess.run("gdbus call --session -d org.freedesktop.portal.Desktop -o /org/freedesktop/portal/desktop -m org.freedesktop.DBus.Properties.Get org.freedesktop.portal.Camera IsCameraPresent;"
                       "pw-dump | grep -E 'media.role|media.class|testcam'; grep -a 's-client\\|portal' /tmp/sound.log | tail -n 20", shell=True, check=False)
    stack.set_visible_child(page.view)
    got = wishes(page, True, False)
    check("another page is asked about by itself, and a no is one", got[0] == ["camera"] and got[1].startswith("no"), got)
    stack.set_visible_child(films.view)
    got = wishes(films, False)
    check("the first may still", got == ([], "sees live"), got)
    films.go("https://shop.test/later")
    until(lambda: films.there.endswith("/later") and not films.loading)
    until(lambda: False, 2)
    got = wishes(films, False)
    check("not when it has gone on", got[0] == [] and got[1].startswith("no"), got)
    until(lambda: portal_says() == ["ask"], 5)
    check("and the portal asks again", portal_says() == ["ask"], portal_says())
    films.close()
    page.close()
    os.killpg(camera.pid, 15)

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
