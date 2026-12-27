"""The real service between two buses of its own (rig.py): every way a call or a text
can come, go, fail, or be interrupted."""
import array
import json
import os
import signal
import socket
import stat
import struct
import threading
import time
import wave

import pytest
from gi.repository import GLib
from kitecalls import contacts, store, vcard
from rig import Rig

RINA = "+6281200004417"
PACTL = r"""#!/bin/sh
# a sound card like the phone's
echo "$*" >> "$KITE_LOG"
state=$KITE_LOG.profile; [ -e "$state" ] || echo HiFi > "$state"
case "$*" in
    *"list cards"*) cat <<X
[{"name":"alsa_card.a8","active_profile":"$(cat "$state")","properties":{"alsa.card":"0"},"profiles":{"off":{},"HiFi":{},"Voice Call":{}},
 "ports":{"[Out] Earpiece":{"availability":"availability unknown"},"[Out] Speaker":{"availability":"availability unknown"},
 "[Out] Headphones":{"availability":"$(cat "$KITE_LOG.jack" 2>/dev/null || echo not available)"},"[In] Mic1":{}}}
 $([ -e "$KITE_LOG.blue" ] && echo ',{"name":"bluez_card.1","active_profile":"a2dp-sink","properties":{"device.description":"Buds"},"profiles":{"headset-head-unit":{}}}')]
X
    ;;
    *"list sinks"*) echo '[{"name":"sink.a8","mute":true,"volume":{"front-left":{"value_percent":"13%"}},"properties":{"device.name":"alsa_card.a8"},
 "active_port":"[Out] Speaker","ports":[{"name":"[Out] Earpiece"},{"name":"[Out] Speaker"},{"name":"[Out] Headphones"}]}]' ;;
    *"list sources"*) echo '[]' ;;
    get-default-sink) echo sink.a8 ;;
    set-card-profile*) shift 2; echo "$*" > "$state" ;;
    subscribe) sleep 60 ;;
esac
"""


@pytest.fixture
def rig(tmp_path):
    pactl = tmp_path / "pactl"
    pactl.write_text(PACTL)
    pactl.chmod(0o755)
    one = Rig(env={"KITE_PACTL": str(pactl), "KITE_LOG": str(tmp_path / "sound"), "KITE_CALL_STREAMS": "null null", "KITE_TEST_SPEED": "0.01"})
    one.sound = lambda: (tmp_path / "sound").read_text().splitlines() if (tmp_path / "sound").exists() else []
    one.tmp = tmp_path
    one.wait(lambda: one.get("Line")["calls"], "the network")
    yield one
    text = one.log_text()
    one.close()
    assert "Traceback" not in text, text
    assert "4417" not in text and "secret" not in text.lower(), "a number or a text in the log:\n" + text


class Daemon:
    """kite-modemd's event socket: what it is told, and what it says."""

    def __init__(self, rig):
        self.heard, self.peers = [], []
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(rig.env["KITE_MODEM_EVENTS"])
        self.server.listen()
        threading.Thread(target=self.accept, daemon=True).start()

    def accept(self):
        while True:
            try:
                peer, _ = self.server.accept()
            except OSError:
                return
            self.peers.append(peer)
            peer.sendall(b"modem online\n")
            threading.Thread(target=lambda p=peer: self.heard.extend(line.strip() for line in iter(p.makefile().readline, "")), daemon=True).start()

    def says(self, *lines):
        for peer in list(self.peers):
            try:
                peer.sendall("".join(line + "\n" for line in lines).encode())
            except OSError:
                self.peers.remove(peer)

    def close(self):
        self.server.close()


def ringing(rig, **how):
    path = rig.world("ring", **how)
    return path, rig.wait(lambda: rig.talk(ringing=True), "ringing")


