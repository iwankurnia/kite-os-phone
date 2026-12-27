"""The password prompt for system changes (a polkit authentication agent).
Part of kite-shell.

When an app asks for something only an administrator may do (Settings
changing the time zone, `pkexec`, Task Manager's "Run as administrator", a
network for every user of the computer), polkit asks the session's agent to
check that it is really an administrator at the keyboard. In KiteOS 1.x that
was MATE's agent (MATE's title, wording and icon, A1-20). This module is
KiteOS's own, in the shell process (no extra process in memory):

* it registers with polkitd for the session (`RegisterAuthenticationAgent`,
  object /org/kiteos/PolicyKit1/AuthenticationAgent), again whenever polkitd
  starts again (an upgrade restarts it);
* a request shows a card in the middle of the main screen over a dimmed
  desktop (sysdialog, layer-shell namespace `kite-dialog`, the keyboard is
  the card's while it is open): the asking app's icon and a plain heading
  ("Settings wants to change the time zone"), who may allow it (a list when
  several administrators can), the password with a show-password eye, and
  Allow / Cancel. Enter allows, Escape cancels; a click beside the card does
  nothing (a misplaced click must not answer a system question);
* a finger or a face (Settings > Sign-in options puts pam_fprintd or Howdy
  into /etc/pam.d/polkit-1) is offered in the same card while PAM waits for
  it, in the lock screen's words (kitelock.signin);
* a wrong password: "That password isn't right", the field turns red, the
  card shakes once, and a new try starts at once;
* the password goes to polkit's own helper (polkit-agent-helper-1, root,
  through PolkitAgent.Session); this process never checks it or keeps it.

Fails safe: if the shell crashes with a card open, its bus connection is
gone, polkitd drops the agent and the request is refused (nothing is allowed
without an answer); kite-shell-guard starts the shell again and the agent
registers anew. Calls on the agent's object from anyone but polkitd are
refused.

Costs nothing while idle: one object on the system bus and a watch on
polkitd's bus name; nothing runs until polkit asks.

    python3 -m kiteshell.polkitagent        this part alone (for tests)
"""
import grp
import os
import pwd
import re
import sys

from gi.repository import Gio, GLib

from kitelock import tries

POLKIT = "org.freedesktop.PolicyKit1"
AGENT_PATH = "/org/kiteos/PolicyKit1/AuthenticationAgent"
AGENT_IFACE = "org.freedesktop.PolicyKit1.AuthenticationAgent"
ERR_CANCELLED = "org.freedesktop.PolicyKit1.Error.Cancelled"
ERR_FAILED = "org.freedesktop.PolicyKit1.Error.Failed"
STYLE = "polkitagent.css"

WRONG = "That password isn't right"
GENERIC = "make changes to this computer"

INTROSPECTION = """
<node>
  <interface name="org.freedesktop.PolicyKit1.AuthenticationAgent">
    <method name="BeginAuthentication">
      <arg type="s" name="action_id" direction="in"/>
      <arg type="s" name="message" direction="in"/>
      <arg type="s" name="icon_name" direction="in"/>
      <arg type="a{ss}" name="details" direction="in"/>
      <arg type="s" name="cookie" direction="in"/>
      <arg type="a(sa{sv})" name="identities" direction="in"/>
    </method>
    <method name="CancelAuthentication">
      <arg type="s" name="cookie" direction="in"/>
    </method>
  </interface>
</node>
"""


def log(text):
    print("kiteshell.polkitagent: %s" % text, flush=True)


# ---------------------------------------------------------------- logic (no GTK, no polkit)

# What an action does, in the words after "... wants to". Exact ids first;
# an entry ending in "." covers every action under it. Most apps' own
# messages are turned into words by phrase() when an id is not here.
ACTIONS = {
    "org.freedesktop.timedate1.set-time": "change the date and time",
    "org.freedesktop.timedate1.set-timezone": "change the time zone",
    "org.freedesktop.timedate1.set-ntp": "change how the time is set",
    "org.freedesktop.timedate1.set-local-rtc": "change how the computer's clock keeps time",
    "org.freedesktop.hostname1.": "change the computer's name",
    "org.freedesktop.locale1.set-locale": "change the language and region for everyone",
    "org.freedesktop.locale1.set-keyboard": "change the keyboard layout for everyone",
    "org.freedesktop.locale1.": "change the language and keyboard for everyone",
    "org.freedesktop.NetworkManager.settings.modify.system": "change a network for everyone on this computer",
    "org.freedesktop.NetworkManager.settings.modify.own": "change your network settings",
    "org.freedesktop.NetworkManager.settings.modify.hostname": "change the computer's name",
    "org.freedesktop.NetworkManager.settings.modify.global-dns": "change the DNS settings",
    "org.freedesktop.NetworkManager.network-control": "change the network connection",
    "org.freedesktop.NetworkManager.wifi.share.protected": "share a Wi-Fi network",
    "org.freedesktop.NetworkManager.wifi.share.open": "share a Wi-Fi network",
    "org.freedesktop.NetworkManager.enable-disable-": "turn networking on or off",
    "org.freedesktop.NetworkManager.": "change the network settings",
    "org.freedesktop.login1.reboot": "restart the computer",
    "org.freedesktop.login1.reboot-multiple-sessions": "restart the computer while others are signed in",
    "org.freedesktop.login1.reboot-ignore-inhibit": "restart the computer although an app asked to wait",
    "org.freedesktop.login1.power-off": "shut down the computer",
    "org.freedesktop.login1.power-off-multiple-sessions": "shut down the computer while others are signed in",
    "org.freedesktop.login1.power-off-ignore-inhibit": "shut down the computer although an app asked to wait",
    "org.freedesktop.login1.suspend": "put the computer to sleep",
    "org.freedesktop.login1.suspend-multiple-sessions": "put the computer to sleep while others are signed in",
    "org.freedesktop.login1.suspend-ignore-inhibit": "put the computer to sleep although an app asked to wait",
    "org.freedesktop.login1.hibernate": "hibernate the computer",
    "org.freedesktop.login1.hibernate-multiple-sessions": "hibernate the computer while others are signed in",
    "org.freedesktop.login1.hibernate-ignore-inhibit": "hibernate the computer although an app asked to wait",
    "org.freedesktop.login1.set-reboot-to-firmware-setup": "restart into the firmware settings",
    "org.freedesktop.udisks2.filesystem-mount": "open a drive",
    "org.freedesktop.udisks2.filesystem-mount-system": "open a drive of the system",
    "org.freedesktop.udisks2.filesystem-mount-other-seat": "open a drive",
    "org.freedesktop.udisks2.encrypted-unlock": "unlock an encrypted drive",
    "org.freedesktop.udisks2.encrypted-unlock-system": "unlock an encrypted drive of the system",
    "org.freedesktop.udisks2.eject-media": "eject a drive",
    "org.freedesktop.udisks2.power-off-drive": "switch off a drive",
    "org.freedesktop.udisks2.modify-device": "change a drive",
    "org.freedesktop.udisks2.modify-device-system": "change a drive of the system",
    "org.freedesktop.udisks2.": "change a drive",
    "org.freedesktop.accounts.user-administration": "change the accounts on this computer",
    "org.freedesktop.accounts.change-own-user-data": "change your account details",
    "org.freedesktop.accounts.change-own-password": "change your password",
    "org.freedesktop.accounts.set-login-option": "change the sign-in options",
    "org.freedesktop.accounts.": "change the accounts on this computer",
    "org.freedesktop.packagekit.": "install or remove software",
    "org.freedesktop.fwupd.": "update the firmware",
    "org.freedesktop.systemd1.manage-units": "start or stop a system service",
    "org.freedesktop.systemd1.manage-unit-files": "change the system services",
    "org.freedesktop.systemd1.reload-daemon": "reload the system services",
    "org.freedesktop.systemd1.": "change the system services",
    "org.freedesktop.ModemManager1.": "use the mobile broadband modem",
    "org.freedesktop.bolt.": "allow a Thunderbolt device",
    "org.opensuse.cupspkhelper.mechanism.": "change the printer settings",
    "org.bluez.": "change the Bluetooth settings",
    "org.kiteos.power": "change the power mode",
    "org.kiteos.hotspot": "turn the mobile hotspot on or off",
    "org.kiteos.proxy": "use a proxy for updates and App Centre",
    "org.kiteos.drivers": "install drivers and firmware",
    "org.kiteos.graphics": "change the graphics driver",
    "org.kiteos.signin": "change how you sign in",
    "org.kiteos.face": "set up face sign-in",
    "org.kiteos.login-theme": "change the sign-in screen background",
    "org.kiteos.tasks": "run as an administrator",
    "org.kiteos.journal": "read the system's messages",
    "org.kiteos.file-access": "change who owns an item and who may use it",
    "org.kiteos.clean-apt": "delete the downloaded app packages",
    "org.kiteos.fonts": "install or remove fonts for everyone",
    "org.kiteos.language": "change the languages of this computer",
}

