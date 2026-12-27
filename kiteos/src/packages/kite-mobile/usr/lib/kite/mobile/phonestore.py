"""App Centre on a phone: Home, Installed, Storage and Updates as tabs, a page for each app.

Finding, installing, moving and updating are kite-app-centre's own functions and
kite-storage's; main() is handed that program as DATA. What is new:

    fit.py's question     does an app fit a phone, from what its maker says in the catalogue
    Jobs                  installing goes on in the background, one after another, whether or not
                          the app is on the screen, and is picked up again when it is opened

Four tabs, not the laptop's five: with five, two names do not fit at 360. The categories are
on Home, under its search."""
import glob
import json
import os
import signal
import subprocess
import sys
import traceback

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

import phonefit as fit  # noqa: E402
from phoneparts import Head, body, note, show  # noqa: E402
from phonesettings import parts  # noqa: E402

TABS = {"discover": "home", "categories": "home", "installed": "installed", "storage": "storage", "updates": "updates"}
FIRST = 24                      # rows of a long list made at once
SHOT_HEIGHT = 320
MOST_PIXELS = 16_000_000


def offline():
    """No way to the internet (NetworkManager's word, through GLib)."""
    return not Gio.NetworkMonitor.get_default().get_network_available()


def costs():
    """Does this connection cost money (the same source: at once, no program to run)?"""
    return Gio.NetworkMonitor.get_default().get_network_metered()


# ------------------------------------------------------------------ jobs --
def lists_there():
    """Has apt ever fetched what there is? A fresh image has none, and "no updates" would be said without a look."""
    return bool(glob.glob(os.path.join(os.environ.get("KITE_APT_LISTS", "/var/lib/apt/lists"), "*_Packages*")))


def can_move(text):
    """The packages in the answer of `kite-storage candidates` that have folders under them."""
    found, now = set(), None
    for line in text.splitlines():
        if not line.startswith(" "):
            now = line.rstrip(":")
        elif line.strip() and now:
            found.add(now)
    return found


class Job:
    """STEPS: programs run one after another as root (kite-storage), as the laptop's run_task."""

    def __init__(self, key, title, done, failed, steps, icon=None, ping=True):
        self.key, self.title, self.done, self.failed = key, title, done, failed
        self.steps, self.icon, self.ping = steps, icon, ping
        self.state, self.part, self.note = "waiting", None, None       # waiting, running, done, failed, stopped, over


class Jobs:
    """What is being installed, moved or removed: one at a time (apt has one lock), the others wait.

    A step writes into a file, not a pipe, so it ends properly even when App Centre goes, and the
    file is what somebody reads when it failed. The application is held while something runs, and
    the phone kept awake (org.kiteos.Power1); a paused or closed window changes nothing."""

    def __init__(self, data, app, changed):
        self.data, self.app, self.tell = data, app, changed
        self.waiting, self.now, self.last = [], None, None
        self.cookie = self.turn = 0
        # without a session's folder GLib names the person's cache: never one others can write to
        folder = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or GLib.get_user_runtime_dir(), "kite")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        self.log = os.path.join(folder, "app-centre.log")
        self.left = os.path.join(folder, "app-centre.json")

    def changed(self, job):
        """What the screen makes of it never stops the work."""
        try:
            self.tell(job)
        except Exception:
            traceback.print_exc()

    def find(self, key):
        return next((j for j in ([self.now] if self.now else []) + self.waiting if j.key == key), None)

    def add(self, job):
        if self.find(job.key):
            return
        self.waiting.append(job)
        self.changed(job)
        if self.now is None:
            self._next()

    def drop(self, job):
        """Take back one that has not begun."""
        if job in self.waiting:
            self.waiting.remove(job)
            job.state = "stopped"
            self.changed(job)

    def _next(self):
        if not self.waiting:
            self._hold(False)
            return
        job = self.now = self.waiting.pop(0)
        job.state = "running"
        self._hold(True)
        self.changed(job)
        try:
            open(self.log, "w", encoding="utf-8").close()
        except OSError as e:                            # the job would else "run" for ever and hold up the others
            print("kite-app-centre: %s" % e, file=sys.stderr, flush=True)
            self._end(job, "failed")
            return
        if job.ping:                                    # the PIN first, once for all steps
            kiteui.run_async(lambda: self.data.run(["pkexec", self.data.KS, "ping"], timeout=None)[0],
                             lambda rc: self._end(job, "stopped") if rc in (126, 127) else self._step(job, 0),
                             lambda _e: self._end(job, "failed"))
        else:
            self._step(job, 0)

    def _step(self, job, number):
        if number >= len(job.steps):
            self._end(job, "done")
            return
        argv = job.steps[number]
        argv = argv[1:] if argv[:1] == [self.data.AS_USER] else ["pkexec", *argv]
        try:
            reader = _Reader(self.data, self.log)
            with open(self.log, "ab") as out:
                # in English (pkexec hands it on): reason() and the progress are read out of these words
                child = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                         start_new_session=True, env=dict(os.environ, LC_ALL="C.UTF-8"))
        except OSError as e:
            try:
                with open(self.log, "a", encoding="utf-8") as out:
                    out.write("%s\n" % e)
            except OSError:
                pass
            self._end(job, "failed")
            return
        try:
            write_json(self.left, {"pid": child.pid, "start": began(child.pid), "title": job.title, "key": job.key,
                                   "done": job.done})
        except OSError as e:                            # only the next start of App Centre would have read it
            print("kite-app-centre: %s" % e, file=sys.stderr, flush=True)
        job.child = child               # kept: Python would else collect how it ended before we are told
        job.timer = GLib.timeout_add(500, self._look, job, reader)

        def ended(_pid, status):
            if job.timer:
                GLib.source_remove(job.timer)
                job.timer = 0
            self._look(job, reader)
            try:
                code = os.waitstatus_to_exitcode(status)
            except ValueError:                          # it ended, and nobody can say how
                self._end(job, "over")
                return
            if code == 0:
                self._step(job, number + 1)
            else:
                self._end(job, "stopped" if code == 126 and not job.ping else "failed")
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, child.pid, ended)

    def _look(self, job, reader):
        """How far it is, from its own words. Only while something runs."""
        part, said = reader.read()
        if said:
            job.note = said
        if part is not None and part != job.part:
            job.part = part
            self.changed(job)
        return True

    def _end(self, job, state):
        job.state, self.now, self.last = state, None, job
        try:
            os.remove(self.left)
        except OSError:
            pass
        self.changed(job)
        self._next()

    def _hold(self, on):
        if on == bool(self.cookie):
            return
        bus = self.app.get_dbus_connection()

        def call(method, args, done=None):
            if bus is not None:
                bus.call("org.kiteos.Power1", "/org/kiteos/Power1", "org.kiteos.Power1", method, args, None,
                         Gio.DBusCallFlags.NO_AUTO_START, 3000, None, done)
        if on:
            self.app.hold()
            self.cookie = -1

            turn = self.turn = self.turn + 1

            def told(source, result):
                try:
                    cookie = source.call_finish(result).unpack()[0]
                except GLib.Error:
                    return
                if self.cookie and turn == self.turn:
                    self.cookie = cookie or -1
                elif cookie:                    # the work was over before the answer: the phone would never sleep again
                    call("Release", GLib.Variant("(u)", (cookie,)))
            call("StayAwake", GLib.Variant("(ss)", ("kite-apps", "Installing apps")), told)
        else:
            if self.cookie > 0:
                call("Release", GLib.Variant("(u)", (self.cookie,)))
            self.cookie = 0
            self.app.release()

    def resume(self):
        """What a former App Centre left running goes on: wait for its end before anything else
        begins. How it ended nobody can say, so what is installed is read again."""
        try:
            with open(self.left, encoding="utf-8") as f:
                found = json.load(f)
            end = os.pidfd_open(int(found["pid"]))
            if began(int(found["pid"])) != found["start"]:      # the number belongs to another program by now
                os.close(end)
                return None
            job = Job(str(found["key"]), str(found["title"]), str(found["done"]), "", [])
        except (OSError, ValueError, KeyError, TypeError):
            return None
        job.state, self.now = "running", job
        self._hold(True)

        def ended(*_):
            os.close(end)
            self._end(job, "over")
            return False
        GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, end, GLib.IOCondition.IN, ended)
        return job

    def words(self):
        try:
            with open(self.log, encoding="utf-8", errors="replace") as f:
                return f.read()[-6000:].strip()
        except OSError:
            return ""


