"""Start's file search: the "Files" section under apps and settings, like
Windows' Start (owner, 2026-12-20: "full indexing like Windows").

The files come from the indexer, LocalSearch 3.8 (Debian 13's
tracker-extract; its D-Bus name org.freedesktop.LocalSearch3), asked
through TinySPARQL (gir1.2-tsparql-3.0). What it indexes is set in
/usr/share/glib-2.0/schemas/60_kite-search.gschema.override and in
Settings > Search; kiteshell/indexer.py starts it and pauses it in
Battery saver.

Two questions per search, on a worker thread, never on the main loop:

    names     files and folders whose name holds every word typed
              (CONTAINS: "port" finds "Report.pdf"), newest first
    contents  files whose text or title holds words starting with what
              was typed (the indexer's full-text index), best first

merge() puts them together: name matches first (name starts with the
text, then a word of the name does, then anywhere), recent files higher,
then content matches. The person's text goes into the questions only as
bound values (TrackerSparqlStatement.bind_string), never into the SPARQL
text itself, so quotes, backslashes or braces cannot change the question.

Searcher waits until typing pauses (DEBOUNCE_MS), runs the question on a
thread and hands the answer to the main loop; an answer to older text
(the person typed on) is dropped.

No indexer (not installed, switched off in Settings, not started yet):
the backend answers None and Start shows no Files section. It never
starts the indexer itself (NameHasOwner first, no D-Bus auto-start).

No GTK at import: tested by tests/shell/test_start_filesearch.py.
"""
import datetime
import os
import re
import stat
import threading
import unicodedata

SERVICE = "org.freedesktop.LocalSearch3"
EXTRACT_SCHEMA = "org.freedesktop.Tracker3.Extract"
MINER_PATH = "/org/freedesktop/Tracker3/Miner/Files"
MINER_IFACE = "org.freedesktop.Tracker3.Miner"
MAX_SHOWN = 6             # files shown in Start (Windows shows about as many)
NAME_LIMIT = 40           # rows asked for, before ranking
CONTENT_LIMIT = 20
MAX_WORDS = 6             # words of the search that count (the rest is ignored)
DEBOUNCE_MS = 150
WEB_SEARCH = "https://search.brave.com/search?q="     # Brave is KiteOS's browser
RECENT_DAYS = (7, 31)     # "this week", "this month": higher in the list


# ---------------------------------------------------------------- words --
def fold(text):
    """Lower case without accents, as the indexer compares."""
    text = unicodedata.normalize("NFKD", text or "").casefold()
    return "".join(c for c in text if not unicodedata.combining(c))


def name_words(text):
    """The words a name must hold, lower case (spaces split them; nothing
    else is taken out: "q3-budget" is one word that must be in the name)."""
    return [w for w in (text or "").lower().split() if w][:MAX_WORDS]


def fts_expression(text):
    """What the full-text index is asked: the letters and digits of each
    word, space separated (all must match; each matches words that start
    with it). Quotes, '*', '-', brackets and FTS5 operators (OR, AND, NOT,
    NEAR) never get through: operators are case-sensitive and the words go
    in lower case. '' when nothing is left."""
    words = re.findall(r"\w+", fold(text))
    return " ".join(words[:MAX_WORDS])


# ------------------------------------------------------------ questions --
NAME_QUERY = """SELECT ?url ?name ?mtime (SAMPLE(?mime) AS ?type) WHERE {
  ?f a nfo:FileDataObject ; nfo:fileName ?name ; nie:url ?url .
  OPTIONAL { ?f nfo:fileLastModified ?mtime }
  OPTIONAL { ?ie nie:isStoredAs ?f ; nie:mimeType ?mime }
  %s
} GROUP BY ?url ?name ?mtime ORDER BY DESC(?mtime) LIMIT %d"""

CONTENT_QUERY = """SELECT ?url ?name ?mtime (SAMPLE(?mime) AS ?type) (MAX(fts:rank(?ie)) AS ?rank) WHERE {
  ?ie fts:match ~fts ; nie:isStoredAs ?f .
  ?f nie:url ?url ; nfo:fileName ?name .
  OPTIONAL { ?f nfo:fileLastModified ?mtime }
  OPTIONAL { ?ie nie:mimeType ?mime }
} GROUP BY ?url ?name ?mtime ORDER BY DESC(?rank) LIMIT %d"""

