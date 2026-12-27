"""Apps that may not use a metered connection (a phone's hotspot, a mobile modem): what
they send over it is refused, so a sync client waits for the next network that costs nothing.

The person's list is `wifi_only` in the settings (ids of .desktop files). Every app the
desktop starts runs in a systemd scope of its own (kiteshell/appscope.py, Flatpak), and the
kernel knows the scope a connection belongs to; so the rule is one chain in KiteOS's table,

    oifname "wlan0" socket cgroupv2 level 5 @wifi_only reject

for each device whose connection NetworkManager calls metered (Settings > Network has the
switch; it finds an Android phone's hotspot and a modem by itself), and the set @wifi_only
holds the scopes of the listed apps that run now. On a phone the modem's devices are always
among them, by their names (MODEM): an app that waits for Wi-Fi does so with an unlimited
plan too, and in the second before NetworkManager says that mobile data is up. kite-firewall-watch adds a scope when an
app starts (inotify on the folder of the person's scopes, no timer). What an app sent in the
first milliseconds, or in the second before NetworkManager says that a network is up, has gone;
from then on the rule looks at every packet. While every network in use is metered, the
devices of a VPN count as metered (they go over one).

Without a listed app there is no chain, no set and nobody watching. An app that shares its
process with others cannot be told from them, so it is not offered (offered()): KiteOS's own
small apps, and web apps, which go with their browser. Nor is what was started in a terminal
known as an app of its own."""
import ctypes
import ctypes.util
import glob
import os
import re
import struct
import subprocess

from . import config

TABLE, SET = "kite_firewall", "wifi_only"
MODEM = ("rmnet*", "wwan*", "wwp*", "ppp*")     # what a phone's modem is called
LEVEL = 5                       # user.slice/user-N.slice/user@N.service/app.slice/SCOPE
CGROUPS = os.environ.get("KITE_FIREWALL_CGROUPS", "/sys/fs/cgroup") if config._TESTING else "/sys/fs/cgroup"
SYS = os.environ.get("KITE_SYS", "/sys")
ASK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kite-firewall-metered")
PROC = os.environ.get("KITE_PROC", "/proc") if config._TESTING else "/proc"
_SCOPE = re.compile(r"app-(?:[^-]+-)?([^-]+)-([0-9]+)\.scope")
_ESCAPED = re.compile(r"\\x([0-9a-f]{2})")
# Browsers made from Chromium leave the scope they were started in for one of their own that
# all of them call the same: which one it is says the program.
CHROMIUM = "org.chromium.Chromium"
BROWSERS = {"brave": "brave-browser", "chrome": "google-chrome", "chromium": "chromium", "msedge": "microsoft-edge",
            "vivaldi-bin": "vivaldi-stable", "opera": "opera"}


def app_of(scope):
    """"app-kite-brave\\x2dbrowser-812.scope" -> "brave-browser"; None for another unit."""
    found = _SCOPE.fullmatch(scope)
    if not found:
        return None
    raw = _ESCAPED.sub(lambda m: chr(int(m.group(1), 16)), found.group(1))
    app = raw.encode("latin-1", "replace").decode("utf-8", "replace")
    if app == CHROMIUM:
        try:
            program = os.path.basename(os.readlink("%s/%s/exe" % (PROC, found.group(2)))).split(" ")[0]
        except OSError:
            program = ""
        return BROWSERS.get(program, app)
    return app


def scopes(apps, root=None):
    """The control groups of APPS that run now, as nft wants them (without /sys/fs/cgroup/)."""
    root, out = root or CGROUPS, []
    for path in sorted(glob.glob(root + "/user.slice/user-*.slice/user@*.service/app.slice/app-*.scope")):
        if app_of(os.path.basename(path)) in apps:
            out.append(os.path.relpath(path, root))
    return out


def lines(conf, devices):
    """The set and the chain for kite_firewall's table, for the metered DEVICES (valid
    names); nothing without a listed app."""
    if not conf["wifi_only"]:
        return []
    out = ["\tset %s {" % SET, "\t\ttype cgroupsv2", "\t}", "\tchain metered {",
           "\t\ttype filter hook output priority filter + 10; policy accept;"]
    for name in (*(MODEM if config.phone() else ()), *devices):
        out.append('\t\toifname "%s" socket cgroupv2 level %d @%s reject with icmpx type admin-prohibited' % (name, LEVEL, SET))
    return out + ["\t}"]


