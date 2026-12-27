"""Calls and texts, in one SQLite file only the owner can read
(~/.local/share/kite/calls/phone.db). The service and the screens open it side by
side (WAL); whoever changes something says so over org.kiteos.Calls1.

A text is written and synced to the flash before the modem is told to forget it.
What is deleted can be undone for a while: it is marked first, and wiped (secure
delete) by purge()."""
import os
import sqlite3
import time

from . import conf, numbers, texts

VERSION = 1
UNDO = 3600                     # what was deleted longer ago than this is wiped
SCHEMA = """
CREATE TABLE threads (
    id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, number TEXT NOT NULL, draft TEXT NOT NULL DEFAULT '',
    last INTEGER NOT NULL DEFAULT 0, snippet TEXT NOT NULL DEFAULT '', unread INTEGER NOT NULL DEFAULT 0,
    muted INTEGER NOT NULL DEFAULT 0);
CREATE INDEX threads_last ON threads(last DESC);
CREATE TABLE texts (
    id INTEGER PRIMARY KEY, thread INTEGER NOT NULL REFERENCES threads(id), out INTEGER NOT NULL, text TEXT NOT NULL,
    time INTEGER NOT NULL, sent INTEGER, state TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 1, reason TEXT,
    modem TEXT, deleted INTEGER);
CREATE INDEX texts_thread ON texts(thread, time DESC, id DESC) WHERE deleted IS NULL;
CREATE INDEX texts_unread ON texts(thread) WHERE read = 0 AND deleted IS NULL;
CREATE INDEX texts_open ON texts(state) WHERE state IN ('waiting', 'sending', 'part');
CREATE INDEX texts_modem ON texts(modem) WHERE modem IS NOT NULL;
CREATE INDEX texts_deleted ON texts(deleted) WHERE deleted IS NOT NULL;
CREATE VIRTUAL TABLE words USING fts5(text, content='texts', content_rowid='id', tokenize="unicode61 remove_diacritics 2",
    prefix='2 3');
CREATE TRIGGER texts_in AFTER INSERT ON texts BEGIN INSERT INTO words(rowid, text) VALUES (new.id, new.text); END;
CREATE TRIGGER texts_gone AFTER DELETE ON texts BEGIN
    INSERT INTO words(words, rowid, text) VALUES ('delete', old.id, old.text); END;
CREATE TRIGGER texts_new AFTER UPDATE OF text ON texts BEGIN
    INSERT INTO words(words, rowid, text) VALUES ('delete', old.id, old.text);
    INSERT INTO words(rowid, text) VALUES (new.id, new.text); END;
CREATE TABLE calls (
    id INTEGER PRIMARY KEY, key TEXT NOT NULL, number TEXT NOT NULL, incoming INTEGER NOT NULL, start INTEGER NOT NULL,
    answered INTEGER, ended INTEGER, result TEXT NOT NULL, seen INTEGER NOT NULL DEFAULT 1, reason TEXT, deleted INTEGER);
CREATE INDEX calls_start ON calls(start DESC) WHERE deleted IS NULL;
CREATE INDEX calls_key ON calls(key, start DESC);
CREATE INDEX calls_unseen ON calls(start) WHERE seen = 0 AND deleted IS NULL;
CREATE TABLE blocked (key TEXT PRIMARY KEY, number TEXT NOT NULL, since INTEGER NOT NULL);
CREATE TABLE reminders (id INTEGER PRIMARY KEY, number TEXT NOT NULL, due INTEGER NOT NULL);
"""
# a text: in, part (more of it to come); waiting, sending, sent, delivered, failed
# a call: live (going on now), answered, missed, declined, blocked, out (answered), noanswer, failed


def path():
    return os.environ.get("KITE_PHONE_DB") or os.path.join(conf.data_dir(), "phone.db")


def now_ms():
    return int(time.time() * 1000)


def busy(error):
    """Another program is writing: wait a moment, there is room."""
    return (getattr(error, "sqlite_errorname", "") or "").startswith(("SQLITE_BUSY", "SQLITE_LOCKED"))


