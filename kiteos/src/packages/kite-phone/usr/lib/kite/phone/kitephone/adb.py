"""Talking to adb: the commands kite-phoned runs and the text they print.

Only the adb kite-phone carries in /usr/lib/kite/phone/tools is used (from
scrcpy's own release, scripts/phone-tools.conf), never one on the PATH: a
Debian adb is too old for Wi-Fi pairing that reconnects by itself. The parsers are plain functions so
the tests can feed them what a real adb printed.
"""
import os
import re
import subprocess

OPT = os.environ.get("KITE_PHONE_OPT", "/usr/lib/kite/phone/tools")
# KiteOS Phone's own adb server port, not adb's usual 5037: an adb server
# that Android Studio or a developer runs is neither taken over (adb
# restarts a server of another version) nor stopped when the agent ends.
PORT = "5039"


def own_server(env):
    """ENV with KiteOS Phone's adb port, unless it points at another
    computer's server (ADB_SERVER_SOCKET, the VM test rig)."""
    env = dict(env)
    if not env.get("ADB_SERVER_SOCKET"):
        env["ANDROID_ADB_SERVER_PORT"] = PORT
    return env

STATES = ("device", "offline", "unauthorized", "authorizing", "connecting",
          "bootloader", "recovery", "sideload", "host", "rescue", "no-permissions")


def tool(name):
    """Path of NAME (adb, scrcpy, scrcpy-server) in kite-phone's folder."""
    return os.path.join(OPT, name)


def installed():
    return os.access(tool("adb"), os.X_OK) and os.access(tool("scrcpy"), os.X_OK)


def parse_devices(text):
    """`adb devices -l` or one track-devices block -> [{serial, state, ...}].

    A line is "SERIAL STATE key:value ...". A USB phone this user may not
    open says "no permissions (...)"; that becomes the state "no-permissions"."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        words = line.split()
        if len(words) < 2:
            continue
        serial, rest = words[0], words[1:]
        if rest[0] == "no" and len(rest) > 1 and rest[1].startswith("permissions"):
            state = "no-permissions"
            rest = []
        else:
            state = rest[0]
            rest = rest[1:]
        dev = {"serial": serial, "state": state}
        for word in rest:
            key, sep, value = word.partition(":")
            if sep and key in ("product", "model", "device", "transport_id", "usb"):
                dev[key] = value
        dev["wifi"] = is_wifi(serial)
        out.append(dev)
    return out


def is_wifi(serial):
    """Wi-Fi serials are ip:port or an mDNS name (adb-...._adb-tls-connect._tcp)."""
    return bool(re.match(r"^[\d.]+:\d+$", serial) or re.match(r"^\[[0-9a-fA-F:]+\]:\d+$", serial)
                or "._adb-tls-connect." in serial)


class TrackParser:
    """adb track-devices prints each new device list as a block: four hex
    digits giving its length, then the list. Feed it what was read; it
    returns the newest complete list (or None while a block is unfinished).
    An adb that prints plain text lists (no length) is handled too: every
    chunk ending in a newline is taken as a whole list."""

    def __init__(self):
        self.buf = ""

    def feed(self, text):
        self.buf += text
        newest = None
        while True:
            head = self.buf[:4]
            if len(head) < 4:
                break
            if not re.match(r"^[0-9a-fA-F]{4}$", head):
                if self.buf.endswith("\n"):
                    newest, self.buf = parse_devices(self.buf), ""
                break
            size = int(head, 16)
            if len(self.buf) < 4 + size:
                break
            newest = parse_devices(self.buf[4:4 + size])
            self.buf = self.buf[4 + size:]
        return newest


def parse_mdns(text):
    """`adb mdns services` -> [(instance, service type, "ip:port")]."""
    out = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split("\t") if p.strip()]
        if len(parts) >= 3 and parts[1].startswith("_adb"):
            out.append((parts[0], parts[1].rstrip("."), parts[2]))
    return out


def pair_ok(text):
    """`adb pair` prints "Successfully paired to IP:PORT [guid=adb-...]" and
    may exit 0 even when it failed, so the words decide. -> guid or None."""
    m = re.search(r"Successfully paired to \S+(?: \[guid=([^\]]+)\])?", text)
    if not m:
        return None
    return m.group(1) or "paired"


def connect_ok(text):
    """`adb connect` exits 0 on failure too: "connected to" / "already connected"."""
    low = text.lower()
    return ("connected to" in low) and not ("failed" in low or "cannot" in low or "unable" in low)


def valid_address(addr):
    """ip:port typed by a person (Pair with code / Connect by address)."""
    m = re.fullmatch(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3}):(\d{1,5})", addr or "")
    if not m:
        return False
    return all(int(x) <= 255 for x in m.groups()[:4]) and 0 < int(m.group(5)) <= 65535


class Adb:
    """Runs adb from kite-phone's folder. ENV goes to every run (tests and the
    VM rig point ADB_SERVER_SOCKET at another computer's adb server)."""

    def __init__(self, path=None, env=None):
        self.path = path or tool("adb")
        self.env = own_server(os.environ if env is None else env)

    def run(self, *args, serial=None, timeout=20, binary=False):
        argv = [self.path] + (["-s", serial] if serial else []) + list(args)
        try:
            p = subprocess.run(argv, capture_output=True, timeout=timeout, env=self.env)
        except subprocess.TimeoutExpired:
            return 124, b"" if binary else "", "timed out"
        except OSError as e:
            return 127, b"" if binary else "", str(e)
        err = p.stderr.decode("utf-8", "replace")
        out = p.stdout if binary else p.stdout.decode("utf-8", "replace")
        return p.returncode, out, err

    def start_server(self):
        return self.run("start-server", timeout=30)[0] == 0

    def kill_server(self):
        self.run("kill-server", timeout=10)

    def devices(self):
        rc, out, _ = self.run("devices", "-l", timeout=15)
        return parse_devices(out) if rc == 0 else []

    def mdns(self):
        rc, out, _ = self.run("mdns", "services", timeout=10)
        return parse_mdns(out) if rc == 0 else []

    def pair(self, addr, code):
        rc, out, err = self.run("pair", addr, code, timeout=30)
        return pair_ok(out + "\n" + err)

    def connect(self, addr):
        rc, out, err = self.run("connect", addr, timeout=20)
        return connect_ok(out + "\n" + err)

    def disconnect(self, serial):
        self.run("disconnect", serial, timeout=10)

    def getprop(self, serial, name):
        rc, out, _ = self.run("shell", "getprop", name, serial=serial, timeout=10)
        return out.strip() if rc == 0 else ""

    def shell(self, serial, *args, timeout=30, binary=False):
        """exec-out: no tty, bytes kept as they are (icons)."""
        return self.run("exec-out", *args, serial=serial, timeout=timeout, binary=binary)

    def install(self, serial, apk):
        rc, out, err = self.run("install", "-r", apk, serial=serial, timeout=120)
        return rc == 0 and "Success" in out + err
