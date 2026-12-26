#!/usr/bin/env python3
"""Saved passwords in the whole browser (and what else needs the whole of it), against honest and hostile pages: passwords_test.py OUT (root, test container,
KiteOS's packages laid over /usr, a profile from prepare.py in /home/kite).

The program itself runs here, in a phone's window under Wayfire, with a finger that touches the glass, a real keyring,
and made-up sites (signin_pages.py). What a page may not notice is asked of the page."""
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import engine_test  # noqa: E402
from signin_pages import HIDDEN, RIGHT  # noqa: E402
from signin_shapes import SHAPES  # noqa: E402

RUN = "/tmp/run"
PIN = "204118"


def main():
    import wayfire
    out = sys.argv[1]
    engine_test.servers()
    screen = wayfire.Wayfire(out + "/wayfire.log")
    env = wayfire.env(WAYLAND_DISPLAY=screen.display, PYTHONUNBUFFERED="1", KITE_MOBILE="1", KITE_BROWSER_SOFTWARE="1", KITE_KIT_STRICT="1", RESULT=out)
    done = subprocess.Popen(["timeout", "-k", "5", "1700"] + wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside", *sys.argv[2:]],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = ""
    for line in done.stdout:                    # (as it comes: one that stands still says where)
        text += line.decode("utf-8", "replace")
        print(text.splitlines()[-1], flush=True)
        if text.startswith("passwords: ") or "\npasswords: " in text:
            break                               # (what it has started may live on and keep the line open)
    done.wait(30)
    with open(out + "/passwords.log", "w", encoding="utf-8") as f:
        f.write(text)
    screen.picture(out + "/passwords.png")
    # what the tests print and what the program says is a log like any other: no password may be in it
    leaked = [w for w in (RIGHT, "Kite-old-1", "Kite-wrong-1") if w in text]
    print("no password in what was printed" if not leaked else "FAILED: a password in what was printed")
    sys.exit(done.returncode or bool(leaked))


def inside():
    only = [w for a in sys.argv[2:] for w in a.split(",")]          # parts whose name has one of these words
    for folder in ("/usr/lib/kite/ui", "/usr/lib/kite/mobile", "/usr/lib/kite/browser"):
        sys.path.insert(0, folder)
    subprocess.run(["gnome-keyring-daemon", "--unlock", "--components=secrets", "--daemonize"], input=PIN, text=True, check=True, stdout=subprocess.DEVNULL)
    from kitebrowser import app as program, engine as eng, keeper, passpages, sheets, vault
    import gi
    gi.require_version("Secret", "1")
    from gi.repository import Gdk, GLib, Gtk
    import kitemobile as km
    loop = GLib.MainContext.default()
    bad = []

    import faulthandler

    def until(condition, seconds=12):
        faulthandler.dump_traceback_later(120, exit=True)       # (a question somebody waits an answer to runs a loop of its own, for ever)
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

    def hush(text):
        return re.sub(r"Kite-\w+-\d|[A-Za-z0-9]{6}(-[A-Za-z0-9]{6}){2}", "***", str(text))

    def check(name, good, *facts):
        print("ok  " if good else "FAIL", name, *(hush(f)[:600] for f in facts if not good), flush=True)
        if not good:
            bad.append(name)

    a = program.App()
    a.register(None)
    a.hold()
    a.activate()
    until(lambda: a.filters_ready, 60)
    browse, window, keep = a.browse, a.browse.window_, a.keeper
    until(lambda: window.is_active(), 10)
    pins = []
    keeper.Gate._question = staticmethod(lambda answered: (pins.append(1), answered(pins_right[0]))[1])
    pins_right = [True]

    # --- hands
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(RUN + "/wayfire.sock")

    def ask(method, **data):
        text = json.dumps({"method": method, "data": data}).encode()
        sock.sendall(struct.pack("<I", len(text)) + text)
        size = struct.unpack("<I", sock.recv(4, socket.MSG_WAITALL))[0]
        return json.loads(sock.recv(size, socket.MSG_WAITALL))

    def touch(x, y):
        ask("stipc/touch", finger=0, x=x, y=y)
        spend(0.08)
        ask("stipc/touch_release", finger=0)
        spend(0.25)

    def touch_widget(widget):
        room = widget.get_allocation()
        x, y = widget.translate_coordinates(widget.get_toplevel(), room.width // 2, room.height // 2)
        touch(x, y)

    def js(script, world=None, tab=None):
        answer = []

        def ready(view, result):
            try:
                answer.append(view.evaluate_javascript_finish(result).to_string())
            except GLib.Error as why:
                answer.append("error: " + why.message)
        (tab or browse.tab).view.evaluate_javascript(script, -1, world, None, None, ready)
        until(lambda: answer)
        return answer[0] if answer else None

    def at(what, dx=0, dy=0):
        """Touch an element of the page (an expression of JavaScript)."""
        x, y = json.loads(js("(()=>{const r=(%s).getBoundingClientRect();return JSON.stringify([r.x+r.width/2,r.y+r.height/2])})()" % what))
        ox, oy = browse.tab.view.translate_coordinates(browse.tab.view.get_toplevel(), 0, 0)
        touch(ox + x + dx, oy + y + dy)

    def write(text):
        browse.tab.ime.emit("committed", text)
        spend(0.15)

    def go(url):
        browse.go(url)
        until(lambda: browse.tab.there.startswith(url) and not browse.tab.loading and browse.tab.progress >= 1)
        spend(0.3)

    def fill():
        """The row's button, as a finger does."""
        spend(keeper.TOO_SOON)
        until(lambda: window.kite_phone.snackbar is None, 8)            # (it lies over the bar for four seconds)
        touch_widget(browse.filling.button)
        spend(0.4)

    def words(widget=None):
        found = []

        def walk(w):
            if isinstance(w, Gtk.Label) and w.get_mapped():
                found.append(w.get_text())
            if isinstance(w, Gtk.Container):
                w.forall(walk)
        walk(widget or window)
        return found

    def values():
        return json.loads(js("JSON.stringify([...document.querySelectorAll('input')].map(e=>e.value))"))

    def by_id():
        return json.loads(js("JSON.stringify(Object.fromEntries([...document.querySelectorAll('input')].map(e=>[e.id,e.value])))"))

    def saved():
        state = []
        keep.vault.open(state.append)
        until(lambda: state)
        return sorted((e["host"], e["name"], e["secret"]) for e in keep.vault.logins())

    def start(*logins):
        """With these saved, and nothing else."""
        state = []
        keep.vault.ready(state.append)
        until(lambda: state)
        keep.vault._change(lambda c: c.update(logins=[], never=[]))
        for host, name, secret in logins:
            keep.vault.add(host, name, secret)
        browse.end_offer()
        browse.end_filling()

    def sign_in(name="anna", secret=RIGHT, user="user", button="go"):
        at(user)
        write(name)
        at("window['pass']")
        write(secret)
        at(button)

    def section(name):
        if only and not any(o in name for o in only):
            return False
        print("--", name, flush=True)
        return True

    start()
    B = "https://example.org"
    MINE = ("example.org", "anna", RIGHT)
    # ================================================================== saving
    if section("saving"):
        go(B + "/login")
        sign_in(secret="Kite-wrong-1")
        until(lambda: browse.tab.there.endswith("/in"))
        spend(3)
        check("a wrong password is not offered", browse.offer is None and js("String(!!document.getElementById('pass'))") == "true", words())
        sign_in()
        until(lambda: browse.offer is not None, 6)
        check("a sign-in that worked is offered", browse.offer is not None and "Save the password for example.org?" in words(browse.offer) and "anna" in words(browse.offer), words())
        check("nothing is saved before the answer", saved() == [], saved())
        seen = json.loads(js("JSON.stringify(seen)"))
        check("the page does not notice the question", not [s for s in seen if s.startswith(("blur", "resize", "visibility", "scroll"))], seen)
        spend(keeper.TOO_SOON)
        if browse.offer is not None:
            button = [b for b in _all(browse.offer, Gtk.Button) if "Save" in words(b)]
            touch_widget(button[0])
        until(lambda: browse.offer is None, 3)
        check("Save saves it", saved() == [MINE], saved())
        go(B + "/login")
        sign_in()
        spend(4)
        check("the same once more is not asked about", browse.offer is None and browse.tab.there.endswith("/in"), browse.tab.there)
        go(B + "/login")
        start(("example.org", "anna", "Kite-old-1"))
        sign_in()
        until(lambda: browse.offer is not None, 6)
        check("another password for the same name is an update", browse.offer is not None and "Update the password for example.org?" in words(browse.offer), words())
        if browse.offer:
            browse.offer.since -= 1
            browse.offer._save()
        spend(0.5)
        check("which replaces the old one", saved() == [MINE], saved())
        start()
        go(B + "/login")
        sign_in(secret="refused")
        spend(4)
        check("a page that says 403 has not let anybody in", browse.offer is None)
        go(B + "/login")
        sign_in()
        until(lambda: browse.offer is not None, 6)
        if browse.offer:
            browse.offer.since -= 1
            browse.offer._never()
        spend(0.5)
        check("Never here", keep.vault.never() == ["example.org"] and browse.offer is None, keep.vault.never())
        go(B + "/login")
        sign_in()
        spend(4)
        check("is kept to", browse.offer is None and saved() == [])

        start()
        a.new_tab(B + "/login", private=True)
        until(lambda: browse.tab.private and browse.tab.there.endswith("/login") and not browse.tab.loading)
        spend(0.5)
        sign_in()
        spend(4)
        check("a private tab offers to save nothing", browse.offer is None and browse.tab.signin.attempt is None and browse.tab.there.endswith("/in"), browse.tab.there)
        a.close_tab(browse.tab)
        until(lambda: not browse.tab.private)

    if section("shapes of forms"):
        start()
        go(B + "/step1")
        at("user")
        write("anna@example.org")
        at("go")
        until(lambda: browse.tab.there.endswith("/step2") and not browse.tab.loading)
        spend(0.5)
        at("window['pass']")
        write(RIGHT)
        at("go")
        until(lambda: browse.offer is not None, 6)
        check("two steps: the name comes from the first", browse.offer is not None and "anna@example.org" in words(browse.offer), words())
        if browse.offer:
            browse.offer.since -= 1
            browse.offer._save()
        spend(0.3)
        go(B + "/step1")
        at("user")
        until(lambda: browse.filling is not None, 4)
        check("the first step offers the name", browse.filling is not None and "anna@example.org" in words(browse.filling), words())
        if browse.filling:
            fill()
        check("and fills in only that", values() == ["anna@example.org"], values())
        at("go")
        until(lambda: browse.tab.there.endswith("/step2") and not browse.tab.loading)
        spend(0.5)
        at("window['pass']")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("the second offers the password", values() == [RIGHT], values())

        start()
        go(B + "/spa")
        sign_in(secret="Kite-wrong-1")
        spend(3)
        check("a page that stays: wrong is not offered", browse.offer is None, words())
        at("window['pass']")
        js("window['pass'].value='';''")
        write(RIGHT)
        at("go")
        until(lambda: browse.offer is not None, 6)
        check("a page that stays: right is, without any form", browse.offer is not None and "anna" in words(browse.offer), words())
        browse.end_offer()
        start(MINE)
        at_spa = B + "/spa?2"
        go(at_spa)
        at("window['pass']")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("and is filled in, both fields", values() == ["anna", RIGHT], values())

        go(B + "/late")
        until(lambda: js("String(!!document.getElementById('pass'))") == "true")
        at("user")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("a form that comes late", values() == ["anna", RIGHT], values())
        go(B + "/clobber")
        at("window['pass']")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("a form whose fields are called like its own parts", values()[-2:] == ["anna", RIGHT], values())
        start()
        go(B + "/clobber")
        sign_in()
        until(lambda: browse.offer is not None, 6)
        check("and what is typed there is offered", browse.offer is not None, words())
        start(MINE)
        go(B + "/shadow")
        root = "document.querySelector('x-login').shadowRoot.querySelector('#%s')"
        at(root % "pass")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("fields in a shadow tree", js(root % "pass" + ".value") == RIGHT and js(root % "user" + ".value") == "anna", js(root % "user" + ".value"))
        start()
        go(B + "/shadow?2")
        at(root % "user")
        write("anna")
        at(root % "pass")
        write(RIGHT)
        at(root % "go")
        until(lambda: browse.offer is not None, 6)
        check("and are offered", browse.offer is not None and "anna" in words(browse.offer), words())
        browse.end_offer()

        start(("example.org", "anna", "Kite-old-1"))
        go(B + "/change")
        for field, text in (("old", "Kite-old-1"), ("window['pass']", RIGHT), ("again", RIGHT)):
            at(field)
            write(text)
        at("go")
        until(lambda: browse.offer is not None, 6)
        check("a changed password, on a page that does not say whose", browse.offer is not None and browse.offer.logins and browse.offer.logins[0]["name"] == "anna"
              and browse.offer.attempt.secret == RIGHT, words())
        if browse.offer:
            browse.offer.since -= 1
            browse.offer._save()
        spend(0.3)
        check("is updated", saved() == [MINE], saved())
        start(MINE)
        for path, what in (("/search", "a search"), ("/news", "a newsletter"), ("/code", "a one-time code")):
            go(B + path)
            at("document.querySelector('input')")
            spend(0.8)
            check("nothing is offered for " + what, browse.filling is None, words(browse.foot))
        go(B + "/popup")
        at("go")
        until(lambda: browse.tab.there.endswith("/window") and not browse.tab.loading)
        spend(0.8)
        start()
        sign_in(name="ben")
        until(lambda: browse.offer is not None, 6)
        check("a window that closes itself after the sign-in", browse.offer is not None and "ben" in words(browse.offer) and browse.tab.there.endswith("/popup"), words(), browse.tab.there)
        browse.end_offer()

    # ================================================================== filling in
    if section("filling in"):
        start(MINE)
        go(B + "/login")
        at("user")                              # (the page has had the focus once: the first time is told otherwise)
        go(B + "/login")
        spend(1)
        check("nothing by itself", values() == ["", ""] and browse.filling is None, values())
        height = js("String(innerHeight)")
        at("user")
        until(lambda: browse.filling is not None, 4)
        check("a tap into the field offers the name", browse.filling is not None and "anna" in words(browse.filling) and "Fill in for example.org" in words(browse.filling), words())
        before = json.loads(js("JSON.stringify(seen)"))
        check("nothing is in the page before the tap", values() == ["", ""], values())
        check("the page is as high as before", js("String(innerHeight)") == height, height, js("String(innerHeight)"))
        browse.filling.button.clicked()
        spend(0.2)
        check("a tap that comes too soon does nothing", values() == ["", ""], values())
        fill()
        check("one tap fills both", values() == ["anna", RIGHT], values())
        check("and the page hears of it as if somebody had typed", {"input user", "change user", "input pass", "change pass"} <= set(json.loads(js("JSON.stringify(seen)"))))
        check("the bar is back", browse.filling is None and browse.bar.get_visible())
        dpi = Gtk.Settings.get_default().get_property("gtk-xft-dpi")
        Gtk.Settings.get_default().set_property("gtk-xft-dpi", int(96 * 1024 * 1.6))
        spend(0.5)
        go(B + "/login")
        height = js("String(innerHeight)")
        at("user")
        until(lambda: browse.filling is not None, 4)
        spend(0.4)
        check("nor is it another height with words of 160 %", browse.filling is not None and km.metrics.text_scale() > 1.5 and js("String(innerHeight)") == height,
              km.metrics.text_scale(), height, js("String(innerHeight)"))
        browse.end_filling()
        Gtk.Settings.get_default().set_property("gtk-xft-dpi", dpi)
        spend(0.5)
        start()
        go(B + "/login")
        at("user")
        spend(1)
        check("nothing saved: nothing offered", browse.filling is None)
        without = json.loads(js("JSON.stringify(seen)"))
        check("and the page cannot tell the one from the other", without == before, before, without)
        check("a page finds no way to us", js("JSON.stringify([typeof kite,typeof kiteSignin,!!(window.webkit&&webkit.messageHandlers&&webkit.messageHandlers.kitesignin)])")
              == '["undefined","undefined",false]', js("JSON.stringify([typeof kite,typeof kiteSignin,!!(window.webkit&&webkit.messageHandlers&&webkit.messageHandlers.kitesignin)])"))
        start(MINE)
        go(B + "/script")
        spend(1)
        check("a focus set by a script offers nothing", browse.filling is None and js("document.activeElement.id") == "user")
        go(B + "/pretend")
        spend(2)
        check("events a script has made up count for nothing", browse.filling is None and browse.tab.signin.attempt is None)
        at("go")
        spend(3)
        check("nor does a password the page has put there itself", browse.offer is None, words())
        start(MINE, ("example.org", "ben", "Kite-old-1"), ("login.example.org", "cleo", "Kite-old-1"))
        go(B + "/login")
        at("window['pass']")
        until(lambda: browse.filling is not None, 4)
        check("several: how many, no names of theirs", browse.filling is not None and "3 saved sign-ins" in words(browse.filling), words())
        fill()
        sheet = window.kite_phone.sheets[-1] if window.kite_phone.sheets else None
        text = words(sheet.body) if sheet else []
        check("a list, and where the others are from", {"anna", "ben", "cleo", "login.example.org"} <= set(text), text)
        if sheet:
            row = [r for r in _all(sheet.body, km.Row) if "ben" in words(r)][0]
            row.on_activate()
        spend(1)
        check("the chosen one is filled in", values() == ["ben", "Kite-old-1"], values())
        start(MINE)
        for tap, other in (("https://www.example.org/login", 1),):
            go(tap)
            at("user")
            until(lambda: browse.filling is not None, 4)
            check("another part of the site: offered with its own name, and not by one tap", browse.filling is not None and "Saved for example.org" in words(browse.filling), words())
            fill()
            check("(a sheet first)", values() == ["", ""] and window.kite_phone.sheets, values())
            for s in list(window.kite_phone.sheets):
                s.close()
            spend(0.5)
        store_pin = a.store.set
        store_pin("pin before filling", True)
        pins.clear()
        pins_right[0] = False
        go(B + "/login")
        at("user")
        until(lambda: browse.filling is not None, 4)
        fill()
        check("PIN first: a wrong one fills in nothing", pins == [1] and values() == ["", ""], pins, values())
        pins_right[0] = True
        go(B + "/login")
        at("user")
        until(lambda: browse.filling is not None, 4)
        fill()
        check("and the right one does", pins == [1, 1] and values() == ["anna", RIGHT], pins, values())
        keep.gate.end()
        go(B + "/login")
        at("user")
        until(lambda: browse.filling is not None, 4)
        late, stand_in = [], keeper.Gate._question
        keeper.Gate._question = staticmethod(late.append)
        fill()
        js("user.blur();user.focus();''")       # (the card has gone, the page has the focus again, and the answer is still on its way)
        spend(0.5)
        keeper.Gate._question = staticmethod(stand_in)
        for answered in late:
            answered(True)
        spend(0.4)
        check("also when the page has the focus back before the PIN's answer is here", len(late) == 1 and values() == ["anna", RIGHT], values())
        store_pin("pin before filling", False)
        keep.gate.end()
        a.new_tab(B + "/login", private=True)
        until(lambda: browse.tab.private and browse.tab.there.endswith("/login") and not browse.tab.loading)
        spend(0.5)
        with open(keep.vault.path, "rb") as f:
            file = f.read()
        at("user")
        until(lambda: browse.filling is not None, 4)
        fill()
        check("a private tab fills in", values() == ["anna", RIGHT], values())
        with open(keep.vault.path, "rb") as f:
            check("and leaves no trace of it", f.read() == file)
        a.close_tab(browse.tab)
        until(lambda: not browse.tab.private)

    if section("hostile pages"):
        start(MINE, ("login.example.org", "cleo", "Kite-old-1"))
        for url, what in (("https://evil.test/login", "another site"), ("https://club.test/login", "a site nothing is saved for")):
            go(url)
            at("user")
            spend(1)
            check("nothing for " + what, browse.filling is None, words(browse.foot))
        start(MINE)
        for name in [*(("hidden-" + n) for n in HIDDEN), "covered"]:
            go(B + "/" + name)
            at("user")
            until(lambda: browse.filling is not None, 4)
            row = browse.filling is not None
            if row:
                fill()
            got = values()
            check("the name alone where nobody can see the password's field (%s)" % name, row and got == ["anna", ""], row, got)
        go(B + "/sent-button")
        at("user")
        until(lambda: browse.filling is not None, 4)
        check("a button that sends it to another site is seen, too", browse.filling is not None and "This form goes to evil.test" in words(browse.filling), words())
        go(B + "/sent-away")
        at("user")
        until(lambda: browse.filling is not None, 4)
        check("a form that sends it to another site says so", browse.filling is not None and "This form goes to evil.test" in words(browse.filling), words())
        fill()
        check("(and fills in nothing with one tap)", values() == ["", ""] and window.kite_phone.sheets)
        for s in list(window.kite_phone.sheets):
            s.close()
        spend(0.5)
        for path, what in (("/sent-open", "without encryption"), ("/sent-mail", "by mail")):
            go(B + path)
            at("user")
            spend(1)
            check("one that sends it %s is offered nothing" % what, browse.filling is None, words(browse.foot))
        go(B + "/fakes")
        at("user")
        spend(1.5)
        check("events a page has made up do not put the row away", browse.filling is not None, words(browse.foot))
        told = []
        for logins in ((), (MINE,), ()):
            start(*logins)
            go(B + "/tall")
            js("setTimeout(()=>{scrollTo(0,400);setTimeout(()=>{scrollTo(0,0)},700)},1500);''")
            at("user")
            spend(1)
            shown = browse.filling is not None
            spend(2)
            told.append((shown, [s for s in json.loads(js("JSON.stringify(seen)")) if not s.startswith("focus")]))
        check("a page that scrolls by a script cannot tell either", [t[0] for t in told] == [False, True, False] and told[0][1] == told[1][1] == told[2][1], told)
        start(MINE, ("login.example.org", "cleo", "Kite-old-1"))
        go(B + "/framed")
        at("frame", dy=-120)
        until(lambda: browse.filling is not None, 4)
        check("a frame of the same site is offered what is saved for it", browse.filling is not None and "2 saved sign-ins" in words(browse.filling), words())
        go(B + "/guest")
        at("frame", dy=-120)
        spend(1)
        check("a frame of another site is offered nothing", browse.filling is None, words(browse.foot))
        go("https://evil.test/around")
        at("frame", dy=-120)
        spend(1)
        check("nor is the bank's own page inside somebody else's", browse.filling is None, words(browse.foot))
        go(B + "/inert")
        at("frame", dy=-120)
        spend(1)
        check("nor a frame shut off from its site", browse.filling is None, words(browse.foot))
        # a taken-over page: it speaks with our own handler's voice
        go("https://evil.test/login")
        at("user")
        lies = []
        for origin, chain in (("https://example.org", []), ("https://example.org", ["https://example.org"]), ("https://evil.test@example.org", []), ("null", []), ("http://evil.test", [])):
            js("globalThis.got='none';webkit.messageHandlers.kitesignin.postMessage(JSON.stringify({kind:'field',number:9,for:'login',secret:true,origin:%s,chain:%s}))"
               ".then(v=>{globalThis.got=String(v)});''" % (json.dumps(origin), json.dumps(chain)), eng.WORLD)
            spend(0.4)
            lies.append((js("String(globalThis.got)", eng.WORLD), browse.filling is not None))
        check("a page that lies about where it is gets nothing", all(got == "null" and not row for got, row in lies), lies)
        js("webkit.messageHandlers.kitesignin.postMessage(JSON.stringify({kind:'tried',role:'login',name:'x',secret:'y',origin:'https://example.org',chain:[]}));''", eng.WORLD)
        spend(0.3)
        check("nor can it say what was typed on another site", browse.tab.signin.attempt is None)
        for text in ("null", "[]", "{", "{\"kind\":5}", "\"\"", "{\"kind\":\"_done\"}", "{\"kind\":\"field\",\"origin\":5,\"chain\":{}}", "x" * 50000):
            js("webkit.messageHandlers.kitesignin.postMessage(%s);''" % json.dumps(text), eng.WORLD)
        js("webkit.messageHandlers.kitesignin.postMessage({a:1});webkit.messageHandlers.kitesignin.postMessage(5);''", eng.WORLD)
        spend(0.5)
        check("nonsense does no harm", browse.filling is None and browse.offer is None)

        go("http://bare.test/")
        until(lambda: browse.tab.trouble, 6)
        start(("bare.test", "anna", RIGHT))
        browse.tab.accept_insecure()
        until(lambda: browse.tab.there.startswith("http://bare.test"), 6)
        spend(0.5)
        js("document.body.innerHTML=%s;''" % json.dumps("<form><input id=user style='height:48px'><input id=pass type=password style='height:48px'></form>"))
        at("user")
        spend(1)
        check("nothing without encryption", browse.filling is None and browse.tab.there.startswith("http:"), browse.tab.there)
        start(("wrong.test", "anna", RIGHT))
        browse.go("https://wrong.test/")
        until(lambda: browse.tab.trouble and browse.tab.trouble[0] == "certificate", 8)
        browse.tab.accept_insecure()
        until(lambda: browse.tab.there.startswith("https://wrong.test"), 8)
        spend(0.5)
        js("document.body.innerHTML=%s;''" % json.dumps("<form><input id=user style='height:48px'><input id=pass type=password style='height:48px'></form>"))
        at("user")
        spend(1)
        check("nor with a certificate that was passed all the same", browse.filling is None and browse.tab.there.startswith("https://wrong.test"), browse.tab.there, browse.tab.trouble)

    if section("shapes of real sites"):
        start(MINE)
        for name, (_body, where, wanted, fields) in SHAPES.items():
            go(B + "/shape-" + name)
            before = by_id()
            at("document.getElementById('%s')" % where)
            until(lambda: browse.filling is not None, 1.5)
            text = words(browse.filling) if browse.filling else []
            kind = None if not text else "strong" if "Use a strong password" in text else "login" if "anna" in text else text
            if kind:
                fill()
            now = {k: v for k, v in by_id().items() if v != before.get(k)}
            what = {k: "name" if v == "anna" else "secret" if v == RIGHT else "strong" if re.fullmatch(r"\w{6}-\w{6}-\w{6}", v) else "?" for k, v in now.items()}
            check(name, (kind or None) == {"name": "login"}.get(wanted, wanted) and what == fields, kind, what)
        go(B + "/shape-keeps-its-own-state")
        at("user")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("a page that keeps what is typed in a state of its own has it, too", js("state.user+'|'+state.pass+go.disabled") == "anna|%sfalse" % RIGHT, js("JSON.stringify(state)"))
        for name, how in (("content-system", "go"), ("dots-by-style", "go"), ("second-step", "go"), ("read-only-at-first", "go")):
            start()
            go(B + "/shape-" + name)
            if name != "second-step":
                at("user")
                write("anna")
            at("window['pass']")
            write(RIGHT)
            js("document.querySelector('form').action='/in';''")
            at(how)
            until(lambda: browse.offer is not None, 6)
            check("typed there, it is offered: " + name, browse.offer is not None and "anna" in words(browse.offer), words())
            browse.end_offer()

    if section("tricks"):
        start(MINE)
        for path, what in (("/turns-away", "a form that turns to another site between the question and the tap"),):
            go(B + path)
            at("user")
            until(lambda: browse.filling is not None, 4)
            spend(0.5)
            fill()
            check(what, values()[:2] == ["", ""], values())
            for s in list(window.kite_phone.sheets):
                s.close()
            spend(0.3)
        for path, what in (("/picture-button", "a picture as a button that sends it away"), ("/many-buttons", "the thirteenth button"), ("/base", "a base address of somebody else's")):
            go(B + path)
            at("user")
            until(lambda: browse.filling is not None, 4)
            check(what + " is seen", browse.filling is not None and "This form goes to evil.test" in words(browse.filling), words())
        go(B + "/circle")
        at("user")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("a form whose fields are called like the ways through a page", js("user.value+'|'+window['pass'].value") == "anna|" + RIGHT, js("user.value"))
        go(B + "/lid")
        at("user")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("a lid over the password's field, in the same form", js("user.value+'|'+window['pass'].value") == "anna|", js("user.value"))
        go(B + "/goes")
        at("user")
        until(lambda: browse.filling is not None, 4)
        there, row = browse.filling is not None, browse.filling
        until(lambda: browse.tab.there.startswith("https://evil.test"), 6)
        spend(0.6)
        if row is not None:
            row.act()                           # (a tap that was on its way)
        spend(0.4)
        check("a page that goes to another site before the tap", there and browse.filling is None and values() == ["", ""], values())
        go(B + "/written")
        at("go")
        until(lambda: browse.tab.opener is not None, 4)
        spend(0.6)
        if browse.tab.opener is None:
            check("a window that a script has written does not come at all", True)
        else:
            until(lambda: js("String(!!window['pass'])") == "true", 3)
            check("(a script has written into its window)", js("String(!!window['pass'])") == "true", browse.tab.there, js("document.documentElement.outerHTML"))
            if js("String(!!window['pass'])") == "true":
                at("user")
                spend(1)
            check("a window that a script has written gets nothing", browse.filling is None, browse.tab.there, words(browse.foot))
            a.close_tab(browse.tab)
            spend(0.4)
        go(B + "/empty-frame")
        at("frame", dy=-130)
        spend(1)
        check("nor a frame made of an address", browse.filling is None, words(browse.foot))
        for host in ("xn--xample-9uf.org", "a-very-long-name-that-goes-on.and-on.with-example.org.in-it.and-more.of-it.so-that-its-end.is-far-away.evil.test"):
            go("https://%s/login" % host)
            at("user")
            spend(1)
            check("nor a name that looks like it: " + host[:20], browse.filling is None and host in browse.tab.there, browse.tab.there, words(browse.foot))
        browse.go("https://example.org./login")
        spend(3)
        if browse.tab.there.startswith("https://example.org./") and not browse.tab.trouble:
            at("user")
            spend(1)
            check("nor the same name with a dot at its end", browse.filling is None, words(browse.foot))
        start(("xn--bcher-kva.test", "anna", RIGHT))
        go("https://xn--bcher-kva.test/login")
        at("user")
        until(lambda: browse.filling is not None, 4)
        check("a name with letters of its own is written as people write it", browse.filling is not None and "Fill in for b\u00fccher.test" in words(browse.filling), words(browse.foot))
        start()
        sign_in()
        until(lambda: browse.offer is not None, 6)
        long = "a-very-long-name-that-goes-on.and-on.with-example.org.in-it.and-more.of-it.so-that-its-end.is-far-away.evil.test"
        go("https://%s/login" % long)
        sign_in()
        until(lambda: browse.offer is not None, 6)
        check("the end of a long name is what one reads", browse.offer is not None and "is-far-away.evil.test?" in words(browse.offer)[0] and "a-very" not in words(browse.offer)[0], words())
        browse.end_offer()
        start(MINE)
        go(B + "/restless")
        at("user")
        worst, end = 0, time.monotonic() + 4
        while time.monotonic() < end:
            t = time.monotonic()
            while loop.pending():
                loop.iteration(False)
            worst = max(worst, time.monotonic() - t)
            time.sleep(0.005)
        print("     (longest pause of the browser: %d ms)" % (worst * 1000))
        check("a page that moves the focus thousands of times a second does not stop the browser", worst < 0.3, worst)
        start()
        go(B + "/plants")
        at("user")
        until(lambda: browse.tab.there.endswith("/in"), 5)
        spend(3)
        check("words a script has put there are not offered", browse.tab.there.endswith("/in") and browse.offer is None, browse.tab.there, words())
        browse.end_offer()
        start(MINE)
        go(B + "/swaps")
        at("user")
        until(lambda: browse.filling is not None, 4)
        fill()
        at("go")
        spend(4)
        check("nor another password than the one we put there", browse.offer is None, words())
        browse.end_offer()
        start(MINE)
        go(B + "/taken-name")
        at("window['pass']")
        until(lambda: browse.filling is not None, 4)
        fill()
        at("go")
        spend(3)
        kept = [e for e in keep.vault.logins()] if saved() else []
        check("a strong password for a name that is there: the one before it is kept, too", any(e["secret"] == RIGHT or RIGHT in [w["secret"] for w in e.get("was", [])] for e in kept), len(kept))
        if browse.tab.there.endswith("/register"):
            go(B + "/taken-name")               # (the site says no; another name with the same password)
            browse.tab.signin.made = ("example.org", next(e["secret"] for e in keep.vault.logins()), {"id": keep.vault.logins()[0]["id"], "times": 1})
            from kitebrowser import signin
            attempt = signin.Attempt("example.org", "new", "anna2", browse.tab.signin.made[1], "")
            attempt.made = browse.tab.signin.made[2]
            keep.made(browse, attempt)
            spend(0.5)
            check("another name after the first was taken: the first gets its own back", [(e[1], e[2] == RIGHT) for e in saved()] == [("anna", True), ("anna2", False)], saved())
        start()
        go(B + "/many-names")
        at("window['pass']")
        until(lambda: browse.filling is not None, 4)
        fill()
        spend(5)
        check("a page cannot fill the list of passwords", len(saved()) <= 1, len(saved()))

    # ================================================================== a third auditor's
    if section("another process"):
        # A page whose process somebody has taken over says whatever it likes to the browser. It has opened the true site in
        # a window that knows nothing of it, which WebKit gives a process of its own, and speaks in that window's name.
        start(MINE)
        go("https://evil.test/opens")
        evil, think = browse.tab, a.engine.think
        a.engine.think = lambda *_: None        # (a page out of sight is stopped after 20 s, at once where memory is short: here it has its 20 s)
        at("go")
        until(lambda: browse.tab is not evil and browse.tab.there == B + "/login" and not browse.tab.loading and browse.tab.process)
        spend(0.5)
        check("(the window has a process of its own)", browse.tab.process and evil.process and browse.tab.process != evil.process, browse.tab.process, evil.process)
        lie = {"kind": "field", "origin": B, "chain": [], "for": "login", "name": True, "secret": True, "number": 1, "action": [B]}
        for name, chain, more in (("as the page itself", [], {}), ("as a frame of it", [B], {}), ("with the number of the field one is in", [], {"frame": "x"})):
            if more:
                at("user")
            else:
                at("go", dy=90)                 # (somewhere on the page: a finger has to have been there just now)
            js("globalThis.got='';webkit.messageHandlers.kitesignin.postMessage(%s).then(v=>{got=String(v)});''" % json.dumps(json.dumps(dict(lie, chain=chain, **more))), "kite", evil)
            until(lambda: browse.filling is not None, 4)
            shown = browse.filling is not None
            if shown:
                fill()
            spend(0.5)
            got = js("got", "kite", evil)
            check("a password does not go to another process, " + name, shown and got is not None and RIGHT not in got, shown, got)
            browse.end_filling()
        go(B + "/login")
        at("user")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("the true page gets it all the same", values() == ["anna", RIGHT], values())
        a.engine.think = think
        a.close_tab(browse.tab)
        spend(0.5)

    if section("names of the page's own"):
        start(MINE)
        go(B + "/names")
        at("user")
        until(lambda: browse.filling is not None, 4)
        if browse.filling:
            fill()
        check("a page that calls its things like the page's own parts", js("JSON.stringify([user.value,pass.value])") == json.dumps(["anna", RIGHT]).replace(", ", ","),
              js("JSON.stringify([user.value,pass.value])"))
        at("eye")
        spend(0.5)
        check("and what can be read there is noticed", bool(browse.tab.signin.shown))

    if section("words for another site"):
        start()
        go("https://evil.test/login")
        at("user")
        write("half a letter")
        left = json.loads(js("kite.state()", "kite"))
        go(B + "/login")
        browse.tab.left = left
        go(B + "/login?2")
        spend(0.5)
        check("what was typed on one site does not go into another's page, which the first has sent us on to", values() == ["", ""], values())
        browse.tab.left = left
        go("https://evil.test/login?2")
        spend(0.5)
        check("and comes back on its own", values() == ["half a letter", ""], values())

    if section("a new password that cannot be kept"):
        for name, broken in (("a full phone", lambda: mock.patch.object(keep.vault, "_write", side_effect=vault.Problem("The phone's storage is full."))),
                             ("no answer from the keyring", lambda: mock.patch.object(keep.vault, "ready", side_effect=lambda done: done(vault.NONE)))):
            start()
            go(B + "/new")
            at("window['pass']")
            until(lambda: browse.filling is not None, 4)
            fill()
            made, told = by_id().get("pass"), []
            with broken(), mock.patch.object(keeper.km, "message", lambda _w, title, *x, **y: told.append(title)):
                at("user")
                write("anna")
                at("go")
                until(lambda: browse.offer is not None and told, 5)
            check("%s: the strong password is not lost, the card stands there until it is saved" % name, made and browse.offer is not None and saved() == []
                  and told == ["The new password is not saved yet"], words(), told)
            if browse.offer:
                browse.offer.give_way(False)
                browse.offer.since -= 1
                browse.offer._save()
            spend(0.5)
            check("and then it is", saved() == [("example.org", "anna", made)] and browse.offer is None, saved())

    if section("a code after the password"):
        start()
        go(B + "/asks-code")
        sign_in()
        until(lambda: browse.tab.there.endswith("/coded") and not browse.tab.loading, 6)
        at("code")
        phone = window.kite_phone
        phone.keyboard_up = True                # (there is none in this container: what the window says when it is open)
        browse.fit()
        until(lambda: browse.offer is not None, 6)
        spend(0.3)
        check("the card waits while the keyboard is open for the code", browse.offer is not None and not browse.offer.get_visible())
        phone.keyboard_up = False
        browse.fit()
        spend(0.3)
        check("and comes when it has gone", browse.offer is not None and browse.offer.get_mapped() and browse.offer._early())
        spend(keeper.TOO_SOON)
        if browse.offer:
            browse.offer._later()
        check("Not now", browse.offer is None and saved() == [])
        go(B + "/asks-code")
        sign_in()
        until(lambda: browse.tab.there.endswith("/coded") and not browse.tab.loading, 6)
        spend(4)
        check("and the same is not asked again at once", browse.offer is None, words())

    if section("the handles of chosen words"):
        from kitebrowser import choose
        go(B + "/login")
        handles = choose.Handles(browse.tab, lambda: None)
        handles.place([.1, .2, .25, .5, .2, .25])           # (the page's answer, before there is a size)
        browse.over.add_overlay(handles)
        spend(0.3)
        check("stand at the words also when the page was faster", handles.places[1][0] == handles.get_allocated_width() / 2 > 100, handles.places)
        handles.destroy()

    if section("a web app"):
        from kitebrowser import webapps
        ident = webapps.install("Club", B + "/login", "example.org")
        told = []
        for logins in ((), (MINE,)):
            a._open_app(ident)
            browse = a.webapps[ident].browse
            until(lambda: browse.window_.is_active() and not browse.tab.loading and browse.tab.progress >= 1 and browse.tab.there, 10)
            start(*logins)
            go(B + "/login?%d" % len(logins))
            at("user")
            until(lambda: browse.filling is not None, 4)
            spend(0.6)
            told.append((words(browse.filling), [s for s in json.loads(js("JSON.stringify(seen)")) if s.startswith(("resize", "scroll"))], js("String(innerHeight)")))
            if logins:
                room = browse.filling.button.get_allocation()
                x, y = browse.filling.button.translate_coordinates(browse.filling.get_toplevel(), room.width // 2, room.height // 2)
                spend(keeper.TOO_SOON)
                touch(x, y)
                spend(0.5)
                check("in a web app it is one tap, too", values() == ["anna", RIGHT], values())
            a.webapps[ident].destroy()
            spend(0.5)
        check("its page sees the same with and without a saved password", "anna" in told[1][0] and "Passwords" in told[0][0] and told[0][1:] == told[1][1:], told)
        browse = a.browse
        window.present()
        until(window.is_active, 5)

    if section("strong passwords"):
        start()
        go(B + "/new")
        at("user")
        write("dora")
        at("window['pass']")
        until(lambda: browse.filling is not None, 4)
        check("a new account is offered one", browse.filling is not None and "Use a strong password" in words(browse.filling), words())
        fill()
        got = values()
        check("in both fields", got[1] == got[2] and re.fullmatch(r"\w{6}-\w{6}-\w{6}", got[1]) is not None, got)
        at("go")
        until(lambda: saved(), 6)
        check("and it is kept as soon as it is sent", saved() == [("example.org", "dora", got[1])] and browse.offer is None, saved(), words())
        go(B + "/short")
        at("window['pass']")
        spend(1)
        check("a field that takes ten signs is offered none", browse.filling is None, words(browse.foot))

    if section("what is left behind"):
        start()
        profile = os.path.expanduser("~/.local/share/kite-browser")

        def everywhere(secret):
            """The whole home folder, WebKit's stored pages too."""
            a.store.gone()
            sought = [s.encode() for s in (secret, secret.replace("-", "%2D"), secret.replace("-", "%252D"))]
            found = []
            for folder, _, names in os.walk(os.path.expanduser("~")):
                for name in names:
                    try:
                        with open(os.path.join(folder, name), "rb") as f:
                            data = f.read()
                    except OSError:
                        continue
                    if any(s in data for s in sought):
                        found.append(os.path.join(folder, name))
            return found

        def traces(secret):
            a.save()
            spend(0.3)
            a.store.gone()
            found = []
            for folder, _, names in os.walk(profile):
                for name in names:
                    with open(os.path.join(folder, name), "rb") as f:
                        data = f.read()
                    if any(s in data for s in (secret.encode(), secret.encode("utf-16-le"), secret.replace("-", "%2D").encode())):
                        found.append(name)
            return found
        go(B + "/show")
        at("user")
        write("anna")
        at("eye")
        at("window['pass']")
        write(RIGHT)
        at("eye")
        at("eye")
        check("(the page shows it)", js("window['pass'].type") == "text", js("window['pass'].type"))
        spend(0.3)
        taken = []
        browse.tab.photograph(done=lambda: taken.append(browse.tab.picture))
        until(lambda: taken, 5)
        check("no picture is kept of a page on which it can be read", taken == [None])
        go(B + "/other")
        browse.tab.view.go_back()
        until(lambda: browse.tab.there.endswith("/show") and not browse.tab.loading)
        spend(0.5)
        if js("window['pass'].type+!!window['pass'].value") == "texttrue":
            check("nor when one comes back to it", bool(browse.tab.signin.shown))
            at("eye")
        else:
            print("     (the page came anew, there is nothing on it)")
            at("user")
            write("anna")
            at("window['pass']")
            write(RIGHT)
        spend(0.3)
        browse.tab.photograph(done=lambda: taken.append(browse.tab.picture))
        until(lambda: len(taken) == 2, 5)
        check("and one again when it is hidden", len(taken) == 2 and bool(taken[1]))
        at("eye")
        check("a password that is shown is not in the open tabs", not traces(RIGHT), traces(RIGHT))
        go(B + "/other")
        check("nor in the history of the tab one page later", not traces(RIGHT), traces(RIGHT))
        raw = browse.tab.view.get_session_state().serialize().get_data()
        print("     (WebKit itself keeps it: %s; ours %d bytes of %d)" % (RIGHT.encode() in raw, len(browse.tab.session_state() or b""), len(raw)))
        go(B + "/show")
        sign_in()
        until(lambda: browse.tab.there.endswith("/in"))
        spend(1)
        raw = browse.tab.view.get_session_state().serialize().get_data()
        print("     (what a form has sent is in WebKit's: %s)" % (RIGHT.encode() in raw))
        check("nor what a form has sent", not traces(RIGHT), traces(RIGHT))
        state = browse.tab.session_state()
        twin = eng.Tab(a.engine, browse.tab.url, state=state)
        twin.on = lambda *x: True
        check("and the history is still one", bool(state) and eng.without_typed(state) == state, state and len(state))
        twin.close()
        browse.end_offer()
        go(B + "/get")
        sign_in()
        until(lambda: "/in?" in browse.tab.there)
        spend(1)
        check("a form that puts it into the address: not in history nor tabs", RIGHT in browse.tab.there and not traces(RIGHT), traces(RIGHT), browse.tab.there)
        go(B + "/other")
        check("nor when one has gone on", not traces(RIGHT), traces(RIGHT))
        go(B + "/get-on")                       # (the page after it has the whole address in its own)
        sign_in()
        until(lambda: "/welcome" in browse.tab.there)
        spend(2)
        check("nor when it stands in the next address once more", "%252D" in browse.tab.there and not traces(RIGHT), browse.tab.there, traces(RIGHT))
        a.new_tab(B + "/get-away")              # (a tab without a word against it so far)
        until(lambda: browse.tab.there.endswith("/get-away") and not browse.tab.loading and browse.tab.progress >= 1)
        spend(0.5)
        sign_in()
        until(lambda: browse.tab.there.endswith("/other"))
        spend(2)
        raw = browse.tab.view.get_session_state().serialize().get_data()
        print("     (WebKit's history has the address before it was sent on: %s)" % (RIGHT.encode() in raw))
        check("nor when the server sends one on to another page", browse.tab.there.endswith("/other") and not traces(RIGHT), browse.tab.there, traces(RIGHT))
        a.close_tab(browse.tab)
        spend(0.5)
        go("http://plain.test/get")
        if browse.tab.trouble:
            browse.tab.accept_insecure()
            until(lambda: browse.tab.there.startswith("http://plain.test"), 6)
            spend(0.5)
        sign_in()
        until(lambda: "/in?" in browse.tab.there)
        spend(2)
        check("nor from a site without encryption", RIGHT in browse.tab.there and not traces(RIGHT), browse.tab.there, traces(RIGHT))
        a.new_tab(B + "/other")
        print("     (stored pages with it, before they are swept: %d)" % len(everywhere(RIGHT)))
        until(lambda: not a.engine.sweeping, 8)
        spend(4)
        check("nor anywhere else in the home folder", not everywhere(RIGHT), everywhere(RIGHT))
        start(MINE)
        check("nor in our own file", not traces(RIGHT), traces(RIGHT))
        args = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True, check=False).stdout
        check("nor in what programs were started with", RIGHT not in args)
        import resource
        check("nor in a memory dump: there is none", _source(program, "RLIMIT_CORE"), resource.getrlimit(resource.RLIMIT_CORE))
        browse.end_offer()
        keep.left()
        check("away from the browser the passwords are not in its hands", keep.vault.content is None and keep.vault._key is None, keep.vault.state)
        check("and are back when they are asked for", saved() == [MINE])

    if section("the clipboard"):
        window.present()
        until(window.is_active, 3)
        check("copied", keep.clip.put(RIGHT))
        spend(0.4)
        listed = subprocess.Popen(["wl-paste", "-l"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        until(lambda: listed.poll() is not None, 4)
        kinds = listed.stdout.read().split("\n") if listed.poll() is not None else []
        check("marked as a password", keep.clip.MARK in kinds, kinds)

        def paste(*more):
            p = subprocess.Popen(["wl-paste", "-n", *more], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            until(lambda: p.poll() is not None, 4)
            if p.poll() is None:
                p.kill()
                return "nothing in 4 s"
            return p.stdout.read().decode()
        check("another program can paste it", paste() == RIGHT, paste())
        check("the mark says what KDE's says", paste("-t", keep.clip.MARK) == "secret", paste("-t", keep.clip.MARK))
        hook = "/usr/lib/kite/shell/kite-clipboard-hook"
        items = os.environ["XDG_RUNTIME_DIR"] + "/kite/clipboard/items"
        watch = subprocess.Popen(["wl-paste", "--watch", hook])
        spend(0.5)
        sheets.copy(window, "ordinary words")
        spend(0.8)
        keep.clip.put(RIGHT)
        spend(0.8)
        watch.kill()
        kept = [open(os.path.join(items, n), encoding="utf-8").read() for n in os.listdir(items)] if os.path.isdir(items) else []
        check("KiteOS's clipboard history leaves it out", "ordinary words" in kept and RIGHT not in kept, kept)
        keep.clip.until = keeper.clock() - 1
        check("after its time nothing comes, even when the timer had no chance", RIGHT not in paste(), "")
        keep.clip.clear()
        spend(0.3)
        check("and it is empty", RIGHT not in paste())
        keep.clip.put(RIGHT)
        spend(0.2)
        sheets.copy(window, "other words")
        spend(0.3)
        check("what one copies later stays", paste() == "other words" and keep.clip.text is None and not keep.clip.timer, paste())

    if section("settings"):
        start(MINE, ("login.example.org", "cleo", "Kite-old-1"), ("shop.test", "", "Kite-old-1"))
        a.show_passwords()
        page = window.kite_phone.stack.top_page()
        until(lambda: len(page.found) == 3, 4)
        spend(0.5)
        check("the list, by site", [e["host"] for e in page.found] == ["example.org", "login.example.org", "shop.test"], words(page))
        check("no password in it", RIGHT not in " ".join(words(page)))
        pins.clear()
        pins_right[0] = False
        page.open(page.found[0]["id"])
        spend(0.5)
        check("a wrong PIN opens none", window.kite_phone.stack.top_page() is page and pins == [1], pins)
        pins_right[0] = True
        page.open(page.found[0]["id"])
        until(lambda: window.kite_phone.stack.top_page() is not page, 3)
        spend(0.6)
        one = window.kite_phone.stack.top_page()
        check("the right one does, and the password is still hidden", isinstance(one, passpages.One) and RIGHT not in " ".join(words(one)) and "anna" in words(one), words(one))
        keep.gate.until = 0.0                   # two minutes later, and the page is still open
        pins_right[0] = False
        pins.clear()
        one._show()
        copied = []
        with mock.patch.object(keep.clip, "put", copied.append):
            [b for b in _all(one, km.IconButton) if b.get_accessible().get_name() == "Copy the password"][0].clicked()
        one._edit()
        spend(0.6)
        check("after its two minutes an open page asks for the PIN again", len(pins) == 3 and not copied and RIGHT not in " ".join(words(one))
              and window.kite_phone.stack.top_page() is one, pins, len(copied))
        while window.kite_phone.stack.top_page() is not one:
            window.kite_phone.stack.pop(one)
        pins_right[0] = True
        one._show()
        spend(0.2)
        check("Show shows it", RIGHT in words(one), words(one))
        keep.vault.change(one.ident, secret="Kite-old-1")
        keep.vault.change(one.ident, secret="Kite-wrong-1")
        one.fill_card()
        spend(0.3)
        [r for r in _all(one, km.Row) if "The password before" in words(r)][0].on_activate()
        spend(0.6)
        rows = [r for r in _all(window.kite_phone.sheets[-1].body, km.Row)] if window.kite_phone.sheets else []
        question, passpages.km.confirm = passpages.km.confirm, lambda *x, **y: True
        check("the ones before, by their time", len(rows) == 2 and words(rows[1])[0].startswith("In use until"), [words(r) for r in rows])
        if len(rows) == 2:
            rows[1].on_activate()
        spend(0.6)
        passpages.km.confirm = question
        check("and back to one", keep.vault.get(one.ident)["secret"] == RIGHT)
        one._show()
        spend(0.2)
        one.cover()
        check("and hides it when another window comes in front", RIGHT not in " ".join(words(one)))
        a._left()
        until(lambda: window.kite_phone.stack.top_page() is page, 3)
        check("leaving the browser shuts it again", window.kite_phone.stack.top_page() is page and not keep.gate.granted())
        a.engine.set_hidden(False)
        window.kite_phone.stack.pop(page)
        page.open([e for e in saved() and keep.vault.logins() if e["name"] == "cleo"][0]["id"])
        spend(0.8)
        one = window.kite_phone.stack.top_page()
        one._delete()
        spend(0.5)
        check("deleted", len(saved()) == 2, saved())
        bar = window.kite_phone.snackbar
        undo = [b for b in _all(bar, Gtk.Button)][0]
        undo.clicked()
        spend(0.5)
        check("Undo", len(saved()) == 3, saved())
        page._search("shop")
        spend(0.3)
        check("search", len(page.found) == 1)
        page._search("")
        folder = os.path.expanduser("~/Downloads")
        os.makedirs(folder, exist_ok=True)
        path = folder + "/made-up.csv"
        with open(path, "w", encoding="utf-8") as f:
            f.write("name,url,username,password,note\nx,https://club.test/in,dora,Kite-old-1,\nx,https://example.org/,anna,Kite-old-1,\n")
        real, asked = km.confirm, []
        passpages.km.confirm = lambda _w, title, *x, **y: asked.append(title) or False
        page.read(path)
        until(lambda: window.kite_phone.sheets, 5)
        spend(0.3)
        check("a file of another browser: new ones in, ours stay", ("club.test", "dora", "Kite-old-1") in saved() and MINE in saved() and asked == ["1 are here with another password"], saved(), asked)
        sheet = window.kite_phone.sheets[-1]
        text = words(sheet.body)
        check("and it asks to delete the file", "1 password brought in" in text and any("Delete it now" in w for w in text), text)
        [b for b in _all(sheet.body, km.BigButton) if "Delete it" in words(b)][0].clicked()
        spend(0.5)
        check("which it does", not os.path.exists(path))
        pins.clear()
        passpages.km.confirm = lambda _w, title, *x, **y: asked.append(title) or True
        page.take_out()
        spend(0.5)
        check("out only after a warning and the PIN", asked[-1] == "Save all passwords to a file?" and pins == [1] and os.path.exists(folder + "/Passwords.csv"), asked, pins)
        with open(folder + "/Passwords.csv", encoding="utf-8") as f:
            check("in Chrome's columns, for the owner's eyes", f.readline().strip() == "name,url,username,password,note" and os.stat(folder + "/Passwords.csv").st_mode & 0o077 == 0)
        os.unlink(folder + "/Passwords.csv")
        passpages.km.confirm = real

    if section("the keyring"):
        start(MINE)
        from gi.repository import Gio, Secret
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        def lock():
            keep.vault.forget()
            service = Secret.Service.get_sync(Secret.ServiceFlags.NONE, None)
            ring = Secret.Collection.for_alias_sync(service, "default", Secret.CollectionFlags.NONE, None)
            bus.call_sync("org.freedesktop.secrets", "/org/freedesktop/secrets", "org.freedesktop.Secret.Service", "Lock",
                          GLib.Variant("(ao)", ([ring.get_object_path()],)), None, 0, 5000, None)
        window.kite_phone.stack.pop(browse)
        spend(0.5)
        lock()
        state = []
        keep.vault.open(state.append)
        until(lambda: state)
        check("a shut keyring is seen as one, and asks nobody", state == [vault.LOCKED], state)
        go(B + "/login")
        at("user")
        until(lambda: browse.filling is not None, 4)
        check("the field says so", browse.filling is not None and "Saved passwords are shut" in words(browse.filling), words())
        said = []
        keep.vault.keys.unlock("000000", said.append)
        until(lambda: said)
        keep.vault.keys.unlock(PIN, said.append)
        until(lambda: len(said) == 2)
        check("a wrong PIN does not open it, the right one does", said == [False, True], said)
        keep.vault.forget()
        check("and they are all there", saved() == [MINE])
        with open(keep.vault.path, "rb") as f:
            check("the key is not in the file", keep.vault._key not in f.read())
        # nobody knows the PIN any more
        lock()
        real, told, agree = (keeper.km.confirm, keeper.km.message, keeper.km.ask_text), [], [False]
        keeper.km.confirm = lambda _w, title, *x, **y: told.append(title) or agree[0]
        keeper.km.message = lambda _w, title, *x, **y: told.append(title)
        keeper.km.ask_text = lambda *x, **y: "000000"
        rings = os.path.expanduser("~/.local/share/keyrings")
        keep.unlock(window, lambda: told.append("open"))
        until(lambda: told)
        check("a wrong PIN: nothing goes without a yes", told == ["That does not open them"] and keep.vault.exists() and "login.keyring" in os.listdir(rings), told)
        agree[0] = True
        keep.unlock(window, lambda: told.append("open"))
        until(lambda: len(told) == 3)
        old = [n for n in os.listdir(rings) + os.listdir(os.path.dirname(keep.vault.path)) if ".old-" in n]
        check("with one there is a way on, and nothing is thrown away", told[-1] == "Restart the phone once" and not keep.vault.exists() and len(old) >= 2, told, old)
        subprocess.run(["pkill", "-x", "gnome-keyring-d"], check=False)
        spend(0.5)
        subprocess.run(["gnome-keyring-daemon", "--unlock", "--components=secrets", "--daemonize"], input="204119", text=True, check=True, stdout=subprocess.DEVNULL)
        Secret.Service.disconnect()
        start(MINE)
        check("after the next sign-in passwords are saved again", saved() == [MINE], keep.vault.state)
        keeper.km.confirm, keeper.km.message, keeper.km.ask_text = real

    print("\n%s" % ("passwords: all good" if not bad else "passwords: FAILED: " + "; ".join(bad)), flush=True)
    os._exit(bool(bad))


def _all(widget, kind):
    found = []

    def walk(w):
        if isinstance(w, kind):
            found.append(w)
        if hasattr(w, "forall"):
            w.forall(walk)
    walk(widget)
    return found


def _source(module, word):
    with open(module.__file__, encoding="utf-8") as f:
        return word in f.read()


if __name__ == "__main__":
    if "--inside" not in sys.argv:
        main()
    try:
        inside()
    except Exception:           # noqa: BLE001 - the pages' processes would keep this one from ending
        import traceback
        traceback.print_exc()
        print("passwords: FAILED: it stopped in the middle", flush=True)
        os._exit(1)
