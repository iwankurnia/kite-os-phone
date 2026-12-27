"""Pages that are known for fraud: a warning before one of them, looked up on this phone. No address is sent anywhere.

The list is malware-filter's "Phishing URL Blocklist" (CC BY-SA 4.0), put together twice a day from what OpenPhish, PhishTank and
IPThreat have checked, without the hosts that very many people use. The phone fetches it from its makers with the lists of
advertisements, at most once a day. It is a list of yesterday: most such pages live for hours. So it stops some, and says nothing
of the others; the browser says so in Settings.

Of each entry eight bytes of a hash are kept, sorted, in a file that is mapped and searched by halves: 38,000 entries are 300 kB
on the disk and a page or two of them in memory. One address in some hundred billion would be taken for another.

As a program (without GTK, so that a phone's screen does not wait for it):   fraud.py LIST OUT"""
import hashlib
import html
import mmap
import os
import re
import sys
import urllib.parse

ADDRESS = "https://malware-filter.gitlab.io/malware-filter/phishing-filter.txt"
TITLE = "Phishing URL Blocklist"
LEAST = 2000                    # entries; with fewer something is wrong
SIZE = 8


def key(text):
    return hashlib.blake2b(text.encode("utf-8", "surrogatepass"), digest_size=SIZE).digest()


def entry(line):
    """"host" or "host/path" of a line of the list, or None."""
    line = line.strip()
    if not line or line[0] in "!#[":
        return None
    line = html.unescape(line.removeprefix("||").removesuffix("$all").removesuffix("^"))
    found = re.fullmatch(r"([a-z0-9._-]+\.[a-z0-9-]+|[0-9.]+)(:\d+)?(/\S*)?", line, re.I)
    if not found:
        return None
    path = (found[3] or "").rstrip("/")
    return found[1].lower() + (path if len(path) > 1 else "")


def check(text, old=None):
    """What is wrong with a list that was fetched, or None."""
    if not re.search(r"^! Title: *%s\s*$" % re.escape(TITLE), text[:2000], re.M):
        return "it has another title"
    count = sum(1 for line in text.splitlines() if line and line[0] != "!")
    if count < LEAST:
        return "it is nearly empty"
    if old and count < sum(1 for line in old.splitlines() if line and line[0] != "!") // 4:
        return "most of it is gone"
    return None


def make(source, out):
    """The hashes of the list SOURCE in the file OUT. Returns how many."""
    with open(source, encoding="utf-8", errors="replace") as f:
        keys = sorted({key(e) for e in map(entry, f) if e})
    with open(out + ".new", "wb") as f:
        f.write(b"".join(keys))
        f.flush()
        os.fsync(f.fileno())
    os.replace(out + ".new", out)
    return len(keys)


def forms(url):
    """Everything under which URL could stand in the list: its host and those above it, alone and with the beginnings of its path."""
    try:
        parts = urllib.parse.urlsplit(url)
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return []
    if parts.scheme not in ("http", "https") or not host:
        return []
    labels = host.split(".")
    hosts = [host] if re.fullmatch(r"[0-9.]+|.*:.*", host) else [".".join(labels[n:]) for n in range(max(1, len(labels) - 1))]
    path = parts.path + ("?" + parts.query if parts.query else "")
    # an entry ends where a word of the address ends
    ends = [m.start() for m in re.finditer(r"[^A-Za-z0-9_.%-]", path) if m.start() > 0][:40]
    starts = [path[:n].rstrip("/") for n in ends] + ([path.rstrip("/")] if path else [])
    return hosts + [h + s for h in hosts[:4] for s in dict.fromkeys(starts) if len(s) > 1]


class Fraud:
    def __init__(self, folder):
        self.folder, self.path = folder, os.path.join(folder, "fraud")
        self.source = os.path.join(folder, "lists", "fraud.txt")
        self.data, self.count = None, 0
        self.passed = set()                     # hosts somebody wants to see all the same, until the browser ends
        self.load()

    def load(self):
        try:
            with open(self.path, "rb") as f:
                size = os.fstat(f.fileno()).st_size
                self.data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) if size and size % SIZE == 0 else None
                self.count = size // SIZE if self.data else 0
        except OSError:
            self.data, self.count = None, 0

    def _has(self, wanted):
        low, high = 0, self.count
        while low < high:
            middle = (low + high) // 2
            found = self.data[middle * SIZE:(middle + 1) * SIZE]
            if found == wanted:
                return True
            if found < wanted:
                low = middle + 1
            else:
                high = middle
        return False

    def knows(self, url):
        """Is URL, or the site it is on, in the list?"""
        found = forms(url) if self.data is not None else []
        return bool(found) and found[0] not in self.passed and any(self._has(key(form)) for form in found)


if __name__ == "__main__":
    print(make(*sys.argv[1:3]))
