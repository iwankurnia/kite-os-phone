"""Small shared helpers for Machines (no GTK).

    size(n)                  "1.4 GB" (decimal, as Files and Docker Desktop)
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
