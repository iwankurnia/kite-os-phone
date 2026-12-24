"""Headphone correction (kite-headphones): the packed AutoEq list, matching
Bluetooth names, choices per device, the filter config. pactl output is data."""
import importlib.machinery
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, "..", "..", "packages", "kite-shell")
SCRIPT = os.path.join(PKG, "usr", "lib", "kite", "shell", "kite-headphones")
DB = os.path.join(PKG, "usr", "share", "kite", "audio", "headphones.tsv.gz")

loader = importlib.machinery.SourceFileLoader("kite_headphones", SCRIPT)
spec = importlib.util.spec_from_loader("kite_headphones", loader)
kh = importlib.util.module_from_spec(spec)
loader.exec_module(kh)
db = kh.load(DB)


def test_the_packed_list_is_complete_and_sane():
    assert len(db) > 3000
    for name, form, source, preamp, eq in db.values():
        assert form in ("over-ear", "in-ear", "earbud"), name
        assert -30 <= preamp <= 3, name                       # AutoEq's preamp keeps it below clipping
        assert 1 <= len(eq) <= 12, name
        for kind, freq, gain, q in eq:
            assert kind in kh.KINDS and 10 <= freq <= 22000 and -20 <= gain <= 20 and 0 < q <= 12, name
    assert db["sennheiser hd 600"][2] == "oratory1990"        # the most trusted measurer wins
    licence = DB.replace(".tsv.gz", ".LICENSE")
    with open(licence) as f:
        assert "MIT License" in f.read()


def test_bluetooth_names_are_recognised_but_speakers_are_not():
    assert kh.auto_match("WH-1000XM4", db) == "Sony WH-1000XM4"
    assert kh.auto_match("Iwan’s AirPods Pro", db) == "Apple AirPods Pro"
    assert kh.auto_match("Galaxy Buds2 Pro", db) == "Samsung Galaxy Buds2 Pro"
    assert kh.auto_match("OontZ Angle 3 EFE", db) is None
    assert kh.auto_match("", db) is None and kh.auto_match("Pro", db) is None


def test_search():
    hits = kh.search("airpods pro", db)
    assert "Apple AirPods Pro" in hits and len(hits) <= 50


def sink(name, api, ports=(), active=None, **props):
    p = {"device.api": api}
    p.update(props)
    return {"name": name, "properties": p, "active_port": active,
            "ports": [{"name": n, "type": t} for n, t in ports]}


def test_which_outputs_are_headphones():
    bt = sink("bluez_output.AA.1", "bluez5", **{"api.bluez5.address": "AA:BB", "device.description": "WH-1000XM4"})
    jack = sink("alsa_output.analog", "alsa", [("analog-output-speaker", "Speaker"),
                                               ("analog-output-headphones", "Headphones")],
                "analog-output-headphones")
    speaker = sink("alsa_output.analog", "alsa", [("analog-output-speaker", "Speaker")], "analog-output-speaker")
    assert kh.current([bt], "bluez_output.AA.1") == ("bluez_output.AA.1", "AA:BB", "WH-1000XM4")
    assert kh.current([jack], "alsa_output.analog") == ("alsa_output.analog", kh.WIRED, "")
    assert kh.current([speaker], "alsa_output.analog") is None
    assert kh.current([sink("kite.speaker.input", "bluez5")], "kite.speaker.input") is None


def test_choices_per_device(tmp_path):
    path = str(tmp_path / "kite" / "headphones")
    assert kh.model_for("AA:BB", "WH-1000XM4", db, {}) == ("Sony WH-1000XM4", "recognised")
    kh.save_choice("AA:BB", "off", path)
    kh.save_choice(kh.WIRED, "Sennheiser HD 600", path)
    chosen = kh.choices(path)
    assert kh.model_for("AA:BB", "WH-1000XM4", db, chosen) == (None, "off")
    assert kh.model_for(kh.WIRED, "", db, chosen) == ("Sennheiser HD 600", "chosen")
    kh.save_choice("AA:BB", None, path)                       # back to recognising by name
    assert kh.model_for("AA:BB", "WH-1000XM4", db, kh.choices(path))[1] == "recognised"
    assert kh.model_for("CC:DD", "OontZ Angle 3 EFE", db, {}) == (None, "")


def test_config_is_a_smart_filter_with_the_correction():
    text = kh.config(db["sennheiser hd 600"], "alsa_output.analog")
    assert "libpipewire-module-filter-chain" in text and "filter.smart = true" in text
    assert 'node.name = "alsa_output.analog"' in text and "priority.session = 0" in text
    assert text.count("bq_peaking") + text.count("bq_lowshelf") + text.count("bq_highshelf") == \
        2 * len(db["sennheiser hd 600"][4])                   # one chain per channel
    assert '"Mult" = %.6f' % (10 ** (-6.3 / 20)) in text      # AutoEq's preamp
    assert text.count("{") == text.count("}") and text.count("[") == text.count("]")


def test_service_and_package():
    user = os.path.join(PKG, "usr", "lib", "systemd", "user")
    with open(os.path.join(user, "kite-headphones.service")) as f:
        assert "ExecStart=/usr/lib/kite/shell/kite-headphones run" in f.read()
    link = os.path.join(user, "pipewire.service.wants", "kite-headphones.service")
    assert os.path.islink(link) and os.readlink(link) == "../kite-headphones.service"
    import sys
    sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))
    from kitesettings import pactl
    assert pactl.is_own_filter("kite.headphones.input", {})
    assert pactl.is_own_filter("x", {"filter.smart.name": "kite-headphones"})


def test_boost_per_device(tmp_path):
    path = str(tmp_path / "kite" / "headphones-boost")
    kh.save_boost("AA:BB", 6, path)
    kh.save_boost(kh.WIRED, 9, path)
    kh.save_boost(kh.WIRED, 0, path)                          # off removes the line
    assert kh.boosts(path) == {"AA:BB": 6}
    with open(path, "a") as f:
        f.write("CC:DD = 7\nEE:FF = loud\n")                   # not a boost level: ignored
    assert kh.boosts(path) == {"AA:BB": 6}


def test_boost_runs_through_one_stereo_limiter():
    text = kh.config(None, "bluez_output.AA.1", 6)            # a boost with no correction
    assert "type = ladspa name = boost plugin = fast_lookahead_limiter_1913" in text
    assert '"Input gain (dB)" = 6 "Limit (dB)" = -1' in text
    assert 'outputs = [ "boost:Output 1" "boost:Output 2" ]' in text
    assert 'input = "boost:Input 1"' in text and 'input = "boost:Input 2"' in text
    both = kh.config(db["sennheiser hd 600"], "alsa_output.analog", 3)
    assert both.count("bq_peaking") + both.count("bq_lowshelf") + both.count("bq_highshelf") == \
        2 * len(db["sennheiser hd 600"][4])
    assert both.count("{") == both.count("}") and both.count("[") == both.count("]")
    plain = kh.config(db["sennheiser hd 600"], "alsa_output.analog")
    assert "ladspa" not in plain and 'outputs = [ "eq' in plain
