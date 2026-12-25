"""kiteshell.wf.Line: an order for the compositor is not lost because it is busy."""
import json
import os
import socket
import struct
import sys
import threading
import time

import pytest

SHELL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.normpath(SHELL))
pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

from kiteshell import wf  # noqa: E402


class Compositor(threading.Thread):
    """Reads nothing for BUSY seconds; then as Wayfire: who has hung up is not read."""

    def __init__(self, path, busy):
        super().__init__(daemon=True)
        self.busy, self.done = busy, []
        self.ear = socket.socket(socket.AF_UNIX)
        self.ear.bind(path)
        self.ear.listen(8)
        self.start()

    def run(self):
        time.sleep(self.busy)
        while True:
            peer, _ = self.ear.accept()
            if peer.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) and self.hung_up(peer):
                continue
            threading.Thread(target=self.serve, args=(peer,), daemon=True).start()

    @staticmethod
    def hung_up(peer):
        import select
        poll = select.poll()
        poll.register(peer, select.POLLIN)
        return any(event & select.POLLHUP for _fd, event in poll.poll(0))

    def serve(self, peer):
        stream = peer.makefile("rwb")
        while True:
            head = stream.read(4)
            if len(head) < 4:
                return
            said = json.loads(stream.read(struct.unpack("<I", head)[0]))
            self.done.append(said["method"])
            text = json.dumps({"error": "no"} if said["method"] == "bad" else {"result": "ok", "method": said["method"]}).encode()
            stream.write(struct.pack("<I", len(text)) + text)
            stream.flush()


@pytest.fixture
def busy(tmp_path, monkeypatch):
    monkeypatch.setenv("WAYFIRE_SOCKET", str(tmp_path / "s"))
    return Compositor(str(tmp_path / "s"), .6)


def spin(seconds):
    loop = GLib.MainLoop()
    GLib.timeout_add(int(seconds * 1000), loop.quit)
    loop.run()


def test_a_call_that_gives_up_is_lost_and_an_order_is_not(busy):
    with pytest.raises(wf.Error):
        wf.call("kite-mobile/home", timeout=.2)
    said = []
    line = wf.Line(said.append)
    began = time.monotonic()
    assert line.order("one") and line.order("bad") and line.order("two")
    assert time.monotonic() - began < .2, "it waited"
    spin(1)
    assert busy.done == ["one", "bad", "two"]
    assert said == ["bad: no"] and not line.waits
    line.close()


def test_an_answer_that_takes_too_long_does_not_get_mixed_up_with_the_next(busy):
    line = wf.Line()
    assert line.ask("first", timeout=.1) is None
    assert line.ask("second", timeout=2) == {"result": "ok", "method": "second"}
    assert busy.done == ["first", "second"]
    line.close()


def test_without_a_compositor(tmp_path, monkeypatch):
    monkeypatch.setenv("WAYFIRE_SOCKET", str(tmp_path / "none"))
    line = wf.Line()
    assert line.order("x") is False and line.ask("x") is None
