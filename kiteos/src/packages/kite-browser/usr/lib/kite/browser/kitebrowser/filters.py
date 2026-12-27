"""The ad-blocking lists: from their makers, checked, turned into WebKit's
rules by kite-browser-filters (Brave's adblock-rust) and compiled by WebKit.

Compiled rules are a file every tab maps, so a hundred tabs share one copy.
What is new only takes the place of the old when all of it has worked: with a
damaged download, a full disk or a list WebKit cannot read, yesterday's rules
stay.

When: a look for new lists at most once a day, and only while the browser is
being used, on a connection that is not paid by the megabyte. No timer.
"""
import hashlib
import json
import os
import re
import sys
import tempfile
import time

import gi

gi.require_version("WebKit2", "4.1")
gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup, WebKit2  # noqa: E402

from . import LIB, SHARE, address, fraud  # noqa: E402

DAY = 86400
MOST_BYTES = 12 << 20
# name: (address, title in its head, on unless switched off)
LISTS = {
    "easylist": ("https://easylist.to/easylist/easylist.txt", "EasyList", True),
    "easyprivacy": ("https://easylist.to/easylist/easyprivacy.txt", "EasyPrivacy", True),
    "abpindo": ("https://raw.githubusercontent.com/ABPindo/indonesianadblockrules/master/subscriptions/abpindo.txt", "ABPindo", True),
    "cookies": ("https://secure.fanboy.co.nz/fanboy-cookiemonster.txt", "EasyList Cookie List", False),
}
FRAUD = "fraud"
HTTP_STAYS = ("^http://localhost[:/]", "^http://[^/]*\\.localhost[:/]", "^http://[^/]*\\.local[:/]", "^http://[^/]*\\.lan[:/]",
              "^http://[^/]*\\.home\\.arpa[:/]", "^http://[^/]*\\.internal[:/]", "^http://[0-9.]+[:/]", "^http://\\[", "^http://[^./:]+[:/]",
              "^http://network-test\\.debian\\.org[:/]")       # a hotel's Wi-Fi answers it with its own page (phonesettings/internet.py)
# Hosts in the house, whatever the scheme: this phone itself, and the router, printer and disks around it.
HOUSE = ["^[a-z]+://" + place for place in (
    "localhost[:/]", "[^/:]*\\.localhost[:/]", "127\\.[0-9.]+[:/]", "0\\.0\\.0\\.0[:/]", "10\\.[0-9.]+[:/]", "192\\.168\\.[0-9.]+[:/]",
    "169\\.254\\.[0-9.]+[:/]", "172\\.1[6-9]\\.[0-9.]+[:/]", "172\\.2[0-9]\\.[0-9.]+[:/]", "172\\.3[01]\\.[0-9.]+[:/]",
    "\\[::1\\]", "\\[::ffff:", "\\[f[cd]", "\\[fe[89ab]", "[^/:]*\\.local[:/]", "[^/:]*\\.lan[:/]", "[^/:]*\\.home\\.arpa[:/]", "[^/:]*\\.internal[:/]",
    "[^./:]+[:/]")]


def house():
    """A site on the internet has no business with what stands in the house: one that asks this phone's own ports or the
    router's pages looks for a mark that tells people apart, or for a way in. Pages of the house may ask each other."""
    return [{"trigger": {"url-filter": place, "load-type": ["third-party"], "unless-top-url": HOUSE}, "action": {"type": "block"}} for place in HOUSE]


def check(text, title, old=None):
    """What is wrong with a downloaded list, or None. OLD: the text it would replace."""
    head = text[:4000]
    if not head.lstrip("\ufeff").startswith("[Adblock"):
        return "it is not a filter list"
    if not re.search(r"^! Title: *%s\s*$" % re.escape(title), head, re.M):
        return "it has another title"
    rules = sum(1 for line in text.splitlines() if line and line[0] not in "![")
    if rules < 100:
        return "it is nearly empty"
    if old:
        before = sum(1 for line in old.splitlines() if line and line[0] not in "![")
        if rules < before // 2:
            return "more than half of it is gone"
        if version(text) and version(old) and version(text) < version(old):
            return "it is older than what is here"
    return None


def version(text):
    found = re.search(r"^! Version: *(\d{8,14})\s*$", text[:4000], re.M)
    return found[1] if found else ""


def https_first(allowed=()):
    """Rules that ask for the encrypted form of every page. ALLOWED: hosts the
    person has agreed to visit without."""
    rules = [{"trigger": {"url-filter": "^http://", "resource-type": ["document"], "load-context": ["top-frame"]},
              "action": {"type": "make-https"}}]
    stay = list(HTTP_STAYS) + ["^http://%s[:/]" % re.escape(h).replace("\\-", "-") for h in sorted(allowed)
                               if re.fullmatch(r"[a-z0-9._-]+", h)]
    return rules + [{"trigger": {"url-filter": p}, "action": {"type": "ignore-previous-rules"}} for p in stay]