# "Changing the graphics driver needs your password" -> "change the ..."
GERUNDS = {
    "adding": "add", "allowing": "allow", "changing": "change", "configuring": "configure",
    "connecting": "connect", "creating": "create", "deleting": "delete", "disabling": "turn off",
    "enabling": "turn on", "installing": "install", "managing": "manage", "modifying": "change",
    "mounting": "open", "removing": "remove", "resetting": "reset", "running": "run",
    "setting": "set", "starting": "start", "stopping": "stop", "unlocking": "unlock",
    "updating": "update", "upgrading": "upgrade", "using": "use", "writing": "write",
}

_LEADS = re.compile(
    r"^(?:authentication|an? (?:administrator'?s? )?password|privileges?|your password|authori[sz]ation)"
    r"\s+(?:(?:is|are)\s+)?(?:required|needed|necessary)\s+(?:in order\s+)?to\s+(.+)$", re.I)
_NEEDS = re.compile(r"^(\w+ing)\s+(.+?)\s+(?:needs|requires)\s+(?:your|an administrator'?s?|a)\s+password$", re.I)
_PROGRAM = re.compile(r"[`'\"]([^`'\"]+)['`\"]")
_SUPER = re.compile(r"\bas (?:the )?super ?user\b|\bas root\b", re.I)


def _action_phrase(action_id):
    if not action_id:
        return None
    if action_id in ACTIONS:
        return ACTIONS[action_id]
    best = None
    for key, words in ACTIONS.items():
        if key.endswith((".", "-")) and action_id.startswith(key) and (best is None or len(key) > len(best[0])):
            best = (key, words)
    return best[1] if best else None


def _lower_first(text):
    """Lower-case the first word unless it is a name or an abbreviation."""
    if not text:
        return text
    first = text.split(" ", 1)[0]
    if len(first) > 1 and (first.isupper() or any(c.isupper() for c in first[1:])):
        return text
    return text[0].lower() + text[1:]


def message_phrase(message):
    """The words after "wants to" from a policy's message, or None when the
    message is not one of the usual shapes."""
    text = " ".join((message or "").split()).rstrip(".!")
    if not text:
        return None
    m = _LEADS.match(text)
    if m:
        words = m.group(1)
    else:
        m = _NEEDS.match(text)
        if not m or m.group(1).lower() not in GERUNDS:
            return None
        words = GERUNDS[m.group(1).lower()] + " " + m.group(2)
    words = _SUPER.sub("as an administrator", words)
    return _lower_first(words.strip())


def program_of(message, details=None):
    """The program pkexec runs: its `program` detail, or the quoted path in
    polkit's message ("... to run `/usr/bin/foo' as the super user")."""
    details = details or {}
    prog = details.get("program") or ""
    if not prog:
        m = _PROGRAM.search(message or "")
        prog = m.group(1) if m else ""
    return prog


def phrase(action_id, message, details=None, name_of=None):
    """What the request is for, as words after "wants to". NAME_OF maps a
    program's path to an app's name (the .desktop files) for pkexec."""
    if action_id == "org.freedesktop.policykit.exec":
        prog = program_of(message, details)
        if prog:
            shown = name_of(prog) if name_of else None
            if not shown:                   # a file's name alone is no word: "run id as an administrator"
                shown = "the program \u201c%s\u201d" % os.path.basename(prog.split()[0])
            return "run %s as an administrator" % shown
        return "run a program as an administrator"
    return _action_phrase(action_id) or message_phrase(message) or GENERIC


def heading(app_name, words):
    """"Settings wants to change the time zone"."""
    who = app_name or "An app"
    return "%s wants to %s" % (who, words or GENERIC)


# ---- who is asking ----

# Programs that only pass a request on: the app is further up.
PASS_ON = {"sh", "bash", "dash", "zsh", "fish", "ksh", "sudo", "pkexec", "timeout", "env", "nohup",
           "setsid", "nice", "ionice", "flock", "xargs", "script", "stdbuf", "chrt", "taskset",
           "python3", "python", "perl", "kite-shell-action", "gdbus", "dbus-send", "xdg-open", "gio"}
# Where the climb stops: the session itself, nobody in particular.
SESSION = {"systemd", "init", "kite-session", "kite-autostart", "kite-shell-guard", "wayfire",
           "dbus-daemon", "dbus-run-session", "greetd", "cage", "login", "sshd", "docker-init"}
# Names for KiteOS's own programs (their .desktop files say the same).
KNOWN = {
    "kite-settings": ("Settings", "preferences-system"),
    "kite-shell": ("KiteOS", "kite-start"),
    "kite-start": ("Start", "kite-start"),
    "kite-tasks": ("Task Manager", "kite-tasks"),
    "kite-app-centre": ("App Centre", "kite-app-centre"),
    "kite-drivers": ("Drivers", "preferences-system"),
    "kite-files": ("Files", "system-file-manager"),
    "kite-terminal": ("Terminal", "utilities-terminal"),
    "kite-text": ("Text Editor", "accessories-text-editor"),
    "kite-fonts": ("Font Viewer", "kite-fonts"),
    "kite-update": ("KiteOS Update", "system-software-update"),
    "kite-apphost": ("KiteOS apps", "kite-start"),
}
# One process serving several apps (Files, Text Editor, Settings ...): the app
# that asks is the one of its windows that has the focus.
HOSTS = {"kite-apphost"}


