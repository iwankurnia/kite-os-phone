"""A web app without a window: a check that ends when the page has nothing
more to do, or a connection that stays. The browser is asked to do nothing a
person did not ask for: no window, no download, no sound, no microphone,
camera or place; what the site wants to tell goes to the desktop (send.py).
"""
import base64
import json
import os
import signal
import time

from . import brave, pipe, rules, send, store

EXCEPT_WORKERS = [{"type": "service_worker", "exclude": True}, {}]      # those come to us from the browser itself
DENIED = ("audioCapture", "videoCapture", "geolocation", "displayCapture", "midi", "nfc")
LOADING = 45                    # s until the page must have begun to answer (a check: its whole time)
SETTLED = 15                    # s after a page has come: by then it shows a sign-in when it wants one
ONCE_MORE = 8                   # s after which a check that found nobody tries again, once: the network has just come up
TRY_AGAIN = (10, 60, 300, 900)  # s between two tries of a connection whose site does not answer; the last for ever
COUNT_LATER = 4                 # s that a message has to come before the bare number of unread ones is told
FACES, FACES_PER = 12, 60       # pictures of senders decoded at most in so many seconds (each costs a process), and kept: 40
# What the page itself can say about how it is there. Asked in a world of its own, which the site does not see.
LOOK = """(() => {
  const seen = (e) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== "hidden"; };
  const n = performance.getEntriesByType("navigation")[0] || {};
  // a field for a password, or a form that wants nothing but a name (many ask for the password on the next page); not one
  // that finds people by their names
  const alone = (e) => e.form && e.type !== "search" && e.form.getAttribute("role") !== "search" && e.form.method !== "dialog" &&
    [...e.form.elements].filter((o) => o !== e && /^(text|email|tel|search|textarea|select-one)$/.test(o.type) && seen(o)).length === 0 &&
    [...e.form.elements].some((o) => o.type === "submit" || o.type === "button" || o.type === "password");
  return { status: n.responseStatus || 0, title: String(document.title).slice(0, 300),
           asks: [...document.querySelectorAll("input[type=password]")].some(seen) ||
                 [...document.querySelectorAll("input[autocomplete~=username], input[autocomplete~=webauthn]")].some((e) => seen(e) && alone(e)) };
})()"""
AGAIN = 24 * 3600               # s: a connection that has stood so long begins anew (the site has been renewed, memory)


def script(way_out):
    with open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "page.js"), encoding="utf-8") as f:
        return f.read().replace('"KITE"', json.dumps(way_out))


COUNT = "\n count"               # the tag of "3 unread" among the site's own (which have no line break)


class Stopped(Exception):
    """We were asked to end (the person opens the window, signs out ...)."""