def book(rig):
    return store.Store(os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls", "phone.db"))


def test_somebody_calls_and_is_answered(rig):
    _path, t = ringing(rig)
    assert (t["number"], t["shown"], t["incoming"], t["known"]) == (RINA, "0812 0000 4417", True, False)
    assert rig.get("Sounding")
    rig.wait(lambda: rig.seen("buzz", "session"), "vibration")
    assert rig.seen("buzz", "session")[0]["event"] == "phone-incoming-call" and rig.seen("buzz", "session")[0]["timeout"] == 0
    rig.wait(lambda: "set-sink-mute sink.a8 0" in rig.sound(), "the sound on")
    assert {e["what"] for e in rig._stand_in("session", "Seen", None)} >= {"awake", "screen on"}
    rig.wait(lambda: rig.seen("inhibit"), "sleep held off")
    rig.calls("Answer", "(us)", t["id"], "")
    t = rig.wait(lambda: rig.talk(state="active"), "the call")
    assert t["answered"] and not rig.get("Sounding")
    rig.wait(lambda: rig.seen("still", "session"), "vibration ends")
    rig.wait(lambda: "set-card-profile alsa_card.a8 Voice Call" in rig.sound(), "the profile for calls")
    # the music's own loudness is back before the call's sound begins
    assert rig.sound().index("set-sink-volume sink.a8 13%") < rig.sound().index("set-card-profile alsa_card.a8 Voice Call")
    rig.world("hang_up")
    rig.wait(lambda: rig.talk(state="ended"), "the end")
    rig.wait(lambda: "set-card-profile alsa_card.a8 HiFi" in rig.sound(), "the old profile")
    rig.wait(lambda: not rig.get("Calls"), "an empty screen", 10)
    row, = book(rig).calls()
    assert row["result"] == "answered" and row["ended"] >= row["answered"] >= row["start"] and not rig.notes()
    rig.wait(lambda: len(rig.seen("release", "session")) == 2, "sleep allowed again")


def test_missed(rig):
    ringing(rig)
    rig.world("hang_up")
    note, = rig.wait(lambda: [n for n in rig.notes() if n["category"] == "call.unanswered"], "the notification")
    assert note["title"] == "0812 0000 4417" and rig.get("Unseen")["missed"] == 1
    ringing(rig)
    rig.world("hang_up")
    rig.wait(lambda: rig.get("Unseen")["missed"] == 2, "two")
    note, = [n for n in rig.notes() if n["category"] == "call.unanswered"]
    assert note["body"].startswith("2 missed calls")
    rig.calls("SeeCalls")
    assert rig.get("Unseen")["missed"] == 0
    rig.wait(lambda: not rig.notes(), "no notification")


def test_call_back_from_the_notification(rig):
    ringing(rig)
    rig.world("hang_up")
    note = rig.wait(lambda: rig.notes(), "the notification")[0]
    rig.desk("press", id=note["id"], action="call")
    rig.wait(lambda: rig.seen("dial"), "a call")
    assert rig.seen("dial")[0]["number"] == RINA


def test_decline_with_a_text(rig):
    _p, t = ringing(rig)
    rig.calls("Decline", "(us)", t["id"], "I'll call you back.")
    sent = rig.wait(lambda: rig.seen("send"), "the text")[0]
    assert (sent["number"], sent["text"]) == (RINA, "I'll call you back.")
    rig.wait(lambda: not rig.get("Calls"), "nothing on the screen")
    rig.wait(lambda: [c["result"] for c in book(rig).calls()] == ["declined"], "the log")
    assert not rig.notes() and rig.get("Unseen")["missed"] == 0


def test_number_comes_after_the_first_ring(rig):
    rig.world("ring", late=250)
    time.sleep(0.1)
    assert not rig.get("Sounding")
    t = rig.wait(lambda: rig.talk(ringing=True, number=RINA), "the number")
    rig.wait(lambda: rig.get("Sounding"), "ringing")
    assert t["shown"] == "0812 0000 4417"


def test_hidden_number_rings_after_a_moment(rig):
    rig.world("ring", number="")
    rig.wait(lambda: rig.get("Sounding"), "ringing", 3)
    rig.world("hang_up")
    rig.wait(lambda: any(n["title"] == "Hidden number" for n in rig.notes()), "the notification")


def test_blocked(rig):
    rig.calls("Block", "(sb)", "0812-0000-4417", True)
    path = rig.world("ring")
    rig.wait(lambda: any(e["path"] == path for e in rig.seen("hang up")), "hung up")
    assert not rig.get("Calls") and not rig.seen("buzz", "session") and not rig.notes()
    rig.wait(lambda: [c["result"] for c in book(rig).calls()] == ["blocked"], "the log")
    rig.world("text", text="buy")
    rig.wait(lambda: rig.seen("forget text"), "the text kept")
    assert not rig.notes() and book(rig).texts(1)[0]["read"] == 1
    # and the same with the number after the ring
    rig.world("ring", late=200)
    rig.wait(lambda: len(rig.seen("hang up")) == 2, "hung up")
    assert not rig.seen("buzz", "session")


@pytest.mark.parametrize("late", [0, 150])
def test_hidden_numbers_are_refused_and_no_other(rig, late):
    """kite-modemd says RING first and the number a moment later: until then nobody is hidden."""
    rig.calls("Set", "(sv)", "block_hidden", GLib.Variant("b", True))
    ringing(rig, late=late)
    rig.wait(lambda: rig.get("Sounding"), "it rings")
    assert not rig.seen("hang up")
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Calls"), "the end")
    rig.world("ring", number="")
    rig.wait(lambda: rig.seen("hang up"), "refused")
    rig.wait(lambda: [c["result"] for c in book(rig).calls()][:1] == ["blocked"], "in the log")
    assert not rig.get("Sounding")


def test_an_answer_that_cannot_be_kept_is_not_lost_in_silence(rig):
    import sqlite3
    rig.world("text", text="Lunch?")
    note = rig.wait(lambda: rig.notes(), "the notification")[0]
    db = sqlite3.connect(os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls", "phone.db"), isolation_level=None)
    db.execute("BEGIN IMMEDIATE")                               # as good as no room: it cannot be written
    rig.desk("reply", id=note["id"], text="Yes, 12:30")
    rig.wait(lambda: [n for n in rig.notes() if n["title"] == "The text was not sent" and "Yes, 12:30" in n["body"]], "it says so")
    db.execute("ROLLBACK")
    assert not rig.seen("send")


def test_a_code_without_a_network_says_what_stands_in_the_way(rig):
    rig.world("wwan", on=False)
    rig.wait(lambda: rig.get("Line")["why"] == "flight", "aeroplane mode")
    assert "Aeroplane mode is on" in refused(rig, "Code", "(s)", "*123#") and not rig.seen("code")


def test_silence_keys_and_turning_over(rig):
    ringing(rig)
    assert rig.calls("Key", "(s)", "volume-down") == (True,)
    assert not rig.get("Sounding") and rig.talk(ringing=True)
    assert rig.calls("Key", "(s)", "volume-down") == (False,)
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Calls"), "the end")
    ringing(rig)
    rig.wait(lambda: rig.seen("claim accelerometer"), "the sensor")
    rig.spin(0.2)
    rig.world("tilt", tilt="face-down")
    rig.wait(lambda: not rig.get("Sounding"), "silence")
    rig.world("hang_up")
    rig.wait(lambda: rig.seen("release accelerometer") and rig.seen("release proximity"), "the sensors at rest")


def test_ring_modes(rig):
    rig.calls("Set", "(sv)", "ring_mode", GLib.Variant("s", "silent"))
    ringing(rig)
    rig.spin(0.3)
    assert not rig.seen("buzz", "session") and "set-sink-mute sink.a8 0" not in rig.sound()
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Calls"), "the end")
    rig.calls("Set", "(sv)", "ring_mode", GLib.Variant("s", "vibrate"))
    ringing(rig)
    rig.wait(lambda: rig.seen("buzz", "session"), "vibration")
    assert "set-sink-mute sink.a8 0" not in rig.sound()


def pitch(path):
    """How often what was played changes its sign in a second."""
    with open(path, "rb") as f:
        data = f.read()
    heard = array.array("h", data[:len(data) & ~1])[-16000:]
    return sum((x < 0) != (y < 0) for x, y in zip(heard, heard[1:])) * 48000 / max(1, len(heard) - 1)


def test_a_ringtone_of_their_own(rig):
    """A person's own sound for one person; everybody else, and everybody once it is gone, has the usual one."""
    own, usual = rig.dir + "/own.wav", rig.dir + "/usual.wav"
    for path, half in ((own, 240), (usual, 24)):                # 100 and 1,000 Hz
        with wave.open(path, "wb") as w:
            w.setparams((1, 2, 48000, 0, "NONE", ""))
            w.writeframes((struct.pack("<h", 20000) * half + struct.pack("<h", -20000) * half) * (48000 // half))
    people = contacts.Contacts(os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls", "contacts.db"), region="ID")
    rina = vcard.Person("Rina", [["Mobile", RINA]])
    people.save_all([rina])
    uid = people.who(RINA)["uid"]
    people.close()
    rig.service.kill()
    rig.service.wait()
    heard = rig.dir + "/heard"
    rig.start_service(KITE_PHONE_SINK="identity sync=true ! filesink location=" + heard)
    rig.calls("Set", "(sv)", "ringtone", GLib.Variant("s", usual))
    rig.calls("Set", "(sv)", "tones", GLib.Variant("a{ss}", {uid: own}))
    assert rig.get("Settings")["tones"] == {uid: own}

    def rung(number):
        if os.path.exists(heard):
            os.unlink(heard)
        ringing(rig, number=number)
        rig.wait(lambda: os.path.exists(heard) and os.path.getsize(heard) > 60000, "the ringing")
        rig.world("hang_up")
        rig.wait(lambda: not rig.get("Calls"), "the end", 12)
        return pitch(heard)
    assert 190 < rung(RINA) < 210
    assert 1900 < rung("+6281200009999") < 2100
    os.unlink(own)
    assert 1900 < rung(RINA) < 2100


def test_do_not_disturb_lets_the_second_call_through(rig):
    folder = os.path.join(rig.env["XDG_CONFIG_HOME"], "kite")
    os.makedirs(folder, exist_ok=True)
    with open(folder + "/notifications.json", "w") as f:
        json.dump({"do-not-disturb": True}, f)
    ringing(rig)
    assert not rig.get("Sounding")
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Calls"), "the end")
    ringing(rig)
    assert rig.get("Sounding")


def test_dial(rig):
    call, = rig.calls("Dial", "(sa{sv})", "0812-0000-4417", {})
    assert rig.talk(id=call)["state"] == "dialling"
    assert rig.calls("Dial", "(sa{sv})", "0812-0000-4417", {}) == (call,)       # a second tap is not a second call
    rig.wait(lambda: rig.talk(state="ringing out"), "ringing there")
    rig.world("pick_up")
    rig.wait(lambda: rig.talk(state="active"), "the call")
    rig.calls("Tone", "(s)", "1#x")
    rig.wait(lambda: [e["tone"] for e in rig.seen("tone")] == ["1", "#"], "tones")
    rig.calls("HangUp", "(u)", call)
    t = rig.wait(lambda: rig.talk(state="ended"), "the end")
    assert t["words"] == "Call ended" and book(rig).calls()[0]["result"] == "out" and len(rig.seen("dial")) == 1


@pytest.mark.parametrize("rule, words", [("busy", "is busy."), ("refuse", "Calls need 2G")])
def test_dial_fails_in_words(rig, rule, words):
    rig.world("rule", name="dial", value=rule)
    rig.calls("Dial", "(sa{sv})", RINA, {})
    t = rig.wait(lambda: rig.talk(state="ended"), "the end")
    assert words in t["words"] and book(rig).calls()[0]["result"] == "failed"


def test_hang_up_before_the_modem_knows(rig):
    call, = rig.calls("Dial", "(sa{sv})", RINA, {})
    rig.calls("HangUp", "(u)", call)
    rig.wait(lambda: not rig.get("Calls") or rig.talk(state="ended"), "the end")
    rig.wait(lambda: rig.seen("hang up"), "hung up at the modem")


def refused(rig, *args):
    with pytest.raises(GLib.Error) as e:
        rig.calls(*args)
    return e.value.message


def test_what_cannot_be_called(rig):
    assert "Error.Number" in refused(rig, "Dial", "(sa{sv})", "Rina", {})
    assert "Error.Code" in refused(rig, "Dial", "(sa{sv})", "*123#", {})
    assert "Error.Confirm" in refused(rig, "Dial", "(sa{sv})", "000999", {})
    rig.world("network", on=False)
    rig.wait(lambda: rig.get("Line")["why"] == "no-network", "no network")
    assert "Error.Line" in refused(rig, "Dial", "(sa{sv})", RINA, {})
    # an emergency call is tried all the same: another network may take it
    rig.calls("Dial", "(sa{sv})", "000999", {"confirmed": GLib.Variant("b", True)})
    assert rig.seen("dial")[-1]["number"] == "000999" and rig.talk(emergency=True)
    rig.world("wwan", on=False)
    rig.wait(lambda: rig.get("Line")["why"] == "flight", "aeroplane mode")
    assert not rig.seen("real emergency number")


@pytest.mark.parametrize("how, why, emergency", [
    ({"state": -1, "reason": 2, "voice": False}, "no-sim", False), ({"state": 2, "lock": 2, "voice": False}, "pin", False),
    ({"state": 2, "lock": 4, "voice": False}, "puk", False), ({"registered": 3}, "denied", True), ({"registered": 8}, "emergency-only", True),
    ({"registered": 6}, "texts-only", True), ({"state": 7, "registered": 2}, "no-network", True)])
def test_what_stands_in_the_way(rig, how, why, emergency):
    rig.world("modem", **how)
    line = rig.wait(lambda: rig.get("Line")["why"] == why and rig.get("Line"), why)
    assert line["words"] and line["emergency"] is emergency
    if not emergency:
        assert "cannot make an emergency call" in refused(rig, "Dial", "(sa{sv})", "000999", {"confirmed": GLib.Variant("b", True)})
    rig.world("modem")
    rig.wait(lambda: rig.get("Line")["calls"], "all well again")


def test_the_modem_is_switched_on(rig):
    rig.world("rule", name="enable", value="refuse")
    rig.world("modem", state=3)
    rig.wait(lambda: rig.seen("enable"), "a try")
    rig.world("rule", name="enable", value="ok")
    rig.wait(lambda: rig.get("Line")["calls"], "another", 12)
    rig.world("wwan", on=False)
    rig.wait(lambda: rig.get("Line")["why"] == "flight", "aeroplane mode")
    tries = len(rig.seen("enable"))
    rig.world("modem", state=3)
    rig.spin(0.5)
    assert len(rig.seen("enable")) == tries                     # and stays off in aeroplane mode


def test_waiting_call_held_and_back(rig):
    _p, first = ringing(rig)
    rig.calls("Answer", "(us)", first["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the first")
    rig.world("ring", number="+6281200009999")
    second = rig.wait(lambda: rig.talk(state="waiting"), "the second")
    assert second["ringing"] and rig.get("Sounding")
    rig.calls("Answer", "(us)", second["id"], "hold")
    rig.wait(lambda: rig.talk(id=first["id"], state="held") and rig.talk(id=second["id"], state="active"), "held")
    rig.calls("Hold")
    rig.wait(lambda: rig.talk(id=first["id"], state="active") and rig.talk(id=second["id"], state="held"), "changed")
    assert not rig.get("Sounding")


def test_the_first_ends_while_the_second_waits(rig):
    """It knocked softly beside the first call; now it rings as any other."""
    path, t = ringing(rig)
    rig.calls("Answer", "(us)", t["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the first")
    before = len(rig.seen("buzz", "session"))
    second = rig.world("ring", number="+6281100002222")
    rig.wait(lambda: rig.talk(state="waiting") and rig.get("Sounding"), "a knock")
    rig.spin(0.3)
    assert len(rig.seen("buzz", "session")) == before
    rig.world("hang_up", path=path)
    rig.world("state", path=second, state=3)
    rig.wait(lambda: len(rig.seen("buzz", "session")) > before, "it rings")
    rig.calls("Answer", "(us)", rig.talk(ringing=True)["id"], "")
    rig.wait(lambda: rig.talk(state="active", number="+6281100002222"), "and is taken")


def test_waiting_call_without_the_networks_help(rig):
    """This phone's modem has no hold (docs/MODEM.md): nothing is ended behind anybody's back."""
    rig.world("rule", name="hold", value=False)
    _p, first = ringing(rig)
    rig.calls("Answer", "(us)", first["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the first")
    rig.world("ring", number="+6281200009999")
    second = rig.wait(lambda: rig.talk(state="waiting"), "the second")
    rig.calls("Answer", "(us)", second["id"], "hold")
    rig.wait(lambda: not rig.get("Line")["can_hold"], "it says so")
    assert rig.talk(id=first["id"])["state"] == "active"
    rig.calls("Answer", "(us)", second["id"], "end")
    rig.wait(lambda: rig.talk(id=second["id"], state="active"), "the second instead", 12)
    assert (rig.talk(id=first["id"]) or {"state": "ended"})["state"] == "ended"


def test_a_waiting_call_put_aside_does_not_end_the_first(rig):
    _p, first = ringing(rig)
    rig.calls("Answer", "(us)", first["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the first")
    path = rig.world("ring", number="+6281200009999")
    second = rig.wait(lambda: rig.talk(state="waiting"), "the second")
    rig.calls("Decline", "(us)", second["id"], "")
    rig.spin(0.3)
    assert not rig.seen("hang up") and not rig.get("Sounding") and rig.talk(id=first["id"])["state"] == "active"
    rig.world("hang_up", path=path)
    rig.wait(lambda: rig.get("Unseen")["missed"] == 1, "it is in the log")


def test_a_text_during_a_call(rig):
    _p, t = ringing(rig)
    rig.calls("Answer", "(us)", t["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the call")
    rig.world("text", text="Where are you?")
    rig.wait(lambda: any(n["category"] == "im.received" for n in rig.notes()), "the text")
    assert not [e for e in rig.seen("buzz", "session") if e["event"] == "message-new-sms"]


def test_at_the_ear(rig):
    _p, t = ringing(rig)
    rig.wait(lambda: rig.seen("claim proximity"), "the sensor")
    rig.world("near", near=True)
    rig.wait(lambda: rig.get("Near"), "near")                   # in a pocket: touches do not count
    rig.world("near", near=False)
    rig.calls("Answer", "(us)", t["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the call")
    rig.world("near", near=True)
    rig.wait(lambda: rig.get("Near"), "near")
    rig.calls("Key", "(s)", "power")
    assert not rig.get("Near")                                  # a dirty sensor locks nobody out
    rig.world("near", near=False)
    rig.world("near", near=True)
    rig.wait(lambda: rig.get("Near"), "near again")
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Near"), "light after the call")


class Compositor:
    """The part of Wayfire the service talks to: plug-in kite-power-key."""

    def __init__(self, path):
        self.asked, self.dark, self.watchers = [], False, []
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(path)
        self.server.listen()
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                peer, _ = self.server.accept()
            except OSError:
                return
            size = struct.unpack("<I", peer.recv(4))[0]
            method = json.loads(peer.recv(size))["method"]
            self.asked.append(method)
            if method.endswith("screen-off"):
                self.dark = True
            elif method.endswith("screen-on"):
                self.dark = False
            elif method.endswith("/watch"):
                self.watchers.append(peer)
            self.send(peer, {"result": "ok", "screen_off": self.dark})

    @staticmethod
    def send(peer, message):
        data = json.dumps(message).encode()
        peer.sendall(struct.pack("<I", len(data)) + data)

    def power_key(self):
        for peer in list(self.watchers):
            try:
                self.send(peer, {"event": "kite-power-key/press", "screen_was_off": self.dark})
            except OSError:                                     # the watch of a call that is over
                self.watchers.remove(peer)
        assert self.watchers, "nobody watches the power key"


@pytest.fixture
def screen(rig):
    return Compositor(rig.env["XDG_RUNTIME_DIR"] + "/kite-wayfire.socket")


def talking(rig):
    _p, t = ringing(rig)
    rig.calls("Answer", "(us)", t["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the call")
    return t


def test_the_screen_at_the_ear(rig, screen):
    screen.dark = True
    ringing(rig)
    rig.wait(lambda: not screen.dark, "light for the ringing")
    rig.world("hang_up")
    rig.wait(lambda: screen.dark, "dark again: it was dark before and nobody touched it")
    t = talking(rig)
    rig.wait(lambda: not screen.dark, "light")
    rig.world("near", near=True)
    rig.wait(lambda: screen.dark, "dark at the ear")
    rig.world("near", near=False)
    rig.wait(lambda: not screen.dark, "light away from it")
    rig.calls("Route", "(s)", "speaker")
    rig.world("near", near=True)
    rig.spin(0.3)
    assert not screen.dark, "with the loudspeaker the phone lies on a table"
    assert t


def test_a_sensor_that_died_saying_near(rig, screen):
    """docs/SENSORS.md: its last word stays. The power key gives light, the end of the call
    gives light, whoever ends it, and it never comes to darkness without a call."""
    talking(rig)
    rig.world("near", near=True)                            # and nothing ever again
    rig.wait(lambda: screen.dark, "dark")
    screen.power_key()                                      # the shell need not do anything for this
    rig.wait(lambda: not screen.dark and not rig.get("Near"), "light by the power key")
    assert rig.calls("Key", "(s)", "power") == (True,)      # the shell hears of the same press: it must not switch off
    rig.spin(0.5)
    assert not screen.dark, "and it stays"
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Calls"), "the end", 10)
    assert not screen.dark
    # the next call: still "near" from the start. Dark once more, light when the other side hangs up
    t = talking(rig)
    rig.wait(lambda: screen.dark, "dark")
    rig.world("hang_up")
    rig.wait(lambda: not screen.dark and not rig.get("Near"), "light at the end")
    # it rings with the dead sensor: touches do not count until the power key is pressed
    ringing(rig)
    rig.wait(lambda: rig.get("Near"), "near")
    screen.power_key()
    rig.wait(lambda: not rig.get("Near"), "touches count again")
    assert t and not screen.dark


def test_the_power_key_silences(rig, screen):
    """The compositor tells us of the press, and the shell asks (it must neither lock nor darken the phone)."""
    ringing(rig)
    rig.wait(lambda: rig.get("Sounding"), "it rings")
    screen.power_key()
    rig.wait(lambda: not rig.get("Sounding"), "quiet")
    assert rig.calls("Key", "(s)", "power") == (True,) and rig.talk(ringing=True)
    time.sleep(1.1)
    assert rig.calls("Key", "(s)", "power") == (False,), "the next press is the shell's again"
    assert not screen.dark


def test_the_sensor_service_goes(rig, screen):
    talking(rig)
    rig.world("near", near=True)
    rig.wait(lambda: screen.dark, "dark")
    rig.world("near", near=False)
    rig.wait(lambda: not screen.dark, "light")


def test_loudness_comes_from_the_volume_panel(rig):
    folder = os.path.join(rig.env["XDG_CONFIG_HOME"], "kite")
    os.makedirs(folder, exist_ok=True)
    with open(folder + "/sound-levels.json", "w") as f:
        json.dump({"ring": 33, "call": 44}, f)
    rig.wait(lambda: rig.get("Settings")["ring_volume"] == 33, "followed")
    talking(rig)
    rig.wait(lambda: "set-sink-volume sink.a8 33%" in rig.sound(), "as loud as asked")
    assert rig.get("Audio")["volume"] == 44
    rig.calls("Volume", "(u)", 90)
    assert json.load(open(folder + "/sound-levels.json")) == {"ring": 33, "call": 90}


def test_sound_of_a_call(rig):
    server = Daemon(rig)
    heard = server.heard
    _p, t = ringing(rig)
    rig.calls("Answer", "(us)", t["id"], "")
    rig.wait(lambda: "route handset" in heard, "the modem told")
    assert rig.get("Audio")["routes"] == ["earpiece", "speaker"]
    rig.wait(lambda: "set-sink-port sink.a8 [Out] Earpiece" in rig.sound(), "the earpiece")
    rig.calls("Route", "(s)", "speaker")
    rig.calls("Mute", "(b)", True)
    rig.wait(lambda: heard[-3:] == ["route speaker", "volume 178", "mute 1"], "speaker, muted")
    assert rig.calls("Key", "(s)", "volume-up") == (True,)
    rig.wait(lambda: heard[-2:] == ["volume 204", "mute 1"], "louder")
    (rig.tmp / "sound.jack").write_text("available")
    rig.calls("Route", "(s)", "speaker")
    rig.wait(lambda: rig.get("Audio")["route"] == "headset", "what was plugged in is used")
    streams = [c for c in os.popen("ps -wweo pid,args").read().splitlines() if "voicestreams.py null null" in c and "sh -c" not in c]
    assert streams, "the streams run: " + rig.log_text()
    os.kill(int(streams[0].split()[0]), signal.SIGKILL)
    rig.wait(lambda: any("voicestreams.py null null" in c and c.split()[0] != streams[0].split()[0] and "<defunct>" not in c
                         for c in os.popen("ps -wweo pid,args").read().splitlines()), "the streams again")
    rig.world("hang_up")
    rig.wait(lambda: rig.sound()[-1] == "set-card-profile alsa_card.a8 HiFi", "all as before")
    server.close()


def test_a_bluetooth_headset(rig):
    """Nobody has heard a call on one yet: it is offered, and used by itself once it was chosen."""
    (rig.tmp / "sound.blue").write_text("")
    def call():
        _p, t = ringing(rig)
        rig.calls("Answer", "(us)", t["id"], "")
        rig.wait(lambda: rig.talk(state="active") and "bluetooth" in rig.get("Audio")["routes"], "the call")
        rig.spin(0.3)
        return rig.get("Audio")["route"]
    assert call() == "earpiece" and rig.get("Audio")["bluetooth"] == "Buds"
    rig.calls("Route", "(s)", "bluetooth")
    rig.wait(lambda: "set-card-profile bluez_card.1 headset-head-unit" in rig.sound(), "sent there")
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Calls"), "over", 10)
    assert call() == "bluetooth"
    rig.calls("Route", "(s)", "earpiece")
    assert rig.get("Settings")["bluetooth_first"] is False


def test_the_service_dies_in_a_call(rig):
    _p, t = ringing(rig)
    rig.calls("Answer", "(us)", t["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the call")
    rig.wait(lambda: "set-card-profile alsa_card.a8 Voice Call" in rig.sound(), "the profile")
    rig.service.send_signal(signal.SIGKILL)
    rig.service.wait()
    rig.wait(lambda: not rig.owned("session", "org.kiteos.Calls1"), "gone")
    rig.start_service()
    again = rig.wait(lambda: rig.talk(state="active"), "the same call")
    assert again["id"] == t["id"] and again["answered"] == rig.talk()["answered"]
    rig.spin(0.5)
    rig.world("hang_up")
    rig.wait(lambda: rig.sound()[-1] == "set-card-profile alsa_card.a8 HiFi", "the profile from before the crash")
    assert [c["result"] for c in book(rig).calls()] == ["answered"]


def test_the_service_dies_while_it_rings_and_the_caller_gives_up(rig):
    ringing(rig)
    rig.wait(lambda: "set-sink-mute sink.a8 0" in rig.sound(), "loud")
    rig.service.send_signal(signal.SIGKILL)
    rig.service.wait()
    rig.world("hang_up")
    rig.start_service()
    rig.wait(lambda: rig.get("Unseen")["missed"] == 1, "a missed call", 10)
    rig.wait(lambda: "set-sink-volume sink.a8 13%" in rig.sound() and "set-sink-mute sink.a8 1" in rig.sound(), "the volume from before")


def test_the_service_starts_into_a_ringing_phone(rig):
    rig.service.terminate()
    rig.service.wait()
    rig.world("ring")
    rig.start_service()
    rig.wait(lambda: rig.talk(ringing=True) and rig.get("Sounding"), "ringing")


def test_the_modem_goes_in_a_call(rig):
    _p, t = ringing(rig)
    rig.calls("Answer", "(us)", t["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the call")
    rig.world("no_modem")
    rig.wait(lambda: rig.talk(state="ended"), "the end")
    assert rig.get("Line")["why"] == "no-modem"
    rig.world("modem")
    rig.wait(lambda: rig.get("Line")["calls"], "back")
    rig.world("text", text="Still there?")
    rig.wait(lambda: rig.notes(), "texts still come")


def test_help_in_aeroplane_mode(rig):
    """An emergency call switches the radio on, then goes out."""
    rig.world("modem", state=3, voice=False)
    rig.world("wwan", on=False)
    rig.wait(lambda: rig.get("Line")["why"] == "flight", "aeroplane mode")
    assert rig.get("Line")["emergency"]
    call, = rig.calls("Dial", "(sa{sv})", "000999", {"confirmed": GLib.Variant("b", True)})
    assert rig.talk(id=call)["state"] == "dialling" and not rig.seen("dial")
    rig.wait(lambda: rig.seen("dial"), "it goes out")
    assert rig.seen("dial")[0]["number"] == "000999" and not rig.seen("real emergency number")
    rig.wait(lambda: rig.talk(id=call, state="ringing out"), "ringing there")


def test_a_call_somebody_else_dialled(rig):
    """The lock screen's emergency pad may speak to ModemManager itself: sound, screen and log are ours all the same."""
    mm = "org.freedesktop.ModemManager1"
    bus = rig.buses["system"]
    path = bus.call_sync(mm, "/org/freedesktop/ModemManager1/Modem/0", mm + ".Modem.Voice", "CreateCall",
                         GLib.Variant("(a{sv})", ({"number": GLib.Variant("s", "000999")},)), None, 0, 5000, None).unpack()[0]
    bus.call_sync(mm, path, mm + ".Call", "Start", None, None, 0, 5000, None)
    t = rig.wait(lambda: rig.talk(state="ringing out"), "the call")
    assert t["emergency"] and not t["incoming"]
    rig.wait(lambda: "set-card-profile alsa_card.a8 Voice Call" in rig.sound(), "its sound")
    rig.calls("HangUp", "(u)", t["id"])
    rig.wait(lambda: [c["result"] for c in book(rig).calls()] == ["noanswer"], "the log")


def test_help_without_a_sim_card(rig):
    """ModemManager has no calls for such a modem: the modem's daemon is asked itself."""
    daemon = Daemon(rig)
    yes = {"confirmed": GLib.Variant("b", True)}
    rig.world("modem", state=-1, reason=2, voice=False)
    line = rig.wait(lambda: rig.get("Line")["why"] == "no-sim" and rig.get("Line"), "no SIM card")
    assert line["emergency"] and "any network" in line["emergency_note"] and not line["calls"]
    assert "Error.Line" in refused(rig, "Dial", "(sa{sv})", RINA, {})                 # only help, and only when confirmed
    assert "Error.Confirm" in refused(rig, "Dial", "(sa{sv})", "000999", {})
    assert not daemon.heard
    call, = rig.calls("Dial", "(sa{sv})", "000999", yes)
    rig.wait(lambda: daemon.heard == ["emergency 000999"], "the daemon is asked")
    assert rig.talk(id=call)["emergency"]
    daemon.says("call start 1 out")
    rig.wait(lambda: rig.talk(id=call, state="ringing out"), "it is dialled")
    daemon.says("call active 1")
    assert rig.wait(lambda: rig.talk(id=call, state="active"), "somebody answers")["answered"]
    rig.wait(lambda: "set-card-profile alsa_card.a8 Voice Call" in rig.sound(), "with sound")
    rig.calls("HangUp", "(u)", call)
    rig.wait(lambda: "hangup" in daemon.heard, "and it is ended")          # the sound's thread may still say its "route" after it
    rig.wait(lambda: [c["result"] for c in book(rig).calls()] == ["out"], "the log")
    # nobody takes it
    call, = rig.calls("Dial", "(sa{sv})", "000999", yes)
    rig.wait(lambda: daemon.heard.count("emergency 000999") == 2, "asked again")
    daemon.says("emergency no")
    assert "Use another phone" in rig.wait(lambda: rig.talk(id=call, state="ended"), "it says so")["words"]
    # the daemon falls over
    call, = rig.calls("Dial", "(sa{sv})", "000999", yes)
    rig.wait(lambda: daemon.heard.count("emergency 000999") == 3, "and again")
    daemon.peers[-1].shutdown(socket.SHUT_RDWR)
    assert rig.wait(lambda: rig.talk(id=call, state="ended"), "over")["words"]
    assert not rig.seen("dial") and not rig.seen("real emergency number")
    daemon.close()


def test_the_daemon_says_busy(rig):
    """ModemManager only knows that the call has ended."""
    daemon = Daemon(rig)
    rig.calls("Dial", "(sa{sv})", RINA, {})
    rig.wait(lambda: rig.talk(state="ringing out") and daemon.peers, "a call")
    rig.spin(0.2)
    daemon.says("call busy 1", "call end 1")
    rig.spin(0.2)
    rig.world("hang_up", reason=0)
    assert "is busy" in rig.wait(lambda: rig.talk(state="ended"), "the end")["words"]
    daemon.close()


def test_no_second_call_where_none_can_be_held(rig):
    rig.world("rule", name="hold", value=False)
    _p, t = ringing(rig)
    rig.calls("Answer", "(us)", t["id"], "")
    rig.wait(lambda: rig.talk(state="active"), "the call")
    rig.calls("Hold")
    rig.wait(lambda: not rig.get("Line")["can_hold"], "it cannot")
    assert "Error.Busy" in refused(rig, "Dial", "(sa{sv})", "081200000009", {}) and not rig.seen("dial")


def test_a_damaged_file_while_it_runs(rig):
    """It rings all the same; then the file is put aside, and somebody is told."""
    import sqlite3
    folder = os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls")
    db = sqlite3.connect(folder + "/phone.db")
    db.execute("DROP TABLE blocked")
    db.commit()
    db.close()
    ringing(rig)
    rig.wait(lambda: rig.get("Sounding"), "it rings")
    rig.world("hang_up")
    rig.wait(lambda: any(n.startswith("phone.db.broken") for n in os.listdir(folder)), "put aside")
    rig.wait(lambda: [n for n in rig.notes() if "are gone from the lists" in n["title"]], "it says so")
    rig.world("text", text="After it")
    rig.wait(lambda: [t["text"] for t in book(rig).texts(1)] == ["After it"], "a new one is kept")


def test_it_starts_with_a_damaged_file(rig):
    """The first page is whole, the rest is not: as after a fault of the flash."""
    folder = os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls")
    rig.world("text", text="Before")
    rig.wait(lambda: rig.world("kept") == [], "a text")
    rig.service.terminate()
    rig.service.wait()
    rig.wait(lambda: not rig.owned("session", "org.kiteos.Calls1"), "gone")
    book(rig).db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    with open(folder + "/phone.db", "r+b") as f:
        size = f.seek(0, 2)
        f.seek(4096)
        f.write(b"\xa5" * (size - 4096))
    rig.start_service()
    ringing(rig)
    rig.wait(lambda: rig.get("Sounding"), "it rings")
    note = rig.wait(lambda: rig.talk(ringing=True), "the call")
    rig.calls("Decline", "(us)", note["id"], "Later")
    rig.wait(lambda: not rig.get("Sounding"), "quiet")
    rig.wait(lambda: any(n.startswith("phone.db.broken") for n in os.listdir(folder)), "put aside", 15)
    rig.world("text", text="After it")
    rig.wait(lambda: "After it" in [t["text"] for t in book(rig).texts(1)], "new ones are kept")


def test_another_program_writes_and_writes(rig):
    """Paused in the middle of it, for example. Calls ring at once, texts wait a moment."""
    import sqlite3
    db = sqlite3.connect(os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls", "phone.db"), isolation_level=None)
    db.execute("BEGIN IMMEDIATE")
    began = time.monotonic()
    rig.world("ring")
    rig.wait(lambda: rig.talk(ringing=True) and rig.get("Sounding"), "it rings", 5)
    assert time.monotonic() - began < 4
    rig.world("hang_up")
    rig.world("text", text="Meanwhile")
    rig.spin(2.5)
    assert not [n for n in rig.notes() if n["title"] == "No room for new texts"], "there is room"
    db.execute("ROLLBACK")
    rig.wait(lambda: [t["text"] for t in book(rig).texts(1)] == ["Meanwhile"], "the text")
    rig.wait(lambda: [c["result"] for c in book(rig).calls()] == ["missed"], "and the call")


def test_help_during_another_call(rig):
    rig.calls("Dial", "(sa{sv})", RINA, {})
    rig.wait(lambda: rig.talk(state="ringing out"), "a call")
    call, = rig.calls("Dial", "(sa{sv})", "000999", {"confirmed": GLib.Variant("b", True)})
    rig.wait(lambda: len(rig.seen("dial")) == 2, "the call for help")
    assert rig.seen("dial")[1]["number"] == "000999" and rig.seen("hang up")
    rig.wait(lambda: rig.talk(id=call, state="ringing out"), "ringing there")


def test_contacts_that_cannot_be_read(rig):
    folder = os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls")
    import sqlite3
    db = sqlite3.connect(folder + "/contacts.db")
    db.execute("DROP TABLE numbers")
    db.commit()
    db.close()
    ringing(rig)
    rig.wait(lambda: rig.get("Sounding"), "it rings, nameless")


def test_a_file_of_contacts_that_is_none(rig):
    """It is put aside, or whoever is added would be gone again with the next start."""
    folder = os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls")
    rig.service.terminate()
    rig.service.wait()
    rig.wait(lambda: not rig.owned("session", "org.kiteos.Calls1"), "gone")
    for end in ("-wal", "-shm"):
        if os.path.exists(folder + "/contacts.db" + end):
            os.unlink(folder + "/contacts.db" + end)
    with open(folder + "/contacts.db", "wb") as f:
        f.write(b"\xa5" * 8192)
    rig.start_service()
    rig.wait(lambda: [n for n in rig.notes() if n["title"] == "Your contacts could not be read"], "it says so")
    assert any(n.startswith("contacts.db.broken") for n in os.listdir(folder))
    from kitecalls import contacts, vcard
    people = contacts.Contacts(folder + "/contacts.db")
    people.save(vcard.Person("Rina", [["Mobile", "0812-0000-4417"]]))
    people.close()
    assert contacts.Contacts(folder + "/contacts.db").count() == 1


def test_the_screen_dies(rig):
    """Whoever showed the call is gone: somebody else must."""
    marker = rig.tmp / "started"
    script = rig.tmp / "screen"
    script.write_text("#!/bin/sh\necho x >> %s\n" % marker)
    script.chmod(0o755)
    rig.service.terminate()
    rig.service.wait()
    rig.env["KITE_CALL_SCREEN"] = str(script)
    rig.start_service()
    host = "import sys; from gi.repository import Gio, GLib; b = Gio.bus_get_sync(Gio.BusType.SESSION, None); " \
           "b.call_sync('org.kiteos.Calls1', '/org/kiteos/Calls1', 'org.kiteos.Calls1', 'Host', GLib.Variant('(s)', ('app',)), None, 0, 5000, None); " \
           "print('hosting', flush=True); GLib.MainLoop().run()"
    child = rig.start(["python3", "-c", host])
    rig.wait(lambda: "hosting" in rig.log_text(), "a host")
    rig.wait(lambda: rig.get("Line")["calls"], "the network")
    ringing(rig)
    rig.spin(0.3)
    assert not marker.exists()
    child.kill()
    child.wait()
    rig.wait(marker.exists, "another screen")
    assert rig.get("Sounding")


def test_a_screen_for_the_call(rig):
    marker = rig.tmp / "started"
    script = rig.tmp / "screen"
    script.write_text("#!/bin/sh\necho x >> %s\n" % marker)
    script.chmod(0o755)
    rig.service.terminate()
    rig.service.wait()
    rig.env["KITE_CALL_SCREEN"] = str(script)
    rig.start_service()
    rig.wait(lambda: rig.get("Line")["calls"], "the network")
    ringing(rig)
    rig.wait(marker.exists, "a screen is started")
    note = rig.wait(lambda: [n for n in rig.notes() if n["category"] == "call.incoming"], "help from a notification", 6)[0]
    rig.desk("press", id=note["id"], action="answer")
    rig.wait(lambda: rig.talk(state="active"), "answered from the notification")
    rig.calls("Host", "(s)", "lock")
    assert not [n for n in rig.notes() if n["category"] == "call.incoming"]


class Host:
    """A program that shows calls, on a connection of its own."""

    def __init__(self, rig, kind="app"):
        from gi.repository import Gio
        self.bus = Gio.DBusConnection.new_for_address_sync(rig.addresses["session"], Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT |
                                                           Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        self.call("Host", GLib.Variant("(s)", (kind,)))

    def call(self, method, args=None):
        self.bus.call_sync("org.kiteos.Calls1", "/org/kiteos/Calls1", "org.kiteos.Calls1", method, args, None, 0, 5000, None)

    def away(self, yes):
        self.call("Away", GLib.Variant("(b)", (yes,)))


def test_the_way_back_to_what_rings(rig):
    def cards(kind):
        return [n for n in rig.notes() if n["category"] == kind]
    app = Host(rig)
    ringing(rig)
    rig.spin(0.3)
    assert not cards("call.incoming"), "its page is in front"
    app.away(True)
    rig.wait(lambda: cards("call.incoming"), "a card, for somebody went Home")
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Calls") and not cards("call.incoming"), "the end")
    ringing(rig)                                                # the page comes to the front anew
    rig.spin(0.3)
    assert not cards("call.incoming"), "a card over the page that shows the same"
    rig.world("hang_up")
    rig.wait(lambda: not rig.get("Calls"), "the end")
    # an alarm somebody has left; the phone is locked, where the lock shows it, and opened again
    number, = rig.calls("AlarmBegin", "(a{sv})", {"title": GLib.Variant("s", "Work"), "snooze": GLib.Variant("i", 10)})
    app.away(True)
    rig.wait(lambda: cards("x-kite.clock"), "a card for the alarm")
    assert cards("x-kite.clock")[0]["app"] == "Clock"
    lock = Host(rig, "lock")
    rig.wait(lambda: not cards("x-kite.clock"), "the lock shows it")
    app.away(True)                                              # the lock lies over it: no news
    rig.spin(0.2)
    assert not cards("x-kite.clock")
    lock.call("Unhost")
    rig.wait(lambda: cards("x-kite.clock"), "a card again")
    rig.calls("AlarmEnd", "(u)", number)
    rig.wait(lambda: not cards("x-kite.clock"), "gone with the alarm")


# ------------------------------------------------------------------ texts --
def test_a_text_comes(rig):
    rig.world("text", text="Your code is 482913", number="KITEBANK")
    note = rig.wait(lambda: rig.notes(), "the notification")[0]
    assert note["title"] == "KITEBANK" and "copy:482913" in note["actions"] and note["private"]
    rig.wait(lambda: rig.world("kept") == [], "forgotten by the modem")
    assert rig.get("Unseen")["texts"] == 1 and rig.seen("buzz", "session")[0]["event"] == "message-new-sms"
    rig.desk("press", id=note["id"], action="read")
    rig.wait(lambda: rig.get("Unseen")["texts"] == 0 and not rig.notes(), "read")


def test_a_text_somebody_is_looking_at(rig):
    rig.world("text", text="One")
    rig.wait(lambda: rig.notes(), "the notification")
    rig.calls("Viewing", "(x)", 1)
    rig.wait(lambda: not rig.notes() and rig.get("Unseen")["texts"] == 0, "read")
    rig.world("text", text="Two")
    rig.wait(lambda: len(book(rig).texts(1)) == 2, "the second")
    rig.wait(lambda: rig.get("Unseen")["texts"] == 0, "read as it came")
    assert not rig.notes()
    rig.calls("Viewing", "(x)", 0)
    rig.world("text", text="Three")
    rig.wait(lambda: rig.notes(), "announced again")


def test_reply_from_the_notification(rig):
    rig.world("text", text="Lunch?")
    note = rig.wait(lambda: rig.notes(), "the notification")[0]
    assert "inline-reply" in note["actions"]
    rig.desk("reply", id=note["id"], text="Yes, 12:30")
    sent = rig.wait(lambda: rig.seen("send"), "the reply")[0]
    assert (sent["number"], sent["text"]) == (RINA, "Yes, 12:30")
    rig.wait(lambda: not rig.notes(), "no notification")
    rig.wait(lambda: [t["state"] for t in book(rig).texts(1)] == ["in", "sent"], "sent")


def test_notifications_from_before_a_restart(rig):
    """The shell keeps its list over a restart of the phone: the buttons in it must still do what they say."""
    rig.world("text", text="Lunch?")
    note = rig.wait(lambda: rig.notes(), "the notification")[0]
    kept = os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls", "notes.json")
    rig.wait(lambda: os.path.exists(kept) and note["id"] in json.load(open(kept)).values(), "written down")
    rig.service.kill()
    rig.service.wait()
    rig.start_service()
    rig.wait(lambda: rig.get("Line")["calls"], "the network")
    rig.desk("reply", id=note["id"], text="Yes, 12:30")
    assert rig.wait(lambda: rig.seen("send"), "the reply")[0]["text"] == "Yes, 12:30"
    rig.wait(lambda: rig.get("Unseen")["texts"] == 0 and not rig.notes(), "read")


def test_the_service_dies_in_a_call_and_its_card_goes_with_it(rig):
    talking(rig)
    rig.wait(lambda: [n for n in rig.notes() if n["category"] == "call.ongoing"], "the way back to the call")
    rig.wait(lambda: any("subscribe" in line for line in rig.sound()), "the sound")
    rig.spin(1)                                     # or the streams' helper ends in the middle of a word
    rig.service.kill()
    rig.service.wait()
    rig.world("hang_up")
    rig.start_service()
    rig.wait(lambda: not [n for n in rig.notes() if n["category"] == "call.ongoing"], "gone", 15)


def test_texts_that_waited_in_the_modem(rig):
    rig.service.terminate()
    rig.service.wait()
    for i in range(5):
        rig.world("text", text="Waiting %d" % i, quiet=True)
    rig.start_service()
    rig.wait(lambda: rig.get("Unseen")["texts"] == 5, "all five")
    rig.wait(lambda: rig.world("kept") == [], "forgotten by the modem")
    assert [t["text"] for t in book(rig).texts(1)] == ["Waiting %d" % i for i in range(5)]
    assert len(rig.notes()) == 1


def test_a_text_the_modem_does_not_forget_comes_once(rig):
    rig.world("rule", name="delete", value="fail")
    rig.world("text", text="Once")
    rig.wait(lambda: rig.get("Unseen")["texts"] == 1, "the text")
    for _ in range(2):
        rig.service.send_signal(signal.SIGKILL)
        rig.service.wait()
        rig.wait(lambda: not rig.owned("session", "org.kiteos.Calls1"), "gone")
        rig.start_service()
        rig.spin(0.4)
    assert len(book(rig).texts(1)) == 1
    rig.world("rule", name="delete", value="ok")
    rig.world("text", text="Once")                              # and the same words again are another text
    rig.wait(lambda: len(book(rig).texts(1)) == 2, "the second")


def test_a_long_text_in_parts(rig):
    path = rig.world("text", text="", state=2)
    rig.spin(0.3)
    assert not rig.notes()
    rig.world("rest", path=path, text="The whole of it " * 20)
    rig.wait(lambda: rig.notes(), "the text")
    assert book(rig).texts(1)[0]["text"].startswith("The whole of it")


def test_halves_do_not_fill_the_modem(rig):
    """Anybody can send first parts of texts that never go on; the modem has few places."""
    first = rig.world("text", text="", state=2, ago=4 * 86400)
    for _ in range(19):
        rig.world("text", text="", state=2)
    rig.spin(0.5)
    assert not rig.seen("forget text")
    rig.world("text", text="", state=2)
    rig.wait(lambda: [e["path"] for e in rig.seen("forget text")] == [first], "the oldest makes room")
    assert len(rig.world("kept")) == 20 and not rig.notes()


def test_what_is_no_text(rig):
    rig.world("text", text="", data="\x01application/vnd.wap.mms-message secret")
    rig.wait(lambda: rig.notes(), "MMS is announced")
    assert "MMS" in rig.notes()[0]["body"]
    for data in ("\x05program", ""):
        rig.world("text", text="", data=data)
    rig.wait(lambda: len(book(rig).texts(1)) == 3 and rig.world("kept") == [], "kept, and the modem has forgotten them")
    assert len(rig.notes()) == 1 and rig.get("Unseen")["texts"] == 1            # nobody is called to it
    assert all(t["text"] for t in book(rig).texts(1))


def test_no_room(rig):
    """A full disk: the phone still rings, and texts stay with the modem until there is room."""
    folder = os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls")
    ringing(rig)
    rig.world("hang_up")
    rig.wait(lambda: rig.get("Unseen")["missed"] == 1, "a call in the log")
    rig.service.terminate()
    rig.service.wait()
    rig.wait(lambda: not rig.owned("session", "org.kiteos.Calls1"), "gone")
    # no file may grow past what the log needs: SQLite gets EFBIG as it would ENOSPC
    limit = os.path.getsize(folder + "/phone.db") // 512 + 8
    service = rig.service.args
    rig.service = rig.start(["bash", "-c", "ulimit -f %d; trap '' XFSZ; exec python3 %s" % (limit, service[1])])
    rig.wait(lambda: rig.owned("session", "org.kiteos.Calls1"), "the service")
    for i in range(40):
        rig.world("text", text="secret %d " % i + "x" * 900)
    rig.wait(lambda: rig.world("kept") and [n for n in rig.notes() if n["title"] == "No room for new texts"], "it says so", 20)
    ringing(rig)
    rig.world("hang_up")
    rig.spin(0.5)
    rig.service.kill()
    rig.service.wait()
    rig.wait(lambda: not rig.owned("session", "org.kiteos.Calls1"), "gone")
    rig.start_service()                                                 # there is room again
    rig.wait(lambda: rig.world("kept") == [], "all taken over")
    found = sorted(int(t["text"].split()[1]) for t in book(rig).texts(1, 100))
    assert found == list(range(40)), "texts lost or doubled"


def test_no_file_at_all(rig):
    rig.service.terminate()
    rig.service.wait()
    folder = os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls")
    for name in os.listdir(folder):
        os.unlink(os.path.join(folder, name))
    os.mkdir(folder + "/phone.db")                                      # cannot be opened
    os.mkdir(folder + "/contacts.db")
    rig.start_service()
    rig.wait(lambda: rig.get("Line")["calls"], "the network")
    ringing(rig)
    rig.world("hang_up")
    rig.wait(lambda: rig.get("Unseen")["missed"] == 1, "missed, from memory")
    rig.world("text", text="Later")
    rig.spin(0.5)
    assert len(rig.world("kept")) == 1
    os.rmdir(folder + "/phone.db")
    rig.wait(lambda: rig.world("kept") == [], "the text, once there is a file")
    assert [t["text"] for t in book(rig).texts(1)] == ["Later"] and book(rig).calls()[0]["result"] == "missed"


def test_sending(rig):
    row, = rig.calls("SendText", "(ss)", "0812-0000-4417", "It’s me")
    rig.wait(lambda: book(rig).text(row)["state"] == "sent", "sent")
    assert rig.seen("send")[0]["text"] == "It's me"
    assert "Error.Number" in refused(rig, "SendText", "(ss)", "KITEBANK", "Hi")
    assert "Error.Empty" in refused(rig, "SendText", "(ss)", RINA, "  ")


def test_sending_waits_for_the_network(rig):
    rig.world("network", on=False)
    rig.wait(lambda: rig.get("Line")["why"] == "no-network", "no network")
    rows = [rig.calls("SendText", "(ss)", RINA, "secret %d" % i)[0] for i in range(3)]
    rig.spin(0.3)
    assert not rig.seen("send") and book(rig).text(rows[0])["state"] == "waiting"
    rig.world("network", on=True)
    rig.wait(lambda: all(book(rig).text(r)["state"] == "sent" for r in rows), "all sent")
    assert [e["text"] for e in rig.seen("send")] == ["secret 0", "secret 1", "secret 2"]


def test_sending_fails_and_is_tried_again(rig):
    rig.world("rule", name="texts", value="refuse once")
    row, = rig.calls("SendText", "(ss)", RINA, "Hi")
    rig.wait(lambda: book(rig).text(row)["state"] == "sent", "the second try")
    rig.world("rule", name="texts", value="refuse")
    row, = rig.calls("SendText", "(ss)", RINA, "Hi again")
    rig.wait(lambda: book(rig).text(row)["state"] == "failed", "it gives up")
    note = rig.wait(lambda: [n for n in rig.notes() if n["title"] == "Text not sent"], "it says so")[0]
    rig.world("rule", name="texts", value="ok")
    rig.desk("press", id=note["id"], action="retry")
    rig.wait(lambda: book(rig).text(row)["state"] == "sent", "sent after all")


def test_the_service_dies_while_a_text_is_on_its_way(rig):
    """Nobody knows whether it went: it is not sent twice by itself."""
    rig.world("rule", name="texts", value="slow")
    row, = rig.calls("SendText", "(ss)", RINA, "Once")
    waiting, = rig.calls("SendText", "(ss)", RINA, "Then this")
    rig.wait(lambda: rig.seen("send"), "on its way")
    rig.service.send_signal(signal.SIGKILL)
    rig.service.wait()
    rig.world("rule", name="texts", value="ok")
    rig.start_service()
    rig.wait(lambda: book(rig).text(waiting)["state"] == "sent", "the next one goes")
    assert (book(rig).text(row)["state"], book(rig).text(row)["reason"]) == ("failed", "interrupted")
    assert [e["text"] for e in rig.seen("send")] == ["Once", "Then this"]


def test_the_shell_starts_later(rig):
    """A text that came before there was anybody to show it."""
    late = Rig(service=False)
    try:
        late.children[-1].kill()                                # no desktop
        late.children[-1].wait()
        late.wait(lambda: not late.owned("session", "org.freedesktop.Notifications"), "no desktop")
        late.start_service()
        late.world("text", text="Early")
        late.wait(lambda: late.get("Unseen")["texts"] == 1, "the text")
        late.start(["python3", os.path.join(os.path.dirname(__file__), "standin.py"), "session"])
        late.wait(lambda: [n for n in late.notes() if n["body"] == "Early"], "the notification")
    finally:
        late.close()


# ---------------------------------------------------- the rest of the line --
def test_codes(rig):
    text, more = rig.calls("Code", "(s)", "*123#")
    assert "Rp 25.000" in text and not more
    text, more = rig.calls("Code", "(s)", "*100#")
    assert more and rig.calls("Code", "(s)", "2") == ("You chose 2.", False)
    assert "Error.Code" in refused(rig, "Code", "(s)", "*999#")


def test_pin_and_puk(rig):
    rig.world("modem", state=2, lock=2, voice=False)
    rig.wait(lambda: rig.get("Line")["why"] == "pin", "locked")
    for left in (2, 1):
        assert "Error.Wrong" in refused(rig, "Unlock", "(s)", "9999")
        rig.wait(lambda n=left: rig.get("Line")["pin_left"] == n, "tries left")
        assert rig.get("Line")["puk_left"] == -1                    # nobody has asked for that
    assert "Error.Wrong" in refused(rig, "Unlock", "(s)", "9999")
    rig.wait(lambda: rig.get("Line")["why"] == "puk" and rig.get("Line")["puk_left"] == 10, "blocked")
    assert "Error.Wrong" in refused(rig, "Unblock", "(ss)", "0", "4321")
    rig.calls("Unblock", "(ss)", "12345678", "4321")
    rig.wait(lambda: rig.get("Line")["calls"], "open")
    assert "9999" not in rig.log_text() and "4321" not in rig.log_text()


def test_a_locked_card_says_so(rig):
    """After each start of the phone; until then nobody can call, and nothing else would tell."""
    rig.world("modem", state=2, lock=2, voice=False)
    note = rig.wait(lambda: [n for n in rig.notes() if n["title"] == "The SIM card is locked"], "it says so")[0]
    assert "unlock" in note["actions"] and not note["private"]
    rig.calls("Unlock", "(s)", "1234")
    rig.wait(lambda: not rig.notes(), "open: the card has gone")


def test_reminder(rig):
    rig.calls("Remind", "(su)", RINA, 0)
    note = rig.wait(lambda: rig.notes(), "the reminder")[0]
    assert note["title"] == "Call 0812 0000 4417 back"
    rig.calls("Remind", "(su)", RINA, 60)
    assert len(book(rig).reminders()) == 1


def test_alarm(rig):
    with pytest.raises(AssertionError):
        rig.wait(lambda: rig.get("Alarm"), "nothing", 0.2)
    number, = rig.calls("AlarmBegin", "(a{sv})", {"kind": GLib.Variant("s", "alarm"), "title": GLib.Variant("s", "Work"),
                                                 "snooze": GLib.Variant("i", 10)})
    assert rig.get("Alarm")["title"] == "Work"
    answers = []
    rig.buses["session"].signal_subscribe("org.kiteos.Calls1", "org.kiteos.Calls1", "AlarmAnswered", None, None, 0,
                                          lambda *a: answers.append(a[5].unpack()))
    assert rig.calls("Key", "(s)", "volume-up") == (True,)
    rig.wait(lambda: answers == [(number, "snooze")], "snoozed by the key")
    rig.calls("AlarmEnd", "(u)", number)
    assert rig.get("Alarm") == {}


def test_two_alarms_at_once(rig):
    a, = rig.calls("AlarmBegin", "(a{sv})", {"title": GLib.Variant("s", "First")})
    b, = rig.calls("AlarmBegin", "(a{sv})", {"title": GLib.Variant("s", "Second")})
    assert rig.get("Alarm")["title"] == "Second"
    rig.calls("AlarmEnd", "(u)", b)
    assert rig.get("Alarm")["title"] == "First"
    rig.calls("AlarmEnd", "(u)", a)
    assert rig.get("Alarm") == {}


def test_people(rig):
    from kitecalls import contacts, vcard
    people = contacts.Contacts(os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls", "contacts.db"))
    people.save(vcard.Person("Rina", [["Mobile", "0812-0000-4417"]]))
    args = dict(name="org.kiteos.Contacts1", path="/org/kiteos/Contacts1")
    rig.calls("Touch", **args)
    found, = rig.calls("Search", "(su)", "rin", 5, **args)
    assert found[0]["name"] == "Rina" and rig.calls("Who", "(s)", RINA, **args)[0]["label"] == "Mobile"
    _p, t = ringing(rig)
    assert (t["name"], t["label"], t["known"]) == ("Rina", "Mobile", True)


def test_only_the_owner_reads_the_files(rig):
    rig.world("text", text="Private")
    rig.wait(lambda: rig.notes(), "the text")
    folder = os.path.join(rig.env["XDG_DATA_HOME"], "kite", "calls")
    assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700
    assert {stat.S_IMODE(os.stat(os.path.join(folder, f)).st_mode) for f in os.listdir(folder)} == {0o600}


def test_a_second_service_steps_back(rig):
    second = rig.start(["python3", rig.service.args[1]])
    assert second.wait(10) == 3
    ringing(rig)
    assert len(rig.get("Calls")) == 1


def test_idle_costs_nothing(rig, capsys):
    """No wake-up while nothing happens (the threads of GLib and the timer of the start left out)."""
    rig.spin(6)
    def switches():
        with open("/proc/%d/status" % rig.service.pid) as f:
            return sum(int(line.split()[1]) for line in f if "ctxt" in line)
    before = switches()
    time.sleep(5)
    assert switches() - before <= 2
    with open("/proc/%d/smaps_rollup" % rig.service.pid) as f, capsys.disabled():
        print("\nthe service at rest:", ", ".join(" ".join(line.split()) for line in f if line.startswith(("Rss", "Pss:", "Private_Dirty"))))