class Store:
    """PATIENCE: seconds it waits while another program writes. The service must ring
    meanwhile and has little."""

    def __init__(self, file=None, region=numbers.DEFAULT, patience=10):
        self.file, self.region, self.patience = file or path(), region, patience
        self.db = None
        self.broken = None              # where a file that could not be read was put
        self.kept, self.unsaved, self.last_unsaved = {}, [], 1 << 30        # calls the disk had no room for
        self.temporary = False          # the file cannot be opened: kept in memory, for now
        self.open()

    def open(self):
        """A full disk must not keep the phone from ringing: without the file it
        works from memory, says so (temporary), and recover() tries again."""
        try:
            self._try()
        except (sqlite3.Error, OSError, RuntimeError):
            self.close()
            self.temporary = True
            self._open(":memory:")

    def recover(self):
        """The file after all? The calls of the time without it go into it."""
        memory, self.db = self.db, None
        try:
            self._try()
        except (sqlite3.Error, OSError, RuntimeError):
            self.close()
            self.db = memory
            return False
        rows = memory.execute("SELECT key, number, incoming, start, answered, ended, result, seen, reason FROM calls").fetchall()
        with self:
            self.db.executemany("INSERT INTO calls(key, number, incoming, start, answered, ended, result, seen, reason) "
                                "VALUES (?,?,?,?,?,?,?,?,?)", [tuple(r) for r in rows if r["result"] != "live"])
        memory.close()
        self.temporary = False
        return True

    def _try(self):
        old = os.umask(0o077)
        try:
            for attempt in range(2):
                try:
                    self._open()
                    return
                except sqlite3.OperationalError:
                    raise
                except sqlite3.DatabaseError:       # not a database any more: put it aside, never lose what comes now
                    if attempt:
                        raise
                    self.close()
                    self.broken = "%s.broken-%d" % (self.file, time.time())
                    os.replace(self.file, self.broken)
                    for end in ("-wal", "-shm"):
                        if os.path.exists(self.file + end):
                            os.replace(self.file + end, self.broken + end)
        finally:
            os.umask(old)

    def damaged(self):
        """Something could not be read. If the file itself is broken, it is put aside and a
        new one begun, as at the start. -> True when that was so"""
        if self.temporary:
            return False
        try:
            found = self.db.execute("PRAGMA quick_check(1)").fetchone()[0]
            for table in ("threads", "texts", "calls", "blocked", "reminders"):
                self.db.execute("SELECT 1 FROM %s LIMIT 1" % table).fetchone()
        except sqlite3.OperationalError as e:
            found = "" if "no such" in str(e) else "ok"         # a full disk or a lock is no damage
        except sqlite3.DatabaseError:
            found = ""
        if found == "ok":
            return False
        self.close()
        self.broken = "%s.broken-%d" % (self.file, time.time())
        try:
            for end in ("", "-wal", "-shm"):
                if os.path.exists(self.file + end):
                    os.replace(self.file + end, self.broken + end)
        except OSError:
            pass
        self.open()
        return True

    def replaced(self):
        """The file is not the one we have open: the service has put that aside."""
        try:
            return not self.temporary and os.stat(self.file).st_ino != self.inode
        except OSError:
            return False

    def _open(self, file=None):
        db = self.db = sqlite3.connect(file or self.file, timeout=self.patience, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode = WAL")
        db.execute("PRAGMA synchronous = FULL")         # a text the modem has forgotten must survive a flat battery
        db.execute("PRAGMA secure_delete = ON")
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA cache_size = -2048")
        with self:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                for statement in _statements(SCHEMA):
                    db.execute(statement)
                db.execute("PRAGMA user_version = %d" % VERSION)
            elif version > VERSION:
                raise RuntimeError("phone.db is from a newer KiteOS (%d)" % version)
        self.inode = os.stat(self.file).st_ino if file is None else 0

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    # `with store:` is one change: all of it or nothing
    def __enter__(self):
        self.db.execute("BEGIN IMMEDIATE")
        return self

    def __exit__(self, kind, *_):
        if not kind:
            try:
                self.db.execute("COMMIT")
                return False
            except sqlite3.Error:
                self._roll_back()
                raise
        self._roll_back()
        return False

    def _roll_back(self):
        try:
            self.db.execute("ROLLBACK")
        except sqlite3.Error:                       # SQLite has done it itself after an error of the disk
            pass

    def key(self, number):
        return numbers.canonical(number, self.region)

    def _one(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def _all(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    # ---------------------------------------------------- conversations --
    def thread(self, number, make=True):
        """The id of the conversation with NUMBER."""
        key = self.key(number)
        row = self._one("SELECT id FROM threads WHERE key = ?", key)
        if row is None and key and numbers.is_number(number) and not key.startswith("+") and len(key) >= numbers.TAIL:
            tail = key[-numbers.TAIL:]          # the same number with a country is there already
            row = self._one("SELECT id FROM threads WHERE key LIKE ? AND substr(key, 1, 1) = '+'", "%" + tail)
        if row is not None:
            return row["id"]
        if not make:
            return None
        return self.db.execute("INSERT INTO threads(key, number) VALUES (?, ?)", (key, number)).lastrowid

    def thread_row(self, thread):
        return self._one("SELECT * FROM threads WHERE id = ?", thread)

    def threads(self, limit=60, before=None):
        """The conversations with something in them, the newest first."""
        return self._all("SELECT * FROM threads WHERE last > 0 AND last < ? ORDER BY last DESC, id DESC LIMIT ?",
                         before if before is not None else 1 << 62, limit)

    def _refresh(self, thread):
        """What the list shows of a conversation, after a change in it."""
        last = self._one("SELECT out, text, time FROM texts WHERE thread = ? AND deleted IS NULL "
                         "ORDER BY time DESC, id DESC LIMIT 1", thread)
        unread = self._one("SELECT count(*) FROM texts WHERE thread = ? AND read = 0 AND deleted IS NULL", thread)[0]
        row = self.thread_row(thread)
        when = max(last["time"] if last else 0, row["last"] if row["draft"] and not last else 0)
        words = ("You: " if last["out"] else "") + texts.one_line(last["text"]) if last else ""
        self.db.execute("UPDATE threads SET last = ?, snippet = ?, unread = ? WHERE id = ?", (when, words, unread, thread))

    def set_draft(self, thread, draft):
        """-> True when it was another"""
        row = self.thread_row(thread)
        if row is None or row["draft"] == draft:
            return False
        with self:
            row = self.thread_row(thread)
            if row is not None and row["draft"] != draft:
                self.db.execute("UPDATE threads SET draft = ?, last = CASE WHEN last = 0 AND ? <> '' THEN ? ELSE last END "
                                "WHERE id = ?", (draft, draft, now_ms(), thread))
                if not draft:
                    self._refresh(thread)
        return True

    # ------------------------------------------------------------- texts --
    def add_in(self, number, text, sent=None, modem=None, state="in", read=False, now=None):
        """A text that came. MODEM is its name at the modem: the same one twice
        (the service started anew before the modem had forgotten it) is kept
        once. -> (id, thread, new)"""
        now = now_ms() if now is None else now
        with self:
            if modem:
                old = self._one("SELECT id, thread, state, text FROM texts WHERE modem = ?", modem)
                if old is not None and old["state"] != "part" and old["text"] != text:
                    old = None              # a name given out again: another text, not that one
                if old is not None:
                    if old["state"] == "part" and state == "in":
                        self.db.execute("UPDATE texts SET text = ?, state = 'in', time = ? WHERE id = ?", (text, now, old["id"]))
                        self._refresh(old["thread"])
                        return old["id"], old["thread"], True
                    return old["id"], old["thread"], False
            thread = self.thread(number)
            row = self.db.execute("INSERT INTO texts(thread, out, text, time, sent, state, read, modem) VALUES (?, 0, ?, ?, ?, ?, ?, ?)",
                                  (thread, text, now, sent, state, int(read), modem)).lastrowid
            self._refresh(thread)
        return row, thread, True

    def seen_before(self, number, text, sent, modem_run):
        """The text was stored from an earlier run of the modem's service, which
        may still have it (its names are given out anew each time)."""
        row = self._one("SELECT t.id FROM texts t JOIN threads h ON h.id = t.thread WHERE t.out = 0 AND t.modem IS NOT NULL "
                        "AND t.modem NOT LIKE ? AND t.sent IS ? AND t.text = ? AND h.key = ?",
                        modem_run + "|%", sent, text, self.key(number))
        return row["id"] if row else None

    def part_of(self, number, sent, modem_run):
        """The line that stands for a long text of which a part was missing, from an earlier
        run of the modem's service; now the whole one is here."""
        row = self._one("SELECT t.id FROM texts t JOIN threads h ON h.id = t.thread WHERE t.state = 'part' AND t.sent IS NOT NULL "
                        "AND t.modem NOT LIKE ? AND t.sent = ? AND h.key = ?", modem_run + "|%", sent, self.key(number))
        return row["id"] if row else None

    def forgotten(self, text_id):
        """The modem no longer has this text."""
        with self:
            self.db.execute("UPDATE texts SET modem = NULL WHERE id = ? AND state <> 'part'", (text_id,))

    def rename(self, text_id, modem):
        with self:
            self.db.execute("UPDATE texts SET modem = ? WHERE id = ?", (modem, text_id))

    def add_out(self, number, text, now=None):
        with self:
            thread = self.thread(number)
            row = self.db.execute("INSERT INTO texts(thread, out, text, time, state) VALUES (?, 1, ?, ?, 'waiting')",
                                  (thread, text, now_ms() if now is None else now)).lastrowid
            self.db.execute("UPDATE threads SET draft = '' WHERE id = ?", (thread,))
            self._refresh(thread)
        return row, thread

    def set_state(self, text_id, state, reason=None):
        with self:
            self.db.execute("UPDATE texts SET state = ?, reason = ? WHERE id = ?", (state, reason, text_id))

    def text(self, text_id):
        return self._one("SELECT t.*, h.number AS number, h.key AS key FROM texts t JOIN threads h ON h.id = t.thread "
                         "WHERE t.id = ?", text_id)

    def waiting(self):
        """Texts to send, the oldest first."""
        return self._all("SELECT t.id, t.text, h.number AS number FROM texts t JOIN threads h ON h.id = t.thread "
                         "WHERE t.state = 'waiting' AND t.deleted IS NULL ORDER BY t.id")

    def interrupted(self):
        """The service ended while these were on their way: whether they went is
        not known, so they are not sent twice by themselves."""
        with self:
            self.db.execute("UPDATE texts SET state = 'failed', reason = 'interrupted' WHERE state = 'sending'")

    def texts(self, thread, limit=60, before=None):
        """The newest LIMIT texts (older than the row BEFORE = (time, id)), oldest first."""
        when, last = before or (1 << 62, 1 << 62)
        rows = self._all("SELECT * FROM texts WHERE thread = ? AND deleted IS NULL AND (time < ? OR (time = ? AND id < ?)) "
                         "ORDER BY time DESC, id DESC LIMIT ?", thread, when, when, last, limit)
        return rows[::-1]

    def around(self, text_id, limit=60):
        """As texts(), so that TEXT_ID is among them (a search result)."""
        row = self.text(text_id)
        newer = self._one("SELECT count(*) FROM texts WHERE thread = ? AND deleted IS NULL AND (time > ? OR (time = ? AND id > ?))",
                          row["thread"], row["time"], row["time"], text_id)[0]
        return self.texts(row["thread"], newer + limit)

    def mark_read(self, thread):
        with self:
            changed = self.db.execute("UPDATE texts SET read = 1 WHERE thread = ? AND read = 0", (thread,)).rowcount
            self.db.execute("UPDATE threads SET unread = 0 WHERE id = ?", (thread,))
        return changed

    def mark_unread(self, thread):
        with self:
            self.db.execute("UPDATE texts SET read = 0 WHERE id = (SELECT id FROM texts WHERE thread = ? AND out = 0 AND "
                            "deleted IS NULL ORDER BY time DESC, id DESC LIMIT 1)", (thread,))
            self._refresh(thread)

    def has_come(self, thread):
        """Is there a text of the other side in it, that could be unread?"""
        return self._one("SELECT 1 FROM texts WHERE thread = ? AND out = 0 AND deleted IS NULL LIMIT 1", thread) is not None

    def unread(self):
        return self._one("SELECT coalesce(sum(unread), 0) FROM threads")[0]

    # -- from an old phone (oldphone.py)
    def bring(self, texts_, calls, told=lambda done: True, batch=400):
        """Many at once, in small steps: a call that comes meanwhile has to be written, too. What is here already stays
        as it is, by its number, time and words; one that was deleted comes back. TOLD(how many are done) -> False:
        stop here. -> (ids of the new texts, ids of the new calls)"""
        new_texts, new_calls, threads, done = [], [], {}, 0
        for at in range(0, len(texts_), batch):
            with self:
                touched = set()
                for one in texts_[at:at + batch]:
                    thread = threads.get(one.number) or threads.setdefault(one.number, self.thread(one.number))
                    old = self._one("SELECT id, deleted FROM texts WHERE thread = ? AND time = ? AND out = ? AND text = ? "
                                    "ORDER BY deleted IS NOT NULL", thread, one.time, one.out, one.text)
                    if old is None:
                        new_texts.append(self.db.execute("INSERT INTO texts(thread, out, text, time, sent, state, read) VALUES (?, ?, ?, ?, ?, ?, 1)",
                                                         (thread, one.out, one.text, one.time, one.time, one.state)).lastrowid)
                        touched.add(thread)
                    elif old["deleted"] is not None:
                        self.db.execute("UPDATE texts SET deleted = NULL WHERE id = ?", (old["id"],))
                        new_texts.append(old["id"])
                        touched.add(thread)
                for thread in touched:
                    self._refresh(thread)
            done += len(texts_[at:at + batch])
            if not told(done):
                return new_texts, new_calls
        for at in range(0, len(calls), batch):
            with self:
                for one in calls[at:at + batch]:
                    key = self.key(one.number)
                    old = self._one("SELECT id, deleted FROM calls WHERE key = ? AND start = ? AND incoming = ? ORDER BY deleted IS NOT NULL",
                                    key, one.start, one.incoming)
                    if old is None:
                        new_calls.append(self.db.execute(
                            "INSERT INTO calls(key, number, incoming, start, answered, ended, result, seen) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                            (key, one.number, one.incoming, one.start, one.answered, one.ended, one.result)).lastrowid)
                    elif old["deleted"] is not None:
                        self.db.execute("UPDATE calls SET deleted = NULL WHERE id = ?", (old["id"],))
                        new_calls.append(old["id"])
            done += len(calls[at:at + batch])
            if not told(done):
                break
        return new_texts, new_calls

    def delete_texts(self, ids, now=None):
        """Undo: put_back(ids)."""
        self._mark(ids, now_ms() if now is None else now)

    def put_back(self, ids):
        self._mark(ids, None)

    def _mark(self, ids, value):
        with self:
            found = set()
            for one in ids:
                row = self._one("SELECT thread FROM texts WHERE id = ?", one)
                if row:
                    found.add(row["thread"])
                    self.db.execute("UPDATE texts SET deleted = ? WHERE id = ?", (value, one))
            for thread in found:
                self._refresh(thread)

    def delete_thread(self, thread):
        """-> the ids for put_back."""
        ids = [r["id"] for r in self._all("SELECT id FROM texts WHERE thread = ? AND deleted IS NULL", thread)]
        with self:
            self.db.execute("UPDATE texts SET deleted = ? WHERE thread = ? AND deleted IS NULL", (now_ms(), thread))
            self.db.execute("UPDATE threads SET draft = '' WHERE id = ?", (thread,))
            self._refresh(thread)
        return ids

    def purge(self, older=UNDO):
        """Wipe what was deleted longer ago than OLDER seconds."""
        limit = now_ms() - older * 1000
        with self:
            gone = self.db.execute("DELETE FROM texts WHERE deleted IS NOT NULL AND deleted <= ?", (limit,)).rowcount
            gone += self.db.execute("DELETE FROM calls WHERE deleted IS NOT NULL AND deleted <= ?", (limit,)).rowcount
            self.db.execute("DELETE FROM threads WHERE last = 0 AND draft = '' AND NOT EXISTS "
                            "(SELECT 1 FROM texts WHERE thread = threads.id)")
            if gone:                            # or the deleted words stay readable in the index's old pages
                self.db.execute("INSERT INTO words(words) VALUES ('optimize')")
        if gone:
            self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return gone

    def has_deleted(self):
        return self._one("SELECT 1 FROM texts WHERE deleted IS NOT NULL UNION ALL SELECT 1 FROM calls WHERE deleted IS NOT NULL LIMIT 1") is not None

    def search(self, query, limit=50):
        """Texts with all words of QUERY (each may be the start of one), the newest first."""
        wanted = " ".join('"%s"*' % w.replace('"', "") for w in query.split() if any(c.isalnum() for c in w))
        if not wanted:
            return []
        return self._all("SELECT t.*, h.number AS number FROM texts t JOIN threads h ON h.id = t.thread WHERE t.id IN "
                         "(SELECT rowid FROM words WHERE words MATCH ? ORDER BY rowid DESC LIMIT ?) AND t.deleted IS NULL "
                         "ORDER BY t.time DESC", wanted, limit)

    # ------------------------------------------------------------- calls --
    # A phone rings whatever its disk says: what cannot be written about a call is
    # kept in `unsaved` and written later (save_calls).
    def _soft(self, change, sql, *args):
        """Write a change of a call. -> the new row's id, None when it could not be written"""
        try:
            with self:
                return self.db.execute(sql, args).lastrowid or 0
        except sqlite3.Error:
            self.unsaved.append((change, sql, args))
            return None

    def begin_call(self, number, incoming, now=None):
        """Written as it starts, so that no end of the service can lose it."""
        now = now_ms() if now is None else now
        row = {"key": self.key(number), "number": number, "incoming": int(incoming), "start": now, "answered": None, "ended": None,
               "result": "live", "seen": 1, "reason": None}
        found = self._soft(None, "INSERT INTO calls(key, number, incoming, start, result) VALUES (?, ?, ?, ?, 'live')",
                           row["key"], number, int(incoming), now)
        if found is None:
            self.unsaved.pop()
            self.last_unsaved += 1
            found = row["id"] = self.last_unsaved
            self.kept[found] = row
        return found

    def save_calls(self):
        """There is room again: what was only kept in memory."""
        kept, self.kept = self.kept, {}
        changes, self.unsaved = self.unsaved, []
        for call, row in kept.items():
            if row["result"] == "live":
                self.kept[call] = row
                continue
            self._soft(call, "INSERT INTO calls(key, number, incoming, start, answered, ended, result, seen, reason) VALUES (?,?,?,?,?,?,?,?,?)",
                       *[row[k] for k in ("key", "number", "incoming", "start", "answered", "ended", "result", "seen", "reason")])
        for change, sql, args in changes:
            self._soft(change, sql, *args)
        return not self.unsaved

    def answer_call(self, call, now=None):
        now = now_ms() if now is None else now
        if call in self.kept:
            self.kept[call]["answered"] = self.kept[call]["answered"] or now
        else:
            self._soft(call, "UPDATE calls SET answered = coalesce(answered, ?) WHERE id = ?", now, call)

    def number_call(self, call, number):
        """The number came later than the ringing."""
        if call in self.kept:
            self.kept[call].update(number=number, key=self.key(number))
        else:
            self._soft(call, "UPDATE calls SET number = ?, key = ? WHERE id = ?", number, self.key(number), call)

    def end_call(self, call, result, reason=None, now=None):
        now, seen = now_ms() if now is None else now, int(result != "missed")
        if call in self.kept:
            self.kept[call].update(ended=now, result=result, reason=reason, seen=seen)
        else:
            self._soft(call, "UPDATE calls SET ended = ?, result = ?, reason = ?, seen = ? WHERE id = ?", now, result, reason, seen, call)

    def live_calls(self):
        return self._all("SELECT * FROM calls WHERE result = 'live' ORDER BY id")

    def close_calls(self, but=()):
        """Calls the service did not see the end of. -> the missed ones among them"""
        missed = []
        for row in self.live_calls():
            if row["id"] not in but:
                result = "answered" if row["answered"] and row["incoming"] else "missed" if row["incoming"] else \
                    "out" if row["answered"] else "failed"
                self.end_call(row["id"], result, "interrupted")
                missed += [row["id"]] if result == "missed" else []
        return missed

    def call(self, call):
        return self.kept.get(call) or self._one("SELECT * FROM calls WHERE id = ?", call)

    def calls(self, limit=60, before=None, missed=False, key=None):
        sql = "SELECT * FROM calls WHERE deleted IS NULL AND result <> 'live' AND start < ?"
        args = [before if before is not None else 1 << 62]
        if missed:
            sql += " AND result = 'missed'"
        if key is not None:
            sql += " AND key = ?"
            args.append(key)
        return self._all(sql + " ORDER BY start DESC, id DESC LIMIT ?", *args, limit)

    def missed(self):
        """Missed calls nobody has looked at."""
        return [r for r in self.kept.values() if not r["seen"]] + \
            self._all("SELECT * FROM calls WHERE seen = 0 AND deleted IS NULL ORDER BY start DESC")

    def see_calls(self, key=None):
        for row in self.kept.values():
            if key in (None, row["key"]):
                row["seen"] = 1
        with self:
            return self.db.execute("UPDATE calls SET seen = 1 WHERE seen = 0 AND (? IS NULL OR key = ?)", (key, key)).rowcount

    def delete_calls(self, ids):
        with self:
            self.db.executemany("UPDATE calls SET deleted = ? WHERE id = ?", [(now_ms(), i) for i in ids])

    def put_back_calls(self, ids):
        with self:
            self.db.executemany("UPDATE calls SET deleted = NULL WHERE id = ?", [(i,) for i in ids])

    # ----------------------------------------------------------- blocked --
    def block(self, number, on=True):
        with self:
            if on:
                self.db.execute("INSERT OR REPLACE INTO blocked VALUES (?, ?, ?)", (self.key(number), number, now_ms()))
            else:
                for row in self._all("SELECT key FROM blocked"):
                    if numbers.same(row["key"], number, self.region):
                        self.db.execute("DELETE FROM blocked WHERE key = ?", (row["key"],))

    def is_blocked(self, number):
        return bool(number) and any(numbers.same(r["key"], number, self.region) for r in self._all("SELECT key FROM blocked"))

    def blocked(self):
        return self._all("SELECT * FROM blocked ORDER BY since DESC")

    # --------------------------------------------------------- reminders --
    def remind(self, number, due):
        with self:
            return self.db.execute("INSERT INTO reminders(number, due) VALUES (?, ?)", (number, int(due))).lastrowid

    def reminders(self):
        return self._all("SELECT * FROM reminders ORDER BY due")

    def reminded(self, reminder):
        with self:
            self.db.execute("DELETE FROM reminders WHERE id = ?", (reminder,))


def _statements(script):
    """The statements of SCRIPT (executescript would end our transaction)."""
    out, part = [], ""
    for line in script.splitlines():
        part += line + "\n"
        if sqlite3.complete_statement(part):
            out.append(part)
            part = ""
    return out