COUNT_QUERY = "SELECT (COUNT(DISTINCT ?f) AS ?n) WHERE { ?f a nfo:FileDataObject }"


def build_queries(text, contents=True):
    """[(kind, sparql, {parameter: value})] for TEXT: 'names' (when there
    is a word) and 'contents' (when a word has letters or digits, and
    CONTENTS: Settings > Search "Search inside files" is on). The
    SPARQL is made only of fixed text and parameter names (~w0, ~w1 ...,
    ~fts); TEXT itself is only ever in the values."""
    out = []
    words = name_words(text)
    if words:
        filters = " ".join("FILTER (CONTAINS(LCASE(?name), ~w%d))" % i for i in range(len(words)))
        out.append(("names", NAME_QUERY % (filters, NAME_LIMIT),
                    {"w%d" % i: w for i, w in enumerate(words)}))
    fts = fts_expression(text) if contents else ""
    if fts:
        out.append(("contents", CONTENT_QUERY % CONTENT_LIMIT, {"fts": fts}))
    return out


# -------------------------------------------------------------- ranking --
def parse_time(value):
    """Seconds since 1970 of an xsd:dateTime ("2026-12-20T11:42:31Z"), or
    None."""
    if not value:
        return None
    try:
        when = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.timestamp()


def path_of(url):
    """The local path of a file:// URL, None for anything else."""
    if not url or not url.startswith("file://"):
        return None
    from urllib.parse import unquote, urlsplit
    parts = urlsplit(url)
    if parts.netloc not in ("", "localhost"):
        return None
    return unquote(parts.path) or None


def name_tier(name, text):
    """0: the name starts with TEXT, 1: each word of TEXT starts a word of
    the name, 2: the words are elsewhere in it."""
    n, q = name.lower(), " ".join((text or "").lower().split())
    if n.startswith(q):
        return 0
    words = [w for w in re.split(r"[\W_]+", n) if w]
    if all(any(w.startswith(part) for w in words) for part in q.split()):
        return 1
    return 2


def age_tier(mtime, now):
    """0: changed this week, 1: this month, 2: before (or unknown)."""
    if mtime is None:
        return 2
    days = (now - mtime) / 86400.0
    if days < RECENT_DAYS[0]:
        return 0
    if days < RECENT_DAYS[1]:
        return 1
    return 2


def _natural(text):
    # every second part is a number (isdigit() also says so of "²", which is none)
    return [(0, int(p), "") if n % 2 else (1, 0, p) for n, p in enumerate(re.split(r"(\d+)", text.lower())) if p]


def row(url, name, mtime=None, type_=None):
    """A result as the backend gives it (rows from the questions)."""
    return {"url": url, "name": name, "mtime": parse_time(mtime) if isinstance(mtime, str) else mtime,
            "type": type_ or ""}


def merge(names, contents, text, now, limit=MAX_SHOWN):
    """The files to show, best first: [{"path", "name", "folder", "type",
    "mtime", "why"}] where why is "name" or "contents". A file found both
    ways counts as a name match. Only local files (file://)."""
    seen, ranked = set(), []
    for r in names:
        path = path_of(r["url"])
        if path is None or path in seen:
            continue
        seen.add(path)
        key = (0, name_tier(r["name"], text), age_tier(r["mtime"], now), -(r["mtime"] or 0), _natural(r["name"]))
        ranked.append((key, path, r, "name"))
    for i, r in enumerate(contents):
        path = path_of(r["url"])
        if path is None or path in seen:
            continue
        seen.add(path)
        ranked.append(((1, age_tier(r["mtime"], now), i), path, r, "contents"))
    ranked.sort(key=lambda item: item[0])
    out = []
    for _key, path, r, why in ranked[:limit]:
        out.append({"path": path, "name": r["name"] or os.path.basename(path),
                    "folder": os.path.dirname(path), "type": r["type"], "mtime": r["mtime"], "why": why})
    return out


def with_sizes(files):
    """FILES with how large each is ("size", bytes) and when it changed, from
    the disk; without those that are gone since they were indexed. On the
    worker thread: a network drive may take its time."""
    out = []
    for f in files:
        try:
            info = os.stat(f["path"])
        except FileNotFoundError:
            continue
        except OSError:
            out.append(f)
            continue
        out.append(dict(f, size=info.st_size, mtime=info.st_mtime, is_folder=stat.S_ISDIR(info.st_mode)))
    return out


