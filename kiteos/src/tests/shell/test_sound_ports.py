"""The sound input list hides a port with nothing plugged in (the headset
jack of the Fujitsu ARROWS Tab), unless it was chosen."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kitesettings import pactl, sound  # noqa: E402

SOURCES = (
    "Source #1\n\tState: SUSPENDED\n\tName: alsa_input.platform-skl_hda_dsp_generic.HiFi__Mic1__source\n"
    "\tDescription: Digital Microphone\n\tMute: no\n\tVolume: front-left: 40000 /  61% / -13.00 dB\n"
    "\tProperties:\n\t\tdevice.description = \"Built-in Audio\"\n"
    "\tPorts:\n\t\t[In] Mic1: Microphone (type: Mic, priority: 100)\n\tActive Port: [In] Mic1\n"
    "\n"
    "Source #2\n\tState: SUSPENDED\n\tName: alsa_input.platform-skl_hda_dsp_generic.HiFi__Headset__source\n"
    "\tDescription: Headset Microphone\n\tMute: no\n\tVolume: front-left: 40000 /  61% / -13.00 dB\n"
    "\tProperties:\n\t\tdevice.description = \"Built-in Audio\"\n"
    "\tPorts:\n\t\t[In] Headset: Headset Microphone (type: Headset, priority: 200, "
    "availability group: Headphone Mic, not available)\n"
    "\tActive Port: [In] Headset\n"
    "\n"
    "Source #3\n\tState: RUNNING\n\tName: other\n\tDescription: Plugged mic\n\tMute: no\n"
    "\tPorts:\n\t\tanalog-input-mic: Microphone (type: Mic, priority: 8700, "
    "availability group: Jack, available)\n"
    "\tActive Port: analog-input-mic\n")


def test_port_availability_is_parsed():
    devices = pactl.parse_listing(SOURCES)
    assert [d["ports"][0]["available"] for d in devices] == ["unknown", "no", "yes"]
    assert [pactl.port_unplugged(d) for d in devices] == [False, True, False]


def test_unplugged_input_is_hidden_unless_chosen():
    listed = sound.parse_listing(SOURCES, inputs=True)
    assert [d["unplugged"] for d in listed] == [False, True, False]
    names = [d["name"] for d in sound.visible_inputs(listed, "")]
    assert len(names) == 2 and not any("Headset" in n for n in names)
    headset = next(d["name"] for d in listed if d["unplugged"])
    assert headset in [d["name"] for d in sound.visible_inputs(listed, headset)]