def began(pid):
    """When a process started, in the kernel's ticks: with its number it is unmistakable."""
    try:
        with open("/proc/%d/stat" % pid, encoding="utf-8", errors="replace") as f:
            return int(f.read().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return 0


def write_json(path, data):
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(path + ".new", path)


class _Reader:
    """The progress in a growing log."""

    def __init__(self, data, path):
        self.data, self.path = data, path
        self.place = os.path.getsize(path) if os.path.exists(path) else 0
        self.split, self.progress = data.OutputSplitter(), data.FlatpakProgress()

    def read(self):
        """(part done 0..1 or None, a word of kite-storage about what it left out)"""
        try:
            with open(self.path, encoding="utf-8", errors="replace") as f:
                f.seek(self.place)
                text = f.read()
                self.place = f.tell()
        except OSError:
            return None, None
        part = said = None
        for piece in self.split.feed(text):
            step = self.progress.feed(piece)
            part = part if step is None else step
            said = self.data.task_note(piece) or said
        return part, said


# ------------------------------------------------------------- the window --
class Store(km.PhoneWindow):
    def __init__(self, data, app):
        super().__init__(title="App Centre", application=app)
        self.data, self.user = data, GLib.get_user_name()
        self.set_icon_name("kite-apps")
        self.jobs = app.jobs
        self.home = self.overview = self.categories = self.updates = None
        self.only_fit = True
        self.stale = set()                              # tabs whose content is of before the last job
        self.rows = {}                                  # key -> [functions to call when its job moves]
        self.set_tabs([("home", "Home"), ("installed", "Installed"), ("storage", "Storage"), ("updates", "Updates")],
                      {"home": self.make_home, "installed": self.make_installed, "storage": self.make_storage,
                       "updates": self.make_updates}, on_change=self.on_tab)
        self.kite_phone.on_fit.append(self.forget_rows)
        if self.jobs.now is not None:
            GLib.idle_add(lambda: self.snack("Still working: %s" % self.jobs.now.title) and False)

    # -- the same work as on the laptop
    def later(self, work, done, *args):
        """WORK() in a thread, DONE(result or the exception) here, if the window is still there."""
        def back(result):
            if self.get_realized() or self.get_visible():
                done(result, *args)
        kiteui.run_async(work, back, back)

    def forget_rows(self):
        self.rows = {k: [f for f in fs if f[0].get_parent() is not None] for k, fs in self.rows.items()}

    def job_changed(self, job):
        for widget, follow in list(self.rows.get(job.key, ())):
            if widget.get_parent() is not None:
                follow(job)
        if job.state in ("done", "failed", "stopped", "over"):
            self.job_ended(job)

    def job_ended(self, job):
        if job.state == "done":
            self.snack(job.note or job.done)
        elif job.state == "failed":
            self.failed(job)
        if job.state != "stopped":
            self.refresh()

    def failed(self, job):
        """Why it did not work: a sentence, and the program's own words for who wants them."""
        log = self.jobs.words()
        why = reason(log)
        sheet = km.Sheet(self, job.failed, text=why)
        if log:
            words = km.Label(log[-1500:], "kite-mono", lines=40, use="second")
            words.set_selectable(True)
            sheet.add(kiteui.card_box(words, padding=km.MARGIN))
        sheet.set_foot(km.BigButton("Try again", lambda: (sheet.close(), self.jobs.add(Job(
            job.key, job.title, job.done, job.failed, job.steps, job.icon, job.ping)))))
        sheet.open()

    def refresh(self):
        """Something was installed or removed: what is shown is read again now, the other tabs when they are opened."""
        self.categories = None
        self.stale = set(self.kite_phone.tab_pages)
        for name, page in self.kite_phone.tab_pages.items():
            if page is self.stack.pages[0]:
                self.load_tab(name)
        top = self.stack.top_page()
        if isinstance(top, AppPage):
            top.load()

    def load_tab(self, name):
        if name in self.stale:
            both = {"installed", "storage"}             # one answer fills these two
            self.stale -= both if name in both else {name}
            {"home": self.load_home, "installed": self.load_overview, "storage": self.load_overview,
             "updates": self.load_updates}[name]()

    def on_tab(self, name):
        self.load_tab(name)

    # -- a row for an app
    def picture(self, icon, size):
        """ICON is a file of the catalogue, a name, or empty; the theme's own drawing first."""
        themed = self.data.themed_icon(icon) if icon and icon.startswith("/") else None
        theme = Gtk.IconTheme.get_default()
        if themed or icon and not icon.startswith("/") and theme.has_icon(icon):
            return kiteui.icon_image(themed or icon, size)
        if icon and os.path.isfile(icon):
            try:
                scale = self.get_scale_factor()
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(icon, size * scale, size * scale, True)
                image = Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None))
                image.set_size_request(size, size)
                return image
            except GLib.Error:
                pass
        return kiteui.icon_image("application-x-executable", size)

    def app_row(self, row):
        """An app in a list: what it is, whether it fits, and how it stands with it."""
        words = row.get("summary") or ""
        made = km.Row(row.get("title") or row.get("name") or row["pkg"], words, icon=self.picture(row.get("icon"), km.APP),
                      value="", on_activate=lambda: self.push(AppPage(self, row)))

        if row.get("fit") == fit.FITS and not self.only_fit:        # else all of them do
            words = "Fits a phone. " + words if words else "Fits a phone"
        large = km.text_scale() > 1.3                               # beside large words is no room for one more

        def follow(job=None):
            job = job or self.jobs.find(row["pkg"])
            busy = job is not None and job.state in ("running", "waiting")
            here = "" if busy or not row.get("installed") else "Installed"
            made.set_value(("Waiting" if job.state == "waiting" else "%d %%" % (job.part * 100) if job.part else "…") if busy else
                           "" if large else here)
            made.set_subtitle("%s. %s" % (here, words) if large and here else words)
        follow()
        self.rows.setdefault(row["pkg"], []).append((made, follow))
        return made

    def fill_list(self, card, rows, make):
        """The first rows now, the others in idle moments."""
        card.clear()
        for row in rows[:FIRST]:
            card.add_row(make(row))
        card.show_all()
        rest = list(rows[FIRST:])
        card.kite_rest = rest

        def more():
            if card.get_parent() is None or card.kite_rest is not rest:
                return False
            for row in rest[:3]:
                made = make(row)
                card.add_row(made)
                made.show_all()
            del rest[:3]
            return bool(rest)
        if rest:
            GLib.idle_add(more, priority=GLib.PRIORITY_LOW)

    # -- Home
    def make_home(self):
        self.search = km.SearchField("Search apps", self.on_search)
        page = self.home_page = km.Page("App Centre", top=self.search)
        page.on_back = self.on_home_back
        self.filter = km.Chips([("fit", "Fits a phone"), ("all", "All apps")], self.on_filter, "fit", name="Which apps")
        self.shelf_words, self.shelf = km.Section("For your phone"), km.Card()
        self.extras_words, self.extras = km.Section("KiteOS extras"), km.Card()
        self.kinds_words, self.kinds = km.Section("Categories"), km.Card()
        for cat, title, text, icon in self.data.CATEGORY_GROUPS:
            self.kinds.add_row(km.Row(title, text, icon=icon, icon_size=km.APP,
                                      on_activate=lambda c=cat, t=title: self.open_category(c, t)))
        webs = km.Card(km.Row("Web apps", "WhatsApp, Telegram, Instagram and any other site, as an app", icon="kite-webapps", icon_size=km.APP,
                              on_activate=lambda: GLib.spawn_async(["/usr/bin/kite-browser", "--webapps"])))
        self.front = body(webs, self.shelf_words, self.shelf, self.kinds_words, self.kinds, self.extras_words, self.extras)
        self.found, self.others = km.Card(), km.Card()
        self.others_words, self.found_words = km.Section("May be too wide for a phone"), note("")
        self.hits = body(self.found, self.others_words, self.others, self.found_words)
        page.add(self.filter, self.front, self.hits)
        show(self.hits, False)
        page.set_state("loading")
        self.load_home()
        return page

    term = None

    def load_home(self):
        self.home = "asked"
        self.later(lambda: fit.collect(self.data), self.show_home)

    def show_home(self, found):
        none = isinstance(found, Exception) or not found["rows"]
        self.search.set_sensitive(not none)             # without the list there is nothing to search in
        if none:
            self.home = None
            if offline():
                self.home_page.set_state("offline", "You are offline", "Installed apps still open. To find new ones, connect to "
                                         "Wi-Fi or mobile data.", button=("Try again", self.load_home))
            else:
                self.home_page.set_state("empty", "The list of apps is not here yet", "KiteOS fetches it once, about 10 MB. It "
                                         "takes a minute.", icon="system-software-install-symbolic",
                                         button=("Fetch it", self.fetch_catalogue))
            return
        self.home_page.set_state("ready")
        self.home = found
        self.show_front()
        self.renew()

    renewed = False

    def renew(self):
        """Flathub's list again when it is older than a day, as the laptop does when App Centre opens: else a phone would
        have the one of its first day for ever. Not where a connection costs money."""
        if self.renewed or offline() or costs():
            return
        self.renewed = True
        self.later(self.data.refresh_flathub_catalogue, lambda fresh: fresh is True and not self.search.get_text().strip() and
                   self.load_home())

    def show_front(self):
        rows = [r for r in self.home["rows"] if not self.only_fit or r["fit"] == fit.FITS]
        if not self.only_fit:                       # what computers use first, then what is above this anyway
            rows.sort(key=lambda r: r["fit"] == fit.FITS)
        picks = rows
        self.shelf_words.set_text("For your phone" if self.only_fit else "Popular")
        self.fill_list(self.shelf, picks[:8], self.app_row)
        self.home_page.column.show_all()
        for widget in (self.shelf, self.shelf_words):
            widget.set_visible(bool(picks))
        self.extras.clear()
        for pkg, name, text, icon, opener in self.data.KITE_EXTRAS:
            if pkg in fit.EXTRAS:
                self.extras.add_row(self.extra_row(pkg, name, text, icon, opener))
        self.extras.show_all()

    def extra_row(self, pkg, name, text, icon, opener):
        have, offered = pkg in self.home["extras"], self.home["extras_offered"]
        text = text.replace("this computer", "this phone")

        def act():
            if have:
                spawn(opener)
            elif not offered:
                km.message(self, name, "It comes with KiteOS's releases, and there is none for phones yet.")
            else:
                self.jobs.add(Job(pkg, "Installing %s" % name, "%s is installed" % name, "%s was not installed" % name,
                                  [[self.data.KITE_UPDATE, "--add", pkg]], icon, ping=False))
        return km.Row(name, text, icon=icon, icon_size=km.APP, value="Installed" if have else None, on_activate=act)

    def fetch_catalogue(self):
        self.home_page.set_state("loading", "Fetching the list of apps", "About 10 MB, from Debian and Flathub.")

        def work():
            code, out, err = self.data.run(["pkexec", self.data.KS, "refresh"], timeout=600, env=self.data.C_ENV)
            flathub = self.data.refresh_flathub_catalogue(force=True)
            self.data.reset_pool()
            return code, flathub, out + err

        def back(found):
            code, flathub, words = found if isinstance(found, tuple) else (1, False, str(found))
            if code in (126, 127):                      # the PIN was not given
                self.snack("Debian's list was not fetched: that needs your PIN")
            elif code or not (flathub or not self.data.flathub_configured()):
                self.snack("Not all of the list came. " + reason(words))
            self.load_home()
        self.later(work, back)

    def on_filter(self, which):
        self.only_fit = which == "fit"
        if self.search.get_text().strip():
            self.on_search(self.search.get_text())
        elif isinstance(self.home, dict):
            self.show_front()

    def on_home_back(self):
        if self.search.get_text():
            self.search.set_text("")
            return True
        return False

    def on_search(self, text):
        term = text.strip()
        for widget in (self.front, self.filter):
            show(widget, not term)
        self.home_page.to_top()
        if not term:
            show(self.hits, False)
            self.term = None
            return
        self.show_hits([], [], "Searching…")
        self.term = term
        self.later(lambda: self.data.collect_search(term), self.show_found, term)

    def show_found(self, result, term):
        if term != self.term:
            return
        rows = [fit.marked(self.data, r) for r in result[0]] if not isinstance(result, Exception) else []
        fits, others = [r for r in rows if r["fit"] == fit.FITS], [r for r in rows if r["fit"] != fit.FITS]
        self.show_hits(fits, others, "" if rows else "Nothing found for “%s”." % term)

    def show_hits(self, fits, others, words):
        self.found_words.set_text(words)
        show(self.hits)
        self.fill_list(self.found, fits, self.app_row)
        self.fill_list(self.others, others, self.app_row)
        for widget, wanted in ((self.found, fits), (self.others_words, others), (self.others, others), (self.found_words, words)):
            show(widget, bool(wanted))

    def open_category(self, cat, title):
        page, filled = km.Page(title), []
        self.push(page)
        page.set_state("loading")

        def fill(groups):
            self.categories = groups if isinstance(groups, dict) else None
            if self.categories and filled and filled[0] is self.categories:       # back from an app: as it was left
                return
            filled[:] = [self.categories]
            page.clear()
            rows = [r for r in (self.categories or {}).get(cat, ()) if not self.only_fit or r["fit"] == fit.FITS]
            if not rows:
                page.set_state("offline" if offline() else "empty", None if offline() else "Nothing here for a phone",
                               None if offline() else "Choose “All apps” on Home to see the others.",
                               icon="view-app-grid-symbolic" if not offline() else None)
                return
            page.set_state("ready")
            card = km.Card()
            page.add(note("%d apps%s" % (len(rows), " that fit a phone" if self.only_fit else "")), card)
            self.fill_list(card, rows, self.app_row)
        page.on_shown = lambda: fill(self.categories) if self.categories else self.later(
            lambda: fit.mark_groups(self.data, self.data.collect_categories()), fill)

    # -- Installed
    def make_installed(self):
        self.inst_search = km.SearchField("Search installed apps", lambda _t: self.show_installed())
        page = self.installed_page = km.Page("Installed", top=self.inst_search,
                                             actions=[km.IconButton("view-sort-descending-symbolic", "Sort", self.on_sort)])
        self.by = "name"
        self.inst_words, self.inst_list = note(""), km.Card()
        page.add(self.inst_words, self.inst_list)
        page.set_state("loading")
        self.load_overview()
        return page

    def load_overview(self):
        self.overview = None
        self.later(lambda: self.data.collect_overview(self.user), self.show_overview)

    def show_overview(self, found):
        if isinstance(found, Exception):
            found = {"apps": [], "flatpaks": [], "sizes": {}, "moved": [], "state": "none", "internal": None, "external": None}
        self.overview = found
        pages = self.kite_phone.tab_pages
        if "installed" in pages:
            self.show_installed()
        if "storage" in pages:
            self.show_storage()

    def everything(self):
        found = self.overview or {}
        sizes, moved = dict(found.get("sizes") or {}), self.data.moved_apps(found.get("moved") or [], self.user)
        out = []
        for app in found.get("apps") or []:
            out.append(dict(app, title=app["name"], installed=True, size=sizes.get(app["pkg"], 0), moved=moved.get(app["pkg"]),
                            source="debian"))
        for app in found.get("flatpaks") or []:
            out.append(dict(app, title=app["name"], installed=True, size=app.get("size") or 0, moved=None))
        return out

    def on_sort(self):
        def pick(by):
            self.by = by
            self.show_installed()
        km.choose(self, "Sort by", [("name", "Name"), ("size", "Size, largest first")], self.by, pick)

    def show_installed(self):
        if self.overview is None:
            return
        words = self.inst_search.get_text().lower().split()
        apps = self.everything()
        rows = [a for a in apps if all(w in ("%s %s %s" % (a["name"], a.get("summary"), a["pkg"])).lower() for w in words)]
        rows.sort(key=lambda a: (-a["size"], a["name"].lower()) if self.by == "size" else (a["name"].lower(),))
        if not apps:
            self.installed_page.set_state("empty", "Nothing installed yet", "KiteOS's own apps are always here. Others are on "
                                          "Home.", icon="view-app-grid-symbolic",
                                          button=("Go to Home", lambda: self.show_tab("home")))
            return
        self.installed_page.set_state("ready")
        self.inst_words.set_text("%s, %s" % (self.data.plural(len(apps), "app"),
                                             self.data.size_text(sum(a["size"] for a in apps)) or "0 MB")
                                 if not words or rows else "Nothing found")

        def make(app):
            where = " On the memory card." if app["moved"] else ""
            size, words = self.data.size_text(app["size"]), (app.get("summary") or app["pkg"]) + where
            large = km.text_scale() > 1.3                       # beside large words is no room for it
            row = km.Row(app["name"], "%s. %s" % (size, words) if large and size else words,
                         icon=self.picture(app.get("icon"), km.APP), value=None if large else size, on_activate=lambda: self.push(AppPage(self, app)))
            return row
        self.fill_list(self.inst_list, rows, make)

    # -- Storage
    def make_storage(self):
        page = self.storage_page = km.Page("Storage")
        page.set_state("loading")
        if self.overview is None or "installed" in self.stale:
            self.stale.discard("installed")
            self.load_overview()
        else:
            GLib.idle_add(lambda: self.show_storage() and False)
        return page

    def usage_card(self, title, icon, usage, text=None):
        if usage:                                       # in the units of Settings > Storage: one phone, one size
            text = "%s used of %s" % (kiteui.format_size(usage[1]), kiteui.format_size(usage[0]))
        row = km.Row(title, text or "Not known", icon=icon)
        if usage:
            used = self.data.used_fraction(usage)
            meter = km.Meter(used, "%s, %d per cent full" % (title, used * 100))
            meter.set_margin_top(km.SMALL)
            meter.set_margin_bottom(km.HAIR)
            row.subtitle.get_parent().pack_start(meter, False, False, 0)
        return row

    def show_storage(self):
        page, found = self.storage_page, self.overview
        page.set_state("ready")
        page.clear()
        ready = found["state"] == "ready"
        card = km.Card(self.usage_card("This phone", "smartphone-symbolic", found["internal"]))
        if ready:
            card.add_row(self.usage_card("Memory card", "media-flash-symbolic", found["external"]))
        else:
            card.add_row(km.Row("Memory card", "Set one up to keep apps and folders on it" if found["state"] == "none" else
                                "Its place is empty: the apps on it do not start until it is back", icon="media-flash-symbolic",
                                on_activate=self.set_up_card if found["state"] == "none" else None, lines=3))
        page.add(card, km.Card(km.Row("What takes the room", "And cleaning up, in Settings", icon="edit-clear-all-symbolic",
                                      on_activate=lambda: spawn(["kite-settings", "storage"]))))
        moved = [a for a in self.everything() if a["moved"]]
        if moved:
            apps = km.Card()
            for app in moved:
                apps.add_row(km.Row(app["name"], "All of it" if set(app["moved"]) == {"app", "data"} else "Part of it",
                                    icon=self.picture(app.get("icon"), km.APP), value=self.data.size_text(app["size"]),
                                    on_activate=lambda a=app: self.push(AppPage(self, a))))
            page.add(km.Section("Apps on the card"), apps)
        if ready:
            folders = km.Card()
            for item in self.data.moved_folders(found["moved"], self.user):
                folders.add_row(km.Row(os.path.basename(item["path"]), item["path"], icon="folder", icon_size=km.APP,
                                       on_activate=lambda p=item["path"]: self.folder_menu(p)))
            folders.add_row(km.Row("Keep a folder on the card", "Photos or videos, for example", icon="list-add-symbolic",
                                   on_activate=self.move_folder))
            page.add(km.Section("Folders on the card"), folders)
            big = sorted((a for a in self.everything() if not a["moved"] and a["source"] == "debian"),
                         key=lambda a: -a["size"])[:12]
            words, apps = km.Section("Could move to the card"), km.Card()
            page.add(words, apps)

            def fill(can):
                """Many apps share their folders with others, or are small: moving those would move nothing."""
                for app in [a for a in big if a["pkg"] in can][:5]:
                    apps.add_row(km.Row(app["name"], None, icon=self.picture(app.get("icon"), km.APP),
                                        value=self.data.size_text(app["size"]), on_activate=lambda a=app: self.move_app(a)))
                for part in (words, apps):
                    part.set_no_show_all(not can)
                    part.show_all() if can else part.hide()
            for part in (words, apps):
                part.set_no_show_all(True)
                part.hide()
            kiteui.run_async(lambda: self.movable([a["pkg"] for a in big]), fill, lambda _e: None)
        page.add(note("An app on the card starts a little slower. Apps from Flathub stay on the phone."))

    def movable(self, packages):
        """Those of PACKAGES with something of their own to move."""
        return can_move(self.data.run([self.data.KS, "candidates", *packages], timeout=60)[1]) if packages else set()

    def move_app(self, app):
        def asked(can):
            if app["pkg"] in can:
                self.move_app_now(app)
            else:
                km.message(self, "%s stays on the phone" % app["name"], "It is small, or shares its files with other apps: "
                                                                        "there is nothing that could move.")
        kiteui.run_async(lambda: self.movable([app["pkg"]]), asked, lambda _e: self.move_app_now(app))

    def move_app_now(self, app):
        if km.confirm(self, "Move %s to the memory card?" % app["name"], "%s move, with its settings. Leave the card in while "
                      "you use the app." % (self.data.size_text(app["size"]) or "Its files"), ok="Move"):
            self.jobs.add(Job(app["pkg"], "Moving %s" % app["name"], "%s is on the card" % app["name"],
                              "%s was not moved" % app["name"], self.data.move_steps(app["pkg"], self.user, True, True),
                              app.get("icon")))

    def bring_back(self, app):
        self.jobs.add(Job(app["pkg"], "Bringing %s back" % app["name"], "%s is on the phone again" % app["name"],
                          "%s was not moved" % app["name"], self.data.restore_steps(app["pkg"], self.user), app.get("icon")))

    def folder_menu(self, path):
        name = os.path.basename(path)
        km.ActionSheet(self, name, [("folder-open-symbolic", "Open in Files", lambda: spawn(["kite-files", path])),
                                    ("smartphone-symbolic", "Bring back to the phone", lambda: self.jobs.add(Job(
                                        path, "Bringing %s back" % name, "%s is on the phone again" % name,
                                        "%s was not moved" % name, [[self.data.KS, "restore-dir", path]])))]).open()

    def move_folder(self):
        chooser = Gtk.FileChooserNative(title="Keep on the card", transient_for=self,
                                        action=Gtk.FileChooserAction.SELECT_FOLDER, accept_label="Move")
        chooser.set_current_folder(os.path.expanduser("~"))
        folder = chooser.get_filename() if chooser.run() == Gtk.ResponseType.ACCEPT else None
        chooser.destroy()
        if not folder:
            return
        home, name = os.path.realpath(os.path.expanduser("~")), os.path.basename(folder)
        if not os.path.realpath(folder).startswith(home + os.sep):
            km.message(self, "Only folders of yours can move", "Choose one inside your home folder, such as Videos.")
            return
        self.jobs.add(Job(folder, "Moving %s" % name, "%s is on the card" % name, "%s was not moved" % name,
                          [[self.data.KS, "move-dir", folder, "--user", self.user]]))

    def set_up_card(self):
        """A card that holds apps needs a Linux file system; one that has it can keep its files."""
        self.later(self.data.find_partitions, self.pick_card)

    def pick_card(self, found):
        if isinstance(found, Exception):
            found = []

        def named(part):
            return part["label"] if part["label"] not in ("", "-") else "Memory card"
        if not found:
            km.message(self, "No memory card", "Put one in, then try again. %s." % parts.about(
                "card", "It must be a card, not the phone's own storage"))
            return

        def use(name):
            part = next(p for p in found if p["name"] == name)
            linux = part["fstype"] in self.data.LINUX_FS
            actions = [("edit-delete-symbolic", "Erase it and set it up", lambda: ready(["--format"]), "danger")]
            if linux:
                actions.insert(0, ("object-select-symbolic", "Use it as it is", lambda: ready([])))
            km.ActionSheet(self, "%s, %s" % (named(part), card_size(part["size"])), actions,
                           text="Your files on it stay when you use it as it is." if linux else
                           "To hold apps it must be erased: everything on it goes, photos too.").open()

            def ready(how):
                self.jobs.add(Job("card", "Setting up the card", "The card is ready", "The card was not set up",
                                  [[self.data.KS, "setup", name, *how]]))
        if len(found) == 1:
            use(found[0]["name"])
        else:
            km.choose(self, "Which one?", [(p["name"], named(p), "%s, %s" % (card_size(p["size"]), os.path.basename(p["name"])))
                                          for p in found], None, use)

    # -- Updates
    def make_updates(self):
        page = self.updates_page = km.Page("Updates", actions=[km.IconButton("view-refresh-symbolic", "Look for updates",
                                                                             lambda: self.load_updates(True))])
        page.set_state("loading", "Looking for updates")
        self.load_updates()
        return page

    def load_updates(self, fresh=False):
        if fresh:
            self.updates_page.set_state("loading", "Looking for updates")

        def work():
            if fresh and not offline():
                self.data.run(["pkexec", self.data.KS, "refresh"], timeout=600)
            try:
                flatpak = self.data.installed_flatpak_rows(), self.data.collect_flatpak_updates()
            except RuntimeError:
                flatpak = [], None
            return {"system": self.data.collect_system_updates(), "flatpak": flatpak, "apps": self.data.installed_apps(),
                    "kiteos": self.kiteos_waiting(fresh and not offline())}
        self.later(work, self.show_updates)

    def kiteos_waiting(self, ask):
        """(version installed, version waiting or ""): KiteOS's own packages, as the last look found them, or asked for now."""
        def word(path):
            try:
                with open(path, encoding="utf-8") as f:
                    return f.read()
            except OSError:
                return ""
        try:
            found = self.data.collect_kiteos_updates() if ask else json.loads(
                word(os.environ.get("KITE_UPDATES_STATE", "/var/lib/kite/updates.json")))["kiteos"]
            tag = str(found["tag"]).lstrip("v") if found["state"] == "updates" else ""
        except (ValueError, KeyError, TypeError):
            tag = ""
        mine = word("/var/lib/kite/release").strip().lstrip("v")
        return mine, "" if tag == mine else tag

    def show_updates(self, found):
        page = self.updates_page
        if isinstance(found, Exception):
            page.set_state("failed", "Updates could not be read", str(found)[:160], button=("Try again", lambda: self.load_updates(True)))
            return
        system, (flatpaks, waiting) = found["system"], found["flatpak"]
        apps = {a["pkg"]: a for a in found["apps"]}
        mine = [r for r in waiting or () if not r["runtime"]]
        installed, newer = found["kiteos"]
        total = len(system) + len(mine) + bool(newer)
        if not total and not offline() and not lists_there():
            page.set_state("empty", "Nobody has looked yet", "This phone does not know what is new. The first look fetches the lists, "
                           "about 10 MB.", icon="system-software-update-symbolic", button=("Look now", lambda: self.load_updates(True)))
            return
        if not total:
            page.set_state("offline" if offline() else "empty", None if offline() else "Everything is up to date",
                           None if offline() else "KiteOS looks twice a day while the phone charges.",
                           icon=None if offline() else "object-select-symbolic",
                           button=("Look now", lambda: self.load_updates(True)))
            return
        page.set_state("ready")
        page.clear()
        head = km.Card(km.Row(self.data.plural(total, "update"), "“Update all” installs what is listed here",
                              icon="system-software-update-symbolic"))

        def everything():
            if costs() and not km.confirm(self, "Use mobile data?", "How much the updates download is not known before, and this "
                                          "connection costs money.", ok="Update all"):
                return
            self.jobs.add(Job("everything", "Updating everything", "Everything is up to date", "The update did not finish",
                              [[self.data.KS, "update"]] + ([[self.data.KITE_UPDATE]] if newer else [])))
        button = km.BigButton("Update all", everything)

        def follow(job=None):
            job = job or self.jobs.find("everything")
            busy = job is not None and job.state in ("running", "waiting")
            button.set_sensitive(not busy)
            button.set_text(("Updating, %d %%" % (job.part * 100) if job.part else "Updating…") if busy else "Update all")
        follow()
        self.rows.setdefault("everything", []).append((button, follow))
        page.add(head, button)
        if newer:
            icon = "distributor-logo-kite"
            if not Gtk.IconTheme.get_default().has_icon(icon):
                icon = "smartphone-symbolic"
            page.add(km.Section("KiteOS for phones"),
                     km.Card(self.update_row("kiteos", "KiteOS", icon, installed, newer, [[self.data.KITE_UPDATE]])),
                     note("The phone's own shell, apps and drivers. Restart the phone afterwards. A new kernel is only put on the phone; "
                          "Settings › Updates writes it when you say so."))
        names = {a["pkg"]: a for a in flatpaks}
        known = [(apps[r["name"]]["name"], apps[r["name"]].get("icon"), r) for r in system if r["name"] in apps]
        rest = [r for r in system if r["name"] not in apps]
        card = km.Card()
        for name, icon, r in sorted(known, key=lambda k: k[0].lower()):
            card.add_row(self.update_row(r["name"], name, icon, r["old"], r["version"], self.data.install_steps(
                r["name"], self.user, False, False)))
        for r in mine:
            app = names.get(r["id"]) or {"name": r["id"], "icon": r["id"], "version": ""}
            card.add_row(self.update_row(r["id"], app["name"], app.get("icon"), app.get("version"), r["version"],
                                         [[self.data.KS, "flatpak-update", r["id"]]]))
        if card.get_children():
            page.add(km.Section("Apps"), card)
        if rest:
            words = ", ".join(r["name"] for r in rest[:6]) + (" and %d more" % (len(rest) - 6) if len(rest) > 6 else "")
            page.add(km.Section("System"), km.Card(km.Row(self.data.plural(len(rest), "package"), words,
                                                          icon="package-x-generic-symbolic", lines=4)))
        if costs():
            page.add(note("This connection costs money: large updates are better on Wi-Fi."))

    def update_row(self, key, name, icon, old, new, steps):
        def act():
            self.jobs.add(Job(key, "Updating %s" % name, "%s is updated" % name, "%s was not updated" % name, steps, icon))
        row = km.Row(name, "%s to %s" % (old, new) if old and new else new or "Newer version", icon=self.picture(icon, km.APP),
                     value="Update", on_activate=act, chevron=False)

        def follow(job=None):
            job = job or self.jobs.find(key)
            busy = job is not None and job.state in ("running", "waiting")
            context = row.value.get_style_context()
            (context.remove_class if busy or job is not None and job.state == "done" else context.add_class)("km-store-act")
            row.set_value("Waiting" if busy and job.state == "waiting" else "%d %%" % (job.part * 100) if busy and job.part else
                          "…" if busy else "Updated" if job is not None and job.state == "done" else "Update")
        follow()
        self.rows.setdefault(key, []).append((row, follow))
        return row

    # -- from outside
    def open_app(self, target):
        """--app NAME: the page of an installed app."""
        def there(found):
            self.show_overview(found)
            app = next((a for a in self.everything() if a["pkg"] == target or
                        os.path.basename(a.get("desktop") or "") == target + ".desktop"), None)
            if app is not None:
                self.push(AppPage(self, app))
            else:
                self.snack("%s is not installed" % target)
        self.later(lambda: self.data.collect_overview(self.user), there)

    def open_file(self, path):
        """A .deb or .flatpakref: the laptop's checks, its question as a sheet."""
        data = self.data

        def work():
            if data.is_flatpak_file(path):
                return {"flatpak": data.flatpak_file_info(path)}
            total = data.file_sum(path)         # before it is read: kite-storage installs only this very file
            rc, out, err = data.run(["dpkg-deb", "-f", path, *data.DEB_FIELDS], env=data.C_ENV)
            if rc != 0 or "Package:" not in out:
                raise RuntimeError(err.strip()[-160:] or "It is not a package.")
            info = data.parse_deb_fields(out)
            machine = data.run(["dpkg", "--print-architecture"], env=data.C_ENV)[1].strip()
            if not data.deb_arch_ok(info.get("Architecture", ""), machine):
                raise RuntimeError("It is made for another processor (%s). This phone's is %s."
                                   % (info.get("Architecture", "?"), machine))
            rc, status, _ = data.run(["dpkg-query", "-W", "-f=${Status}|${Version}", info["Package"]], env=data.C_ENV)
            there = status.split("|", 1)[1] if rc == 0 and status.startswith("install ok installed|") else None
            _, said, wrong = data.run(["apt-get", "-s", "install", path], env=data.C_ENV)
            extra, removes, errors = data.parse_simulated_install(said + "\n" + wrong, info["Package"])
            if errors:
                raise RuntimeError("Something it needs is missing or clashes with what is installed." if lists_there() else
                                   "It needs other parts, and the list of them is not on this phone yet. Open Home, fetch the "
                                   "list, then try again.")
            own = [p for p in removes if p.startswith("kite-")]
            if own:
                raise RuntimeError("It would remove a part of KiteOS (%s)." % ", ".join(own))
            return {"deb": info, "action": data.deb_action(there, info.get("Version", ""), data.dpkg_newer),
                    "extra": extra, "removes": removes, "sum": total}

        def ask(found):
            if isinstance(found, Exception):
                km.message(self, "This file cannot be installed", str(found))
            elif "flatpak" in found:
                info = found["flatpak"]
                known = data.flatpak_file_trusted(info)
                self.ask_file(info["name"], "From Flathub. It lives in a box of its own." if known else
                              "Not from Flathub, but from %s. Install it only if you trust that." % (info["url"] or "a file"),
                              not known, data.flatpak_file_steps(info, path))
            else:
                info, action = found["deb"], found["action"]
                words = ["From a file, not from Debian: it gets full access to the phone. Install it only if you trust where it "
                         "is from."]
                if found["extra"]:
                    words.append("It also installs %s." % ", ".join(found["extra"][:6]))
                if found["removes"]:
                    words.append("It removes %s." % ", ".join(found["removes"][:6]))
                if action == "downgrade":
                    words.append("It is older than the one installed.")
                flags = {"reinstall": ["--reinstall"], "downgrade": ["--allow-downgrades"]}.get(action, [])
                flags = flags + ["--expect-sha256", found["sum"]]
                self.ask_file(info["Package"], " ".join(words), True,
                              data.install_steps(path, self.user, False, False, extra=flags))
        self.later(work, ask)

    def ask_file(self, name, words, danger, steps):
        if km.confirm(self, "Install %s?" % name, words, ok="Install", danger=danger):
            self.jobs.add(Job(name, "Installing %s" % name, "%s is installed" % name, "%s was not installed" % name, steps))


