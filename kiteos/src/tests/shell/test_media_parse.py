"""Volume and brightness (work package B): pactl printouts, steps, the
backlight in a fake /sys (KITE_BACKLIGHT_DIR), and the OSD's view. No
sound server and no screen needed."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import media  # noqa: E402

VOLUME = ("Volume: front-left: 26214 /  40% / -23.88 dB,   front-right: 28180 /  43% / -21.99 dB\n"
          "        balance 0.08\n")


def test_parse_volume_takes_the_loudest_channel():
    assert media.parse_volume(VOLUME) == 43
    assert media.parse_volume("Volume: mono: 65536 / 100% / 0.00 dB") == 100
    assert media.parse_volume("Volume: front-left: 98304 / 150% / 10.57 dB") == 150
    assert media.parse_volume("") is None
    assert media.parse_volume("Connection failure: Connection refused") is None


def test_parse_mute():
    assert media.parse_mute("Mute: yes") is True
    assert media.parse_mute("Mute: no\n") is False
    assert media.parse_mute("nothing") is None


def test_parse_state():
    text = VOLUME + "\x1e" + "Mute: no\n" + "\x1e" + "Mute: yes\n"
    assert media.parse_state(text) == {"percent": 43, "muted": False, "mic_muted": True}
    over = "Volume: mono: 1 / 150% / 1 dB\x1eMute: yes\x1e"
    assert media.parse_state(over) == {"percent": 100, "muted": True, "mic_muted": False}
    assert media.parse_state("") is None
    assert media.parse_state("\x1eMute: no\x1eMute: no") is None     # no sink: unavailable


def test_events():
    assert media.parse_event("Event 'change' on sink #53") == ("change", "sink")
    assert media.parse_event("Event 'new' on sink-input #7") == ("new", "sink-input")
    assert media.parse_event("garbage") is None
    assert media.event_matters("Event 'change' on sink #53")
    assert media.event_matters("Event 'change' on source #2")
    assert media.event_matters("Event 'change' on server #-1")
    assert not media.event_matters("Event 'change' on sink-input #9")
    assert not media.event_matters("Event 'new' on client #70")


@pytest.mark.parametrize("percent,delta,want", [
    (43, 5, 45), (45, 5, 50), (43, -5, 40), (40, -5, 35), (98, 5, 100), (100, 5, 100),
    (3, -5, 0), (0, -5, 0), (0, 5, 5),
    (43, 2, 44), (44, 2, 46), (43, -2, 42), (99, 2, 100), (1, -2, 0),
])
def test_stepped(percent, delta, want):
    assert media.stepped(percent, delta) == want


def test_clamp():
    assert media.clamp(150) == 100 and media.clamp(-3) == 0
    assert media.clamp("42.6") == 43 and media.clamp(None) == 0


def test_backlight_maths():
    assert media.to_percent(430, 1000) == 43
    assert media.to_percent(5, 0) == 0
    assert media.to_raw(50, 1000) == 500
    assert media.to_raw(0, 1000) == 1                # never fully dark
    assert media.to_raw(100, 937) == 937


def test_pick_backlight():
    assert media.pick_backlight([("acpi_video0", "firmware"), ("intel_backlight", "raw")]) == "acpi_video0"
    assert media.pick_backlight([("b", "raw"), ("a", "raw")]) == "a"
    assert media.pick_backlight([("x", "platform"), ("y", "odd")]) == "x"
    assert media.pick_backlight([]) is None


def make_backlight(root, name, top, now, kind="raw"):
    d = root / name
    d.mkdir(parents=True)
    (d / "max_brightness").write_text("%d\n" % top)
    (d / "brightness").write_text("%d\n" % now)
    (d / "type").write_text(kind + "\n")
    return d


def test_find_backlight(tmp_path):
    assert media.find_backlight(str(tmp_path / "missing")) == (None, 0)
    make_backlight(tmp_path, "intel_backlight", 1000, 430)
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "max_brightness").write_text("0\n")
    assert media.find_backlight(str(tmp_path)) == (str(tmp_path / "intel_backlight"), 1000)


def test_brightness_object(tmp_path, monkeypatch):
    d = make_backlight(tmp_path, "intel_backlight", 1000, 430)
    monkeypatch.setenv("KITE_BACKLIGHT_DIR", str(tmp_path))
    light = media.Brightness()
    assert light.available and light.percent == 43
    seen = []
    handler = light.connect("changed", lambda obj: seen.append(obj.percent))
    light.step(5)
    assert (d / "brightness").read_text().strip() == "450" and light.percent == 45
    for _ in range(20):
        light.step(-5)
    assert light.percent == 5                      # down stops at one step
    light.set_percent(80)
    assert (d / "brightness").read_text().strip() == "800"
    assert seen[:1] == [45] and seen[-1] == 80
    light.disconnect(handler)
    assert light._monitors == []                   # nobody listens: no file monitor


@pytest.mark.parametrize("top", [7, 10, 15, 20, 93, 100, 255])
def test_brightness_key_always_moves(tmp_path, monkeypatch, top):
    """A step smaller than one level of the backlight still moves it by one."""
    d = make_backlight(tmp_path, "intel_backlight", top, 1)
    monkeypatch.setenv("KITE_BACKLIGHT_DIR", str(tmp_path))
    light = media.Brightness()

    def raw():
        return int((d / "brightness").read_text())
    for delta, end in ((2, top), (-2, max(1, media.to_raw(2, top)))):
        for _ in range(top + 60):
            before = raw()
            if before == end:
                break
            light.step(delta)
            assert (raw() - before) * delta > 0, (top, before, delta)
        assert raw() == end
        light.step(delta)                          # at the end: stays there
        assert raw() == end


def test_brightness_without_backlight(tmp_path, monkeypatch):
    monkeypatch.setenv("KITE_BACKLIGHT_DIR", str(tmp_path))
    light = media.Brightness()
    assert not light.available
    light.step(5)                                  # nothing to do, nothing breaks
    assert not light.available


def test_volume_without_pactl(monkeypatch):
    monkeypatch.setattr(media.shutil, "which", lambda name: None)
    vol = media.Volume()
    assert not vol.available
    vol.step(5)
    vol.toggle_mute()
    vol.toggle_mic_mute()
    handler = vol.connect("changed", lambda *_: None)
    assert vol._sub is None                        # no pactl subscribe without pactl
    vol.disconnect(handler)


# ------------------------------------------------------------------- OSD --
def test_osd_view():
    pytest.importorskip("gi")
    from kiteshell import osd
    assert osd.view("volume", True, 43, False, False) == {
        "icon": "audio-volume-medium-symbolic", "fraction": 0.43, "text": "43", "dim": False}
    assert osd.view("volume", True, 80, True, False)["icon"] == "audio-volume-muted-symbolic"
    assert osd.view("volume", True, 80, True, False)["dim"] is True
    assert osd.view("volume", False, 0, False, False)["text"] == "No sound device"
    assert osd.view("mic", True, 50, False, True)["text"] == "Microphone off"
    assert osd.view("brightness", False, 0, False, False) is None
    assert osd.view("brightness", True, 70, False, False)["icon"] == "display-brightness-symbolic"
    assert osd.volume_icon(10, False) == "audio-volume-low-symbolic"
    assert osd.volume_icon(90, False) == "audio-volume-high-symbolic"
    assert set(osd.ACTIONS) == {"volume-up", "volume-down", "volume-mute", "mic-mute",
                                "brightness-up", "brightness-down"}
    assert osd.ACTIONS["volume-up"][1] == osd.ACTIONS["brightness-up"][1] == 2
    assert osd.ACTIONS["volume-down"][1] == osd.ACTIONS["brightness-down"][1] == -2


def test_brightness_logind_first_then_file(tmp_path, monkeypatch):
    """Owner's tablet, 2026-12-04: intel_backlight was root:root 0644, a plain
    write failed and the value snapped back. logind is the main path now."""
    d = make_backlight(tmp_path, "intel_backlight", 1000, 430)
    monkeypatch.setenv("KITE_BACKLIGHT_DIR", str(tmp_path))
    light = media.Brightness()
    calls = []
    monkeypatch.setattr(media.Brightness, "_use_logind", staticmethod(lambda: True))

    def fake(name, raw, done):
        calls.append((name, raw))
        done(None)
    monkeypatch.setattr(media.Brightness, "_logind_set", staticmethod(fake))
    light.step(5)
    assert calls == [("intel_backlight", 450)] and light.percent == 45
    assert (d / "brightness").read_text().strip() == "430"      # the file is logind's to change


def test_brightness_logind_refused_falls_back_and_logs(tmp_path, monkeypatch, capsys):
    d = make_backlight(tmp_path, "intel_backlight", 1000, 430)
    monkeypatch.setenv("KITE_BACKLIGHT_DIR", str(tmp_path))
    light = media.Brightness()
    monkeypatch.setattr(media.Brightness, "_use_logind", staticmethod(lambda: True))
    monkeypatch.setattr(media.Brightness, "_logind_set", staticmethod(lambda n, r, done: done("no session")))
    light.step(5)                                   # logind refuses, the file is writable here
    assert (d / "brightness").read_text().strip() == "450" and light.percent == 45
    # neither works: the log says why, and the real value is shown again
    light._tool = None
    monkeypatch.setattr(media.os, "access", lambda *a: False)
    light.step(5)
    out = capsys.readouterr().out
    assert "could not set 500" in out and "no session" in out
    assert light.percent == 45


BOTH = "Volume: front-left: 39322 /  60% / -13.31 dB,   front-right: 19661 /  30% / -31.37 dB\n        balance -0.50\n\x1eMute: yes\n\x1eMute: no\n"


def test_the_balance_stays_and_louder_is_heard(monkeypatch):
    if media.GLib is None:
        return
    ran, volume = [], media.Volume.__new__(media.Volume)
    media._Level.__init__(volume)
    volume._sub, volume._fresh, volume._channels, volume._balance = object(), True, [], 0.0
    monkeypatch.setattr(volume, "_run", lambda *args: ran.append(args) or True)
    volume._take(BOTH)
    assert (volume.percent, volume.muted) == (60, True)
    volume._set(50)
    assert ran == [("set-sink-volume", "@DEFAULT_SINK@", "50%", "25%")]             # quieter: stays silent
    volume._set(80)
    assert ran[1:] == [("set-sink-volume", "@DEFAULT_SINK@", "80%", "40%"), ("set-sink-mute", "@DEFAULT_SINK@", "0")] and not volume.muted
    volume._take(BOTH.replace("60%", " 0%").replace("30%", " 0%"))                 # silent: both sides say 0
    del ran[:]
    volume._set(10)
    assert ran[0][2:] == ("10%", "5%")
    volume._take("Volume: mono: 1 / 40% / 0 dB\n\x1eMute: no\n\x1eMute: no")
    volume._balance = 0.0
    volume._set(45)
    assert ran[-1][2:] == ("45%",)
