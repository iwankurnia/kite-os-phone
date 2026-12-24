"""Paired Bluetooth devices connect by themselves (owner, 2026-12-16): after
sign-in, after waking, and when Bluetooth is switched on. The one used last
first, one speaker or pair of headphones, never a phone. A fake BlueZ and a
fake clock; no screen, no bus."""
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

from kiteshell import btconnect as bt  # noqa: E402

ADAPTER = "/org/bluez/hci0"
A2DP, HANDS_FREE = "0000110b" + bt.BASE, "0000111e" + bt.BASE
HID, HID_LE = "00001124" + bt.BASE, "00001812" + bt.BASE
PHONE_UUIDS = ["0000110a" + bt.BASE, bt.AUDIO_GATEWAY, A2DP]


def device(name, uuids, **props):
    path = "%s/dev_%s" % (ADAPTER, name)
    return path, {bt.DEVICE: dict({"Address": name, "Alias": name, "Adapter": ADAPTER, "UUIDs": uuids,
                                   "Paired": True, "Trusted": True, "Blocked": False, "Connected": False}, **props)}


def objects(*devices, powered=True, sound=True):
    out = {ADAPTER: {bt.ADAPTER: {"Powered": powered, "UUIDs": [bt.AUDIO_SOURCE.upper()] if sound else []}}}
    out.update(dict(devices))
    return out


def names(found):
    return [name for _path, name in found]


# ------------------------------------------------------------- pure logic --
def test_the_last_used_is_called_first():
    world = objects(device("Buds", [A2DP, HANDS_FREE]), device("Speaker", [A2DP]), device("Keyboard", [HID]))
    assert names(bt.candidates(world, {"Speaker": 30, "Keyboard": 20, "Buds": 10})) == ["Speaker", "Keyboard", "Buds"]
    assert names(bt.candidates(world, {"Buds": 40})) == ["Buds", "Keyboard", "Speaker"]


def test_phones_computers_and_le_mice_are_never_called():
    world = objects(device("Phone", PHONE_UUIDS), device("Tablet", [A2DP], Icon="phone"),
                    device("Laptop", [A2DP], Icon="computer"), device("Mouse", [HID_LE], Icon="input-mouse"),
                    device("Watch", []))
    assert bt.candidates(world, {}) == []


@pytest.mark.parametrize("props", [{"Paired": False}, {"Trusted": False}, {"Blocked": True}, {"Connected": True}])
def test_only_paired_trusted_devices_that_are_not_connected(props):
    assert bt.candidates(objects(device("Speaker", [A2DP], **props)), {}) == []


def test_one_speaker_is_enough():
    world = objects(device("Speaker", [A2DP], Connected=True), device("Buds", [A2DP]), device("Keyboard", [HID]))
    assert names(bt.candidates(world, {})) == ["Keyboard"]


def test_nothing_while_bluetooth_is_off_and_no_sound_before_pipewire():
    both = (device("Speaker", [A2DP]), device("Keyboard", [HID]))
    assert bt.candidates(objects(*both, powered=False), {}) == []
    assert names(bt.candidates(objects(*both, sound=False), {})) == ["Keyboard"]


