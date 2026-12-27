"""What the browser remembers: history, bookmarks, what each site may do, and
the open tabs. One SQLite file, readable by its owner only.

Private tabs never get here: their code path has no Store at all.
"""
import html
import html.parser
import json
import os
import sqlite3
import time

HISTORY_DAYS = 180
DOWNLOADS = 200                 # so many are kept in the list; the files stay


class _Connection(sqlite3.Connection):
    """A full or worn disk must not stop anybody from reading a page: what cannot be written is said once and
    let be. Reading goes on as it can."""
    told = False

    def execute(self, sql, *args):
        try:
            return super().execute(sql, *args)
        except sqlite3.OperationalError as why:
            if sql.lstrip().upper().startswith(("SELECT", "PRAGMA")):
                raise
            if not _Connection.told:
                _Connection.told = True
                print("kite-browser: nothing can be remembered:", why, flush=True)
            return super().execute("SELECT 1 WHERE 0")


class Store:
    def __init__(self, folder):
        os.makedirs(folder, mode=0o700, exist_ok=True)
        os.chmod(folder, 0o700)
        self.folder = folder
        self._saved = {}                # what is written of each open tab, in short
        path = os.path.join(folder, "browser.db")
        try:
            self._open(path)
        except sqlite3.DatabaseError:                       # damaged: kept aside, never in the way
            os.replace(path, path + ".damaged")
            self._open(path)

    def _open(self, path):
        self.db = sqlite3.connect(path, isolation_level=None, factory=_Connection)
        os.chmod(path, 0o600)
        # One write per page would wake the flash: WAL with "normal" gathers them.
        self.db.executescript("""
            PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA secure_delete=ON; PRAGMA cache_size=-512;
            CREATE TABLE IF NOT EXISTS history(url TEXT PRIMARY KEY, title TEXT, at REAL, times INTEGER);
            CREATE INDEX IF NOT EXISTS history_at ON history(at);
            CREATE TABLE IF NOT EXISTS bookmarks(id INTEGER PRIMARY KEY, url TEXT, title TEXT, folder TEXT DEFAULT '', at REAL);
            CREATE TABLE IF NOT EXISTS sites(site TEXT, what TEXT, value TEXT, PRIMARY KEY(site, what));
            CREATE TABLE IF NOT EXISTS open_tabs(key INTEGER PRIMARY KEY, place INTEGER, seen REAL, front INTEGER, url TEXT, title TEXT, state BLOB,
                scroll TEXT, picture BLOB);
            CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS counts(day TEXT PRIMARY KEY, blocked INTEGER);
            CREATE TABLE IF NOT EXISTS downloads(id INTEGER PRIMARY KEY, at REAL, host TEXT, url TEXT, path TEXT, name TEXT, size INTEGER, state TEXT, why TEXT);
        """)

    # --- history -------------------------------------------------------------------
    def visited(self, url, title="", now=None):
        self.db.execute("INSERT INTO history VALUES(?,?,?,1) ON CONFLICT(url) DO UPDATE SET at=excluded.at, times=times+1, "
                        "title=CASE WHEN excluded.title='' THEN title ELSE excluded.title END", (url, title or "", now or time.time()))

    def titled(self, url, title):
        self.db.execute("UPDATE history SET title=? WHERE url=?", (title, url))

    def history(self, words="", limit=200):
        where, values = self._words(words)
        return self.db.execute("SELECT url, title, at FROM history %s ORDER BY at DESC LIMIT ?" % where, (*values, limit)).fetchall()

    @staticmethod
    def _words(words):
        parts = [w for w in words.split() if w][:6]
        if not parts:
            return "", ()
        clean = ["%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for w in parts]
        return ("WHERE " + " AND ".join("(url LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\')" for _ in clean),
                tuple(v for c in clean for v in (c, c)))

    def suggest(self, words, limit=6):
        """[(url, title, is a bookmark)] for the address bar, best first."""
        if not words.strip():
            return []
        where, values = self._words(words)
        found = self.db.execute(
            "SELECT url, title, 1, 1e12 FROM bookmarks %s UNION ALL SELECT url, title, 0, times * 1000000.0 / (1000000 + strftime('%%s','now') - at) "
            "FROM history %s ORDER BY 4 DESC LIMIT ?" % (where, where), (*values, *values, limit * 3)).fetchall()
        out, seen = [], set()
        for url, title, marked, _ in found:
            if url not in seen:
                seen.add(url)
                out.append((url, title, bool(marked)))
        return out[:limit]

    def often(self, limit=8):
        """Sites for the new tab page: one address for each site."""
        return self.db.execute(
            "SELECT url, title FROM (SELECT url, title, times, at, substr(url, 1, instr(substr(url, 9), '/') + 8) AS site, "
            "row_number() OVER (PARTITION BY substr(url, 1, instr(substr(url, 9), '/') + 8) ORDER BY times DESC) AS n FROM history) "
            "WHERE n = 1 ORDER BY times DESC, at DESC LIMIT ?", (limit,)).fetchall()

    def forget_history(self, since=0, url=None):
        if url:
            self.db.execute("DELETE FROM history WHERE url=?", (url,))
            self.gone()
        else:
            self.db.execute("DELETE FROM history WHERE at>=?", (since,))
            self.gone()

    def gone(self):
        """What was deleted is gone from the disk now, not when the log beside the database is next written over."""
        try:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        except sqlite3.OperationalError:
            pass                                            # (a full disk: the next one takes it along)

    def addresses_since(self, since):
        """Every address that was visited after SINCE."""
        return [url for url, in self.db.execute("SELECT url FROM history WHERE at>=?", (since,))]

    def tidy(self, now=None):
        self.db.execute("DELETE FROM history WHERE at<?", ((now or time.time()) - HISTORY_DAYS * 86400,))
        self.db.execute("DELETE FROM counts WHERE day<date('now','-40 days')")
        self.db.execute("DELETE FROM downloads WHERE at<? OR id NOT IN (SELECT id FROM downloads ORDER BY at DESC LIMIT ?)",
                        ((now or time.time()) - HISTORY_DAYS * 86400, DOWNLOADS))

    # --- downloads: what came from where. Two writes each, when it begins and when it ends -----------------------
    def download(self, ident, at, host, url, path, name, size, state, why):
        """Written down, or changed. Returns its number (None: a full disk)."""
        if ident is None:
            return self.db.execute("INSERT INTO downloads(at,host,url,path,name,size,state,why) VALUES(?,?,?,?,?,?,?,?)",
                                   (at, host, url, path, name, size, state, why)).lastrowid or None
        self.db.execute("UPDATE downloads SET at=?, host=?, url=?, path=?, name=?, size=?, state=?, why=? WHERE id=?",
                        (at, host, url, path, name, size, state, why, ident))
        return ident

    def downloads(self):
        return self.db.execute("SELECT id, at, host, url, path, name, size, state, why FROM downloads ORDER BY at DESC, id DESC LIMIT ?", (DOWNLOADS,)).fetchall()

    def forget_downloads(self, idents):
        self.db.executemany("DELETE FROM downloads WHERE id=?", [(ident,) for ident in idents])
        self.gone()

    # --- bookmarks -----------------------------------------------------------------
    def bookmarks(self):
        return self.db.execute("SELECT id, url, title, folder FROM bookmarks ORDER BY folder, at").fetchall()

    def is_bookmarked(self, url):
        return self.db.execute("SELECT 1 FROM bookmarks WHERE url=?", (url,)).fetchone() is not None

    def bookmark(self, url, title, folder=""):
        if not self.is_bookmarked(url):
            self.db.execute("INSERT INTO bookmarks(url,title,folder,at) VALUES(?,?,?,?)", (url, title or url, folder, time.time()))
            return True
        return False

    def unbookmark(self, url):
        self.db.execute("DELETE FROM bookmarks WHERE url=?", (url,))

    def import_bookmarks(self, text):
        """The HTML file every browser can export. Returns how many were new."""
        reader = _BookmarkFile()
        reader.feed(text)
        reader.close()
        self.db.execute("BEGIN")
        try:
            new = sum(self.bookmark(url, title, folder) for url, title, folder in reader.found)
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise
        return new

    def export_bookmarks(self):
        lines = ["<!DOCTYPE NETSCAPE-Bookmark-file-1>", '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
                 "<TITLE>Bookmarks</TITLE>", "<H1>Bookmarks</H1>", "<DL><p>"]
        last = ""
        for _, url, title, folder in self.bookmarks():
            if folder != last:
                if last:
                    lines.append("</DL><p>")
                lines += ["<DT><H3>%s</H3>" % html.escape(folder), "<DL><p>"]
                last = folder
            lines.append('<DT><A HREF="%s">%s</A>' % (html.escape(url, quote=True), html.escape(title)))
        return "\n".join(lines + (["</DL><p>"] if last else []) + ["</DL><p>", ""])

    # --- one site's settings, kept by its registrable name or host -----------------
    def site(self, site, what, default=None):
        row = self.db.execute("SELECT value FROM sites WHERE site=? AND what=?", (site, what)).fetchone()
        return json.loads(row[0]) if row else default

    def set_site(self, site, what, value):
        if value is None:
            self.db.execute("DELETE FROM sites WHERE site=? AND what=?", (site, what))
        else:
            self.db.execute("INSERT OR REPLACE INTO sites VALUES(?,?,?)", (site, what, json.dumps(value)))

    def forget_site(self, site):
        """What SITE and the hosts under it were allowed (not that it is to be forgotten, nor its Shields)."""
        self.db.execute("DELETE FROM sites WHERE what IN ('camera','microphone','place','notifications','zoom') AND (site=? OR site LIKE ? ESCAPE '\\')",
                        (site, "%." + site.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")))

    def sites_with(self, what):
        return {site: json.loads(value) for site, value in self.db.execute("SELECT site, value FROM sites WHERE what=?", (what,))}

    # --- settings and counts -------------------------------------------------------
    def get(self, name, default=None):
        row = self.db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, name, value):
        self.db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (name, json.dumps(value)))

    def count_blocked(self, number):
        self.db.execute("INSERT INTO counts VALUES(date('now'),?) ON CONFLICT(day) DO UPDATE SET blocked=blocked+excluded.blocked", (number,))

    def blocked(self, days=30):
        return self.db.execute("SELECT coalesce(sum(blocked),0) FROM counts WHERE day>date('now',?)", ("-%d days" % days,)).fetchone()[0]

    # --- the open tabs -------------------------------------------------------------
    def save_tabs(self, tabs):
        """tabs: [(key, url, title, state bytes, scroll and form text, seen, front, picture)]. Only what is
        different from the last time is written: a picture is 50 kB, and this runs after every page. All of it
        or, when that does not work, still what was there before."""
        now, large, small = {}, [], []
        for place, (key, url, title, state, scroll, seen, front, picture) in enumerate(tabs):
            content = (url, title, state, json.dumps(scroll), picture)
            now[key] = (hash(content), place, round(seen), int(front))
            before = self._saved.get(key)
            if before is None or before[0] != now[key][0]:
                large.append((key, place, seen, int(front), *content))
            elif before != now[key]:
                small.append((place, seen, int(front), key))
        gone = [(key,) for key in self._saved if key not in now]
        if not (large or small or gone):
            return
        self.db.execute("BEGIN")
        try:
            self.db.executemany("DELETE FROM open_tabs WHERE key=?", gone)
            self.db.executemany("INSERT OR REPLACE INTO open_tabs VALUES(?,?,?,?,?,?,?,?,?)", large)
            self.db.executemany("UPDATE open_tabs SET place=?, seen=?, front=? WHERE key=?", small)
            self.db.commit()
            self._saved = now
            if gone:
                self.gone()                                 # (a closed tab had its picture and form text here)
        except sqlite3.Error as why:
            self.db.rollback()
            print("kite-browser: the open tabs could not be written down:", why, flush=True)

    def tabs(self):
        """[(key, url, title, state, scroll and form text, seen, front, picture)] in their order."""
        rows = self.db.execute("SELECT key, url, title, state, scroll, seen, front, picture FROM open_tabs ORDER BY place").fetchall()
        self._saved = {row[0]: (None, None, None, None) for row in rows}           # (written anew the first time)
        return [(key, url, title, state, json.loads(scroll) if scroll else None, seen, bool(front), picture)
                for key, url, title, state, scroll, seen, front, picture in rows]

    def close(self):
        self.db.close()


class _BookmarkFile(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found, self.folders, self.pending = [], [], None
        self.url = self.words = None
        self.heading = False

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._done()
            url = dict(attrs).get("href") or ""
            # Only web pages: a "bookmarklet" is a script that would run in any page.
            if url.lower().startswith(("http://", "https://")) and len(url) < 4000:
                self.url, self.words = url, []
        elif tag == "h3":
            self.heading, self.words = True, []
        elif tag == "dl":
            self.folders.append(self.pending or "")
            self.pending = None

    def handle_data(self, data):
        if self.words is not None:
            self.words.append(data)

    def handle_endtag(self, tag):
        if tag == "h3" and self.heading:
            self.pending, self.heading, self.words = " ".join("".join(self.words or []).split())[:80], False, None
        elif tag == "a":
            self._done()
        elif tag == "dl" and self.folders:
            self.folders.pop()

    def _done(self):
        if self.url:
            title = " ".join("".join(self.words or []).split())[:300]
            self.found.append((self.url, title or self.url, " / ".join(f for f in self.folders if f)))
        self.url = self.words = None
