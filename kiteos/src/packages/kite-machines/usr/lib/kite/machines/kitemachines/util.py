"""Small shared helpers for Machines (no GTK).

    size(n)                  "1.4 GB" (decimal, as Files and Docker Desktop)
    memory(n)                "512 MB" (of 1024: memory, not disks)
    ago(when, now)           "3 min ago", "2 days ago"
    duration(seconds)        "3 hours" (for "Up 3 hours")
    short_id(id)             the first 12 characters of a container/image id
    plural(n, word)          "1 container", "3 containers"
"""
import time


def size(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return ""
    if n < 0:
        return ""
    for unit in ("B", "kB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            if unit == "B":
                return "%d B" % n
            return ("%.1f %s" % (n, unit)) if n < 10 else ("%d %s" % (round(n), unit))
        n /= 1000.0
    return ""


def memory(n):
    """Memory as computers count it (1 GB is 1024 MB), so a limit of 64 MB reads "64 MB"."""
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%d B" % n if unit == "B" else "%.1f %s" % (n, unit) if n < 9.95 and n != int(n) else "%d %s" % (round(n), unit)
        n /= 1024.0
    return ""


def duration(seconds):
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "%d second%s" % (seconds, "" if seconds == 1 else "s")
    for span, word in ((86400 * 365, "year"), (86400 * 30, "month"), (86400 * 7, "week"),
                       (86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= span:
            n = seconds // span
            return "%d %s%s" % (n, word, "" if n == 1 else "s")
    return ""


def ago(when, now=None):
    if not when:
        return ""
    seconds = int((now or time.time()) - when)
    if seconds < 60:
        return "just now"
    return duration(seconds) + " ago"


def short_id(ident):
    ident = (ident or "")
    if ident.startswith("sha256:"):
        ident = ident[7:]
    return ident[:12]


def plural(n, word, words=None):
    return "%d %s" % (n, word if n == 1 else (words or word + "s"))


class Pattern:
    """A regular expression from somebody's keyboard, whatever the case. GLib's
    (PCRE), not Python's: it gives up on one that would take for ever
    ("(a+)+$"), where Python's holds the whole window. ValueError with words."""

    def __init__(self, text):
        from gi.repository import GLib
        self.no_start = GLib.RegexMatchFlags.NOTBOL
        try:
            self.regex = GLib.Regex.new(text, GLib.RegexCompileFlags.CASELESS, 0)
        except GLib.Error:
            raise ValueError("Not a pattern") from None

    def found(self, line):
        """[(first, last)] in LINE, in characters; empty matches are left out."""
        out, at = [], 0
        while at < len(line):
            # (not match_full(): from Python it gets a wrong length and reads past the line)
            hit, info = self.regex.match(line[at:], self.no_start if at else 0)
            if not hit:
                break
            _ok, first, last = info.fetch_pos(0)            # in bytes
            rest = line[at:].encode("utf-8", "replace")
            first, last = (at + len(rest[:n].decode("utf-8", "replace")) for n in (first, last))
            if last > first:
                out.append((first, last))
            at = max(last, at + 1)
        return out