def card_size(text):
    """lsblk's "59.5G" as it stands on the card: "64 GB"."""
    unit = {"K": 1 << 10, "M": 1 << 20, "G": 1 << 30, "T": 1 << 40}.get(text[-1:])
    try:
        return kiteui.format_size(float(text[:-1].replace(",", ".")) * unit) if unit else text
    except ValueError:
        return text


def reason(log):
    """Why a step failed, as a sentence with what to do, from its own words."""
    low = log.lower()
    if "clock says" in low:
        return "The phone has a wrong date, and no secure connection can be made with it. Set it in Settings › Date and time."
    if "is not signed yet" in low:
        return "This update has not been signed by the maker of KiteOS yet, so nothing of it was installed. Try again later."
    if "is not signed" in low or "has a signature that is not good" in low:
        return "This update is not signed by the maker of KiteOS, so nothing of it was installed."
    if "checksum does not match" in low:
        return "The download arrived damaged, so nothing of it was installed. Try again."
    if "not enough room on the disk" in low or "no space left" in low or "not enough internal space" in low or "enough free space" in low:
        return "The phone is full: make room first, in Settings › Storage."
    if "could not get lock" in low or "is another process using it" in low or "is being updated already" in low:
        return "The phone is installing something else just now. Try again in a few minutes."
    if "dpkg was interrupted" in low:
        return "An installation was cut short before. Settings › Troubleshoot › Repair updates mends it."
    return "The phone is offline." if offline() else "Try again in a moment."


