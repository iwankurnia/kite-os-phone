"""Bluetooth comes back on after it went off by itself (2026-12-03, owner on
2.0.0: "Bluetooth cannot turn on after idle turn off").

TLP switches Bluetooth off on battery when nothing is connected
(DEVICES_TO_DISABLE_ON_BAT_NOT_IN_USE in kite-system's tlp.d), by the
kernel's rfkill soft block. BlueZ cannot power an adapter that is blocked,
so every "on" (the quick settings tile, Settings > Bluetooth, flight mode
off) lifts the block first. Fakes for /sys/class/rfkill, /dev/rfkill and
BlueZ; no screen."""
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "ui"))

from kiteshell import flight  # noqa: E402

ADAPTER = "/org/bluez/hci0"
UNBLOCK = flight.rfkill_event("bluetooth", False)


@pytest.fixture
def rfkill(tmp_path, monkeypatch):
    """A fake /sys/class/rfkill with one Wi-Fi and one Bluetooth radio, and a
    fake /dev/rfkill (a file collecting what is written). SET(soft, hard)."""
    folder, dev = tmp_path / "rfkill", tmp_path / "dev-rfkill"
    dev.write_bytes(b"")
    for i, kind in enumerate(("wlan", "bluetooth")):
        d = folder / ("rfkill%d" % i)
        d.mkdir(parents=True)
        (d / "type").write_text(kind + "\n")
        (d / "soft").write_text("0\n")
        (d / "hard").write_text("0\n")
    monkeypatch.setattr(flight, "RFKILL_SYS", str(folder))
    monkeypatch.setattr(flight, "RFKILL_DEV", str(dev))

    def set_bt(soft, hard=False):
        (folder / "rfkill1" / "soft").write_text("%d\n" % soft)
        (folder / "rfkill1" / "hard").write_text("%d\n" % hard)
    return types.SimpleNamespace(set=set_bt, written=dev.read_bytes, folder=str(folder))


class FakeBus:
    """BlueZ on the system bus: notes each call and whether /dev/rfkill had
    been unblocked by then."""

    def __init__(self, rfkill):
        self.rfkill = rfkill
        self.calls = []

    def call(self, _name, path, _iface, method, params, *rest):
        self.calls.append((path, method, params.unpack() if params is not None else None,
                           UNBLOCK in self.rfkill.written()))


# ------------------------------------------------------------- pure logic --
def test_rfkill_blocks_reads_soft_and_hard(rfkill):
    assert flight.rfkill_blocks("bluetooth") == (False, False)
    rfkill.set(1)
    assert flight.rfkill_blocks("bluetooth") == (True, False)
    assert flight.rfkill_blocks("wlan") == (False, False)
    rfkill.set(0, 1)
    assert flight.rfkill_blocks("bluetooth") == (False, True)
    assert flight.rfkill_blocks("bluetooth", rfkill.folder + "-none") == (False, False)


def test_unblock_writes_only_when_soft_blocked(rfkill):
    assert flight.unblock("bluetooth") == "free"
    assert rfkill.written() == b""                      # nothing blocked: nothing written
    rfkill.set(1)
    assert flight.unblock("bluetooth") == "unblocked"
    assert rfkill.written() == UNBLOCK


def test_unblock_says_when_a_switch_holds_it_off(rfkill):
    rfkill.set(1, 1)
    assert flight.unblock("bluetooth") == "hard"
    assert rfkill.written() == UNBLOCK                  # the soft half is still lifted


def test_unblock_failed_when_dev_rfkill_refuses(rfkill, monkeypatch, tmp_path):
    rfkill.set(1)
    monkeypatch.setattr(flight, "RFKILL_DEV", str(tmp_path / "no" / "rfkill"))
    assert flight.unblock("bluetooth") == "failed"


# ------------------------------------------------- the quick settings tile --
@pytest.fixture
def quick():
    pytest.importorskip("gi")
    from kiteshell import quick
    return quick


def tile(quick, bus):
    bt = quick.Bluetooth(lambda: None)
    bt.bus = bus
    bt.state = {"adapters": [ADAPTER], "powered": False, "connected": []}
    bt.read = lambda: None
    return bt


def test_tile_on_after_tlp_switched_bluetooth_off(quick, rfkill):
    """The bug: the tile only set Powered, which BlueZ refuses while the
    kernel's block (TLP's idle off) is there."""
    rfkill.set(1)
    bus = FakeBus(rfkill)
    tile(quick, bus).set_powered(True)
    assert rfkill.written() == UNBLOCK
    assert bus.calls == [(ADAPTER, "Set", ("org.bluez.Adapter1", "Powered", True), True)]


def test_tile_off_and_plain_on_leave_rfkill_alone(quick, rfkill):
    bus = FakeBus(rfkill)
    bt = tile(quick, bus)
    bt.set_powered(True)                                # not blocked: BlueZ alone
    rfkill.set(1)
    bt.set_powered(False)                               # off never blocks or unblocks
    assert rfkill.written() == b""
    assert [c[2][2] for c in bus.calls] == [True, False]


def test_tile_tries_once_more_when_bluez_has_not_seen_the_unblock(quick, rfkill, monkeypatch):
    from gi.repository import GLib
    later = []
    monkeypatch.setattr(GLib, "timeout_add", lambda ms, fn, *a: later.append((ms, fn)) or 1)
    bus = FakeBus(rfkill)
    bt = tile(quick, bus)

    class Refused:
        @staticmethod
        def call_finish(_result):
            raise GLib.Error("GDBus.Error:org.bluez.Error.Blocked: Blocked through rfkill")
    bt.on_set(Refused, None, (True, True))
    assert len(later) == 1                              # one retry, a moment later
    later[0][1]()
    assert bus.calls[-1][2] == ("org.bluez.Adapter1", "Powered", True)
    bt.on_set(Refused, None, (True, False))             # the retry refused too: no loop
    assert len(later) == 1
    assert quick.blocked_error("Blocked through rfkill")
    assert not quick.blocked_error("Not Ready")


# --------------------------------------------------------- flight mode off --
def test_flight_off_lifts_the_block_before_powering_bluetooth(rfkill, monkeypatch):
    pytest.importorskip("gi")
    from kiteshell import shellconf
    rfkill.set(1)
    monkeypatch.setattr(shellconf, "values", lambda: {flight.RESTORE_KEY: "bluetooth"})
    sw = flight.Switch(False)
    sw.bus = FakeBus(rfkill)
    sw.adapters = [ADAPTER]
    sw.save = lambda steps: None
    sw.switch_back()
    assert sw.bus.calls == [(ADAPTER, "Set", ("org.bluez.Adapter1", "Powered", True), True)]


# ---------------------------------------------------- Settings > Bluetooth --
def test_settings_switch_lifts_the_block_first(rfkill):
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gtk", "3.0")
        from kitesettings.pages import bluetooth
    except (ImportError, ValueError) as e:
        pytest.skip("GTK 3: %s" % e)
    rfkill.set(1)
    asked, said = [], []
    page = types.SimpleNamespace(
        adapter=lambda: (ADAPTER, "proxy"), say=lambda text, kind=None: said.append((text, kind)),
        queue_refresh=lambda: None,
        set_property=lambda proxy, name, value, failed=None: asked.append(
            (name, value.unpack(), UNBLOCK in rfkill.written())))
    bluetooth.Page.on_power(page, True)
    assert asked == [("Powered", True, True)]

    rfkill.set(1, 1)                                    # a switch holds it off: say so, no D-Bus
    asked.clear()
    bluetooth.Page.on_power(page, True)
    assert asked == [] and "switch or key" in said[-1][0]
