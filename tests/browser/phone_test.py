#!/usr/bin/env python3
"""What a phone's browser does beside showing pages: phone_test.py OUT [PART,...] (root, test container, KiteOS's packages
laid over /usr, a profile from prepare.py in /home/kite). Printing (to a real CUPS with a printer that is a program), a photo
for a page, downloads after a restart, sharing, the sign-in box of HTTP, known fraud, YouTube's player.

The program itself runs here in a phone's window under Wayfire, with a finger on the glass."""
import base64
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import engine_test  # noqa: E402

RUN = "/tmp/run"
PRINTED = "/tmp/printed"
TUBE = "www.youtube.com"
WANTS = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Send a photo</title><h1>Send a photo</h1>"
         "<input id=f type=file %s style='display:block;height:60px;width:300px'><script>f.onchange=async()=>{const a=[...f.files];"
         "document.title='got '+a.map(x=>x.name+' '+x.size+' '+x.type).join('; ')}</script>")
ANSWER = {"videoDetails": {"title": "Kites"}, "streamingData": {"formats": [1]}, "adPlacements": [{"x": 1}], "adSlots": [1], "playerAds": [1]}
PLAYER = ("<!doctype html><meta charset=utf-8><title>x</title><script>var ytInitialPlayerResponse = %s;"
          "const first = Object.keys(ytInitialPlayerResponse).join();"
          "fetch('/youtubei/v1/player').then(r => r.json()).then(async r => { const text = await (await fetch('/youtubei/v1/player')).text();"
          "document.title = JSON.stringify([first, Object.keys(r).join(), Object.keys(JSON.parse(text)).join(), JSON.parse('{\"a\":[1,null]}').a.length]) })</script>")


