"""kiteshell/stickykeys.py: sticky keys' sounds and the Shift-five-times
question, without a screen (the plug-in's events are fed in by hand)."""
import os
import subprocess
import sys
import wave

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
REPO = os.path.join(os.path.dirname(__file__), "..", "..")
sys.path.insert(0, os.path.join(ROOT, "usr", "lib", "kite", "shell"))
from kiteshell import app, stickykeys  # noqa: E402

SOUNDS = os.path.join(ROOT, "usr", "share", "kite", "sounds")
RENDER = os.path.join(REPO, "artwork", "render-sounds.py")


def test_registered_as_a_shell_module():
    assert "stickykeys" in app.MODULES and "stickykeys" not in app.FIRST


def test_events_from_the_plugin():
    assert stickykeys.action_for({"event": "kite-a11y-keys/sound", "sound": "latch"}) == ("sound", "latch")
    assert stickykeys.action_for({"event": "kite-a11y-keys/sound", "sound": "boom"}) is None
    assert stickykeys.action_for({"event": "kite-a11y-keys/shortcut", "ask": "sticky"}) == ("ask", "sticky")
    assert stickykeys.action_for({"event": "kite-a11y-keys/shortcut", "ask": "slow"}) is None
    state = {"event": "kite-a11y-keys/state", "sticky": False, "reason": "two_keys"}
    assert stickykeys.action_for(state) == ("state", state)
    assert stickykeys.action_for({"event": "view-focused"}) is None
    assert stickykeys.action_for(None) is None


def test_every_sound_has_its_file():
    for name in ("latch", "lock", "unlock", "on", "off"):
        path = stickykeys.sound_path(name, SOUNDS)
        assert path and os.path.isfile(path), name
    assert stickykeys.sound_path("on", SOUNDS) == stickykeys.sound_path("lock", SOUNDS)
    assert stickykeys.sound_path("off", SOUNDS) == stickykeys.sound_path("unlock", SOUNDS)
    assert stickykeys.sound_path("nothing", SOUNDS) is None
    assert stickykeys.sound_path("latch", "/nowhere") is None


def test_sounds_are_tiny_ticks():
    for name in sorted(set(stickykeys.SOUND_FILES.values())):
        path = os.path.join(SOUNDS, name)
        assert os.path.getsize(path) < 10 * 1024, name
        with wave.open(path) as w:
            assert w.getnchannels() == 1 and w.getsampwidth() == 2
            assert w.getnframes() / w.getframerate() < 0.2, name


def test_sounds_are_made_by_the_generator(tmp_path):
    subprocess.run([sys.executable, RENDER, str(tmp_path)], check=True, capture_output=True)
    for name in sorted(set(stickykeys.SOUND_FILES.values())):
        with open(os.path.join(SOUNDS, name), "rb") as a, open(tmp_path / name, "rb") as b:
            assert a.read() == b.read(), name


def test_player_prefers_pipewire_then_pulse_then_alsa():
    have = {"pw-play", "paplay", "aplay"}
    pick = lambda path: stickykeys.player(path, which=lambda p: p in have)  # noqa: E731
    assert pick("/s.wav") == ["pw-play", "--media-role=Notification", "/s.wav"]
    have.discard("pw-play")
    assert pick("/s.wav") == ["paplay", "/s.wav"]
    have.discard("paplay")
    assert pick("/s.wav") == ["aplay", "-q", "/s.wav"]
    have.clear()
    assert pick("/s.wav") is None
    assert stickykeys.player(None) is None


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, argv):
        self.calls.append(argv)
        return True


def keys(monkeypatch, which=("pw-play",)):
    monkeypatch.setenv("KITE_SOUNDS", SOUNDS)
    monkeypatch.setenv("KITE_SHELL_CONFIG_BIN", "kite-shell-config")
    monkeypatch.setattr(stickykeys.shutil, "which", lambda p: p in which)
    run = Recorder()
    return stickykeys.StickyKeys(app=None, run=run), run


def test_a_sound_event_plays_its_tick(monkeypatch):
    part, run = keys(monkeypatch)
    part.on_event({"event": "kite-a11y-keys/sound", "sound": "lock"})
    assert run.calls == [["pw-play", "--media-role=Notification", os.path.join(SOUNDS, "sticky-lock.wav")]]


def test_no_player_no_crash(monkeypatch):
    part, run = keys(monkeypatch, which=())
    part.on_event({"event": "kite-a11y-keys/sound", "sound": "latch"})
    assert run.calls == []


def test_the_shortcut_asks_and_the_state_is_kept(monkeypatch):
    part, run = keys(monkeypatch)
    asked = []
    monkeypatch.setattr(part, "ask", lambda: asked.append(True))
    part.on_event({"event": "kite-a11y-keys/shortcut", "ask": "sticky"})
    assert asked == [True] and run.calls == []
    part.on_event({"event": "kite-a11y-keys/state", "sticky": False, "sound": False})
    assert part.state["sound"] is False


def test_yes_turns_sticky_keys_on_and_ticks(monkeypatch):
    part, run = keys(monkeypatch)
    part.state = {"sound": True}
    part.on_yes()
    assert run.calls[0] == ["kite-shell-config", "set", "kite-a11y-keys", "sticky", "true"]
    assert run.calls[1][-1].endswith("sticky-lock.wav")
    part, run = keys(monkeypatch)
    part.state = {"sound": False}
    part.on_yes()
    assert run.calls == [["kite-shell-config", "set", "kite-a11y-keys", "sticky", "true"]]


def test_no_changes_nothing_and_the_link_opens_accessibility(monkeypatch):
    part, run = keys(monkeypatch)
    part.on_no()
    assert run.calls == []
    part.on_settings()
    assert run.calls == [["kite-settings", "accessibility"]]


def test_texts_and_battery():
    text = open(stickykeys.__file__, encoding="utf-8").read()
    assert stickykeys.TITLE == "Turn on sticky keys?"
    assert "Accessibility settings" in stickykeys.LINK
    # no timer while idle: only a short retry after the plug-in list changed
    assert text.count("timeout_add") == 1 and "RETRIES" in text
    assert "kite-dialog" not in text or "sysdialog.Dialog" in text