class Page:
    """The app's page in a browser without a window. LONGEST: seconds a check may take; None: it stays."""

    def __init__(self, app, browser, longest=None, start=pipe.Browser, clock=time.monotonic, sender=send, log=None):
        self.app, self.clock, self.sender, self.log = app, clock, sender, log
        self.stopping, self.online, self.offline = False, False, False
        self.state = store.state(app["id"])
        self.known = brave.learn(browser)
        brave.prepare(app)
        self.began = clock()
        self.quiet = rules.Quiet(self.began, longest) if longest else None
        self.messages = rules.Messages(self.began, self.state["greeted"])
        self.told, self.numbers, self.pictures = 0, {}, {}
        self.way_out = "_" + os.urandom(6).hex()
        self.source = script(self.way_out)
        self.session = self.target = self.frame = None
        self.front = set()
        self.url, self.failed, self.crashed = app["url"], "", False
        self.asks, self.title, self.badge, self.tries, self.moved = False, "", None, 0, False
        self.count = self.state["count"]        # the unread ones that are known of
        self.shown, self.heard = 0, False       # the title's number, and whether this page has said one
        self.sure = False                       # the page that is there has been looked at (look()): before that nothing is known
        self.spoke = False                      # it has told something, or opened a connection
        self.count_due = self.last_told = None
        self.faces = []                         # when a picture was decoded
        self.kinds = {}
        self.b = start(brave.hidden_command(browser, app, self.known.get("agent", "")))
        self.wake_r, self.wake_w = os.pipe()
        os.set_blocking(self.wake_r, False)
        os.set_blocking(self.wake_w, False)
        self.b.wake = self.wake_r, self._woken
        for method, handler in (
                ("Target.attachedToTarget", self.attached), ("Target.targetCrashed", self.on_crash),
                ("Debugger.paused", self.on_paused), ("Runtime.bindingCalled", self.on_word),
                ("Page.javascriptDialogOpening", self.on_question),
                ("Page.loadEventFired", self.on_there), ("Page.frameNavigated", self.on_moved),
                ("Page.navigatedWithinDocument", self.on_moved_inside)):
            self.b.on(method, handler)
        if self.quiet:
            self.b.on("Network.requestWillBeSent", self.on_request)
            self.b.on("Network.loadingFinished", self.on_loaded)
            self.b.on("Network.loadingFailed", self.on_loaded)
            self.b.on("Network.dataReceived", self.on_part)
            self.b.on("Network.webSocketCreated", self.on_socket)
            self.b.on("Network.webSocketFrameReceived", self.on_frame)
            self.b.on("Network.webSocketClosed", self.on_loaded)

    # ---- being told to end, that the network has gone, that it is back
    def stop(self, *_):
        self.stopping = True
        self._wake()

    def back_online(self, *_):
        self.online, self.offline = True, False
        self._wake()

    def went_offline(self, *_):
        self.offline = True
        self._wake()

    def _wake(self):
        try:
            os.write(self.wake_w, b"x")
        except OSError:
            pass

    def _woken(self):
        try:
            os.read(self.wake_r, 100)
        except OSError:
            pass
        if self.stopping:
            raise Stopped

    # ---- the browser's side
    def open(self):
        b = self.b
        b.ask("Browser.getVersion", timeout=30)
        b.tell("Browser.setDownloadBehavior", behavior="deny")
        for name in DENIED:
            b.tell("Browser.setPermission", permission={"name": name}, setting="denied")
        # The empty page it starts with stays in front: then the app's is one nobody looks at ("hidden"), as it is.
        self.front = {t["targetId"] for t in b.ask("Target.getTargets").get("targetInfos", []) if t.get("type") == "page"}
        self.target = b.ask("Target.createTarget", url="about:blank", background=True).get("targetId")
        b.ask("Target.setAutoAttach", autoAttach=True, waitForDebuggerOnStart=True, flatten=True)
        end = self.clock() + 10
        while self.session is None and self.clock() < end:
            b.step(0.2)
        if not self.session:
            raise pipe.Gone("no page")
        self.load()

    def load(self):
        self.failed, self.asks = "", False
        patience = max(5, self.quiet.left_at_all(self.clock())) if self.quiet else LOADING
        try:
            answer = self.b.ask("Page.navigate", session=self.session, timeout=patience, url=self.app["url"])
        except pipe.Late:
            answer = {"errorText": "it took too long"}
        self.failed = self.failed or answer.get("errorText") or answer.get("error") or ""
        if not self.quiet:
            self.look(first=True)               # "connected" is said of a site that has answered, not of an error page

    def look(self, first=False):
        """Is the site itself there, and does it ask who one is? What the page's address does not say. FIRST: it has only
        just come; whether it is an error is known by now, a sign-in may still appear."""
        if self.failed or not self.frame:
            return
        try:
            world = self.b.ask("Page.createIsolatedWorld", session=self.session, timeout=10, frameId=self.frame)
            answer = self.b.ask("Runtime.evaluate", session=self.session, timeout=10, returnByValue=True, expression=LOOK,
                                contextId=world.get("executionContextId", 0))
        except pipe.Late:
            self.failed = "it does not answer"
            return
        found = (answer.get("result") or {}).get("value")
        if not isinstance(found, dict):
            return                              # (on its way to another page)
        status = found.get("status")
        # (some sites of one page answer 404 to each address of their own and work all the same)
        if isinstance(status, int) and (status >= 500 or status in (408, 429)) and not self.spoke:
            self.failed = "the site says %d" % status
        if first:
            return
        self.asks, self.sure = found.get("asks") is True, True
        self.title = str(found.get("title") or "")
        if not self.heard:                      # (page.js tells of numbers only, not that there is none)
            self.shown = rules.count_of(self.title)
            self.counted()

    def attached(self, params, _parent):
        info, session = params.get("targetInfo") or {}, params.get("sessionId")
        kind = info.get("type")
        b = self.b
        if kind == "page" and info.get("targetId") != self.target:
            if info.get("targetId") in self.front:
                b.tell("Runtime.runIfWaitingForDebugger", session=session)
            else:                               # a window the site opens by itself
                b.tell("Target.closeTarget", targetId=info.get("targetId"))
            return
        if kind == "page":
            self.session = session
        self.kinds[session] = kind
        hello = {"userAgent": self.known.get("agent", ""), "userAgentMetadata": self.known["hints"]} \
            if self.known.get("hints") else None
        if kind in ("page", "iframe"):
            b.tell("Target.setAutoAttach", session=session, autoAttach=True, waitForDebuggerOnStart=True, flatten=True,
                   filter=EXCEPT_WORKERS)
            b.tell("Runtime.enable", session=session)           # (without it a way out is forgotten with the next page)
            b.tell("Runtime.addBinding", session=session, name=self.way_out)
            b.tell("Page.enable", session=session)
            b.tell("Page.addScriptToEvaluateOnNewDocument", session=session, source=self.source, runImmediately=True)
            if hello:
                b.tell("Emulation.setUserAgentOverride", session=session, **hello)
            if self.quiet:
                b.tell("Network.enable", session=session, maxTotalBufferSize=0, maxResourceBufferSize=0)
        elif kind in ("service_worker", "worker", "shared_worker"):
            if kind == "worker":
                b.tell("Target.setAutoAttach", session=session, autoAttach=True, waitForDebuggerOnStart=True, flatten=True,
                       filter=EXCEPT_WORKERS)
            b.tell("Runtime.addBinding", session=session, name=self.way_out)
            if hello:
                b.tell("Network.setUserAgentOverride", session=session, **hello)
            # A worker's ServiceWorkerRegistration is not there yet while it waits: it is held once more, just before its
            # own first line (on_paused).
            b.tell("Debugger.enable", session=session)
            b.tell("Debugger.setInstrumentationBreakpoint", session=session, instrumentation="beforeScriptExecution")
            if self.quiet:                      # (some chats hold their connection in a worker)
                b.tell("Network.enable", session=session, maxTotalBufferSize=0, maxResourceBufferSize=0)
        b.tell("Runtime.runIfWaitingForDebugger", session=session)

    def on_paused(self, _params, session):
        self.b.tell("Runtime.evaluate", session=session, expression=self.source)
        self.b.tell("Debugger.disable", session=session)

    def on_crash(self, params, _session):
        if params.get("targetId") == self.target:
            self.crashed = True
            self._wake()

    def on_question(self, _params, session):
        self.b.tell("Page.handleJavaScriptDialog", session=session, accept=False)

    def on_moved(self, params, session):
        frame = params.get("frame") or {}
        if session == self.session and not frame.get("parentId"):
            self.frame = frame.get("id")
            self.failed = "it cannot be reached" if frame.get("unreachableUrl") or str(frame.get("url")).startswith("chrome-error:") else ""
            again = self.sure and not self.failed and frame.get("url") == self.url
            if not again:                       # (a page that loads itself again is taken for what it was, until the next look)
                self.asks = self.sure = False
            self.heard = self.spoke = False
            self.moved = True
            if not self.failed:
                self.url = frame.get("url") or self.url
            if self.quiet:
                self.quiet.message(self.clock())

    def on_moved_inside(self, params, session):
        if session == self.session and params.get("frameId") == self.frame:
            self.url = params.get("url") or self.url

    def on_there(self, _params, session):
        if self.quiet and session == self.session:
            self.quiet.message(self.clock())    # now its own work begins

    # ---- the number of unread ones
    def unread(self):
        """What the site shows: the number on its icon, else the one its title begins with."""
        return self.badge if self.badge is not None else self.shown

    def counted(self):
        """It has changed, perhaps. Fewer: noted; more: a message may follow, and that says more."""
        if 0 <= self.unread() < self.count:
            self.count = self.unread()
        if self.unread() != self.count and self.count_due is None:
            self.count_due = self.clock() + COUNT_LATER
            self._wake()

    def tell_count(self):
        """Told as one message, when there are more than before and no message of the site itself has said so."""
        self.count_due = None
        now, before, self.count = self.unread(), self.count, self.unread()
        self.state["on_icon"] = self.badge is not None
        if now > 0:
            self.knows()
        told = self.last_told is not None and self.clock() - self.last_told < 60
        if now > max(0, before) and before >= 0 and not told and self.app["notifications"]:
            number = self.sender.notify(self.app, "%d unread" % now, "", replaces=int(self.state["tags"].get(COUNT) or 0))
            if number:
                self.state["tags"][COUNT] = number
                self.told += 1

    # ---- is it quiet?
    def on_request(self, params, session):
        request = params.get("request") or {}
        self.quiet.begin(params.get("requestId"), str(request.get("method")), str(request.get("url")), self.clock(),
                         str(params.get("type") or "Other"))

    def on_loaded(self, params, _session):
        self.quiet.done(params.get("requestId"), self.clock(), params.get("encodedDataLength") or 0)

    def on_part(self, params, _session):
        self.quiet.part(params.get("requestId"), params.get("dataLength") or 0, self.clock())

    def on_socket(self, params, _session):
        self.spoke = True
        self.quiet.connect(params.get("requestId"), self.clock())

    def on_frame(self, params, _session):
        self.quiet.part(params.get("requestId"), len((params.get("response") or {}).get("payloadData") or ""), self.clock())

    # ---- what the site tells
    def on_word(self, params, _session):
        """Whatever a site sends, one bad message never ends the check, nor the connection."""
        if params.get("name") != self.way_out:
            return
        try:
            word = json.loads(params.get("payload") or "")
            if isinstance(word, dict) and isinstance(word.get("id"), str):
                self.take(word)
        except (Stopped, pipe.Gone):
            raise
        except Exception as e:                  # noqa: BLE001
            print("kite-webapp: %s: a message that could not be taken: %s" % (self.app["id"], type(e).__name__), flush=True)

    def take(self, word):
        if word.get("k") == "badge":
            self.badge = int(word.get("n") or 0)
            self.counted()
        elif word.get("k") == "count":
            self.shown, self.heard = max(0, int(word.get("n") or 0)), True
            self.counted()
        elif word.get("k") == "close":
            number = self.numbers.pop(word["id"], 0)
            if number:
                self.sender.close(number)
        elif word.get("k") == "show" and self.app["notifications"]:
            self.show(word)

    def show(self, word):
        title, body, tag, url = (store.whole(word.get(k)) for k in ("title", "body", "tag", "url"))
        tag = tag.replace("\n", " ")
        now = self.last_told = self.clock()
        self.knows()
        how = self.messages.take((tag, title, body), now)
        if self.quiet:
            self.quiet.message(now)
        if how == "drop":
            return
        tags = self.state["tags"]
        number = self.sender.notify(self.app, title, body, url=self.address(url), quiet=how == "quiet",
                                    replaces=int(tags.get(tag) or 0) if tag else 0, picture=self.picture(word.get("icon")))
        if not number:
            return
        self.told += how == "show"
        self.numbers[word["id"]] = number
        while len(self.numbers) > 200:
            self.numbers.pop(next(iter(self.numbers)))
        if tag:
            tags.pop(tag, None)
            tags[tag] = number
            while len(tags) > 50:
                tags.pop(next(iter(tags)))

    def address(self, url):
        """A message's address, when it is one of the app's own site."""
        return url if url and store.web_address(url) and brave.origin(url) == brave.origin(self.app["url"]) else ""

    def picture(self, packed):
        if not isinstance(packed, str) or not packed or len(packed) > 500_000:
            return None
        key = hash(packed)
        if key in self.pictures:
            self.pictures[key] = self.pictures.pop(key)         # used last: forgotten last
            return self.pictures[key]
        now = self.clock()
        self.faces = [t for t in self.faces if now - t < FACES_PER]
        if len(self.faces) >= FACES:
            return None
        self.faces.append(now)
        try:
            self.pictures[key] = self.sender.picture(base64.b64decode(packed))
        except ValueError:
            self.pictures[key] = None
        while len(self.pictures) > 40:
            self.pictures.pop(next(iter(self.pictures)))
        return self.pictures.get(key)

    # ---- how it goes
    def signed_out(self):
        """By a field that asks who one is, by the address, or because it ends at another site than when it last had
        something to tell (Outlook shows www.microsoft.com to strangers)."""
        return self.asks or rules.looks_signed_out(self.app["url"], self.url) or \
            bool(self.state["home"]) and self.host() not in ("", self.state["home"])

    def host(self):
        from urllib.parse import urlsplit
        try:
            return urlsplit(self.url).hostname or ""
        except ValueError:
            return ""

    def knows(self):
        """It has told something: somebody is signed in, here."""
        self.spoke = True
        self.state.update(proved=True, home=self.host())

    def check(self):
        """Until the page is quiet, or the time is up. A result of rules.py."""
        self.open()
        if self.failed and self.quiet.left_at_all(self.clock()) > 2 * ONCE_MORE:
            end = self.clock() + ONCE_MORE
            while self.clock() < end:
                self.b.step(end - self.clock())
            self.load()
        while not self.failed:
            left = self.quiet.left(self.clock())
            if left <= 0:
                break
            self.b.step(left)
            if self.crashed:
                return rules.BROKEN
        self.look()
        if self.failed:
            return rules.UNREACHABLE
        self.tell_count()
        if self.signed_out():
            return rules.SIGNED_OUT
        return rules.LIMIT if self.clock() >= self.quiet.end else rules.OK

    def stay(self, changed=lambda page: None):
        """Until told to end. CHANGED(page) whenever it is another case: there, not there, asking for a sign-in, offline.
        A site that is not there (also when a page that stood has loaded itself again and found nothing) is tried again
        ever more rarely, and at once when the network comes back; not while there is none."""
        self.open()
        settled = None                          # when a page that has come is looked at more closely
        tries, again = 0, None
        before = None
        while True:
            if self.crashed:
                return rules.BROKEN
            now = self.clock()
            if self.moved:                      # also when the site loads itself again
                self.moved = False
                settled = settled or now + SETTLED      # (some load themselves again all the time)
            if now - self.began >= AGAIN:
                return rules.CUT
            if self.online:
                self.online, tries = False, 0
                if not self.failed:
                    self.look()                 # does it still answer?
                again = now if self.failed else None
            if self.failed and again is None:
                again = now + TRY_AGAIN[min(tries, len(TRY_AGAIN) - 1)]
            elif not self.failed:
                again = None
            if again is not None and now >= again and not self.offline:
                tries, again = tries + 1, None
                self.load()
                continue
            if settled is not None and now >= settled:
                self.look()
                settled = None if self.sure or self.failed else now + SETTLED
                if not self.failed:
                    tries = 0
                continue
            if self.count_due is not None and now >= self.count_due:
                self.tell_count()
            case = self.failed != "", self.offline, self.url, self.asks, tries >= 3
            # What a page is that has only just come is not known yet: neither "connected" nor a sign-in is said of it.
            if case != before and (self.sure or self.failed or self.offline):
                before, self.tries = case, tries
                changed(self)
            times = [self.began + AGAIN, settled, self.count_due, None if self.offline else again]
            self.b.step(max(0, min(t for t in times if t is not None) - self.clock()))

    def close(self):
        self.b.wake = None
        self.b.close()
        for fd in (self.wake_r, self.wake_w):
            os.close(fd)


