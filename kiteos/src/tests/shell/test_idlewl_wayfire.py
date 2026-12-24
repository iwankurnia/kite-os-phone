"""kite-powerd's Wayland side (kiteshell/idlewl.py) against a real Wayfire,
headless and private: "idle" after the time asked, "back" on input, nothing
while the idle inhibitor is held, and again after it goes. Skipped where
Wayfire or a render node is missing (the CI container)."""
import glob
import os
import select
import shutil
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)

RENDER = sorted(glob.glob("/dev/dri/renderD*"))
pytestmark = pytest.mark.skipif(not shutil.which("wayfire") or not RENDER, reason="needs wayfire and a render node")


@pytest.fixture
def compositor(tmp_path, monkeypatch):
    runtime = tmp_path / "rt"
    runtime.mkdir(mode=0o700)
    (tmp_path / "wayfire.ini").write_text("[core]\nplugins = ipc stipc\n[idle]\ndpms_timeout = -1\n")
    sock = tmp_path / "wf.sock"
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(runtime),
           # its own IPC socket: the default path is shared with a running desktop's
           "_WAYFIRE_SOCKET": str(sock), "WLR_BACKENDS": "headless", "WLR_RENDERER": "pixman",
           "WLR_LIBINPUT_NO_DEVICES": "1", "WLR_RENDER_DRM_DEVICE": RENDER[0]}
    proc = subprocess.Popen(["wayfire", "-c", str(tmp_path / "wayfire.ini")], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    display = None
    for _ in range(100):
        names = [n for n in os.listdir(str(runtime)) if n.startswith("wayland-") and not n.endswith(".lock")]
        if names and sock.exists():
            display = names[0]
            break
        time.sleep(0.1)
    if display is None:
        proc.kill()
        pytest.skip("the headless compositor did not start")
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setenv("WAYLAND_DISPLAY", display)
    monkeypatch.setenv("WAYFIRE_SOCKET", str(sock))
    try:
        yield proc
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_idle_back_and_the_inhibitor(compositor):
    from kiteshell import idlewl, wf
    events = []
    client = idlewl.IdleClient(lambda t: events.append(("idled", t)), lambda: events.append(("resumed",)))
    assert client.connect(), client.error
    assert client.manager and client.compositor

    def pump(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            ready, _, _ = select.select([client.fd()], [], [], max(0, end - time.monotonic()))
            if ready:
                assert client.dispatch(), client.error

    try:
        client.watch(1)
        pump(2.5)
        assert events == [("idled", 1)]
        wf.call("stipc/move_cursor", {"x": 10, "y": 10})
        pump(0.5)
        assert events[-1] == ("resumed",)
        del events[:]
        assert client.inhibit(True)
        pump(2.5)
        assert events == []                                   # held: never idle
        assert client.inhibit(False)
        pump(2.5)
        assert events == [("idled", 1)]
        del events[:]
        client.watch(None)
        pump(1.5)
        assert events == []
    finally:
        client.close()
    assert compositor.poll() is None                          # the compositor took it all
