"""Headphones pulled out, switched off or out of reach: what plays pauses, as on
a phone, instead of going on aloud from the speakers. Every player that shows in
Quick settings (Music, Video, Brave, ...), through MPRIS. Plugged in again, it
stays paused.

Only when the output in use went by itself: choosing another output while the
headphones are still there pauses nothing. HDMI does not count (a screen that
sleeps or is undocked), nor a Bluetooth device that only changes to its call
sound (its card stays).

Costs: nothing runs. The `pactl subscribe` that the "microphone in use" sign
keeps already (media.watch_events) says when a card, an output or the default
changes; then the outputs are read once. Volume steps are not among those.
"""
import json
import sys
import time

SETTLE_MS = 60          # a few events for one plug: one read
FAREWELL = 5.0          # s between a Bluetooth output that goes and its card, when they do not go at once
PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
SCRIPT = "pactl -f json list sinks; printf '\\036'; pactl list cards short; printf '\\036'; pactl get-default-sink"
_state = {"watch": None}


# ------------------------------------------------------------- pure logic --
def matters(event, facility):
    return facility in ("card", "server") or (facility == "sink" and event in ("new", "remove"))


def read(text):
    """SCRIPT's printout: (sinks, {card names}, default sink's name), or None
    without a sound server."""
    parts = (text or "").split("\x1e")
    if len(parts) != 3:
        return None
    try:
        sinks = json.loads(parts[0])
    except ValueError:
        return None
    if not isinstance(sinks, list):
        return None
    return ([s for s in sinks if isinstance(s, dict) and s.get("name")],
            {line.split("\t")[1] for line in parts[1].splitlines() if line.count("\t") >= 1}, parts[2].strip())


def _port(sink):
    name = sink.get("active_port")
    return next((p for p in sink.get("ports") or [] if isinstance(p, dict) and p.get("name") == name), {})


def worn(sink):
    """Is SINK something one wears or takes along: headphones on the jack, a
    Bluetooth or USB device?"""
    kind = "%s %s" % (_port(sink).get("type") or "", _port(sink).get("name") or "")
    props = sink.get("properties") or {}
    return sink["name"].startswith("bluez_output.") or props.get("device.bus") in ("bluetooth", "usb") \
        or "headphone" in kind.lower() or "headset" in kind.lower()


def output(sinks, default):
    """The output in use, if it is worn: (its name, its port), else None."""
    for sink in sinks:
        if sink["name"] == default:
            return (default, sink.get("active_port")) if worn(sink) else None
    return None


def leaves(before, sinks, cards):
    """A Bluetooth output has gone and its card has not: it changes to its call
    sound, or its card goes a moment later (switched off, out of reach)."""
    return before is not None and before[0].startswith("bluez_output.") and not gone(before, sinks, cards) \
        and all(s["name"] != before[0] for s in sinks)


def gone(before, sinks, cards):
    """Has BEFORE (output()) gone by itself?"""
    if before is None:
        return False
    name, port = before
    for sink in sinks:
        if sink["name"] == name:
            state = next((p.get("availability") for p in sink.get("ports") or [] if p.get("name") == port), None)
            return state == "not available"
    if name.startswith("bluez_output."):        # bluez_output.AA_BB_CC_DD_EE_FF.1: its card
        return "bluez_card." + name.split(".")[1] not in cards
    return True


# ------------------------------------------------------------------- shell --
class Watch:
    leaving = None              # (a Bluetooth output that went without its card, until when)

    def __init__(self):
        from . import media
        self.before = None
        self.known = False
        self.settle = 0
        self.volume = media.volume()
        self.handle = self.volume.watch_events(self.on_event)

    def on_event(self, event, facility):
        from gi.repository import GLib
        if (event, facility) == ("gone", "server"):
            self.known = False                  # a sound server that restarts is no pulled plug
        elif matters(event, facility) and not self.settle:
            self.settle = GLib.timeout_add(SETTLE_MS, self.look)

    def look(self):
        from gi.repository import Gio, GLib
        self.settle = 0
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        launcher.setenv("LC_ALL", "C", True)
        try:
            proc = launcher.spawnv(["sh", "-c", SCRIPT])
        except GLib.Error:
            return False

        def finished(p, result):
            try:
                _ok, text, _err = p.communicate_utf8_finish(result)
            except GLib.Error:
                return
            self.seen(read(text))
        proc.communicate_utf8_async(None, None, finished)
        return False

    def seen(self, now):
        if now is None or not now[0]:
            return
        sinks, cards, default = now
        leaving, self.leaving = self.leaving, None
        if self.known and gone(self.before, sinks, cards):
            pause_all()
        elif leaving is not None and time.monotonic() < leaving[1]:
            if gone(leaving[0], sinks, cards):
                pause_all()                     # the player went on by the speakers for that moment
            elif leaves(leaving[0], sinks, cards):
                self.leaving = leaving
        elif self.known and leaves(self.before, sinks, cards):
            self.leaving = (self.before, time.monotonic() + FAREWELL)
        self.before, self.known = output(sinks, default), True

    def stop(self):
        if self.settle:
            from gi.repository import GLib
            GLib.source_remove(self.settle)
            self.settle = 0
        self.volume.unwatch_events(self.handle)


def pause_all():
    """Every player that plays now."""
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def names(_bus, result):
        try:
            found = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            return
        for name in found:
            if name.startswith(PREFIX):
                bus.call(name, PATH, "org.freedesktop.DBus.Properties", "Get",
                         GLib.Variant("(ss)", (PLAYER, "PlaybackStatus")), None, Gio.DBusCallFlags.NO_AUTO_START, 2000, None,
                         status, name)

    def status(_bus, result, name):
        try:
            playing = bus.call_finish(result).unpack()[0] == "Playing"
        except GLib.Error:
            return
        if playing:
            bus.call(name, PATH, PLAYER, "Pause", None, None, Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None)
    bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", None, None,
             Gio.DBusCallFlags.NONE, 2000, None, names)


def start(_app):
    import shutil
    if _state["watch"] is None and shutil.which("pactl"):
        try:
            _state["watch"] = Watch()
        except Exception as e:                  # the shell goes on without it
            print("kiteshell.unplug: %s: %s" % (type(e).__name__, e), file=sys.stderr)


def stop(_app=None):
    watch, _state["watch"] = _state["watch"], None
    if watch is not None:
        watch.stop()