# ------------------------------------------------------- a place of its own --
def limits(total=None):
    """Bytes the browser of one app may take in the background: a quarter of the computer's memory, 0.7 to 2 GB."""
    if total is None:
        total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    return max(700 << 20, min(2 << 30, total // 4))


def own_scope(ident, what):
    """This process and all it starts in a scope of the person's service manager, with little weight and a limit; False
    when that cannot be had (it runs all the same)."""
    from kiteshell import appscope
    os.nice(10)
    appscope.raise_oom(os.getpid(), 400)
    if not os.path.isdir(appscope.SYSTEMD_RUN):
        return False
    from gi.repository import Gio, GLib
    most = limits()
    props = [("PIDs", GLib.Variant("au", [os.getpid()])), ("Slice", GLib.Variant("s", appscope.SLICE)),
             ("CollectMode", GLib.Variant("s", "inactive-or-failed")),
             ("Description", GLib.Variant("s", "%s%s (%s)" % (store.PREFIX, ident, what))),
             # a page that takes too much loses its own process ("broken"), not the browser and us with it
             ("OOMPolicy", GLib.Variant("s", "continue")),
             ("CPUWeight", GLib.Variant("t", 20)), ("IOWeight", GLib.Variant("t", 20)),
             ("MemoryHigh", GLib.Variant("t", most * 4 // 5)), ("MemoryMax", GLib.Variant("t", most))]
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(appscope.BUS_NAME, appscope.BUS_PATH, appscope.MANAGER, "StartTransientUnit",
                      GLib.Variant("(ssa(sv)a(sa(sv)))", (appscope.unit_name(store.PREFIX + ident + "-" + what, os.getpid()),
                                                          "fail", props, [])), None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None)
        return True
    except GLib.Error as e:
        print("kite-webapp: no scope: %s" % e.message, flush=True)
        return False


def run(app, browser, what, longest=None, page=Page):
    """A check ("check") or a connection ("stay") from its start to its end; the state is written. Its result."""
    ident = app["id"]
    started = store.now()
    if what == "check":
        store.note(ident, running=what, started=started)
    else:                                       # "Connecting": nothing is known before its page has been looked at
        store.note(ident, running=what, started=started, when=started, result="")
    here = None
    result = rules.BROKEN
    ends = (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)

    def early(*_):
        raise Stopped                           # what was begun is put away in order: a folder, a browser that was asked who it is
    try:
        for sig in ends:
            signal.signal(sig, early)
        for sig in (signal.SIGUSR1, signal.SIGUSR2):
            signal.signal(sig, signal.SIG_IGN)
        here = page(app, browser, longest)
        for sig in ends:
            signal.signal(sig, here.stop)
        signal.signal(signal.SIGUSR1, here.back_online)
        signal.signal(signal.SIGUSR2, here.went_offline)
        if what == "check":
            result = here.check()
        else:
            result = here.stay(lambda p: stands(p, started))
    except Stopped:
        result = rules.OPENED
    except (pipe.Gone, OSError) as e:
        print("kite-webapp: %s: %s" % (ident, e), flush=True)
    finally:
        for sig in ends + (signal.SIGUSR1, signal.SIGUSR2):
            signal.signal(sig, signal.SIG_IGN)
        if here is not None:
            here.close()
    state = store.state(ident)
    if here is not None:
        state = dict(state, tags=here.state["tags"], greeted=here.messages.greeted(), count=here.count,
                     proved=here.state["proved"], home=here.state["home"], on_icon=here.state["on_icon"])
    if what == "check":
        ended(app, here, state, result, started)
    else:
        store.note(ident, **dict(state, running=""))
    return result


def ended(app, here, state, result, started):
    """Write a check down, and say once when it has failed three times in a row."""
    if result == rules.SIGNED_OUT and not (state["inside"] or state["proved"]):
        state, tell = dict(state, result=result, running="", failed=0), False   # never signed in: nothing new
    else:
        state, tell = rules.after(state, result, started)
        if tell and result == rules.SIGNED_OUT:
            tell = rules.may_say_signed_out(state, app, started)
            state.update(told_out=started) if tell else state.update(told=False)       # (asked again at the next one)
    if result in (rules.OK, rules.LIMIT) and started - app["created"] > 300:
        state["inside"] = True
    if result in (rules.OK, rules.LIMIT, rules.SIGNED_OUT):
        state["usual"] = rules.usual(state, store.now() - started)
    if result != rules.OPENED:
        state.update(when=started, took=round(store.now() - started, 1), messages=here.told if here else 0,
                     bytes=here.quiet.bytes if here and here.quiet else 0)
    store.note(app["id"], **state)
    if tell:
        from . import words
        send.notify(app, *words.failing(app, result))


def stands(page, started):
    """A connection's state: since when, and whether the site is there."""
    state = store.state(page.app["id"])
    result = rules.OFFLINE if page.offline else rules.UNREACHABLE if page.failed else rules.SIGNED_OUT if page.signed_out() else rules.OK
    now = store.now()
    out = result == rules.SIGNED_OUT and rules.may_say_signed_out(state, page.app, now)
    if out or result == rules.UNREACHABLE and page.tries >= 3 and not state["told"]:
        from . import words
        send.notify(page.app, *words.failing(page.app, result))
        state.update(told_out=now) if out else state.update(told=True)
    if result == rules.OK:
        state.update(inside=state["inside"] or now - page.app["created"] > 300, told=False)
    if result != state["result"] or state["running"] != "stay":
        state["when"] = now                     # since when it is so
    store.note(page.app["id"], **dict(state, running="stay", started=started, result=result, failed=0))
