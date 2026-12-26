#!/usr/bin/env python3
"""Addresses, the memory plan, what is remembered, and the checks of a filter list. No screen, no WebKit."""
import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "kiteos/src/packages/kite-browser/usr/lib/kite/browser"))
sys.dont_write_bytecode = True
from kitebrowser import address, memory, store  # noqa: E402

SEARCH = "https://find.example/?q=%s"


class Typed(unittest.TestCase):
    def test_whose_words_go_back_where(self):
        """What was typed on a page comes back only on the same server, and never with less protection."""
        for before, now, good in (("https://example.org", "https://example.org/login?x", True), ("http://example.org", "https://example.org/", True),
                                  ("https://example.org", "http://example.org/", False), ("https://example.org", "https://evil.test/", False),
                                  ("https://example.org", "https://www.example.org/", False), ("https://example.org", "https://example.org:8443/", False),
                                  ("file://", "file:///home/kite/a.html", True), ("https://example.org", "about:blank", False), (None, "https://example.org/", False)):
            self.assertEqual(address.goes_on(before, now), good, (before, now))

    def test_who_is_behind_it(self):
        self.assertEqual(address.host_of("blob:https://shop.test/0a-1b"), "shop.test")
        self.assertEqual(address.shown("blob:https://www.shop.test/0a-1b", "shop.test"), ("www.", "shop.test", ""))
        self.assertEqual(address.place_of("https://shop.test/x"), "shop.test")
        self.assertEqual(address.place_of("https://shop.test:443/x"), "shop.test")
        self.assertEqual(address.place_of("https://shop.test:8443/x"), "shop.test:8443")
        self.assertEqual(address.place_of("about:blank"), "")
        self.assertEqual(address.without_login("https://me:secret@shop.test:8443/a?b#c"), "https://shop.test:8443/a?b#c")
        self.assertEqual(address.without_login("https://shop.test/@me"), "https://shop.test/@me")

    def test_sites(self):
        for text, want in {
                "example.com": "https://example.com", "example.com/a?b#c": "https://example.com/a?b#c",
                "localhost:8080/x": "http://localhost:8080/x", "192.168.1.1": "http://192.168.1.1", "1.1.1.1": "https://1.1.1.1",
                "[::1]:80/": "http://[::1]:80/", "http://a.example/": "http://a.example/", " example.com\n": "https://example.com"}.items():
            self.assertEqual(address.from_typed(text, SEARCH), want)

    def test_searches(self):
        for text in ("kite festival", "3.14", "what is a.b?", "user@host.com", "a..b", "example.com:x", "javascript:alert(1)",
                     "JaVaScRiPt:alert(1)", "java\nscript:alert(1)", "data:text/html,x", "file:///etc/passwd", "about:blank", "kite:settings",
                     "view-source:x", "http://", "https:///x"):
            self.assertTrue(address.from_typed(text, SEARCH).startswith("https://find.example/?q="), text)


class Shown(unittest.TestCase):
    def test_site_stands_out(self):
        self.assertEqual(address.shown("https://user:pw@paypal.com.evil.example/login", "evil.example"),
                         ("paypal.com.", "evil.example", "/login"))
        self.assertEqual(address.shown("https://a.example:8443/", "a.example"), ("", "a.example:8443", ""))

    def test_names_that_look_like_others(self):
        for host in ("xn--80ak6aa92e.com", "xn--pple-43d.com"):
            self.assertTrue(address.shown_host(host).isascii(), host)
        self.assertEqual(address.shown_host("xn--mnchen-3ya.de"), "münchen.de")
        self.assertEqual(address.shown_host("xn--fiqs8s.cn"), "中国.cn")

    def test_nothing_turns_the_line(self):
        for text in ("a\u202ebc", "a\u200bb", "a\nb", "\u2066x\u2069"):
            self.assertFalse(set(address.safe_text(text)) & set("\u202e\u200b\n\u2066\u2069"))
        self.assertNotIn("\u202e", address.file_name("cod\u202efdp.exe"))
        self.assertNotIn("/", address.file_name("../../.ssh/authorized_keys"))
        self.assertFalse(address.file_name(".bashrc").startswith("."))
        self.assertLessEqual(len(address.file_name("é" * 400 + ".pdf").encode()), 210)
        self.assertTrue(address.file_name("é" * 400 + ".pdf").endswith(".pdf"))


