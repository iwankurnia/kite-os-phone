"""KiteOS Start's commands: what follows ">" in the search box, and the
"Commands & Actions" of a search. No GTK; tested by tests/shell/test_start_commands.py.

    programs   the programs on PATH, read once and again when one of its
               folders has changed
    actions    known safe ways to start an app, from
               /usr/share/kite/shell/start-commands.json
    running    the processes of an app, and ending them as Task Manager does:
               SIGTERM, then SIGKILL for what is still there after 3 s
    history    the last commands, in start.json's "commands"

`running` reads /proc, so Start asks it on a thread, and only for a search
that found an app. An app's processes are found by the scope KiteOS made for it
(app-kite-<id>-<pid>.scope, kiteshell/appscope.py), by its program's name
and by its windows; then everything they started. Never counted: another
account's processes, the desktop's own, a container's or virtual machine's,
and the one process that holds several KiteOS apps (kite-apphost), as ending
it would close Files, Settings and Text Editor together.
"""
import json
import os
import pwd
import re
import signal

PROC = os.environ.get("KITE_PROC", "/proc")
TABLE = os.path.join(os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell"), "start-commands.json")
KEEP = 20                       # commands remembered
KILL_AFTER_MS = 3000            # Task Manager's wait between asking and ending
# Task Manager's DESKTOP_SHELL (kite-tasks); a test holds the two together.
DESKTOP = {"systemd", "(sd-pam)", "wayfire", "Xwayland", "kite-shell", "kite-session", "kite-autostart",
           "kite-powerd", "kite-idle", "kite-idle-guard", "kite-shell-guard", "swayidle", "kite-lock", "kite-greeter",
           "kite-safety", "greetd", "cage", "dbus-run-sessio", "dbus-daemon", "dbus-broker", "at-spi-bus-laun",
           "at-spi2-registr", "gnome-keyring-d", "kite-callsd", "kite-call-screen"}
SHARED = {"kite-apphost"}
# The engines of containers and virtual machines and their helpers (kite-tasks' MACHINE_PROGRAMS and
# MACHINE_HELPERS): Task Manager has them in a row of their own, whoever started them.
ENGINES = {"kite-machines", "kite-machines-power", "kite-machines-save", "podman", "docker", "docker-compose",
           "docker-buildx", "buildah", "dockerd", "containerd", "libvirtd", "virtqemud", "virtlogd", "virtlockd",
           "virsh", "conmon", "crun", "runc", "containerd-shim", "containerd-shim-runc-v2", "docker-proxy", "pasta",
           "passt", "slirp4netns", "rootlessport", "catatonit", "fuse-overlayfs", "netavark", "aardvark-dns", "swtpm",
           "virtiofsd"}
MACHINES = re.compile(r"(?:libpod|libpod-conmon|docker|nerdctl|crio|cri-containerd)[-/][0-9a-f]{64}|/machine\.slice/")
_SCOPE = re.compile(r"/app-(?:kite|flatpak)-(.+)-(\d+)\.scope")
INTERPRETERS = ("python", "perl", "ruby", "node", "sh", "bash", "dash")
# Programs that start others: their name says nothing about the app.
STARTERS = {"env", "sh", "bash", "dash", "flatpak", "snap", "pkexec", "sudo", "xdg-open", "gtk-launch", "kite-app",
            "kite-run-app", "kite-webapp", "python3", "python", "java", "wine", "steam"}


# ------------------------------------------------------------- what is typed --
def command_of(text):
    """What follows ">" in the search box, exactly as typed; None when the
    text is a search."""
    return text[1:] if text.startswith(">") else None


def user_shell():
    try:
        shell = pwd.getpwuid(os.getuid()).pw_shell
        if shell and os.path.exists(shell):
            return shell
    except KeyError:
        pass
    return "/bin/sh"


def terminal_argv(command, shell=None):
    """COMMAND in KiteOS's Terminal, which stays open with a prompt when it has
    ended. The person's own shell reads it, with their aliases, unchanged: it
    is handed over as an argument, never put into a line of ours."""
    shell = shell or user_shell()
    name = os.path.basename(shell)
    if name in ("bash", "zsh", "sh", "dash", "ksh", "ash"):
        # one shell from start to end: a second one after an interactive one has ended would not
        # get the terminal back
        return ["kite-terminal", "-e", shell, "-ic", 'eval "$1"; exec "$0" -i', shell, command]
    if name == "fish":
        return ["kite-terminal", "-e", shell, "-C", command]
    return ["kite-terminal", "--hold", "-e", shell, "-c", command]


def quiet_argv(command, shell=None):
    return [shell or user_shell(), "-c", command]


def one_line(command, most=600):
    """COMMAND to be looked at: its line breaks as signs, and not a whole file
    that was pasted."""
    text = re.sub(r"\s*\n\s*", " ↵ ", command.strip())
    return text if len(text) <= most else text[:most] + "…"


# What switches the computer off, wipes or deletes: never offered to a search,
# and after ">" only written out, so that it runs when somebody typed it.
RISKY = re.compile(r"(?:poweroff|reboot|halt|shutdown|telinit|init|mkfs(?:\..+)?|mke2fs|mkswap|mkntfs|mkdosfs|mkudffs|mkexfatfs|dd|wipefs|blkdiscard"
                   r"|[cs]?fdisk|c?gdisk|sgdisk|parted|partprobe|lvremove|vgremove|pvremove|cryptsetup|shred|rm|rmdir|unlink|srm|truncate"
                   r"|userdel|groupdel|deluser|delgroup)")
BEFORE = {"sudo", "doas", "env", "nice", "nohup", "time", "exec", "command", "pkexec", "setsid"}


def risky(command):
    """Does COMMAND (any part of it) begin with a program of RISKY?"""
    for part in re.split(r"[;&|\n(]+", command):
        words = part.split()
        while words and (words[0] in BEFORE or words[0].startswith("-") or re.match(r"\w+=", words[0])):
            if words.pop(0) in ("-u", "-g", "-n") and words:        # sudo -u NAME, nice -n 5
                words.pop(0)
        if words and (RISKY.fullmatch(os.path.basename(words[0])) or re.match(
                r"systemctl\s(?:.*\s)?(?:poweroff|reboot|halt|kexec|suspend|hibernate)\b", " ".join(words))):
            return True
    return False


# ------------------------------------------------------------- the power menu --
# The entries of the Power menu (startfoot.POWER) and what they are called too.
POWER = {"Power": ("power", "power menu"),
         "Lock": ("lock", "lock screen", "lock the screen"),
         "Sleep": ("sleep", "suspend"),
         "Hibernate": ("hibernate",),
         "Restart": ("restart", "reboot"),
         "Shut down": ("shut down", "shutdown", "power off", "poweroff", "turn off", "switch off"),
         "Sign out": ("sign out", "log out", "logout")}


def power_entries(query):
    """Those QUERY is the beginning of (three letters of it at least)."""
    q = " ".join(query.casefold().split())
    return [name for name, words in POWER.items() if len(q) > 2 and any(w.startswith(q) for w in words)]


# ---------------------------------------------------------------- the history --
SECRET = re.compile(r"\b(?:mysql|mariadb)\w*\b.*\s-p\S|\bsshpass\s+-p|\bcurl\b.*\s(?:-u|--user)\s*\S+:\S|://[^/\s:@]+:[^/\s@]+@|\bauthorization\b|\bbearer\s"
                    r"|--(?:password|passwd|pass|passphrase|token|secret)\s+\S"
                    r"|(?:password|passwd|passphrase|\bpass|secret|token|api[_-]?key|access[_-]?key)\s*[=:]\s*\S", re.I)


def history(cfg):
    kept = cfg.get("commands")
    return [c for c in kept if isinstance(c, str) and c.strip() and not SECRET.search(c)][:KEEP] if isinstance(kept, list) else []


def remember(cfg, command):
    """COMMAND first in the history. One that begins with a space is left out,
    as shells do, and one with a password or a key written in it."""
    if not command.strip() or command[:1].isspace() or SECRET.search(command):
        return cfg
    return dict(cfg, commands=([command] + [c for c in history(cfg) if c != command])[:KEEP])


# --------------------------------------------------------------- the programs --
class Programs:
    """The names of the programs on PATH."""

    def __init__(self, path=None):
        self.folders = [d for d in (path if path is not None else os.environ.get("PATH", "/usr/bin:/bin")).split(":") if d]
        self.stamp, self.names = None, []

    def read(self):
        """The names, sorted; the folders are read again only when one changed."""
        stamp = []
        for folder in self.folders:
            try:
                stamp.append(os.stat(folder).st_mtime_ns)
            except OSError:
                stamp.append(0)
        if stamp != self.stamp:
            found = set()
            for folder in self.folders:
                try:
                    with os.scandir(folder) as entries:
                        found.update(e.name for e in entries if not e.name.startswith("."))
                except OSError:
                    continue
            self.names, self.stamp = sorted(found, key=lambda n: (n.lower(), n)), stamp
        return self.names

    def beginning(self, word, limit=6):
        """The programs that begin with WORD: that very one first, then the
        shortest."""
        if not word or "/" in word:
            return []
        found = [n for n in self.read() if n.startswith(word)]
        return sorted(found, key=lambda n: (n != word, len(n), n))[:limit]


def completion(command, programs):
    """What Tab writes out while the first word is typed: that word when it is a
    program itself, else the first program that begins so; None without one."""
    first = suggestions(command, programs, [], 1)[0]
    return first[0] if first else None


def suggestions(command, programs, kept, limit=6):
    """What to offer for COMMAND: (programs that begin so, commands of the
    history that hold it). Programs only while the first word is typed."""
    text = command.strip()
    first = programs.beginning(text, limit) if text and not re.search(r"\s", command.lstrip()) else []
    past = [c for c in kept if text.lower() in c.lower() and c != command]
    return first, past[:KEEP if not text else limit]


# ------------------------------------------------- known safe ways to start an app --
def load_table(path=None):
    """[{"programs", "args", "words", "alone"}] from the table that ships with
    KiteOS; [] when it cannot be read."""
    try:
        with open(path or TABLE, encoding="utf-8") as f:
            rows = json.load(f)["actions"]
        return [r for r in rows if r["programs"] and r["args"] and r["words"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def actions(table, program, which):
    """[(command, words, argv, alone)] for the app whose PROGRAM (its path or
    name) is given; WHICH finds a program on PATH. ALONE: it works only while
    the app is not running yet."""
    name = os.path.basename(program or "")
    out = []
    for row in table:
        if name in row["programs"]:
            path = program if os.path.isabs(program) and os.path.exists(program) else which(name)
            if path:
                out.append((" ".join([name] + row["args"]), row["words"], [path] + row["args"], bool(row.get("alone"))))
    return out


# ------------------------------------------------------------------ processes --
def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def processes(uid=None, proc=None):
    """{pid: {"ppid", "start", "name", "comm", "cgroup"}} of this account."""
    uid, proc, out = os.getuid() if uid is None else uid, proc or PROC, {}
    try:
        pids = [d for d in os.listdir(proc) if d.isdigit()]
    except OSError:
        return out
    for pid in pids:
        base = os.path.join(proc, pid)
        try:
            if os.stat(base).st_uid != uid:
                continue
        except OSError:
            continue
        info = read_process(base)
        if info is not None:
            out[int(pid)] = info
    return out


def read_process(base):
    """What /proc/PID (BASE) says; None when it has ended."""
    stat = _read(os.path.join(base, "stat"))
    end = stat.rfind(")")
    fields = stat[end + 2:].split()
    if end < 0 or len(fields) < 20 or fields[0] in "ZX":
        return None
    comm = stat[stat.find("(") + 1:end]
    try:
        exe = os.path.basename(os.readlink(os.path.join(base, "exe")).replace(" (deleted)", ""))
    except OSError:
        exe = ""
    if exe.startswith(INTERPRETERS):            # the script, not what reads it
        argv = _read(os.path.join(base, "cmdline")).split("\0")[1:]
        exe = next((os.path.basename(a) for a in argv if a and not a.startswith("-")), exe)
    return {"ppid": int(fields[1]), "start": int(fields[19]), "name": exe or comm, "comm": comm,
            "cgroup": _read(os.path.join(base, "cgroup"))}


def _is_desktop(p):
    return p["comm"] in DESKTOP or p["name"] in DESKTOP


def can_end(app):
    """Whether APP's processes are its own: not a web app, which runs in the
    browser, and not an app on a phone."""
    command = app.get("command") or app.get("exec") or ""
    return not re.search(r"\s--app(-id)?=", command) and not app["id"].startswith("phone.")


def short_name(app):
    """What ">kill" calls APP: its program, else its name."""
    words = (app.get("command") or app.get("exec") or "").split()
    program = os.path.basename(words[0]) if words else ""
    return program if program and program not in STARTERS else app["name"]


def named_app(command, apps):
    """The app that "kill NAME" names, by its program or its name; None for
    anything else (`kill` takes numbers: that is run as it is typed)."""
    m = re.fullmatch(r"\s*kill\s+([^-%\d].*?)\s*", command)
    if m is None:
        return None
    word = m.group(1).casefold()
    return next((a for a in apps if word in (short_name(a).casefold(), a["name"].casefold()) and can_end(a)), None)


def running(app, procs, windows=(), own=None):
    """(pids, instances) of APP among PROCS. APP: "id" and "command" (its Exec
    line); WINDOWS: [(pid, app id)] of the open windows. An instance is a
    process of the app that no other one started."""
    from . import appscope, webapps
    if not can_end(app):
        return [], 0
    own = os.getpid() if own is None else own
    did = app["id"][:-len(".desktop")] if app["id"].endswith(".desktop") else app["id"]
    words = (app.get("command") or app.get("exec") or "").split()
    program = os.path.basename(words[0]) if words else ""
    names = {program, did} - STARTERS - {""}
    if program:                                 # a link, or a wrapper with the program's name after a dot
        names |= {os.path.basename(os.path.realpath(words[0]))} - STARTERS if words[0].startswith("/") else set()
    ids = {did.lower(), (app.get("wmclass") or "").lower()} - {""}
    web = did.startswith("kite-webapp-")        # all of them run the same program, and the browser's
    units = {appscope.escape(did), did}

    def left_out(p):
        return _is_desktop(p) or p["name"] in SHARED or p["comm"] in SHARED or bool(MACHINES.search(p["cgroup"])) \
            or (p["name"].split(".avx", 1)[0] in ENGINES or p["name"].startswith("qemu-system-")) and p["name"] not in names

    def started_as(pid, p):
        """The scope was made for this very process, as this app (one that
        was typed in a terminal stays in the terminal's scope)."""
        m = _SCOPE.search(p["cgroup"])
        return m is not None and m.group(1) in units and int(m.group(2)) == pid

    shown = {pid for pid, app_id in windows if (app_id or "").lower() in ids or web and webapps.of_window(app_id) == did}
    found = {pid for pid, p in procs.items() if pid != own and not left_out(p)
             and (p["name"] in names or pid in shown or started_as(pid, p) or
                  web and (p["name"] == "kite-webapp" or "brave" in p["name"] or "chrom" in p["name"]) and webapps.of_pid(pid) == did)}
    children = {}
    for pid, p in procs.items():
        children.setdefault(p["ppid"], []).append(pid)
    queue = list(found)
    while queue:                                # what they started goes with them
        for child in children.get(queue.pop(), ()):
            if child not in found and child != own and not left_out(procs[child]):
                found.add(child)
                queue.append(child)
    return sorted(found), sum(1 for pid in found if procs[pid]["ppid"] not in found)


def end(pids, procs, later, proc=None):
    """Ask PIDS to end; those of them still there after KILL_AFTER_MS (the
    same processes: PROCS has when they started) are ended for good.
    LATER(ms, function) calls it then."""
    asked = []
    for pid in pids:
        now = read_process(os.path.join(proc or PROC, str(pid)))
        if now is None or now["start"] != procs[pid]["start"]:
            continue                            # gone, or another process with its number
        try:
            os.kill(pid, signal.SIGTERM)
            asked.append(pid)
        except OSError:
            pass

    def force():
        for pid in asked:
            now = read_process(os.path.join(proc or PROC, str(pid)))
            if now is not None and now["start"] == procs[pid]["start"]:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
        return False
    if asked:
        later(KILL_AFTER_MS, force)
    return asked