class Filters:
    """`for_page(shields)` gives the rules for a tab; `on_change()` is called when there are others."""

    def __init__(self, folder, settings=None, share=os.path.join(SHARE, "lists"), tool=os.path.join(LIB, "kite-browser-filters")):
        self.folder, self.share, self.tool = folder, share, tool
        self.settings = settings                        # .get(name, default), .set(name, value)
        os.makedirs(os.path.join(folder, "lists"), mode=0o700, exist_ok=True)
        self.store = WebKit2.UserContentFilterStore.new(os.path.join(folder, "compiled"))
        self.memory = None                              # a store in memory: rules that name a site somebody visits
        self.main, self.https, self.counts = [], None, {}
        self.house = None                               # house(), a part of the Shields
        self.https_private = None                       # the same with what was allowed in private tabs
        self.links = None                               # the script that hides links by their words (links.js)
        self.allowed, self.allowed_private = set(), set()
        self.on_change = lambda: None
        self.building = False
        self.waiting = []                               # who asked for new rules while others were being made
        self.problem = None                             # words for the Shields page
        self.fraud = fraud.Fraud(folder)

    # --- what a tab gets -------------------------------------------------------------
    def for_page(self, shields=True, private=False):
        https = private and self.https_private or self.https
        return ([https] if https else []) + ([self.house] if shields and self.house else []) + (self.main if shields else [])

    def private_done(self):
        """The last private tab is closed: what was allowed there counts no more."""
        self.https_private = None
        self.allowed_private.clear()

    # --- start --------------------------------------------------------------------------
    def start(self, ready=None):
        """Load what was compiled last time (a few ms); compile when there is nothing, when the lists
        that came with an update are newer, or when WebKit has changed its format."""
        def saved(store, result):
            try:
                self.house = store.save_finish(result)
            except GLib.Error as why:
                self.problem = why.message
                print("kite-browser: the rules for the house:", why.message, flush=True)
            self._load(ready)
        rules = json.dumps(house()).encode()
        self._https(lambda: self.store.save("house", GLib.Bytes.new(rules), None, saved))

    def _state(self, state=None):
        path = os.path.join(self.folder, "state.json")
        if state is None:
            try:
                with open(path, encoding="utf-8") as f:
                    found = json.load(f)
                return found if isinstance(found, dict) else {}
            except (OSError, ValueError):
                return {}
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(path + ".new", path)
        return state

    def _load(self, ready):
        state = self._state()
        names = state.get("compiled") or []
        if not names or state.get("lists") != self._fingerprint():
            if names:                                   # the old ones serve until the new are there
                self._load_each(names, lambda ok: (ready and ready(), self.build()))
            else:
                self.build(ready)
            return
        self.counts = state.get("counts", {})
        self._load_each(names, lambda ok: (ready and ready()) if ok else self.build(ready))

    def _load_each(self, names, done):
        found = []

        def one(store, result, name):
            try:
                found.append(store.load_finish(result))
            except GLib.Error:                          # gone, or compiled by another WebKit
                found.append(None)
            if len(found) == len(names):
                good = all(found)
                if good:
                    self.main = found
                    self.links = self._script()
                    self.on_change()
                done(good)
        for name in names:
            self.store.load(name, None, one, name)

    # --- the lists ------------------------------------------------------------------------
    def wanted(self):
        get = self.settings.get if self.settings else lambda name, default: default
        return [name for name, (_, _, on) in LISTS.items() if get("list " + name, on)]

    def path(self, name):
        """The newer of the list fetched here and the one that came with the package."""
        here, shipped = os.path.join(self.folder, "lists", name + ".txt"), os.path.join(self.share, name + ".txt")
        found = [(version(self._read(p)), p == here, p) for p in (here, shipped) if os.path.exists(p)]
        return max(found)[2] if found else None

    @staticmethod
    def _read(path, most=MOST_BYTES):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.read(most)
        except OSError:
            return ""

    def _sources(self):
        own = os.path.join(SHARE, "kite.txt")
        return [p for p in map(self.path, self.wanted()) if p] + ([own] if os.path.exists(own) else [])

    def _fingerprint(self):
        parts = []
        for path in self._sources() + [p for p in (self.tool,) if os.path.exists(p)]:      # (a new converter makes other rules)
            info = os.stat(path)
            parts.append("%s %d %d" % (path, info.st_size, info.st_mtime))
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]

    # --- compiling --------------------------------------------------------------------------
    def build(self, ready=None):
        if self.building:                               # with what is wanted by then, when these are done
            self.waiting.append(ready)
            return
        if not self._sources():                         # none came with the package and none is fetched yet
            return ready and ready()
        self.building = True

        def end():
            self.building = False
            if ready:
                ready()
            waiting, self.waiting = self.waiting, []
            if waiting:
                self._again(waiting, mark)
        mark = self._fingerprint()
        out = os.path.join(self.folder, "build")

        def failed(why):
            self.problem = why
            print("kite-browser: the filter lists could not be prepared:", why, flush=True)
            end()

        def converted(process, result):
            try:
                _, words, _ = process.communicate_utf8_finish(result)
            except GLib.Error as why:
                return failed(why.message)
            if not process.get_successful():
                return failed("the converter stopped")
            try:
                counts = json.loads(words)
            except ValueError:
                return failed("the converter said nothing useful")
            names, made = [], []
            try:
                for kind in ("network", "hide"):
                    with open(os.path.join(out, kind + ".json"), "rb") as f:
                        names.append("%s-%s" % (kind, hashlib.sha256(f.read()).hexdigest()[:16]))
            except OSError as why:
                return failed(why.strerror)

            def compiled(store, result):
                try:
                    made.append(store.save_from_file_finish(result))
                except GLib.Error as why:
                    return failed(why.message)
                if len(made) < 2:
                    return self.store.save_from_file(names[1], Gio.File.new_for_path(os.path.join(out, "hide.json")), None, compiled)
                old = [n for n in self._state().get("compiled") or [] if n not in names]
                try:
                    os.replace(os.path.join(out, "links.json"), os.path.join(self.folder, "links.json"))
                    self._state(dict(self._state(), compiled=names, lists=mark, counts=counts, at=time.time()))
                except OSError as why:                  # a full disk: they serve now, and are made again at the next start
                    print("kite-browser: the filter lists could not be noted down:", why, flush=True)
                    old = []
                self.main, self.counts, self.problem = made, counts, None
                self.links = self._script()
                for name in ("network.json", "hide.json", "counts.json"):
                    try:
                        os.unlink(os.path.join(out, name))
                    except OSError:
                        pass
                self.on_change()
                for name in old:
                    self.store.remove(name, None, lambda store, result: None)
                end()
            self.store.save_from_file(names[0], Gio.File.new_for_path(os.path.join(out, "network.json")), None, compiled)
        try:
            Gio.Subprocess.new(["nice", "-n", "10", self.tool, out] + self._sources(),
                               Gio.SubprocessFlags.STDOUT_PIPE).communicate_utf8_async(None, None, converted)
        except GLib.Error as why:
            failed(why.message)

    def _again(self, waiting, made):
        def all_told():
            for ready in waiting:
                if ready:
                    ready()
        if self._fingerprint() == made:                 # nothing has changed since: those were the right ones
            return all_told()
        self.build(all_told)

    def _script(self):
        try:
            with open(os.path.join(self.folder, "links.json"), encoding="utf-8") as f:
                lists = json.dumps(json.load(f))
            with open(os.path.join(SHARE, "links.js"), encoding="utf-8") as f:
                text = f.read()
        except (OSError, ValueError):
            return None
        return WebKit2.UserScript.new_for_world(text.replace("LISTS);", lists + ");"), WebKit2.UserContentInjectedFrames.ALL_FRAMES,
                                                WebKit2.UserScriptInjectionTime.START, "kite", None, None)

    # --- https first ---------------------------------------------------------------------------
    def _https(self, done, private=False):
        """The rule that asks for https. With hosts that were allowed without, it names them: such a one goes into
        memory (the folder of this sign-in is no disk) and is taken away as soon as WebKit has it."""
        allowed = self.allowed | (self.allowed_private if private else set())
        where = self._in_memory() if allowed else self.store
        mark = "https-" + hashlib.sha256(repr(sorted(allowed)).encode()).hexdigest()[:12]

        def saved(store, result):
            before = self.https, self.https_private
            try:
                found = store.save_finish(result)
                if private:
                    self.https_private = found
                else:
                    self.https = found
            except GLib.Error as why:
                self.problem = why.message
            if allowed:
                store.remove(mark, None, lambda *_: None)
            if before != (self.https, self.https_private):
                self.on_change()
            done()
        where.save(mark, GLib.Bytes.new(json.dumps(https_first(allowed)).encode()), None, saved)

    def _in_memory(self):
        if self.memory is None:
            folder = GLib.get_user_runtime_dir()
            if not os.access(folder, os.W_OK):
                folder = tempfile.mkdtemp(prefix="kite-browser-")
            self.memory = WebKit2.UserContentFilterStore.new(os.path.join(folder, "kite-browser-rules"))
        return self.memory

    def allow_http(self, host, done, private=False):
        """Until the browser ends; when it was a private tab that asked, until the last of those is closed."""
        (self.allowed_private if private else self.allowed).add(host)
        if private or not self.allowed_private:
            return self._https(done, private)
        self._https(lambda: self._https(done, True))

    # --- new lists --------------------------------------------------------------------------------
    def due(self, now=None):
        last = self._state().get("asked", 0)
        now = now or time.time()
        return now - last > DAY or last > now + DAY         # (a clock that was wrong does not stop it for years)

    def update(self, done=None, force=False):
        """Ask for newer lists. Nothing is said about the person: no cookies, no name but "KiteOS"."""
        monitor = Gio.NetworkMonitor.get_default()
        if not force and (not self.due() or monitor.get_network_metered() or not monitor.get_network_available()):
            return done and done(False)
        self._state(dict(self._state(), asked=time.time()))
        if self.main:                                   # (what went wrong last time is asked anew)
            self.problem = None
        session = Soup.Session(timeout=30, user_agent="KiteOS", max_conns=2)
        waiting, news = list(self.wanted()), []
        rest = [FRAUD] if not self.settings or self.settings.get("warn of fraud", True) else []

        def next_one():
            if waiting:
                self._fetch(session, waiting.pop(0), news, next_one)
            elif FRAUD in rest:
                rest.remove(FRAUD)
                self._fetch_fraud(session, next_one)
            elif news:
                self.build(lambda: done and done(True))
            elif done:
                done(False)
        next_one()

    def _fetch(self, session, name, news, done):
        url, title, _ = LISTS[name]

        def end(problem, new):
            if problem:
                self.problem = "%s: %s" % (title, problem)
                print("kite-browser:", self.problem, flush=True)
            elif new:
                news.append(name)
            done()
        self._get(session, url, os.path.join(self.folder, "lists", name + ".txt"), self.path(name), lambda text, old: check(text, title, old), end)

    def _fetch_fraud(self, session, done):
        """The addresses known for fraud. (Not compiled by WebKit: fraud.py looks them up.)"""
        def made(process, result):
            try:
                process.communicate_utf8_finish(result)
            except GLib.Error:
                pass
            self.fraud.load()
            done()

        def end(problem, new):
            if problem:
                print("kite-browser: %s: %s" % (fraud.TITLE, problem), flush=True)
            if not new:
                return done()
            try:
                return Gio.Subprocess.new(["nice", "-n", "10", sys.executable, "-I", fraud.__file__, self.fraud.source, self.fraud.path],
                                          Gio.SubprocessFlags.STDOUT_PIPE).communicate_utf8_async(None, None, made)
            except GLib.Error as why:
                print("kite-browser:", why.message, flush=True)
                return done()
        here = self.fraud.source
        self._get(session, fraud.ADDRESS, here, here if os.path.exists(here) and self.fraud.count else None, fraud.check, end)

    def _get(self, session, url, here, current, examine, end):
        """The list at URL into the file HERE, when it is another than CURRENT and EXAMINE(text, the old one) has nothing against it.
        END(what is wrong or None, is it new)."""
        message = Soup.Message.new("GET", url)
        message.set_flags(Soup.MessageFlags.NO_REDIRECT)            # from this place or not at all
        if current == here:
            message.get_request_headers().append("If-Modified-Since", Soup.date_time_to_string(
                GLib.DateTime.new_from_unix_utc(int(os.stat(here).st_mtime)), Soup.DateFormat.HTTP))
        chunks, size = [], [0]

        def read(stream, result):
            try:
                data = stream.read_bytes_finish(result).get_data()
            except GLib.Error as why:
                return end(why.message, False)
            if data:
                size[0] += len(data)
                if size[0] > MOST_BYTES:
                    stream.close_async(GLib.PRIORITY_LOW, None, None)
                    return end("too large", False)
                chunks.append(data)
                return stream.read_bytes_async(1 << 18, GLib.PRIORITY_LOW, None, read)
            text = b"".join(chunks).decode("utf-8", "replace")
            old = self._read(current) if current else ""
            wrong = examine(text, old)
            if wrong or text == old:
                return end(wrong, False)
            try:
                with open(here + ".new", "w", encoding="utf-8") as f:
                    f.write(text)
                os.replace(here + ".new", here)
            except OSError as why:
                return end(why.strerror, False)
            return end(None, True)

        def answered(session, result):
            try:
                stream = session.send_finish(result)
            except GLib.Error as why:
                return end(why.message, False)
            status = message.get_status()
            if status == Soup.Status.NOT_MODIFIED:
                return end(None, False)
            if status != Soup.Status.OK:
                return end("the server answered %d" % int(status), False)
            return stream.read_bytes_async(1 << 18, GLib.PRIORITY_LOW, None, read)
        session.send_async(message, GLib.PRIORITY_LOW, None, answered)


def describe(url):
    """One blocked address in few words for the Shields sheet: its host."""
    return address.shown_host(address.host_of(url)) or address.safe_text(url)[:60]