class Cleaned(unittest.TestCase):
    def test_tracking(self):
        self.assertEqual(address.cleaned("https://x.example/?utm_source=a&b=1&fbclid=3#f"), "https://x.example/?b=1#f")
        same = "https://x.example/?a=%20b&c&ref=x"
        self.assertIs(address.cleaned(same), same)

    def test_pass_on(self):
        self.assertEqual(address.cleaned("https://www.google.com/url?q=https://a.example/%3Futm_id%3D2%26k%3D1&sa=U"), "https://a.example/?k=1")
        for bad in ("javascript%3Aalert(1)", "file%3A%2F%2F%2Fetc%2Fpasswd", "https%3A%2F%2Flocalhost%2F", ""):
            url = "https://l.facebook.com/l.php?u=" + bad
            self.assertEqual(address.cleaned(url), url)
        self.assertTrue(address.cleaned("https://www.google.com.evil.example/url?q=https://a.example/").startswith("https://www.google.com.evil"))

    def test_secure(self):
        self.assertEqual(address.secure("http://a.example/x?y"), "https://a.example/x?y")
        for stays in ("http://192.168.0.1/", "http://printer.local/", "http://a.example:8080/", "https://a.example/", "http://nas/"):
            self.assertIsNone(address.secure(stays), stays)


class Plan(unittest.TestCase):
    def tab(self, key, seen, mb=100, **more):
        return memory.Facts(key=key, seen=seen, mb=mb, **more)

    def test_nothing_to_do(self):
        self.assertEqual(memory.plan([self.tab(1, 100, visible=True)], 700, memory.CALM, 100), ([], []))

    def test_longest_unseen_goes_first(self):
        tabs = [self.tab(n, n, 300) for n in range(1, 6)] + [self.tab(9, 9, 100, visible=True)]
        self.assertEqual(memory.plan(tabs, 1050, memory.CALM, 9)[1], [1, 2])

    def test_front_and_the_one_before_stay(self):
        tabs = [self.tab(n, n, 500) for n in range(1, 6)] + [self.tab(9, 9, 500, visible=True)]
        self.assertEqual(memory.plan(tabs, 300, memory.CALM, 9)[1], [1, 2, 3])
        self.assertEqual(memory.plan(tabs, 300, memory.SHORT, 9)[1], [1, 2, 3, 4])
        self.assertEqual(memory.plan(tabs, 300, memory.CRITICAL, 9)[1], [1, 2, 3, 4])

    def test_these_never_go(self):
        tabs = [self.tab(1, 1, 900, sound=True), self.tab(2, 2, 900, capture=True), self.tab(3, 3, 900, unsent=True),
                self.tab(4, 4, 900), self.tab(5, 5, 900), self.tab(6, 6, 900, visible=True)]
        for level in (memory.SHORT, memory.CRITICAL):
            pause, go = memory.plan(tabs, 100, level, 1000)
            self.assertEqual(go, [4])
            self.assertEqual(pause, [3, 5])             # sound and calls run on, unsent text only stands still
        self.assertEqual(memory.plan(tabs, 100, memory.CRITICAL, 1000, hidden=True)[1], [4, 5, 6])

    def test_paused_after_a_while(self):
        tabs = [self.tab(1, 100, visible=True), self.tab(2, 99)]
        self.assertEqual(memory.plan(tabs, 700, memory.CALM, 100)[0], [])
        # Left for another app: the one in front as well, but a chat that may tell its person things goes on.
        self.assertEqual(memory.plan(tabs, 700, memory.SHORT, 100, hidden=True)[0], [t.key for t in tabs])
        chat = [self.tab(1, 100, visible=True, awaits=True)]
        self.assertEqual(memory.plan(chat, 700, memory.SHORT, 200, hidden=True), ([], []))
        self.assertEqual(memory.plan(chat, 700, memory.CRITICAL, 200, hidden=True)[1], [1])
        self.assertEqual(memory.plan(tabs, 700, memory.CALM, 99 + memory.PAUSE_AFTER)[0], [2])

    def test_many_small_ones(self):
        tabs = [self.tab(n, n, 1) for n in range(50)]
        self.assertEqual(len(memory.plan(tabs, 700, memory.CALM, 50)[1]), 50 - memory.MOST)

    def test_limit_follows_what_is_free(self):
        self.assertEqual(memory.limit_mb(3600, 2400, 0), 450)           # alone on the phone
        self.assertEqual(memory.limit_mb(3600, 1000, 200), 400)
        self.assertEqual(memory.limit_mb(3600, 300, 440), 290)          # little left: it gives some back
        self.assertEqual(memory.limit_mb(3600, 100, 200), 250)


