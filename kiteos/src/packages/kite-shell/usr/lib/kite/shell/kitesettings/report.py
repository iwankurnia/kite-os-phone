"""Settings > Troubleshoot > Report a problem without the screen: collect
what a helper needs, take out what is personal, save it as one zip.

    make_report(keys, ...)       collect -> sanitise -> zip; returns (path, notes)
    collect(keys, ...)           {name in the zip: text} and notes for the README
    Scrubber(...)(text)          the same text with personal details taken out
    report_folder(), report_name(now)

Nothing is sent anywhere: the zip is saved on the desktop (the XDG desktop
folder, else the home folder) and the person decides whom to give it to.

What is left out (Scrubber): the home folder's path (becomes ~), the account
name and the person's full name, the computer's name, serial numbers (the
firmware's when this account can read them, the battery's, and any
"serial: ..." or "SerialNumber=..." in a log), MAC addresses, the names of
Wi-Fi networks (those NetworkManager knows or sees, and any "SSID '...'" in a
log), and the machine id. IP addresses and the names of apps are kept: they
say what went wrong and identify nobody on their own.

Crash records from earlier starts (pstore_files): when the kernel stops
the computer (a panic) or hits a serious error (an oops), it saves its last
messages where they survive the restart: in the firmware's EFI variables
(efi_pstore, most computers), in a reserved piece of memory (ramoops, some
Chromebooks) or in the ACPI error store (ERST). At the next start
systemd-pstore moves them to /var/lib/systemd/pstore (kite-system makes
them readable by administrators' accounts, the sudo group, and
systemd-tmpfiles removes them after 14 days). Only the newest few are taken,
scrubbed like the rest; when there are none, or this account cannot read
them, the README says so.

Every step takes RUNNER (argv, timeout -> (status, out, err), as
journal.run) and paths, so the tests run it on made-up input.
"""
import datetime
import os
import pwd
import re
import socket
import zipfile

from . import journal, sysinfo, util

# (key, title, what it holds): the checklist shown before saving
SECTIONS = (
    ("facts", "About this computer",
     "KiteOS version, kernel, computer model, processor, memory, free disk space, power mode, battery, the "
     "graphics chip and its settings, the fixes for this computer and the versions of the KiteOS packages."),
    ("failed", "Services that failed", "Background services that stopped with an error."),
    ("journal", "Warnings and errors",
     "Messages from this start and the one before."),
    ("kitelogs", "KiteOS session logs", "What the desktop session and the shell wrote while they ran."),
    ("crashes", "Crash list", "Apps that crashed and when (only the list: no memory contents)."),
    ("pstore", "Crash records from earlier starts",
     "The kernel's last messages, saved when the computer stopped unexpectedly or the kernel hit a serious "
     "error (the last 14 days)."),
)
SECTION_KEYS = tuple(s[0] for s in SECTIONS)

DMI_FIELDS = ("sys_vendor", "product_name", "product_version", "product_family", "board_vendor",
              "board_name", "bios_vendor", "bios_version", "bios_date")
SERIAL_FILES = ("product_serial", "board_serial", "chassis_serial", "product_uuid")   # left OUT, and scrubbed
JOURNAL_LIMIT = 5000           # warnings and errors kept, for the two starts together
LOG_BYTES = 1 << 20            # the end of each KiteOS log (1 MB)
RELEASE_FILE = "/var/lib/kite/release"
PSTORE_DIR = "/var/lib/systemd/pstore"                          # systemd-pstore's archive
PSTORE_BACKEND = "/sys/module/pstore/parameters/backend"         # where this computer keeps them ("" none)
PSTORE_RECORDS = 5             # the newest records taken
PSTORE_BYTES = 256 << 10       # the end of each record
# What a record holds, from the kernel's first line ("Panic#1 Part1"):
# kmsg_dump's reasons. A panic stopped the computer; an oops may not have.
_PSTORE_REASON = re.compile(r"\b(Panic|Oops|Emergency|Shutdown|Restart|Halt|Poweroff)#\d+ Part\d+")
PSTORE_KINDS = {"Panic": "the computer stopped (kernel panic)",
                "Oops": "a serious kernel error (the computer may have kept running)",
                "Emergency": "an emergency restart"}
