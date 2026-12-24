"""Microphone noise reduction (kite-mic): finding the built-in microphone,
the PipeWire config, the switch and the service. pactl output is data."""
import importlib.machinery
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, "..", "..", "packages", "kite-shell")
SCRIPT = os.path.join(PKG, "usr", "lib", "kite", "shell", "kite-mic")

loader = importlib.machinery.SourceFileLoader("kite_mic", SCRIPT)
spec = importlib.util.spec_from_loader("kite_mic", loader)
km = importlib.util.module_from_spec(spec)
loader.exec_module(km)

DMIC = "alsa_input.pci-0000_00_1f.3-platform-skl_hda_dsp_generic.HiFi__Mic1__source"


def source(name, ports, api="alsa", cls="Audio/Source"):
    return {"name": name, "properties": {"device.api": api, "media.class": cls},
            "ports": [{"name": n, "description": d} for n, d in ports]}


def test_finds_the_microphone_array_not_the_headset():
    sources = [source("hdmi.monitor", [("[Out] HDMI1", "HDMI")], cls="Audio/Sink"),
               source("headset", [("[In] Mic2", "Stereo Microphone")]),
               source(DMIC, [("[In] Mic1", "Digital Microphone")]),
               source("bluez_input.x", [], api="bluez5")]
    assert km.find_mic(sources) == DMIC


def test_finds_an_hda_internal_mic_and_skips_headsets_and_bluetooth():
    hda = source("alsa_input.pci.analog-stereo", [("analog-input-internal-mic", "Internal Microphone"),
                                                  ("analog-input-mic", "Microphone")])
    assert km.find_mic([hda]) == "alsa_input.pci.analog-stereo"
    assert km.find_mic([source("x", [("[In] Headset", "Headset Microphone")])]) is None
    assert km.find_mic([source("bt", [("internal", "Internal")], api="bluez5")]) is None
    assert km.find_mic([source("kite.mic.input", [])]) is None
    assert km.find_mic([]) is None


def test_config_is_a_quiet_smart_filter():
    text = km.config(DMIC)
    assert "libpipewire-module-echo-cancel" in text and "aec/libspa-aec-webrtc" in text
    assert "webrtc.noise_suppression = true" in text and "webrtc.gain_control = false" in text
    assert 'filter.smart = true' in text and 'node.name = "%s"' % DMIC in text
    assert "audio.channels = 1" in text                       # voices are mono: half the work
    assert "node.passive = true" in text                      # the mic sleeps until an app records
    assert "node.autoconnect = false" in text                 # the reference never drives the mic
    assert "monitor.mode" not in text
    assert text.count("priority.session = 0") == 2            # never the default device
    assert text.count("{") == text.count("}") and text.count("[") == text.count("]")


def test_switch_file(tmp_path):
    path = str(tmp_path / "kite" / "mic")
    assert km.wanted(path)                                    # on unless switched off
    km.save(False, path)
    assert not km.wanted(path)
    km.save(True, path)
    assert km.wanted(path)


def test_service_is_wanted_by_pipewire_and_hidden_in_lists():
    user = os.path.join(PKG, "usr", "lib", "systemd", "user")
    with open(os.path.join(user, "kite-mic.service")) as f:
        unit = f.read()
    assert "ExecStart=/usr/lib/kite/shell/kite-mic run" in unit and "ConditionUser=!_greetd" in unit
    link = os.path.join(user, "pipewire.service.wants", "kite-mic.service")
    assert os.path.islink(link) and os.readlink(link) == "../kite-mic.service"
    with open(os.path.join(PKG, "DEBIAN", "control")) as f:
        control = f.read()
    assert "libspa-0.2-modules" in control and "libpipewire-0.3-modules" in control
    import sys
    sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))
    from kitesettings import pactl
    for name in ("kite.mic.input", "kite.mic.reference", "kite.mic.capture", "kite.mic.playback"):
        assert pactl.is_own_filter(name, {})
    assert not pactl.is_own_filter(DMIC, {})
