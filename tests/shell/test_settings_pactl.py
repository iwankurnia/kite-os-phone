"""Settings and quick settings: sound devices from pactl's plain listing
(kitesettings.pactl), which keeps non-ASCII names that `pactl -f json`
turns into "(null)" (audit A4-2)."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                "usr", "lib", "kite", "shell"))
from kitesettings import pactl, sound  # noqa: E402

LISTING = """Sink #50
\tState: SUSPENDED
\tName: alsa_output.pci.hdmi-stereo
\tDescription: Tiger Lake-LP Smart Sound Technology Audio Controller HDMI / DisplayPort 3 Output
\tDriver: PipeWire
\tSample Specification: float32le 2ch 48000Hz
\tChannel Map: front-left,front-right
\tOwner Module: 4294967295
\tMute: no
\tVolume: front-left: 32768 /  50% / -18.06 dB,   front-right: 45875 /  70% / -9.29 dB
\t        balance 0.00
\tBase Volume: 65536 / 100% / 0.00 dB
\tMonitor Source: alsa_output.pci.hdmi-stereo.monitor
\tLatency: 0 usec, configured 0 usec
\tFlags: HARDWARE DECIBEL_VOLUME LATENCY
\tProperties:
\t\tdevice.description = "Tiger Lake-LP Smart Sound Technology Audio Controller HDMI / DisplayPort 3 Output"
\t\tdevice.icon_name = "video-display"
\t\tnode.name = "alsa_output.pci.hdmi-stereo"
\tPorts:
\t\thdmi-output-0: HDMI / DisplayPort (type: HDMI, priority: 5900, available)
\tActive Port: hdmi-output-0
\tFormats:
\t\tpcm

Sink #64
\tState: RUNNING
\tName: de
\tDescription: Lautsprecher_des_Kopfhörerverstärkers
\tMute: yes
\tVolume: mono: 65536 / 100% / 0.00 dB
\tProperties:
\t\tdevice.description = "Lautsprecher_des_Kopfhörerverstärkers"

Sink #71
\tName: zh
\tDescription: 内置扬声器
\tMute: no
\tVolume: front-left: 19661 /  30% / -31.37 dB,   front-right: 19661 /  30% / -31.37 dB
\tProperties:
\t\tdevice.description = "内置扬声器"

Sink #78
\tName: bluez_output.AA_BB
\tDescription: (null)
\tMute: no
\tVolume: front-left: 65536 / 100% / 0.00 dB
\tProperties:
\t\tdevice.description = "Iwan’s \\"AirPods\\" Pro"
"""

SOURCES = """Source #51
\tName: alsa_output.pci.hdmi-stereo.monitor
\tDescription: Monitor of HDMI
\tMute: no
\tVolume: front-left: 65536 / 100% / 0.00 dB
\tProperties:
\t\tdevice.class = "monitor"