# files systemd-pstore leaves as they are (ramoops; dmesg-efi parts are joined into dmesg.txt)
_PSTORE_LOOSE = ("dmesg-", "console-", "pmsg-", "ftrace-")
GPU_QUIRKS = "/usr/lib/kite/shell/kite-gpu-quirks"     # the chip and its settings (kite-shell)
QUIRKS = "/usr/bin/kite-quirks"                        # fix packages for this computer (kite-system)

# names that are words in their own right: never replaced (a live session's account is "kite")
COMMON_NAMES = {"kite", "user", "live", "root", "admin", "guest", "test", "debian", "kiteos", "home", "demo"}


# ---------------------------------------------------------------- the file --
def report_name(now=None):
    now = now or datetime.datetime.now()
    return now.strftime("KiteOS problem report %Y-%m-%d %H.%M.zip")


def unique_path(folder, name):
    """FOLDER/NAME, or "NAME (2).zip" ... when that is taken."""
    path = os.path.join(folder, name)
    stem, ext = os.path.splitext(name)
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, "%s (%d)%s" % (stem, n, ext))
        n += 1
    return path


def desktop_dir(home=None, config_home=None):
    """The XDG desktop folder (user-dirs.dirs) when it exists, else None."""
    home = home or os.path.expanduser("~")
    config_home = config_home or os.environ.get("XDG_CONFIG_HOME") or os.path.join(home, ".config")
    text = util.read_text(os.path.join(config_home, "user-dirs.dirs"))
    m = re.search(r'^\s*XDG_DESKTOP_DIR\s*=\s*"?([^"\n]*)"?\s*$', text, re.M)
    folder = None
    if m:
        value = m.group(1).replace("$HOME", home).replace("${HOME}", home)
        if value.startswith("/") and os.path.normpath(value) != os.path.normpath(home):
            folder = value
    if folder is None:
        folder = os.path.join(home, "Desktop")
    return folder if os.path.isdir(folder) else None


def report_folder(home=None, config_home=None):
    home = home or os.path.expanduser("~")
    return desktop_dir(home, config_home) or home


# ------------------------------------------------------------- sanitising --
# "aa:bb:cc:dd:ee:ff", "aa-bb-...", and BlueZ's and UPower's "dev_AA_BB_CC_DD_EE_FF"
_MAC = re.compile(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}([:_-]))(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}(?![0-9A-Fa-f])")
# "serial: X", "Serial Number = X", "SerialNumber: X", "serial_number=X" (a ":" or "=" is needed:
# "serial8250" or "serial port" are not serial numbers)
_SERIAL = re.compile(r"(?i)\b((?:serial(?:[ _-]?(?:number|no\.?|num))?|iserial)[\"']?\s*[:=]\s*)"
                     r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;)\]}]+)")
_SSID = re.compile(r"(?i)(\bs?ssid[\"']?\s*[:=]?\s*)(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;)\]}]+)")
_MACHINE_ID = re.compile(r"(?i)\b(_?MACHINE_ID\s*[=:]\s*)[0-9a-f]{32}\b")


def _quoted(value, replacement):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[0] + replacement + value[0]
    return replacement


def _word(text):
    return re.compile(r"(?<![\w.-])%s(?![\w])" % re.escape(text), re.I)