def spawn(argv):
    try:
        GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                         | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
        return True
    except GLib.Error as e:
        print("kite-app-centre: %s" % e.message, file=sys.stderr, flush=True)
        return False


def read_shot(data, height):
    """The picture in DATA at most HEIGHT px high, or None. Off the main loop. It comes from the internet: a
    small file can say that it is 30,000 px wide and high, and unpacked it would fill the memory."""
    if not isinstance(data, bytes):
        return None
    loader = GdkPixbuf.PixbufLoader()

    def fits(which, wide, high):
        if wide * high > MOST_PIXELS:
            which.set_size(0, 0)                    # the loaders give up
            return
        high = max(1, high)
        part = min(1.0, height / high, 4.0 * height / max(1, wide))
        which.set_size(max(1, int(wide * part)), max(1, int(high * part)))
    loader.connect("size-prepared", fits)
    try:
        loader.write(data)
        loader.close()
        return loader.get_pixbuf()
    except GLib.Error:
        return None


# ------------------------------------------------------------ one app's page --
class AppPage(km.Page):
    def __init__(self, store, row):
        self.store, self.data, self.row = store, store.data, dict(row)
        self.main = km.BigButton("Install", self.act)
        super().__init__("", foot=self.main)
        self.choices = [self.row] + ([dict(row["alt"])] if row.get("alt") else [])
        self.sizes, self.turn, self.asking = {}, 0, False
        head = self.head_part = Head(None, "", "")
        self.name, self.about = head.name, head.lines[0]
        self.tags = kiteui.Wrap()
        self.meter = km.Meter(0.0)
        self.meter.set_no_show_all(True)
        self.shots_box = Gtk.Box(spacing=km.GAP)
        self.shots = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL, vscrollbar_policy=Gtk.PolicyType.NEVER)
        self.shots.add(self.shots_box)
        self.shots.set_no_show_all(True)
        self.text = km.Label("", lines=200)
        self.facts, self.more = km.Card(), km.Card()
        self.add(head, self.tags, self.meter, self.shots, self.text, self.facts, self.more)
        store.rows.setdefault(self.row["pkg"], []).append((self.main, self.follow))
        self.show_row()
        self.on_shown = self.load

    def show_row(self):
        row = self.row
        self.head_part.set_picture(self.store.picture(row.get("icon"), km.TILE))
        self.name.set_text(row.get("title") or row.get("name") or row["pkg"])
        self.about.set_text(row.get("summary") or "")
        self.about.set_visible(bool(row.get("summary")))
        self.show_tags()
        self.follow()

    def show_tags(self):
        """Whether it fits is read with the rest (load): the catalogue takes a second or more to open."""
        row = self.row
        for child in self.tags.get_children():
            child.destroy()
        self.fits = row.get("fit")
        arm = fit.runs_here(row)
        colour = {fit.FITS: "accent", fit.WIDE: "warning"}.get(self.fits)
        for words, kind in ((fit.WORDS.get(self.fits), colour),
                            ("Runs on ARM" if arm else "Not for this processor", None if arm else "warning"),
                            (self.data.source_label(row), None)):
            if words:
                self.tags.pack_start(kiteui.label(words, "kite-chip", kind))
        self.tags.show_all()

    def follow(self, job=None):
        job = job or self.store.jobs.find(self.row["pkg"])
        busy = job is not None and job.state in ("running", "waiting")
        self.meter.set_visible(busy)
        if busy:
            self.meter.set_fraction(job.part or 0.0)
            doing = job.title.split(" ")[0]
            self.main.set_text("Waiting for its turn" if job.state == "waiting" else
                               "%s, %d %%" % (doing, job.part * 100) if job.part else doing + "…")
            self.main.set_sensitive(job.state == "waiting")
            return
        self.main.set_sensitive(self.row.get("installed") or fit.runs_here(self.row))
        self.main.set_text("Open" if self.row.get("installed") else "Install")

    def load(self):
        self.turn += 1
        turn, row = self.turn, self.row

        def work():
            found = self.data.collect_app_page(row)
            found["fit"] = row.get("fit") or fit.marked(self.data, row)["fit"]
            found["here"] = row["pkg"] in (self.data.installed_packages() if row.get("source") != "flathub" else
                                           self.data.flatpak_installed_ids())
            return found
        self.store.later(work, self.filled, turn)

    def filled(self, found, turn):
        if turn != self.turn or self.get_parent() is None:
            return
        if isinstance(found, Exception):
            found = {"detail": None, "sizes": {}, "here": self.row.get("installed"), "fit": fit.UNKNOWN}
        self.row["installed"] = found["here"]
        if self.row.get("fit") != found["fit"]:
            self.row["fit"] = found["fit"]
            self.show_tags()
        detail, sizes = found["detail"] or {}, found["sizes"]
        self.sizes = sizes
        download, disk, base = self.data.install_sizes(sizes)
        if self.row["installed"]:
            download, disk = 0, sizes.get("installed") or self.row.get("size")
        self.text.set_text(detail.get("description") or "")
        self.text.set_visible(bool(detail.get("description")))
        self.facts.clear()
        if len(self.choices) > 1 and not self.row["installed"]:
            self.facts.add_row(km.Row("Source", "Debian's is lighter; Flathub's is newer and lives in a box of its own",
                                      value=self.data.source_label(self.row), on_activate=self.pick_source))
        licence = detail.get("license") or sizes.get("license") or ""
        for title, value in (("Download", self.data.size_text(download)), ("On the phone", self.data.size_text(disk)),
                             ("Version", sizes.get("version")),
                             ("Licence", "Proprietary" if licence.startswith("LicenseRef-proprietary") else licence)):
            if value:
                self.facts.add_row(km.Row(title, value=value))
        if base:
            name = self.data.runtime_name(sizes["runtime"])
            self.facts.add_row(km.Row("Brings a base", "%s%s, once for all apps that use it" % (name[:1].upper(), name[1:])))
        if fit.LONG[self.fits]:
            self.facts.add_row(km.Row("On this screen", fit.LONG[self.fits], icon="smartphone-symbolic", lines=5))
        self.facts.show_all()
        self.fill_more()
        self.follow()
        for shot in self.shots_box.get_children():      # read a second time, after an installation
            shot.destroy()
        self.shots.set_visible(False)
        if not self.row["installed"]:
            scale = self.get_scale_factor()
            for url in detail.get("shots") or ():
                self.store.later(lambda u=url: read_shot(self.data._try_fetch(u), SHOT_HEIGHT * scale), self.add_shot, turn)

    def fill_more(self):
        self.more.clear()
        if self.row["installed"]:
            if self.row.get("desktop"):
                app = os.path.basename(self.row["desktop"])[:-8]
                self.more.add_row(km.Row("App info", "Background, battery, what it may use", icon="dialog-information-symbolic",
                                         on_activate=lambda: spawn(["kite-settings", "apps/" + app])))
            if self.row.get("moved"):
                self.more.add_row(km.Row("Bring back to the phone", "Now on the memory card", icon="smartphone-symbolic",
                                         on_activate=lambda: self.store.bring_back(self.row)))
            elif self.row.get("source") == "debian" and (self.store.overview or {}).get("state") == "ready":
                self.more.add_row(km.Row("Move to the memory card", icon="media-flash-symbolic",
                                         on_activate=lambda: self.store.move_app(self.row)))
            self.more.add_row(km.Row("Uninstall", "Your files and its settings stay", icon="user-trash-symbolic",
                                     destructive=True, on_activate=self.uninstall, chevron=False))
        self.more.show_all()
        self.more.set_visible(self.row["installed"])

    def add_shot(self, pixbuf, turn):
        if turn != self.turn or self.get_parent() is None or not isinstance(pixbuf, GdkPixbuf.Pixbuf):
            return
        image = Gtk.Image.new_from_surface(Gdk.cairo_surface_create_from_pixbuf(pixbuf, self.get_scale_factor(), None))
        km.set_name(image, "Picture of %s" % self.name.get_text())
        self.shots_box.pack_start(image, False, False, 0)
        self.shots_box.show_all()
        self.shots.show()

    def pick_source(self):
        def pick(source):
            self.row = next(c for c in self.choices if (c.get("source") or "debian") == source)
            self.show_row()
            self.load()
        km.choose(self.store, "Source", [("debian", "Debian", "Lighter, looks like the rest of KiteOS"),
                                         ("flathub", "Flathub", "Often newer, in a box of its own")],
                  self.row.get("source") or "debian", pick)

    # -- doing
    def act(self):
        job = self.store.jobs.find(self.row["pkg"])
        if job is not None:
            self.store.jobs.drop(job)
        elif self.row.get("installed"):
            self.open()
        else:
            self.install()

    def open(self):
        info = None
        if self.row.get("desktop"):
            info = Gio.DesktopAppInfo.new_from_filename(self.row["desktop"])
        if info is None and self.row.get("source") == "flathub":
            info = Gio.DesktopAppInfo.new(self.row["pkg"] + ".desktop")
        if info is None:
            app = next((a for a in self.data.installed_apps() if a["pkg"] == self.row["pkg"]), None)
            info = Gio.DesktopAppInfo.new_from_filename(app["desktop"]) if app else None
        if info is None:
            self.store.snack("It has no window to open: it works for other apps")
            return
        try:
            from kiteshell import appscope
            context = appscope.launch_context(info)
        except Exception:                                       # not in a scope of its own then
            context = Gdk.Display.get_default().get_app_launch_context()
        try:
            info.launch([], context)
        except GLib.Error as e:
            self.store.snack("It did not start: %s" % e.message)

    def install(self):
        name = self.name.get_text()
        if offline():
            km.message(self.store, "You are offline", "Connect to Wi-Fi or mobile data, then install %s." % name)
            return
        download, need, _base = self.data.install_sizes(self.sizes)
        free = self.data.free_bytes("/")
        if self.data.space_short(need, free) and not km.confirm(
                self.store, "There may not be room", "%s needs about %s, and %s is free. KiteOS keeps 1 GB spare."
                % (name, self.data.size_text(need), self.data.size_text(free)), ok="Install anyway"):
            return
        if (download > 50e6 or not download) and costs() and not km.confirm(        # tapped before it was read, or nobody says
                self.store, "Use mobile data?", "%s downloads %s, and this connection costs money."
                % (name, self.data.size_text(download) or "an unknown amount"), ok="Download"):
            return
        flathub = self.row.get("source") == "flathub"
        steps = self.data.flatpak_install_steps(self.row) if flathub else \
            self.data.install_steps(self.row["pkg"], self.store.user, False, False)
        self.store.jobs.add(Job(self.row["pkg"], "Installing %s" % name, "%s is installed" % name,
                                "%s was not installed" % name, steps, self.row.get("icon")))

    def uninstall(self):
        row, name, data = self.row, self.name.get_text(), self.data
        if self.asking:
            return
        self.asking = True                              # tapped twice: one question

        def ask(removed):
            self.asking = False
            removed = removed if isinstance(removed, list) else []
            own = [p for p in removed if p.startswith("kite-")]
            if own:
                km.message(self.store, "%s stays" % name, "KiteOS needs it: with it would go %s." % ", ".join(own))
                return
            others = [p for p in removed if p != row["pkg"]]
            if km.confirm(self.store, "Uninstall %s?" % name, "Your files and its settings stay on the phone." + (
                    " With it go: %s." % ", ".join(others[:6]) if others else ""), ok="Uninstall", danger=True):
                steps = data.flatpak_remove_steps(row) if row.get("source") == "flathub" else \
                    [[data.KS, "remove", row["pkg"]]]
                self.store.jobs.add(Job(row["pkg"], "Uninstalling %s" % name, "%s is uninstalled" % name,
                                        "%s was not uninstalled" % name, steps, row.get("icon"),
                                        ping=row.get("installation") != "user"))
        if row.get("source") == "flathub":
            ask([])
        else:
            self.store.later(lambda: data.parse_simulated_removal(data.run(["apt-get", "-s", "remove", row["pkg"]],
                                                                           env=data.C_ENV)[1]), ask)


