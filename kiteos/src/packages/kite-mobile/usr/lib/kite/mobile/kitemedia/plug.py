"""Headphones that are pulled out (or a speaker that is switched off) pause what
plays: the bus must not hear the rest of the song.

    plug = Plug(pause)      pause() is called once the sound moved to the phone's own speaker
    plug.watch(playing)     listens only while something plays

The sound server is asked (pactl), not the jack: Bluetooth counts the same. One
`pactl subscribe` waits for its words while a song plays; nothing is polled.
"""
import json
import os
import subprocess

import kiteui
from gi.repository import Gio, GLib

LOUD = ("speaker", "earpiece", "handset")


def own_speaker(sinks, default):
    """True when what plays now comes out of the phone itself; None when nobody knows."""
    for sink in sinks:
        if sink.get("name") == default:
            words = " ".join(str(v) for v in (sink.get("active_port"), sink.get("name"),
                                              (sink.get("properties") or {}).get("device.form_factor"))).lower()
            if any(w in words for w in ("headphone", "headset", "bluez", "usb", "hdmi")):
                return False
            return True if any(w in words for w in LOUD) else None
    return None


def ask():
    def run(*words):
        return subprocess.run(["pactl", *words], capture_output=True, text=True, timeout=4, check=True,
                              env=dict(os.environ, LC_ALL="C.UTF-8")).stdout
    try:
        return own_speaker(json.loads(run("--format=json", "list", "sinks")), run("get-default-sink").strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class Plug:
    def __init__(self, pause):
        self.pause = pause
        self.process = None
        self.was = None
        self.timer = 0

    def watch(self, playing):
        if playing and self.process is None:
            try:
                launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
                launcher.setenv("LC_ALL", "C", True)            # in German it says „change“ with other marks
                self.process = launcher.spawnv(["pactl", "subscribe"])
            except GLib.Error:                  # no sound server's tools: nothing to listen to
                return
            self.lines = Gio.DataInputStream.new(self.process.get_stdout_pipe())
            self._next(self.process)
            kiteui.run_async(ask, lambda where: setattr(self, "was", where))
        elif not playing and self.process is not None:
            self.process.force_exit()
            self.process = None
            if self.timer:
                GLib.source_remove(self.timer)
                self.timer = 0

    def _next(self, process):
        self.lines.read_line_async(GLib.PRIORITY_DEFAULT, None, self._heard, process)

    def _heard(self, stream, result, process):
        try:
            line, _length = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if line is None or process is not self.process:
            return
        if ("'change'" in line or "'remove'" in line) and ("sink #" in line or "server" in line or "card" in line) and \
                "sink-input" not in line and not self.timer:
            self.timer = GLib.timeout_add(60, self._look)       # one plug says it in several lines
        self._next(process)

    def _look(self):
        self.timer = 0

        def found(where):
            before, self.was = self.was, where
            if self.process is not None and before is False and where:
                self.pause()
        kiteui.run_async(ask, found)
        return False
