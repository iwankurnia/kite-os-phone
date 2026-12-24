"""Event feedback through feedbackd, where a computer has it
(kiteshell/feedback.py) and the KiteOS events handed to it. feedbackd is
never reached: a stand-in bus answers the two questions to the bus itself
and writes down every TriggerFeedback; the screenshot script runs with
stand-in programs in tmp_path."""
import os
import stat
import subprocess
import sys
import time

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
SHELL = os.path.join(ROOT, "shell")
APPS = os.path.join(ROOT, "apps")
sys.path.insert(0, SHELL)

gi = pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

from kiteshell import feedback  # noqa: E402


class Bus:
    """A stand-in Gio.DBusConnection: OWNED / ACTIVATABLE answer the bus's
    own questions; FAIL makes them fail."""

    def __init__(self, owned=False, activatable=False, fail=False):
        self.owned, self.activatable, self.fail = owned, activatable, fail
        self.sync_calls, self.calls = [], []

    def call_sync(self, name, path, iface, method, params, reply, flags, timeout, cancel):
        self.sync_calls.append(method)
        assert name == "org.freedesktop.DBus" and timeout == feedback.CHECK_MS
        if self.fail:
            raise GLib.Error("org.freedesktop.DBus.Error.NoReply")
        if method == "NameHasOwner":
            assert params.unpack() == ("org.sigxcpu.Feedback",)
            return GLib.Variant("(b)", (self.owned,))
        names = ["org.freedesktop.DBus"] + (["org.sigxcpu.Feedback"] if self.activatable else [])
        return GLib.Variant("(as)", (names,))

    def call(self, name, path, iface, method, params, reply, flags, timeout, cancel, callback):
        self.calls.append((name, path, iface, method, params.unpack() if params is not None else None))


def test_without_feedbackd_asked_once_then_nothing():
    bus = Bus()
    fb = feedback.Feedback(bus)
    for _ in range(50):
        assert fb.trigger("key-pressed", profile="quiet") is False
    assert bus.sync_calls == ["NameHasOwner", "ListActivatableNames"]     # once for the process
    assert bus.calls == []


def test_a_bus_that_fails_counts_as_no_feedbackd():
    bus = Bus(fail=True)
    fb = feedback.Feedback(bus)
    assert fb.trigger("camera-shutter") is False and fb.trigger("camera-shutter") is False
    assert bus.sync_calls == ["NameHasOwner"] and bus.calls == []


def test_running_feedbackd_gets_the_event_with_its_hints():
    bus = Bus(owned=True)
    fb = feedback.Feedback(bus, "org.kiteos.Clock")
    assert fb.trigger("alarm-clock-elapsed", profile="quiet", important=True, timeout=300) is True
    name, path, iface, method, args = bus.calls[0]
    assert (name, path, iface, method) == ("org.sigxcpu.Feedback", "/org/sigxcpu/Feedback",
                                           "org.sigxcpu.Feedback", "TriggerFeedback")
    assert args == ("org.kiteos.Clock", "alarm-clock-elapsed", {"profile": "quiet", "important": True}, 300)
    assert bus.sync_calls == ["NameHasOwner"]
    fb.end(7)
    assert bus.calls[-1][3] == "EndFeedback" and bus.calls[-1][4] == (7,)


def test_feedbackd_that_starts_on_demand_counts():
    bus = Bus(activatable=True)
    fb = feedback.Feedback(bus)
    assert fb.trigger("screen-capture") is True
    assert bus.calls[0][4] == ("org.kiteos.Shell", "screen-capture", {}, feedback.ONCE)


def test_no_event_no_call_and_end_without_feedbackd_is_quiet():
    bus = Bus(owned=True)
    fb = feedback.Feedback(bus)
    assert fb.trigger("") is False and bus.sync_calls == []
    feedback.Feedback(Bus()).end(3)                     # never asked, nothing there: no call, no error


def test_hints():
    assert feedback.hints_for() == {}
    assert feedback.hints_for("quiet", True, "/usr/share/kite/sounds/osk-key.wav") == {
        "profile": "quiet", "important": True, "sound-file": "/usr/share/kite/sounds/osk-key.wav"}


