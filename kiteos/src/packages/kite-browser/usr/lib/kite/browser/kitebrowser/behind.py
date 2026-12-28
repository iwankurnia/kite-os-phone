"""Web apps when nobody looks: a check that ends when the page has nothing more to do, a connection that stays, and what
their sites want to say (docs/WEBAPPS.md). The rules, words and records are the laptops' own (kitewebapps); the page here
is a WebKit view that no window shows, in the same process as the windows.

Nothing here has a clock of its own: kitelife says when an app is looked at (kitelife/webapps.py), over the bus. An app has
one page at most, whoever shows it: a chat that was open twice would throw one of them out."""
import gc
import re
import time

from gi.repository import Gio, GLib, WebKit2

from . import address, engine, memory, store, webapps
from .webapps import records

from kitewebapps import background, rules, send  # noqa: E402

MARK = re.compile(r"#?kite-note-(\d+)$")          # at the end of a message's address: which of the page's messages was tapped
MOST = max(500, memory.total_mb() // 6)          # MB a page may take that nobody looks at (680 with 4 GB): outlook.live.com took 1500 within a minute
COMES_BACK = 2, 600                              # a connected page whose process ends is loaded again so many times in so many seconds
SETTLED = 15                                     # seconds after which a page that has come is asked whether somebody is signed in
STAYS = 20                                       # seconds the browser stays without a window when all is done
SCRIPT = re.compile(r"\.m?js(\?|$)")
STYLE = re.compile(r"\.css(\?|$)")


def clock():
    """Seconds nobody can set, and that go on while the phone sleeps."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class Page(background.Page):
    """One app's page: what it says, and what is known of it. How it is counted and told is background.Page's."""

    def __init__(self, behind, app, tab):         # (background.Page begins a browser here: not its __init__)
        self.behind, self.app, self.tab = behind, app, tab
        self.clock, self.sender, self.log = clock, send, None
        self.state = records.state(app["id"])
        self.quiet, self.began = None, clock()
        self.messages = rules.Messages(self.began, self.state["greeted"])
        self.told, self.numbers, self.pictures, self.faces = 0, {}, {}, []
        self.url, self.failed, self.crashed = app["url"], "", False
        self.asks, self.title, self.badge, self.tries, self.moved = False, "", None, 0, False
        self.count, self.shown, self.heard = self.state["count"], 0, False
        self.sure = self.spoke = self.offline = False
        self.count_due = self.last_told = None
        self.notes, self.urls = {}, []           # number in the shade: WebKit's notification; (title, address) that are to come
        self.ends = []                           # when its process ended by itself
        self.fewer = None                        # (a smaller number in the title, since when)
        self.what = None                         # "check", "stay" or None
        self.timer = self.counting = self.looking = self.trying = 0
        self.then = None
        self.requests = {}

    # ---- what the engine says (Tab.on_app)
    def heard_of(self, word, where):
        """WHERE: the address of the page that says it, known to our own world. app.js runs in every page this window comes to, and
        in those it opens: what it says of the site's permission is that page's own word, which any script there can change."""
        kind = word[0]
        now = self.clock()
        if kind == "url" and len(word) == 3:
            self.urls = [*self.urls[-20:], (str(word[1]), str(word[2]))]
        elif kind == "note" and isinstance(word[1], dict) and self.app["notifications"]:
            if self.tab.store.site(address.place_of(where), "notifications") is not True:
                return
            self.show(dict(word[1], id="w%s" % len(self.numbers)))      # (its tap opens the address: the worker is not told)
            self.keep()
        elif kind == "badge" and isinstance(word[1], int):
            self.badge = word[1]
            self.counted()
        elif self.quiet is None:
            if kind == "open":
                self.spoke = True
        elif kind == "open":
            self.spoke = True
            self.quiet.connect(("c", word[1]), now)
        elif kind == "piece" and isinstance(word[2], (int, float)):
            self.quiet.streams.setdefault(("c", word[1]), now)
            self.quiet.part(("c", word[1]), word[2], now)
        elif kind == "shut":
            self.quiet.done(("c", word[1]), now)
        elif kind == "worker":
            self.quiet.least = max(self.quiet.least, now + rules.TALKS)     # (what it does nobody can see)

    def titled(self, title):
        """More than before counts at once; fewer when that has stood for a minute: titles blink ("(1) Chat", "Ann wrote")."""
        self.title, now, when = title, rules.count_of(title), self.clock()
        if self.fewer is not None and when - self.fewer[1] > 60:
            self.shown = self.fewer[0]
            self.counted()
            self.fewer = None
        if now >= self.shown:
            self.fewer = None
            if now > self.shown:
                self.shown = now
                self.counted()
        elif self.fewer is None or self.fewer[0] != now:
            self.fewer = now, self.fewer[1] if self.fewer else when

    def _wake(self):
        """counted(): the number may be told in a moment, unless a message says more."""
        if not self.counting:
            self.counting = GLib.timeout_add_seconds(background.COUNT_LATER, self._count_now)

    def _count_now(self):
        self.counting = 0
        if self.count_due is not None:
            if self.looked_at():                  # (whoever has the page before them sees the number there)
                self.count, self.count_due = self.unread(), None
                self.state["on_icon"] = self.badge is not None
            else:
                self.tell_count()
            self.keep()
        return False

    def looked_at(self):
        return self.tab.in_sight

    def moved_to(self, url):
        """Another page of it has come, or the same once more."""
        self.asks, self.sure, self.spoke = False, False, False
        self.url, self.failed = url, ""
        if self.quiet:
            self.quiet.message(self.clock())
        if self.what == "stay":
            self._look_later()

    def request(self, resource, uri):
        """WebKit says when something is asked for and when it has come, not each piece of it."""
        if self.quiet is None:
            return
        key, now = ("r", id(resource)), self.clock()
        kind = "Script" if SCRIPT.search(uri) else "Stylesheet" if STYLE.search(uri) else "Fetch"
        self.requests[key] = resource              # (held, or its number would be used again)
        self.quiet.begin(key, "GET", uri, now, kind)

        def over(*_):
            if self.requests.pop(key, None) is not None and self.quiet is not None:
                answer = resource.get_response()
                self.quiet.done(key, self.clock(), answer.get_content_length() if answer else 0)
        resource.connect("finished", over)
        resource.connect("failed", over)

    # ---- what it wants to say
    def notification(self, note):
        """WebKit's notification; its address, if the page has named one, came just before."""
        title, number = note.get_title() or "", note.get_id()

        def closed(*_):
            shown = self.numbers.pop(number, 0)
            if self.notes.pop(number, None) is not None and shown:
                self.sender.close(shown)
        if not self.app["notifications"]:
            return
        self.notes[number] = note
        while len(self.notes) > 50:
            self.notes.pop(next(iter(self.notes)))
        note.connect("closed", closed)
        url = next((u for t, u in reversed(self.urls) if t == title[:300]), "") or self.app["url"]
        self.urls = [pair for pair in self.urls if pair[1] != url]
        self.show({"id": number, "title": title, "body": note.get_body(), "tag": note.get_tag(),
                   "url": url + ("" if "#" in url else "#") + "kite-note-%d" % number})
        self.keep()
        if self.app["background"] == records.OFF:
            self.behind.offer(self.app["id"])

    def pressed(self, url):
        """A message was tapped (its address came back by the launcher). -> where to go, or None: the page itself has heard."""
        found = MARK.search(url)
        url = MARK.sub("", url)
        note = self.notes.pop(int(found.group(1)), None) if found else None
        if note is not None and self.tab.view is not None and not self.failed:
            self.tab.wake()
            note.clicked()
            # (a page that does nothing with it is taken to the message's address, unless that is where the app begins)
            return None
        return None if found and url == self.app["url"] and self.tab.view is not None else url

    # ---- looking at it
    def begin(self, what, longest=None, then=None):
        """what: "check" (THEN(result) at its end) or "stay"."""
        self.stop()
        self.app = records.load(self.app["id"]) or self.app
        self.what, self.then, self.began, self.started = what, then, self.clock(), records.now()
        self.state = records.state(self.app["id"])
        self.count, self.told, self.crashed, self.tries = self.state["count"], 0, False, 0
        self.messages = rules.Messages(self.began, self.state["greeted"])
        if what == "check":
            self.quiet = rules.Quiet(self.began, longest)
            records.note(self.app["id"], running=what, started=self.started)
        else:
            records.note(self.app["id"], running=what, started=self.started, when=self.started, result="")
        self.offline = not self.behind.online()
        fresh = self.tab.view is None or self.tab.trouble or self.tab.app_gone
        self.tab.work()
        if fresh:
            self.failed, self.sure = "", False
        else:
            self.tab.look_again(longest or 30)    # it stood still: its connections may be dead
        self._look_later()
        self._go_on()

    def stop(self):
        for timer in (self.timer, self.looking, self.trying):
            if timer:
                GLib.source_remove(timer)
        self.timer = self.looking = self.trying = 0
        self.quiet, self.what, self.requests = None, None, {}

    def _go_on(self):
        """Is the check over? Asked again when it may be, by the rules' own reckoning."""
        self.timer = 0
        if self.quiet is None:
            return False
        now = self.clock()
        if self.too_large():
            return self.crash()
        left = self.quiet.left(now)
        if self.tab.loading and not self.failed and now < self.quiet.end:
            left = max(left, 1)                   # the page itself is still on its way
        if self.failed and self.tries == 0 and self.quiet.left_at_all(now) > 2 * background.ONCE_MORE:
            self.tries, left = 1, background.ONCE_MORE      # the network has only just come up: once more
            self.trying = GLib.timeout_add_seconds(background.ONCE_MORE - 1, self._again)
        elif self.trying:
            left = 1                              # (it is about to be tried once more)
        elif self.failed and self.tries or self.crashed:
            left = 0
        if left <= 0:
            self._ask(self._over)
        else:
            self.timer = GLib.timeout_add(int(max(0.2, min(left, 2)) * 1000), self._go_on)
        return False

    def too_large(self):
        """Looked at while a check runs, every few seconds, and at each look at a connection."""
        # (a page that leads to another site gets another process, and which one it is now is heard late from a busy one)
        others = {t.process for t in self.tab.engine.tabs if t is not self.tab}
        mine = [pid for name, pid in memory.processes().items() if name not in others]
        for pid in mine:
            memory.give_first(pid)                # (some grow by a gigabyte between two looks)
        if all(memory.used_mb(pid) <= MOST for pid in mine):
            return False
        print("kite-browser: %s takes more than %d MB without being seen: ended" % (self.app["id"], MOST), flush=True)
        self.tab.let_go()
        return True

    def _again(self):
        self.trying = 0
        if self.what == "check" and self.failed:
            self.failed = ""
            self.tab.reload()
        return False

    def _over(self):
        result = rules.BROKEN if self.crashed else rules.UNREACHABLE if self.failed else None
        if result is None:
            self.tell_count()
            result = rules.SIGNED_OUT if self.signed_out() else rules.LIMIT if self.clock() >= self.quiet.end else rules.OK
        self.finish(result)

    def finish(self, result):
        """Write it down as the laptops do (background.ended), and say who asked."""
        if self.what != "check":
            return
        quiet, then, started = self.quiet, self.then, self.started
        state = self._known(records.state(self.app["id"]))
        self.quiet = quiet
        background.ended(self.app, self, state, result, started)
        self.stop()
        self.then = None
        self.tab.rest()
        if then:
            then(result)

    def _known(self, state):
        return dict(state, tags=self.state["tags"], greeted=self.messages.greeted() or state["greeted"], count=self.count,
                    proved=self.state["proved"], home=self.state["home"], on_icon=self.state["on_icon"])

    def keep(self):
        """What was told is written down at once: whatever ends the browser, it is not said twice."""
        records.note(self.app["id"], **self._known(records.state(self.app["id"])))

    # ---- is it there, and does it know who one is?
    def _look_later(self):
        if self.looking:
            GLib.source_remove(self.looking)

        def now():
            self.looking = 0
            self._ask(self._stands)
            return False
        self.looking = GLib.timeout_add_seconds(SETTLED, now)

    def _ask(self, then):
        """LOOK in our own world; THEN() when it has answered, or after 5 s when it does not."""
        view, over = self.tab.view, []

        def go_on(late=True):
            if not over:
                over.append(True)
                then()
            return False
        if view is None or self.failed or self.tab.trouble:
            self.failed = self.failed or ("it cannot be reached" if self.tab.trouble else "")
            return go_on()

        def answered(_view, result):
            if over:
                return
            try:
                import json
                found = json.loads(view.evaluate_javascript_finish(result).to_string())
            except (GLib.Error, ValueError, TypeError):
                found = {}
            status = found.get("status")
            main = view.get_main_resource()
            status = status or (main.get_response().get_status_code() if main and main.get_response() else 0)
            if isinstance(status, int) and (status >= 500 or status in (408, 429)) and not self.spoke:
                self.failed = "the site says %d" % status
            self.asks, self.sure = found.get("asks") is True, True
            go_on()
        view.evaluate_javascript("JSON.stringify(%s)" % background.LOOK, -1, engine.WORLD, None, None, answered)
        GLib.timeout_add_seconds(5, go_on)
        return None

    def _stands(self):
        """A connection: how it stands is written down, and when the site is not there it is tried again, ever more rarely."""
        if self.what != "stay":
            return
        background.stands(self, self.started)
        self.state = records.state(self.app["id"])
        if self.failed and not self.offline:
            wait = background.TRY_AGAIN[min(self.tries, len(background.TRY_AGAIN) - 1)]
            now = self.clock()
            self.ends = [at for at in self.ends if now - at < COMES_BACK[1]]
            if len(self.ends) > COMES_BACK[0]:    # it ends again and again: not loaded for ever
                wait = max(wait, round(self.ends[-COMES_BACK[0] - 1] + COMES_BACK[1] - now) + 1)
            self.tries += 1
            if self.looking:
                GLib.source_remove(self.looking)

            def again():
                self.looking = 0
                self.failed = ""
                self.tab.reload()
                self._look_later()
                return False
            self.looking = GLib.timeout_add_seconds(wait, again)
        elif not self.failed:
            self.tries = 0

    def trouble(self, words):
        """The page did not come."""
        self.failed = words
        if self.what == "stay":
            self._stands()
        elif self.what == "check":
            if self.timer:
                GLib.source_remove(self.timer)
            self._go_on()

    def crash(self):
        self.crashed = True
        self.ends.append(self.clock())
        if self.what == "stay" and self.tab.view is None:
            self.tab.app_gone = True
        if self.what == "check":
            if self.timer:
                GLib.source_remove(self.timer)
            self._over()
        elif self.what == "stay":
            self.trouble("it stopped")

    def network(self, online):
        """A connection hears of it: gone, or back."""
        if self.what != "stay" or online is not self.offline:
            return
        self.offline = not online
        if online and self.failed:
            self.failed, self.tries = "", 0
            self.tab.reload()
        elif online:
            self.tab.look_again(30)
        self._look_later()


class Behind:
    """All apps' pages. APP: the program (app.py)."""

    def __init__(self, app):
        self.app, self.pages, self.queue, self.current = app, {}, [], None
        self.offered = set()
        self.held, self.leaving, self.changing = False, 0, 0
        self.monitor = Gio.File.new_for_path(records.config_dir())
        import os
        os.makedirs(records.config_dir(), mode=0o700, exist_ok=True)
        self.monitor = self.monitor.monitor_directory(Gio.FileMonitorFlags.NONE, None)
        self.monitor.connect("changed", self._record_changed)
        self.count_as_use()
        self.net = Gio.NetworkMonitor.get_default()
        self.net.connect("network-changed", lambda *_: [page.network(self.online()) for page in list(self.pages.values())])

    def online(self):
        return self.net.get_network_available()

    def page(self, ident):
        """IDENT's page: the one it has, or a new one that is not loaded yet. None when there is no such app."""
        app = records.load(ident)
        if app is None:
            return None
        if ident not in self.pages:
            eng = self.app.engine
            own = None if app["shared"] else eng.own(ident, records.profile_dir(ident), records.cache_dir(ident))
            tab = engine.Tab(eng, app["url"], app=ident, own=own)
            page = self.pages[ident] = Page(self, app, tab)
            tab.page, tab.desktop = page, app["wide"]
            self.permit(tab, app)
        self.pages[ident].app = app
        return self.pages[ident]

    def size(self, ident, level=None):
        """How large its page is drawn; LEVEL sets it. Its page need not be there for this."""
        app, page = records.load(ident), self.pages.get(ident)
        if page is not None:
            if level is not None:
                page.tab.set_zoom(level)
            return page.tab.kept("zoom", 1.0) or 1.0
        site = engine.site_of(app["url"])
        kept = self.app.store if app["shared"] else store.Store(records.profile_dir(ident))
        try:
            if level is not None:
                kept.set_site(site, "zoom", None if abs(level - 1) < 0.01 else level)
            return kept.site(site, "zoom", 1.0) or 1.0
        finally:
            if kept is not self.app.store:
                kept.close()

    @staticmethod
    def permit(tab, app, chosen=False):
        """The switch "Notifications" of an app is its site's permission: nobody is asked twice. Together with the browser it only
        gives: off, the app is silent (Page.notification) and the browser's own tabs of the site are as they were; and a no
        that was said in the browser stands until somebody turns the switch on (CHOSEN)."""
        place = address.place_of(app["url"])
        if tab.own:
            tab.store.set_site(place, "notifications", bool(app["notifications"]))
        elif app["notifications"] and (chosen or tab.store.site(place, "notifications") is None):
            tab.store.set_site(place, "notifications", True)

    def count_as_use(self):
        """See Engine.in_use: the sites of apps that share the browser's sign-in and do something in the background."""
        self.app.engine.in_use({engine.site_of(a["url"]) for a in webapps.installed() if a["shared"] and a["background"] != records.OFF})

    # ---- checks, one at a time
    def check(self, ident, then):
        """THEN(result, one of the rules' words) when it has been looked at."""
        self.queue.append((ident, then))
        self._next()

    def _next(self):
        if self.current or not self.queue:
            return self._rest()
        if self.app.outdated() and not self.app.windows_open():
            return self.app.quit()                # an update has replaced the engine: kitelife starts the new one and asks again
        ident, then = self.queue.pop(0)
        self.current = ident
        self._hold(True)
        late = [0]

        def over(result):
            if self.current != ident:
                return
            if late[0]:
                GLib.source_remove(late[0])
                late[0] = 0
            self.current = None
            then(result)
            self._next()
        page = self.page(ident)
        self.count_as_use()
        if page is None or page.looked_at():
            return over(rules.OPENED)             # the person has it before them: it tells by itself
        if page.what == "stay":                   # connected: it has been running since the phone woke; is it still there?
            if page.too_large():
                page.trouble("it takes too much memory")
            elif clock() - page.began > background.AGAIN:
                page.began = clock()
                page.tab.reload()                 # (a day old: the site has been renewed, and pages grow)
            else:
                page.tab.look_again(30)
            GLib.timeout_add_seconds(rules.MINIMUM, lambda: over(rules.OK) and False)
            return None

        def ready():
            if self.current == ident:
                page.begin("check", page.app["longest"] * 60, over)
            return False

        def too_late():
            """It should have been over long ago: something here went wrong. Everybody else would wait behind it, the browser
            never end, and the phone be kept awake for minutes at each round."""
            late[0] = 0
            print("kite-browser: the look at %s did not end" % ident, flush=True)
            page.stop()
            page.then = None
            page.tab.rest()
            over(rules.BROKEN)
            return False
        late[0] = GLib.timeout_add_seconds(page.app["longest"] * 60 + 30, too_late)
        if not self.app.filters_ready:            # the Shields first
            self.app.when_ready(ready)
        else:
            ready()
        return None

    def opened(self, ident):
        """Its window comes in front: a check that runs has nothing more to do."""
        page = self.pages.get(ident)
        if page is not None and page.what == "check":
            page.finish(rules.OPENED)

    # ---- connections
    def connect(self):
        """Begin those that should stand and do not; end those that should not."""
        for app in webapps.installed():
            page = self.pages.get(app["id"])
            stays = app["background"] == records.ALWAYS and self.app.may_stay(app)
            if stays and (page is None or page.what is None):
                self._hold(True)
                page = self.page(app["id"])
                if self.app.filters_ready:
                    page.begin("stay")
                else:
                    self.app.when_ready(self.connect)
            elif not stays and page is not None and page.what == "stay":
                page.stop()
                page.keep()
                records.note(app["id"], running="")
                page.tab.rest()
        for ident in [i for i, page in self.pages.items() if records.load(i) is None]:
            self.app.forget_app(ident)
        self._rest()

    def _record_changed(self, _monitor, file, _other, event):
        name = file.get_basename()
        if not name.endswith(".json"):
            return
        if event == Gio.FileMonitorEvent.DELETED and records.is_id(name[:-5]):
            self.app.was_removed(name[:-5])
        self._changed_soon()

    def _changed_soon(self):
        if not self.changing:
            self.changing = GLib.timeout_add(300, self._changed)

    def _changed(self):
        self.changing = 0
        for ident, page in list(self.pages.items()):
            app = records.load(ident)
            if app is not None:
                if app["notifications"] != page.app["notifications"]:
                    self.permit(page.tab, app, chosen=True)
                page.app = app
                if app["wide"] != page.tab.desktop:
                    page.tab.set_desktop(app["wide"]) if page.tab.view is not None else setattr(page.tab, "desktop", app["wide"])
        self.connect()
        return False

    def stays(self):
        return [i for i, page in self.pages.items() if page.what == "stay"]

    # ---- the browser without a window
    def wait(self):
        """Started without a window: whoever did calls in a moment."""
        self._hold(True)
        self._rest()

    def answer(self, ident):
        """For somebody who asked, when no message says it."""
        app, state = records.load(ident), records.state(ident)
        if app is not None and not state["messages"] and state["result"] != rules.OPENED:
            from kitewebapps import words
            why = None if self.online() else words.REASON[rules.OFFLINE]
            send.notify(app, *words.asked(app, why, state), answer=True)

    def left(self, ident, title):
        """Its window has been closed: the page goes, unless it stays connected."""
        page = self.pages.get(ident)
        if page is None:
            return
        if page.what == "check":
            page.finish(rules.OPENED)
        if page.tab.view is not None:
            page.tab.view.set_is_muted(True)
        page.state = rules.closed_with(records.state(ident), title)
        page.count = page.state["count"]
        page.keep()
        if page.what != "stay":
            page.stop()
            self.end(ident)
        self.connect()

    def offer(self, ident):
        """An app's first message: the shell asks once whether it may look for more when it is closed (kitelife keeps the once)."""
        if ident not in self.offered and self.app.get_dbus_connection() is not None:
            self.offered.add(ident)
            self.app.get_dbus_connection().call("org.kiteos.Life1", "/org/kiteos/Life1", "org.kiteos.Life1", "RequestBackground",
                                                GLib.Variant("(ss)", (webapps.outside(ident), "checkin")), None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, None)

    def end(self, ident):
        """No page of it any more, nor its files open."""
        page = self.pages.get(ident)
        if page is not None and page.what == "check":
            page.finish(rules.OPENED)               # (whoever waits for it goes on; the page may be gone after this)
        page = self.pages.pop(ident, None)
        if page is not None:
            page.stop()
            page.tab.close()
            self.app.engine.end_own(ident)
            page.tab.page = None                  # (page and tab know each other: WebKit gives its part back when both have gone)
            GLib.idle_add(lambda: gc.collect() and False)

    def _hold(self, on):
        """GTK ends a program without a window; one that looks for messages has none."""
        if on and self.leaving:
            GLib.source_remove(self.leaving)
            self.leaving = 0
        if on and not self.held:
            self.held = True
            self.app.hold()

    def _rest(self):
        if self.current or self.queue or self.stays():
            return self._hold(True)
        for ident in [i for i in self.pages if i not in self.app.webapps]:
            self.end(ident)
        if self.held and not self.leaving:
            def go():
                self.leaving, self.held = 0, False
                self.app.release()
                return False
            self.leaving = GLib.timeout_add_seconds(STAYS, go)
        return None
