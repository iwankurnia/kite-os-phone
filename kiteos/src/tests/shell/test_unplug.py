"""Headphones that go pause what plays (kiteshell.unplug): which output counts,
and when it has gone by itself."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
from kiteshell import unplug  # noqa: E402

SPEAKER = {"name": "alsa_output.pci.HiFi__Speaker__sink", "active_port": "[Out] Speaker", "properties": {"device.bus": "pci"},
           "ports": [{"name": "[Out] Speaker", "type": "Speaker", "availability": "availability unknown"}]}
BUDS = {"name": "bluez_output.AA_BB_CC_DD_EE_FF.1", "active_port": "headset-output", "properties": {}, "ports": [
    {"name": "headset-output", "type": "Headset", "availability": "available"}]}
HDMI = {"name": "alsa_output.pci.hdmi", "active_port": "hdmi-output-0", "properties": {"device.bus": "pci"},
        "ports": [{"name": "hdmi-output-0", "type": "HDMI", "availability": "available"}]}
CARDS = {"alsa_card.pci", "bluez_card.AA_BB_CC_DD_EE_FF"}


def jack(availability, active="analog-output-headphones"):
    return {"name": "alsa_output.pci.analog-stereo", "active_port": active, "properties": {"device.bus": "pci"}, "ports": [
        {"name": "analog-output-speaker", "type": "Speaker", "availability": "availability unknown"},
        {"name": "analog-output-headphones", "type": "Headphones", "availability": availability}]}


def test_the_jack():
    before = unplug.output([jack("available")], jack("available")["name"])
    assert before == ("alsa_output.pci.analog-stereo", "analog-output-headphones")
    assert unplug.gone(before, [jack("not available", "analog-output-speaker")], CARDS)
    assert not unplug.gone(before, [jack("available", "analog-output-speaker")], CARDS)         # the person chose the speaker


def test_headphones_that_are_an_output_of_their_own():
    phones = dict(jack("available"), name="alsa_output.pci.HiFi__Headphones__sink")
    before = unplug.output([SPEAKER, phones], phones["name"])
    assert unplug.gone(before, [SPEAKER], CARDS)


def test_bluetooth():
    before = unplug.output([SPEAKER, BUDS], BUDS["name"])
    assert unplug.gone(before, [SPEAKER], {"alsa_card.pci"})
    assert not unplug.gone(before, [SPEAKER], CARDS)            # still there: it changes to its call sound
    assert not unplug.gone(before, [SPEAKER, BUDS], CARDS)      # another output was chosen


def test_speakers_and_screens_do_not_count():
    for sink in (SPEAKER, HDMI, jack("available", "analog-output-speaker")):
        assert unplug.output([sink], sink["name"]) is None
    assert not unplug.gone(None, [], set())


def test_usb():
    usb = {"name": "alsa_output.usb-Dongle", "active_port": None, "properties": {"device.bus": "usb"}, "ports": []}
    before = unplug.output([SPEAKER, usb], usb["name"])
    assert before and unplug.gone(before, [SPEAKER], CARDS) and not unplug.gone(before, [usb], CARDS)


def test_volume_steps_ask_nothing():
    assert not unplug.matters("change", "sink") and not unplug.matters("new", "sink-input")
    assert unplug.matters("change", "card") and unplug.matters("remove", "sink") and unplug.matters("change", "server")


def test_what_pactl_says():
    text = json.dumps([SPEAKER]) + "\x1e41\talsa_card.pci\talsa\n\x1e" + SPEAKER["name"] + "\n"
    assert unplug.read(text) == ([SPEAKER], {"alsa_card.pci"}, SPEAKER["name"])
    for bad in ("", "x\x1e\x1e", None, "{}\x1e\x1e"):
        assert unplug.read(bad) is None


def test_it_pauses_once_and_only_for_a_known_output(monkeypatch):
    paused = []
    monkeypatch.setattr(unplug, "pause_all", lambda: paused.append(1))
    watch = unplug.Watch.__new__(unplug.Watch)
    watch.before, watch.known, watch.settle = None, False, 0
    watch.seen(([SPEAKER, BUDS], CARDS, BUDS["name"]))
    watch.seen(None)
    assert not paused
    watch.seen(([SPEAKER], {"alsa_card.pci"}, SPEAKER["name"]))
    watch.seen(([SPEAKER], {"alsa_card.pci"}, SPEAKER["name"]))
    assert paused == [1]
    watch.seen(([SPEAKER, BUDS], CARDS, BUDS["name"]))
    watch.on_event("gone", "server")                            # the sound server restarts
    watch.seen(([SPEAKER], set(), SPEAKER["name"]))
    assert paused == [1]


def test_the_shell_starts_it():
    with open(os.path.join(os.path.dirname(unplug.__file__), "app.py"), encoding="utf-8") as f:
        assert '"unplug"' in f.read().split("MODULES = ", 1)[1].split(")", 1)[0]


def test_a_card_that_goes_after_its_output(monkeypatch):
    """Headphones out of reach: BlueZ takes the sound away first, the device a second later."""
    paused = []
    monkeypatch.setattr(unplug, "pause_all", lambda: paused.append(1))
    watch = unplug.Watch.__new__(unplug.Watch)
    watch.before, watch.known, watch.leaving = None, False, None
    everything = CARDS | {"x"}
    watch.seen(([SPEAKER, BUDS], everything, BUDS["name"]))
    watch.seen(([SPEAKER], everything, SPEAKER["name"]))
    assert not paused
    watch.seen(([SPEAKER], everything, SPEAKER["name"]))
    watch.seen(([SPEAKER], {"alsa_card.pci"}, SPEAKER["name"]))
    assert paused == [1]
    watch.seen(([SPEAKER], {"alsa_card.pci"}, SPEAKER["name"]))
    assert paused == [1]
    # it only changed to its call sound, and is switched off much later while the speaker plays
    watch.seen(([SPEAKER, BUDS], everything, BUDS["name"]))
    watch.seen(([SPEAKER], everything, SPEAKER["name"]))
    now = unplug.time.monotonic()
    monkeypatch.setattr(unplug.time, "monotonic", lambda: now + 60)
    watch.seen(([SPEAKER], {"alsa_card.pci"}, SPEAKER["name"]))
    assert paused == [1]
    # another output was chosen, then the buds were put away: the speaker goes on
    watch.seen(([SPEAKER, BUDS], everything, BUDS["name"]))
    watch.seen(([SPEAKER, BUDS], everything, SPEAKER["name"]))
    watch.seen(([SPEAKER], everything, SPEAKER["name"]))
    watch.seen(([SPEAKER], {"alsa_card.pci"}, SPEAKER["name"]))
    assert paused == [1]