class Scrubber:
    """Takes personal details out of text. HOME becomes ~; NAMES (the
    account name, the full name) become "user"; HOSTS (the computer's name)
    become "computer"; SECRETS (serial numbers, ids read elsewhere) and
    NETWORKS (Wi-Fi names) are replaced wherever they appear; MAC addresses
    and serial numbers and SSIDs written as "serial: X" / "SSID 'X'" are
    found by their shape."""

    def __init__(self, home="", names=(), hosts=(), secrets=(), networks=(), machine_id=""):
        self.home = home.rstrip("/") if home and home.rstrip("/") not in ("", "/root") else ""
        self.names = sorted({n for n in names if n and len(n) >= 3 and n.lower() not in COMMON_NAMES},
                            key=len, reverse=True)
        self.hosts = sorted({h for h in hosts if h and len(h) >= 3 and h.lower() not in ("localhost", "kiteos")},
                            key=len, reverse=True)
        self.secrets = sorted({s for s in secrets if s and len(s.strip()) >= 4}, key=len, reverse=True)
        # a short Wi-Fi name ("Home") is a word too: only its "SSID 'Home'" shape is caught
        self.networks = sorted({n for n in networks if n and len(n) >= 4}, key=len, reverse=True)
        self.machine_id = machine_id if machine_id and len(machine_id) >= 16 else ""

    def __call__(self, text):
        if not text:
            return text
        if self.home:
            text = re.sub(re.escape(self.home) + r"(?=/|\b|$)", "~", text)
        for secret in self.secrets:
            text = text.replace(secret, "[serial]")
        if self.machine_id:
            text = text.replace(self.machine_id, "[machine-id]")
        text = _MACHINE_ID.sub(lambda m: m.group(1) + "[machine-id]", text)
        text = _SERIAL.sub(lambda m: m.group(1) + _quoted(m.group(2), "[serial]"), text)
        text = _MAC.sub(lambda m: "XX{0}XX{0}XX{0}XX{0}XX{0}XX".format(m.group(1)), text)
        for network in self.networks:
            text = text.replace(network, "[network]")
        text = _SSID.sub(lambda m: m.group(1) + _quoted(m.group(2), "[network]"), text)
        for host in self.hosts:
            text = _word(host).sub("computer", text)
        for name in self.names:
            text = _word(name).sub("user", text)
        return text


def nm_split(line):
    """The fields of one line of `nmcli -t` (":" between fields, "\\:" and
    "\\\\" inside them)."""
    fields, current, escape = [], [], False
    for ch in line:
        if escape:
            current.append(ch)
            escape = False
        elif ch == "\\":
            escape = True
        elif ch == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(ch)
    fields.append("".join(current))
    return fields


