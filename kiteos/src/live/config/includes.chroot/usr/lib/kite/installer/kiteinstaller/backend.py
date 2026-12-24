"""Talking to the back end, `kite-install-run` (part A of
docs/notes/own-installer-and-setup.md, section 8), without ever blocking
the main loop: both commands run as child processes whose output is read
with a GLib watch on its output pipe, a line at a time as it comes.

  probe(done)                       done(dict) or done(ProbeError)
  Run(plan, passphrase, on_line, on_exit)

KITE_INSTALL_RUN names another back end (the tests' stand-in).
"""
import json
import os
import tempfile

from gi.repository import Gio, GLib

from . import model

DEFAULT = "/usr/lib/kite/installer/kite-install-run"

# What may not cut an install short: sleep, a shutdown or restart, the lid and
# the power button. Held only while the back end writes, never for the app's
# whole life: logind (systemd 257) refuses Reboot and PowerOff outright under a
# "block" inhibitor, even from root and from the process that holds it, so a
# lock held until the window closed left the Done page's Restart, the desktop's
# Restart and Shut down and the power button doing nothing (2026.12.1).
INHIBIT_WHAT = "sleep:shutdown:handle-lid-switch:handle-power-key"
LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")


def command():
    return os.environ.get("KITE_INSTALL_RUN") or DEFAULT


def inhibit(why):
    """Take logind's block inhibitor for an install: its file descriptor
    (closing it lets go), or -1 with the reason when logind cannot be asked
    (no system bus: the install goes on without it). A stand-in back end
    (KITE_INSTALL_RUN, the tests) writes nothing: logind is left alone."""
    if os.environ.get("KITE_INSTALL_RUN"):
        return -1, "a stand-in back end (KITE_INSTALL_RUN) writes nothing"
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        reply, fds = bus.call_with_unix_fd_list_sync(
            LOGIND[0], LOGIND[1], LOGIND[2], "Inhibit",
            GLib.Variant("(ssss)", (INHIBIT_WHAT, "KiteOS installer", why, "block")),
            GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, 3000, None, None)
        return fds.get(reply.unpack()[0]), None
    except GLib.Error as e:
        return -1, e.message
    except Exception as e:                  # noqa: BLE001 - an odd reply must never stop the install
        return -1, "%s: %s" % (type(e).__name__, e)


def release(fd):
    if fd is not None and fd >= 0:
        try:
            os.close(fd)
        except OSError:
            pass


def probe(done):
    """Ask the back end what disks there are; done(probe dict) or
    done(model.ProbeError) later, from the main loop."""
    try:
        proc = Gio.Subprocess.new([command(), "probe"],
                                  Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE)
    except GLib.Error as e:
        error = model.ProbeError("The installer's disk tool could not start (%s)." % e.message)
        GLib.idle_add(lambda: (done(error), False)[1])
        return

    def finished(p, result):
        try:
            _ok, out, err = p.communicate_utf8_finish(result)
        except GLib.Error as e:
            done(model.ProbeError("The disks could not be read (%s)." % e.message))
            return
        if not p.get_successful():
            words = (err or "").strip().splitlines()
            done(model.ProbeError(words[-1] if words else "The disks could not be read."))
            return
        try:
            done(model.parse_probe(out or ""))
        except model.ProbeError as e:
            done(e)
    proc.communicate_utf8_async(None, None, finished)


class Run:
    """`kite-install-run run PLAN.json`: the plan in a private file, the
    passphrase (only when encrypting) as the first line of its stdin, every
    line it prints handed to on_line(line) as it comes, on_exit(status) at
    the end. Its stderr comes on the same stream (a crash is then seen)."""

    def __init__(self, plan, passphrase, on_line, on_exit, extra_args=()):
        self.on_line = on_line
        self.on_exit = on_exit
        self.folder = tempfile.mkdtemp(prefix="kite-installer-")
        self.plan_path = os.path.join(self.folder, "plan.json")
        fd = os.open(self.plan_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(plan, f, indent=1)
            f.write("\n")
        argv = [command(), "run", self.plan_path] + list(extra_args)
        # Before the first write, let go when the back end has ended (_ended).
        self.inhibitor, why_not = inhibit("Installing KiteOS")
        if self.inhibitor < 0:
            self.on_line("LOG sleep and shutdown are not held off during the install: %s" % why_not)
        try:
            self.proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE
                                           | Gio.SubprocessFlags.STDERR_MERGE)
        except GLib.Error:
            release(self.inhibitor)
            self.inhibitor = -1
            raise
        stdin = self.proc.get_stdin_pipe()
        try:
            if plan.get("encrypt"):
                # One short line: the pipe takes it at once, nothing waits here.
                stdin.write_all((passphrase or "").encode("utf-8") + b"\n", None)
        except GLib.Error as e:
            self.on_line("LOG the passphrase could not be handed over: %s" % e.message)
        finally:
            stdin.close(None)
        # The output, read as it comes: a watch on the pipe wakes the main
        # loop only when there is something to read (or the end).
        self.fd = self.proc.get_stdout_pipe().get_fd()
        os.set_blocking(self.fd, False)
        self.pending = b""
        self.watch = GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, self.fd,
                                           GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR,
                                           self._readable)

    def _readable(self, _fd, _condition):
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return GLib.SOURCE_CONTINUE
        except OSError:
            data = b""
        if data:
            self.pending += data
            *lines, self.pending = self.pending.split(b"\n")
            for line in lines:
                # a stray byte that is no UTF-8 (a tool's own output) must not stop the reading
                self.on_line(line.decode("utf-8", "replace"))
            return GLib.SOURCE_CONTINUE
        if self.pending:
            self.on_line(self.pending.decode("utf-8", "replace"))
            self.pending = b""
        self.watch = None
        self.proc.wait_async(None, self._ended)
        return GLib.SOURCE_REMOVE

    def _ended(self, proc, result):
        try:
            proc.wait_finish(result)
            status = proc.get_exit_status() if proc.get_if_exited() else 128 + proc.get_term_sig()
        except GLib.Error:
            status = 1
        # Nothing is written any more: Restart, Shut down and sleep work again.
        release(self.inhibitor)
        self.inhibitor = -1
        try:
            os.unlink(self.plan_path)
            os.rmdir(self.folder)
        except OSError:
            pass
        self.on_exit(status)
