"""kiteshell/wf.py: a connection to the compositor that was cut (its socket
full while the program stood still) opens again and says so to its owner."""
import json
import os
import socket
import struct
import sys
import threading

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
GLib = pytest.importorskip("gi.repository.GLib")
from kiteshell import wf  # noqa: E402


def message(data):
    body = json.dumps(data).encode()
    return struct.pack("<I", len(body)) + body


class Compositor:
    """Answers each watch with "ok"; the test sends and cuts."""

    def __init__(self, path):
        self.path, self.clients, self.asked = path, [], []
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(path)
        self.server.listen(4)
        threading.Thread(target=self.serve, daemon=True).start()        # Watch waits for the answer

    def serve(self):
        while True:
            client, _ = self.server.accept()
            client.sendall(message({"result": "ok"}))
            self.clients.append(client)


def run_until(test, ms=3000):
    context, late = GLib.MainContext.default(), []
    GLib.timeout_add(ms, lambda: late.append(1) and False)
    GLib.timeout_add(20, lambda: not late)           # wakes the loop for what the thread does
    while not test() and not late:
        context.iteration(True)
    late.append(1)
    assert test()


@pytest.fixture
def world(tmp_path, monkeypatch):
    path = str(tmp_path / "wf")
    monkeypatch.setenv("WAYFIRE_SOCKET", path)
    monkeypatch.setattr(wf, "AGAIN_MS", (10, 20, 30))
    return Compositor(path)


def watch(world, again=None):
    events = []
    w = wf.Watch(events.append, ["view-mapped"], again=again)
    assert w.sock is not None
    run_until(lambda: world.clients)
    return w, events


@pytest.mark.parametrize("cut", [lambda c: c.close(), lambda c: c.sendall(b'"event": "view-mapped"}')])
def test_a_cut_connection_opens_again(world, cut):
    looks = []
    w, events = watch(world, lambda: looks.append(1))
    world.clients[0].sendall(message({"event": "one"}))
    run_until(lambda: events)
    cut(world.clients[0])                           # gone, or the rest of a message without its length
    run_until(lambda: len(world.clients) == 2 and looks)
    world.clients[1].sendall(message({"event": "two"}))
    run_until(lambda: len(events) == 2)
    assert [e["event"] for e in events] == ["one", "two"] and looks == [1]
    w.close()


def test_closed_on_purpose_stays_closed(world):
    w, _events = watch(world)
    world.clients[0].close()
    run_until(lambda: w.due)
    w.close()
    assert w.due == 0 and w.sock is None


def test_it_gives_up_when_the_compositor_is_gone(world):
    w, _events = watch(world)
    os.unlink(world.path)
    world.clients[0].close()
    run_until(lambda: w.tries == 3)
    assert w.due == 0