def wifi_names(runner=None):
    """The Wi-Fi networks NetworkManager has saved or sees now (no scan)."""
    runner = runner or journal.run
    names = set()
    rc, out, _err = runner(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"], timeout=10)
    if rc == 0:
        for line in out.splitlines():
            parts = nm_split(line)
            if len(parts) >= 2 and parts[1] == "802-11-wireless":
                names.add(parts[0])
    rc, out, _err = runner(["nmcli", "-t", "-f", "SSID", "device", "wifi", "list", "--rescan", "no"], timeout=10)
    if rc == 0:
        for line in out.splitlines():
            name = nm_split(line)[0]
            if name and name != "--":
                names.add(name)
    return names


def make_scrubber(runner=None, home=None, dmi=None):
    """A Scrubber for this account on this computer."""
    runner = runner or journal.run
    home = home or os.path.expanduser("~")
    names = set()
    try:
        entry = pwd.getpwuid(os.getuid())
        names.add(entry.pw_name)
        real = (entry.pw_gecos or "").split(",")[0].strip()
        if real:
            names.add(real)
    except KeyError:
        pass
    names.add(os.path.basename(home.rstrip("/")))
    host = socket.gethostname()
    hosts = {host, host.split(".")[0]}
    dmi = dmi or os.path.join(sysinfo._sys(), "class/dmi/id")
    secrets = {util.read_text(os.path.join(dmi, f)).strip() for f in SERIAL_FILES}
    rc, upower, _err = runner(["upower", "-d"], timeout=15)          # the battery's serial number
    secrets |= set(re.findall(r"(?im)^\s*serial:\s*(\S+)\s*$", upower if rc == 0 else ""))
    secrets = {s for s in secrets if s.lower() not in sysinfo.JUNK}
    machine_id = util.read_text("/etc/machine-id").strip()
    return Scrubber(home=home, names=names, hosts=hosts, secrets=secrets, networks=wifi_names(runner),
                    machine_id=machine_id)


# -------------------------------------------------------------- collecting --
def upower_summary(text):
    """`upower -d` without its history and statistics tables and without
    serial numbers."""
    out, skip_deeper = [], None
    for raw in text.splitlines():
        indent = len(raw) - len(raw.lstrip())
        stripped = raw.strip()
        if skip_deeper is not None:
            if stripped and indent > skip_deeper:
                continue
            skip_deeper = None
        if stripped.startswith(("History (", "Statistics (")):
            skip_deeper = indent
            continue
        if stripped.lower().startswith("serial:"):
            continue
        out.append(raw.rstrip())
    return "\n".join(out).strip()


def _meminfo(text):
    values = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        m = re.match(r"\s*(\d+)\s*kB", rest)
        if m:
            values[key.strip()] = int(m.group(1)) * 1024
    return values


def facts(runner=None, dmi=None, proc=None, release_file=RELEASE_FILE, power_file=None, home=None):
    """About this computer, as text. Serial numbers and UUIDs are never read
    into it (only DMI_FIELDS)."""
    runner = runner or journal.run
    dmi = dmi or os.path.join(sysinfo._sys(), "class/dmi/id")
    proc = proc or sysinfo._proc()
    power_file = power_file or os.environ.get("KITE_POWER_STATE", "/run/kite/power")
    home = home or os.path.expanduser("~")
    lines = ["About this computer", "===================", ""]
    release = util.read_text(release_file).strip() or "unknown (no %s)" % release_file
    lines.append("KiteOS release: %s" % release)
    os_release = sysinfo.os_release()
    lines.append("Based on: %s" % (os_release.get("PRETTY_NAME") or "unknown"))
    rc, out, _err = runner(["uname", "-a"], timeout=10)
    lines.append("Kernel: %s" % (out.strip() if rc == 0 else sysinfo.kernel()))
    lines.append("Session: %s" % (os.environ.get("XDG_SESSION_TYPE") or "unknown"))
    lines += ["", "Computer"]
    for field in DMI_FIELDS:
        value = util.read_text(os.path.join(dmi, field)).strip()
        if value:
            lines.append("  %s: %s" % (field, value))
    lines.append("  Processor: %s" % (sysinfo.processor(util.read_text(os.path.join(proc, "cpuinfo"))) or "unknown"))
    mem = _meminfo(util.read_text(os.path.join(proc, "meminfo")))
    if mem:
        lines.append("  Memory: %s in all, %s free; swap %s, %s free" % (
            kb(mem.get("MemTotal")), kb(mem.get("MemAvailable")), kb(mem.get("SwapTotal")), kb(mem.get("SwapFree"))))
    lines += ["", "Disk"]
    seen = set()
    for label, path in (("System (/)", "/"), ("Home", home)):
        try:
            st = os.statvfs(path)
            dev = os.stat(path).st_dev
        except OSError:
            continue
        if dev in seen:
            continue
        seen.add(dev)
        lines.append("  %s: %s free of %s" % (label, kb(st.f_bavail * st.f_frsize), kb(st.f_blocks * st.f_frsize)))
    power = util.read_text(power_file).strip()
    lines += ["", "Power mode: %s" % (power or "unknown (no %s)" % power_file)]
    rc, out, _err = runner(["upower", "-d"], timeout=15)
    lines += ["", "Battery and power (upower -d)", upower_summary(out) if rc == 0 and out.strip() else
              "  upower could not be asked."]
    rc, out, _err = runner([GPU_QUIRKS, "show"], timeout=15)
    lines += ["", "Graphics (kite-gpu-quirks)"]
    lines += ["  " + row for row in out.splitlines() if row.strip()] if rc == 0 and out.strip() else \
        ["  kite-gpu-quirks could not be asked."]
    rc, out, _err = runner([QUIRKS, "list"], timeout=30)
    lines += ["", "Fixes for this computer (kite-quirks)"]
    fixes = [row.split("\t") for row in out.splitlines()] if rc == 0 else []
    fixes = ["  %s: %s, %s" % (f[0], f[2], "for this computer" if f[1] == "this" else
                                "for another computer, switched off here") for f in fixes if len(f) == 3]
    lines += fixes or (["  none installed"] if rc == 0 else ["  kite-quirks could not be asked."])
    rc, out, _err = runner(["dpkg-query", "-W", "-f", "${Package}\t${Version}\t${db:Status-Abbrev}\n", "kite-*"],
                           timeout=30)
    lines += ["", "KiteOS packages"]
    packages = sysinfo.parse_packages(out) if rc in (0, 1) else []
    lines += ["  %s %s" % (name, version) for name, version in packages] or ["  none found"]
    return "\n".join(lines) + "\n"


def kb(n):
    """Bytes in GiB with one decimal, or MiB (binary units, as free(1))."""
    n = float(n or 0)
    if n >= 1 << 30:
        return "%.1f GiB" % (n / (1 << 30))
    return "%.0f MiB" % (n / (1 << 20))


def failed_units(runner=None):
    runner = runner or journal.run
    parts = ["Services that failed", "====================", ""]
    for title, argv in (("System services (systemctl --failed)", ["systemctl", "--failed", "--no-pager"]),
                        ("Your services (systemctl --user --failed)",
                         ["systemctl", "--user", "--failed", "--no-pager"])):
        rc, out, err = runner(argv, timeout=20)
        if rc == 127 and not out:
            text = "(could not be asked: %s)" % (err.strip() or "systemctl is missing")
        else:
            text = out.strip() or err.strip() or "(nothing)"
        parts += [title, text, ""]
    return "\n".join(parts)


def crash_list(runner=None):
    """`coredumpctl list`, or why there is none."""
    runner = runner or journal.run
    rc, out, err = runner(["coredumpctl", "list", "--no-pager"], timeout=30)
    if rc == 127 and not out:
        return "coredumpctl is not installed on this computer: no crash list.\n"
    text = out.strip() or err.strip() or "No crashes were recorded."
    return "Crash list (coredumpctl list)\n=============================\n\n%s\n" % text


def journal_files(runner=None, system=False):
    """{name in the zip: text} for this start and the one before (warnings
    and errors), and a note for the README. SYSTEM: read through pkexec
    (one password question for both starts)."""
    notes = []
    boots = journal.last_boots(runner)
    readable = journal.system_readable(runner)
    root = bool(system and not readable)
    entries, error = [], ""
    if boots:
        entries, error, _full = journal.read(journal.journal_argv(priority=4, limit=JOURNAL_LIMIT, root=root,
                                                                  boot_ids=boots), runner)
        if root and error:
            notes.append("System messages were not included (%s) Only your own apps' messages are." % error)
            root = False
            entries, error, _full = journal.read(journal.journal_argv(priority=4, limit=JOURNAL_LIMIT,
                                                                      boot_ids=boots), runner)
    else:
        for boot in (0, -1):
            more, err, _full = journal.read(journal.journal_argv(boot=boot, priority=4, limit=JOURNAL_LIMIT // 2,
                                                                 root=False), runner)
            entries += more
            error = error or err
    if readable or root:
        notes.append("System messages are included.")
    elif not notes:
        notes.append("Only your own apps' messages are included: this account cannot read the system's "
                     "messages without a password. Choose \"Show system messages too\" in System log first to "
                     "include them.")
    if error and not entries:
        notes.append("The journal could not be read: %s" % error)
    by_boot = {}
    for entry in entries:
        by_boot.setdefault(entry.boot, []).append(entry)
    files = {}
    names = (("journal - this start.txt", "this start"), ("journal - the start before.txt", "the start before"))
    order = boots or sorted(by_boot, key=lambda b: max(e.time for e in by_boot[b]), reverse=True)
    for (name, when), boot in zip(names, order):
        rows = sorted(by_boot.get(boot, []), key=lambda e: e.time)
        title = "Warnings and errors, %s (%d messages, oldest first)" % (when, len(rows))
        files[name] = "%s\n%s\n\n%s\n" % (title, "=" * len(title),
                                          "\n".join(journal.line(e) for e in rows) or "(none)")
    return files, notes


def pstore_reason(text):
    """The kmsg_dump reason a record starts with ("Panic", "Oops", ...), or ""."""
    m = _PSTORE_REASON.search(text[:4096])
    return m.group(1) if m else ""


def pstore_records(folder=PSTORE_DIR):
    """([{"name", "path", "time"}], unreadable): the crash records in
    systemd-pstore's archive, newest first. A record is a dmesg.txt (the
    EFI or ERST parts joined, in a folder of its own) or a file left as it
    is at the top (ramoops: dmesg-ramoops-0, console-ramoops-0); compressed
    parts the kernel could not unpack (.enc.z) are not text and left out.
    UNREADABLE: records (or folders) this account may not read."""
    records, unreadable = [], [False]

    def refused(error):
        if isinstance(error, PermissionError):
            unreadable[0] = True

    if not os.path.isdir(folder):
        return [], False
    for root, _dirs, files in os.walk(folder, onerror=refused):
        for f in files:
            if f == "dmesg.txt":
                name = os.path.relpath(root, folder)
            elif root == folder and f.startswith(_PSTORE_LOOSE) and not f.endswith((".enc.z", ".z")):
                name = f
            else:
                continue
            path = os.path.join(root, f)
            try:
                when = os.stat(path).st_mtime
            except OSError:
                continue
            records.append({"name": name, "path": path, "time": when})
    records.sort(key=lambda r: (r["time"], r["name"]), reverse=True)
    return records, unreadable[0]


def _stamp(seconds):
    return datetime.datetime.fromtimestamp(seconds).strftime("%Y-%m-%d %H:%M")


def pstore_time(name):
    """When an EFI record was written, from its name: the kernel names it
    dmesg-efi-<seconds><part, 2 digits><count, 3 digits> and systemd-pstore
    keeps dmesg-efi-<seconds> as its folder. None for other names."""
    m = re.match(r"dmesg-efi(?:_pstore)?-(\d{9,11})(?:/|$)", name)
    return int(m.group(1)) if m else None


def read_record(path, max_bytes=PSTORE_BYTES):
    """(its first 4 KiB, its last MAX_BYTES) as text. Raises OSError
    (PermissionError when this account may not read it)."""
    with open(path, "rb") as f:
        head = f.read(4096)
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - max_bytes))
        data = f.read()
    if size > max_bytes:
        cut = data.find(b"\n")
        data = b"[... the start is left out ...]\n" + (data[cut + 1:] if cut >= 0 else data)
    return head.decode("utf-8", "replace"), data.decode("utf-8", "replace")


