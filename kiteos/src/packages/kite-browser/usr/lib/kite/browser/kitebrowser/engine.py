"""WebKit, set up for a phone and for strangers' pages; and a tab.

Nothing here draws: `Tab` tells its owner what happened through `on(name, ...)`
callbacks and is given answers. ui.py makes the screens from that.

The line that matters: pages are strangers. What they can reach of the browser
is exactly nothing; there is no address (kite:, file:) they can open, no
object in their scripts. What the parts inside the web process report is
treated as a hint about comfort, never as permission.
"""
import contextlib
import functools
import json
import os
import random
import sqlite3
import sys
import time
import urllib.parse

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
gi.require_version("Soup", "3.0")
from gi.repository import Gdk, Gio, GLib, Soup, WebKit2  # noqa: E402

from . import CACHE, FOR_PAGES, LIB, SHARE, address, ime, memory, shut, signin  # noqa: E402

VERSION = "%d.%d" % (WebKit2.get_major_version(), WebKit2.get_minor_version())
AGENT = "Mozilla/5.0 (%s) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 %sSafari/605.1.15"
# The same for every KiteOS phone. Not "X11": YouTube, Facebook and others take that for a computer, whatever stands behind
# it, and send their large pages (asked on 27 December 2026)
MOBILE = AGENT % ("Linux; aarch64", "Mobile ")
DESKTOP = AGENT % ("X11; Linux x86_64", "")         # and for every "desktop site"
DESKTOP_WIDTH = 1000
WORLD = "kite"
MODEL = WebKit2.CacheModel.DOCUMENT_BROWSER
HANGS_AFTER = 9                                     # and WebKit's own 3 before that
AFTER_SOUND = 300                                   # seconds a page that has gone silent out of sight may still go on
BLOCKED_KEPT = 300                                  # addresses of blocked things kept for the Shields sheet

# Switched off for everybody: what tells pages more about the phone than they need, measures clicks for
# advertisers, or fetches pages nobody has opened. Names of WebKit's own feature list (2.54); one that a
# later version drops is skipped, and the test in CI says so.
QUIET = ("Gamepads", "PrivateClickMeasurement", "SpeechSynthesisAPI", "SpeculationRulesPrefetch", "WebGLTimerQueries",
         "EnumeratingVisibleNetworkInterfaces", "GenericCueAPI", "SKAttribution")
LOUD = ("GlobalPrivacyControl",)                    # and on: navigator.globalPrivacyControl
# Whose player gives way to player.js. Everywhere else nothing of ours runs among a page's own scripts.
PLAYER = ["https://%s/*" % host for host in ("www.youtube.com", "m.youtube.com", "music.youtube.com", "www.youtube-nocookie.com")]


MADE = "/var/cache/kite-browser"                    # GStreamer's list as the package has made it (DEBIAN/postinst)


def media_folder():
    """GStreamer's own place for its list of plug-ins, shared with Music, Camera and the rest."""
    return os.path.join(CACHE, "gstreamer-1.0")


def media_lists():
    """The lists of this account. (The package's knows no decoder of the chip: there was none where it was made.)"""
    if not os.path.isdir(media_folder()):
        return []
    return [e.path for e in os.scandir(media_folder()) if e.name.startswith("registry.") and e.name.endswith(".bin")]


def _plugins_changed():
    return max((os.stat(folder).st_mtime for folder in _plugin_folders("/usr/lib")), default=0)


def media_right():
    """The list that is right as it is, or None: newer than the plug-ins, and made while the chip's decoders were the same."""
    newest, codecs = _plugins_changed(), " ".join(shut.decoders())
    for path in sorted(media_lists(), key=lambda path: -os.stat(path).st_mtime):
        try:
            with open(path + ".decoders", encoding="ascii") as f:
                before = f.read()
        except OSError:
            before = ""
        if os.stat(path).st_mtime > newest and before == codecs:
            return path
    made = os.path.join(MADE, "codecs.bin")
    return made if not codecs and os.path.exists(made) and os.stat(made).st_mtime > newest else None


def media_register(done=None):
    """GStreamer's list of what can play what: made here, again after an update of its plug-ins or when the chip's
    decoder has come, and only read by pages. A page's process has no place to keep one, so each page with a film looked
    through all plug-ins anew."""
    def end():
        use_media_list()
        if done:
            done()
    if media_right():
        return end()
    codecs = " ".join(shut.decoders())

    def made(*_):
        for path in media_lists():
            os.utime(path)                      # (GStreamer leaves a list alone that is still right)
            try:
                with open(path + ".decoders", "w", encoding="ascii") as f:
                    f.write(codecs)
            except OSError:
                pass
        end()
    code = "import gi; gi.require_version('Gst', '1.0'); from gi.repository import Gst; Gst.init(None)"
    try:
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.NONE)
        for name in FOR_PAGES:
            launcher.unsetenv(name)
        launcher.spawnv(["nice", "-n", "15", sys.executable, "-I", "-c", code]).wait_async(None, made)
    except GLib.Error:
        return end()
    return None


def use_media_list():
    """Pages take the list that is there: its name has the processor in it, in GStreamer's own words. One that is not quite
    right any more is still better than none."""
    found = media_right() or max(media_lists(), key=lambda path: os.stat(path).st_mtime, default=None)
    if found:
        os.environ["GST_REGISTRY_1_0"] = found


def _plugin_folders(top):
    for entry in os.scandir(top):
        folder = os.path.join(entry.path, "gstreamer-1.0")
        if entry.is_dir() and os.path.isdir(folder):
            yield folder


SWEEP_AFTER = 5                 # seconds


@functools.lru_cache
def _script(name):
    """Read once: an update replaces the file while this program, which knows the old one, still runs."""
    with open(os.path.join(SHARE, name), encoding="utf-8") as f:
        return f.read()


def site_of(url_or_host):
    """The registrable name (example.co.id), by libsoup's public suffix list;
    for an address in the house the host itself."""
    host = address.host_of(url_or_host) if "/" in (url_or_host or "") else (url_or_host or "")
    if not host or ":" in host:
        return host
    try:
        return Soup.tld_get_base_domain(host)
    except GLib.Error:
        return host


def strict_above(folder, host, now=None):
    """Whether a name above HOST wants a good connection for everything under it. WebKit names the sites that want one,
    not whether they meant that; it stands in libsoup's own list, which is only read here."""
    path = os.path.join(folder or "", "hsts-storage.sqlite")
    parts = host.rstrip(".").split(".")
    above = [".".join(parts[n:]) for n in range(1, len(parts) - 1)]
    if not above or not os.path.isfile(path):
        return False
    try:
        with contextlib.closing(sqlite3.connect("file:%s?mode=ro" % urllib.parse.quote(path), uri=True, timeout=0.2)) as db:
            return db.execute("SELECT 1 FROM soup_hsts_policies WHERE include_subdomains AND expiry > ? AND host IN (%s)"
                              % ",".join("?" * len(above)), (now or time.time(), *above)).fetchone() is not None
    except sqlite3.Error:
        return False


# WebKitWebViewSessionState.cpp, version 3: what the bytes of a tab's history are made of
_FRAME = "(ssssasmayxx(ii)dm(sa(uaysxmxmds))av)"
_HISTORY = "(qa(s%smtu)mu)" % _FRAME


def without_typed(data):
    """A tab's history as WebKit writes it (bytes), without what somebody has typed or sent on its pages. WebKit keeps the
    text of all fields in it, a password too as soon as "show the password" has made it readable, and all that a form has
    sent, every password included. None: a form of these bytes that is not known here, and nothing of it is kept."""
    kind = GLib.VariantType.new(_HISTORY)
    whole = GLib.Variant.new_from_bytes(kind, GLib.Bytes.new(data), False)
    if not whole.is_normal_form() or whole.get_child_value(0).get_uint16() != 3:
        return None

    def frame(found):
        parts = [found.get_child_value(n) for n in range(found.n_children())]
        parts[4], parts[10] = GLib.Variant("as", []), GLib.Variant("m(sa(uaysxmxmds))", None)
        inside = [frame(parts[11].get_child_value(n).get_variant()) for n in range(parts[11].n_children())]
        parts[11] = GLib.Variant.new_array(GLib.VariantType.new("v"), [GLib.Variant.new_variant(f) for f in inside])
        return GLib.Variant.new_tuple(*parts)
    items = []
    for n in range(whole.get_child_value(1).n_children()):
        item = whole.get_child_value(1).get_child_value(n)
        items.append(GLib.Variant.new_tuple(item.get_child_value(0), frame(item.get_child_value(1)), item.get_child_value(2), item.get_child_value(3)))
    items = GLib.Variant.new_array(GLib.VariantType.new(_HISTORY[3:-3]), items)
    return GLib.Variant.new_tuple(whole.get_child_value(0), items, whole.get_child_value(2)).get_data_as_bytes().get_data()


