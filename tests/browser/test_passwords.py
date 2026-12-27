#!/usr/bin/env python3
"""Saved passwords: the file, what is offered where, files of other browsers. No screen, no WebKit, no keyring; every
name, site and password here is made up."""
import copy
import errno
import os
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "kiteos/src/packages/kite-browser/usr/lib/kite/browser"))
sys.dont_write_bytecode = True
from kitebrowser import csvfile, vault  # noqa: E402


def site_of(host):
    parts = host.split(".")
    return ".".join(parts[-3:] if host.endswith((".co.id", ".github.io")) else parts[-2:])


class Ring:
    """A keyring in memory."""

    def __init__(self):
        self.keys, self.state = [], vault.OPEN

    def get(self, name, done):
        if self.state != vault.OPEN:
            return done(self.state, None, None)
        found = [k for k in self.keys if name in (None, k[0])]
        return done(vault.OPEN, *(found[-1] if found else (None, None)))

    def make(self, done):
        self.keys.append((os.urandom(8), os.urandom(32)))
        done(vault.OPEN, *self.keys[-1])


class File(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.ring = Ring()
        self.vault = self.opened()

    def opened(self, state=vault.OPEN):
        v, said = vault.Vault(self.folder, self.ring), []
        v.ready(said.append)
        self.assertEqual(said, [state])
        return v

    def path(self, more=""):
        return os.path.join(self.folder, vault.NAME + more)

    def damage(self, more="", at=60):
        with open(self.path(more), "r+b") as f:
            f.seek(at)
            old = f.read(1)
            f.seek(at)
            f.write(bytes([old[0] ^ 1]))

    def names(self, v=None):
        return sorted(e["name"] for e in (v or self.vault).logins())

    def test_kept_and_read_again(self):
        self.vault.add("example.org", "anna", "Kite-7 käse\U0001f511", "a note")
        again = self.opened()
        self.assertEqual([(e["host"], e["name"], e["secret"], e["note"]) for e in again.logins()], [("example.org", "anna", "Kite-7 käse\U0001f511", "a note")])
        self.assertEqual(stat.S_IMODE(os.stat(self.path()).st_mode), 0o600)

    def test_nothing_readable_in_the_file(self):
        self.vault.add("example.org", "anna", "Kite-7", "the note")
        self.vault.add("shop.test", "ben", "Kite-8")
        for name in os.listdir(self.folder):
            with open(os.path.join(self.folder, name), "rb") as f:
                data = f.read()
            for word in (b"example", b"anna", b"Kite-7", b"note", b"shop"):
                self.assertNotIn(word, data, name)

    def test_the_size_does_not_count_them(self):
        self.vault.add("example.org", "anna", "Kite-7")
        one = os.path.getsize(self.path())
        self.vault.add("shop.test", "ben", "Kite-8")
        self.assertEqual(os.path.getsize(self.path()), one)

    def test_no_number_twice(self):
        self.vault.add("example.org", "anna", "Kite-7")
        seen = set()
        for n in range(20):
            self.vault.change(self.vault.logins()[0]["id"], secret=str(n))
            with open(self.path(), "rb") as f:
                seen.add(f.read(vault.HEAD)[-12:])
        self.assertEqual(len(seen), 20)

    def test_changed_by_somebody(self):
        self.vault.add("example.org", "anna", "Kite-7")
        self.vault.add("shop.test", "ben", "Kite-8")
        for at in (10, 20, 60):                 # the key's name, the number, the content
            with self.subTest(at=at):
                self.damage(at=at)
                v = self.opened()
                self.assertTrue(v.mended)
                self.assertEqual(self.names(v), ["anna"])
                self.damage(at=at)
                self.assertFalse(self.opened().mended)

    def unreadable(self, why, *which):
        """The files are there, and opening those that end in WHICH fails."""
        real = open

        def one(path, *more, **how):
            if str(path).endswith(which) and not more[0].startswith("w"):
                raise OSError(why, os.strerror(why), path)
            return real(path, *more, **how)
        return mock.patch.object(vault, "open", one, create=True)

    def test_a_file_that_cannot_be_opened_just_now_is_not_an_empty_one(self):
        """Too many open files, for a moment: two passwords saved then took the place of all others, the older copy too."""
        self.vault.add("example.org", "anna", "Kite-7")
        for why in (errno.EMFILE, errno.ENOMEM, errno.EACCES):
            for which in ((vault.NAME, ".before"), (vault.NAME,)):
                with self.subTest(why=why, which=which), self.unreadable(why, *which):
                    self.opened(vault.UNREAD)
        self.assertEqual(self.names(self.opened()), ["anna"])

    def test_a_broken_place_on_the_storage_is_damage(self):
        self.vault.add("example.org", "anna", "Kite-7")
        self.vault.add("shop.test", "ben", "Kite-8")
        with self.unreadable(errno.EIO, vault.NAME):
            v = self.opened()
            self.assertEqual((self.names(v), v.mended), (["anna"], True))
        with self.unreadable(errno.EIO, vault.NAME, ".before"):
            self.opened(vault.DAMAGED)

    def test_a_new_file_that_cannot_be_read_back_changes_nothing(self):
        self.vault.add("example.org", "anna", "Kite-7")
        with self.unreadable(errno.EMFILE, ".new"), self.assertRaises(vault.Problem):
            self.vault.add("shop.test", "ben", "Kite-8")
        self.assertEqual((self.names(), self.names(self.opened())), (["anna"], ["anna"]))

    def test_a_mended_file_does_not_push_out_the_good_one(self):
        self.vault.add("example.org", "anna", "Kite-7")
        self.vault.add("shop.test", "ben", "Kite-8")
        self.damage()
        v = self.opened()
        with open(self.path(".before"), "rb") as f:
            good = f.read()
        v.add("news.test", "cleo", "Kite-9")
        with open(self.path(".before"), "rb") as f:
            self.assertEqual(f.read(), good)
        self.assertEqual(self.names(self.opened()), ["anna", "cleo"])

    def test_both_damaged(self):
        self.vault.add("example.org", "anna", "Kite-7")
        self.vault.add("shop.test", "ben", "Kite-8")
        self.damage()
        self.damage(".before")
        v = self.opened(vault.DAMAGED)
        with self.assertRaises(vault.Problem):
            v.add("news.test", "cleo", "Kite-9")
        v.start_anew()
        self.assertEqual(self.opened().logins(), [])
        self.assertEqual(sum(".old-" in n for n in os.listdir(self.folder)), 2)         # nothing thrown away

    def test_a_file_of_nothing(self):
        for text in (b"", b"KITEPW1\n", os.urandom(5000)):
            with open(self.path(), "wb") as f:
                f.write(text)
            v, said = vault.Vault(self.folder, self.ring), []
            v.open(said.append)
            self.assertEqual(said, [vault.DAMAGED])

    def test_the_key_is_gone(self):
        self.vault.add("example.org", "anna", "Kite-7")
        kept, self.ring.keys = self.ring.keys, []
        said = []
        v = vault.Vault(self.folder, self.ring)
        v.open(said.append)
        self.assertEqual(said, [vault.LOST])
        with self.assertRaises(vault.Problem):
            v.add("news.test", "cleo", "Kite-9")
        self.ring.keys = kept                   # and back
        self.assertEqual(self.names(self.opened()), ["anna"])

    def test_a_shut_keyring(self):
        self.vault.add("example.org", "anna", "Kite-7")
        self.ring.state = vault.LOCKED
        said = []
        v = vault.Vault(self.folder, self.ring)
        v.open(said.append)
        self.assertEqual((said, v.logins()), ([vault.LOCKED], []))
        self.ring.state = vault.OPEN
        v.forget()
        v.open(said.append)
        self.assertEqual(self.names(v), ["anna"])

    def test_a_full_disk(self):
        self.vault.add("example.org", "anna", "Kite-7")
        before = copy.deepcopy(self.vault.content)
        for what in ("fsync", "replace", "link"):
            with self.subTest(what=what), mock.patch.object(vault.os, what, side_effect=OSError(errno.ENOSPC, "No space left on device")):
                with self.assertRaisesRegex(vault.Problem, "full"):
                    self.vault.add("shop.test", "ben", "Kite-8")
                self.assertEqual(self.vault.content, before)
            self.assertEqual(self.names(self.opened()), ["anna"])
            self.assertFalse(os.path.exists(self.path(".new")))
        self.vault.add("shop.test", "ben", "Kite-8")
        self.assertEqual(self.names(self.opened()), ["anna", "ben"])

    def test_the_power_goes_at_any_step(self):
        """After each single call to the system during a change, the files are those of before or those of after."""
        self.vault.add("example.org", "anna", "Kite-7")
        class Off(BaseException):
            pass
        steps = ["unlink", "open", "fsync", "link", "replace"]
        for cut in range(1, 40):
            count = [0]

            def cutting(real):
                def call(*args, **more):
                    count[0] += 1
                    if count[0] == cut:
                        raise Off()
                    return real(*args, **more)
                return call
            patches = [mock.patch.object(vault.os, s, side_effect=cutting(getattr(os, s))) for s in steps]
            for p in patches:
                p.start()
            whole = True
            try:
                self.vault.change(self.vault.logins()[0]["id"], secret="Kite-%d" % cut)
            except Off:
                whole = False
            finally:
                for p in patches:
                    p.stop()
            found = self.opened().logins()
            self.assertEqual(len(found), 1)
            self.assertIn(found[0]["secret"], {self.vault.logins()[0]["secret"], "Kite-%d" % cut})
            self.vault = self.opened()
            if whole:
                break
        self.assertGreater(cut, 6)
        self.assertLess(cut, 39)

    def test_what_is_written_is_read_back(self):
        self.vault.add("example.org", "anna", "Kite-7")
        real = vault._read
        with mock.patch.object(vault, "_read", side_effect=lambda p: real(p)[:-1] if p.endswith(".new") else real(p)):
            with self.assertRaises(vault.Problem):
                self.vault.add("shop.test", "ben", "Kite-8")
        self.assertEqual(self.names(self.opened()), ["anna"])

    def test_the_one_before_is_kept(self):
        """A site may not have taken the new one; a question may have been answered too fast."""
        self.vault.add("example.org", "anna", "Kite-7")
        ident = self.vault.logins()[0]["id"]
        self.vault.change(ident, name="anna")
        self.assertNotIn("was", self.vault.get(ident))
        self.vault.change(ident, secret="Kite-8")
        before = lambda v: [w["secret"] for w in v.get(ident)["was"]]  # noqa: E731
        self.assertEqual((self.vault.get(ident)["secret"], before(self.vault)), ("Kite-8", ["Kite-7"]))
        self.vault.go_back(ident)
        self.assertEqual((self.opened().get(ident)["secret"], before(self.opened())), ("Kite-7", ["Kite-8"]))
        self.vault.bring_in([("example.org", "anna", "Kite-9", "")], take_theirs=True)
        self.assertEqual(before(self.vault), ["Kite-7", "Kite-8"])
        # the site takes neither the first nor the second strong one: the right one is still there
        self.vault.change(ident, secret="strong-1")
        self.vault.change(ident, secret="strong-2")
        self.assertEqual(before(self.vault), ["strong-1", "Kite-9", "Kite-7", "Kite-8"])
        self.vault.go_back(ident, 2)
        self.assertEqual((self.vault.get(ident)["secret"], before(self.vault)), ("Kite-7", ["strong-2", "strong-1", "Kite-9", "Kite-8"]))
        for n in range(20):
            self.vault.change(ident, secret="x%d" % n)
        self.assertEqual(len(before(self.vault)), vault.KEPT)

    def test_done_is_done(self):
        """An error after the new file has taken its place is no "nothing was changed"."""
        self.vault.add("example.org", "anna", "Kite-7")
        real, count = os.fsync, []

        def second(fd):
            count.append(fd)
            if len(count) == 2:
                raise OSError(errno.EIO, "Input/output error")
            return real(fd)
        with mock.patch.object(vault.os, "fsync", side_effect=second):
            self.vault.add("shop.test", "ben", "Kite-8")
        self.assertEqual((len(count), self.names(), self.names(self.opened())), (2, ["anna", "ben"], ["anna", "ben"]))

    def test_deleted_is_gone_from_both(self):
        self.vault.add("example.org", "anna", "Kite-7")
        gone = self.vault.remove(self.vault.logins()[0]["id"])
        key = self.ring.keys[0][1]

        def in_file(more):
            with open(self.path(more), "rb") as f:
                return len(vault.unseal(key, f.read())["logins"])
        self.assertEqual((in_file(""), in_file(".before")), (0, 1))                     # Undo can still be wanted
        self.vault.put_back(gone)
        self.vault.put_back(gone)
        self.assertEqual(self.names(), ["anna"])
        self.vault.remove(gone["id"])
        self.vault.truly_gone()
        self.assertEqual((in_file(""), in_file(".before")), (0, 0))

    def test_too_long_is_refused_not_cut(self):
        with self.assertRaises(vault.Problem):
            self.vault.add("example.org", "anna", "x" * 4001)

    def test_where_what_is_offered(self):
        for host in ("example.org", "login.example.org", "example.org:8443", "kiteshop.co.id", "other.co.id", "anna.github.io", "ben.github.io", "example.com"):
            self.vault.add(host, "at " + host, "Kite-7")

        def there(place):
            return [(e["host"], exact) for e, exact in self.vault.for_place(place, site_of)]
        self.assertEqual(there("example.org"), [("example.org", True), ("login.example.org", False)])
        self.assertEqual(there("www.example.org"), [("example.org", False), ("login.example.org", False)])
        self.assertEqual(there("example.org:8443"), [("example.org:8443", True)])
        self.assertEqual(there("example.org:9000"), [])
        self.assertEqual(there("other.co.id"), [("other.co.id", True)])
        self.assertEqual(there("anna.github.io"), [("anna.github.io", True)])
        self.assertEqual(there("example.org.evil.test"), [])
        self.assertEqual(there("evilexample.org"), [])
        self.assertEqual(there("co.id"), [])

    def test_what_a_sign_in_means(self):
        v = self.vault
        v.add("example.org", "Anna", "one")
        v.add("example.org", "ben", "two")
        v.add("shop.test", "cleo", "three")
        ident = {e["name"]: e["id"] for e in v.logins()}

        def says(*what):
            kind, logins = v.judge(*what)
            return kind, [e["name"] for e in logins]
        self.assertEqual(says("example.org", "anna", "one"), ("same", ["Anna"]))
        self.assertEqual(says("example.org", "anna", "new"), ("update", ["Anna"]))
        self.assertEqual(says("example.org", "dora", "one"), ("new", []))
        self.assertEqual(says("example.org", "", "two"), ("same", ["ben"]))
        self.assertEqual(says("example.org", "", "new", "two"), ("update", ["ben"]))
        self.assertEqual(says("example.org", "", "new"), ("update", ["Anna", "ben"]))
        self.assertEqual(says("shop.test", "", "new"), ("update", ["cleo"]))
        self.assertEqual(says("news.test", "anna", "one"), ("new", []))
        v.change(ident["Anna"], secret="new", now=99)
        self.assertEqual((v.get(ident["Anna"])["secret"], v.get(ident["Anna"])["changed"]), ("new", 99))

    def test_never_here(self):
        self.vault.set_never("bank.test")
        self.vault.set_never("bank.test")
        self.assertEqual(self.opened().never(), ["bank.test"])
        self.vault.add("bank.test", "anna", "one")                  # saved by hand after all
        self.assertEqual(self.vault.never(), [])

    def test_forgotten_while_away(self):
        self.vault.add("example.org", "anna", "Kite-7")
        self.vault.forget()
        self.assertEqual((self.vault.content, self.vault._key, self.vault.logins()), (None, None, []))
        said = []
        self.vault.open(said.append)
        self.assertEqual((said, self.names()), ([vault.OPEN], ["anna"]))

    def test_no_key_until_something_is_kept(self):
        ring, said = Ring(), []
        v = vault.Vault(tempfile.mkdtemp(), ring)
        v.open(said.append)
        self.assertEqual((said, v.logins(), ring.keys, v.exists()), ([vault.OPEN], [], [], False))
        v.ready(said.append)
        v.add("example.org", "anna", "one")
        self.assertEqual((len(ring.keys), len(v.logins())), (1, 1))


class Strong(unittest.TestCase):
    def test_strong(self):
        made = {vault.strong() for _ in range(300)}
        self.assertEqual(len(made), 300)
        for p in made:
            self.assertRegex(p, r"^[A-Za-z0-9]{6}-[A-Za-z0-9]{6}-[A-Za-z0-9]{6}$")
            self.assertTrue(any(c.isupper() for c in p) and any(c.islower() for c in p) and any(c.isdigit() for c in p))

    def test_short_fields(self):
        self.assertIsNone(vault.strong(8))
        for longest in range(12, 24):
            self.assertLessEqual(len(vault.strong(longest)), longest)
            self.assertGreaterEqual(len(vault.strong(longest)), 12)
            self.assertNotEqual(vault.strong(longest)[-1], "-")


CHROME = "name,url,username,password,note\r\nExample,https://example.org/login?x=1,anna,\"Kite,7\"\"!\",\"two\nlines\"\r\nApp,android://abc==@org.example.app/,anna,x,\r\n,http://Shop.TEST:80/,ben,y,\r\n"
FIREFOX = '"url","username","password","httpRealm","formActionOrigin","guid","timeCreated","timeLastUsed","timePasswordChanged"\n"https://example.org","anna","Kite-7","","https://example.org","{1}","1","2","3"\n'
BITWARDEN = ("folder,favorite,type,name,notes,fields,reprompt,login_uri,login_username,login_password,login_totp\n"
             ",,login,Example,a note,,0,\"https://example.org,https://login.example.org/x\",anna,Kite-7,otpauth://x\n,,note,Secret note,words,,0,,,,\n")


class Files(unittest.TestCase):
    def test_chrome(self):
        rows, left = csvfile.read(CHROME.encode())
        self.assertEqual(rows, [("example.org", "anna", 'Kite,7"!', "two\nlines"), ("shop.test", "ben", "y", "")])
        self.assertEqual(left["app"], 1)

    def test_firefox_and_bitwarden(self):
        self.assertEqual(csvfile.read(b"\xef\xbb\xbf" + FIREFOX.encode())[0], [("example.org", "anna", "Kite-7", "")])
        rows, left = csvfile.read(BITWARDEN.encode())
        self.assertEqual([r[0] for r in rows], ["example.org", "login.example.org"])
        self.assertEqual((left["other"], left["codes"]), (1, 1))

    def test_other_files(self):
        for data in (b"", b"hello", b"a,b,c\n1,2,3\n", b"\x89PNG\r\n\x1a\n\0\0", b"url,username\nhttps://example.org,anna\n", os.urandom(4000)):
            with self.assertRaises(csvfile.NotThis):
                csvfile.read(data)
        self.assertEqual(csvfile.read("url,password\nhttps://example.org,x\n".encode("utf-16"))[0], [("example.org", "", "x", "")])

    def test_addresses(self):
        for url, want in {"example.org": "example.org", "https://EXAMPLE.org./a": "example.org", "https://example.org:8443": "example.org:8443", "https://bücher.test/": "xn--bcher-kva.test",
                          "https://user:pw@example.org/": "example.org", "javascript:alert(1)": None, "file:///etc/passwd": None, "": None, "ftp://example.org": None,
                          "https://[::1]/": "[::1]"}.items():
            self.assertEqual(csvfile.place_from(url)[0], want, url)

    def test_damaged_files(self):
        head, good = b"url,username,password,note\n", b"https://example.org,anna,Kite-7,\n"
        # a quotation mark is missing: it swallows the lines after it, which must not become a password
        rows, left = csvfile.read(head + good + b'https://shop.test,ben,"Kite-8,\n' + b"https://news.test,cleo,Kite-9,\n" * 3)
        self.assertEqual((rows, left["broken"], left["torn"]), ([("example.org", "anna", "Kite-7", "")], 1, 1))
        # cut off in the middle
        rows, left = csvfile.read(head + good + b'https://shop.test,ben,Kite-8,"a no')
        self.assertEqual(([r[2] for r in rows], left["torn"]), (["Kite-7", "Kite-8"], 1))
        self.assertEqual(csvfile.read(head + good)[1]["torn"], 0)
        # one that is too long does not keep the others out
        rows, left = csvfile.read(head + good + b"https://shop.test,ben," + b"x" * 5000 + b",\nhttps://" + b"a" * 300 + b".test,ben,x,\n")
        self.assertEqual((len(rows), left["broken"]), (1, 2))
        v = vault.Vault(tempfile.mkdtemp(), Ring())
        v.ready(lambda _s: None)
        self.assertEqual(v.bring_in(rows)[0], 1)

    def test_letters_nobody_has_named(self):
        text = "url,username,password\nhttps://example.org,anna,Käse-7\n"
        rows, left = csvfile.read(text.encode("cp1252"))
        self.assertEqual((rows[0][2], left["letters"]), ("Käse-7", 1))
        self.assertEqual(csvfile.read("url,username,password\nhttps://example.org,anna,Сыр-7\n".encode("cp1251"))[1]["letters"], 1)      # (wrong, and said)
        self.assertEqual(csvfile.read(text.encode())[1]["letters"], 0)
        with self.assertRaises(csvfile.NotThis):
            csvfile.read(text.encode("utf-16")[:-1])
        with self.assertRaises(csvfile.NotThis):
            csvfile.read(text.encode("utf-16-le"))

    def test_other_marks_between(self):
        for mark in ";\t":
            self.assertEqual(csvfile.read(("url%susername%spassword\nhttps://example.org/a,b%sanna%sKite-7\n" % ((mark,) * 4)).encode())[0], [("example.org", "anna", "Kite-7", "")])
        self.assertEqual([r[0] for r in csvfile.read(BITWARDEN.replace("https://example.org,", "https://example.org/a,b.html,").encode())[0]], ["example.org", "login.example.org"])

    def test_five_thousand(self):
        lines = "".join("https://club%d.test/in,anna%d,Kite-%d,\n" % (n, n, n) for n in range(5000))
        at = time.monotonic()
        rows, _left = csvfile.read(("url,username,password,note\n" + lines).encode())
        v = vault.Vault(tempfile.mkdtemp(), Ring())
        v.ready(lambda _s: None)
        self.assertEqual(v.bring_in(rows), (5000, 0, []))
        asked = []
        self.assertEqual(len(v.for_place("club7.test", lambda h: asked.append(h) or site_of(h))), 1)
        self.assertLess(len(asked), 5)
        self.assertEqual(v.bring_in(rows), (0, 5000, []))
        self.assertLess(time.monotonic() - at, 5)

    def test_out_and_in(self):
        folder = tempfile.mkdtemp()
        v, path = vault.Vault(folder, Ring()), os.path.join(folder, "Passwords.csv")
        v.ready(lambda _s: None)
        wild = [("example.org", 'a "b", c', "=1+1,\"\n'", "note\nof two"), ("shop.test:8443", "", " space ", ""), ("xn--bcher-kva.test", "käthe", "\u2028\U0001f511", "")]
        self.assertEqual(v.bring_in(wild), (3, 0, []))
        csvfile.write(path, v.logins())
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        with open(path, "rb") as f:
            self.assertEqual(sorted(csvfile.read(f.read())[0]), sorted(wild))
        with self.assertRaises(FileExistsError):
            csvfile.write(path, v.logins())

    def test_bringing_in_twice(self):
        v = vault.Vault(tempfile.mkdtemp(), Ring())
        v.ready(lambda _s: None)
        v.add("example.org", "anna", "mine")
        rows = [("example.org", "Anna", "theirs", ""), ("shop.test", "ben", "one", ""), ("shop.test", "ben", "one", "")]
        new, same, differ = v.bring_in(rows)
        self.assertEqual((new, same, differ), (1, 1, rows[:1]))
        self.assertEqual({e["secret"] for e in v.logins()}, {"mine", "one"})
        v.bring_in(differ, take_theirs=True)
        self.assertEqual({e["secret"] for e in v.logins()}, {"theirs", "one"})
        self.assertEqual(len(v.logins()), 2)


if __name__ == "__main__":
    unittest.main()
