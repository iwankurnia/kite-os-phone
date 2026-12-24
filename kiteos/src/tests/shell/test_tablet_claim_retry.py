"""The accelerometer claim is sent again when iio-sensor-proxy is too slow
to answer (2026-12-13, Fujitsu FARQ27011: "accelerometer: Timeout was
reached" when the shell started and after rotation_unlocked went false ->
true). kiteshell/tablet.py's Sensor on a fake system bus: no D-Bus, no timers
of its own."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

gi = pytest.importorskip("gi")
from gi.repository import Gio, GLib  # noqa: E402

from kiteshell import tablet  # noqa: E402


def timed_out():
    return GLib.Error.new_literal(Gio.io_error_quark(), "Timeout was reached", int(Gio.IOErrorEnum.TIMED_OUT))


def dbus_error(code, text):
    return GLib.Error.new_literal(Gio.dbus_error_quark(), text, int(code))


class FakeBus:
    """Keeps every call; the test answers them with reply() or fail()."""

    def __init__(self):
        self.calls = []                 # [method, callback, user_data]

    def signal_subscribe(self, *args):
        return 1

    def signal_unsubscribe(self, sub):
        pass

    def call(self, _dest, _path, _iface, method, _params, _rtype, _flags, timeout, _cancel, callback, *user_data):
        self.calls.append([method, callback, user_data, timeout])

    def methods(self):
        return [c[0] for c in self.calls]

    def answer(self, index, error=None):
        _method, callback, user_data, _timeout = self.calls[index]
        callback(self, error, *user_data)

    def call_finish(self, result):
        if isinstance(result, GLib.Error):
            raise result
        return GLib.Variant("(v)", (GLib.Variant("s", "left-up"),))


@pytest.fixture
def sensor(monkeypatch):
    timers = []

    def later(seconds, fn):
        timers.append([seconds, fn])
        return len(timers)

    monkeypatch.setattr(tablet, "_later", later)
    monkeypatch.setattr(tablet, "_cancel", lambda source: timers[source - 1].__setitem__(1, None))
    monkeypatch.setattr(tablet, "log", lambda text: None)
    seen = []
    s = tablet.Sensor(seen.append)
    s.bus = FakeBus()
    return s, timers, seen


def fire(timers, i):
    fn = timers[i][1]
    assert fn is not None, "timer %d was cancelled" % i
    timers[i][1] = None
    return fn()


def test_errors_that_are_worth_another_claim():
    assert tablet.claim_retryable(timed_out())
    assert tablet.claim_retryable(dbus_error(Gio.DBusError.NO_REPLY, "no reply"))
    assert tablet.claim_retryable(dbus_error(Gio.DBusError.SERVICE_UNKNOWN, "not there yet"))
    assert not tablet.claim_retryable(dbus_error(Gio.DBusError.ACCESS_DENIED, "Sensor claim not allowed"))
    assert not tablet.claim_retryable(dbus_error(Gio.DBusError.UNKNOWN_METHOD, "no such method"))


def test_claim_waits_longer_than_the_old_five_seconds(sensor):
    s, _timers, _seen = sensor
    s.claim()
    assert s.bus.calls[0][0] == "ClaimAccelerometer" and s.bus.calls[0][3] > 5000


def test_timed_out_claim_is_sent_again_and_then_reads_the_orientation(sensor):
    s, timers, seen = sensor
    s.claim()
    s.bus.answer(0, timed_out())
    assert [t[0] for t in timers] == [1] and s.bus.methods() == ["ClaimAccelerometer"]
    assert fire(timers, 0) is False                     # a one-shot timer
    assert s.bus.methods() == ["ClaimAccelerometer", "ClaimAccelerometer"]
    s.bus.answer(1)                                     # the proxy answers this time
    assert s.bus.methods()[-1] == "Get"
    s.bus.answer(2)
    assert seen == ["left-up"]


def test_retries_back_off_and_stop(sensor):
    s, timers, _seen = sensor
    s.claim()
    for i in range(len(tablet.CLAIM_RETRY_S)):
        s.bus.answer(i, timed_out())
        fire(timers, i)
    s.bus.answer(len(tablet.CLAIM_RETRY_S), timed_out())   # the last try fails too: no more timers
    assert [t[0] for t in timers] == list(tablet.CLAIM_RETRY_S)
    assert s.bus.methods().count("ClaimAccelerometer") == len(tablet.CLAIM_RETRY_S) + 1


def test_refused_claim_is_not_sent_again(sensor):
    s, timers, _seen = sensor
    s.claim()
    s.bus.answer(0, dbus_error(Gio.DBusError.ACCESS_DENIED, "Sensor claim not allowed"))
    assert timers == []


def test_release_cancels_a_waiting_retry(sensor):
    s, timers, _seen = sensor
    s.claim()
    s.bus.answer(0, timed_out())
    s.release()                                         # the Rotation lock tile, in the second between
    assert timers[0][1] is None
    assert s.bus.methods() == ["ClaimAccelerometer", "ReleaseAccelerometer"]


def test_late_failure_of_an_older_claim_is_ignored(sensor):
    s, timers, _seen = sensor
    s.claim()
    s.release()
    s.claim()                                           # rotation_unlocked false -> true quickly
    s.bus.answer(0, timed_out())                        # the first claim's answer, late
    assert timers == []
    s.bus.answer(2)                                     # the second claim is answered
    assert s.bus.methods()[-1] == "Get"


def test_a_new_claim_starts_the_back_off_again(sensor):
    s, timers, _seen = sensor
    s.claim()
    s.bus.answer(0, timed_out())
    fire(timers, 0)
    s.bus.answer(1, timed_out())
    assert timers[-1][0] == 3
    s.release()
    s.claim()
    s.bus.answer(len(s.bus.calls) - 1, timed_out())
    assert timers[-1][0] == 1