def pstore_files(folder=PSTORE_DIR, backend_file=PSTORE_BACKEND, limit=PSTORE_RECORDS):
    """({name in the zip: text}, notes) for the newest crash records."""
    backend = util.read_text(backend_file).strip()
    if backend == "(null)":
        backend = ""
    records, unreadable = pstore_records(folder)
    files, notes, taken, skipped = {}, [], 0, 0
    for record in records:
        if taken >= limit:
            skipped += 1
            continue
        try:
            head_text, text = read_record(record["path"])
        except PermissionError:
            unreadable = True
            continue
        except OSError:
            continue
        reason = pstore_reason(head_text)
        title = "Crash record %s" % record["name"]
        head = [title, "=" * len(title), ""]
        happened = pstore_time(record["name"])
        if happened:
            head.append("When it happened: %s" % _stamp(happened))
        head += ["Kept at the next start: %s" % _stamp(record["time"]),
                 "What it is: %s" % (PSTORE_KINDS.get(reason) or (reason or "kernel messages")), ""]
        safe = re.sub(r"[^\w.-]+", "-", record["name"]).strip("-") or "record"
        files["crash records/%s.txt" % safe] = "\n".join(head) + "\n" + text.rstrip("\n") + "\n"
        taken += 1
    if skipped:
        notes.append("Crash records: the newest %d are included, %d older ones are not." % (taken, skipped))
    if unreadable and not taken:
        notes.append("There are crash records from earlier starts, but this account cannot read them: only "
                     "administrators' accounts can. Make the report from an administrator's account to "
                     "include them.")
    elif unreadable:
        notes.append("Some crash records could not be read by this account (only administrators' accounts "
                     "can).")
    elif not records:
        if backend:
            notes.append("No crash records were found: the kernel has not stopped the computer or hit a serious "
                         "error in the last 14 days (they would be kept by %s)." % backend)
        else:
            notes.append("No crash records: this computer has no place where the kernel can keep its last "
                         "messages over a restart.")
    return files, notes


