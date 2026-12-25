"""What an app that is off the screen is still doing: the reasons not to pause
it. Looked at once when an app is about to be paused, and again when
something says it may have ended; never on a timer, but for a transfer, which
has nobody to say so.

    sound       a stream that plays or records runs (PipeWire)
    screen      it receives a picture of the screen, or a camera's
    command     a program runs in a terminal beside the shell itself
    system      a process of another user (an installation as administrator);
                a root shell somebody left open in a terminal is a command
    transfer    it reads, writes or sends at more than 32 kB/s
    hold        it asked to go on (org.kiteos.Power1)

No GLib here: everything takes plain data, or reads /proc."""
import json
import os
import re
import socket
import struct

from . import cgroups

TRANSFER_RATE = 32 * 1024       # bytes a second
TEXT = {"sound": "Playing sound", "record": "Using the microphone", "screen": "Using the camera or the screen",
        "command": "A command is running", "system": "Changing the system", "transfer": "Copying or downloading",
        "always": "Set to always run", "check-in": "Checking for messages", "helper": "Works for other apps"}

# Programs that stay behind as a server for others when an app has started
# them, and would be frozen with it (gpg-agent and ssh-agent are units of their own).
SERVERS = ("adb", "tmux: server", "screen", "gpg-agent", "ssh-agent", "dirmngr", "scdaemon", "keyboxd", "sshfs", "rclone")

# What must not be stopped half way, also when somebody typed it in a terminal: it holds the phone awake.
INSTALLERS = ("apt", "apt-get", "aptitude", "dpkg", "flatpak", "kite-update")
# How browsers and others call a file that is not all there yet.
UNFINISHED = (".crdownload", ".wkdownload", ".part", ".partial", ".download", ".aria2")


# ---------------------------------------------------------------- processes --
def status(pid):
    """(name, uid) of a process: not from the owner of /proc/PID, which is root
    for a program that keeps others out of its memory (every tab of Brave)."""
    text = cgroups.read("%s/%d/status" % (cgroups.PROC, pid))
    name = re.search(r"^Name:\t(.*)$", text, re.M)
    uid = re.search(r"^Uid:\t(\d+)\t(\d+)", text, re.M)
    return (name.group(1) if name else ""), (int(uid.group(2)) if uid else None)


def terminal(pid):
    """(session, terminal) from /proc/PID/stat; terminal 0: none."""
    text = cgroups.read("%s/%d/stat" % (cgroups.PROC, pid))
    rest = text[text.rfind(")") + 2:].split()
    return (int(rest[3]), int(rest[4])) if len(rest) > 5 else (0, 0)


def look(pids, uid=None):
    """(reasons {reason: [pids that have to end first]}, servers [pids])."""
    uid = os.getuid() if uid is None else uid
    reasons, servers = {}, []
    for pid in pids:
        name, owner = status(pid)
        if owner is None:
            continue
        session, tty = terminal(pid)
        if owner != uid:
            reasons.setdefault("command" if tty and name not in INSTALLERS else "system", []).append(pid)
        elif tty and pid != session:
            reasons.setdefault("command", []).append(pid)
        elif name in SERVERS and pid == session:
            servers.append(pid)
    return reasons, servers


def lock_holders(pids):
    """Which of PIDS hold a file lock that somebody else is waiting for."""
    holders, out = {}, set()
    for line in cgroups.read(cgroups.PROC + "/locks").splitlines():
        # 1: POSIX  ADVISORY  WRITE 812 fe:01:393 0 EOF     1: -> POSIX ADVISORY WRITE 990 ...
        parts = line.split()
        waiting = len(parts) > 1 and parts[1] == "->"
        at = 5 if waiting else 4
        if len(parts) <= at or not parts[at].lstrip("-").isdigit():
            continue
        pid, number = int(parts[at]), parts[0]
        if not waiting:
            holders[number] = pid
        elif holders.get(number) in pids and pid not in pids:
            out.add(holders[number])
    return out


# --------------------------------------------------------------- PipeWire --
OWN = ("kite.speaker.", "kite.mic.", "kite.headphones.")     # KiteOS's filters run whenever anything plays
KINDS = {"Stream/Output/Audio": "sound", "Stream/Input/Audio": "record", "Stream/Input/Video": "screen",
         "Stream/Output/Video": "screen"}


