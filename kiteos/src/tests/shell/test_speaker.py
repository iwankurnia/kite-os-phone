"""Speaker enhancement (kite-speaker): profiles, choosing one by model,
finding the built-in speaker, the filter graph and the PipeWire config.
No sound server: pactl output is given as data."""
import importlib.machinery
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(ROOT, "packages", "kite-shell")
SCRIPT = os.path.join(PKG, "usr", "lib", "kite", "shell", "kite-speaker")
PROFILES = os.path.join(PKG, "usr", "share", "kite", "audio", "speakers")

loader = importlib.machinery.SourceFileLoader("kite_speaker", SCRIPT)
spec = importlib.util.spec_from_loader("kite_speaker", loader)
ks = importlib.util.module_from_spec(spec)
loader.exec_module(ks)

SPEAKER_UCM = "alsa_output.pci-0000_00_1f.3-platform-skl_hda_dsp_generic.HiFi__Speaker__sink"


def sink(name, ports, active, api="alsa"):
    return {"name": name, "properties": {"device.api": api},
            "ports": [{"name": n, "type": t} for n, t in ports], "active_port": active}


# ------------------------------------------------------------ profiles --
def test_profile_parsing():
    prof = ks.parse_profile("""
        # comment
        match = Fujitsu*|FARQ27011|*
        highpass = 220
        peak = 520 0.8 5     # body
        peak = 1600 2 -2
        highshelf = 7000 0.7 -6
        compress = -26 3
        makeup = 8
        limit = -0.5
        peak = nonsense
        unknown = 3
    """)
    assert prof["match"] == ["fujitsu*|farq27011|*"]
    assert prof["highpass"] == 220
    assert prof["peaks"] == [(520, 0.8, 5), (1600, 2, -2)]
    assert prof["shelves"] == [("highshelf", 7000, 0.7, -6)]
    assert prof["compress"] == (-26, 3) and prof["makeup"] == 8 and prof["limit"] == -0.5


def test_shipped_profiles_are_safe():
    names = sorted(n for n in os.listdir(PROFILES) if n.endswith(".conf"))
    assert "general.conf" in names
    for name in names:
        with open(os.path.join(PROFILES, name)) as f:
            prof = ks.parse_profile(f.read())
        assert prof["highpass"] >= 80, name                  # no deep bass into small speakers
        assert prof["limit"] <= 0, name                      # the ceiling is below full scale
        assert ks.eq_boost(prof) <= 6, name                  # moderate lifts only
        assert (name == "general.conf") == (not prof["match"]), name


def test_model_profile_wins_and_general_otherwise(tmp_path):
    (tmp_path / "general.conf").write_text("highpass = 120\nlimit = -1\n")
    (tmp_path / "fujitsu-farq27011.conf").write_text("match = fujitsu*|farq27011|*\nhighpass = 220\n")
    name, prof = ks.choose_profile("fujitsu client computing limited|farq27011|arrows-jc", str(tmp_path))
    assert name == "fujitsu-farq27011" and prof["highpass"] == 220
    name, prof = ks.choose_profile("hp|vorticon|chromebook", str(tmp_path))
    assert name == "general" and prof["highpass"] == 120
    name, prof = ks.choose_profile("hp|vorticon|chromebook", PROFILES)    # the shipped one
    assert name == "general" and not prof["match"]


def test_no_profiles_falls_back(tmp_path):
    name, prof = ks.choose_profile("any|thing|", str(tmp_path / "missing"))
    assert name == "general" and prof["highpass"] > 0 and prof["limit"] <= 0


def test_machine_id_and_chassis(tmp_path):
    for n, v in (("sys_vendor", "LENOVO\n"), ("product_name", "83CV\n"), ("product_family", "Yoga Slim 7\n"),
                 ("chassis_type", "10\n")):
        (tmp_path / n).write_text(v)
    assert ks.machine_id(str(tmp_path)) == "lenovo|83cv|yoga slim 7"
    assert ks.is_portable(str(tmp_path))
    (tmp_path / "chassis_type").write_text("3\n")            # desktop
    assert not ks.is_portable(str(tmp_path))
    assert not ks.is_portable(str(tmp_path / "nowhere"))


# ----------------------------------------------------------- the speaker --
def test_ucm_speaker_is_its_own_sink():
    sinks = [sink("hdmi", [("[Out] HDMI1", "HDMI")], "[Out] HDMI1"),
             sink(SPEAKER_UCM, [("[Out] Speaker", "Speaker")], "[Out] Speaker"),
             sink("bluez_output.x", [("headset-output", "Headset")], "headset-output", api="bluez5")]
    assert ks.find_speaker(sinks) == (SPEAKER_UCM, False, True)