# Why a page did not come, in the few kinds that make a difference to a person.
NO_NAME, NO_NAMES, SLOW, REFUSED = "no such name", "no names", "slow", "refused"


def why_not(error):
    """WebKit hands libsoup's and GLib's own errors on, under their names."""
    if "resolver" in (error.domain or ""):
        return NO_NAME if error.code == int(Gio.ResolverError.NOT_FOUND) else NO_NAMES
    if "g-io-error" in (error.domain or "") and error.code == int(Gio.IOErrorEnum.TIMED_OUT):
        return SLOW
    return REFUSED


class Own:
    """A web app's own sign-in: what its site keeps on the phone and what somebody has answered it, apart from the browser's
    and from every other app's (docs/WEBAPPS.md). Everything else is the same: sandbox, Shields, fraud, passwords."""

    def __init__(self, engine, ident, folder, cache):
        from . import store
        for path in (folder, cache):
            os.makedirs(path, mode=0o700, exist_ok=True)
            os.chmod(path, 0o700)
        self.ident, self.store = ident, store.Store(folder)
        self.data = WebKit2.WebsiteDataManager(base_data_directory=os.path.join(folder, "sites"), base_cache_directory=cache)
        self.context = engine._context(self.data, self)
        # Tracking prevention throws away what a site has stored that nobody has touched for weeks of use: a chat that is only
        # looked at in the background would be signed out. Here is one site only, others' cookies are refused all the same.
        self.data.set_itp_enabled(False)
        self.data.get_cookie_manager().set_persistent_storage(os.path.join(folder, "sites", "cookies.db"), WebKit2.CookiePersistentStorage.SQLITE)

    def close(self):
        self.store.close()


