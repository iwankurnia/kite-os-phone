#!/usr/bin/python3
"""The login keyring of somebody who signs in for the first time.

pam_gnome_keyring makes it as the session opens, by asking the running gnome-keyring-daemon. That one (48.0) writes the file and
opens it, and yet its Secret Service has no collection "login" until it is started again: on the first day a browser could not keep
a password, and a stick with a password did not open, because it waited for the password to be remembered. The same after a keyring
that nobody can open was put aside. So the file is made a moment earlier, by a daemon of our own that ends at once; the session's
then finds it and opens it like on every other day.

Run as root by pam_exec with the password on stdin (what the keyring gets: with an encrypted home that is not the one typed,
pam_kite_crypt has put another in its place). Whatever goes wrong here, the sign-in goes on."""
import os
import pwd
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

DAEMON = "gnome-keyring-daemon"
UNLOCK, OK = 1, 0               # its control socket (daemon/control/gkd-control-codes.h); opening makes a keyring that is not there
PATIENCE = 8                    # s


def missing(home):
    return os.path.isdir(home) and not os.path.lexists(os.path.join(home, ".local", "share", "keyrings", "login.keyring"))


def ask(path, password):
    """What pam_gnome_keyring says to the daemon: a byte, then {length, what, length, password}."""
    with socket.socket(socket.AF_UNIX) as line:
        line.settimeout(PATIENCE)
        line.connect(path)
        line.sendall(b"\0")
        body = struct.pack(">II", UNLOCK, len(password)) + password
        line.sendall(struct.pack(">I", len(body) + 4) + body)
        answer = b""
        while len(answer) < 8:
            more = line.recv(8 - len(answer))
            if not more:
                return False
            answer += more
    return struct.unpack(">II", answer)[1] == OK


def make(password, home):
    """As the person."""
    place = tempfile.mkdtemp(prefix="kite-keyring-")
    child = None
    try:
        env = {"PATH": "/usr/bin:/bin", "HOME": home, "XDG_RUNTIME_DIR": place, "LANG": "C.UTF-8"}
        child = subprocess.Popen([DAEMON, "--foreground", "--components=pkcs11", "--control-directory=" + place], env=env, cwd=home,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        door, end = os.path.join(place, "control"), time.monotonic() + PATIENCE
        while not os.path.exists(door) and child.poll() is None and time.monotonic() < end:
            time.sleep(0.05)
        return ask(door, password)
    finally:
        if child is not None:
            child.terminate()
            try:
                child.wait(3)
            except subprocess.TimeoutExpired:
                child.kill()
        shutil.rmtree(place, ignore_errors=True)


def main():
    password = sys.stdin.buffer.read(4096).split(b"\0")[0]
    try:
        who = pwd.getpwnam(os.environ.get("PAM_USER", ""))
    except KeyError:
        return
    home = os.environ.get("KITE_HOME") if os.geteuid() else who.pw_dir          # (for tests)
    if not password or who.pw_uid < 1000 or not home or shutil.which(DAEMON) is None:
        return
    if os.geteuid() == 0:
        os.initgroups(who.pw_name, who.pw_gid)
        os.setresgid(who.pw_gid, who.pw_gid, who.pw_gid)
        os.setresuid(who.pw_uid, who.pw_uid, who.pw_uid)
    if missing(home):
        make(password, home)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:                      # noqa: BLE001 - nobody is kept out by this
        print("kite-keyring-first: %s: %s" % (type(e).__name__, e), file=sys.stderr)
