#!/usr/bin/env python3
"""Web apps in the whole program: webapps_test.py OUT [PART,...] (root, test container, KiteOS's packages laid over /usr).
The browser runs without a window, is asked over the bus as kitelife asks it, and tells a notification server that writes all
down. Sites: chat_site.py. docs/WEBAPPS.md says what is proven here."""
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import chat_site  # noqa: E402
import engine_test  # noqa: E402

NOTES = "/tmp/notes.jsonl"


def main():
    import wayfire
    chat_site.begin(engine_test)
    engine_test.servers()
    open(NOTES, "w").close()
    os.chmod(NOTES, 0o666)
    with open("/tmp/meminfo", "w", encoding="ascii") as f:     # as much as the phone has
        f.write("MemTotal: 3700000 kB\nMemAvailable: 2000000 kB\n")
    screen = wayfire.Wayfire(sys.argv[1] + "/wayfire.log")
    env = wayfire.env(WAYLAND_DISPLAY=screen.display, PYTHONUNBUFFERED="1", KITE_PHONE="1", GIO_USE_VFS="local", GSETTINGS_BACKEND="memory", KITE_MEMINFO="/tmp/meminfo", MEMORY_PRESSURE_WATCH="/dev/null",
                      G_MESSAGES_PREFIXED="", GIO_USE_NETWORK_MONITOR="base")
    done = subprocess.run(wayfire.USER + ["dbus-run-session", "--", sys.executable, os.path.abspath(__file__), "--inside", *sys.argv[1:]],
                          env=env, timeout=1500, check=False)
    sys.exit(done.returncode)


# ------------------------------------------------------------- the notifications' server, a program of its own
def notes():
    from gi.repository import Gio, GLib
    xml = """<node><interface name="org.freedesktop.Notifications"><method name="GetCapabilities"><arg type="as" direction="out"/></method>
<method name="GetServerInformation"><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/><arg type="s" direction="out"/></method>
<method name="CloseNotification"><arg type="u" direction="in"/></method>
<method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method></interface></node>"""
    last = [0]

    def called(_bus, _sender, _path, _interface, method, params, call):
        with open(NOTES, "a", encoding="utf-8") as f:
            if method == "Notify":
                app, replaces, icon, title, body, _acts, hints, _t = params.unpack()
                last[0] = replaces or last[0] + 1
                hints.pop("image-data", None)
                f.write(json.dumps({"id": last[0], "app": app, "icon": icon, "title": title, "body": body, "hints": hints, "replaces": replaces, "at": time.time()}) + "\n")
                return call.return_value(GLib.Variant("(u)", (last[0],)))
            if method == "CloseNotification":
                f.write(json.dumps({"closed": params.unpack()[0]}) + "\n")
                return call.return_value(None)
        return call.return_value(GLib.Variant("(as)", (["body"],)) if method == "GetCapabilities" else GLib.Variant("(ssss)", ("t", "t", "1", "1.2")))
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    bus.register_object("/org/freedesktop/Notifications", Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0], called, None, None)
    Gio.bus_own_name_on_connection(bus, "org.freedesktop.Notifications", 0, None, None)
    GLib.MainLoop().run()