class Engine:
    """One browser process: its contexts, rules, memory. OWNER gets
    `download(download, private)` and `memory_changed()`."""

    def __init__(self, store, data_dir, cache_dir, filters=None):
        self.store, self.filters = store, filters
        self.to_sweep, self.sweeping = False, 0             # an address with a password in it may be stored, see sweep()
        self.tabs = []
        self.on_download = None
        self.hidden = False
        self.named = False                      # the first process for pages has begun, see shut.named_for_pages
        self.passed = set()                     # hosts whose wrong certificate somebody has let pass
        self.private_sites = {}                 # what private tabs have set, gone with the last of them
        self.total = memory.total_mb()
        self._timer = 0
        # No limit per page (memory-pressure-settings): measured, it saves a tenth and makes pages in the
        # background tidy up four times as hard. Pausing and letting go do more for less.
        for folder in (data_dir, cache_dir):
            os.makedirs(folder, mode=0o700, exist_ok=True)
            os.chmod(folder, 0o700)
        self.sound = shut.Sound()
        self.sound.start()                      # (before the first page: what is not there then no page gets)
        self.data = WebKit2.WebsiteDataManager(base_data_directory=data_dir, base_cache_directory=cache_dir)
        # WebKit reads the cache model when it makes a context, and one can only be set on a context: so the first
        # is thrown away. Without this it keeps the processes of up to 30 pages one has left, measured: ten sites
        # opened and two kept, 10 processes with 667 MB in place of 2 with 209.
        WebKit2.WebContext(website_data_manager=WebKit2.WebsiteDataManager.new_ephemeral()).set_cache_model(MODEL)
        self.context = self._context(self.data)
        cookies = self.data.get_cookie_manager()
        cookies.set_persistent_storage(os.path.join(data_dir, "cookies.db"), WebKit2.CookiePersistentStorage.SQLITE)
        self.icons = os.path.join(cache_dir, "icons")
        self.context.set_favicon_database_directory(self.icons)
        self._private = None
        self.room = 360, 700                    # what a page has on the screen, for those that no window shows
        self.owns = {}                          # a web app's ID: its Own
        self.watcher = memory.Watcher(self.short_of_memory)

    def _context(self, data, own=None):
        # A tab gets another process when it goes to another site. In this API of WebKitGTK that is off unless
        # it is asked for, and without it one process would see page after page of every site.
        context = WebKit2.WebContext(website_data_manager=data, process_swap_on_cross_site_navigation_enabled=True)
        context.set_sandbox_enabled(True)                       # before the first page, or it has no effect
        # What a page may see beside the system: the list of codecs, to read. It names files which Music and Camera load
        # as programs, so no page may write there; and nothing else of ~/.cache (__init__.py says how).
        os.makedirs(media_folder(), exist_ok=True)
        use_media_list()
        context.add_path_to_sandbox(media_folder(), True)
        if os.path.isdir(MADE):
            context.add_path_to_sandbox(MADE, True)
        # Pages kept whole for "back" cost a page each: on a phone they are loaded again from the cache.
        context.set_cache_model(MODEL)
        context.set_web_extensions_directory(os.path.join(LIB, "extension"))
        context.set_web_extensions_initialization_user_data(GLib.Variant("(asasas)", (
            sorted(address.TRACKING), list(address.TRACKING_START), shut.decoders())))
        languages = [n.split(".")[0].replace("_", "-") for n in GLib.get_language_names() if n != "C" and "." not in n]
        context.set_preferred_languages(languages[:1] or ["en"])            # one: a list tells people apart
        context.set_spell_checking_enabled(False)
        data.set_itp_enabled(True)
        data.set_tls_errors_policy(WebKit2.TLSErrorsPolicy.FAIL)
        data.set_persistent_credential_storage_enabled(False)
        data.get_cookie_manager().set_accept_policy(WebKit2.CookieAcceptPolicy.NO_THIRD_PARTY)
        if not data.is_ephemeral():
            context.connect("initialize-notification-permissions", self._may_tell, own.store if own else self.store, own.ident if own else None)
            # (not OWN itself: it holds the context, and what a signal holds nobody can let go of)
        context.connect("download-started", lambda _c, d: self.on_download and self.on_download(d, data.is_ephemeral()))
        return context

    def _may_tell(self, context, store, ident):
        """A process for pages begins: which sites may send notifications. Without this a chat that was allowed to finds its
        permission gone after each start (`Notification.permission`), and may ask again only after a tap. WebKit keeps one
        process ready before anybody knows for which site, so each hears of all sites somebody has allowed (a page that has
        taken over its process could read these names); of a no only for what is open: who asks anew hears it then."""
        try:
            known = store.sites_with("notifications") if store else {}
        except sqlite3.ProgrammingError:        # (a spare process of an app that has just been closed)
            known = {}
        here = {address.place_of(url) for t in self.tabs if not t.private and (t.own.ident if t.own else None) == ident for url in (t.url, t.typed, t.there) if url}
        context.initialize_notification_permissions(*([WebKit2.SecurityOrigin.new_for_uri("https://%s/" % place) for place in sorted(known)
                                                       if known[place] is answer and (answer or place in here)] for answer in (True, False)))

    def own(self, ident, folder, cache):
        """The web app IDENT's own sign-in, made when it is wanted first."""
        if ident not in self.owns:
            self.owns[ident] = Own(self, ident, folder, cache)
        return self.owns[ident]

    def end_own(self, ident):
        """No page of it is left. (WebKit lets go of its files with it.)"""
        own = self.owns.pop(ident, None)
        if own is not None:
            own.close()

    def in_use(self, sites):
        """A look at a web app counts as use of its site. Tracking prevention deletes what a site has stored that nobody has touched
        for weeks of use, and it counts taps only: a chat that shares the browser's sign-in and is only looked at in the
        background would be signed out. WebKitGTK has no word for that, so the date is written where WebKit keeps it
        (ResourceLoadStatisticsStore.cpp reads it there each time): for these SITES, only where it has a row of them already.
        Before the first page, and at each look."""
        path = os.path.join(self.data.get_itp_directory() or "", "observations.db")
        if not sites or not os.path.isfile(path):
            return False
        try:
            with contextlib.closing(sqlite3.connect("file:%s?mode=rw" % urllib.parse.quote(path), uri=True, timeout=0.2, isolation_level=None)) as db:
                db.execute("UPDATE ObservedDomains SET hadUserInteraction=1, mostRecentUserInteractionTime=? WHERE registrableDomain IN (%s)"
                           % ",".join("?" * len(sites)), (time.time(), *sites))
            return True
        except sqlite3.Error:
            return False                        # (busy just now, or another WebKit's table: at the next look)

    def private_context(self):
        """For private tabs: nothing of it is ever written, and it is gone with the last of them."""
        if self._private is None:
            self._private = self._context(WebKit2.WebsiteDataManager.new_ephemeral())
        return self._private

    def private_done(self):
        if self._private is not None and not any(t.private for t in self.tabs):
            self._private = None
            self.private_sites.clear()
            if self.filters is not None:
                self.filters.private_done()

    def settings(self):
        s = WebKit2.Settings()
        s.set_user_agent(MOBILE)
        s.set_enable_developer_extras(False)
        s.set_javascript_can_open_windows_automatically(True)       # so that we hear of it: `_create` refuses without a tap
        s.set_javascript_can_access_clipboard(False)
        s.set_enable_write_console_messages_to_stdout(False)
        s.set_enable_back_forward_navigation_gestures(False)        # the edges are the compositor's
        s.set_enable_smooth_scrolling(True)
        s.set_enable_media_stream(True)
        s.set_enable_webrtc(True)
        s.set_enable_encrypted_media(False)
        s.set_enable_page_cache(False)
        s.set_allow_top_navigation_to_data_urls(False)
        s.set_allow_modal_dialogs(False)
        if os.environ.get("KITE_BROWSER_SOFTWARE"):
            s.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
        s.set_default_font_family("Inter")
        s.set_sans_serif_font_family("Inter")
        s.set_minimum_font_size(9)
        size = self.store.get("text size", 100) if self.store else 100
        s.set_default_font_size(round(16 * size / 100))
        features = s.get_all_features()
        for names, on in ((QUIET, False), (LOUD, True)):
            for name in names:
                feature = features.find(name)
                if feature is not None:
                    s.set_feature_enabled(feature, on)
        return s

    def may_film(self, door, answer):
        """A page's process asks the portal for a camera (shut.listen)."""
        running = memory.processes()
        tab = next((t for t in self.tabs if t.visible and running.get(t.process) and shut.speaks_for(door, running[t.process])), None)

        def answered(yes):
            self.store.set("camera answered", True)
            if yes:                             # (PipeWire's own guard goes by the same note, for as long as the camera runs)
                return shut.portal_keeps("yes", lambda _good: answer(True))
            answer(False)
            GLib.timeout_add(1000, lambda: self.camera_asks() and False)       # (it writes a first no down)
            return None
        if tab is None:
            return answered(False)
        return tab.may_film(answered)

    def camera_asks(self):
        """No page films, or none any more: the portal has to ask again. (The very first start, too.)"""
        if self.store.get("camera answered", True) and not any(t.films for t in self.tabs):
            shut.portal_keeps("ask", lambda good: good and self.store.set("camera answered", False))

    # --- memory ---------------------------------------------------------------------
    def facts(self):
        """What the plan needs; reading the sizes costs a few ms per process, so this runs on events only."""
        found = memory.processes()
        out, sizes = [], {}
        for tab in self.tabs:
            tab.pid = found.get(tab.process) if tab.view is not None else None
            if tab.pid and tab.pid not in sizes:
                sizes[tab.pid] = memory.used_mb(tab.pid)
        for tab in self.tabs:
            if tab.view is None:
                continue
            tab.mb = sizes[tab.pid] // len(tab.together()) if tab.pid else 0
            # (a page that is only kept so that the next check need not load it goes before all that somebody has opened)
            out.append(memory.Facts(key=id(tab), seen=tab.seen if tab.visible or not tab.app else 0, mb=tab.mb, visible=tab.in_sight, paused=tab.paused,
                                    sound=tab.has_sound(), capture=tab.captures(), unsent=tab.unsent, busy=tab.loading,
                                    awaits=tab.awaits()))
        return out

    def think(self, level=memory.CALM):
        now = time.monotonic()
        facts = self.facts()
        limit = memory.limit_mb(self.total, memory.available_mb(), sum(f.mb for f in facts))
        pause, go = memory.plan(facts, limit, level, now, self.hidden)
        for tab in list(self.tabs):
            if id(tab) in go:
                tab.let_go()
        for tab in self.tabs:
            # Tabs of one site share a process: it stands still when none of them is wanted.
            if id(tab) in pause and all(id(t) in pause or t.paused for t in tab.together()):
                tab.pause()
        # One more look when the tab just left has been out of sight long enough; then nothing runs.
        runs_on = {f.key for f in facts if f.runs_on}
        waiting = [t for t in self.tabs if t.view is not None and not t.paused and t.pid
                   and not any(id(n) in runs_on for n in t.together())]
        if waiting and not self._timer:
            self._timer = GLib.timeout_add_seconds(memory.PAUSE_AFTER + 1, self._look)

    def _look(self):
        self._timer = 0
        self.think()
        return False

    def short_of_memory(self, level):
        self.think(level)

    def set_hidden(self, hidden):
        """The browser went off screen (Home, another app, screen off) or came back."""
        if hidden == self.hidden:
            return
        if hidden:
            for tab in self.tabs:
                if tab.in_sight:
                    tab.seen = time.monotonic()
        self.hidden = hidden
        if hidden:
            self.think()
        else:
            for tab in self.tabs:
                if tab.in_sight:
                    tab.wake()

    def set_front(self, front):
        """Which of our windows is in front: the tabs in the others (a web app's, the browser's behind it) are out
        of sight, though they are the ones their windows show."""
        moved = [t for t in self.tabs if t.visible and t.aside != (t is not front)]
        for tab in moved:
            tab.aside, tab.seen = tab is not front, time.monotonic()
        front.wake()
        if moved:
            self.think()

    def close(self):
        if self._timer:
            GLib.source_remove(self._timer)
        self.watcher.close()
        for tab in list(self.tabs):
            tab.close()
        self.sound.close()
        for ident in list(self.owns):
            self.end_own(ident)

    def is_strict(self, host, private, answer, own=None):
        """ANSWER(True) when HOST has told this phone, on an earlier visit, to accept nothing but a good connection
        (HSTS), or a name above it has said so for all under it. Then a wrong certificate is somebody in between, and
        there is no "all the same"."""
        data = own.data if own else (self.private_context() if private else self.context).get_website_data_manager()
        if not private and strict_above(data.get_hsts_cache_directory(), host):
            return answer(True)

        def fetched(data, result):
            try:
                answer(any((d.get_name() or "").rstrip(".") == host for d in data.fetch_finish(result)))
            except GLib.Error:
                answer(False)
        data.fetch(WebKit2.WebsiteDataTypes.HSTS_CACHE, None, fetched)

    # --- forgetting ------------------------------------------------------------------
    def forget_icons(self):
        """The icons' database has the address of every page beside its icon: a second history. They come back
        with the next visits."""
        database = self.context.get_favicon_database()
        if database is not None:
            database.clear()
            GLib.timeout_add_seconds(2, self._scrub_icons)

    def _scrub_icons(self):
        """SQLite only marks what is deleted, and the addresses would go on standing in the file."""
        path = os.path.join(self.icons, "WebpageIcons.db")
        try:
            with contextlib.closing(sqlite3.connect("file:%s?mode=rw" % urllib.parse.quote(path), uri=True, timeout=0.5, isolation_level=None)) as db:
                db.execute("VACUUM")
                db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        except sqlite3.Error:
            pass                                # (in use just now, or none there: the next time)
        return False

    def sweep_later(self):
        """WebKit writes a stored page a second or two after it has come."""
        self.to_sweep = True
        if not self.sweeping:
            self.sweeping = GLib.timeout_add_seconds(SWEEP_AFTER, self.sweep)

    def sweep(self):
        """An address with a password in it was asked for: the stored pages go, and the list of icons. (All of them: asked
        for those of one site, or of the last hour, WebKit says it has done so and leaves them where they are.)"""
        if self.sweeping:
            GLib.source_remove(self.sweeping)
            self.sweeping = 0
        if self.to_sweep:
            self.to_sweep = False
            for data in (self.data, *(own.data for own in self.owns.values())):
                data.clear(WebKit2.WebsiteDataTypes.DISK_CACHE, 0, None, None)
            self.forget_icons()
        return False

    def forget_site(self, site, done=None):
        """Everything SITE has stored on the phone, sub-domains included."""
        done = self._all_awake(done)
        kinds = WebKit2.WebsiteDataTypes.ALL

        def fetched(data, result):
            try:
                mine = [d for d in data.fetch_finish(result) if site_of(d.get_name()) == site or d.get_name() == site]
            except GLib.Error:
                mine = []
            if not mine:
                return done()
            data.remove(kinds, mine, None, lambda d, r: done())

        def cookies(jar, result):
            """By name and one by one: the list by site above has been seen to leave some."""
            try:
                for cookie in jar.get_all_cookies_finish(result):
                    if site_of((cookie.get_domain() or "").lstrip(".")) == site:
                        jar.delete_cookie(cookie, None, None)
            except GLib.Error:
                pass
            self.data.fetch(kinds, None, fetched)
        self.forget_icons()
        self.data.clear(WebKit2.WebsiteDataTypes.DISK_CACHE, 0, None, None)     # (stored pages: all or none, see sweep)
        self.data.get_cookie_manager().get_all_cookies(None, cookies)
        self.store.forget_site(site)

    def forget_all(self, since_seconds=0, done=None):
        """What sites have stored, all of it or since so many seconds. WebKitGTK cannot tell how old a cookie is: asked for
        the last hour's it keeps every one, and says nothing. So for a time, the cookies of all sites that were used in
        it go, older ones of theirs too. (Ask before the history is cleared: it says which sites those are.)"""
        done = self._all_awake(done)
        if not since_seconds:
            return self.data.clear(WebKit2.WebsiteDataTypes.ALL, 0, None, lambda *_: done())
        used = {site_of(url) for url in self.store.addresses_since(time.time() - since_seconds)}
        used |= {site_of(tab.there) for tab in self.tabs if tab.there and not tab.private}

        def cookies(jar, result):
            try:
                for cookie in jar.get_all_cookies_finish(result):
                    if site_of((cookie.get_domain() or "").lstrip(".")) in used:
                        jar.delete_cookie(cookie, None, None)
            except GLib.Error:
                pass
            kinds = WebKit2.WebsiteDataTypes
            # (with a time WebKit leaves the stored pages alone, addresses and all, and says nothing: they all go)
            self.data.clear(kinds.DISK_CACHE, 0, None, None)
            self.data.clear(kinds(int(kinds.ALL) & ~int(kinds.COOKIES)), int(since_seconds * 1000000), None, lambda *_: done())
        self.data.get_cookie_manager().get_all_cookies(None, cookies)

    def _all_awake(self, done):
        """WebKit asks every page's process when it lists or deletes what sites have stored, and waits for
        all answers: one that stands still would hold it up for ever. They rest again afterwards."""
        for tab in self.tabs:
            tab.wake()

        def then():
            self.think()
            if done:
                done()
        return then