def main():
    import wayfire
    out, before = sys.argv[1], engine_test.page
    slow = []

    def answer(host, path, headers, form=None):
        if path.startswith("/wants"):
            return WANTS % ("accept='image/*' capture" if "camera" in path else "accept='image/*' multiple" if "many" in path else ""), [], 200
        if path.startswith("/members"):
            if headers.get("Authorization") == "Basic " + base64.b64encode(b"anna:Kite-over-the-sea-7").decode():
                return engine_test.PAGE % ("Members", "in"), [], 200
            return "", [("WWW-Authenticate", 'Basic realm="Members"')], 401
        if path.startswith("/slow"):
            slow.append(1)
            if len(slow) == 1:
                time.sleep(8)                   # (the browser is gone by then)
            return b"x" * 300000, [("Content-Disposition", "attachment; filename=kites.zip"), ("Content-Type", "application/zip")], 200
        if host == TUBE:
            return (json.dumps(ANSWER), [("Content-Type", "application/json")], 200) if path.startswith("/youtubei") else (PLAYER % json.dumps(ANSWER), [], 200)
        return before(host, path, headers, form)
    engine_test.page = answer
    engine_test.SITES.append(TUBE)
    engine_test.servers()
    import ssl
    import threading
    other = engine_test.Server(("127.0.0.1", 8443), engine_test.Handler)        # another server on the same host
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/tmp/ca/a.crt", "/tmp/ca/a.key")
    other.tls, other.socket = True, context.wrap_socket(other.socket, server_side=True, do_handshake_on_connect=False)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    os.makedirs(PRINTED, exist_ok=True)
    if not sys.argv[2:] or "print" in sys.argv[2]:
        with open(out + "/cups.log", "w", encoding="utf-8") as log:
            # (it says on the network that it is there, as a printer does: that takes the system's bus and Avahi)
            subprocess.run("mkdir -p /run/cups/certs /run/dbus && dbus-daemon --system --fork && avahi-daemon -D --no-drop-root --no-chroot --no-rlimits; sleep 1",
                           shell=True, stdout=log, stderr=log, check=False)
            subprocess.Popen(["cupsd", "-f"], stdout=log, stderr=log)
            subprocess.Popen(["ippeveprinter", "-p", "8631", "-k", "-d", PRINTED, "-f", "application/pdf,image/jpeg", "Kite test"],
                             stdout=log, stderr=log)
            for _ in range(20):
                time.sleep(0.5)
                if subprocess.run(["lpadmin", "-p", "Kite_test", "-E", "-v", "ipp://localhost:8631/ipp/print", "-m", "everywhere"], stdout=log, stderr=log, check=False).returncode == 0:
                    break
            subprocess.run(["lpstat", "-l", "-p", "-e"], stdout=log, stderr=log, check=False)
    screen = wayfire.Wayfire(out + "/wayfire.log")
    env = wayfire.env(WAYLAND_DISPLAY=screen.display, PYTHONUNBUFFERED="1", KITE_MOBILE="1", KITE_BROWSER_SOFTWARE="1", KITE_KIT_STRICT="1", RESULT=out)
    env["PATH"] = "/tmp/hands:" + env["PATH"]
    os.makedirs("/tmp/hands", exist_ok=True)
    for name, does in (("kite-share", '# takes --text, as KiteOS\'s\nprintf "%s\\n" "$@" > /tmp/shared'),
                       # Camera, without a camera: kitemedia/camera.py has its own test (tests/mobile/screens/camera-for-*)
                       ("kite-camera", 'echo "$*" > /tmp/camera; [ "$1" = --for ] || exit 3; [ -e /tmp/no-photo ] && exit 0; cp /tmp/kite.jpg "$3/Photo.jpg"; echo "$3/Photo.jpg"')):
        with open("/tmp/hands/" + name, "w", encoding="ascii") as f:
            f.write("#!/bin/sh\n%s\n" % does)
        os.chmod("/tmp/hands/" + name, 0o755)
    subprocess.run(["convert", "-size", "640x480", "xc:orange", "/tmp/kite.jpg"], check=False) if os.path.exists("/usr/bin/convert") else None
    if not os.path.exists("/tmp/kite.jpg"):
        from PIL import Image
        Image.new("RGB", (640, 480), "orange").save("/tmp/kite.jpg")
    os.chmod("/tmp/kite.jpg", 0o644)
    done = subprocess.run(["timeout", "-k", "5", "900"] + wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside", *sys.argv[2:]],
                          env=env, check=False)
    screen.picture(out + "/phone.png")
    if not sys.argv[2:] or "print" in sys.argv[2]:
        files = [(n, os.path.getsize(PRINTED + "/" + n)) for n in os.listdir(PRINTED)]
        print("     the printer has:", files)
        good = any(size > 2000 for _n, size in files)
        print("ok  " if good else "FAIL", "the page has arrived at the printer")
        done.returncode = done.returncode or (0 if good else 1)
    sys.exit(done.returncode)