# ----------------------------------------------------------------- program --
class App(kiteui.Application):
    def __init__(self, data):
        super().__init__(application_id=data.APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.data, self.window, self.jobs = data, None, None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        kiteui.init(self.data.WM_CLASS)
        from kitemobile import look
        look.load()
        look.app_css(os.path.join(os.environ.get("KITE_MOBILE_SHARE", "/usr/share/kite/mobile"), "store.css"))
        self.jobs = Jobs(self.data, self, self.on_job)
        self.jobs.resume()

    def on_job(self, job):
        if self.window is not None:
            self.window.job_changed(job)
        if job.state in ("done", "failed") and (self.window is None or not self.window.is_active()):
            words = Gio.Notification.new(job.done if job.state == "done" else job.failed)
            if job.state != "done":
                words.set_body("Open App Centre to see why, or to try again.")
            words.set_icon(Gio.ThemedIcon.new("kite-apps"))
            self.send_notification("job-" + job.key.replace("/", "-"), words)

    def do_command_line(self, line):
        args = line.get_arguments()[1:]
        self.do_activate()
        if args[:1] == ["--page"] and len(args) == 2:
            self.window.show_tab(TABS.get(args[1], "home"))
        elif args[:1] == ["--app"] and len(args) == 2:
            self.window.open_app(args[1])
        elif args[:1] == ["--install-file"] and len(args) == 2:
            self.window.open_file(os.path.join(line.get_cwd() or "/", args[1]))
        return 0

    def do_activate(self):
        if self.window is None:
            self.window = Store(self.data, self)
            self.window.connect("destroy", lambda *_: setattr(self, "window", None))
        self.window.present()


def main(data, argv):
    GLib.set_prgname(data.WM_CLASS)
    app = App(data)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: app.quit() and False)
    return app.run(["kite-app-centre", *argv])