def test_before_any_note_the_output_chosen_last_is_first(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    (tmp_path / "wireplumber").mkdir()
    (tmp_path / "wireplumber" / "default-nodes").write_text(
        "[default-nodes]\n"
        "default.configured.audio.sink=bluez_output.77_FF_29_15_EE_FE.1\n"
        "default.configured.audio.sink.0=alsa_output.pci-0000_00_1f.3.HiFi__Speaker__sink\n"
        "default.configured.audio.sink.1=bluez_output.64_03_7F_DF_98_24.1\n"
        "default.configured.audio.source=bluez_input.11:22:33:44:55:66\n")
    assert bt.read_used() == {"77:FF:29:15:EE:FE": 2, "64:03:7F:DF:98:24": 1}
    bt.write_used({"AA": 5})
    assert bt.read_used() == {"AA": 5.0}


def test_used_file(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    path = str(tmp_path / "kite" / "used.json")
    assert bt.read_used(path) == {}
    bt.write_used({"AA": 5}, path)
    assert bt.read_used(path) == {"AA": 5.0}
    (tmp_path / "kite" / "used.json").write_text("[broken")
    assert bt.read_used(path) == {}


def test_the_shell_starts_it():
    from_app = open(os.path.join(ROOT, "packages/kite-shell/usr/lib/kite/shell/kiteshell/app.py")).read()
    assert '"btconnect"' in from_app.split("MODULES = ", 1)[1].split(")", 1)[0]


# ------------------------------------------------------------- the rounds --
class Failed(GLib.Error):
    def __init__(self, message):
        super().__init__(message)


class World:
    """BlueZ with DEVICES; ANSWERS {name: error text}: those that do not
    connect. Timers run when the test says so."""

    def __init__(self, monkeypatch, tmp_path, *devices, **adapter):
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
        self.objects = objects(*devices, **adapter)
        self.answers, self.called, self.timers = {}, [], {}
        self.handlers = []
        monkeypatch.setattr(GLib, "timeout_add_seconds", self.add_timer)
        monkeypatch.setattr(GLib, "source_remove", self.timers.pop)
        self.connector = bt.Connector()
        self.connector.bus = self
        self.hold = None            # a list: Connect's answers wait there

    def add_timer(self, seconds, func):
        ident = len(self.called) * 100 + len(self.timers) + 1
        self.timers[ident] = (seconds, func)
        return ident

    def run_timer(self):
        (ident, (seconds, func)), = self.timers.items()
        del self.timers[ident]
        func()
        return seconds

    def signal_subscribe(self, _sender, _iface, signal, _path, arg0, _flags, handler):
        self.handlers.append((signal, arg0, handler))
        return len(self.handlers)

    def signal_unsubscribe(self, _ident):
        pass

    def emit(self, signal, arg0, path, *args):
        for name, wanted, handler in self.handlers:
            if name == signal and wanted == arg0:
                handler(self, None, path, None, None, types.SimpleNamespace(unpack=lambda: args))

    def call(self, _name, path, _iface, method, *rest):
        done = rest[-1]
        if method == "GetManagedObjects":
            done(self, types.SimpleNamespace(value=self.objects, error=None))
            return
        assert method == "Connect"
        name = path.rsplit("dev_", 1)[1]
        self.called.append(name)
        error = self.answers.get(name)

        def answer():
            if error is None:
                self.objects[path][bt.DEVICE]["Connected"] = True
                self.emit("PropertiesChanged", bt.DEVICE, path, bt.DEVICE, {"Connected": True}, [])
            done(self, types.SimpleNamespace(value=None, error=error))
        if self.hold is None:
            answer()
        else:
            self.hold.append(answer)

    @staticmethod
    def call_finish(result):
        if result.error is not None:
            raise Failed(result.error)
        return types.SimpleNamespace(unpack=lambda: (result.value,))


SPEAKER, BUDS = device("Speaker", [A2DP]), device("Buds", [A2DP])


def copy(dev):
    return dev[0], {bt.DEVICE: dict(dev[1][bt.DEVICE])}


@pytest.fixture
def world(monkeypatch, tmp_path):
    return lambda *devices, **adapter: World(monkeypatch, tmp_path, *[copy(d) for d in devices], **adapter)


def test_sign_in_connects_the_last_speaker_and_leaves_the_buds(world):
    w = world(SPEAKER, BUDS)
    w.connector.used = {"Speaker": 20, "Buds": 10}
    w.connector.subscribe()
    assert w.called == [] and w.run_timer() == bt.FIRST_S
    assert w.called == ["Speaker"] and w.timers == {}
    assert bt.read_used()["Speaker"] > 20                       # noted as used now


def test_no_answer_goes_to_the_next_then_one_more_pass_then_rest(world):
    w = world(SPEAKER, BUDS)
    w.answers = {"Speaker": "br-connection-page-timeout", "Buds": "br-connection-page-timeout"}
    w.connector.used = {"Speaker": 20, "Buds": 10}
    w.connector.subscribe()
    w.run_timer()
    assert w.called == ["Speaker", "Buds"]
    assert w.run_timer() == bt.AGAIN_S
    assert w.called == ["Speaker", "Buds"] * 2
    assert w.timers == {}                                       # nothing left running


def test_second_pass_leaves_a_device_disconnected_by_hand_alone(world):
    keyboard = device("Keyboard", [HID])
    w = world(SPEAKER, keyboard)
    w.answers = {"Keyboard": "br-connection-page-timeout"}
    w.connector.subscribe()
    w.run_timer()
    assert sorted(w.called) == ["Keyboard", "Speaker"]
    w.objects[SPEAKER[0]][bt.DEVICE]["Connected"] = False       # the person's Disconnect
    w.run_timer()
    assert sorted(w.called) == ["Keyboard", "Keyboard", "Speaker"]


def test_a_speaker_connecting_by_itself_is_waited_for(world):
    w = world(SPEAKER, BUDS)
    w.answers = {"Speaker": "org.bluez.Error.InProgress: br-connection-busy"}
    w.connector.used = {"Speaker": 20}
    w.connector.subscribe()
    w.run_timer()
    assert w.called == ["Speaker"]                              # the buds are not called meanwhile
    w.objects[SPEAKER[0]][bt.DEVICE]["Connected"] = True
    assert w.run_timer() == bt.BUSY_S
    assert w.called == ["Speaker"] and w.timers == {}


def test_a_restarted_shell_calls_nobody(world):
    w = world(SPEAKER)
    assert bt.first_start()
    w.connector.subscribe()
    assert w.timers == {}


def test_bluetooth_switched_on_and_pipewire_ready_start_a_round(world):
    w = world(SPEAKER, powered=False, sound=False)
    w.connector.subscribe()
    w.run_timer()
    assert w.called == [] and w.timers == {}
    w.objects[ADAPTER][bt.ADAPTER]["Powered"] = True
    w.emit("PropertiesChanged", bt.ADAPTER, ADAPTER, bt.ADAPTER, {"Powered": True}, [])
    w.run_timer()
    assert w.called == []                                       # no PipeWire yet
    w.objects[ADAPTER][bt.ADAPTER]["UUIDs"] = [bt.AUDIO_SOURCE]
    w.emit("PropertiesChanged", bt.ADAPTER, ADAPTER, bt.ADAPTER, {"UUIDs": []}, [])
    w.run_timer()
    assert w.called == ["Speaker"]
    w.emit("PropertiesChanged", bt.ADAPTER, ADAPTER, bt.ADAPTER, {"UUIDs": []}, [])
    assert w.timers == {}                                       # no change that matters


def test_sleep_stops_a_round_and_waking_starts_one(world):
    w = world(SPEAKER, BUDS)
    w.answers = {"Speaker": "br-connection-page-timeout"}
    w.connector.used = {"Speaker": 20}
    w.hold = []
    w.connector.subscribe()
    w.run_timer()
    w.emit("PrepareForSleep", None, "/", True)
    w.hold.pop()()
    assert w.called == ["Speaker"] and w.timers == {}           # the buds are not called while going to sleep
    w.hold = None
    w.emit("PrepareForSleep", None, "/", False)
    assert w.run_timer() == bt.FIRST_S
    assert w.called == ["Speaker", "Speaker", "Buds"]


def test_waking_during_a_call_starts_a_new_round_after_it(world):
    w = world(SPEAKER)
    w.answers = {"Speaker": "br-connection-page-timeout"}
    w.hold = []
    w.connector.subscribe()
    w.run_timer()
    w.emit("PrepareForSleep", None, "/", False)
    assert w.timers == {}
    w.hold.pop()()
    assert w.run_timer() == bt.FIRST_S


def test_a_phone_or_le_mouse_is_not_noted(world):
    phone, mouse = device("Phone", PHONE_UUIDS), device("Mouse", [HID_LE])
    w = world(phone, mouse)
    w.connector.subscribe()
    for path, _interfaces in (phone, mouse):
        w.emit("PropertiesChanged", bt.DEVICE, path, bt.DEVICE, {"Connected": True}, [])
    assert bt.read_used() == {}
