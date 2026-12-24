"""Refresh on the quick settings Wi-Fi and Bluetooth pages (2026-12-03, owner:
"add option to refresh wifi and bluetooth"). kiteshell.scan says when a
search runs; fakes stand in for NetworkManager's device, BlueZ and GLib's
timers. No screen."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell import scan  # noqa: E402


class Timers:
    """GLib.timeout_add_seconds / source_remove, run by hand."""

    def __init__(self):
        self.live = {}
        self.next = 1

    def add(self, seconds, fn):
        tid, self.next = self.next, self.next + 1
        self.live[tid] = (seconds, fn)
        return tid

    def remove(self, tid):
        assert tid in self.live, "removed a timer that is not there"
        del self.live[tid]

    def fire_all(self):
        for tid, (_s, fn) in list(self.live.items()):
            del self.live[tid]
            fn()


class NMError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


class FakeWifi:
    """NM.DeviceWifi: request_scan_async answers at once (or with ERROR);
    notify::last-scan is fired by hand."""

    def __init__(self, error=None):
        self.error = error
        self.requests = 0
        self.handlers = {}
        self.next = 1

    def connect(self, signal, fn):
        assert signal == "notify::last-scan"
        hid, self.next = self.next, self.next + 1
        self.handlers[hid] = fn
        return hid

    def handler_disconnect(self, hid):
        del self.handlers[hid]

    def request_scan_async(self, _cancellable, callback):
        self.requests += 1
        callback(self, "result")

    def request_scan_finish(self, _result):
        if self.error:
            raise NMError(self.error)
        return True

    def scanned(self):
        for fn in list(self.handlers.values()):
            fn(self, None)


@pytest.fixture
def timers():
    return Timers()


def wifi_scan(timers, busy):
    return scan.WifiScan(busy.append, timers.add, timers.remove)


def test_wifi_refresh_asks_once_and_waits_for_last_scan(timers):
    busy, dev = [], FakeWifi()
    s = wifi_scan(timers, busy)
    assert s.start([dev])
    assert not s.start([dev])                       # pressed again while searching: nothing
    assert dev.requests == 1 and busy == [True] and s.busy
    assert len(timers.live) == 1                    # the last-resort timer, nothing else
    dev.scanned()                                   # LastScan moved: the new list is in
    assert busy == [True, False] and not s.busy
    assert not dev.handlers and not timers.live     # nothing left listening or ticking


def test_wifi_scan_already_running_waits_for_its_last_scan(timers):
    busy = []
    for words in ("Scanning not allowed while already scanning",
                  "Scanning not allowed immediately following previous scan"):
        dev = FakeWifi(error=words)
        s = wifi_scan(timers, busy)
        s.start([dev])
        assert s.busy                               # NetworkManager's own scan counts
        dev.scanned()
        assert not s.busy and not timers.live


def test_wifi_radio_off_ends_the_search_at_once(timers, capsys):
    busy, dev = [], FakeWifi(error="Scanning not allowed while unavailable")
    s = wifi_scan(timers, busy)
    s.start([dev])
    assert busy == [True, False] and not s.busy
    assert not timers.live and not dev.handlers
    assert "unavailable" in capsys.readouterr().out


def test_wifi_search_ends_when_last_scan_never_moves(timers):
    busy, dev = [], FakeWifi()
    s = wifi_scan(timers, busy)
    s.start([dev])
    (seconds, _fn), = timers.live.values()
    assert seconds == scan.WIFI_LIMIT_S
    timers.fire_all()
    assert busy == [True, False] and not dev.handlers


def test_wifi_page_closing_stops_the_search(timers):
    busy, dev = [], FakeWifi()
    s = wifi_scan(timers, busy)
    s.start([dev])
    s.stop()
    s.stop()                                        # twice is fine
    assert busy == [True, False] and not timers.live and not dev.handlers


def test_wifi_no_device_no_search(timers):
    busy = []
    s = wifi_scan(timers, busy)
    assert not s.start([]) and not s.start([None])
    assert busy == [] and not timers.live


class FakeDiscovery:
    def __init__(self, powered=True):
        self.powered = powered
        self.calls = []

    def __call__(self, on):
        if on and not self.powered:
            return False
        self.calls.append(on)
        return on


def bt_scan(timers, busy, discovery):
    return scan.BluetoothScan(discovery, busy.append, timers.add, timers.remove)


def test_bluetooth_discovery_is_bounded(timers):
    busy, disc = [], FakeDiscovery()
    s = bt_scan(timers, busy, disc)
    assert s.start()
    assert not s.start()                            # disabled while searching
    assert disc.calls == [True] and busy == [True]
    (seconds, _fn), = timers.live.values()
    assert 15 <= seconds <= 20
    timers.fire_all()
    assert disc.calls == [True, False] and busy == [True, False]
    assert not timers.live


def test_bluetooth_discovery_stops_when_the_page_closes(timers):
    busy, disc = [], FakeDiscovery()
    s = bt_scan(timers, busy, disc)
    s.start()
    s.stop()
    s.stop()
    assert disc.calls == [True, False] and not timers.live and busy == [True, False]
    assert s.start()                                # Refresh again later: a new search
    assert disc.calls == [True, False, True]


def test_bluetooth_off_offers_no_search(timers):
    busy, disc = [], FakeDiscovery(powered=False)
    s = bt_scan(timers, busy, disc)
    assert not s.start()
    assert busy == [] and not timers.live and disc.calls == []
    s.stop()
    assert disc.calls == []                         # nothing to stop


def test_scan_will_come_words():
    assert scan.scan_will_come("Scanning not allowed while already scanning")
    assert scan.scan_will_come("Scanning not allowed immediately following previous scan")
    assert not scan.scan_will_come("Scanning not allowed while unavailable")
    assert not scan.scan_will_come(None)


class FakeBus:
    def __init__(self):
        self.calls = []

    def call(self, _name, path, _iface, method, *_rest):
        self.calls.append((path, method))


def test_bluez_discover_says_whether_it_runs():
    pytest.importorskip("gi")
    from kiteshell import quick
    bt = quick.Bluetooth(lambda: None)
    bt.bus = FakeBus()
    bt.state = {"adapters": ["/org/bluez/hci0"], "powered": False}
    assert bt.discover(True) is False and bt.bus.calls == []
    bt.state = {"adapters": ["/org/bluez/hci0"], "powered": True}
    assert bt.discover(True) is True
    assert bt.discover(True) is True                # already running: no second StartDiscovery
    bt.discover(False)
    assert bt.bus.calls == [("/org/bluez/hci0", "StartDiscovery"), ("/org/bluez/hci0", "StopDiscovery")]
    bt.state = {"adapters": [], "powered": True}
    assert bt.discover(True) is False
