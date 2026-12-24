"""A light tick through feedbackd (org.sigxcpu.Feedback): at a gesture's point
of no return, on a switch, on a long press. Fire and forget; without the
service nothing happens and nothing is tried again for a minute."""
import time

from gi.repository import Gio, GLib

# what happened -> feedbackd's event (freedesktop's event naming)
EVENTS = {"tick": "button-pressed", "long-press": "window-close", "error": "dialog-error", "switch": "button-pressed"}
_state = {"bus": None, "quiet_until": 0.0}


def haptic(kind="tick"):
    now = time.monotonic()
    if now < _state["quiet_until"]:
        return
    try:
        if _state["bus"] is None:
            _state["bus"] = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        _state["bus"].call("org.sigxcpu.Feedback", "/org/sigxcpu/Feedback", "org.sigxcpu.Feedback", "TriggerFeedback",
                           GLib.Variant("(ssa{sv}i)", (GLib.get_prgname() or "kite", EVENTS.get(kind, kind), {}, -1)),
                           None, Gio.DBusCallFlags.NO_AUTO_START, 500, None, _answered)
    except GLib.Error:
        _state["quiet_until"] = now + 60.0


def _answered(bus, result):
    try:
        bus.call_finish(result)
    except GLib.Error:
        _state["quiet_until"] = time.monotonic() + 60.0
