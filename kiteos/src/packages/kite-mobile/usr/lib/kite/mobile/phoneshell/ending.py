"""Shut down and Restart, for the power menu and the lock screen's. logind may refuse: while the kernel is written
nobody may switch the phone off. Then the person hears why, and does not wait before a phone that stays on."""
from gi.repository import Gio, GLib

LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")


def why_not(inhibitors, error):
    """A sentence. INHIBITORS: logind's list, (what, who, why, mode, uid, pid)."""
    for what, _who, why, mode, *_more in inhibitors:
        if mode == "block" and "shutdown" in what.split(":") and why:
            return "%s. Try again when that is done." % why.rstrip(".")
    return "The phone says: %s." % error.rstrip(".") if error else "The phone did not answer. Try again."


def end(action, refused):
    """ACTION: "shutdown" or "restart"; REFUSED(why not, a sentence)."""
    from kitelock import system

    def answered(error):
        if error is None:
            return
        bus = system.system_bus()

        def listed(conn, result):
            try:
                found = conn.call_finish(result).unpack()[0]
            except GLib.Error:
                found = []
            refused(why_not(found, error))
        if bus is None:
            refused(why_not([], ""))
        else:
            bus.call(*LOGIND, "ListInhibitors", None, None, Gio.DBusCallFlags.NONE, 3000, None, listed)
    system.do(action, answered)
