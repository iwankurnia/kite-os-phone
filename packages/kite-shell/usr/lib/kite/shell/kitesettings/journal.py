"""Settings > Troubleshoot > System log without the screen: reading the
systemd journal as JSON, and filtering what was read.

    journal_argv(boot, priority, limit, root)   the journalctl command line
    read(argv)                   (entries, error, full): run it and parse it
    parse_lines(lines)           [Entry] from `journalctl --output=json`
    filter_entries(entries, text, source)
    sources(entries)             [(name, count)] for the app or service filter
    system_readable()            whether this account can read system messages
    kite_logs()                  KiteOS's own session logs that exist

Who can read what: an account in neither the adm nor the systemd-journal
group reads only its own messages (its apps and its user services).
`journalctl --system` then fails with "No journal files were opened due to
insufficient permissions", which is how system_readable() tells. System
messages are then read once through pkexec (a password question) and
journalctl exits at once: no root process is left running.

Nothing here runs by itself: the page calls read() when it is opened, when a
choice changes or when Refresh is pressed. No --follow, no timer.
"""
import datetime
import json
import os
import subprocess

from . import util

LIMIT = 2000             # entries read at a time ("Show more" reads LIMIT more)
SHOWN = 200              # rows put on screen at a time (GTK rows are not free on a small computer)

PRIORITY_NAMES = ("Emergency", "Alert", "Critical", "Error", "Warning", "Notice", "Info", "Debug")
# (id, label, journalctl -p)
LEVELS = (("errors", "Errors", 3), ("warnings", "Warnings and errors", 4), ("all", "Everything", 7))
DEFAULT_LEVEL = "warnings"
# (id, label, journalctl -b)
BOOTS = (("this", "This start", 0), ("before", "The start before", -1))
DEFAULT_BOOT = "this"

# pkexec's own exit statuses (pkexec(1))
PKEXEC_DISMISSED = 126
PKEXEC_REFUSED = 127

# units that say nothing about which app wrote a message
_DULL_UNITS = ("init.scope",)


def level_priority(level_id):
    return next((p for i, _l, p in LEVELS if i == level_id), 4)


def boot_number(boot_id):
    return next((b for i, _l, b in BOOTS if i == boot_id), 0)


# --------------------------------------------------------------- commands --
def journal_argv(boot=0, priority=4, limit=LIMIT, root=False, boot_ids=None):
    """journalctl's command line: newest first (-r), at most LIMIT entries,
    every field in full (--all: long fields are not left out as null).
    BOOT_IDS (a list of boot ids) reads those starts in one go instead of
    BOOT; ROOT reads through pkexec."""
    argv = ["journalctl", "--output=json", "--all", "--no-pager", "--quiet", "-r",
            "-p", str(int(priority)), "-n", str(int(limit))]
    if boot_ids:
        argv += ["_BOOT_ID=%s" % b for b in boot_ids]          # the same field twice: either
    else:
        argv += ["-b", str(int(boot))]
    return (["pkexec"] + argv) if root else argv


SYSTEM_CHECK = ["journalctl", "--system", "-n", "0", "--quiet", "--no-pager"]
BOOTS_LIST = ["journalctl", "--list-boots", "-n", "2", "--output=json", "--quiet", "--no-pager"]