def kite_log_files(home=None):
    return {"kiteos-logs/" + name: journal.tail_text(path, LOG_BYTES) for name, path, _what in journal.kite_logs(home)}


def collect(keys, runner=None, system=False, home=None, dmi=None, proc=None, release_file=RELEASE_FILE,
            power_file=None, pstore_dir=PSTORE_DIR, pstore_backend=PSTORE_BACKEND):
    """({name in the zip: text}, notes): the parts named in KEYS, not yet sanitised."""
    files, notes = {}, []
    keys = [k for k in SECTION_KEYS if k in keys]
    if "facts" in keys:
        files["about this computer.txt"] = facts(runner, dmi=dmi, proc=proc, release_file=release_file,
                                                 power_file=power_file, home=home)
    if "failed" in keys:
        files["services that failed.txt"] = failed_units(runner)
    if "journal" in keys:
        more, said = journal_files(runner, system=system)
        files.update(more)
        notes += said
    if "kitelogs" in keys:
        logs = kite_log_files(home)
        files.update(logs)
        if not logs:
            notes.append("No KiteOS session logs were found.")
    if "crashes" in keys:
        files["crash list.txt"] = crash_list(runner)
    if "pstore" in keys:
        more, said = pstore_files(pstore_dir, pstore_backend)
        files.update(more)
        notes += said
    return files, notes