class Tab:
    """One tab: its page when loaded, and what is kept of it when not."""

    def __init__(self, engine, url="", private=False, title="", state=None, left=None, seen=0.0, on=None, app=None, own=None):
        """APP: the ID of the web app whose page this is; OWN: its own sign-in, None for the browser's."""
        self.engine, self.private = engine, private
        self.app, self.own, self.working = app, own, False      # working: it runs though nobody looks (behind.py)
        self.held = []                                      # what an app's page has asked while nobody looked
        self.page = None                                    # behind.Page: what this app's site has to say
        self.way = "k" + os.urandom(12).hex() if app else ""    # the name app.js and page.js know each other by
        self.on = on or (lambda name, *args: None)
        self.url, self.title = url, title
        self.view = self.content = self.ime = None
        self.state, self.left = state, left                 # history; scroll position and form text
        self.picture = None                                 # its card's picture (JPEG)
        self.key = random.getrandbits(48)                   # its row in the store
        self.refused = 0                                    # new windows it wanted without a tap
        self.told = 0                                       # titles and addresses this page has had written down
        self.seen = seen or time.monotonic()
        self.visible = self.loading = self.paused = False   # visible: the one its window shows
        self.aside = False                                  # but another of our windows is in front of that
        self.typing_in = set()                              # frames with text that is not sent
        self.tap_counted = 0                                # the tap that was last counted for them
        self.saved = 0                                      # files this page has sent without being asked
        self.progress, self.pid, self.mb = 0.0, None, 0
        self.process = None                                 # the name of its process, from the part inside it
        self.trouble = None                                 # ("offline"|"failed"|"certificate"|"insecure"|"stopped", facts)
        self.blocked, self.blocked_count = [], 0
        self.family = [self]                                # the tabs that share its content manager: a page and the windows it has opened
        self.desktop = False
        self.shields = True
        self.secure = None                                  # True, False, None (nothing loaded)
        self.dialogs = 0
        # Three addresses, and which one the bar shows (`url`) decides whether it can be lied to:
        self.typed = url                                    # where a person has sent this tab
        self.there = ""                                     # whose page is in the view: set when it arrives
        self.asked = True                                   # the next load is a person's wish
        self.opener = None                                  # the tab that opened it: Back goes there, and it may close itself
        self.signin = signin.SignIn(self)
        self.lately = []                                    # the last addresses it was on its way to
        self.listens, self.films = None, False              # its process while somebody has let this page have the microphone; may it film?
        self.here_since = 0
        self.telltale = set()                               # addresses with a password in them: its history is not written down
        engine.tabs.append(self)

    @property
    def store(self):
        """Where what is known of its site stands: answers, Shields, zoom."""
        return self.own.store if self.own else self.engine.store

    @property
    def context(self):
        return self.engine.private_context() if self.private else self.own.context if self.own else self.engine.context

    @property
    def in_history(self):
        """Does what comes in it belong into the history? Not what a web app does while nobody looks: a check each hour is no visit."""
        return not self.private and not self.own and bool(self.engine.store) and not (self.app and not self.in_sight)

    # --- loading and letting go -----------------------------------------------------------
    def show(self):
        """It comes on screen. Returns its web view."""
        self.visible, self.aside, self.seen = True, False, time.monotonic()
        if self.app and self.view is not None:
            self.view.set_is_muted(False)
        self.wake()
        if self.view is None:
            self._make()
            self._fill()
        elif len(self.family) > 1:              # (the window it opened may have set the rules for another site)
            self._apply_filters(self.url)
        return self.view

    @property
    def in_sight(self):
        return self.visible and not self.aside and not self.engine.hidden

    def work(self):
        """An app's page runs though nobody looks at it: loaded without a window, or taken out of the one that is behind
        others, so that it knows that nobody looks. (With one it would believe itself seen, and say nothing.)"""
        self.working, self.app_gone = True, False
        self.wake()
        if self.view is None:
            self.trouble, self.asked = None, True
            self._make()
            self.view.set_is_muted(True)
            room = Gdk.Rectangle()                              # (without one a page is 0 wide, and some lay themselves out for that)
            room.width, room.height = self.engine.room
            self.view.show()                                    # (GTK gives no room to what is not; without a window it is unseen all the same)
            self.view.size_allocate(room)
            self._fill()
        else:
            self.on("aside")
            if self.trouble:
                self.reload()

    def rest(self):
        """Nobody looks and nothing waits any more: it stands still again."""
        self.working = False
        if self.view is not None and not self.in_sight and not self.has_sound() and not self.captures():
            self.pid = memory.processes().get(self.process)
            if all(t is self or t.paused for t in self.together()):
                self.pause()
        self.engine.think()

    def look_again(self, seconds):
        """After it has stood still: its connections may be dead. For SECONDS it tells of each piece that comes (app.js)."""
        self.wake()
        if self.view is not None:
            self.view.evaluate_javascript("document.dispatchEvent(new CustomEvent(%s,{detail:'%d'}));''" % (json.dumps(self.way + "-look"), seconds),
                                          -1, WORLD, None, None, None)

    def _tell(self, what, *args):
        if self.page is not None:
            getattr(self.page, what)(*args)

    def _notified(self, note):
        if self.page is not None:
            self.page.notification(note)
        else:
            self.on("notification", note)
        return True

    def hide(self):
        if self.visible:
            self.visible, self.seen = False, time.monotonic()
            self.engine.think()

    def together(self):
        """The tabs that live in the same process, this one too."""
        return [t for t in self.engine.tabs if t is self or (self.pid and t.pid == self.pid and t.view is not None)]

    def wake(self):
        if self.paused:
            for tab in self.together():
                tab.paused = False
            self.paused = False
            if self.pid:
                memory.go_on(self.pid)

    def pause(self):
        if self.pid and not self.paused and memory.pause(self.pid):
            for tab in self.together():
                tab.paused = True

    def _neighbour(self):
        """A loaded tab of the same site to share a process with. Measured: five tabs of one site take 465 MB in
        place of 616. When one of them goes to another site it leaves that process (tests/browser/engine_test.py
        looks at it): the process stays the wall between sites."""
        if not self.url.startswith("https:") or not self.site:
            return None
        for tab in self.engine.tabs:
            if tab is not self and tab.view is not None and tab.private == self.private and tab.app == self.app and not tab.trouble and not tab.loading \
                    and tab.there.startswith("https:") and site_of(tab.there) == self.site and tab.process and len(tab.together()) < 5:
                tab.wake()
                return tab.view
        return None

    def _make(self, related=None, opener=None):
        """OPENER: the tab whose page has opened this one by a script. WebKit then goes on with that page's content
        manager, whatever it is given: rules, scripts and what they say are the same for both, and the one that a person
        sees is the one that speaks."""
        engine = self.engine
        if opener is not None and opener.content is not None:
            self.family, self.content = opener.family, opener.content
            self.family.append(self)
        else:
            self.family = family = [self]
            self.content = self._content(lambda: next((t for t in family if t.visible and not t.aside), family[0] if family else None))
        self._apply_filters(self.url)
        how = {"user_content_manager": self.content, "settings": engine.settings()}
        # RELATED: the page that opened this one, as the web expects.
        related = related or self._neighbour()
        if self.app and self.content.kite_way is None:
            # Beside the app's own scripts, in the page itself and in none of its frames (app.js); what it says goes by our world.
            self.content.kite_way = self.way
            for text, world in ((_script("app.js").replace('"WAY"', json.dumps(self.way)), None),
                                ("document.addEventListener(%s,(e)=>webkit.messageHandlers.kite.postMessage(JSON.stringify(['app',String(e.detail).slice(0,5000),location.href.slice(0,2000)])))"
                                 % json.dumps(self.way), WORLD)):
                where = WebKit2.UserContentInjectedFrames.TOP_FRAME, WebKit2.UserScriptInjectionTime.START
                self.content.add_script(WebKit2.UserScript.new(text, *where, None, None) if world is None else
                                        WebKit2.UserScript.new_for_world(text, *where, world, None, None))
        if related is not None:
            # Known to be in that process from the start: else it could be stopped under this tab before it has said so.
            for tab in engine.tabs:
                if tab.view is related:
                    self.process, self.pid = tab.process, tab.pid
            how["related_view"] = related
        else:
            how["web_context"] = self.context
        if engine.named:
            self.view = v = WebKit2.WebView(**how)
        else:
            with shut.named_for_pages():
                self.view = v = WebKit2.WebView(**how)
        self.ime = ime.InputMethod(v, self.private)
        self.ime.on_open = lambda: self.on("typing")
        for signal, handler in (
                ("load-changed", self._load_changed), ("load-failed", self._load_failed),
                ("load-failed-with-tls-errors", self._tls_failed), ("decide-policy", self._decide),
                ("create", self._create), ("web-process-terminated", self._gone), ("permission-request", self._permission),
                ("query-permission-state", self._permission_state), ("user-message-received", self._told),
                ("script-dialog", self._dialog), ("run-file-chooser", lambda _v, r: self.on("files", r)),
                ("authenticate", self._sign_in_box), ("show-option-menu", self._option_menu),
                ("run-color-chooser", lambda _v, r: self.on("colour", r)), ("context-menu", self._context_menu),
                ("enter-fullscreen", lambda _v: self.on("fullscreen", True) and False),
                ("leave-fullscreen", lambda _v: self.on("fullscreen", False) and False),
                ("insecure-content-detected", self._mixed), ("show-notification", lambda _v, n: self._notified(n)), ("print", lambda *_: self.on("print") or True),
                ("close", lambda _v: (self.signin.closing(), self.on("close")))):
            v.connect(signal, handler)
        if self.page is not None:
            v.connect("resource-load-started", lambda _v, thing, request: self._tell("request", thing, request.get_uri() or ""))
        v.connect("notify::title", self._titled)
        v.connect("notify::uri", self._moved)
        v.connect("notify::estimated-load-progress", self._progressed)
        v.connect("notify::favicon", lambda *_: self.on("changed"))
        v.connect("notify::theme-color", lambda *_: self.on("changed"))
        v.connect("notify::is-playing-audio", self._sound)
        v.connect("notify::camera-capture-state", lambda *_: self.on("changed"))
        v.connect("notify::microphone-capture-state", lambda *_: self.on("changed"))
        v.connect("notify::is-web-process-responsive", self._responsive)
        v.set_zoom_level(self._zoom())
        return v

    @staticmethod
    def _content(speaker):
        """What runs beside the pages, and who hears of it: SPEAKER() is the tab, or None."""
        content = WebKit2.UserContentManager()
        for name in ("page.js", "signin.js"):
            content.add_script(WebKit2.UserScript.new_for_world(
                _script(name), WebKit2.UserContentInjectedFrames.ALL_FRAMES, WebKit2.UserScriptInjectionTime.START, WORLD, None, None))

        def said(_content, result):
            tab = speaker()
            if tab is not None:
                tab._said(result)

        def asked(_content, value, reply):
            tab = speaker()
            return tab.signin.heard(value, reply) if tab is not None else signin.nobody(value, reply)
        content.kite_way = None
        content.kite_filters, content.kite_links, content.kite_player = None, None, None
        content.connect("script-message-received::kite", said)
        content.register_script_message_handler_in_world("kite", WORLD)
        content.connect("script-message-with-reply-received::" + signin.HANDLER, asked)
        content.register_script_message_handler_with_reply(signin.HANDLER, WORLD)
        return content

    def _fill(self):
        if self.engine.named:
            return self._load()
        with shut.named_for_pages():            # (the first process begins with the first address)
            self._load()
        self.engine.named = True
        return None

    def _load(self):
        if self.state:
            state, self.state = self.state, None
            self.view.restore_session_state(state if not isinstance(state, bytes)
                                            else WebKit2.WebViewSessionState.new(GLib.Bytes.new(state)))
            item = self.view.get_back_forward_list().get_current_item()
            if item is not None:
                self.view.go_to_back_forward_list_item(item)
                return
        if self.url:
            self.view.load_uri(self.url)

    def let_go(self):
        """Its process ends; address, history, scroll position and form text stay. The page is asked
        for them first (it answers in a few ms, or not at all when it hangs)."""
        if self.view is None or self.in_sight:
            return
        self.wake()
        view, over = self.view, []

        def answered(_view, result):
            if over:
                return
            over.append(True)
            try:
                self.left = json.loads(view.evaluate_javascript_finish(result).to_string())
            except (GLib.Error, ValueError, TypeError):
                pass
            self._drop(view)
        view.evaluate_javascript("kite.state()", -1, WORLD, None, None, answered)
        GLib.timeout_add(1500, lambda: (not over and (over.append(True) or self._drop(view))) and False)

    def _drop(self, view):
        if self.view is not view or self.in_sight:
            return                              # opened again meanwhile
        self.state = view.get_session_state()
        self._end()
        self.on("changed")

    def _end(self):
        self.signin.end()
        self._shut()
        view, self.view, self.content, self.ime = self.view, None, None, None
        if self in self.family:
            self.family.remove(self)
        self.wake()
        self.pid, self.mb, self.loading, self.process, self.there = None, 0, False, None, ""
        self.progress = 0.0
        self.typing_in.clear()
        if view is not None:
            parent = view.get_parent()
            if parent is not None:
                parent.remove(view)
            view.destroy()

    def close(self):
        if self in self.engine.tabs:
            self.engine.tabs.remove(self)
        self._end()
        self.engine.private_done()

    def session_state(self):
        """Its history for the next start, as bytes (never asked for a private tab), and without what was typed."""
        if self.telltale:
            return None
        state = self.view.get_session_state() if self.view is not None else self.state
        return state if state is None or isinstance(state, bytes) else without_typed(state.serialize().get_data())

    @property
    def kept_url(self):
        """Its address as it is written down: a form that sends a password in the address is not helped to keep it."""
        return address.up.urlunsplit(address.split(self.url)._replace(query="", fragment="")) if self.url in self.telltale else self.url

    # --- facts ----------------------------------------------------------------------------
    @property
    def unsent(self):
        return bool(self.typing_in)

    def has_sound(self):
        return self.view is not None and self.view.is_playing_audio() and not self.view.get_is_muted()

    def captures(self):
        active = WebKit2.MediaCaptureState.ACTIVE
        return self.view is not None and active in (self.view.get_camera_capture_state(), self.view.get_microphone_capture_state(),
                                                    self.view.get_display_capture_state())

    def awaits(self):
        """The page a window shows (a chat as a web app) may go on out of sight when the person lets its site tell them
        things: we do not stop it. KiteOS stops the whole browser after 10 s all the same, unless Settings > Apps
        says otherwise, and then this is what it was said for."""
        if self.app:
            return self.working
        return self.visible and self.view is not None and self.there.startswith("https:") and self.answer_for("notifications") is True

    @property
    def site(self):
        return site_of(self.url)

    def shown(self):
        return address.shown(self.url, self.site or None)

    # --- going places -----------------------------------------------------------------------
    def go(self, url, guessed=False):
        """Where a person wants to go (typed, tapped in our own screens). GUESSED: only a name was typed and
        https is our guess; when nobody answers there, the page may be had without."""
        self.guessed = address.host_of(url) if guessed else None
        self.typed = self.url = address.cleaned(url)        # shown at once: a person has asked for it, no page
        self.asked = True
        self.trouble = None
        self.dialogs = 0
        if self.view is None:
            self.state = self.left = None
            if self.visible:
                self._make()
                self._fill()
        else:
            self.view.load_uri(self.url)
        self.on("changed")

    def reload(self):
        self.trouble = None
        self.asked = True
        if self.view is None:
            return self.work() if self.working and not self.in_sight else self.show()
        if self.view.get_uri() and self.view.get_uri() == self.url:
            self.view.reload()
        else:
            self.view.load_uri(self.url)
        self.on("changed")

    def stop(self):
        if self.view is not None:
            self.view.stop_loading()
            self.loading = False
            self.url = self.typed = self.there or self.url
            self.on("changed")

    def save(self, url):
        """A person wants this file: it does not count among those a page sends by itself."""
        if self.view is not None:
            self.saved = 0
            self.view.download_uri(url)

    def back(self):
        if self.trouble and self.view is not None and self.there:
            self.trouble, self.url = None, self.there       # the page before is still there
            self.on("changed")
            return True
        if self.view is not None and self.view.can_go_back():
            self.trouble = None
            self.view.go_back()
            return True
        return False

    def forward(self):
        if self.view is not None and self.view.can_go_forward():
            self.view.go_forward()

    def _zoom(self):
        level = self.kept("zoom", 1.0) or 1.0
        if self.desktop and self.view is not None:
            width = self.view.get_allocated_width()
            level *= (width if width > 100 else 360) / DESKTOP_WIDTH
        return level

    def set_zoom(self, level):
        self.keep("zoom", None if abs(level - 1) < 0.01 else level)
        if self.view is not None:
            self.view.set_zoom_level(self._zoom())

    def set_desktop(self, on):
        self.desktop = on
        if self.view is not None:
            self.view.set_zoom_level(self._zoom())
        self.reload()

    # --- blocking ------------------------------------------------------------------------------
    def kept(self, what, default, site=None):
        """What was set for this site. A private tab reads what is there and writes nowhere but here."""
        site = site or self.site
        if (site, what) in self.engine.private_sites and self.private:
            return self.engine.private_sites[site, what]
        return self.store.site(site, what, default) if site else default

    def keep(self, what, value):
        if self.private:
            self.engine.private_sites[self.site, what] = value
        elif self.site:
            self.store.set_site(self.site, what, value)

    def shields_for(self, url):
        value = self.kept("shields", True, site_of(url))
        return True if value is None else value

    def _apply_filters(self, url):
        """The rules for the site being opened: all, or only "https first" where Shields are off."""
        if self.content is None or self.engine.filters is None:
            return
        self.shields = self.shields_for(url)
        wanted = self.engine.filters.for_page(self.shields, self.private)
        if [id(f) for f in wanted] != self.content.kite_filters:
            self.content.remove_all_filters()
            for one in wanted:
                self.content.add_filter(one)
            self.content.kite_filters = [id(f) for f in wanted]
            if self.content.kite_links is not None:
                self.content.remove_script(self.content.kite_links)
            self.content.kite_links = self.engine.filters.links if self.shields else None
            if self.content.kite_links is not None:
                self.content.add_script(self.content.kite_links)
            if self.content.kite_player is not None:
                self.content.remove_script(self.content.kite_player)
            self.content.kite_player = WebKit2.UserScript.new(_script("player.js"), WebKit2.UserContentInjectedFrames.ALL_FRAMES,
                                                              WebKit2.UserScriptInjectionTime.START, PLAYER, None) if self.shields else None
            if self.content.kite_player is not None:
                self.content.add_script(self.content.kite_player)

    def set_shields(self, on):
        self.keep("shields", None if on else False)
        self._apply_filters(self.url)
        self.reload()

    def _told(self, _view, message):
        """From our part in the web process: what was blocked. Counted and shown, nothing else."""
        found = message.get_parameters()
        if message.get_name() == "process" and found is not None and found.get_type_string() == "t":
            self.process = found.get_uint64()
            return True
        if message.get_name() != "blocked":
            return False
        if found is not None and found.get_type_string() == "as":
            urls = [u for u in found.unpack() if isinstance(u, str)][:200]
            self.blocked_count += len(urls)
            self.blocked += urls[:BLOCKED_KEPT - len(self.blocked)]
            self.on("blocked", len(urls))
        return True

    def _said(self, result):
        """From page.js in its own world: comfort only."""
        try:
            kind, value, frame = json.loads(result.get_js_value().to_string())
        except (ValueError, TypeError):
            return
        if kind == "app":
            try:
                word = json.loads(value)
            except (ValueError, TypeError):
                return
            if isinstance(word, list) and word and len(word) <= 4:
                self._tell("heard_of", word + [None] * (3 - len(word)) if word[0] == "piece" else word, str(frame))
            return
        if kind == "unsent":
            (self.typing_in.add if value is True and len(self.typing_in) < 50 else self.typing_in.discard)(str(frame)[:20])
            self.on("unsent")
        elif kind == "bars" and self.visible:
            self.on("bars", value is not False)
        elif kind == "held" and self.visible and isinstance(value, dict):
            facts = {k: v if isinstance(v, str) and v else None for k, v in value.items() if k in (
                "link", "words", "image", "media", "word", "block", "marked")}
            self.on("held", {**dict.fromkeys(("link", "words", "image", "media", "word", "block", "marked")), **facts})
        elif kind == "chosen" and self.visible:
            good = isinstance(value, list) and len(value) == 6 and all(isinstance(v, (int, float)) and abs(v) < 1e6 for v in value)
            self.on("chosen", value if good else None)
        elif kind in ("there", "drawn"):
            self.on(kind)
        elif kind == "capture":
            self.capture_at = time.monotonic()

    # --- what WebKit says ---------------------------------------------------------------------
    def _load_changed(self, view, event):
        uri = view.get_uri() or ""
        self._tells(uri)
        if event != WebKit2.LoadEvent.FINISHED and self._known_for_fraud(uri):
            return self._stop_before(uri)
        if event == WebKit2.LoadEvent.STARTED:
            self.loading, self.trouble = True, None
            if self.asked:
                self.asked = False
            else:
                self.url = self.there           # the page itself is on its way somewhere: its own address until it has left
            self._apply_filters(uri)
        elif event == WebKit2.LoadEvent.REDIRECTED:
            self._apply_filters(uri)
        elif event == WebKit2.LoadEvent.COMMITTED:
            self.url = self.typed = self.there = uri
            self._shut()
            self.held = []
            self.here_since = GLib.get_monotonic_time() // 1000
            self.blocked, self.blocked_count, self.dialogs, self.saved, self.told, self.refused = [], 0, 0, 0, 0, 0
            self.typing_in.clear()
            known, _certificate, errors = view.get_tls_info()
            if not uri.startswith("blob:"):     # (made by the page before: as secure as that was)
                self.secure = bool(known) and not errors if uri.startswith("https:") else address.is_local(address.host_of(uri)) and None
            view.set_zoom_level(self._zoom())
            self._apply_filters(uri)
            if self.left:                       # to its place while it still loads, not after
                left, self.left = self.left, None
                if address.goes_on(left.get("o"), uri):         # (it may have sent us on to somebody else's)
                    view.evaluate_javascript("kite.restore(%s)" % json.dumps(json.dumps(left)), -1, WORLD, None, None, None)
            if self.in_history and uri.startswith(("http://", "https://")):
                self.engine.store.visited(address.without_login(self.kept_url), "")
            if (self.visible or self.working) and not self.private and uri.startswith("https:") and self.answer_for("notifications") is True:
                # (allowed after this process was made ready, see Engine._may_tell: we answer it ourselves, _permission)
                view.evaluate_javascript("globalThis.Notification&&Notification.permission==='default'&&Notification.requestPermission();''",
                                         -1, WORLD, None, None, None)
            self.signin.committed()
            self._tell("moved_to", uri)
            self.on("bars", True)
            self.on("committed")
        elif event == WebKit2.LoadEvent.FINISHED:
            self.loading = False
            self.on("there")
            self.signin.finished()
            if not self.in_sight:
                self.engine.think()
        self.on("changed")

    def _moved(self, view, _spec):
        """The same page under another address (#part, history.pushState): only within its own site."""
        uri = view.get_uri() or ""
        if not self.loading and not self.trouble and self.there and uri != self.there \
                and address.split(uri) and address.split(uri)[:2] == address.split(self.there)[:2]:
            self._tells(uri)
            self.url = self.typed = self.there = uri
            if self.in_history and self._may_tell():
                self.engine.store.visited(address.without_login(self.kept_url), self.title)
            self.on("changed")

    def _tells(self, uri):
        """An address with the password in it that was just sent: neither history nor open tabs get it, and what WebKit has
        written down under it goes again (its stored pages, the list of icons)."""
        if uri not in self.lately:
            self.lately = [*self.lately[-7:], uri]
        if uri not in self.telltale and self.signin.holds(uri):
            self.telltale.add(uri)
            if not self.private:
                self.engine.sweep_later()

    def sent(self):
        """What was sent with a sign-in is heard of a moment after WebKit has set out with it."""
        for uri in self.lately:
            self._tells(uri)

    def _may_tell(self):
        """A page can change its title or address a thousand times a second; the flash hears of 30 at most."""
        self.told += 1
        return self.told <= 30

    def _titled(self, view, _spec):
        self.title = address.safe_text(view.get_title() or "")[:300]
        self._tell("titled", self.title)
        if self.title and self.in_history and self._may_tell():
            self.engine.store.titled(address.without_login(self.kept_url if self.url == self.there else self.there), self.title)
        self.on("changed")

    def _sound(self, *_):
        """Silence out of sight: the page rests, too, but not at once. "Play" on the lock screen speaks to the page
        itself, and one that stands still does not hear it."""
        self.on("changed")
        engine = self.engine
        if not self.has_sound() and not self.in_sight and not engine._timer:
            engine._timer = GLib.timeout_add_seconds(AFTER_SOUND, engine._look)

    def _mixed(self, *_):
        """Something on this https page came without encryption."""
        self.secure = False
        self.on("changed")

    def _progressed(self, view, _spec):
        self.progress = view.get_estimated_load_progress()
        self.on("progress")

    def _responsive(self, view, _spec):
        """WebKit says so after 3 s, which a heavy page takes on a phone now and then without anything being wrong
        (seen in the image's test). The person is asked when it lasts."""
        if view.get_is_web_process_responsive():
            self.on("answers")
            return

        def still():                            # (not VIEW: whoever holds one keeps its process, here for 9 s)
            if self.view is not None and not self.view.get_is_web_process_responsive() and not self.paused and self.in_sight:
                self.on("hangs")
            return False
        GLib.timeout_add_seconds(HANGS_AFTER, still)

    def _known_for_fraud(self, uri):
        engine = self.engine
        return engine.filters is not None and (not engine.store or engine.store.get("warn of fraud", True)) and engine.filters.fraud.knows(uri)

    def _stop_before(self, uri):
        """An address in the list of known fraud: the page does not come; a warning stands there, and a way past it."""
        self.trouble, self.loading, self.url, self.asked = ("fraud", {"uri": uri}), False, uri, False
        self.view.stop_loading()
        self._tell("trouble", "it is known for fraud")
        self.on("changed")

    def accept_fraud(self, asked):
        """Somebody wants to see it all the same: this host, until the browser ends."""
        kind, facts = self.trouble or (None, {"uri": ""})
        if kind == "fraud" and address.host_of(facts["uri"]) == asked:
            self.engine.filters.fraud.passed.add(asked)
            self.go(facts["uri"])

    def _load_failed(self, _view, _event, uri, error):
        self.loading = False
        if self.trouble and self.trouble[0] == "fraud":
            return True                         # (what _stop_before has stopped)
        quiet = (error.matches(WebKit2.network_error_quark(), WebKit2.NetworkError.CANCELLED)
                 or error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.CANCELLED)       # (what a new load has put an end to)
                 or error.matches(WebKit2.policy_error_quark(), WebKit2.PolicyError.FRAME_LOAD_INTERRUPTED_BY_POLICY_CHANGE)
                 or error.domain == "WebKitPluginError")
        if quiet:                               # stopped, or it became a download: we are still where we were
            self.url = self.typed = self.there
            self.on("changed")
            return True
        self.url = uri
        connected = Gio.NetworkMonitor.get_default().get_network_available()
        # "https first" asked for the safe form of an address that was http: offer the other, with a warning.
        parts = address.split(uri)
        kind = "failed" if connected or address.is_local(address.host_of(uri)) else "offline"
        reason = why_not(error)
        if connected and parts and parts.scheme == "https" and address.host_of(uri) in (self.asked_http, self.guessed) and reason not in (NO_NAME, NO_NAMES):
            kind = "insecure"                   # (a name nobody has is no better without encryption)
        self.trouble = (kind, {"uri": uri, "why": error.message, "reason": reason})
        self._tell("trouble", error.message)
        self.on("changed")
        return True

    def _tls_failed(self, _view, uri, certificate, errors):
        self.loading = False
        self.url = uri
        kind = "insecure" if self.asked_http == address.host_of(uri) else "certificate"
        facts = {"uri": uri, "certificate": certificate, "errors": errors}
        self.trouble = trouble = (kind, facts)
        self._tell("trouble", "its certificate is wrong")
        self.on("changed")

        def strict(yes):
            if yes and self.trouble is trouble:
                self.trouble = ("certificate", dict(facts, strict=True))
                self.on("changed")
        self.engine.is_strict(address.host_of(uri), self.private, strict, self.own)
        return True

    capture_at = -10.0
    app_gone = False                            # its process has ended since it was last looked at

    def wants_camera(self):
        """The file that is asked for just now is wanted from the camera (<input capture>): WebKit does not say, page.js does."""
        return time.monotonic() - self.capture_at < 2

    asked_http = guessed = None
    opened_at = -10.0

    def accept_insecure(self, asked=None):
        """The person has read the warning: this host without encryption, until the browser ends. ASKED: the
        host the question named; when something else stands there by now, the answer counts for nothing."""
        kind, facts = self.trouble or (None, {"uri": ""})
        host = address.host_of(facts["uri"])
        if kind not in ("certificate", "insecure") or not host or asked not in (None, host) or facts.get("strict"):
            return
        if kind == "certificate":
            self.context.allow_tls_certificate_for_host(facts["certificate"], host)
            self.engine.passed.add(host)
            url = facts["uri"]
        else:
            if self.engine.filters is not None:
                self.engine.filters.allow_http(host, lambda: (self._apply_filters("http://" + host), self.go("http" + facts["uri"][5:])),
                                               self.private)
                return
            url = "http" + facts["uri"][5:]
        self.trouble, self.asked = None, True
        self.view.load_uri(url)

    def _gone(self, _view, reason):
        """The page's process ended: a crash, or too large. Only this tab is touched."""
        if reason == WebKit2.WebProcessTerminationReason.TERMINATED_BY_API:
            return
        self.pid, self.paused, self.loading, self.process = None, False, False, None
        self.signin.end()
        self._shut()
        self.typing_in.clear()
        self.app_gone = True
        self._tell("crash")
        if not self.in_sight:                   # nobody saw it: it loads again when it is opened
            view = self.view
            GLib.idle_add(lambda: self._drop(view) and False)
        else:
            self.trouble = ("stopped", {"uri": self.url, "why": reason.value_nick})
            self.on("bars", True)
        self.on("changed")

    def _decide(self, view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.RESPONSE:
            return self._decide_response(decision)
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri() or ""
        scheme = uri.partition(":")[0].lower()
        if scheme in ("http", "https"):
            self._tells(uri)                    # (once the server has sent one on it is seen nowhere else, and WebKit keeps it)
        if scheme in ("http", "https", "about", "blob", "data"):
            if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
                return False                    # "create" decides
            if action.is_user_gesture() and self.ime is not None and self.ime.touched != self.tap_counted:
                self.tap_counted, self.saved = self.ime.touched, 0      # what comes now was tapped for: once a tap, a script can
                                                                        # ask for a hundred files in the moment after one
            if scheme == "http" and action.get_request().get_http_method() in (None, "GET"):
                self.asked_http = address.host_of(uri) if address.secure(uri) else None
            elif scheme == "https" and not action.is_redirect() and address.host_of(uri) != self.asked_http:
                self.asked_http = None
            straight = address.passed_on(uri) if action.is_user_gesture() else None
            if straight:
                # A page that only passes one on (l.facebook.com, google.com/url): straight to where it leads. Only
                # after a tap: this loads into the whole tab, which a frame could not bring about without one either.
                decision.ignore()
                GLib.idle_add(lambda: view.load_uri(address.cleaned(straight)) and False)
                return True
            policies = WebKit2.WebsitePolicies(
                # (nothing plays by itself where nobody looks: a film without a window is decoded all the same)
                autoplay=WebKit2.AutoplayPolicy.DENY if self.working and not self.visible else WebKit2.AutoplayPolicy.ALLOW_WITHOUT_SOUND, custom_user_agent=DESKTOP if self.desktop else "")
            decision.use_with_policies(policies)
            return True
        if scheme == "file" and (uri == self.typed or self.url.startswith("file:")):
            return False                        # a file the person has opened, and what it leads to
        decision.ignore()                       # file:, javascript: and the like go nowhere; mailto: and tel: ask
        if action.is_user_gesture() and scheme not in ("file", "javascript", "resource", "webkit", "inspector", "ftp", ""):
            self.on("other-app", scheme, uri)
        return True

    def _decide_response(self, decision):
        response = decision.get_response()
        headers = response.get_http_headers()
        attached = False
        if headers is not None:
            words = headers.get_one("Content-Disposition") or ""
            attached = words.strip().lower().startswith("attachment")
        if attached or not decision.is_mime_type_supported():
            decision.download()
            return True
        return False

    def _create(self, view, action):
        """A page wants another tab: only on a tap. The new one shares its process, as the web expects."""
        uri = action.get_request().get_uri() or ""
        now = time.monotonic()
        if not action.is_user_gesture() or now - self.opened_at < 1.0:      # one tap, one tab
            self.refused += 1
            if self.refused == 1:               # said once a page, however often it tries
                self.on("popup", uri)
            return None
        self.opened_at = now
        # A link to another site gets a tab that knows nothing of this page (as browsers do for target=_blank)
        # and so a process of its own. A script's window.open() keeps the tie: signing in with another site needs it.
        if action.get_navigation_type() == WebKit2.NavigationType.LINK_CLICKED and site_of(uri) != site_of(self.there):
            if address.split(uri) and uri.lower().startswith(("http:", "https:")):
                self.on("link-tab", uri)
            return None
        tab = self.on("new-tab", uri)
        if tab is None:
            return None
        tab._make(related=view, opener=self)
        return tab.view

    # --- questions -------------------------------------------------------------------------------
    PERMISSIONS = (
        (WebKit2.GeolocationPermissionRequest, "place"), (WebKit2.NotificationPermissionRequest, "notifications"),
        (WebKit2.PointerLockPermissionRequest, None), (WebKit2.InstallMissingMediaPluginsPermissionRequest, None),
        (WebKit2.DeviceInfoPermissionRequest, "devices"), (WebKit2.MediaKeySystemPermissionRequest, None),
        (WebKit2.ClipboardPermissionRequest, "clipboard"), (WebKit2.WebsiteDataAccessPermissionRequest, "other site's data"),
        (WebKit2.XRPermissionRequest, None))

    def _permission(self, _view, request):
        what = None
        if isinstance(request, WebKit2.UserMediaPermissionRequest):
            if WebKit2.user_media_permission_is_for_display_device(request):
                what = "screen"
            else:
                video = WebKit2.user_media_permission_is_for_video_device(request)
                audio = WebKit2.user_media_permission_is_for_audio_device(request)
                what = "camera and microphone" if video and audio else "camera" if video else "microphone"
        else:
            for kind, name in self.PERMISSIONS:
                if isinstance(request, kind):
                    what = name
        if what == "notifications" and self.working and self.there.startswith("https:") and self.answer_for(what):
            request.allow()                     # (said yes to before; nobody has to look)
            return True
        if what and self.app and not self.in_sight and self.answer_for(what) is None and what != "devices":
            self.held = [*self.held[-4:], request]          # nobody would see the question: it waits until the app is opened, and is no "no"
            return True
        if what is None or not self.visible or not (self.there.startswith("https:") or address.is_local(address.host_of(self.there))) \
                or (self.private and what == "notifications"):      # they would stay in the shade, with the site's name
            request.deny()
            return True
        if what == "devices":                   # names of cameras: given with the camera, not by themselves
            (request.allow if self.answer_for("camera") or self.answer_for("microphone") else request.deny)()
            return True
        if what.startswith("camera") and self.films:                # (asked already, may_film)
            if what == "camera":
                request.allow()
                return True
            what = "microphone"
        known = self.answer_for(what)
        if known is not None:
            self._open(what, request.allow) if known else request.deny()
            return True
        answer = self._answer(what, lambda yes: self._open(what, request.allow) if yes else request.deny())
        if what == "other site's data":         # here the one that asks is a frame, not the page
            return self.on("permission", what, answer, address.shown_host(request.get_requesting_domain() or "")) or True
        self.on("permission", what, answer)
        return True

    def ask_held(self):
        """The app is before somebody now: what its page wanted to know meanwhile."""
        held, self.held = self.held, []
        for request in held:
            self._permission(self.view, request)

    def _answer(self, what, then):
        """What a question about WHAT ends with: THEN(bool), and it is written down when that was wished."""
        host = self.there

        def answer(allowed, always=False):
            if self.there.partition("#")[0] != host.partition("#")[0]:
                allowed = always = False        # the page changed while the question stood there
            if always and not self.private:
                for part in what.split(" and ") if what.startswith("camera") else [what]:
                    self.store.set_site(address.place_of(host), part, bool(allowed))
            then(bool(allowed))
        return answer

    def ready_for_camera(self, then):
        """The part inside the page's process puts right what would hide a camera (kite-web.c); THEN, or after a second."""
        waiting = [then]

        def ready(*_):
            if waiting:
                waiting.pop()()
            return False
        self.view.send_message_to_page(WebKit2.UserMessage.new("camera", None), None, ready)
        GLib.timeout_add(1000, ready)

    def may_film(self, answer):
        """The portal wants to know whether this page may have the camera, before WebKit has asked us; WebKit does so also
        when a script only wants to know what devices there are. So nobody is asked before they have touched the page."""
        known = self.films or self.answer_for("camera")
        if not self.visible or not (self.there.startswith("https:") or address.is_local(address.host_of(self.there))):
            known = False
        elif known is None and self.ime.touched < self.here_since:
            known = False

        def then(yes):
            self.films = yes
            answer(yes)
        if known is None:
            self.on("permission", "camera", self._answer("camera", then))
        else:
            then(known)

    def _open(self, what, then):
        """Somebody has said yes: the way to the microphone or camera is opened for this page (shut.py), for as long as it
        is there. WebKit asks once for each page, not once for each use."""
        steps, pid = [then], memory.processes().get(self.process)
        if "camera" in what:
            self.films = True
        if "microphone" in what and pid:
            self.listens = pid
            steps.append(lambda: self.engine.sound.allow(pid, steps.pop()))
        steps.pop()()

    def _shut(self):
        """The page that was let near them has gone. (Tabs of one site can share a process.)"""
        (listens, self.listens), (films, self.films) = (self.listens, None), (self.films, False)
        if films:
            self.engine.camera_asks()
        if listens and not any(t.listens == listens for t in self.engine.tabs):
            self.engine.sound.refuse(listens)

    def answer_for(self, what):
        if self.private or not self.store:
            return None
        parts = what.split(" and ") if what.startswith("camera") else [what]
        answers = [self.store.site(address.place_of(self.there), p) for p in parts]
        return False if False in answers else True if all(answers) else None

    def _permission_state(self, _view, query):
        names = {"geolocation": "place", "notifications": "notifications", "camera": "camera", "microphone": "microphone"}
        what = names.get(query.get_name())
        # (WebKit asks for the page, also when a frame wants to know; and only when the page has shared this with the
        # frame, allow="geolocation", which the web's rules mean to be the page's own answer.)
        known = self.answer_for(what) if what else None
        if known is None and self.private and what == "notifications":
            known = False
        state = {True: WebKit2.PermissionState.GRANTED, False: WebKit2.PermissionState.DENIED}.get(known, WebKit2.PermissionState.PROMPT)
        if what in ("camera", "microphone"):    # (WebKit asks this before it looks for either)
            self.ready_for_camera(lambda: query.finish(state))
        else:
            query.finish(state)
        return True

    def _sign_in_box(self, _view, request):
        if self.visible:
            return self.on("password", request)
        request.cancel()                        # (no window: nobody could answer it, and WebKit would draw one of its own)
        return True

    def _dialog(self, _view, dialog):
        """alert(), confirm(), prompt(): answered later, the page waits. After the third in a row the
        rest are answered with "no": a page must not be able to hold the browser."""
        self.dialogs += 1
        if not self.visible or self.dialogs > 3 and self.on("enough-dialogs"):
            if dialog.get_dialog_type() == WebKit2.ScriptDialogType.BEFORE_UNLOAD_CONFIRM:
                dialog.confirm_set_confirmed(True)      # "no" would mean: nobody may leave this page
            return True
        dialog.ref()
        self.on("dialog", dialog)
        return True

    def _option_menu(self, _view, menu, _event, _rectangle):
        return bool(self.on("options", menu))

    def _context_menu(self, _view, _menu, _event, hit):
        if hit.context_is_editable():
            self.on("field-held")
            return True
        if hit.context_is_selection():
            return True                         # (page.js has told what lies under the finger)
        facts = {"word": None, "block": None, "link": hit.get_link_uri() if hit.context_is_link() else None,
                 "words": hit.get_link_label() if hit.context_is_link() else None,
                 "image": hit.get_image_uri() if hit.context_is_image() else None,
                 "media": hit.get_media_uri() if hit.context_is_media() else None}
        if any((facts["link"], facts["image"], facts["media"])):
            self.on("held", facts)
        return True

    # --- pictures ------------------------------------------------------------------------------
    def photograph(self, width=540, done=None):
        """The picture for its card, and what is shown at once when it comes back: half the screen's
        pixels, about 50 kB as JPEG. Not of a page that is still arriving."""
        if self.signin.shown:                   # (it is written down with the tabs: rather none than one with a password to read)
            self.picture = None
            return done and done()
        if self.view is None or self.trouble or not self.view.get_mapped() or self.loading or self.progress < 1:
            return done and done()

        def ready(view, result):
            try:
                surface = view.get_snapshot_finish(result)
                self.picture = _small_jpeg(surface, width)
            except GLib.Error:
                pass
            if done:
                done()
        self.view.get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions.NONE, None, ready)


def _small_jpeg(surface, width):
    import cairo
    scale = surface.get_device_scale()[0]
    w, h = surface.get_width() / scale, surface.get_height() / scale
    factor = width / max(1, w)
    small = cairo.ImageSurface(cairo.FORMAT_RGB24, width, max(1, int(h * factor)))
    c = cairo.Context(small)
    c.set_source_rgb(1, 1, 1)
    c.paint()
    c.scale(factor, factor)
    c.set_source_surface(surface, 0, 0)
    c.get_source().set_filter(cairo.FILTER_GOOD)
    c.paint()
    pixels = Gdk.pixbuf_get_from_surface(small, 0, 0, small.get_width(), small.get_height())
    ok, data = pixels.save_to_bufferv("jpeg", ["quality"], ["70"])
    return bytes(data) if ok else None