def program_name(argv):
    """The program an argv runs: a script's name for an interpreter."""
    if not argv:
        return ""
    name = os.path.basename(argv[0])
    if re.match(r"^(python[0-9.]*|perl|sh|bash|dash)$", name):
        if "-c" in argv[1:] or "-e" in argv[1:]:
            return name                     # a command line, not a script: look further up
        for arg in argv[1:]:
            if arg.startswith("-"):
                continue
            return os.path.basename(arg)
    return name


def read_chain(pid, proc="/proc", depth=10):
    """[argv, ...] of PID and its parents, nearest first."""
    chain = []
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return chain
    while pid > 1 and len(chain) < depth:
        try:
            with open(os.path.join(proc, str(pid), "cmdline"), "rb") as f:
                argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0") if a]
            with open(os.path.join(proc, str(pid), "stat"), encoding="utf-8", errors="replace") as f:
                stat = f.read()
            ppid = int(stat[stat.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            break
        chain.append(argv)
        pid = ppid
    return chain


def desktop_index(dirs):
    """{program basename: (Name, Icon)} from the .desktop files in DIRS'
    applications folders; the first folder wins."""
    index = {}
    for d in dirs:
        folder = os.path.join(d, "applications")
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for fname in names:
            if not fname.endswith(".desktop"):
                continue
            keys, inside = {}, False
            try:
                with open(os.path.join(folder, fname), encoding="utf-8", errors="replace") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("["):
                            if inside:
                                break
                            inside = line == "[Desktop Entry]"
                        elif inside and "=" in line:
                            k, v = line.split("=", 1)
                            keys.setdefault(k.strip(), v.strip())
            except OSError:
                continue
            exec_ = keys.get("Exec", "").split()
            if not exec_ or not keys.get("Name"):
                continue
            argv = exec_[1:] if os.path.basename(exec_[0]) == "env" else exec_
            argv = [a for a in argv if "=" not in a or a.startswith("/")]
            prog = program_name(argv)
            if prog and prog not in index:
                index[prog] = (keys["Name"], keys.get("Icon", ""))
    return index


def data_dirs():
    home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    system = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return [home] + [d for d in system if d]


SHELLS = {"sh", "bash", "dash", "zsh", "fish", "ksh"}


def _shown(argv):
    if re.match(r"^(python[0-9.]*|perl|sh|bash|dash)$", os.path.basename(argv[0])):
        return [a for a in argv[1:] if not a.startswith("-")] or argv
    return argv


def app_from_chain(chain, index, host_app=None):
    """{"name", "icon", "program"} of the app behind a request: the first
    program in CHAIN (nearest first) that is not a shell or a helper. A
    command-line tool typed in a terminal (nmcli, pkexec's program) is put
    down to the terminal app it was typed in. Name None when only the
    session itself is found. HOST_APP() gives the app id of the focused
    window when the request comes from kite-apphost (None: not known)."""
    found = None
    shell_seen = False
    for argv in chain:
        prog = program_name(argv)
        if not prog:
            continue
        if prog in SESSION:
            break
        if prog in SHELLS:
            shell_seen = True
        if prog in PASS_ON:
            continue
        if prog in HOSTS and host_app is not None:
            hosted = host_app()
            if hosted and (hosted in KNOWN or hosted in index):
                prog, argv = hosted, [hosted]
        name, icon = KNOWN.get(prog) or index.get(prog) or (None, "")
        if found is None:
            found = dict(name=name, icon=icon, program=" ".join(_shown(argv)))
            if name is not None:
                return found
            shell_seen = False
            continue
        if name is not None and shell_seen:
            return dict(found, name=name, icon=icon)      # typed in this app's terminal
        break
    if found is None:
        return {"name": None, "icon": "", "program": ""}
    prog = program_name(found["program"].split()) or "app"
    name = prog.replace("-", " ").replace("_", " ")
    return dict(found, name=name[:1].upper() + name[1:])


def focused_app():
    """The app id of the window with the focus (the compositor's list), or
    None."""
    try:
        from . import wf
        views = wf.order_views(wf.views() or [])
    except Exception:            # noqa: BLE001 - no compositor: the host's own name is shown
        return None
    return (views[0].get("app-id") or None) if views else None


# ---- who may allow it ----

def people_from(identities, me_uid, getpwuid=pwd.getpwuid, getgrgid=grp.getgrgid, getpwnam=pwd.getpwnam):
    """[{"uid", "name", "full_name", "home", "me"}] for polkit's identities
    ((kind, {key: value}) pairs): the person at the keyboard first, then
    the others by name; root only when nobody else may allow it."""
    seen, out = set(), []

    def add(entry):
        if entry is None or entry.pw_uid in seen:
            return
        seen.add(entry.pw_uid)
        full = (entry.pw_gecos or "").split(",")[0].strip() or entry.pw_name
        out.append({"uid": entry.pw_uid, "name": entry.pw_name, "full_name": full,
                    "home": entry.pw_dir, "me": entry.pw_uid == me_uid})

    for kind, keys in identities or ():
        try:
            if kind == "unix-user":
                add(getpwuid(int(keys.get("uid"))))
            elif kind == "unix-group":
                for member in getgrgid(int(keys.get("gid"))).gr_mem:
                    try:
                        add(getpwnam(member))
                    except KeyError:
                        pass
        except (KeyError, TypeError, ValueError):
            continue
    if any(p["uid"] != 0 for p in out):
        out = [p for p in out if p["uid"] != 0]
    out.sort(key=lambda p: (not p["me"], p["full_name"].lower()))
    return out


def ask_line(person):
    """The line under the heading for the chosen person."""
    if person is None:
        return "An administrator's password is needed to allow this."
    if person["me"]:
        return "Enter your password to allow this."
    return "Enter %s's password to allow this." % person["full_name"]


def prompt_label(prompt):
    """A PAM prompt as a field's placeholder: "Password: " -> "Password"."""
    text = (prompt or "").strip().rstrip(":").strip()
    if not text or text.lower() in ("password", "passwd"):
        return "Password"
    return text[:1].upper() + text[1:]


# ---- a finger or a face first (as Windows Hello) ----
#
# Settings > Sign-in options > Administrator tasks puts a fingerprint or a
# face into /etc/pam.d/polkit-1 (kite-signin), before the password: PAM tries
# them first, each with its own time limit (pam_fprintd timeout=10, Howdy's
# own), and asks for the password when they do not let the person in. The
# card follows PAM: it opens on the first method that is switched on ("Touch
# the fingerprint reader"), shows what PAM says about it, and shows the
# password field when PAM asks for the password.
#
# "Use your password instead" (or the other method) cannot answer a PAM
# module that is waiting for a finger: the card ends that conversation and
# starts a new one, and before it writes which methods to leave out to
# $XDG_RUNTIME_DIR/kite-polkit-skip ("PID METHOD ..."). kite-signin's lines in
# polkit-1 ask kite-auth-notice "skip-METHOD" before each method; it answers
# yes only for a helper started by this process (the PID). The file can only
# make PAM leave a method out and ask for the password, never skip the
# password. polkit-1 files from before these lines have none: then the card
# still shows the password field at once, and the typed password is answered
# when PAM asks for it (after the method's time limit).

PAM_SERVICE = "polkit-1"
ORDER = ("face", "fingerprint")           # kite-signin's order: a face needs no touch
SKIP_FILE = "kite-polkit-skip"
SKIP_MARK = "kite-auth-notice skip-"      # kite-signin's lines that can leave a method out
BIO_WAIT = {"fingerprint": "Touch the fingerprint reader", "face": "Looking for your face…"}
BIO_FAILED = {"fingerprint": "Fingerprint not recognised", "face": "Face not recognised"}
BIO_ASK = {"fingerprint": "Use your fingerprint to allow this.", "face": "Use your face to allow this."}
BIO_TIMEOUT = {"fingerprint": "The fingerprint reader stopped waiting. Type your password instead.",
               "face": "Your face wasn't seen in time. Type your password instead."}
BIO_ICONS = {"fingerprint": "auth-fingerprint-symbolic", "face": "auth-face-symbolic"}
USE_PASSWORD = "Use your password instead"
USE_METHOD = {"fingerprint": "Use your fingerprint instead", "face": "Use your face instead"}
MORE_CHOICES = "More choices"
CHOICE_NAMES = {"face": "Face", "fingerprint": "Fingerprint", "password": "Password"}
CHOICE_ICONS = dict(BIO_ICONS, password="dialog-password-symbolic")
RETRY_LINK = "retry"
_TIMEOUT = re.compile(r"\btim(?:e|ed)[ -]?out\b|\btimeout\b", re.I)


def pam_text(folder=None):
    """/etc/pam.d/polkit-1 as text, or "" (the vendor's own file has no
    methods in it)."""
    folder = folder or os.environ.get("KITE_PAM_DIR", "/etc/pam.d")
    try:
        with open(os.path.join(folder, PAM_SERVICE), encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def admin_methods(text):
    """The methods PAM tries before the password for administrator tasks, in
    its order (the lock screen's reading of kite-signin's block)."""
    from kitelock import signin
    on = signin.methods_in(text)
    return [m for m in ORDER if m in on]


def can_skip(text):
    """Whether polkit-1 lets the card leave a method out (kite-signin's
    skip lines are there)."""
    return SKIP_MARK in (text or "")


def skip_for(choice, methods):
    """The methods to leave out for a choice: None tries them all, "password"
    none, a method only that one."""
    if choice is None:
        return []
    if choice == "password":
        return list(methods)
    return [m for m in methods if m != choice]


def bio_event(text, current=None):
    """("wait" | "failed" | "timeout", method) for a PAM message about a
    finger or a face, else (None, None). A failure or a time-out that names
    no method ("Verification timed out") is about CURRENT."""
    from kitelock import signin
    timeout = bool(_TIMEOUT.search(text or ""))
    failed = signin.is_failure(text)
    kind = signin.kind_of(text) or (current if (timeout or failed) else None)
    if kind not in BIO_WAIT:
        return None, None
    if timeout:
        return "timeout", kind
    if failed:
        return "failed", kind
    return "wait", kind


def switch_label(mode, methods):
    """The link under the card that changes the way in: None when there is
    no other way."""
    if not methods:
        return None
    if len(methods) > 1:
        return MORE_CHOICES
    return USE_PASSWORD if mode == "bio" else USE_METHOD[methods[0]]


def skip_path():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid(), SKIP_FILE)


def write_skip(skip, path=None, pid=None):
    """Tell kite-signin's PAM lines which methods to leave out for this
    process's next helper (nothing to leave out: the file goes)."""
    path = path or skip_path()
    try:
        if not skip:
            os.remove(path)
            return
        tmp = path + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("%d %s\n" % (pid or os.getpid(), " ".join(skip)))
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except OSError:
        pass


# ---------------------------------------------------------------- the agent

class Request:
    def __init__(self, invocation, action_id, message, icon_name, details, cookie, identities):
        self.invocation = invocation
        self.action_id, self.message, self.icon_name = action_id, message, icon_name
        self.details, self.cookie, self.identities = details, cookie, identities
        self.done = False

    def reply(self, error=None):
        if self.done:
            return
        self.done = True
        try:
            if error:
                self.invocation.return_dbus_error(ERR_CANCELLED, error)
            else:
                self.invocation.return_value(None)
        except Exception as e:
            log("answer: %s: %s" % (type(e).__name__, e))


class Agent:
    def __init__(self, app):
        self.app = app
        self.bus = None
        self.object_id = 0
        self.watch = 0
        self.owner = None            # polkitd's unique bus name
        self.registered = False
        self.subject = None
        self.queue = []
        self.current = None
        self.prompt = None

    def start(self):
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            info = Gio.DBusNodeInfo.new_for_xml(INTROSPECTION).interfaces[0]
            self.object_id = self.bus.register_object(AGENT_PATH, info, self.on_call, None, None)
        except Exception as e:
            log("no system bus (%s: %s)" % (type(e).__name__, e))
            return self
        self.watch = Gio.bus_watch_name_on_connection(self.bus, POLKIT, Gio.BusNameWatcherFlags.NONE,
                                                      self.on_polkit, self.on_polkit_gone)
        # polkitd is started by the bus on demand: ask for it once now, so
        # the agent is there before the first request.
        GLib.idle_add(self.register)
        return self

    def stop(self):
        for req in [self.current] + self.queue:
            if req is not None:
                req.reply("The desktop is closing")
        self.queue, self.current = [], None
        if self.prompt is not None:
            self.prompt.close()
            self.prompt = None
        if self.registered:
            try:
                from gi.repository import Polkit
                Polkit.Authority.get_sync(None).unregister_authentication_agent_sync(
                    self.subject, AGENT_PATH, None)
            except Exception:
                pass
            self.registered = False
        if self.watch:
            Gio.bus_unwatch_name(self.watch)
            self.watch = 0
        if self.object_id and self.bus is not None:
            self.bus.unregister_object(self.object_id)
            self.object_id = 0

    # ---- registration ----
    def session_subject(self):
        import gi
        gi.require_version("Polkit", "1.0")
        from gi.repository import Polkit
        try:
            return Polkit.UnixSession.new_for_process_sync(os.getpid(), None)
        except GLib.Error as e:
            sid = os.environ.get("XDG_SESSION_ID")
            if sid:
                return Polkit.UnixSession.new(sid)
            raise e

    def register(self):
        if self.registered or self.bus is None:
            return False
        try:
            import gi
            gi.require_version("Polkit", "1.0")
            from gi.repository import Polkit
            self.subject = self.session_subject()
            # polkit's messages in English, whatever the language: message_phrase() reads
            # them, and they stand in an English sentence.
            Polkit.Authority.get_sync(None).register_authentication_agent_sync(
                self.subject, "C", AGENT_PATH, None)
            self.registered = True
            log("registered for session %s" % self.subject.get_session_id())
        except Exception as e:
            log("cannot register (%s)" % getattr(e, "message", e))
        return False

    def on_polkit(self, _bus, _name, owner):
        before, self.owner = self.owner, owner
        if before is not None and before != owner:
            self.registered = False          # a new polkitd knows no agents
        GLib.idle_add(self.register)

    def polkit_owner(self):
        """polkitd's unique name (asked once when the watch has not said yet)."""
        if self.owner is None and self.bus is not None:
            try:
                self.owner = self.bus.call_sync(
                    "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "GetNameOwner",
                    GLib.Variant("(s)", (POLKIT,)), GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE,
                    1000, None).unpack()[0]
            except GLib.Error:
                pass
        return self.owner

    def on_polkit_gone(self, _bus, _name):
        self.owner = None
        self.registered = False
        # polkitd went away with its requests: nobody waits for an answer.
        for req in [self.current] + self.queue:
            if req is not None:
                req.done = True
        self.queue = []
        if self.current is not None:
            self.finish()

    # ---- requests ----
    def on_call(self, _bus, sender, _path, _iface, method, params, invocation):
        if sender != self.polkit_owner():
            invocation.return_dbus_error(ERR_FAILED, "Only polkitd may call the authentication agent")
            return
        try:
            if method == "BeginAuthentication":
                action_id, message, icon_name, details, cookie, identities = params.unpack()
                req = Request(invocation, action_id, message, icon_name, dict(details), cookie,
                              [(kind, dict(keys)) for kind, keys in identities])
                log("%s asks for %s" % (details.get("polkit.subject-pid", "?"), action_id))
                self.queue.append(req)
                self.next()
            elif method == "CancelAuthentication":
                (cookie,) = params.unpack()
                self.cancel(cookie)
                invocation.return_value(None)
            else:
                invocation.return_dbus_error(ERR_FAILED, "No such method")
        except Exception as e:
            log("%s: %s: %s" % (method, type(e).__name__, e))
            try:
                invocation.return_dbus_error(ERR_FAILED, str(e))
            except Exception:
                pass

    def cancel(self, cookie):
        for req in list(self.queue):
            if req.cookie == cookie:
                self.queue.remove(req)
                req.reply("Cancelled by polkit")
        if self.current is not None and self.current.cookie == cookie:
            self.current.reply("Cancelled by polkit")
            self.finish()

    def next(self):
        if self.current is not None or not self.queue:
            return
        self.current = self.queue.pop(0)
        try:
            self.prompt = Prompt(self, self.current)
            self.prompt.show()
        except Exception as e:
            log("cannot ask (%s: %s)" % (type(e).__name__, e))
            self.current.reply("The prompt could not be shown")
            self.finish()

    def finish(self):
        if self.prompt is not None:
            self.prompt.close()
            self.prompt = None
        self.current = None
        GLib.idle_add(lambda: (self.next(), False)[1])


class Prompt:
    """The card for one request, and its PAM conversation."""
    SHAKE_MS = 260

    def __init__(self, agent, req):
        self.agent, self.req = agent, req
        self.dialog = None
        self.session = None
        self.waiting = False         # PAM has asked for the password
        self.queued = None           # typed and allowed before PAM asked
        self.checking = False
        self.closed = False
        uid = os.getuid()
        self.people = people_from(req.identities, uid)
        self.person = self.people[0] if self.people else None
        try:
            self.me = pwd.getpwuid(uid).pw_name
        except KeyError:
            self.me = None
        self.asked = False           # PAM has asked for something in this conversation
        self.retry = 0
        self.wait = tries.Wait(lambda: tries.left(self.person["name"], "polkit-1", self.me),
                               lambda words: self.say_error(self.said(words)), self.wait_over)
        pid = req.details.get("polkit.subject-pid")
        self.index = desktop_index(data_dirs())
        self.app = app_from_chain(read_chain(pid), self.index, focused_app)
        # A finger or a face first, when Settings switched one on for
        # administrator tasks; nothing changes when none is.
        text = pam_text()
        self.methods = admin_methods(text)
        self.skippable = can_skip(text)
        self.choice = None               # None: PAM's order; "password"; or one method
        self.mode = "password"           # what the card shows: "bio" or "password"
        self.bio_kind = None
        self.bio_state = None            # "wait" or "failed"

    # ---- the card ----
    def name_of(self, program):
        prog = program_name((program or "").split())
        hit = KNOWN.get(prog) or self.index.get(prog)
        return hit[0] if hit else None

    def said(self, text):
        """TEXT in the dialog's own words, where it has any: on a phone "this phone", and "PIN" where the
        person's password is one (kite-mobile's PhoneDialog)."""
        words = getattr(self.dialog, "said", None)
        return words(text, bool(self.person and self.person["me"])) if words else text

    def show(self):
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
        from . import app as shell_app
        from . import sysdialog, tips
        req = self.req
        sysdialog.load_style()
        shell_app.load_styles((STYLE,), os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell"))
        self.dialog = _Dialog(self.agent.app, "kite-polkit-dialog")
        words = self.said(phrase(req.action_id, req.message, req.details, self.name_of))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        head = Gtk.Box(spacing=14)
        icon = Gtk.Image.new_from_icon_name(self.icon_name(), Gtk.IconSize.DIALOG)
        icon.set_pixel_size(40)
        icon.set_valign(Gtk.Align.START)
        icon.get_style_context().add_class("kite-polkit-app-icon")
        head.pack_start(icon, False, False, 0)
        texts = sysdialog.heading(heading(self.app["name"], words), self.said(ask_line(self.person)))
        self.sub = texts.get_children()[-1]
        head.pack_start(texts, True, True, 0)
        box.pack_start(head, False, False, 0)

        if len(self.people) > 1:
            box.pack_start(self.picker(), False, False, 0)
        elif self.person is not None and not self.person["me"]:
            row = self.person_row(self.person)
            row.get_style_context().add_class("kite-polkit-person-single")
            box.pack_start(row, False, False, 0)

        # The finger or the face (Windows Hello): a picture and what to do,
        # in the card's middle; shown instead of the password field.
        self.bio = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, no_show_all=True)
        self.bio.get_style_context().add_class("kite-polkit-bio")
        self.bio_icon = Gtk.Image()
        self.bio_icon.set_pixel_size(48)
        self.bio_icon.get_style_context().add_class("kite-polkit-bio-icon")
        self.bio_icon.show()
        self.bio_text = Gtk.Label(justify=Gtk.Justification.CENTER, wrap=True, max_width_chars=40)
        self.bio_text.get_style_context().add_class("kite-polkit-bio-text")
        self.bio_text.connect("activate-link", self.on_bio_link)
        self.bio_text.show()
        self.bio.pack_start(self.bio_icon, False, False, 0)
        self.bio.pack_start(self.bio_text, False, False, 0)
        box.pack_start(self.bio, False, False, 0)

        form = self.form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.entry = Gtk.Entry(visibility=False)
        self.entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.entry.set_placeholder_text(self.said("Password"))
        self.entry.get_style_context().add_class("kite-dialog-entry")
        self.entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
        self.entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, self.said("Show password"))
        self.entry.connect("icon-press", self.on_peek)
        self.entry.connect("changed", self.on_changed)
        self.entry.connect("activate", lambda *_a: self.on_allow())          # Enter allows
        self.entry.connect("key-press-event", self.on_entry_key)
        form.pack_start(self.entry, False, False, 0)
        # The finger or face line, and the error line (hidden until needed).
        self.method = Gtk.Box(spacing=8, no_show_all=True)
        self.method_icon = Gtk.Image()
        self.method_icon.set_pixel_size(16)
        self.method_icon.show()
        self.method_text = Gtk.Label(xalign=0, wrap=True, max_width_chars=44)
        self.method_text.get_style_context().add_class("kite-polkit-method")
        self.method_text.show()
        self.method.pack_start(self.method_icon, False, False, 0)
        self.method.pack_start(self.method_text, True, True, 0)
        form.pack_start(self.method, False, False, 0)
        self.error = Gtk.Label(xalign=0, wrap=True, max_width_chars=44, no_show_all=True)
        self.error.get_style_context().add_class("kite-polkit-error")
        form.pack_start(self.error, False, False, 0)
        box.pack_start(form, False, False, 0)

        # "Use your password instead" / "More choices" (both methods on):
        # the other ways in, as Windows' sign-in options.
        self.switch = sysdialog.button(self.said(USE_PASSWORD))
        self.switch.get_style_context().add_class("kite-dialog-link")
        self.switch.get_style_context().add_class("kite-polkit-switch")
        self.switch.set_halign(Gtk.Align.START)
        self.switch.set_no_show_all(True)
        self.switch.connect("clicked", self.on_switch)
        # the links and what they open, close together under the card's body
        tail = self.tail = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        tail.pack_start(self.switch, False, False, 0)
        self.choices = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                    transition_duration=120)
        row = Gtk.Box(spacing=8, margin_top=6)
        self.choice_buttons = {}
        for choice in [m for m in ORDER if m in self.methods] + ["password"]:
            button = Gtk.Button()
            button.get_style_context().add_class("kite-polkit-choice")
            inner = Gtk.Box(spacing=6)
            icon = Gtk.Image.new_from_icon_name(CHOICE_ICONS[choice], Gtk.IconSize.BUTTON)
            icon.set_pixel_size(16)
            inner.pack_start(icon, False, False, 0)
            inner.pack_start(Gtk.Label(label=self.said(CHOICE_NAMES[choice])), False, False, 0)
            button.add(inner)
            button.set_tooltip_text(self.said(CHOICE_NAMES[choice]))
            button.connect("clicked", lambda _b, c=choice: self.choose(c))
            row.pack_start(button, False, False, 0)
            self.choice_buttons[choice] = button
        self.choices.add(row)
        tail.pack_start(self.choices, False, False, 0)

        # Details: what exactly was asked (Windows' "Show more details").
        self.more = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN,
                                 transition_duration=120)
        more = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=4)
        lines = []
        if self.app["program"]:
            lines.append(("App", self.app["program"]))
        prog = program_of(req.message, req.details) if req.action_id == "org.freedesktop.policykit.exec" else ""
        if prog:
            lines.append(("Runs", prog))
        lines.append(("Action", req.action_id))
        if req.message:
            lines.append(("Message", req.message))
        for label, value in lines:
            line = tips.long_words(Gtk.Label(xalign=0, max_width_chars=52))     # a path is one long word
            line.set_markup("<b>%s</b>  %s" % (GLib.markup_escape_text(label), GLib.markup_escape_text(value)))
            line.get_style_context().add_class("kite-polkit-detail")
            more.pack_start(line, False, False, 0)
        self.more.add(more)
        tail.pack_start(self.more, False, False, 0)
        box.pack_start(tail, False, False, 0)

        foot = Gtk.Box(spacing=8)
        details = sysdialog.button("Show details")
        details.get_style_context().add_class("kite-dialog-link")
        details.connect("clicked", self.on_details)
        foot.pack_start(details, False, False, 0)
        self.cancel_button = sysdialog.button("Cancel")
        self.cancel_button.connect("clicked", lambda *_a: self.on_cancel())
        self.allow = sysdialog.button("Allow", accent=True)
        self.allow.connect("clicked", lambda *_a: self.on_allow())
        # Two buttons of one width, as Windows' Yes / No; wide enough for
        # "Checking…", so nothing moves while the password is checked.
        pair = Gtk.Box(spacing=8, homogeneous=True)
        self.allow.set_size_request(108, -1)
        pair.pack_start(self.allow, True, True, 0)
        pair.pack_start(self.cancel_button, True, True, 0)
        foot.pack_end(pair, False, False, 0)
        box.pack_start(foot, False, False, 2)

        self.dialog.on_cancel = self.on_cancel
        self.dialog.set_content(box)
        self.dialog.present(focus=self.entry)
        self.on_changed()
        self.begin()
        GLib.idle_add(lambda: (self.set_mode(self.mode, focus=True) if not self.closed else None, False)[1])

    def icon_name(self):
        from gi.repository import Gtk
        theme = Gtk.IconTheme.get_default()
        for name in (self.app.get("icon"), self.req.icon_name, "security-high"):
            if not name:
                continue
            if name.startswith("/") and os.path.isfile(name):
                return name
            if theme.has_icon(name) and name not in ("dialog-password", "dialog-authentication"):
                return name
        return "dialog-password"

    def picker(self):
        from gi.repository import Gtk
        frame = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE, activate_on_single_click=True)
        frame.get_style_context().add_class("kite-polkit-people")
        for person in self.people:
            row = Gtk.ListBoxRow()
            row.person = person
            row.add(self.person_row(person))
            frame.add(row)
            if person is self.person:
                frame.select_row(row)
        frame.connect("row-selected", self.on_person)
        if len(self.people) > 3:
            scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_height=True, max_content_height=3 * 44)
            scroller.add(frame)
            return scroller
        return frame

    def person_row(self, person):
        from gi.repository import Gtk, Pango
        from kitelock import people as kpeople
        from . import tips
        row = Gtk.Box(spacing=10)
        row.get_style_context().add_class("kite-polkit-person")
        path = kpeople.picture(kpeople.Person(person["name"], person["full_name"], person["uid"],
                                              person["home"], None))
        row.pack_start(avatar(path, 28), False, False, 0)
        name = Gtk.Label(label=person["full_name"], xalign=0, ellipsize=Pango.EllipsizeMode.END)
        tips.when_cut(name, name)
        row.pack_start(name, True, True, 0)
        if person["me"]:
            you = Gtk.Label(label="You", xalign=1)
            you.get_style_context().add_class("kite-polkit-you")
            row.pack_end(you, False, False, 0)
        return row

    # ---- the PAM conversation (polkit's helper does the checking) ----
    def begin(self):
        import gi
        gi.require_version("Polkit", "1.0")
        gi.require_version("PolkitAgent", "1.0")
        from gi.repository import Polkit, PolkitAgent
        self.end_session()
        if self.person is None:
            self.say_error(self.said("Nobody on this computer can allow this."))
            self.entry.set_sensitive(False)
            self.allow.set_sensitive(False)
            return
        self.waiting = False
        self.method.hide()                    # PAM says again if a finger or face is tried
        # Which methods PAM tries this time, and what the card shows first.
        skip = skip_for(self.choice, self.methods) if self.skippable else []
        tried = [m for m in self.methods if m not in skip]
        if (not tried or self.choice == "password") and self.wait.start():
            # PAM would say no at once, again and again (kite-password-guard)
            self.bio_state = None
            self.set_mode("password")
            self.entry.set_sensitive(False)
            return
        self.entry.set_sensitive(True)
        self.asked = False
        write_skip(skip if self.methods else [])
        if tried and self.choice != "password":
            self.bio_kind = self.choice if self.choice in tried else tried[0]
            self.bio_state = "wait"
            self.set_mode("bio")
        else:
            self.bio_state = None
            self.set_mode("password")
        self.session = PolkitAgent.Session.new(Polkit.UnixUser.new(self.person["uid"]), self.req.cookie)
        self.session.connect("request", self.on_request)
        self.session.connect("show-info", self.on_info)
        self.session.connect("show-error", self.on_pam_error)
        self.session.connect("completed", self.on_completed)
        self.session.initiate()

    def begin_again(self):
        self.retry = 0
        self.error.hide()
        self.begin()
        return False

    def wait_over(self):
        self.error.hide()
        self.begin()

    def end_session(self):
        self.wait.stop()
        if self.retry:
            GLib.source_remove(self.retry)
            self.retry = 0
        if self.session is not None:
            session, self.session = self.session, None
            try:
                session.cancel()
            except Exception:
                pass

    def on_request(self, session, prompt, echo_on):
        if session is not self.session:
            return
        self.waiting = self.asked = True
        self.entry.set_visibility(bool(echo_on))
        self.entry.set_placeholder_text(self.said(prompt_label(prompt)))
        if self.mode == "bio" and self.bio_state != "failed":
            # the methods are over without a word (no reader, nothing
            # added): the password, as if nothing else were switched on
            self.set_mode("password")
        if self.queued is not None:
            text, self.queued = self.queued, None
            self.answer(text)
            return
        self.set_checking(False)

    def on_info(self, session, text):
        if session is not self.session or tries.is_wait(text):
            return
        if not self.on_bio(text):
            self.show_method(text)

    def on_pam_error(self, session, text):
        if session is not self.session:
            return
        if self.on_bio(text):
            return
        from kitelock import signin
        if signin.kind_of(text) or signin.is_failure(text):
            self.show_method(text, failed=True)
        else:
            log("PAM: %s" % text)

    def on_bio(self, text):
        """A PAM message about a finger or a face, on the card. False when
        the message is about something else."""
        event, kind = bio_event(text, self.bio_kind)
        if event is None:
            return False
        if self.mode != "bio":
            # the password is shown (chosen, or an old polkit-1 that cannot
            # leave the method out): the method's line under the field
            self.show_method(text, failed=event != "wait")
            return True
        if event in ("wait", "failed"):
            self.bio_kind, self.bio_state = kind, event
            self.set_mode("bio", focus=False)
            if event == "failed":
                self.shake()
        else:
            # timed out: the password field, at once
            self.choose("password")
            self.method_icon.set_from_icon_name(BIO_ICONS[kind], 1)
            self.method_text.set_text(self.said(BIO_TIMEOUT[kind]))
            self.method.show()
        return True

    # ---- the way in: a finger, a face or the password ----
    def set_mode(self, mode, focus=True):
        self.mode = mode
        bio = mode == "bio"
        self.bio.set_visible(bio)
        self.form.set_visible(not bio)
        self.allow.set_visible(not bio)
        if bio and self.bio_kind:
            self.show_bio(self.bio_kind, self.bio_state or "wait")
            self.sub.set_text(BIO_ASK[self.bio_kind])
        else:
            self.sub.set_text(self.said(ask_line(self.person)))
        label = switch_label(mode, self.methods)
        # no empty row (and no gap) under the field when there is nothing in it
        self.tail.set_visible(bool(self.methods) or self.more.get_reveal_child())
        self.switch.set_visible(label is not None)
        if label:
            self.switch.set_label(self.said(label))
        for choice, button in self.choice_buttons.items():
            current = choice == ("password" if not bio else self.bio_kind)
            button.set_sensitive(not current)
            ctx = button.get_style_context()
            (ctx.add_class if current else ctx.remove_class)("current")
        if not bio and focus and self.entry.get_sensitive():
            self.entry.grab_focus()

    def show_bio(self, kind, state):
        self.bio_kind, self.bio_state = kind, state
        self.bio_icon.set_from_icon_name(BIO_ICONS[kind], 6)          # Gtk.IconSize.DIALOG
        self.bio_icon.set_pixel_size(48)
        ctx = self.bio.get_style_context()
        if state == "failed":
            ctx.add_class("failed")
            self.bio_text.set_markup('%s — <a href="%s">try again</a>' % (
                GLib.markup_escape_text(BIO_FAILED[kind]), RETRY_LINK))
        else:
            ctx.remove_class("failed")
            self.bio_text.set_text(BIO_WAIT[kind])
        if self.mode == "bio":
            self.sub.set_text(BIO_ASK[kind])

    def on_bio_link(self, _label, uri):
        if uri == RETRY_LINK:
            self.choose(self.bio_kind)
        return True

    def on_switch(self, _button):
        if len(self.methods) > 1:
            self.choices.set_reveal_child(not self.choices.get_reveal_child())
        elif self.mode == "bio":
            self.choose("password")
        else:
            self.choose(self.methods[0])

    def choose(self, choice):
        """Change the way in: the password field at once, or a new PAM
        conversation that tries only the chosen method."""
        self.choices.set_reveal_child(False)
        self.error.hide()
        if choice == "password":
            self.choice = "password"
            self.method.hide()
            if self.waiting or not self.skippable:
                # PAM asks for the password already (the method is over),
                # or cannot leave it out: the typed password waits for it
                self.bio_state = None
                self.set_mode("password")
            else:
                self.begin()
            return
        if choice not in self.methods:
            return
        self.choice = choice
        self.queued = None
        self.set_checking(False)
        self.entry.set_text("")
        self.begin()

    def on_completed(self, session, gained):
        if session is not self.session:
            return
        self.session = None
        if self.closed:
            return
        if gained:
            log("allowed %s" % self.req.action_id)
            self.req.reply()
            self.agent.finish()
            return
        if self.mode == "bio":
            # PAM gave up without asking for the password: the password
            self.choice = "password"
            self.begin()
            return
        # Wrong password (or a finger that did not match): say so, try again,
        # with the password straight away (as Windows stays on the PIN).
        if self.methods:
            self.choice = "password"
        self.set_checking(False)
        if not self.asked and tries.left(self.person["name"], "polkit-1", self.me) == 0:
            # Refused before anything was asked: not again and again as fast as the computer can.
            self.say_error(self.said("The password cannot be checked just now. Trying again."))
            self.retry = GLib.timeout_add_seconds(3, self.begin_again)
            return
        self.say_error(self.said(WRONG))        # (begin() says so when the next one has to wait)
        self.entry.set_text("")
        self.entry.get_style_context().add_class("error")
        self.entry.grab_focus()
        self.shake()
        self.begin()

    def answer(self, text):
        self.waiting = False
        self.set_checking(True)
        try:
            self.session.response(text)
        except Exception as e:
            log("response: %s" % e)

    def show_method(self, text, failed=False):
        from kitelock import signin
        kind = signin.kind_of(text)
        if kind is None:
            self.method_icon.set_from_icon_name("dialog-information-symbolic", 1)
            self.method_text.set_text(text.strip())
        else:
            self.method_icon.set_from_icon_name(signin.ICONS.get(kind, "dialog-password-symbolic"), 1)
            if failed:
                self.method_text.set_text(self.said("%s. Type your password instead." % signin.failed_words(kind)))
            else:
                self.method_text.set_text(self.said("%s, or type your password" % signin.prompt_words(kind)))
        self.method.show()

    # ---- what the person does ----
    def on_changed(self, *_a):
        if self.checking:
            return
        self.allow.set_sensitive(bool(self.entry.get_text()))
        if self.entry.get_text():
            self.entry.get_style_context().remove_class("error")

    def on_entry_key(self, _entry, event):
        """Enter by its key name too: GTK's own binding goes by the key's
        code, which a virtual keyboard (wtype, an on-screen keyboard) can
        change under it."""
        from gi.repository import Gdk
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            self.on_allow()
            return True
        return False

    def on_allow(self):
        text = self.entry.get_text()
        if not text or self.checking or self.session is None:
            return
        self.error.hide()
        if self.waiting:
            self.answer(text)
        else:
            # PAM is still waiting for a finger or a face: answer as soon as
            # it asks for the password.
            self.queued = text
            self.set_checking(True)

    def on_cancel(self):
        if self.closed:
            return
        log("cancelled %s" % self.req.action_id)
        self.req.reply("Cancelled by the user")
        self.agent.finish()

    def on_person(self, _box, row):
        if row is None or getattr(row, "person", None) is self.person:
            return
        self.person = row.person
        self.sub.set_text(self.said(ask_line(self.person)))
        self.error.hide()
        self.method.hide()
        self.queued = None
        self.set_checking(False)
        self.entry.set_text("")
        self.begin()
        # after the click has finished focusing the row: typing goes to the field
        GLib.idle_add(lambda: (self.entry.grab_focus() if not self.closed else None, False)[1])

    def on_details(self, button):
        show = not self.more.get_reveal_child()
        self.more.set_reveal_child(show)
        self.tail.set_visible(bool(self.methods) or show)
        button.set_label("Hide details" if show else "Show details")
        if self.entry.get_sensitive():
            self.entry.grab_focus()           # typing goes on into the password

    def on_peek(self, entry, _pos, _event):
        from gi.repository import Gtk
        show = not entry.get_visibility()
        entry.set_visibility(show)
        entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,
                                      "view-conceal-symbolic" if show else "view-reveal-symbolic")
        entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY,
                                    self.said("Hide password" if show else "Show password"))

    def set_checking(self, on):
        self.checking = on
        self.entry.set_sensitive(not on)
        self.allow.set_label("Checking…" if on else "Allow")
        self.allow.set_sensitive(not on and bool(self.entry.get_text()))
        if not on:
            self.entry.grab_focus()

    def say_error(self, text):
        self.error.set_text(text)
        self.error.show()

    def shake(self):
        """Once to each side and back, 260 ms, a few pixels: "no"."""
        if self.dialog is None or self.dialog.card is None:
            return
        target = self.dialog.card.get_parent()
        start = [0]
        amplitude = 8

        def step(widget, clock):
            now = clock.get_frame_time()
            if not start[0]:
                start[0] = now
            t = (now - start[0]) / (self.SHAKE_MS * 1000.0)
            if t >= 1.0 or self.closed:
                widget.set_margin_start(amplitude)
                widget.set_margin_end(amplitude)
                return False
            import math
            dx = int(round(amplitude * math.sin(t * 3 * 2 * math.pi) * (1.0 - t)))
            widget.set_margin_start(amplitude + dx)
            widget.set_margin_end(amplitude - dx)
            return True

        target.set_margin_start(amplitude)
        target.set_margin_end(amplitude)
        target.add_tick_callback(step)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.end_session()
        if self.methods:
            write_skip([])
        if self.dialog is not None:
            self.dialog.on_cancel = None
            self.dialog.close()
            self.dialog = None