def recent_files(path=None, most=300):
    """The files opened last, newest first, from the list every GTK app writes
    (recently-used.xbel): [(uri, name, {what wrote it: its name in small letters
    and its program})]. On a worker thread: the list may be long and a file of
    it on a network drive that does not answer."""
    from gi.repository import Gio, GLib
    book = GLib.BookmarkFile.new()
    try:
        book.load_from_file(path or os.path.join(GLib.get_user_data_dir(), "recently-used.xbel"))
    except GLib.Error:
        return []
    found = []
    for uri in book.get_uris():
        try:
            if uri.startswith("file://") and not book.get_is_private(uri):
                found.append((book.get_modified(uri), uri))
        except GLib.Error:
            continue
    out = []
    for _when, uri in sorted(found, key=lambda f: -f[0])[:most]:
        place = Gio.File.new_for_uri(uri)
        if not place.get_path() or not os.path.exists(place.get_path()):
            continue
        by = set()
        for name in book.get_applications(uri):
            by.add(name.casefold())
            try:
                words = (book.get_app_info(uri, name)[-3] or "").strip("'\"").split()      # (command, times, when)
            except GLib.Error:
                words = []
            if words:
                by.add(os.path.basename(words[0]))
        out.append((uri, place.get_basename(), by))
    return out


def recent_of(files, name, program, most):
    """The first MOST of recent_files that the app NAME, or its PROGRAM, wrote there: [(uri, name)]."""
    wanted = {name.casefold(), os.path.basename(program or "")} - {""}
    return [(uri, title) for uri, title, by in files if by & wanted][:most]


def size_text(n):
    """A size as Files writes it: 942 B, 1.5 KB, 12 MB; "" when unknown."""
    if n is None:
        return ""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return "%d B" % n if unit == "B" else "%.1f %s" % (n, unit) if n < 9.95 else "%d %s" % (round(n), unit)
        n /= 1000.0


def folder_label(folder, home=None):
    """Where a file is, for its second line: "~/Documents/Projects/" in the
    home folder (owner's picture, 2026-12-25), the full path outside it."""
    home = os.path.normpath(home or os.path.expanduser("~"))
    folder = os.path.normpath(folder or "/")
    if folder == home:
        return "~/"
    if folder.startswith(home + os.sep):
        return "~" + folder[len(home):] + "/"
    return folder if folder == "/" else folder + "/"


def files_state(found, found_for, query):
    """'none': no indexer (no Files section); 'fresh': FOUND answers QUERY;
    'stale': FOUND answers older text (FOUND_FOR) and the answer for QUERY
    has not come yet. Stale files stay on show, greyed, so the section does
    not blink on every key, but Enter and the arrows never reach them."""
    if found is None:
        return "none"
    return "fresh" if (found_for or "").strip() == (query or "").strip() else "stale"


def web_search_url(text):
    """Brave Search for TEXT (Start's last row)."""
    from urllib.parse import quote
    return WEB_SEARCH + quote((text or "").strip(), safe="")


# ------------------------------------------------------------- the asker --
class Searcher:
    """Ask BACKEND(text, cancel) -> list or None on a thread when typing has
    paused for DELAY ms; DELIVER(text, results) on the main loop, only for
    the newest text. The GLib calls can be given (tests run them by hand)."""

    def __init__(self, backend, deliver, delay=DEBOUNCE_MS, timeout_add=None, source_remove=None,
                 idle_add=None, start_thread=None):
        if timeout_add is None or source_remove is None or idle_add is None:
            from gi.repository import GLib
            timeout_add = timeout_add or GLib.timeout_add
            source_remove = source_remove or GLib.source_remove
            idle_add = idle_add or GLib.idle_add
        self.backend = backend
        self.deliver = deliver
        self.delay = delay
        self.timeout_add = timeout_add
        self.source_remove = source_remove
        self.idle_add = idle_add
        self.start_thread = start_thread or self._thread
        self.generation = 0
        self.timer = 0
        self.cancel_event = None

    @staticmethod
    def _thread(work, *args):
        threading.Thread(target=work, args=args, daemon=True, name="kite-start-files").start()

    def request(self, text):
        """The search box now says TEXT."""
        self.stop()
        if not (text or "").strip():
            self.deliver(text, None)
            return
        gen = self.generation
        self.timer = self.timeout_add(self.delay, self._fire, gen, text)

    def stop(self):
        """Forget what was asked: a pending wait ends, a running question's
        answer is dropped."""
        self.generation += 1
        if self.timer:
            self.source_remove(self.timer)
            self.timer = 0
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.cancel_event = None

    def _fire(self, gen, text):
        self.timer = 0
        if gen != self.generation:
            return False
        self.cancel_event = threading.Event()
        self.start_thread(self._work, gen, text, self.cancel_event)
        return False

    def _work(self, gen, text, cancel):
        try:
            results = self.backend(text, cancel)
        except Exception as e:                    # noqa: BLE001 - Start goes on without files
            print("kiteshell.filesearch: %s: %s" % (type(e).__name__, e), flush=True)
            results = None
        if not cancel.is_set():
            self.idle_add(self._done, gen, text, results)

    def _done(self, gen, text, results):
        if gen == self.generation:
            self.deliver(text, results)
        return False