# ------------------------------------------------------------------------------------------------- as the user
def inside(out, parts):
    for folder in ("/usr/lib/kite/ui", "/usr/lib/kite/mobile", "/usr/lib/kite/shell", "/usr/lib/kite/browser"):
        sys.path.insert(0, folder)
    from gi.repository import Gio, GLib
    from kitebrowser import address, memory, store, webapps
    from kitewebapps import rules
    records = webapps.records
    bad, log = [], open(out + "/browser.log", "w", encoding="utf-8")
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    server = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--notes"])
    browser = []

    def check(name, good, *facts):
        print("ok  " if good else "FAIL", name, *(str(f)[:400] for f in facts if not good or len(str(f)) < 160), flush=True)
        if not good:
            bad.append(name)

    def wait(what, seconds=15):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            found = what()
            if found:
                return found
            time.sleep(0.05)
        return what()

    def told(app=None):
        with open(NOTES, encoding="utf-8") as f:
            return [n for n in map(json.loads, f) if "title" in n and app in (None, n["app"])]

    def running():
        return bus.call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", ("org.kiteos.Browser",)), None, 0, 2000,
                             None).unpack()[0]

    def start():
        if not running():
            browser[:] = [subprocess.Popen(["kite-browser", "--background"], stdout=log, stderr=log)]
            wait(running, 30)

    def look(ident, tell=False):
        """(the result, seconds)"""
        start()
        began = time.monotonic()
        try:
            found = bus.call_sync("org.kiteos.Browser", "/org/kiteos/Browser/WebApps", "org.kiteos.Browser.WebApps1", "Check", GLib.Variant("(sb)", (ident, tell)),
                                  None, 0, 240000, None).unpack()[0]
        except GLib.Error as why:
            found = why.message
        return found, round(time.monotonic() - began, 1)

    def say(words):
        with open(chat_site.SAY, "a", encoding="utf-8") as f:
            f.write(words + "\n")

    def visits(host, word="/"):
        return [r[2] for r in chat_site.asked(word, host)]

    def reports(host):
        return [r[2].split("?", 1)[1] for r in chat_site.asked("/report", host)]

    def add(name, host=None, **more):
        return webapps.install(name, "https://%s/" % (host or name.lower() + ".test"), **{"background": "times", "longest": 1, **more})["id"]

    def cost():
        """(MB, seconds of processor) of the browser and everything it has started."""
        tick, mb, cpu = os.sysconf("SC_CLK_TCK"), 0, 0.0
        for pid in [browser[0].pid, *memory._children(browser[0].pid)]:
            try:
                with open("/proc/%d/stat" % pid) as f:
                    fields = f.read().rsplit(")", 1)[1].split()
            except OSError:
                continue
            mb, cpu = mb + memory.used_mb(pid), cpu + sum(map(int, fields[11:15])) / tick
        return mb, cpu

    def end():
        if browser and browser[0].poll() is None:
            browser[0].terminate()
            browser[0].wait(15)

    def part(name):
        return not parts or name in parts

    webapps.remove("kite-webapp-" + (lambda ident: (look(ident), ident)[1])(add("Warm", "still.test")))     # (the lists are made ready once, some ten seconds)
    if part("chat"):
        chat = add("Chat")
        say("before it was there")
        found, took = look(chat)
        check("a chat is looked at without a window, and is given a minute", found in (rules.OK, rules.LIMIT) and 50 <= took < 110, found, took)
        check("the page knows that nobody sees it, and may tell", "start=hidden%20granted%20%2F" in reports("chat.test"), reports("chat.test")[:3])
        note = (told("Chat") or [{}])[-1]
        check("its message comes with the app's name, icon and launcher", note.get("title") == "Ben" and note.get("body") == "before it was there"
              and note["icon"] == records.icon_of(records.load(chat)) and note["hints"].get("desktop-entry") == "kite-webapp-" + chat, note)
        check("and the address it names", note.get("hints", {}).get("x-kite-address", "").startswith("https://chat.test/room/7#kite-note-"), note.get("hints"))
        state = records.state(chat)
        check("it is written down", state["result"] == found and state["messages"] == 1 and state["running"] == "" and 28 <= state["took"] <= took + 1, state)
        history = store.Store(os.path.join(GLib.get_user_data_dir(), "kite-browser"))
        check("a look is no visit: it stands in no history", not history.history("chat", 5), history.history("chat", 5))
        history.close()
        check("signed in together with the browser unless one chooses otherwise", records.load(chat)["shared"] and not os.path.exists(records.profile_dir(chat)))
        # the message is tapped when its page has gone
        subprocess.run(["kite-browser", "--app=kite-webapp-" + chat, note["hints"]["x-kite-address"]], stdout=log, stderr=log, timeout=30, check=False)
        check("a tap on it opens the app at that address", wait(lambda: "/room/7" in visits("chat.test"), 20), visits("chat.test")[-4:])
        time.sleep(3)
        found, took = look(chat)
        check("with its window in front there is no check", found == rules.OPENED and took < 5, found, took)
        say("while it is seen")
        check("what comes then the page shows by itself", wait(lambda: any("while%20it%20is%20seen%7Ctrue" in r for r in reports("chat.test")), 10), reports("chat.test")[-2:])
        # another window comes in front of it
        still = add("Still", background="off")
        subprocess.run(["kite-browser", "--app=" + still], stdout=log, stderr=log, timeout=30, check=False)
        time.sleep(6)
        opened = len(visits("chat.test", "/room"))
        say("behind another")
        found, took = look(chat)
        check("a page behind another window is looked at as it is: not loaded a second time", found in (rules.OK, rules.LIMIT) and len(visits("chat.test", "/room")) == opened,
              found, took, visits("chat.test")[-5:])
        check("it knows that nobody sees it, and tells", any(n["body"] == "behind another" for n in told("Chat")), [n["body"] for n in told("Chat")])
        live = next((n for n in told("Chat") if n["body"] == "behind another"), None)
        if live:
            loads = len(visits("chat.test"))
            subprocess.run(["kite-browser", "--app=kite-webapp-" + chat, live["hints"]["x-kite-address"]], stdout=log, stderr=log, timeout=30, check=False)
            check("a tap on that one is heard by the page itself", wait(lambda: any(r.startswith("clicked") for r in reports("chat.test")), 10), reports("chat.test")[-3:],
                  len(visits("chat.test")) - loads)
        end()
    if part("hostile"):
        rude, count, login, dead, worker = add("Rude"), add("Count"), add("Login"), add("Dead", "chat.test"), add("Worker")
        records.change(dead, url="https://nobody-has-this-name.test/")
        found, took = look(rude)
        bodies = [n["body"] for n in told("Rude")]
        check("half an emoji ends nothing: the message and the next one come", found == rules.OK and any("look:" in b for b in bodies) and "after it" in bodies, found, bodies)
        check("a quiet page takes some twenty seconds", 18 <= took < 32, took)
        look(rude)
        hello = [n["hints"].get("x-kite-quiet", False) for n in told("Rude") if "3 new" in n["body"]]
        check("the same greeting at the next look goes to the list only", hello == [False, True], hello)
        found, _took = look(count)
        note = [n["title"] for n in told("Count")]
        check("a site that only counts: one message with the number", note == ["3 unread"], note, found)
        look(count)
        check("and not again while it stays the same", len(told("Count")) == 1, told("Count"))
        found, _took = look(login)
        check("a page that asks who one is says so, and nobody is told of an app just added", found == rules.SIGNED_OUT and not told("Login"), found, told("Login"))
        found, took = look(dead)
        check("a site that is not there: tried once more, then said", found == rules.UNREACHABLE and 7 <= took < 30, found, took)
        look(worker)
        check("what a page sends through its service worker comes as the app's", [n["body"] for n in told("Worker")][:1] == ["from the page through its worker"],
              [(n["app"], n["body"]) for n in told()][-3:])
        leads = add("Leads")
        look(leads)
        check("another site in an app's window cannot speak in the app's name", any(r.startswith("tried") for r in reports("thief.test")) and not told("Leads"),
              reports("thief.test"), told("Leads"))
        records.change(rude, url="https://rude.test/?flood")
        before = len(told("Rude"))
        look(rude)
        check("a flood of messages is cut at twenty a minute", len(told("Rude")) - before <= 40, len(told("Rude")) - before)
        busy = add("Busy")
        found, took = look(busy)
        check("a page that is never quiet ends at its limit", found in (rules.LIMIT, rules.OK) and took < 68, found, took)
        off = add("Quiet", "rude.test", notifications=False)
        look(off)
        check("with its switch off an app says nothing", not told("Quiet"), told("Quiet"))
        check("the browser ends by itself when nothing is left to do", wait(lambda: not running(), 45))
    if part("own"):
        first, second = add("First", "facts.test", shared=False), add("Second", "facts.test", shared=False)
        together = add("Together", "facts.test")
        check("the same address a second time is noticed", webapps.beside("https://facts.test")["id"] == together and webapps.beside("https://chat.test/x") is None)
        for ident in (first, second, together, first):
            look(ident)
        facts = [json.loads(engine_test.urllib.parse.unquote(r[6:])) for r in reports("facts.test") if r.startswith("facts")]
        begins = [f for f in facts if f["w"] == "at once"]
        check("each app has what its site stores to itself; it is there the next time", [f["before"] for f in begins] == ["", "", "", "yes"], begins)
        check("pages have the room of a phone though nobody sees them", all(re.fullmatch(r"3\d\dx[67]\d\d", f["screen"]) for f in facts), {f["screen"] for f in facts})
        check("and get their first pictures", all(f["frames"] > 5 for f in facts if f["w"] == "later"), [f["frames"] for f in facts])
        webapps.remove(first)
        left = lambda: [os.path.join(top, name) for place in (records.data_dir(first), records.cache_dir(first)) for top, dirs, files in os.walk(place) for name in (dirs + files or ["."])]  # noqa: E731
        check("removed: its record, launcher, sign-in and pictures are gone", wait(lambda: not left() and not os.path.exists(records.launcher_path(first)), 10), left())
        time.sleep(12)                          # WebKit writes on: the empty folders of its storage, some seconds later
        came = left()
        end()
        start()
        check("and what comes after that is gone with the browser's next start at the latest", wait(lambda: not left(), 10), left(), "came back: %s" % came)
        end()
    if part("kept"):                            # what tracking prevention throws away after weeks without a tap, and what not
        import datetime
        import sqlite3
        chat, other, warm = add("Facts", "facts.test"), add("Others", "other-facts.test", background="off"), add("Again", "third.test")    # (what one site loads from another is what sets WebKit to clearing up)
        for ident in (chat, other):
            look(ident)
        time.sleep(6)
        end()
        path = os.path.join(GLib.get_user_data_dir(), "kite-browser", "sites", "itp", "observations.db")
        db = sqlite3.connect(path)
        old = time.time() - 60 * 86400           # (WebKit makes a site's row at its first tap; nobody taps here)
        columns = [r[1] for r in db.execute("PRAGMA table_info(ObservedDomains)") if r[1] != "domainID"]
        check("WebKit's table is the one that is known here", {"registrableDomain", "hadUserInteraction", "mostRecentUserInteractionTime"} <= set(columns), columns)
        for n, site in enumerate(("facts.test", "other-facts.test")):
            row = dict.fromkeys(columns, 0) | {"registrableDomain": site, "hadUserInteraction": 1, "mostRecentUserInteractionTime": old, "lastSeen": old}
            db.execute("INSERT OR REPLACE INTO ObservedDomains (%s) VALUES (%s)" % (", ".join(row), ", ".join("?" * len(row))), tuple(row.values()))
        for n in range(1, 36):
            day = datetime.date.today() - datetime.timedelta(n)
            db.execute("INSERT OR IGNORE INTO OperatingDates (year, month, monthDay) VALUES (?, ?, ?)", (day.year, day.month - 1, day.day))
        db.commit()
        db.close()
        before = len(reports("facts.test")), len(reports("other-facts.test"))
        look(warm)
        time.sleep(8)
        for ident in (chat, other):
            look(ident)
        found = [json.loads(engine_test.urllib.parse.unquote(next(r for r in reports(h)[n:] if r.startswith("facts"))[6:]))["before"]
                 for h, n in zip(("facts.test", "other-facts.test"), before)]
        check("after weeks without a tap: what an app has stored that is looked at stays, another site's goes", found == ["yes", ""], found)
        end()
    if part("stay"):
        ident = add("Chat", background="always")
        start()
        call = lambda: bus.call_sync("org.kiteos.Browser", "/org/kiteos/Browser/WebApps", "org.kiteos.Browser.WebApps1", "Connect", None, None, 0, 30000, None)  # noqa: E731
        call()
        check("connected: the page is there without a window", wait(lambda: "socket=open" in reports("chat.test")[-3:], 20), reports("chat.test")[-3:])
        check("it says so when it has been looked at", wait(lambda: records.state(ident)["result"] == rules.OK, 30), records.state(ident))
        began = time.time()
        say("at once")
        note = wait(lambda: next((n for n in told("Chat") if n["body"] == "at once"), None), 5)
        check("a message comes at once", note and note["at"] - began < 1.5, note and note["at"] - began)
        mb, cpu = cost()
        time.sleep(30)
        more = cost()
        print("     connected, one app: %d MB, %.0f ms of processor in 30 s" % (more[0], 1000 * (more[1] - cpu)), flush=True)
        os.kill(next(iter(memory.processes(browser[0].pid).values())), 9)
        def dies():
            os.kill(next(iter(memory.processes(browser[0].pid).values())), 9)
        check("its page's process dies: it is there again by itself", wait(lambda: len(visits("chat.test", "/")) and records.state(ident)["result"] != rules.OK, 10)
              and wait(lambda: records.state(ident)["result"] == rules.OK, 60), records.state(ident))
        dies()
        check("a second time as well", wait(lambda: records.state(ident)["result"] != rules.OK, 10) and wait(lambda: records.state(ident)["result"] == rules.OK, 60),
              records.state(ident))
        loads = len(visits("chat.test", "/report?start"))
        dies()
        wait(lambda: records.state(ident)["result"] != rules.OK, 10)
        time.sleep(25)
        check("a third time within ten minutes it is left alone, and not called connected",
              len(visits("chat.test", "/report?start")) == loads and records.state(ident)["result"] != rules.OK, records.state(ident)["result"], loads)
        records.change(ident, background="off")
        check("switched off, it goes, and the browser with it", wait(lambda: not running(), 45))
    if part("cost"):
        rows = []
        for n in (1, 3):
            idents = [add("Cost%d%d" % (n, k), "chat.test", background="times", longest=1) for k in range(n)]
            start()
            time.sleep(8)
            before, most = cost(), [0]
            import threading
            over = threading.Event()

            def watch():
                while not over.wait(1):
                    most[0] = max(most[0], cost()[0])
            watcher = threading.Thread(target=watch)
            watcher.start()
            took = [look(i)[1] for i in idents]
            over.set()
            watcher.join()
            time.sleep(3)
            after = cost()
            left = [p for p in memory._children(browser[0].pid) if open("/proc/%d/comm" % p).read().startswith(("tab-", "WebKitWebPro"))]
            check("nothing of %d app(s) is left in memory" % n, len(left) <= 2, len(left))
            rows.append((n, took, before[0], most[0], after[0], round(after[1] - before[1], 2)))
            end()
        for n, took, idle, most, left, cpu in rows:
            print("     %d look(s): %s s; %d MB before, %d MB at most, %d MB after; %.2f s of processor" % (n, took, idle, most, left, cpu), flush=True)
        check("three looks one after the other take no more memory than one", rows[1][3] < rows[0][3] * 1.25, rows)
    only = [p[5:] for p in parts if p.startswith("real:")]
    if "real" in parts or only:                      # the internet's own, nobody signed in; by hand, and nothing here can fail
        from kitebrowser import apppages
        from kitewebapps import lookup
        for url in ("web.whatsapp.com", "web.telegram.org/a/", "web.telegram.org/k/", "teams.microsoft.com", "outlook.live.com/mail/", "www.instagram.com",
                    "discord.com/app", "www.bbc.co.uk/news") if not only else only:
            url = lookup.address(url)
            found = lookup.look_up(url, apppages.getter())
            icons = lookup.icons(found, "/tmp/run", apppages.getter())
            ident = webapps.install(found.name, url, background="times", longest=2, shared=False, wide=lookup.drawn(url) in apppages.WIDE)["id"]
            size = apppages.ZOOM.get(lookup.drawn(url))
            if size:
                kept = store.Store(records.profile_dir(ident))
                kept.set_site(url.split("/")[2].split(".", 1)[1], "zoom", size)
                kept.close()
            start()
            time.sleep(3)
            before, most = cost(), [0]
            over = __import__("threading").Event()

            peak = {}

            def watch(over=over, most=most, peak=peak):
                while not over.wait(1):
                    now = cost()[0]
                    if now > most[0]:
                        most[0] = now
                        peak.clear()
                        for pid in [browser[0].pid, *memory._children(browser[0].pid)]:
                            try:
                                with open("/proc/%d/comm" % pid) as f:
                                    name = f.read().strip()
                            except OSError:
                                continue
                            if memory.used_mb(pid) > 5:
                                peak[name + ":%d" % pid] = memory.used_mb(pid)
            watcher = __import__("threading").Thread(target=watch)
            watcher.start()
            result, took = look(ident)
            over.set()
            watcher.join()
            print("     %-28s %-12s icons %d, share %s: %s after %.0f s, %.1f s of processor, %d MB at most %s"
                  % (url[8:], found.name, len(icons), bool(found.share), result, took, cost()[1] - before[1], most[0], peak), flush=True)
            start()
            subprocess.run(["kite-browser", "--app=" + ident], stdout=log, stderr=log, timeout=90, check=False)
            time.sleep(12)
            print("     in its window: %d MB" % cost()[0], flush=True)
            subprocess.run(["grim", "-s", "1", "%s/real-%s.png" % (out, ident)], check=False)
            end()
    end()
    server.terminate()
    log.close()
    with open(out + "/browser.log", encoding="utf-8", errors="replace") as f:
        words = f.read()
    check("nothing went wrong inside the browser", "Traceback" not in words, words[words.find("Traceback"):][:1500])
    print("web apps: all good" if not bad else "web apps: FAILED: " + "; ".join(bad), flush=True)
    del address
    sys.exit(bool(bad))


if "--notes" in sys.argv:
    notes()
elif "--inside" in sys.argv:
    inside(sys.argv[2], sys.argv[3].split(",") if len(sys.argv) > 3 else [])
else:
    main()
