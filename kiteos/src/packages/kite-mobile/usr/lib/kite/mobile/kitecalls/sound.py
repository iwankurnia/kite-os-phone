"""Sound: what rings, and where a call is heard.

Ringer      a ringtone over and over, rising, with vibration (feedbackd); it goes
            on trying while the sound server is away
CallAudio   from the first dialling tone to the end of a call: the sound card's
            profile "Voice Call", the two streams the DSP wants (voicestreams.py),
            earpiece, speaker, headset or Bluetooth, and the modem told about it
            (/run/kite-modem/events). Afterwards everything is as it was; what
            that is stands in a file, so that it also holds after a crash.

The commands for the sound server run one after the other in a thread."""
import fcntl
import json
import os
import queue
import select
import socket
import subprocess
import sys
import threading

from gi.repository import Gio, GLib

from . import conf, tones

PACTL = os.environ.get("KITE_PACTL", "pactl")
EVENTS = os.environ.get("KITE_MODEM_EVENTS", "/run/kite-modem/events")
SOUNDS = os.environ.get("KITE_PHONE_SOUNDS") or os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..", "share", "kite", "sounds", "phone"))
VERB = "Voice Call"
RINGTONES = tones.RINGTONES
RISE_FROM, RISE_S = 0.15, 12.0
FEEDBACK = ("org.sigxcpu.Feedback", "/org/sigxcpu/Feedback")


def log(text):
    print("kite-calls: %s" % text, file=sys.stderr, flush=True)


class Worker:
    """One thread for everything that waits, in the order it was asked for."""

    def __init__(self):
        self.jobs = queue.Queue()
        self.thread = None

    def run(self, work, done=None):
        self.jobs.put((work, done))
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()

    def _loop(self):
        while True:
            work, done = self.jobs.get()
            try:
                result = work()
            except Exception as e:                  # noqa: BLE001 - one job never stops the others
                log("sound: %s: %s" % (type(e).__name__, e))
                result = None
            if done is not None:
                GLib.idle_add(lambda d=done, r=result: d(r) and False)
            self.jobs.task_done()

    def wait(self):
        self.jobs.join()