def streams(dump):
    """[(kind, pid or None, app id, name)] of the running streams in what
    `pw-dump` printed. A stream that is paused does not run: it is not in the
    list, and its app may be paused as well."""
    try:
        objects = json.loads(dump)
    except ValueError:
        return None
    clients, out = {}, []
    for obj in objects:
        if obj.get("type") == "PipeWire:Interface:Client":
            clients[obj.get("id")] = (obj.get("info") or {}).get("props") or {}
    for obj in objects:
        info = obj.get("info") or {}
        props = info.get("props") or {}
        kind = KINDS.get(props.get("media.class"))
        if obj.get("type") != "PipeWire:Interface:Node" or kind is None or info.get("state") != "running":
            continue
        name = str(props.get("node.name") or "")
        if name.startswith(OWN) or str(props.get("filter.smart.name") or "").startswith("kite-"):
            continue
        client = clients.get(props.get("client.id"), {})
        pid = props.get("application.process.id") or client.get("application.process.id")
        if not pid and client.get("client.api") != "pipewire-pulse":
            pid = client.get("pipewire.sec.pid")
        app = client.get("pipewire.access.portal.app_id") or props.get("application.id") or ""
        out.append((kind, int(pid) if str(pid or "").isdigit() else None, str(app),
                    str(props.get("application.name") or name)))
    return out


# --------------------------------------------------------------- transfers --
def disk_bytes(pids):
    """What the processes have read and written with read(2) and write(2)."""
    total = 0
    for pid in pids:
        for value in re.findall(r"^[rw]char: (\d+)", cgroups.read("%s/%d/io" % (cgroups.PROC, pid)), re.M):
            total += int(value)
    return total


def open_files(pids):
    for pid in pids:
        folder = "%s/%d/fd" % (cgroups.PROC, pid)
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            try:
                yield os.readlink(folder + "/" + name)
            except OSError:
                continue


def socket_inodes(pids):
    return {int(target[8:-1]) for target in open_files(pids) if target.startswith("socket:[")}


NETLINK_SOCK_DIAG, SOCK_DIAG_BY_FAMILY, INET_DIAG_INFO = 4, 20, 2
ESTABLISHED = 1 << 1


def tcp_bytes():
    """{socket inode: bytes sent and received} of the established TCP connections
    (sock_diag, as `ss -i` asks; needs no rights). What runs over UDP, HTTP/3
    for one, is not in it."""
    out = {}
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW | socket.SOCK_CLOEXEC, NETLINK_SOCK_DIAG) as s:
                s.settimeout(0.5)
                body = struct.pack("=BBBBI48x", family, socket.IPPROTO_TCP, 1 << (INET_DIAG_INFO - 1), 0, ESTABLISHED)
                s.send(struct.pack("=IHHII", 16 + len(body), SOCK_DIAG_BY_FAMILY, 0x301, 1, 0) + body)
                while not _tcp_answers(s.recv(65536), out):
                    pass
        except OSError:
            continue
    return out


def _tcp_answers(data, out):
    """Adds what one read brought to OUT; True after the last message."""
    at = 0
    while at + 16 <= len(data):
        size, kind = struct.unpack_from("=IH", data, at)
        if size < 16 or kind in (2, 3):             # an error, or the end
            return True
        inode = struct.unpack_from("=I", data, at + 16 + 68)[0]
        attr = at + 16 + 72
        while attr + 4 <= at + size:
            length, what = struct.unpack_from("=HH", data, attr)
            if length < 4:
                break
            if what == INET_DIAG_INFO and length >= 4 + 136:
                sent, received = struct.unpack_from("=QQ", data, attr + 4 + 120)
                out[inode] = sent + received
            attr += (length + 3) & ~3
        at += (size + 3) & ~3
    return False


def moved(pids):
    """A number that grows with what the processes read, write, send and receive."""
    inodes = socket_inodes(pids)
    network = sum(n for inode, n in tcp_bytes().items() if inode in inodes) if inodes else 0
    return disk_bytes(pids), network


def unfinished(pids):
    """Is one of them writing a file that is named as not finished? A download
    over a poor network is slower than TRANSFER_RATE, or stands still for minutes."""
    return any(target.endswith(UNFINISHED) for target in open_files(pids))


def transferring(before, after, seconds, slowly=False):
    """Two readings of moved(), SECONDS apart. Either way by itself: a closed
    connection takes its count with it, which must not hide the other.
    SLOWLY: something is known to be on its way, a trickle is enough."""
    if before is None or after is None or seconds <= 0:
        return False
    rate = TRANSFER_RATE / 32 if slowly else TRANSFER_RATE
    return any(b - a >= rate * seconds for a, b in zip(before, after))