def test_no_session_bus_is_never_started(monkeypatch, tmp_path):
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))           # no "bus" socket there
    assert feedback.session_bus() is None
    fb = feedback.Feedback()
    assert fb.trigger("key-pressed") is False and fb.there is False


def test_the_module_function_never_raises(monkeypatch):
    class Broken:
        def trigger(self, *a, **k):
            raise RuntimeError("boom")
    monkeypatch.setattr(feedback, "default", lambda app_id=feedback.APP_ID: Broken())
    assert feedback.trigger("key-pressed") is False


# ------------------------------------------------------------ the events --
def test_notifications_that_come_up_give_the_generic_event():
    from kiteshell import notify

    class N:
        def __init__(self, app):
            self.app = app
    for what in ("shown", "queued", "summarised"):
        assert notify.feedback_event(what, N("Thunderbird")) == "notification-new-generic"
    for what in ("silent", "replaced"):                 # Do not disturb, quiet, a card changed in place
        assert notify.feedback_event(what, N("Thunderbird")) is None
    for own in ("Battery", "Clock", "Screenshot"):       # they give their own event
        assert notify.feedback_event("shown", N(own)) is None
    text = open(notify.__file__, encoding="utf-8").read()
    assert "feedback.trigger(event)" in text


def test_battery_warnings_events():
    from kiteshell import battery
    assert battery.FEEDBACK_EVENTS == {"low": "battery-caution", "critical": "battery-low"}
    assert "feedback.trigger(FEEDBACK_EVENTS[kind])" in open(battery.__file__, encoding="utf-8").read()


def test_camera_and_screenshot_app_events():
    camera = open(os.path.join(APPS, "kite-camera"), encoding="utf-8").read()
    assert 'feedback.trigger("camera-shutter", app_id="org.kiteos.Camera")' in camera
    assert "shutter_feedback()" in camera[camera.index("def take_photo"):]
    shot = open(os.path.join(APPS, "kite-screenshot-app"), encoding="utf-8").read()
    assert 'feedback.trigger("screen-capture", app_id="org.kiteos.Screenshot")' in shot
    assert "capture_feedback()" in shot[shot.index("def _taken"):]


def test_sticky_keys_keep_their_own_sound():
    text = open(os.path.join(SHELL, "kiteshell", "stickykeys.py"), encoding="utf-8").read()
    assert "feedback" not in text                       # an accessibility signal: never silenced by a profile


def _script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


@pytest.mark.parametrize("installed", [True, False])
def test_print_screen_asks_feedbackd_only_when_installed(tmp_path, installed):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "gdbus.log"
    _script(bin_dir / "grim", 'for a; do f=$a; done; : > "$f"\n')
    _script(bin_dir / "gdbus", 'echo "$*" >> "%s"\n' % log)
    service = tmp_path / "org.sigxcpu.Feedback.service"
    if installed:
        service.write_text("[D-BUS Service]\nName=org.sigxcpu.Feedback\n")
    home = tmp_path / "home"
    home.mkdir()
    env = {"PATH": "%s:/usr/bin:/bin" % bin_dir, "HOME": str(home), "XDG_PICTURES_DIR": str(home / "Pictures"),
           "KITE_FEEDBACK_SERVICE": str(service)}
    p = subprocess.run(["sh", os.path.join(SHELL, "kite-screenshot")], env=env, capture_output=True, text=True,
                       timeout=20)
    assert p.returncode == 0, p.stderr
    for _ in range(40):                                 # the feedbackd call runs beside the script
        lines = log.read_text().splitlines() if log.exists() else []
        if not installed or any("Feedback" in line for line in lines):
            break
        time.sleep(0.05)
    asked = [line for line in lines if "org.sigxcpu.Feedback" in line]
    if installed:
        assert len(asked) == 1 and "TriggerFeedback org.kiteos.Screenshot screen-capture @a{sv} {} int32 -1" \
            in asked[0]
    else:
        assert asked == []
    assert any("Notifications.Notify" in line for line in lines)      # the notice as before