def pactl(*args):
    """What pactl says, or None when it fails."""
    try:
        done = subprocess.run([PACTL, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=5, text=True, env=dict(os.environ, LC_ALL="C.UTF-8"))
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def listed(what):
    try:
        found = json.loads(pactl("--format=json", "list", what) or "[]")
    except ValueError:
        return []
    return [f for f in found if isinstance(f, dict)]


# ---------------------------------------------------------------- playing --
class Player:
    """FILE once or until stop(), with the role ROLE. It starts again by itself
    when the sound server drops it. SPARE is played instead of a file that is not there
    or cannot be played: what rings must be heard. SINK: not where all sound goes, but there."""

    def __init__(self, path, role, volume=1.0, loop=True, rise=False, spare=None, sink=None):
        self.path, self.role, self.volume, self.loop, self.rise = path, role, volume, loop, rise
        self.spare, self.sink = spare, sink
        self.on_end = None                              # called when one that is played once is over, or cannot be played
        if not os.path.isfile(path or "") and spare:
            self.path = path = spare
        self.pipeline = self.timer = self.again = 0
        self.began = GLib.get_monotonic_time()
        self.tries = 0
        self.stopped = not os.path.isfile(path or "")
        if not self.stopped:
            self._start()

    def _start(self):
        self.again = 0
        if self.stopped:
            return False
        try:
            import gi
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            if not Gst.is_initialized():
                Gst.init(None)
            self.Gst = Gst
            sink = os.environ.get("KITE_PHONE_SINK") or (
                "pulsesink %sstream-properties=\"props,media.role=(string)%s,application.name=(string)Phone\"" % (
                    "device=%s " % self.sink if self.sink else "", self.role)
                if self.tries % 3 < 2 or self.sink else "alsasink")                  # every third try without the sound server
            # what rings is a WAV file (tones.py); a song is only listened to
            read = "wavparse" if self.path.lower().endswith(".wav") else 'decodebin caps="audio/x-raw" expose-all-streams=false'
            self.pipeline = Gst.parse_launch("filesrc name=file ! " + read + " ! audioconvert ! audioresample ! volume name=volume ! " + sink)
            self.pipeline.get_by_name("file").set_property("location", self.path)
            self._level()
            bus = self.pipeline.get_bus()
            bus.add_signal_watch()
            bus.connect("message::eos", self._ended)
            bus.connect("message::error", self._failed)
            self.pipeline.set_state(Gst.State.PLAYING)
        except Exception as e:                      # noqa: BLE001 - it goes on vibrating
            log("sound: %s" % type(e).__name__)
            self._retry()
        if self.rise and not self.timer:
            self.timer = GLib.timeout_add(400, self._louder)
        return False

    def _level(self):
        part = min(1.0, (GLib.get_monotonic_time() - self.began) / 1e6 / RISE_S) if self.rise else 1.0
        if self.pipeline:
            self.pipeline.get_by_name("volume").set_property("volume", self.volume * (RISE_FROM + (1 - RISE_FROM) * part ** 1.5))
        return part

    def _louder(self):
        if self.stopped or self._level() >= 1.0:
            self.timer = 0
            return False
        return True

    def _ended(self, *_):
        if self.loop and self.pipeline:
            self.pipeline.seek_simple(self.Gst.Format.TIME, self.Gst.SeekFlags.FLUSH, 0)
        else:
            self._finished()

    def _finished(self):
        self.stop()
        if self.on_end is not None:
            self.on_end()

    def _failed(self, _bus, message):
        log("sound: %s" % message.parse_error()[0].message)
        self._retry()

    def _retry(self):
        self._drop()
        self.tries += 1
        if not self.loop and not self.stopped:          # once: at most the spare one in its place
            if self.spare and self.path != self.spare:
                self.path = self.spare
                self.again = GLib.idle_add(self._start)
            else:
                GLib.idle_add(lambda: self._finished() and False)
            return
        if self.tries == 2 and self.spare and self.path != self.spare:
            self.path = self.spare                      # the file may be at fault, not the sound server
        if self.sink and self.tries > 2:
            return
        if self.loop and not self.stopped and not self.again:
            self.again = GLib.timeout_add(min(3000, 300 * self.tries), self._start)

    def _drop(self):
        if self.pipeline:
            self.pipeline.get_bus().remove_signal_watch()
            self.pipeline.set_state(self.Gst.State.NULL)
            self.pipeline = 0

    def stop(self):
        self.stopped = True
        for name in ("timer", "again"):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name))
                setattr(self, name, 0)
        self._drop()


class Buzz:
    """The motor, through feedbackd: EVENT over and over until stop()."""

    def __init__(self, bus, event, app="org.kiteos.Calls", once=False):
        self.bus, self.id, self.over = bus, 0, False

        def triggered(_bus, result):
            try:
                self.id = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                return
            if self.over:
                self._end()
        # "quiet": vibration only, the sound is ours; "important": also when feedbackd is told to be silent
        bus.call(*FEEDBACK, FEEDBACK[0], "TriggerFeedback", GLib.Variant("(ssa{sv}i)", (app, event, {
            "profile": GLib.Variant("s", "quiet"), "important": GLib.Variant("b", True)}, -1 if once else 0)),
            GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 2000, None, triggered)

    def _end(self):
        if self.id:
            self.bus.call(*FEEDBACK, FEEDBACK[0], "EndFeedback", GLib.Variant("(u)", (self.id,)), None,
                          Gio.DBusCallFlags.NONE, 2000, None, None)
            self.id = 0

    def stop(self):
        self.over = True
        self._end()