def test_shared_output_with_headphones():
    ports = [("analog-output-speaker", "Speaker"), ("analog-output-headphones", "Headphones")]
    s = sink("alsa_output.pci.analog-stereo", ports, "analog-output-headphones")
    assert ks.find_speaker([s]) == ("alsa_output.pci.analog-stereo", True, False)
    s["active_port"] = "analog-output-speaker"
    assert ks.find_speaker([s]) == ("alsa_output.pci.analog-stereo", True, True)


def test_no_speaker_on_a_desktop_or_bluetooth_only():
    assert ks.find_speaker([sink("line", [("analog-output-lineout", "Line")], "analog-output-lineout")]) is None
    assert ks.find_speaker([sink("bt", [("speaker", "Speaker")], "speaker", api="bluez5")]) is None
    assert ks.find_speaker([]) is None


# ------------------------------------------------------------- the graph --
def test_graph_with_plugins_is_stereo_linked():
    prof = ks.parse_profile("highpass = 120\npeak = 500 0.8 3\ncompress = -24 2.5\nmakeup = 6\nlimit = -1")
    g = ks.graph(prof, plugins=True)
    names = [n["name"] for n in g["nodes"]]
    assert names.count("comp") == 1 and names.count("limit") == 1
    assert g["inputs"] == ["inL:In", "inR:In"] and ("inL:Out", "hp1L:In") in g["links"]
    assert g["outputs"] == ["limit:Output 1", "limit:Output 2"]
    assert ("pk1L:Out", "comp:Left input") in g["links"]
    assert ("comp:Right output", "limit:Input 2") in g["links"]
    hp = [n for n in g["nodes"] if n["label"] == "bq_highpass"]
    assert len(hp) == 4                                       # two per channel: 24 dB per octave


def test_graph_without_plugins_turns_down_the_lift():
    prof = ks.parse_profile("highpass = 120\npeak = 500 0.8 3\npeak = 3000 1 1\nlimit = -1")
    g = ks.graph(prof, plugins=False)
    assert not [n for n in g["nodes"] if n["type"] == "ladspa"]
    pre = [n for n in g["nodes"] if n["name"] == "preL"][0]
    assert abs(pre["control"]["Mult"] - 10 ** (-3 / 20)) < 1e-3
    assert g["outputs"] == ["preL:Out", "preR:Out"]


def test_config_targets_the_speaker_as_a_smart_filter():
    name, prof = ks.choose_profile("hp|vorticon|chromebook", PROFILES)
    text = ks.config(prof, SPEAKER_UCM, True, name)
    assert "libpipewire-module-filter-chain" in text
    assert 'filter.smart = true' in text
    assert 'node.name = "%s"' % SPEAKER_UCM in text
    assert 'plugin = "fast_lookahead_limiter_1913"' in text
    assert '"Limit (dB)" = -1.0' in text
    assert text.count("{") == text.count("}") and text.count("[") == text.count("]")
    assert "EQ only" in ks.config(prof, SPEAKER_UCM, False, name)


def test_service_is_wanted_by_pipewire():
    user = os.path.join(PKG, "usr", "lib", "systemd", "user")
    with open(os.path.join(user, "kite-speaker.service")) as f:
        unit = f.read()
    assert "ExecStart=/usr/lib/kite/shell/kite-speaker run" in unit
    assert "ConditionUser=!_greetd" in unit
    link = os.path.join(user, "pipewire.service.wants", "kite-speaker.service")
    assert os.path.islink(link) and os.readlink(link) == "../kite-speaker.service"
    with open(os.path.join(PKG, "DEBIAN", "control")) as f:
        assert "swh-plugins" in f.read()


# ------------------------------------------------- modes and choices (2.0.8) --
MODES = os.path.join(PKG, "usr", "share", "kite", "audio", "modes")


def test_every_mode_ships_and_lifts_moderately():
    for mode in ks.MODE_NAMES:
        text = ks.mode_text(mode, MODES)
        assert text, mode
        prof = ks.parse_profile(text)
        assert ks.eq_boost(prof) <= 3, mode                 # modes shape; profiles lift
        assert 1.0 <= prof["widen"] <= 1.6, mode
        assert 0.0 <= prof["vbass"] <= 1.0, mode


def test_mode_adds_eq_and_overrides_scalars():
    base = ks.parse_profile("highpass = 120\npeak = 350 0.9 4\ncompress = -24 2.5\nmakeup = 6\nlimit = -1")
    out = ks.combine(base, "peak = 300 0.8 -8\ncompress = -30 3.5\nwiden = 1\n")
    assert out["peaks"] == [(350, 0.9, 4), (300, 0.8, -8)]
    assert out["compress"] == (-30, 3.5) and out["makeup"] == 6 and out["highpass"] == 120
    assert ks.combine(base, "")["peaks"] == base["peaks"]