def avatar(path, size):
    """A round picture of a person (the symbolic one when there is none)."""
    from gi.repository import Gdk, GdkPixbuf, Gtk
    pixbuf = None
    if path:
        try:
            # twice as large as it is shown: sharp on a scaled screen
            pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, size * 2, size * 2, False)
        except GLib.Error:
            pixbuf = None
    if pixbuf is None:
        image = Gtk.Image.new_from_icon_name("avatar-default-symbolic", Gtk.IconSize.LARGE_TOOLBAR)
        image.set_pixel_size(size - 6)
        image.set_size_request(size, size)
        image.get_style_context().add_class("kite-polkit-avatar")
        return image
    area = Gtk.DrawingArea()
    area.set_size_request(size, size)

    def draw(_w, cr):
        import math
        cr.arc(size / 2.0, size / 2.0, size / 2.0, 0, 2 * math.pi)
        cr.clip()
        cr.scale(0.5, 0.5)
        Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
        cr.paint()
        return False

    area.connect("draw", draw)
    return area


def _dialog_class():
    from . import screens, sysdialog
    from gi.repository import GtkLayerShell

    class PolkitDialog(sysdialog.Dialog):
        """sysdialog's card on the main screen; a click beside it does not
        answer (only Cancel, Escape or Allow do)."""

        def _build(self):
            super()._build()
            try:
                monitor = screens.main_monitor()
                if monitor is not None:
                    GtkLayerShell.set_monitor(self.window, monitor)
            except Exception as e:
                log("main screen: %s" % e)

        def _on_press(self, _win, _event):
            return True

    return PolkitDialog


def _Dialog(app, name):
    return _dialog_class()(app, name)


_part = None


def start(app):
    global _part
    _part = Agent(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    from . import app as shell_app
    sys.exit(shell_app.run_alone("polkitagent"))
