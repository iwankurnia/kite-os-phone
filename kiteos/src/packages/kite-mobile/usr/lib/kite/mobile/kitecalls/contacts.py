"""The people one knows: vCards in a SQLite file only the owner can read
(~/.local/share/kite/calls/contacts.db). Each row holds the whole card, so that an
export loses nothing and a later CardDAV sync has what it needs; the columns
beside it are what lists, search and the caller's name need, without reading
cards. Photos are kept apart, small."""
import os
import re
import sqlite3
import time
import unicodedata
import urllib.parse

from . import conf, numbers, vcard

SCHEMA = """
CREATE TABLE people (uid TEXT PRIMARY KEY, name TEXT NOT NULL, sort TEXT NOT NULL, fold TEXT NOT NULL, second TEXT NOT NULL,
    favourite INTEGER NOT NULL DEFAULT 0, photo BLOB, card TEXT NOT NULL, changed INTEGER NOT NULL, deleted INTEGER);
CREATE INDEX people_sort ON people(sort) WHERE deleted IS NULL;
CREATE TABLE numbers (uid TEXT NOT NULL REFERENCES people(uid) ON DELETE CASCADE, label TEXT NOT NULL, number TEXT NOT NULL,
    key TEXT NOT NULL, tail TEXT NOT NULL, forms TEXT NOT NULL);
CREATE INDEX numbers_uid ON numbers(uid);
CREATE INDEX numbers_tail ON numbers(tail);
"""
PHOTO = 256                     # px; a caller's picture is 104 to 120 units large