def run(argv, timeout=60):
    """(exit status, stdout, stderr) of a command, decoded; (127, "", why)
    when it cannot be run. TIMEOUT None waits for ever (a password question)."""
    try:
        r = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout)
        return (r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace"))
    except FileNotFoundError:
        return 127, "", "%s is not installed on this computer." % argv[0]
    except subprocess.TimeoutExpired:
        return 124, "", "It did not finish within %d seconds." % timeout
    except (OSError, subprocess.SubprocessError) as e:
        return 127, "", str(e)


def system_readable(runner=None):
    """Whether this account reads the system's messages without a password
    (root, or the adm or systemd-journal group)."""
    rc, _out, _err = (runner or run)(SYSTEM_CHECK, timeout=20)
    return rc == 0


def last_boots(runner=None):
    """The ids of this start and the one before, newest first; [] when
    journalctl cannot say."""
    rc, out, _err = (runner or run)(BOOTS_LIST, timeout=20)
    if rc != 0:
        return []
    try:
        boots = json.loads(out)
    except ValueError:
        return []
    boots = [b for b in boots if isinstance(b, dict) and b.get("boot_id")]
    boots.sort(key=lambda b: b.get("index", 0), reverse=True)
    return [b["boot_id"] for b in boots[:2]]


def read(argv, runner=None):
    """Run journalctl ARGV: (entries, error, full). ERROR is "" or why
    nothing could be read; FULL says the limit was reached (there may be
    more). A start that is not in the journal is not an error: no entries."""
    root = argv[:1] == ["pkexec"]
    rc, out, err = (runner or run)(argv, timeout=None if root else 120)
    entries = parse_lines(out.splitlines())
    limit = int(argv[argv.index("-n") + 1]) if "-n" in argv else 0
    error = ""
    if rc != 0 and not entries:
        last = next((line.strip() for line in reversed(err.splitlines()) if line.strip()), "")
        if root and rc == PKEXEC_DISMISSED:
            error = "The password question was cancelled."
        elif root and rc == PKEXEC_REFUSED:
            error = last or "It was not allowed, or the password was not accepted."
        elif "boot" in last.lower() and ("no journal boot entry" in last.lower() or "not available" in last.lower()):
            error = ""                                       # that start was not kept: nothing to show
        else:
            error = last or "journalctl stopped with error %d." % rc
    return entries, error, bool(limit) and len(entries) >= limit


# ---------------------------------------------------------------- parsing --
def field_text(value):
    """A journal field's value as text. journalctl gives a string, a list of
    byte values for data that is not valid UTF-8 or has control
    characters, a list of those when a field appears more than once, or
    null for a field it left out."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        if all(isinstance(v, int) for v in value):
            try:
                return bytes(v & 0xFF for v in value).decode("utf-8", "replace")
            except (TypeError, ValueError):
                return ""
        return "\n".join(field_text(v) for v in value)
    return str(value)


class Entry:
    """One journal entry: FIELDS (every field as text) and what the list
    shows: TIME (seconds since 1970), PRIORITY (0-7), SOURCE, MESSAGE,
    UNITS (the services it came from), BOOT."""
    __slots__ = ("fields", "time", "priority", "source", "message", "units", "boot", "words")

    def __init__(self, fields):
        self.fields = fields
        try:
            self.time = int(fields.get("__REALTIME_TIMESTAMP") or fields.get("_SOURCE_REALTIME_TIMESTAMP")
                            or 0) / 1e6
        except ValueError:
            self.time = 0.0
        try:
            self.priority = max(0, min(7, int(fields.get("PRIORITY", "6"))))
        except ValueError:
            self.priority = 6
        units = []
        for key in ("_SYSTEMD_USER_UNIT", "_SYSTEMD_UNIT", "UNIT", "USER_UNIT"):
            unit = fields.get(key, "")
            if unit and unit not in units and unit not in _DULL_UNITS and not unit.startswith("user@") \
                    and not unit.endswith(".scope"):
                units.append(unit)
        self.units = tuple(units)
        self.source = fields.get("SYSLOG_IDENTIFIER") or fields.get("_COMM") or \
            (units[0] if units else "") or ("kernel" if fields.get("_TRANSPORT") == "kernel" else "")
        self.message = fields.get("MESSAGE", "")
        self.boot = fields.get("_BOOT_ID", "")
        self.words = None

    @property
    def sources(self):
        """The names the app or service filter knows this entry by."""
        out = [self.source] if self.source else []
        return out + [u for u in self.units if u not in out]

    def text(self):
        """Lower-case words the search looks in (worked out once)."""
        if self.words is None:
            self.words = ("%s %s %s" % (self.message, " ".join(self.sources), PRIORITY_NAMES[self.priority])).lower()
        return self.words

    def __repr__(self):
        return "Entry(%r, %r)" % (self.source, self.message[:40])


def parse_entry(obj):
    """An Entry from one decoded JSON object; None for anything else."""
    if not isinstance(obj, dict):
        return None
    return Entry({str(k): field_text(v) for k, v in obj.items()})


def parse_lines(lines):
    """Entries from `journalctl --output=json` (one object a line) or
    --output=json-seq (each line led by a record separator). Lines that are
    not JSON are skipped."""
    out = []
    for line in lines:
        if isinstance(line, bytes):
            line = line.decode("utf-8", "replace")
        line = line.strip().lstrip("\x1e")
        if not line or line[0] != "{":
            continue
        try:
            entry = parse_entry(json.loads(line))
        except ValueError:
            continue
        if entry is not None:
            out.append(entry)
    return out


# -------------------------------------------------------------- filtering --
def sources(entries):
    """[(name, count)] of the apps and services in ENTRIES, the most
    talkative first, then by name."""
    counts = {}
    for entry in entries:
        for name in entry.sources:
            counts[name] = counts.get(name, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))


def filter_entries(entries, text="", source=None, priority=7):
    """The entries that have every word of TEXT (in the message, the app or
    service or the level's name; any case), come from SOURCE (None: any) and
    are at PRIORITY or more urgent."""
    words = (text or "").lower().split()
    out = []
    for entry in entries:
        if entry.priority > priority:
            continue
        if source and source not in entry.sources:
            continue
        if words:
            hay = entry.text()
            if not all(w in hay for w in words):
                continue
        out.append(entry)
    return out


# ------------------------------------------------------------------ words --
def time_label(seconds, now=None):
    """10:12:05 today, "8 Dec 10:12:05" on another day, local time (12 hours if chosen)."""
    if not seconds:
        return ""
    when = datetime.datetime.fromtimestamp(seconds)
    now = now or datetime.datetime.now()
    if when.date() == now.date():
        return util.kitetime.clock(when, seconds=True)
    return util.kitetime.at("%-d %b ", when, seconds=True)


def level_name(priority):
    return PRIORITY_NAMES[max(0, min(7, int(priority)))]


def line(entry):
    """One entry as one line of text (for the report): time, level, source,
    message; a message of several lines goes on, indented."""
    when = datetime.datetime.fromtimestamp(entry.time).strftime("%Y-%m-%d %H:%M:%S") if entry.time else "-"
    source = entry.source or "-"
    if entry.units and entry.units[0] != source:
        source = "%s (%s)" % (source, entry.units[0])
    message = entry.message.rstrip("\n").replace("\n", "\n    ")
    return "%s  %-8s  %s: %s" % (when, level_name(entry.priority).lower(), source, message)


def details(entry):
    """Every field of ENTRY, for "Show the whole entry" and Copy: what the
    list shows first, then every field by name."""
    head = ["Time: %s" % (datetime.datetime.fromtimestamp(entry.time).strftime("%Y-%m-%d %H:%M:%S.%f")
                          if entry.time else "unknown"),
            "Level: %s (%d)" % (level_name(entry.priority), entry.priority),
            "From: %s" % (", ".join(entry.sources) or "unknown"),
            "", entry.message, ""]
    for key in sorted(entry.fields):
        value = entry.fields[key]
        if "\n" in value:
            value = value.replace("\n", "\n    ")
        head.append("%s=%s" % (key, value))
    return "\n".join(head)


# ---------------------------------------------------------- KiteOS's logs --
def kite_logs(home=None):
    """[(name, path, what it is)] of KiteOS's own session logs that exist: what the
    desktop session (Wayfire) and the shell wrote, the copies from the start
    before (.old), the shell's last crash, and where the window manager crashed (the newest three times)."""
    home = home or os.path.expanduser("~")
    state = os.environ.get("XDG_STATE_HOME") or os.path.join(home, ".local", "state")
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(home, ".cache")
    candidates = (("session.log", os.path.join(state, "kite", "session.log"), "The desktop session"),
                  ("session.log.old", os.path.join(state, "kite", "session.log.old"),
                   "The desktop session, the start before"),
                  ("shell.log", os.path.join(cache, "kite", "shell.log"), "The taskbar, Start and notifications"),
                  ("shell.log.old", os.path.join(cache, "kite", "shell.log.old"),
                   "The taskbar, Start and notifications, the start before"),
                  ("shell-crash.log", os.path.join(cache, "kite", "shell-crash.log"), "The shell's last crash"))
    try:
        crashes = sorted((n for n in os.listdir(os.path.join(state, "kite")) if n.startswith("wayfire-crash-")), reverse=True)[:3]
    except OSError:
        crashes = []
    candidates += tuple((n, os.path.join(state, "kite", n), "Where the desktop stopped unexpectedly") for n in crashes)
    return [(name, path, what) for name, path, what in candidates if os.path.isfile(path)]


def tail_text(path, max_bytes=1 << 20):
    """The last MAX_BYTES of a text file (from the start of a line), "" when
    it cannot be read."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - max_bytes))
            data = f.read()
    except OSError:
        return ""
    if size > max_bytes:
        cut = data.find(b"\n")
        data = data[cut + 1:] if cut >= 0 else data
    return data.decode("utf-8", "replace")