def add(nft, scope):
    """One scope into the set. False when it has ended meanwhile or there is no set."""
    if '"' in scope or "\n" in scope:
        return False
    try:
        done = subprocess.run([nft, "add", "element", "inet", TABLE, SET, '{ "%s" }' % scope],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def fill(nft, conf):
    return sum(add(nft, scope) for scope in (scopes(conf["wifi_only"]) if conf["wifi_only"] else ()))


def offered(app, command=""):
    """Can APP (the id of its .desktop file, without the ending), started with COMMAND, be told from others?"""
    return config.valid_app(app) and not app.startswith(("kite-", "org.kiteos.")) and \
        "--app-id=" not in command and "--app=" not in command


# ------------------------------------------------- for the phone's pages --
def modem():
    """Is there a modem's network device, and a kernel that sorts by control group?"""
    return os.path.exists(CGROUPS + "/cgroup.controllers") and any(
        glob.glob("%s/class/net/%s" % (SYS, name)) for name in MODEM)


def allowed(app, conf=None):
    return app not in (conf or config.load())["wifi_only"]


def ask(app, on):
    """Let APP use mobile data and metered networks, or not, through pkexec. "" when it is done, else why not."""
    try:
        done = subprocess.run(["pkexec", ASK, app, "on" if on else "off"], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=130, text=True)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
    if done.returncode == 0:
        return ""
    return "it was not allowed" if done.returncode in (126, 127) else done.stderr.strip()[-200:] or "it did not work"


# --------------------------------------------------------- for the watcher --
IN_CREATE, IN_Q_OVERFLOW, IN_NONBLOCK, IN_CLOEXEC = 0x100, 0x4000, 0o4000, 0o2000000


class Scopes:
    """Hears of new scopes: a descriptor to poll, new() -> the scopes of listed apps that began."""

    def __init__(self, root=None):
        self.root = root or CGROUPS
        self.libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
        self.fd = self.libc.inotify_init1(IN_NONBLOCK | IN_CLOEXEC)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "inotify")
        self.folders = {}               # watch -> folder
        self._follow(self.root)         # user.slice comes with logind, which may start after us

    def _follow(self, folder):
        """Watch FOLDER and what lies on the way from it to every app.slice."""
        watch = self.libc.inotify_add_watch(self.fd, os.fsencode(folder), IN_CREATE)
        if watch < 0:
            return
        self.folders[watch] = folder
        try:
            names = os.listdir(folder)
        except OSError:
            return
        for name in names:
            if self._leads(name):
                self._follow(os.path.join(folder, name))

    @staticmethod
    def _leads(name):
        return name in ("user.slice", "app.slice") or name.startswith(("user-", "user@")) and name.endswith((".slice", ".service"))

    def all(self):
        """Every scope there is (after the kernel dropped events: it says so)."""
        return [os.path.relpath(p, self.root) for p in
                glob.glob(self.root + "/user.slice/user-*.slice/user@*.service/app.slice/app-*.scope")]

    def new(self):
        out = []
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return out
        place = 0
        while place + 16 <= len(data):
            watch, mask, _cookie, length = struct.unpack_from("iIII", data, place)
            name = os.fsdecode(data[place + 16:place + 16 + length].rstrip(b"\0"))
            place += 16 + length
            if mask & IN_Q_OVERFLOW:
                self._follow(self.root)
                return self.all()
            folder = self.folders.get(watch)
            if folder is None or not name:
                continue
            path = os.path.join(folder, name)
            if folder.endswith("/app.slice"):
                out.append(os.path.relpath(path, self.root))
            elif self._leads(name):
                self._follow(path)
                # apps that were quicker than the watch, however much of the way came at once
                out += [s for s in self.all() if s.startswith(os.path.relpath(path, self.root) + "/")]
        return list(dict.fromkeys(out))