class Loud:
    """While something rings the phone's sound is on and as loud as VOLUME (per
    cent), whatever music was at; afterwards as it was. And it comes from the phone's own
    loudspeaker: a headset may lie in a bag.

    The service (a call) and Clock (an alarm) each have one of these and may ring one after the
    other or both: a file says how it was and who still rings, so that the end of
    one does not take the sound from the other."""
    FILE = "ring-sound.json"

    def __init__(self, worker):
        self.worker, self.holds = worker, 0
        self.file = os.path.join(conf.run_dir(), self.FILE)

    def hold(self, volume, beside=None):
        """BESIDE(sink) on the main loop: sound goes to a Bluetooth headset now; SINK is
        the loudspeaker, which shall ring as well."""
        self.holds += 1
        self.worker.run(lambda: self._hold(volume), lambda sink: beside(sink) if sink and beside else None)

    def release(self):
        self.holds = max(0, self.holds - 1)
        if not self.holds:
            self.worker.run(self.restore)

    # -- in the thread
    def _kept(self):
        """What the file says, without those who have died."""
        try:
            with open(self.file, encoding="utf-8") as f:
                found = json.load(f)
            sinks, who = dict(found["sinks"]), dict(found["who"])
        except (OSError, ValueError, KeyError, TypeError):
            return {}, {}
        return sinks, {pid: level for pid, level in who.items() if os.path.isdir("/proc/%d" % int(pid))}

    def _alone(self):
        """One of us at a time reads and writes it."""
        fd = os.open(self.file + ".lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        return fd

    def _hold(self, volume):
        lock = self._alone()
        try:
            sinks, who = self._kept()
            usual, all_ = (pactl("get-default-sink") or "").strip(), listed("sinks")
            own = next((s for s in all_ if not str(s.get("name")).startswith("bluez") and any(_is(p, "speaker") for p in _ports(s))), None)
            wanted = [s for s in all_ if s.get("name") == usual or s is own]
            for sink in wanted:
                if sink["name"] not in sinks:
                    levels = [int(str(v.get("value_percent", "0")).strip("% ") or 0) for v in (sink.get("volume") or {}).values()]
                    sinks[sink["name"]] = {"volume": max(levels or [50]), "mute": bool(sink.get("mute")), "port": sink.get("active_port") or ""}
            who[str(os.getpid())] = volume
            conf.write_json(self.file, {"sinks": sinks, "who": who})
            for sink in wanted:
                port = next((p["name"] for p in _ports(sink) if _is(p, "speaker")), None) if sink is own else None
                if port and sink.get("active_port") != port:
                    pactl("set-sink-port", sink["name"], port)
                pactl("set-sink-volume", sink["name"], "%d%%" % volume)
                pactl("set-sink-mute", sink["name"], "0")
            return own["name"] if own is not None and own["name"] != usual else None
        finally:
            os.close(lock)

    def restore(self):
        """We do not ring (any more); also after a crash. The last one puts all back."""
        if not os.path.exists(self.file):
            return
        lock = self._alone()
        try:
            sinks, who = self._kept()
            who.pop(str(os.getpid()), None)
            if who:
                conf.write_json(self.file, {"sinks": sinks, "who": who})
                for name in sinks:
                    pactl("set-sink-volume", name, "%d%%" % max(who.values()))
                    pactl("set-sink-mute", name, "0")
                return
            for name, was in sinks.items():
                pactl("set-sink-volume", name, "%d%%" % was["volume"])
                pactl("set-sink-mute", name, str(int(was["mute"])))
                if was["port"]:
                    pactl("set-sink-port", name, was["port"])
            os.unlink(self.file)
        finally:
            os.close(lock)


class Ringer:
    def __init__(self, bus, worker):
        self.bus, self.worker = bus, worker
        self.loud = Loud(worker)
        self.player = self.buzz = self.beside = None
        self.sounding = self.soft = False
        self.paused = []

    def ring(self, settings, soft=False, own=""):
        """An incoming call. SOFT: another call is going on; a knock, no more. OWN: the ringtone of who calls."""
        if self.sounding:
            return
        self.sounding, self.soft = True, soft
        if soft:
            self.player = Player(os.path.join(SOUNDS, "waiting.wav"), "phone", 0.25)
            return
        mode = settings["ring_mode"]
        self.pause_music()
        if mode == "ring" and settings["ring_volume"]:
            usual = tone(settings["ringtone"])
            self.player = Player(tone(own) if own and (not tones.is_own(own) or os.path.isfile(own)) else usual, "ring", rise=settings["rising"],
                                 spare=tone("breeze"))
            mine = self.player

            def beside(sink):
                if self.player is mine:
                    self.beside = Player(mine.path, "ring", rise=settings["rising"], spare=tone("breeze"), sink=sink)
            self.loud.hold(settings["ring_volume"], beside)
        if mode == "vibrate" or mode == "ring" and settings["vibrate"]:
            self.buzz = Buzz(self.bus, "phone-incoming-call")

    def silence(self):
        """No more sound; what rings goes on ringing."""
        for part in (self.player, self.beside, self.buzz):
            if part is not None:
                part.stop()
        if isinstance(self.player, Player) and self.player.role == "ring":
            self.loud.release()
        self.player = self.buzz = self.beside = None

    def stop(self):
        self.silence()
        self.sounding = False

    def text(self, settings, quiet=False):
        """A text came."""
        mode = settings["ring_mode"]
        if quiet or mode == "silent":
            return
        Buzz(self.bus, "message-new-sms", once=True)
        if mode == "ring" and settings["text_sound"] and not self.sounding:
            self.once = Player(text_tone(settings["text_tone"]), "event", 0.8, loop=False, spare=text_tone("text"))

    # -- music waits
    def _players(self, done):
        def named(bus, result):
            try:
                names = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                return
            for name in names:
                if name.startswith("org.mpris.MediaPlayer2."):
                    done(name)
        self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", None,
                      GLib.VariantType.new("(as)"), Gio.DBusCallFlags.NONE, 1000, None, named)

    def pause_music(self):
        def look(name):
            def state(bus, result):
                try:
                    playing = bus.call_finish(result).unpack()[0] == "Playing"
                except GLib.Error:
                    return
                if playing and name not in self.paused:
                    self.paused.append(name)
                    self._player(name, "Pause")
            self.bus.call(name, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "Get",
                          GLib.Variant("(ss)", ("org.mpris.MediaPlayer2.Player", "PlaybackStatus")),
                          GLib.VariantType.new("(v)"), Gio.DBusCallFlags.NO_AUTO_START, 1000, None, state)
        self._players(look)

    def _player(self, name, method):
        self.bus.call(name, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", method, None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 2000, None, None)

    def resume_music(self):
        paused, self.paused = self.paused, []
        for name in paused:
            self._player(name, "Play")


def tone(name):
    """A ringtone's file: one of ours by its name, or a file of the person's own."""
    if tones.is_own(name) and os.path.isfile(name):
        return name
    return os.path.join(SOUNDS, "ring-%s.wav" % (name if name in dict(RINGTONES) else "breeze"))


def text_tone(name):
    if tones.is_own(name) and os.path.isfile(name):
        return name
    return os.path.join(SOUNDS, "text.wav" if name not in dict(tones.TEXTS) or name == "text" else "text-%s.wav" % name)


# ------------------------------------------------------------------ calls --
ROUTES = ("bluetooth", "headset", "earpiece", "speaker")        # the first there is, is taken
PORTS = {"bluetooth": ("bluetooth",), "headset": ("headphone", "headset"), "earpiece": ("earpiece", "handset", "receiver"),
         "speaker": ("speaker",)}
FOR_MODEM = {"bluetooth": "bluetooth", "headset": "headset", "earpiece": "handset", "speaker": "speaker"}


def _is(port, route):
    name = (port.get("name", "") + " " + port.get("description", "")).lower()
    return any(word in name for word in PORTS[route])


def _ports(sink):
    return [p for p in sink.get("ports") or [] if isinstance(p, dict) and p.get("name")]


class CallAudio:
    """want(route, muted, volume) from the main loop; want(None) when the last
    call is over. CHANGED() when `routes` or `route` changed."""
    FILE = "call-sound.json"

    def __init__(self, worker, changed):
        self.worker, self.changed = worker, changed
        self.file = os.path.join(conf.run_dir(), self.FILE)
        self.on = False
        self.route, self.chosen, self.muted, self.volume = "earpiece", None, False, 70
        self.routes, self.bluetooth = ["earpiece", "speaker"], ""
        self.streams = self.link = self.follow = None
        self.watched = None
        self.blue_first = False         # until it was chosen once: nobody has heard a call there yet (docs/AUDIO.md)
        self.restarts = 0
        self.card = None

    # -- from the main loop
    def begin(self, volume):
        if not self.on:
            self.on, self.chosen, self.muted, self.volume, self.restarts = True, None, False, volume, 0
            self.worker.run(self._begin, self._found)
            self._follow()

    def look(self):
        """It rings: is a headset there? Changes nothing."""
        if not self.on:
            self.worker.run(self._look, self._found)

    def end(self):
        if self.on:
            self.on = False
            if self.follow is not None:
                self.follow.force_exit()
                self.follow = None
            self.worker.run(self._end, lambda _r: self.changed())

    def set_route(self, route):
        self.chosen = route
        self.worker.run(self._choose, self._found)

    def set_muted(self, muted):
        self.muted = muted
        self.worker.run(self._tell)

    def set_volume(self, volume):
        self.volume = min(100, max(0, volume))
        self.worker.run(self._tell)

    def _found(self, _result):
        streams = self.streams
        if self.on and streams is not None and streams is not self.watched:
            self.watched = streams

            def ended(_fd, _condition):
                self._look_after(streams)
                return False
            GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, streams.stdout.fileno(), GLib.IOCondition.HUP, ended)
        self.changed()

    def _follow(self):
        """A headset is plugged in or a Bluetooth one connects during the call."""
        try:
            self.follow = Gio.Subprocess.new([PACTL, "subscribe"], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            return
        stream = Gio.DataInputStream.new(self.follow.get_stdout_pipe())

        def line(source, result):
            try:
                text = source.read_line_finish_utf8(result)[0]
            except GLib.Error:
                return
            if text is None or not self.on:
                return
            if " on card " in text and "'change'" in text or "'new' on card" in text or "'remove' on card" in text:
                self.worker.run(self._choose, self._found)
            source.read_line_async(GLib.PRIORITY_DEFAULT, None, line)
        stream.read_line_async(GLib.PRIORITY_DEFAULT, None, line)

    # -- in the thread
    def _voice_card(self):
        for card in listed("cards"):
            for name in card.get("profiles") or {}:
                if name.startswith(VERB):
                    return card
        return None

    def _begin(self):
        card = self._voice_card()
        self.card = card.get("name") if card else None
        if card is not None:
            active = card.get("active_profile", "")
            if not os.path.exists(self.file) and not active.startswith(VERB):
                conf.write_json(self.file, {"card": self.card, "profile": active})
            number = (card.get("properties") or {}).get("alsa.card", "0")
            self._start_streams(number)
        self._connect()
        self._choose()

    def _start_streams(self, number):
        """Playback, then capture: docs/AUDIO.md. A stream the card does not have
        is no reason not to call."""
        names = os.environ.get("KITE_CALL_STREAMS", "hw:%s,2 hw:%s,3" % (number, number)).split()
        try:
            self.streams = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "voicestreams.py"),
                                             *names], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            ready, _w, _x = select.select([self.streams.stdout], [], [], 4)
            if not ready or self.streams.stdout.readline() != b"ready\n":
                log("sound: the call's streams did not start: the call may be silent")
        except OSError as e:
            log("sound: %s" % e)

    def _stop_streams(self):
        streams, self.streams = self.streams, None
        if streams is not None:
            streams.stdin.close()
            try:
                streams.wait(2)
            except subprocess.TimeoutExpired:
                streams.kill()
                streams.wait()
            streams.stdout.close()

    def _connect(self):
        try:
            self.link = socket.socket(socket.AF_UNIX)
            self.link.settimeout(1)
            self.link.connect(EVENTS)
        except OSError:
            self.link = None

    def _tell(self):
        """The modem has its own switches for route, volume and mute."""
        if not self.on or self.link is None and not os.path.exists(EVENTS):
            return
        words = "route %s\nvolume %d\nmute %d\n" % (FOR_MODEM[self.route], self.volume * 255 // 100, int(self.muted))
        for _attempt in range(2):
            if self.link is None:
                self._connect()
            try:
                self.link.setblocking(False)
                try:
                    while self.link.recv(4096):
                        pass
                    raise OSError("closed")
                except BlockingIOError:
                    pass
                self.link.settimeout(1)
                self.link.sendall(words.encode())
                return
            except (OSError, AttributeError):
                self.link = None

    def _look(self):
        """(the call's card, a Bluetooth headset's, the routes there are)"""
        cards = listed("cards")
        mine = next((c for c in cards if c.get("name") == self.card or not self.card and any(
            n.startswith(VERB) for n in c.get("profiles") or {})), None)
        ports = [dict(p, name=n) for n, p in ((mine or {}).get("ports") or {}).items() if isinstance(p, dict)]
        blue = next((c for c in cards if str(c.get("name", "")).startswith("bluez_card.") and any(
            "headset" in n or "handsfree" in n for n in c.get("profiles") or {})), None)
        self.bluetooth = (blue.get("properties") or {}).get("device.description", "Bluetooth") if blue else ""
        there = []
        for route in ROUTES:
            if route == "bluetooth":
                found = blue is not None
            elif route == "headset":
                found = any(_is(p, route) and p.get("availability") == "available" and "[In]" not in p["name"] for p in ports)
            else:
                found = not ports or any(_is(p, route) for p in ports)
            if found:
                there.append(route)
        if not self.on:
            self.routes = there or ["earpiece"]
            self.route = self._usual()
        return mine, blue, there

    def _usual(self):
        """Where a call goes that nobody has sent anywhere."""
        return next((r for r in self.routes if r != "bluetooth" or self.blue_first), self.routes[0])

    def _choose(self):
        """See what there is, and send the sound to it."""
        if not self.on:
            return
        mine, blue, there = self._look()
        new = [r for r in there if r not in self.routes and (r == "headset" or r == "bluetooth" and self.blue_first)]
        if new or self.chosen not in there:
            self.chosen = None                              # what was just connected is what is wanted
        self.routes = there or ["earpiece"]
        self.route = self.chosen or self._usual()
        if mine is not None:
            self._profile(mine)
        elif blue is not None and self.route == "bluetooth":
            pactl("set-default-sink", "bluez_output" + blue["name"][len("bluez_card"):] + ".1")
        if blue is not None and self.route == "bluetooth":
            profile = next((n for n in blue["profiles"] if "headset-head-unit" in n), None)
            if profile and blue.get("active_profile") != profile:
                pactl("set-card-profile", blue["name"], profile)
        self._ports()
        self._tell()

    def _profile(self, card):
        """"Voice Call", or when the sound server makes one for each device
        ("Voice Call (Earpiece, Mic1)"), the one for the route."""
        names = [n for n in card.get("profiles") or {} if n.startswith(VERB)]
        fitting = [n for n in names if "(" not in n or _is({"name": n.split("(", 1)[1]}, self.route)]
        wanted = (fitting or names or [None])[0]
        if wanted and card.get("active_profile") != wanted:
            pactl("set-card-profile", card["name"], wanted)

    def _ports(self):
        for what, verb in (("sinks", "set-sink-port"), ("sources", "set-source-port")):
            for node in listed(what):
                if self.card and (node.get("properties") or {}).get("device.name") != self.card:
                    continue
                ports = _ports(node)
                if what == "sinks":
                    port = next((p for p in ports if _is(p, self.route)), None)
                else:
                    port = next((p for p in ports if "headset" in p.get("name", "").lower() and p.get("availability") == "available"), None) \
                        if self.route == "headset" else None
                    port = port or next((p for p in ports if "mic1" in p.get("name", "").lower()), None)
                if port is not None and node.get("active_port") != port["name"]:
                    pactl(verb, node["name"], port["name"])

    def _end(self):
        """In the opposite order."""
        if self.link is not None:
            self.link.close()
            self.link = None
        self.restore()

    def restore(self):
        """The card as it was before the call; also after a crash (from the file)."""
        self._stop_streams()
        try:
            with open(self.file, encoding="utf-8") as f:
                was = json.load(f)
            for _attempt in range(3):
                if pactl("set-card-profile", was["card"], was["profile"]) is not None:
                    break
        except (OSError, ValueError, KeyError):
            pass
        if os.path.exists(self.file):
            os.unlink(self.file)
        self.routes, self.route = ["earpiece", "speaker"], "earpiece"

    def _look_after(self, streams):
        """The streams ended by themselves: start them again, a few times."""
        def work():
            if self.on and self.streams is streams and self.restarts < 5:
                self.restarts += 1
                log("sound: the call's streams ended, starting them again")
                self._stop_streams()
                card = self._voice_card()
                if card is not None:
                    self._start_streams((card.get("properties") or {}).get("alsa.card", "0"))
        if self.on:
            self.worker.run(work, self._found)