def fold(text):
    """Lower case without accents: "São Élodie" -> "sao elodie"."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def letter(name):
    """The heading a name stands under."""
    first = fold(name)[:1].upper()
    return first if "A" <= first <= "Z" else first if first.isalpha() else "#"


def path():
    return os.environ.get("KITE_CONTACTS_DB") or os.path.join(conf.data_dir(), "contacts.db")


class Contacts:
    def __init__(self, file=None, region=numbers.DEFAULT, patience=10):
        self.file, self.region, self.db, self.patience = file or path(), region, None, patience
        self.broken = None                      # where a file that is none any more was put
        try:
            try:
                self._open()
            except sqlite3.OperationalError:
                raise
            except sqlite3.DatabaseError:       # or whoever is added would be gone with the next start, each time
                self.close()
                aside = "%s.broken-%d" % (self.file, time.time())
                for end in ("", "-wal", "-shm"):
                    if os.path.exists(self.file + end):
                        os.replace(self.file + end, aside + end)
                self.broken = aside
                self._open()
        except (sqlite3.Error, OSError):
            # a full disk, or no database any more: names as far as they can be read, and calls in any case
            for name in ("file:%s?immutable=1" % urllib.parse.quote(self.file), "file::memory:"):
                try:
                    self.db = sqlite3.connect(name, uri=True, isolation_level=None)
                    self.db.row_factory = sqlite3.Row
                    if "memory" in name:
                        self._make()
                    for table in ("people", "numbers"):
                        self.db.execute("SELECT 1 FROM %s LIMIT 1" % table).fetchone()
                    break
                except sqlite3.Error:
                    if self.db is not None:
                        self.db.close()

    def _make(self):
        for statement in SCHEMA.split(";\n"):
            if statement.strip():
                self.db.execute(statement)

    def _open(self):
        old = os.umask(0o077)
        try:
            db = self.db = sqlite3.connect(self.file, timeout=self.patience, isolation_level=None)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA journal_mode = WAL")
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA secure_delete = ON")
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                self._make()
                db.execute("PRAGMA user_version = 1")
            db.execute("COMMIT")
        finally:
            os.umask(old)

    def close(self):
        self.db.close()

    def _all(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def set_region(self, region):
        """Another SIM, another country: numbers without one mean something else."""
        if region and region != self.region:
            rows = [(numbers.canonical(r["number"], region), numbers.tail(numbers.canonical(r["number"], region)),
                     numbers.search_forms(r["number"], region), r["rowid"]) for r in self._all("SELECT rowid, number FROM numbers")]
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.db.executemany("UPDATE numbers SET key = ?, tail = ?, forms = ? WHERE rowid = ?", rows)
                self.db.execute("COMMIT")
            except sqlite3.Error:
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK")
                raise
            self.region = region

    # ------------------------------------------------------------ change --
    def save(self, person):
        self.save_all([person])
        return person.uid

    def save_all(self, people):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            for person in people:
                self._save(person)
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def _save(self, person):
        person.phones = [[label or "Mobile", number.strip()] for label, number in person.phones if number.strip()]
        person.emails = [[label or "Home", mail.strip()] for label, mail in person.emails if mail.strip()]
        name = person.shown()
        words = " ".join([name, person.org, person.title] + [m for _l, m in person.emails] + person.groups)
        second = person.org if person.org and person.org != name else ""
        self.db.execute("INSERT INTO people(uid, name, sort, fold, second, favourite, photo, card, changed) VALUES (?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(uid) DO UPDATE SET name = excluded.name, sort = excluded.sort, fold = excluded.fold, "
                        "second = excluded.second, favourite = excluded.favourite, photo = excluded.photo, card = excluded.card, "
                        "changed = excluded.changed, deleted = NULL",
                        (person.uid, name, _sort(name), fold(words), second, int(person.favourite), person.photo or None,
                         vcard.write(person, photo=False), int(time.time())))
        self.db.execute("DELETE FROM numbers WHERE uid = ?", (person.uid,))
        for label, number in person.phones:
            key = numbers.canonical(number, self.region)
            self.db.execute("INSERT INTO numbers VALUES (?,?,?,?,?,?)",
                            (person.uid, label, number, key, numbers.tail(key), numbers.search_forms(number, self.region)))

    def delete(self, uids):
        self.db.executemany("UPDATE people SET deleted = ? WHERE uid = ?", [(int(time.time()), u) for u in uids])

    def put_back(self, uids):
        self.db.executemany("UPDATE people SET deleted = NULL WHERE uid = ?", [(u,) for u in uids])

    def purge(self, older=3600):
        self.db.execute("DELETE FROM people WHERE deleted IS NOT NULL AND deleted <= ?", (int(time.time()) - older,))

    def set_favourite(self, uid, on):
        person = self.get(uid)
        if person is not None:
            person.favourite = bool(on)
            self.save(person)

    # -------------------------------------------------------------- read --
    def get(self, uid):
        row = self.db.execute("SELECT card, photo, favourite FROM people WHERE uid = ? AND deleted IS NULL", (uid,)).fetchone()
        if row is None:
            return None
        person = next(iter(vcard.read(row["card"])), None) or vcard.Person("")      # one damaged card shuts no page
        person.uid, person.photo, person.favourite = uid, row["photo"] or b"", bool(row["favourite"])
        if person.name in [person.org] + [n for _l, n in person.phones] + [m for _l, m in person.emails]:
            person.name = ""                    # only what the card had to be called; nobody typed it
        return person

    def count(self):
        return self.db.execute("SELECT count(*) FROM people WHERE deleted IS NULL").fetchone()[0]

    def rows(self, favourites=False, group=None):
        """uid, name, second, photo there (0 or 1), as the list shows them."""
        return self._all("SELECT uid, name, second, favourite, photo IS NOT NULL AS photo FROM people WHERE deleted IS NULL "
                         "AND (? = 0 OR favourite = 1) AND (? IS NULL OR fold LIKE ?) ORDER BY sort",
                         int(favourites), group, "%" + fold(group) + "%")

    def photo(self, uid):
        row = self.db.execute("SELECT photo FROM people WHERE uid = ?", (uid,)).fetchone()
        return row["photo"] if row else None

    def groups(self):
        """[(group, how many)]"""
        found = {}
        for row in self._all("SELECT card FROM people WHERE deleted IS NULL AND card LIKE '%CATEGORIES%'"):
            for person in vcard.read(row["card"]):
                for group in person.groups:
                    found[group] = found.get(group, 0) + 1
        return sorted(found.items(), key=lambda g: fold(g[0]))

    def in_group(self, group):
        out = []
        for row in self._all("SELECT uid, name, second, favourite, photo IS NOT NULL AS photo, card FROM people "
                             "WHERE deleted IS NULL AND card LIKE '%CATEGORIES%' ORDER BY sort"):
            if any(group in p.groups for p in vcard.read(row["card"])):
                out.append(row)
        return out

    def who(self, number):
        """The person NUMBER belongs to: a row with uid, name, label, photo; None when nobody."""
        key = numbers.canonical(number, self.region) if number else ""
        if not key:
            return None
        rows = self._all("SELECT p.uid, p.name, p.favourite, p.photo IS NOT NULL AS photo, n.label, n.key, n.number FROM numbers n "
                         "JOIN people p ON p.uid = n.uid WHERE n.tail = ? AND p.deleted IS NULL ORDER BY p.favourite DESC, p.sort",
                         numbers.tail(key))
        return next((r for r in rows if r["key"] == key), None) or \
            next((r for r in rows if numbers.same(r["key"], key, self.region)), None)

    def search(self, query, limit=50, with_number=False):
        """People for QUERY: every word begins one of their words (accents do not
        count), or its digits are in one of their numbers, however written. Rows
        as rows(), with the number that was found (or the first)."""
        digits = numbers.typed(query, self.region)
        words = [w for w in re.split(r"[^\w@.]+", fold(query)) if w]
        if not words and not digits:
            return []
        sql = ("SELECT p.uid, p.name, p.second, p.favourite, p.photo IS NOT NULL AS photo, n.label, n.number, p.fold, n.forms "
               "FROM people p LEFT JOIN numbers n ON n.uid = p.uid WHERE p.deleted IS NULL AND ")
        if digits:
            wanted = [digits, digits.lstrip("0")] if len(digits.lstrip("0")) >= 3 else [digits]
            rows = self._all(sql + "(" + " OR ".join("n.forms LIKE ?" for _d in wanted) + ") ORDER BY p.favourite DESC, p.sort",
                             *["%" + d + "%" for d in wanted])
        else:
            rows = self._all(sql + " AND ".join("(' ' || p.fold) LIKE ?" for _w in words) + " ORDER BY p.favourite DESC, p.sort",
                             *["% " + w.replace("%", "").replace("_", "") + "%" for w in words])
        out, seen = [], set()
        for row in rows:
            if row["uid"] not in seen and (row["number"] or not with_number):
                seen.add(row["uid"])
                out.append(row)
                if len(out) >= limit:
                    break
        return out

    # -------------------------------------------------------- duplicates --
    def duplicates(self):
        """[[uid, uid, ...]] of people who are probably one: the same number, or
        the same name."""
        parent = {}

        def root(uid):
            while parent.setdefault(uid, uid) != uid:
                parent[uid] = parent[parent[uid]]
                uid = parent[uid]
            return uid
        for sql in ("SELECT n.key AS what, n.uid FROM numbers n JOIN people p ON p.uid = n.uid WHERE p.deleted IS NULL "
                    "AND length(n.key) >= 8 ORDER BY what",
                    "SELECT sort AS what, uid FROM people WHERE deleted IS NULL AND sort <> '' ORDER BY what"):
            last = None
            for row in self._all(sql):
                if last is not None and last["what"] == row["what"]:
                    parent[root(row["uid"])] = root(last["uid"])
                last = row
        groups = {}
        for uid in parent:
            groups.setdefault(root(uid), []).append(uid)
        return sorted(sorted(g) for g in groups.values() if len(g) > 1)

    def merge(self, uids):
        """One person of several. -> (the person kept, the uids put away; undo
        with save(old) and put_back)"""
        people = [p for p in map(self.get, uids) if p is not None]
        if len(people) < 2:
            return None, []
        people.sort(key=lambda p: (not p.favourite, -len(p.phones) - len(p.emails), -len(p.name)))
        keep = people[0]
        for other in people[1:]:
            for label, number in other.phones:
                if not any(numbers.same(number, n, self.region) for _l, n in keep.phones):
                    keep.phones.append([label, number])
            for label, mail in other.emails:
                if mail.lower() not in [m.lower() for _l, m in keep.emails]:
                    keep.emails.append([label, mail])
            for name in ("org", "title", "birthday", "address", "photo"):
                if not getattr(keep, name):
                    setattr(keep, name, getattr(other, name))
            if other.note and other.note not in keep.note:
                keep.note = (keep.note + "\n" + other.note).strip()
            keep.groups += [g for g in other.groups if g not in keep.groups]
            keep.favourite = keep.favourite or other.favourite
        gone = [p.uid for p in people[1:]]
        self.save(keep)
        self.delete(gone)
        return keep, gone

    # ---------------------------------------------------- import, export --
    def take_in(self, data):
        """The people of a .vcf file. One who is there already, by its uid or by
        name and number, is completed, not doubled. -> (new, completed)"""
        new, completed, saved = 0, 0, []
        for person in vcard.read(data):
            person.photo = small_photo(person.photo)
            old = self.get(person.uid)
            if old is None:
                for _label, number in person.phones:
                    found = self.who(number)
                    if found is not None and fold(found["name"]) == fold(person.shown()):
                        old = self.get(found["uid"])
                        break
            if old is None:
                saved.append(person)
                new += 1
                continue
            before = vcard.write(old)
            for label, number in person.phones:
                if not any(numbers.same(number, n, self.region) for _l, n in old.phones):
                    old.phones.append([label, number])
            for label, mail in person.emails:
                if mail.lower() not in [m.lower() for _l, m in old.emails]:
                    old.emails.append([label, mail])
            old.photo = old.photo or person.photo
            old.org, old.note, old.birthday = old.org or person.org, old.note or person.note, old.birthday or person.birthday
            if vcard.write(old) != before:
                self.save(old)
                completed += 1
        self.save_all(saved)
        return new, completed

    def export(self, uids=None):
        """The text of a .vcf file with all people, or those of UIDS."""
        rows = uids if uids is not None else [r["uid"] for r in self.rows()]
        return "".join(vcard.write(p) for p in map(self.get, rows) if p is not None)


def _sort(name):
    text = fold(name).strip()
    return text if text[:1].isalpha() else "\uffff" + text      # numbers and signs after Z


def small_photo(data):
    """DATA (a JPEG or PNG file) as a square JPEG of at most PHOTO px; b"" when it
    is no picture."""
    if not data or _too_large(data):
        return b""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf, GLib
    except (ImportError, ValueError):
        return data if len(data) < 65536 else b""
    try:
        loader = GdkPixbuf.PixbufLoader()
        loader.connect("size-prepared", _bounded)
        loader.write(data)
        loader.close()
        picture = loader.get_pixbuf().apply_embedded_orientation()
        side = min(picture.get_width(), picture.get_height())
        picture = picture.new_subpixbuf((picture.get_width() - side) // 2, (picture.get_height() - side) // 2, side, side)
        if side > PHOTO:
            picture = picture.scale_simple(PHOTO, PHOTO, GdkPixbuf.InterpType.BILINEAR)
        ok, out = picture.save_to_bufferv("jpeg", ["quality"], ["85"])
        return bytes(out) if ok else b""
    except (GLib.Error, AttributeError):
        return b""


def _too_large(data):
    """A PNG is unpacked whole before it is made small, and a small file can hold a very
    large one."""
    return data[:4] == b"\x89PNG" and int.from_bytes(data[16:20], "big") * int.from_bytes(data[20:24], "big") > 24_000_000


def _bounded(loader, width, height):
    """Decode no larger than needed: a photo of 50 megapixels would not fit."""
    short = min(width, height)
    if short > 2 * PHOTO:
        loader.set_size(max(1, width * 2 * PHOTO // short), max(1, height * 2 * PHOTO // short))