Source #52
\tName: alsa_input.pci.mic
\tDescription: Mikrofon (eingebaut)
\tMute: no
\tVolume: front-left: 40000 /  61% / -12.94 dB
\tProperties:
\t\tdevice.class = "sound"
"""


def test_names_kept_whatever_the_script():
    devices = pactl.parse_listing(LISTING)
    assert [d["description"] for d in devices] == [
        "Tiger Lake-LP Smart Sound Technology Audio Controller HDMI / DisplayPort 3 Output",
        "Lautsprecher_des_Kopfhörerverstärkers", "内置扬声器", "Iwan’s \"AirPods\" Pro"]
    assert "(null)" not in json.dumps(devices, ensure_ascii=False)


def test_volume_mute_and_properties():
    hdmi, de, zh, bt = pactl.parse_listing(LISTING)
    assert hdmi["percent"] == 60 and not hdmi["mute"]          # 50 and 70: the average, not Base Volume
    assert de["mute"] and de["percent"] == 100
    assert zh["percent"] == 30
    assert hdmi["properties"]["device.icon_name"] == "video-display"
    assert hdmi["index"] == 50 and bt["name"] == "bluez_output.AA_BB"


def test_bytes_with_a_broken_byte_never_raise():
    raw = LISTING.encode("utf-8").replace("内置".encode("utf-8"), b"\xff\xfe")
    devices = pactl.parse_listing(raw)
    assert len(devices) == 4 and devices[2]["description"].endswith("扬声器")


def test_falls_back_to_the_name():
    devices = pactl.parse_listing("Sink #1\n\tName: odd\n\tDescription: (null)\n")
    assert devices[0]["description"] == "odd"
    assert pactl.parse_listing("") == [] and pactl.parse_listing(None) == []
    assert pactl.parse_listing("Sink #2\n\tDescription: no name\n") == []


def test_sources_leave_monitors_out():
    mics = sound.parse_listing(SOURCES, inputs=True)
    assert [m["name"] for m in mics] == ["alsa_input.pci.mic"]
    shown = {key: mics[0][key] for key in ("name", "description", "percent", "muted")}
    assert shown == {"name": "alsa_input.pci.mic", "description": "Mikrofon (eingebaut)",
                     "percent": 61, "muted": False}
    # the channels behind it (for the balance), centred
    assert mics[0]["channels"] and mics[0]["balance"] == 0.0
    assert len(sound.parse_listing(SOURCES)) == 2


def test_json_null_never_shown():
    """The old JSON path (kept for callers) shows the device's own name, not "(null)"."""
    text = json.dumps([{"name": "de", "description": "(null)", "properties": {"device.description": "(null)"},
                        "volume": {}, "mute": False}])
    assert sound.parse_devices(text)[0]["description"] == "de"


def test_environment_is_untranslated():
    assert pactl.env()["LC_ALL"] == "C"


# The speaker enhancement's filter (kite-speaker, 2.0.8), as pactl lists it.
FILTER_SINKS = """Sink #6305
\tState: RUNNING
\tName: kite.speaker.input
\tDescription: Speaker enhancement
\tMute: no
\tVolume: front-left: 65536 / 100% / 0.00 dB,   front-right: 65536 / 100% / 0.00 dB
\tProperties:
\t\tnode.name = "kite.speaker.input"
\t\tmedia.class = "Audio/Sink"
\t\tfilter.smart = "true"
\t\tfilter.smart.name = "kite-speaker"

Sink #71
\tName: alsa_output.speaker
\tDescription: Speaker
\tMute: no
\tVolume: front-left: 19661 /  30% / -31.37 dB,   front-right: 19661 /  30% / -31.37 dB
\tProperties:
\t\tdevice.description = "Speaker"
"""

FILTER_STREAMS = """Sink Input #6306
\tDriver: PipeWire
\tSink: 71
\tCorked: yes
\tMute: no
\tVolume: front-left: 65536 / 100% / 0.00 dB,   front-right: 65536 / 100% / 0.00 dB
\tProperties:
\t\tnode.name = "kite.speaker.output"
\t\tmedia.class = "Stream/Output/Audio"

Sink Input #6400
\tDriver: PipeWire
\tSink: 6305
\tCorked: no
\tMute: no
\tVolume: front-left: 65536 / 100% / 0.00 dB,   front-right: 65536 / 100% / 0.00 dB
\tProperties:
\t\tapplication.name = "Firefox"
\t\tnode.name = "Firefox"
"""


def test_speaker_enhancement_is_not_a_device_or_an_app():
    names = [d["name"] for d in pactl.parse_listing(FILTER_SINKS)]
    assert names == ["alsa_output.speaker"]
    assert pactl.parse_listing(FILTER_SINKS.replace("Sink #6305", "Source #6305")
                               .replace("kite.speaker.input", "kite.speaker.input.monitor"))[0]["name"] \
        == "alsa_output.speaker"
    assert [s["app"] for s in pactl.parse_streams(FILTER_STREAMS)] == ["Firefox"]


def test_quick_settings_outputs_skip_the_filter():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                    "usr", "lib", "kite", "shell"))
    from kiteshell import quick
    assert [s["name"] for s in quick.parse_sinks(FILTER_SINKS, "alsa_output.speaker")] == ["alsa_output.speaker"]