class Remembered(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.store = store.Store(self.folder)

    def test_history(self):
        s = self.store
        s.visited("https://a.example/", "Kites")
        s.visited("https://a.example/", "")
        s.visited("https://b.example/100%_x", "Other")
        self.assertEqual(s.history("kites")[0][:2], ("https://a.example/", "Kites"))
        self.assertEqual(len(s.history("100%_")), 1)
        self.assertEqual(len(s.history("' OR 1=1 --")), 0)
        self.assertEqual(s.suggest("example")[0][0], "https://a.example/")
        self.assertEqual(s.often()[0][0], "https://a.example/")
        s.visited("https://old.example/", "Old", now=time.time() - 400 * 86400)
        s.tidy()
        self.assertEqual(len(s.history()), 2)
        s.forget_history()
        self.assertEqual(s.history(), [])

    def test_only_the_owner_reads_it(self):
        self.assertEqual(os.stat(os.path.join(self.folder, "browser.db")).st_mode & 0o77, 0)

    def test_bookmarks_there_and_back(self):
        s = self.store
        text = ('<DL><p><DT><H3>Kites &amp; wind</H3><DL><p><DT><A HREF="https://a.example/?a=1&amp;b=2" ADD_DATE="1">A &lt;b&gt;</A>'
                '<DT><A HREF="javascript:alert(1)">Bad</A></DL><p><DT><A HREF="https://b.example/">B</A></DL>')
        self.assertEqual(s.import_bookmarks(text), 2)
        self.assertEqual(s.import_bookmarks(text), 0)
        rows = {url: (title, folder) for _, url, title, folder in s.bookmarks()}
        self.assertEqual(rows["https://a.example/?a=1&b=2"], ("A <b>", "Kites & wind"))
        other = store.Store(tempfile.mkdtemp())
        self.assertEqual(other.import_bookmarks(s.export_bookmarks()), 2)
        self.assertEqual([r[1:] for r in other.bookmarks()], [r[1:] for r in s.bookmarks()])

    def test_tabs(self):
        one = (1, "https://a.example/", "A", b"\0x", {"y": 5}, 1.0, True, b"p")
        two = (2, "https://b.example/", "B", None, None, 2.0, False, None)
        self.store.save_tabs([one, two])
        self.assertEqual(self.store.tabs(), [one, two])
        writes = []
        self.store.db.set_trace_callback(lambda sql: writes.append(sql.split()[0]) if sql.split()[0] in ("INSERT", "UPDATE", "DELETE") else None)
        self.store.save_tabs([two, one])                                # (the first time after reading: all of it)
        writes.clear()
        self.store.save_tabs([two, one])
        self.assertEqual(writes, [])                                    # nothing new, nothing written
        self.store.save_tabs([one, two])
        self.assertEqual(writes, ["UPDATE", "UPDATE"])                  # another order: no pictures
        self.store.save_tabs([one[:2] + ("New",) + one[3:]])
        self.assertEqual(writes[2:], ["DELETE", "INSERT"])
        self.assertEqual(self.store.tabs(), [one[:2] + ("New",) + one[3:]])

    def test_a_full_disk(self):
        self.store.visited("https://a.example/", "A")
        self.store.save_tabs([(1, "https://a.example/", "A", None, None, 1.0, True, None)])
        self.store.db.execute("PRAGMA query_only=ON")                   # every write fails, as on a full disk
        self.store.visited("https://b.example/", "B")
        self.store.set("search", "x")
        self.store.save_tabs([])
        self.assertEqual(len(self.store.history()), 1)
        self.assertEqual(len(self.store.tabs()), 1)

    def test_what_is_forgotten_is_off_the_disk(self):
        self.store.visited("https://b.example/", "B", now=1000)
        for n in range(50):
            self.store.visited("https://secret.example/%d" % n, "Nobody's business")
        self.assertEqual(len(self.store.addresses_since(2000)), 50)
        self.store.forget_history(2000)
        self.assertEqual([row[0] for row in self.store.history()], ["https://b.example/"])
        for name in os.listdir(self.folder):
            with open(os.path.join(self.folder, name), "rb") as f:
                self.assertNotIn(b"secret.example", f.read(), name)

    def test_a_damaged_file(self):
        self.store.close()
        with open(os.path.join(self.folder, "browser.db"), "wb") as f:
            f.write(b"no database" * 1000)
        for name in ("browser.db-wal", "browser.db-shm"):
            if os.path.exists(os.path.join(self.folder, name)):
                os.unlink(os.path.join(self.folder, name))
        self.assertEqual(store.Store(self.folder).history(), [])


if __name__ == "__main__":
    unittest.main()