def test_choices_file_and_the_old_format(tmp_path):
    path = str(tmp_path / "speaker")
    assert ks.settings(path) == ks.DEFAULTS
    with open(path, "w") as f:
        f.write("off\n")                                    # kite-shell 2.0.7 wrote this
    assert ks.settings(path)["enabled"] == "off" and ks.settings(path)["mode"] == "music"
    ks.save_settings({"enabled": "on", "mode": "voice", "leveller": "on"}, path)
    assert ks.settings(path) == {"enabled": "on", "mode": "voice", "leveller": "on"}
    with open(path, "w") as f:
        f.write("mode = karaoke\nleveller = maybe\n")       # nonsense keeps the defaults
    assert ks.settings(path) == ks.DEFAULTS


def test_virtual_bass_widening_and_leveller_in_the_graph():
    prof = ks.parse_profile("highpass = 120\npeak = 350 0.9 4\ncompress = -24 2.5\nlimit = -1\n"
                            "widen = 1.4\nvbass = 0.7")
    g = ks.graph(prof, plugins=True, level=True)
    names = {n["name"]: n for n in g["nodes"]}
    assert names["vbabsL"]["label"] == "abs" and names["vbmixR"]["control"]["Gain 2"] == 0.7
    assert abs(names["wideL"]["control"]["Gain 1"] - 1.2) < 1e-9
    assert abs(names["wideL"]["control"]["Gain 2"] + 0.2) < 1e-9
    assert names["level"]["plugin"] == "sc4_1882"                        # the slow compressor
    assert names["level"]["control"]["Release time (ms)"] >= 2000
    assert ("level:Right output", "comp:Right input") in g["links"]
    assert ("inL:Out", "vblpL:In") in g["links"] and ("inL:Out", "hp1L:In") in g["links"]
    assert g["inputs"] == ["inL:In", "inR:In"]
    plain = ks.graph(ks.parse_profile("highpass = 120\nlimit = -1"), plugins=True, level=False)
    assert not [n for n in plain["nodes"] if n["name"].startswith(("vb", "wide", "level"))]


def test_the_filter_is_never_the_default_output():
    text = ks.config(ks.parse_profile("highpass = 120"), SPEAKER_UCM, True, "general")
    assert "priority.session = 0" in text and "priority.driver = 0" in text


# ---------------------------------------- an amplifier without its firmware --
def test_bare_amplifier(tmp_path):
    note, sys_dir = str(tmp_path / "amplifiers"), str(tmp_path / "sys")
    assert ks.bare_amplifier(note, sys_dir) is False                    # nearly every laptop: no such amplifier
    driver = tmp_path / "sys/bus/i2c/drivers/cs35l41-hda"
    driver.mkdir(parents=True)
    assert ks.bare_amplifier(note, sys_dir) is False                    # the driver is there, the device is not
    (driver / "i2c-CSC3551:00-cs35l41-hda.0").mkdir()
    assert ks.bare_amplifier(note, sys_dir) is None                     # not looked at yet: wait for the note
    for text, want in (('{"amplifiers": ["x"], "bare": []}', False), ('{"bare": ["cs35l41-hda: Unable to"]}', True)):
        (tmp_path / "amplifiers").write_text(text)
        assert ks.bare_amplifier(note, sys_dir) is want


def test_careful_has_no_lift_and_no_gain():
    name, prof = ks.choose_profile("some|laptop|x", PROFILES)
    out = ks.careful(ks.combine(prof, ks.mode_text("movie", os.path.join(PKG, "usr/share/kite/audio/modes"))))
    assert (out["highpass"], out["limit"], out["makeup"], out["vbass"], out["widen"]) == (120, -1, 0, 0, 1)
    assert out["peaks"] == out["shelves"] == [] and out["compress"] is None and ks.eq_boost(out) == 0
    text = ks.config(out, "x", True, name)
    assert "fast_lookahead_limiter" in text and "sc4_1882" not in text and "Makeup" not in text


def test_a_speaker_with_a_bare_amplifier_gets_the_careful_sound(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    answers = [None, True]                                              # the note comes a second later
    monkeypatch.setattr(ks, "bare_amplifier", lambda: answers.pop(0) if len(answers) > 1 else answers[0])
    monkeypatch.setattr(ks, "is_portable", lambda: True)
    monkeypatch.setattr(ks, "pactl_json", lambda *a: [])
    monkeypatch.setattr(ks, "find_speaker", lambda sinks: ("spk", False, True))
    monkeypatch.setattr(ks.time, "sleep", lambda s: None)
    monkeypatch.setattr(ks, "have_plugin", lambda *a: True)
    ran = []
    monkeypatch.setattr(ks.os, "execvp", lambda *a: ran.append(a))
    monkeypatch.setattr(ks, "watch", lambda *a: 0)
    ks.run()
    text = (tmp_path / "kite" / "speaker.conf").read_text()
    assert ran and "careful" in text and "sc4_1882" not in text and "bq_peaking" not in text