class TrackerBackend:
    """Asks the running indexer; None when it is not running (it is never
    started from here). One connection, made on first use on the worker
    thread and kept; dropped when a question fails, so a restarted indexer
    is found again."""

    def __init__(self, service=SERVICE, follow_settings=True):
        self.service = service
        self.conn = None
        self.lock = threading.Lock()
        # "Search inside files" (max-bytes > 0). Off, text the indexer read
        # before is not searched either (it stays in the index until Settings
        # > Search's Rebuild). Followed through GSettings' changed signal,
        # read on the main loop; the worker thread only reads this bool.
        self.contents = True
        self.extract = None
        if follow_settings:
            self.follow_extract()

    def follow_extract(self):
        try:
            from gi.repository import Gio
            source = Gio.SettingsSchemaSource.get_default()
            if source is None or source.lookup(EXTRACT_SCHEMA, True) is None:
                return
            self.extract = Gio.Settings.new(EXTRACT_SCHEMA)
            self.extract.connect("changed::max-bytes", lambda *_: self.read_extract())
            self.read_extract()
        except Exception as e:                    # noqa: BLE001 - contents stay on
            print("kiteshell.filesearch: %s" % e, flush=True)

    def read_extract(self):
        self.contents = self.extract.get_int("max-bytes") > 0

    def running(self):
        from gi.repository import Gio, GLib
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                  "NameHasOwner", GLib.Variant("(s)", (self.service,)), GLib.VariantType("(b)"),
                                  Gio.DBusCallFlags.NONE, 2000, None)
            return bool(reply.unpack()[0])
        except GLib.Error:
            return False

    def connection(self):
        if self.conn is None:
            import gi
            gi.require_version("Tsparql", "3.0")
            from gi.repository import Tsparql
            self.conn = Tsparql.SparqlConnection.bus_new(self.service, None, None)
        return self.conn

    def ask(self, sparql, bindings, cancel):
        statement = self.connection().query_statement(sparql, None)
        for key, value in bindings.items():
            statement.bind_string(key, value)
        cursor = statement.execute(None)
        rows = []
        try:
            while cursor.next(None):
                if cancel is not None and cancel.is_set():
                    break
                rows.append([cursor.get_string(i)[0] for i in range(cursor.get_n_columns())])
        finally:
            cursor.close()
        return rows

    def __call__(self, text, cancel=None):
        import time
        if not self.running():
            return None
        found = {"names": [], "contents": []}
        with self.lock:
            try:
                for kind, sparql, bindings in build_queries(text, self.contents):
                    if cancel is not None and cancel.is_set():
                        return None
                    found[kind] = [row(r[0], r[1], r[2], r[3]) for r in self.ask(sparql, bindings, cancel)]
            except Exception:
                self.conn = None
                raise
        return with_sizes(merge(found["names"], found["contents"], text, time.time()))

    def count(self):
        """How many files and folders are in the index (Settings > Search);
        None when the indexer is not running."""
        if not self.running():
            return None
        with self.lock:
            try:
                rows = self.ask(COUNT_QUERY, {}, None)
            except Exception:
                self.conn = None
                raise
        try:
            return int(rows[0][0]) if rows else 0
        except (TypeError, ValueError):
            return None