def inside():
    only = [w for a in sys.argv[2:] for w in a.split(",")]
    for folder in ("/usr/lib/kite/ui", "/usr/lib/kite/mobile", "/usr/lib/kite/browser"):
        sys.path.insert(0, folder)
    subprocess.run(["gnome-keyring-daemon", "--unlock", "--components=secrets", "--daemonize"], input="204118", text=True, check=True, stdout=subprocess.DEVNULL)
    from kitebrowser import app as program, downloads, engine as eng, fraud, printing
    from gi.repository import GLib, Gtk
    loop, bad = GLib.MainContext.default(), []
    import faulthandler

    def until(condition, seconds=12):
        faulthandler.dump_traceback_later(120, exit=True)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            while loop.pending():
                loop.iteration(False)
            if condition():
                return True
            time.sleep(0.01)
        return bool(condition())

    def spend(seconds):
        until(lambda: False, seconds)

    def check(name, good, *facts):
        print("ok  " if good else "FAIL", name, *(str(f)[:600] for f in facts if not good), flush=True)
        if not good:
            bad.append(name)

    def section(name):
        if only and not any(w in name for w in only):
            return False
        print("--", name, flush=True)
        return True

    def requests(host, path=""):
        with open(engine_test.LOG, encoding="utf-8") as f:
            return [r for r in map(json.loads, f) if r["host"] == host and r["path"].startswith(path)]

    a = program.App()
    a.register(None)
    a.hold()
    a.activate()
    until(lambda: a.filters_ready, 60)
    browse, window = a.browse, a.browse.window_
    until(lambda: window.is_active(), 10)
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(RUN + "/wayfire.sock")

    def ask(method, **data):
        text = json.dumps({"method": method, "data": data}).encode()
        sock.sendall(struct.pack("<I", len(text)) + text)
        return json.loads(sock.recv(struct.unpack("<I", sock.recv(4, socket.MSG_WAITALL))[0], socket.MSG_WAITALL))

    def touch(x, y):
        ask("stipc/touch", finger=0, x=x, y=y)
        spend(0.08)
        ask("stipc/touch_release", finger=0)
        spend(0.3)

    def every(widget, kind):
        found = []

        def walk(w):
            if isinstance(w, kind) and w.get_mapped():
                found.append(w)
            if hasattr(w, "forall"):
                w.forall(walk)
        walk(widget)
        return found

    def words():
        return [w.get_text() for top in Gtk.Window.list_toplevels() for w in every(top, Gtk.Label)]

    def tap(text):
        """The finger on what says TEXT, wherever it stands."""
        until(lambda: any(text == w for w in words()), 6)
        for top in Gtk.Window.list_toplevels():
            for label in reversed(every(top, Gtk.Label)):       # (the last one: a sheet's button can say what its title says)
                if label.get_text() == text:
                    room = label.get_allocation()
                    x, y = label.translate_coordinates(label.get_toplevel(), room.width // 2, room.height // 2)
                    touch(x, y)
                    return True
        print("     there is no", text, "in", words())
        return False

    def js(script):
        answer = []

        def ready(view, result):
            try:
                answer.append(view.evaluate_javascript_finish(result).to_string())
            except GLib.Error as why:
                answer.append("error: " + why.message)
        browse.tab.view.evaluate_javascript(script, -1, None, None, None, ready)
        until(lambda: answer)
        return answer[0] if answer else None

    def at(what):
        x, y = json.loads(js("(()=>{const r=(%s).getBoundingClientRect();return JSON.stringify([r.x+r.width/2,r.y+r.height/2])})()" % what))
        ox, oy = browse.tab.view.translate_coordinates(browse.tab.view.get_toplevel(), 0, 0)
        touch(ox + x, oy + y)

    def go(url):
        browse.go(url)
        until(lambda: browse.tab.trouble or browse.tab.there.startswith(url) and not browse.tab.loading and browse.tab.progress >= 1)
        spend(0.4)
    folder = downloads.folder()
    os.makedirs(folder, exist_ok=True)

    if section("print"):
        go("https://kitefestival.test/")
        browse.menu()
        spend(0.6)
        tap("Print")
        until(lambda: browse.printing is not None and browse.printing.path, 20)
        sheet = browse.printing
        check("a page becomes pages", sheet is not None and sheet.path and sheet.pages.count >= 1, sheet and sheet.pages.words.get_text())
        if sheet and sheet.path:
            private_place = sheet.path.startswith(GLib.get_user_runtime_dir())
            check("which no disk has seen yet", private_place and not os.listdir(folder), sheet.path)
            until(lambda: sheet.looking.get_parent() is None, 30)
            until(lambda: "Kite test" in words(), 5)
            check("the printer in the house is found", any(n.startswith("Kite") for n in sheet.names if n != printing.PDF), sheet.names)
            a.window.get_window()
            sheet._choose(printing.PDF)
            before = sheet.pages.count
            sheet.across.set_active(True)
            until(lambda: sheet.path and sheet.button.get_sensitive(), 20)
            check("across it takes other pages", sheet.pages.count >= 1 and sheet.pages.picture.get_width() > sheet.pages.picture.get_height(), before, sheet.pages.count)
            spend(0.4)
            tap("Save")
            until(lambda: os.listdir(folder), 10)
            until(lambda: any("is in Downloads" in w for w in words()), 5)
            made = [n for n in os.listdir(folder) if n.endswith(".pdf")]
            text = subprocess.run(["pdftotext", os.path.join(folder, made[0]), "-"], capture_output=True, text=True, check=False).stdout if made else ""
            check("a PDF is in Downloads, with the page's words", made == ["Kite Festival 2027.pdf"] and "night flying" in text, os.listdir(folder), text[:200])
            check("and in the list", a.downloads.items and a.downloads.items[0].name == "Kite Festival 2027.pdf" and a.downloads.items[0].state == "done",
                  [i.name for i in a.downloads.items])
        until(lambda: browse.printing is None, 5)
        js("window.print();''")
        until(lambda: browse.printing is not None and browse.printing.path and browse.printing.looking.get_parent() is None, 40)
        sheet = browse.printing
        check("a page's own Print button opens the same", sheet is not None)
        if sheet:
            name = next((n for n in sheet.names if n.startswith("Kite")), None)
            if name:
                sheet._choose(name, True)
                sheet.copies.step(1)
                spend(0.4)
                tap("Print")
                until(lambda: any(w.startswith(("Sent to", "Not printed")) for w in words()), 30)
                said = [w for w in words() if w.startswith(("Sent to", "Not printed"))]
                check("the page goes to the printer", said and said[0].startswith("Sent to"), said, words()[-12:])
                check("which is the one the next time", a.store.get("print to") == name)
                spend(6)                        # (CUPS hands it on)
            else:
                sheet.sheet.close()
        check("and the page is still there", not browse.tab.trouble, browse.tab.trouble)
        if browse.printing is not None:
            browse.printing.sheet.close()
            spend(0.5)
        left = [n for n in os.listdir(GLib.get_user_runtime_dir() + "/kite-browser") if n.startswith("print-")]
        check("nothing of it is left behind", not left, left)
        for n in os.listdir(folder):
            os.unlink(os.path.join(folder, n))

    if section("a photo for a page"):
        pictures = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES) or os.path.expanduser("~/Pictures")
        os.makedirs(pictures, exist_ok=True)
        for n in range(3):
            subprocess.run(["cp", "/tmp/kite.jpg", pictures + "/kite-%d.jpg" % n], check=True)
        go("https://news.test/wants-camera")
        at("f")
        spend(0.6)
        check("a page that wants a photo: Camera, photos or files", {"Take a photo", "Choose from photos", "Choose from files"} <= set(words()), words())
        check("and that it wants the camera is said", any("asks for the camera" in w for w in words()), words())
        tap("Take a photo")
        until(lambda: browse.tab.title.startswith("got"), 10)
        check("the photo from Camera is with the page", re.match(r"got Photo\.jpg \d+ image/jpeg", browse.tab.title), browse.tab.title)
        check("Camera was asked for a photo", open("/tmp/camera", encoding="utf-8").read().startswith("--for photo /"))
        check("and is no leaving of the browser", a._errands == 0)
        open("/tmp/no-photo", "w", encoding="ascii").close()
        go("https://news.test/wants-camera?2")
        at("f")
        spend(0.6)
        tap("Take a photo")
        spend(1.5)
        check("put away: the page hears no", browse.tab.title == "Send a photo" and a._errands == 0, browse.tab.title, a._errands)
        os.unlink("/tmp/no-photo")
        go("https://news.test/wants-many")
        at("f")
        spend(0.6)
        check("without the wish for the camera nothing is said of it", not any("asks for the camera" in w for w in words()))
        tap("Choose from photos")
        spend(1.2)
        page = window.stack.top_page()
        check("the photos on the phone, to look at", page.title_label.get_text() == "Choose photos" and len(page.longs.items()) == 3, page.title_label.get_text())
        for cell in [c for c in page.longs.cells.values()][:2]:
            room = cell.get_allocation()
            x, y = cell.translate_coordinates(window, room.width // 2, room.height // 2)
            touch(x, y)
        check("two are chosen", page.title_label.get_text() == "2 chosen", page.title_label.get_text())
        tap("Choose")
        until(lambda: browse.tab.title.startswith("got"), 6)
        check("and are with the page", browse.tab.title.count("image/jpeg") == 2, browse.tab.title)
        # one that says where it was taken: the page is told no more than another app would be
        import struct
        whole = open("/tmp/kite.jpg", "rb").read()
        gps = b"Exif\0\0II*\0" + struct.pack("<IHHHIII", 8, 1, 0x8825, 4, 1, 26, 0) + struct.pack("<HHHI4sI", 1, 1, 2, 2, b"S", 0)
        with open(pictures + "/kite-1.jpg", "wb") as f:
            f.write(whole[:2] + b"\xff\xe1" + struct.pack(">H", len(gps) + 2) + gps + whole[2:])
        from kiteapps import place
        check("(the test's photo says where)", place.found(pictures + "/kite-1.jpg"))
        for turn, words_ in enumerate(("Share without the place", None)):
            go("https://news.test/wants-many?place%d" % turn)
            at("f")
            spend(0.6)
            tap("Choose from photos")
            spend(1.2)
            page = window.stack.top_page()
            for cell in list(page.longs.cells.values()):
                room = cell.get_allocation()
                touch(*cell.translate_coordinates(window, room.width // 2, room.height // 2))
            tap("Choose")
            until(lambda: "One of them says where it was taken" in words(), 6)
            check("it is asked whether the page may know", "Share with the place" in words(), words())
            if words_:
                tap(words_)
                until(lambda: browse.tab.title.startswith("got"), 6)
                made = [os.path.join(top, n) for top, _d, names in os.walk(os.path.expanduser("~/.cache/kite/share")) for n in names if n == "kite-1.jpg"]
                check("and it gets a copy that does not say so", browse.tab.title.count("image/jpeg") == 3 and made and not any(map(place.found, made)), browse.tab.title, made)
            else:
                window.back()
                spend(1.2)
                check("put away: the page hears no", browse.tab.title == "Send a photo" and a._errands == 0, browse.tab.title, a._errands)
        go("https://news.test/wants-many?2")
        at("f")
        spend(0.6)
        tap("Choose from photos")
        spend(0.8)
        window.back()
        spend(0.8)
        check("Back chooses nothing", browse.tab.title == "Send a photo" and window.stack.top_page() is browse and a._errands == 0, browse.tab.title)
        go("https://news.test/wants")
        at("f")
        spend(0.8)
        check("any file: the files at once", "Choose from photos" not in words() and a._errands == 1, words())
        for top in Gtk.Window.list_toplevels():
            if type(top).__name__ == "FileChooser":
                top.response(Gtk.ResponseType.CANCEL)
        spend(0.8)
        check("and that ends, too", a._errands == 0)

    if section("downloads after a restart"):
        go("https://news.test/")
        js("location.href='/file?token=secret';''")
        until(lambda: a.downloads.items and a.downloads.items[0].state == "done", 8)
        a.new_tab("https://shop.test/", private=True)
        until(lambda: browse.tab.private and browse.tab.there and not browse.tab.loading)
        js("location.href='/file?private';''")
        until(lambda: [i for i in a.downloads.items if i.private and i.state == "done"], 8)
        a.close_tab(browse.tab)
        go("https://news.test/")
        js("location.href='/slow';''")
        until(lambda: False, 2)
        # (what a killed browser leaves behind: the row says "running", the part lies there)
        coming = [i for i in a.downloads.items if i.state == "running"]
        a.store.download(None, time.time(), "news.test", "https://news.test/slow?again", folder + "/kites.zip", "kites.zip", 0, "running", "")
        for name in ("/kites.zip", "/kites.zip" + downloads.PART):
            with open(folder + name, "w", encoding="ascii") as f:
                f.write("half" if name.endswith("load") else "")
        for item in coming:
            a.downloads.stop(item)
        spend(0.5)
        fresh = downloads.Downloads()
        fresh.load(a.store)
        listed = {(i.name, i.state) for i in fresh.items}
        check("the list is there again", ("x\u202egnp.desktop".replace("\u202e", ""), "done") in listed or any(s == "done" for _n, s in listed), listed)
        rows = a.store.db.execute("SELECT * FROM downloads").fetchall()
        check("without private ones, and without the address of what has come", not [r for r in rows if "private" in str(r) or "shop.test" in str(r) or "secret" in str(r)], rows)
        cut = next((i for i in fresh.items if i.state == "cut"), None)
        check("one that was cut off says so, and its beginnings are gone", cut is not None and cut.again and cut.words().startswith("Not finished") and not os.path.exists(folder + "/kites.zip")
              and not os.path.exists(folder + "/kites.zip" + downloads.PART), listed, os.listdir(folder))
        a.downloads.items = fresh.items
        a.downloads.store = a.store
        a.show_downloads()
        spend(0.6)
        tap("kites.zip")
        until(lambda: any(i.name.startswith("kites") and i.state == "done" for i in a.downloads.items), 12)
        check("a tap tries again", os.path.exists(folder + "/kites.zip") and os.path.getsize(folder + "/kites.zip") == 300000, [(i.name, i.state, i.why) for i in a.downloads.items])
        check("which makes one entry of it, not two", [i.name for i in a.downloads.items].count("kites.zip") == 1 and [r[5] for r in a.store.downloads()].count("kites.zip") == 1, a.store.downloads())
        os.unlink(folder + "/kites.zip")
        a.downloads_page.fill_list()
        spend(0.2)
        check("a file that somebody has moved is not promised", "Not in Downloads any more" in words(), words())
        window.pop(browse)
        a.downloads.forget_since(0)
        check("cleared with the history", not a.store.downloads() and not a.downloads.items)

    if section("share"):
        from kitebrowser import sheets
        go("https://weather.test/")
        sheets.share(browse, browse.tab.url, browse.tab.title)
        until(lambda: os.path.exists("/tmp/shared"), 5)
        said = open("/tmp/shared", encoding="utf-8").read()
        check("a page is shared as every app shares", said == "--text\nWeather for the coast\nhttps://weather.test/\n", said)

    if section("sign-in box"):
        from kitebrowser import keeper, vault
        state = []
        a.keeper.vault.ready(state.append)
        until(lambda: state)
        check("the keyring is open", state == [vault.OPEN], state)
        a.keeper.vault._change(lambda c: c.update(logins=[], never=[]))
        a.keeper.vault.add("news.test", "anna", "Kite-over-the-sea-7", "")
        a.keeper.vault.add("shop.test", "else", "x", "")

        def box():
            """What the box of HTTP says and offers, put away again."""
            shown = until(lambda: any(w.startswith("Sign in to") for w in words()), 8)
            spend(0.6)
            said = words()
            if shown:
                tap("Cancel")
                spend(0.8)
            return said
        go("https://news.test/")
        js("let f=document.createElement('iframe');f.src='https://news.test:8443/members';document.body.append(f);''")
        said = box()
        check("another port is another server, also inside the page of the first", "Sign in to news.test:8443" in said and "anna" not in said, said)
        browse.go("https://news.test:8443/members")
        said = box()
        check("and by itself", "Sign in to news.test:8443" in said and "anna" not in said, said)
        browse.go("https://news.test/members?gone")
        until(lambda: any(w.startswith("Sign in to") for w in words()), 8)
        spend(0.6)
        browse.go("https://news.test/")
        check("a box goes with its page", until(lambda: not any(w.startswith("Sign in to") for w in words()), 5), words())
        a.keeper.vault.add("news.test:8443", "ben", "x", "")
        go("https://news.test/")
        browse.go("https://news.test:8443/members?2")
        said = box()
        check("it gets what is saved for it", "ben" in said and "anna" not in said, said)
        go("https://news.test/")
        browse.go("https://news.test/members")
        until(lambda: any(w.startswith("Sign in to") for w in words()), 8)
        spend(0.5)
        check("what is saved for the site is offered in its box", "anna" in words() and "else" not in words(), words())
        fields = [e for top in Gtk.Window.list_toplevels() for e in every(top, Gtk.Entry)]
        check("and nothing is filled in before the tap", not any(e.get_text() for e in fields), len(fields))
        tap("anna")
        check("the tap fills both", [e.get_text() for e in fields] == ["anna", "Kite-over-the-sea-7"], len(fields))
        spend(0.4)
        tap("Sign in")
        until(lambda: browse.tab.title == "Members", 8)
        check("and one is in", browse.tab.title == "Members", browse.tab.title, browse.tab.trouble)
        spend(1)
        check("(known already: not asked about)", browse.offer is None)
        a.keeper.vault._change(lambda c: c.update(logins=[], never=[]))
        a.new_tab("https://shop.test/members", private=False)
        until(lambda: any(w.startswith("Sign in to") for w in words()), 8)
        spend(0.8)
        fields = [e for top in Gtk.Window.list_toplevels() for e in every(top, Gtk.Entry)]
        for entry, text in zip(fields, ("anna", "Kite-over-the-sea-7")):
            entry.set_text(text)
        tap("Sign in")
        until(lambda: browse.offer is not None, 8)
        check("a new one is asked about", isinstance(browse.offer, keeper.Offer) and browse.offer.attempt.place == "shop.test", words()[-12:])
        browse.end_offer()

    if section("known fraud"):
        known = a.filters.fraud
        os.makedirs(os.path.dirname(known.source), exist_ok=True)
        with open(known.source, "w", encoding="utf-8") as f:
            f.write("! Title: %s\nother.test\n||shop.test/bad^$all\n" % fraud.TITLE)
        fraud.make(known.source, known.path)
        known.load()
        go("https://news.test/")
        seen = len(requests("other.test"))
        js("let p=document.createElement('a');p.href='https://other.test/bank';document.body.append(p);p.click();''")
        until(lambda: browse.tab.trouble, 6)
        spend(0.5)
        check("a page known for fraud does not come", browse.tab.trouble and browse.tab.trouble[0] == "fraud" and "other.test is known for fraud" in words(), browse.tab.trouble, words())
        check("and nothing of it was drawn", browse.tab.there == "https://news.test/", browse.tab.there, len(requests("other.test")) - seen)
        tap("Go back")
        spend(0.5)
        check("Go back leads back", browse.tab.trouble is None and browse.tab.url == "https://news.test/", browse.tab.url, browse.tab.trouble)
        go("https://shop.test/good")
        check("another page of a site of which one is known", not browse.tab.trouble, browse.tab.trouble)
        go("https://shop.test/bad/page?x")
        check("the known one", browse.tab.trouble and browse.tab.trouble[0] == "fraud", browse.tab.trouble)
        tap("Open it all the same")
        spend(0.9)
        tap("Open")
        until(lambda: browse.tab.there.startswith("https://shop.test/bad"), 8)
        check("can be had all the same", browse.tab.there.startswith("https://shop.test/bad") and not browse.tab.trouble, browse.tab.there, browse.tab.trouble)
        go("https://news.test/redirect")            # leads to other.test
        check("also when a site leads there", browse.tab.trouble and browse.tab.trouble[0] == "fraud", browse.tab.trouble, browse.tab.there)
        a.store.set("warn of fraud", False)
        go("https://other.test/x")
        check("not when that is switched off", not browse.tab.trouble, browse.tab.trouble)
        a.store.set("warn of fraud", None)
        a.store.db.execute("DELETE FROM settings WHERE name='warn of fraud'")
        known.data = None

    if section("films without adverts"):
        go("https://%s/watch" % TUBE)
        until(lambda: browse.tab.title.startswith("["), 8)
        found = json.loads(browse.tab.title) if browse.tab.title.startswith("[") else []
        clean = ",".join(k for k in ANSWER if not k.startswith(("ad", "playerAds")))
        check("YouTube's answers come without adverts, by every way", found == [clean, clean, clean, 2], browse.tab.title)
        browse.tab.set_shields(False)
        until(lambda: not browse.tab.loading and browse.tab.title.startswith("["), 8)
        spend(0.5)
        found = json.loads(browse.tab.title) if browse.tab.title.startswith("[") else []
        check("with Shields down they are as they were", found and "adPlacements" in found[0], browse.tab.title)
        browse.tab.set_shields(True)
        go("https://news.test/")
        check("no other site has anything of it", js("JSON.parse.toString()+Object.getOwnPropertyNames(window).includes('playerResponse')") == "function parse() {\n    [native code]\n}false",
              js("JSON.parse.toString()+Object.getOwnPropertyNames(window).includes('playerResponse')"))
    print("     (a tab's memory is asked by engine_test and tools/browser-bench)", eng.VERSION)
    print("\n%s" % ("phone: all good" if not bad else "phone: FAILED: " + "; ".join(bad)), flush=True)
    os._exit(bool(bad))


if __name__ == "__main__":
    if "--inside" not in sys.argv:
        main()
    try:
        inside()
    except Exception:           # noqa: BLE001 - the pages' processes would keep this one from ending
        import traceback
        traceback.print_exc()
        print("phone: FAILED: it stopped in the middle", flush=True)
        os._exit(1)
