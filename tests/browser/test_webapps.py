#!/usr/bin/env python3
"""Records of web apps on a phone, without a browser: test_webapps.py (KiteOS's packages laid over /usr, or KITE_SRC)."""
import json
import os
import sys
import tempfile
import unittest

SRC = os.environ.get("KITE_SRC")
if SRC:
    os.environ["KITE_WEBAPPS_LIB"] = SRC + "/kite-shell/usr/lib/kite/webapps"
    os.environ["KITE_WEBAPPS_HOST"] = SRC + "/kite-browser/usr/share/kite/webapps/host.json"
HOME = tempfile.mkdtemp(prefix="kite-test-home-")
os.environ.update(HOME=HOME, XDG_DATA_HOME=HOME + "/data", XDG_CONFIG_HOME=HOME + "/config", XDG_STATE_HOME=HOME + "/state", XDG_CACHE_HOME=HOME + "/cache")
sys.path[:0] = [SRC + "/kite-browser/usr/lib/kite/browser" if SRC else "/usr/lib/kite/browser"]
from kitebrowser import address, store, webapps  # noqa: E402

from kitewebapps import rules, share  # noqa: E402

records = webapps.records


class Records(unittest.TestCase):
    def test_a_phones_choices(self):
        app = webapps.install("Chat", "https://chat.test/")
        self.assertEqual((app["every"], app["longest"], app["metered"], app["background"], app["shared"]), (60, 2, True, "off", True))
        with open(records.launcher_path(app["id"]), encoding="utf-8") as f:
            words = f.read()
        self.assertIn("Exec=kite-browser --app=%s %%u\n" % app["id"], words)
        self.assertIn("Exec=kite-browser --check=%s\n" % app["id"], words)
        self.assertIn("StartupWMClass=kite-webapp-%s\n" % app["id"], words)
        self.assertEqual(rules.rest(60, True), 600)

    def test_nothing_of_a_name_gets_into_a_launcher(self):
        app = webapps.install("x\nExec=sh -c id\nName=y", "https://chat.test/")
        with open(records.launcher_path(app["id"]), encoding="utf-8") as f:
            self.assertEqual(sum(line.startswith("Exec=") for line in f), 3)
        for wrong in ("file:///etc/passwd", "javascript:alert(1)", "kite:x", "https://"):
            self.assertRaises(ValueError, webapps.install, "x", wrong)

    def test_names_from_outside(self):
        app = webapps.install("Chat", "https://chat.test/")
        for name in (app["id"], "kite-webapp-" + app["id"], "kite-webapp-%s.desktop" % app["id"]):
            self.assertEqual(webapps.ident_of(name), app["id"])
        for name in ("", None, "../" + app["id"], "kite-webapp-none1234", "org.kiteos.Browser"):
            self.assertIsNone(webapps.ident_of(name))

    def test_the_same_address_twice(self):
        app = webapps.install("Mail", "https://mail.twice.test/box/")
        for same in ("https://mail.twice.test/box", "https://mail.twice.test/box/#top"):
            self.assertEqual(webapps.beside(same)["id"], app["id"])
        for other in ("https://mail.twice.test/", "https://mail.twice.test/box?2", "http://mail.twice.test/box", "https://twice.test/box"):
            self.assertIsNone(webapps.beside(other))
        webapps.install("Calendar", "https://cal.twice.test/", shared=False)
        self.assertIsNone(webapps.beside("https://cal.twice.test/"))            # (one with its own sign-in is in nobody's way)
        self.assertIn("Mail", webapps.with_the_browser())
        self.assertNotIn("Calendar", webapps.with_the_browser())

    def test_only_its_own_server(self):
        app = {"url": "https://chat.test/"}
        self.assertEqual(webapps.belongs(app, "https://chat.test/room/7"), "https://chat.test/room/7")
        for wrong in ("http://chat.test/", "https://chat.test:8443/", "https://other.test/", "https://chat.test@other.test/", "javascript:x", "", None):
            self.assertIsNone(webapps.belongs(app, wrong))

    def test_what_comes_after_a_removal_goes_too(self):
        """WebKit writes on for a moment after its page has gone; and a folder without a record alone is left alone."""
        gone, there, other = (webapps.install("Chat", "https://chat.test/")["id"] for _n in range(3))
        webapps.remove(gone)
        webapps.is_gone(gone)
        os.unlink(os.path.join(records.config_dir(), other + ".json"))
        webapps.is_gone(there)                      # (one of that name that is there again)
        for _late in range(2):
            os.makedirs(records.cache_dir(gone) + "/late")
            os.makedirs(records.data_dir(gone) + "/profile/sites")
            webapps.sweep()
            self.assertFalse(os.path.exists(records.data_dir(gone)) or os.path.exists(records.cache_dir(gone)))
        self.assertTrue(os.path.exists(records.data_dir(there)) and os.path.exists(records.data_dir(other)))

    def test_those_of_the_first_version(self):
        kept = store.Store(HOME + "/data/kite-browser")
        folder = HOME + "/data/kite-browser/apps"
        os.makedirs(folder, exist_ok=True)
        os.makedirs(HOME + "/data/applications", exist_ok=True)
        os.makedirs(HOME + "/config/kite", exist_ok=True)
        with open(HOME + "/config/kite/life.json", "w") as f:
            json.dump({"apps": {"org.kiteos.Browser": "checkin"}}, f)
        for old, url in (("aaaaaaaaaaaa", "https://mail.test/"), ("bbbbbbbbbbbb", "https://news.test/"), ("cccccccccccc", "file:///etc/passwd")):
            with open(folder + "/org.kiteos.Browser.app-%s.json" % old, "w") as f:
                json.dump({"name": "One " + old[0], "url": url, "scope": "x"}, f)
            open(HOME + "/data/applications/org.kiteos.Browser.app-%s.desktop" % old, "w").close()
        kept.set_site(address.place_of("https://mail.test/"), "notifications", True)
        moved = webapps.bring_over(kept)
        self.assertEqual(sorted(moved), ["org.kiteos.Browser.app-aaaaaaaaaaaa", "org.kiteos.Browser.app-bbbbbbbbbbbb"])
        mail, news = (webapps.read(moved["org.kiteos.Browser.app-" + n * 12]) for n in "ab")
        self.assertEqual((mail["shared"], mail["background"], news["background"], mail["url"]), (True, "times", "off", "https://mail.test/"))
        self.assertFalse(os.path.exists(folder))
        self.assertFalse([n for n in os.listdir(HOME + "/data/applications") if n.startswith("org.kiteos.Browser.app")])
        self.assertEqual(webapps.bring_over(kept), {})
        webapps.write_moved(moved)
        kept.close()

    def test_words_shared(self):
        app = webapps.install("Chat", "https://chat.test/")
        self.assertIsNone(share.address(app, "hello"))
        how = share.of_manifest({"share_target": {"action": "/share?x=1", "params": {"title": "t", "text": "w", "url": "u"}}}, "https://chat.test/m.json")
        share.keep(app, how)
        self.assertEqual(share.address(app, "A kite & a dog\nhttps://news.test/a?b=1"),
                         "https://chat.test/share?x=1&t=A%20kite%20%26%20a%20dog&w=A%20kite%20%26%20a%20dog&u=https%3A%2F%2Fnews.test%2Fa%3Fb%3D1")
        self.assertEqual(share.address(app, "only words"), "https://chat.test/share?x=1&w=only%20words")
        for wrong in ({"action": "https://other.test/", "params": {"text": "w"}}, {"action": "/s", "method": "POST", "params": {"text": "w"}},
                      {"action": "/s", "params": {"text": "w&x="}}, {"action": "/s"}, "x"):
            self.assertIsNone(share.of_manifest({"share_target": wrong}, "https://chat.test/m.json"))


if __name__ == "__main__":
    unittest.main()
