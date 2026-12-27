#!/usr/bin/env python3
"""The list of downloads in the store, the list of known fraud, what is told to CUPS: plain data, no WebKit. Runs anywhere."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PARTS = os.path.join(HERE, "../../kiteos/src/packages/kite-browser/usr/lib/kite/browser/kitebrowser")
sys.dont_write_bytecode = True


def part(name):
    spec = importlib.util.spec_from_file_location("kb_" + name, os.path.join(PARTS, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fraud, store = part("fraud"), part("store")
LIST = """! Title: Phishing URL Blocklist
! Updated: 2026-12-26T12:02:27Z
bank.example-login.test
||forms.example.test/d/e/1FAIpQLSe-x/viewform?a=1&amp;b=2^$all
||short.test/3zpd6BH^$all
||Upper.Example.test/Path/^$all
||203.0.113.9:8080/x^$all
203.0.113.7
[::ffff:b2a2:ecde]
nonsense line with words
"""


def test_entries():
    assert [e for e in map(fraud.entry, LIST.splitlines()) if e] == [
        "bank.example-login.test", "forms.example.test/d/e/1FAIpQLSe-x/viewform?a=1&b=2", "short.test/3zpd6BH", "upper.example.test/Path", "203.0.113.9/x", "203.0.113.7"]


def test_lookups():
    with tempfile.TemporaryDirectory() as folder:
        os.makedirs(folder + "/lists")
        known = fraud.Fraud(folder)
        assert not known.knows("https://bank.example-login.test/")          # no list: nothing is known, nothing breaks
        with open(known.source, "w", encoding="utf-8") as f:
            f.write(LIST)
        # as the browser does it: a program of its own
        said = subprocess.run([sys.executable, "-I", os.path.join(PARTS, "fraud.py"), known.source, known.path], capture_output=True, text=True, check=True)
        assert said.stdout.strip() == "6"
        known.load()
        assert os.path.getsize(known.path) == 6 * fraud.SIZE == 48
        for url in ("https://bank.example-login.test/", "http://www.bank.example-login.test/a/b?c#d", "https://short.test/3zpd6BH", "https://short.test/3zpd6BH?x=1",
                    "https://short.test/3zpd6BH/more", "https://forms.example.test/d/e/1FAIpQLSe-x/viewform?a=1&b=2", "https://upper.example.test/Path",
                    "https://upper.example.test/Path/", "http://203.0.113.7/", "https://BANK.example-login.test./"):
            assert known.knows(url), url
        for url in ("https://example-login.test/", "https://short.test/", "https://short.test/3zpd6BHx", "https://short.test/other", "https://forms.example.test/d/e/other/viewform",
                    "https://notbank.example-login.test.example.org/", "https://news.test/?u=bank.example-login.test", "ftp://bank.example-login.test/", "about:blank",
                    "https://[::1/", "", "https://upper.example.test/path"):
            assert not known.knows(url), url
        known.passed.add("bank.example-login.test")
        assert not known.knows("https://bank.example-login.test/a")


def test_a_list_is_looked_at_before_it_is_used():
    good = "! Title: Phishing URL Blocklist\n" + "".join("a%d.test\n" % n for n in range(3000))
    assert fraud.check(good) is None
    assert fraud.check(good.replace("Phishing URL", "Another"))
    assert fraud.check("<html>404</html>") and fraud.check(LIST)
    assert fraud.check(good, "a.test\n" * 20000) and fraud.check(good, good) is None


def test_downloads_are_kept():
    with tempfile.TemporaryDirectory() as folder:
        s = store.Store(folder)
        one = s.download(None, 100.0, "a.test", "https://a.test/x", "/d/x.zip", "x.zip", 0, "running", "")
        two = s.download(None, 200.0, "b.test", "https://b.test/y", "/d/y.zip", "y.zip", 0, "running", "")
        assert one and two and one != two
        assert s.download(one, 100.0, "a.test", "", "/d/x.zip", "x.zip", 5, "done", "") == one
        s.close()
        s = store.Store(folder)
        assert [(r[0], r[5], r[7], r[3]) for r in s.downloads()] == [(two, "y.zip", "running", "https://b.test/y"), (one, "x.zip", "done", "")]
        s.forget_downloads([two])
        assert [r[0] for r in s.downloads()] == [one]
        # an address that has gone from the list has gone from the file, too
        s.close()
        with open(os.path.join(folder, "browser.db"), "rb") as f:
            assert b"b.test/y" not in f.read()
        s = store.Store(folder)
        now = time.time()
        for n in range(store.DOWNLOADS + 30):
            s.download(None, now - n, "a.test", "", "/d/%d" % n, str(n), 1, "done", "")
        s.tidy()
        kept = s.db.execute("SELECT count(*) FROM downloads").fetchone()[0]
        assert kept == store.DOWNLOADS, kept                                # the newest stay; the one of 1970 is over age
        s.close()


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok  ", name)
