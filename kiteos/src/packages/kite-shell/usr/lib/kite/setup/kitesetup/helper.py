"""Asking the root helper (kite-setup-apply) for a change, from the app.

    helper.call(["timezone", "Asia/Jakarta"], done=lambda rc, lines: ...)
    helper.call(["user", "sam", "Sam Taylor"], secret="password",
                line=lambda text: ..., done=...)

It runs in a thread of its own; LINE (each line it prints, as it comes) and
DONE (exit status, all its lines) are called on the main loop. The command
is `sudo -n /usr/lib/kite/setup/kite-setup-apply` (the setup's account may
run it without a password: /etc/sudoers.d/kite-setup); KITE_SETUP_HELPER
replaces it in tests (words split as a shell would).
"""
import os
import shlex
import subprocess
import threading

from gi.repository import GLib

COMMAND = ["sudo", "-n", "/usr/lib/kite/setup/kite-setup-apply"]


def command():
    custom = os.environ.get("KITE_SETUP_HELPER")
    return shlex.split(custom) if custom else list(COMMAND)


def words(lines):
    """The helper's last line of complaint, without its name, for people."""
    for line in reversed(lines):
        line = line.strip()
        if line:
            return line.split("kite-setup-apply: ", 1)[-1]
    return "Something went wrong."


def run_sync(args, secret=None, on_line=None):
    """(exit status, [lines]) of the helper; blocks. ON_LINE(text) per line."""
    lines = []
    try:
        proc = subprocess.Popen(command() + list(args), stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        proc.stdin.write(((secret or "") + "\n").encode("utf-8") if secret is not None else b"")
        proc.stdin.close()
        for raw in proc.stdout:
            text = raw.decode("utf-8", "replace").rstrip("\n")
            lines.append(text)
            if on_line is not None:
                on_line(text)
        return proc.wait(), lines
    except OSError as e:
        return 127, lines + [str(e)]


def call(args, done=None, line=None, secret=None):
    def on_line(text):
        if line is not None:
            GLib.idle_add(lambda: (line(text), False)[1])

    def worker():
        rc, lines = run_sync(args, secret, on_line)
        if done is not None:
            GLib.idle_add(lambda: (done(rc, lines), False)[1])
    threading.Thread(target=worker, daemon=True).start()
