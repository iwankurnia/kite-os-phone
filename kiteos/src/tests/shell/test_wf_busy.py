"""A compositor that is there and has no time to answer is not one without the plug-in: the phone's shell went without its
gestures, and its power button without a shell, until the next sign-in (26 December 2026)."""
import json
import os
import socket
import struct
import sys
import threading
import time

import pytest

pytest.importorskip("gi")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
from gi.repository import GLib  # noqa: E402
from kiteshell import power, wf  # noqa: E402


class Compositor:
    """Hears everything, and answers once wake() is called."""
    def __init__(self, path, methods=("kite-hang/watch",)):
        self.busy, self.methods, self.asked, self.left = True, list(methods), [], []
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(path)
        self.server.listen(16)
        self.kept = []
        threading.Thread(target=self.serve, daemon=True).start()

    def wake(self):
        """It goes on, with what was asked meanwhile."""
        self.busy = False
        for sock, method in self.left:
            try:
                self.answer(sock, method)
            except OSError:
                pass
        self.left = []

    def answer(self, sock, method):
        text = json.dumps({"methods": self.methods} if method == "list-methods" else {"result": "ok"}).encode()
        sock.sendall(struct.pack("<I", len(text)) + text)

    def serve(self):
        while True:
            try:
                sock, _ = self.server.accept()
            except OSError:
                return
            self.kept.append(sock)
            size, = struct.unpack("<I", sock.recv(4))
            method = json.loads(sock.recv(size))["method"]
            self.asked.append(method)
            if self.busy:
                self.left.append((sock, method))
            else:
                self.answer(sock, method)


@pytest.fixture
def compositor(tmp_path, monkeypatch):
    path = str(tmp_path / "wf.sock")
    monkeypatch.setenv("WAYFIRE_SOCKET", path)
    monkeypatch.setenv("_WAYFIRE_SOCKET", path)
    made = Compositor(path)
    yield made
    made.server.close()


def spin(true, seconds=8):
    end, context = time.monotonic() + seconds, GLib.MainContext.default()
    while not true() and time.monotonic() < end:
        context.iteration(False)
        time.sleep(.01)
    return true()


def test_busy_is_no_no(compositor, monkeypatch):
    monkeypatch.setattr(wf, "_patience", 3.0)
    waking = threading.Timer(0.5, compositor.wake)
    waking.start()
    assert wf.methods() == {"kite-hang/watch"}               # it stood still as the shell began, and is waited for
    waking.join()                                            # (it still answers what is left, the next question too)
    compositor.busy = True
    monkeypatch.setattr(wf, "_patience", 0.0)
    with pytest.raises(wf.Busy):
        wf.call("list-methods", timeout=.2)


def test_nobody_has_to_wait_for_a_busy_one(compositor):
    """A phone's shell shows Home meanwhile (knows, when_known)."""
    assert wf.knows("kite-hang/watch", timeout=.2) is None
    heard = []
    wf.when_known("kite-hang/watch", heard.append, patience=.2)
    assert not spin(lambda: heard, .6)
    compositor.wake()
    assert spin(lambda: heard) and heard == [True]
    assert wf.knows("kite-hang/watch") is True and wf.knows("kite-other/watch") is False


def test_the_patience_is_spent_once(compositor, monkeypatch):
    """A compositor that has gone for good must not hold up each part of the shell in turn."""
    monkeypatch.setattr(wf, "_patience", 0.4)
    asked = []

    def slow(_method, data=None, timeout=2.0):
        asked.append(round(timeout, 1))
        real(timeout / 10)
        raise wf.Busy("")
    real, now = time.sleep, time.monotonic
    monkeypatch.setattr(wf.time, "monotonic", lambda: now() * 10)     # ten times as fast
    monkeypatch.setattr(wf, "call", slow)
    assert wf.methods() == wf.methods() == wf.methods() == set()
    assert asked[0] == 2.4 and asked[1:] == [2.0, 2.0]


def test_none_there(tmp_path, monkeypatch):
    monkeypatch.setenv("WAYFIRE_SOCKET", str(tmp_path / "nobody"))
    began = time.monotonic()
    assert wf.methods() == set() and time.monotonic() - began < 1


def test_the_power_key_is_taken_when_there_is_time(compositor, monkeypatch):
    monkeypatch.setattr(power.PowerButton, "AGAIN_S", 1)
    monkeypatch.setattr(power.PowerButton, "inhibit", lambda self: held.append(True))
    monkeypatch.setattr(power.PowerButton, "release", lambda self: held.append(False))
    held = []
    button = power.PowerButton(None)
    button.take_key()
    assert button.keys is None and not held
    compositor.busy = False
    assert spin(lambda: held == [True], 12) and button.keys.plugin
    compositor.kept[-1].close()                 # cut off
    assert spin(lambda: held == [True, False, True])
    button.keys.on_closed = None
    button.keys.close()


def test_a_full_queue_is_busy_too(tmp_path, monkeypatch):
    path = str(tmp_path / "wf.sock")
    monkeypatch.setenv("WAYFIRE_SOCKET", path)
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    server.listen(0)
    waiting = []
    for _i in range(8):                         # nobody takes them in: from some on the next is refused at once
        one = socket.socket(socket.AF_UNIX)
        one.setblocking(False)
        waiting.append(one)
        try:
            one.connect(path)
        except BlockingIOError:
            break
    else:
        pytest.skip("this system lets everybody wait")
    began = time.monotonic()
    with pytest.raises(wf.Busy):
        wf.call("list-methods", timeout=.3)
    assert time.monotonic() - began < 1
    for one in waiting + [server]:
        one.close()