WHAT = {"about this computer.txt": "KiteOS version, kernel, computer model, processor, memory, disk, power "
                                   "mode, battery and the KiteOS package versions.",
        "services that failed.txt": "Background services that stopped with an error.",
        "journal - this start.txt": "Warnings and errors from the journal since the computer was last started.",
        "journal - the start before.txt": "Warnings and errors from the time the computer ran before that.",
        "crash list.txt": "Apps that crashed and when (no memory contents).",
        "kiteos-logs/": "What the desktop session (session.log) and the shell (shell.log, shell-crash.log) "
                        "wrote; .old is the start before. wayfire-crash: where the window manager crashed, as "
                        "places in programs (no memory contents), and the names of the apps that were open.",
        "crash records/": "The kernel's last messages from earlier starts that ended in a kernel crash or a "
                          "serious kernel error (from /var/lib/systemd/pstore), newest first."}
FOLDERS = ("kiteos-logs/", "crash records/")


def readme(keys, files, notes, now=None):
    now = now or datetime.datetime.now()
    left = [title for key, title, _what in SECTIONS if key not in keys]
    lines = ["KiteOS problem report", "=====================", "",
             "Made by Settings > Troubleshoot > Report a problem on %s." % now.strftime("%Y-%m-%d at %H:%M"),
             "", "Nothing was sent anywhere: this file stays on your computer until you give it to someone.",
             "Give it to the person helping you, or attach it to a problem report.", "",
             "What is inside", "--------------"]
    shown = set()
    for name in sorted(files):
        folder = next((f for f in FOLDERS if name.startswith(f)), None)
        if folder:
            if folder not in shown:
                lines.append("- %s: %s" % (folder, WHAT[folder]))
                shown.add(folder)
            continue
        lines.append("- %s: %s" % (name, WHAT.get(name, "")))
    if left:
        lines += ["", "Left out at your choice: %s." % ", ".join(left)]
    lines += ["", "What was taken out", "------------------",
              "Your home folder's path (shown as ~), your account name and full name (shown as \"user\"), the "
              "computer's name (\"computer\"), serial numbers, MAC addresses (XX:XX:XX:XX:XX:XX), Wi-Fi network "
              "names ([network]) and the machine id. IP addresses and the names of apps are kept: they help "
              "to find the problem."]
    if notes:
        lines += ["", "Notes", "-----"] + ["- " + n for n in notes]
    return "\n".join(lines) + "\n"


def write_zip(path, files):
    """FILES ({name: text}) into a zip at PATH, written beside it first and
    renamed into place: a half-written report never sits on the desktop."""
    folder = os.path.dirname(path) or "."
    tmp = os.path.join(folder, ".%s.part" % os.path.basename(path))
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name in sorted(files, key=lambda n: (n != "README.txt", n)):
                z.writestr(name, files[name])
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return path


def make_report(keys, folder=None, now=None, runner=None, system=False, home=None, scrubber=None, **paths):
    """Collect the parts in KEYS, take out what is personal, save the zip.
    (path, notes). Slow (journalctl, dpkg): call it off the main loop."""
    now = now or datetime.datetime.now()
    home = home or os.path.expanduser("~")
    files, notes = collect(keys, runner=runner, system=system, home=home, **paths)
    if scrubber is None:
        scrubber = make_scrubber(runner, home=home, dmi=paths.get("dmi"))
    clean = {name: scrubber(text) for name, text in files.items()}
    clean["README.txt"] = readme(keys, clean, notes, now)
    folder = folder or report_folder(home)
    path = unique_path(folder, report_name(now))
    return write_zip(path, clean), notes
