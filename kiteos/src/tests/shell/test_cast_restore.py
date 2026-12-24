"""Cast: the projection modes, the display's sound output and the restore
file, against a fake desktop (wlr-randr, Wayfire IPC and pactl answered
from memory): nothing touches the real screens or sound."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell.cast import audio, restore, screens  # noqa: E402


class FakeDesktop:
    def __init__(self):
        self.outputs = [
            {"name": "eDP-1", "enabled": True, "modes": [{"width": 1920, "height": 1200, "refresh": 60.001,
                                                          "preferred": True, "current": True}],
             "position": {"x": 0, "y": 0}, "transform": "normal", "scale": 1.25},
            {"name": "HDMI-A-1", "enabled": True, "modes": [{"width": 2560, "height": 1440, "refresh": 59.951,
                                                             "preferred": True, "current": True}],
             "position": {"x": 1536, "y": 0}, "transform": "normal", "scale": 1.0}]
        self.focused = "HDMI-A-1"
        self.n = 0
        self.default = "alsa_output.speaker"
        self.sinks = {"alsa_output.speaker": 47}
        self.modules = {}
        self.inputs = {"301": 47, "302": 47}
        self.log = []
        self.refuse_on = set()
        self.ignore_mode_on = set()
        self.create_then_fail = False

    def find(self, name):
        return next(o for o in self.outputs if o["name"] == name)

    def run(self, argv):
        self.log.append(" ".join(argv))
        if argv[:2] == ["wlr-randr", "--json"]:
            return 0, json.dumps(self.outputs)
        if argv[0] == "wlr-randr":
            out = self.find(argv[2])
            if "--on" in argv and out["name"] in self.refuse_on:
                return 1, ""
            if "--on" in argv and out["name"] in self.ignore_mode_on and "--mode" in argv:
                return 0, ""                       # says yes, stays off (a mode string that did not match)
            args = argv[3:]
            while args:
                a = args.pop(0)
                if a == "--off":
                    out["enabled"] = False
                elif a == "--on":
                    out["enabled"] = True
                elif a in ("--mode", "--custom-mode"):
                    v = args.pop(0)
                    size, _, rate = v.partition("@")
                    w, h = (int(x) for x in size.split("x"))
                    out["modes"] = [{"width": w, "height": h, "refresh": float(rate.rstrip("Hz") or 0),
                                     "preferred": False, "current": True}]
                elif a == "--pos":
                    x, y = args.pop(0).split(",")
                    out["position"] = {"x": int(x), "y": int(y)}
                elif a == "--scale":
                    out["scale"] = float(args.pop(0))
                elif a == "--transform":
                    out["transform"] = args.pop(0)
            return 0, ""
        if argv[0] == "pactl":
            cmd = argv[1:]
            if cmd == ["get-default-sink"]:
                return 0, self.default + "\n"
            if cmd[0] == "set-default-sink":
                self.default = cmd[1]
                return 0, ""
            if cmd[:2] == ["load-module", "module-null-sink"]:
                self.n += 1
                mid = 500 + self.n
                self.modules[mid] = " ".join(cmd[2:])
                self.sinks[restore.NULL_SINK] = 900 + self.n
                return 0, "%d\n" % mid
            if cmd[0] == "unload-module":
                args = self.modules.pop(int(cmd[1]), "")
                if "sink_name=kite_cast" in args:
                    gone = self.sinks.pop(restore.NULL_SINK)
                    for k, v in self.inputs.items():
                        if v == gone:
                            self.inputs[k] = self.sinks[self.default]
                return 0, ""
            if cmd == ["list", "short", "modules"]:
                return 0, "".join("%d\tmodule-null-sink\t%s\t\n" % (m, a) for m, a in self.modules.items())
            if cmd == ["list", "short", "sinks"]:
                return 0, "".join("%d\t%s\tPipeWire\ts16le 2ch 48000Hz\tRUNNING\n" % (i, n) for n, i in self.sinks.items())
            if cmd == ["list", "short", "sink-inputs"]:
                return 0, "".join("%s\t%d\t60\tPipeWire\tfloat32le 2ch 48000Hz\n" % (k, v) for k, v in self.inputs.items())
            if cmd[0] == "move-sink-input":
                self.inputs[cmd[1]] = self.sinks[cmd[2]]
                return 0, ""
        return 127, ""

    def ipc(self, method, data=None):
        self.log.append("ipc %s %s" % (method, json.dumps(data, sort_keys=True) if data else ""))
        if method == "window-rules/get-focused-output":
            return {"info": {"name": self.focused}}
        if method == "wayfire/create-headless-output":
            self.n += 1
            name = "HEADLESS-%d" % self.n
            self.outputs.append({"name": name, "enabled": True, "modes": [
                {"width": data["width"], "height": data["height"], "refresh": 0, "preferred": False, "current": True}],
                "position": {"x": 0, "y": 0}, "transform": "normal", "scale": 1.0})
            if self.create_then_fail:
                raise TimeoutError("compositor did not answer: timed out")
            return {"result": "ok", "output": {"name": name}}
        if method == "wayfire/destroy-headless-output":
            if not any(o["name"] == data["output"] for o in self.outputs):
                raise RuntimeError("Output is not a headless output created from an IPC command!")
            self.outputs = [o for o in self.outputs if o["name"] != data["output"]]
            return {"result": "ok"}
        raise RuntimeError("unknown method")

    def enabled(self):
        return sorted(o["name"] for o in self.outputs if o["enabled"])


def make(tmp_path):
    d = FakeDesktop()
    f = restore.RestoreFile(str(tmp_path / "kite" / "cast.json"), pid=4242)
    s = screens.Screens(f, d.run, d.ipc)
    seen = []
    s.on_screen = seen.append
    return d, f, s, seen


def on_disk(f):
    with open(f.path) as fh:
        return json.load(fh)


def test_duplicate_captures_the_focused_screen_scaled(tmp_path):
    d, f, s, seen = make(tmp_path)
    assert s.apply("duplicate", (1920, 1080), "TV") == ("HDMI-A-1", (2560, 1440))
    d.focused = "nothing-known"
    assert s.apply("duplicate", (1920, 1080), "TV") == ("eDP-1", (1920, 1200))
    assert seen == [] and not any("create" in line for line in d.log)


def test_extend_makes_a_30hz_screen_right_of_the_others(tmp_path):
    d, f, s, seen = make(tmp_path)
    name, size = s.apply("extend", (1920, 1080), "Living room TV")
    assert (name, size) == ("HEADLESS-1", (1920, 1080)) and seen == ["HEADLESS-1"]
    out = d.find("HEADLESS-1")
    assert out["modes"][0]["refresh"] == 30.0 and out["position"] == {"x": 1536 + 2560, "y": 0}
    assert out["scale"] == 1.0
    data = on_disk(f)
    assert data["outputs"] == [{"name": "HEADLESS-1", "display": "Living room TV"}] and data["pid"] == 4242
    assert "creating_output" not in data
    # Again: nothing new is made.
    assert s.apply("extend", (1920, 1080), "Living room TV")[0] == "HEADLESS-1"
    assert sum("create-headless" in line for line in d.log) == 1


def test_second_switches_real_screens_off_and_back_on(tmp_path):
    d, f, s, seen = make(tmp_path)
    s.apply("second", (1280, 720), "TV")
    assert d.enabled() == ["HEADLESS-1"]
    off = on_disk(f)["screens_off"]
    assert {e["name"] for e in off} == {"eDP-1", "HDMI-A-1"}
    edp = next(e for e in off if e["name"] == "eDP-1")
    assert edp == {"name": "eDP-1", "mode": "1920x1200", "position": [0, 0], "scale": 1.25,
                   "transform": "normal"}
    # second -> extend: screens back, the cast screen stays.
    s.apply("extend", (1280, 720), "TV")
    assert d.enabled() == ["HDMI-A-1", "HEADLESS-1", "eDP-1"] and on_disk(f)["screens_off"] == []
    assert d.find("eDP-1")["scale"] == 1.25
    # extend -> duplicate: the cast screen goes.
    assert s.apply("duplicate", (1280, 720), "TV")[0] == "HDMI-A-1"
    assert d.enabled() == ["HDMI-A-1", "eDP-1"] and seen == ["HEADLESS-1", None]
    assert on_disk(f)["outputs"] == []


def test_screens_on_before_the_cast_screen_goes(tmp_path):
    d, f, s, seen = make(tmp_path)
    s.apply("second", (1920, 1080), "TV")
    d.log.clear()
    s.end()
    on = [i for i, line in enumerate(d.log) if "--on" in line]
    gone = [i for i, line in enumerate(d.log) if "destroy-headless" in line]
    assert on and gone and max(on) < min(gone)
    assert d.enabled() == ["HDMI-A-1", "eDP-1"] and f.is_empty()


def test_restore_after_a_crash_in_any_state(tmp_path):
    d, f, s, seen = make(tmp_path)
    a = audio.CastAudio(f, d.run)
    assert a.start('Living "room" TV') == "kite_cast.monitor"
    s.apply("second", (1920, 1080), "TV")
    assert d.default == "kite_cast" and set(d.inputs.values()) == {d.sinks["kite_cast"]}
    assert d.modules[501].endswith('device.description="Living room TV"')
    # The engine dies here. kite-cast --restore (its pid is not running):
    recorder_log = os.path.join(os.path.dirname(f.path), "cast-recorder-4242.log")
    open(recorder_log, "w").close()
    steps = restore.restore(f.path, run=d.run, ipc=d.ipc)
    assert not os.path.exists(recorder_log)
    assert d.enabled() == ["HDMI-A-1", "eDP-1"] and d.default == "alsa_output.speaker"
    assert set(d.inputs.values()) == {47} and d.modules == {} and "kite_cast" not in d.sinks
    assert not os.path.exists(f.path) and steps[:2] == ["on eDP-1", "on HDMI-A-1"]
    assert restore.restore(f.path, run=d.run, ipc=d.ipc) is None          # idempotent: nothing left


def test_restore_finds_an_output_made_but_not_written_down(tmp_path):
    d, f, s, seen = make(tmp_path)
    f.creating_output([o["name"] for o in d.outputs])
    d.ipc("wayfire/create-headless-output", {"width": 1920, "height": 1080})    # then the crash
    restore.restore(f.path, run=d.run, ipc=d.ipc)
    assert d.enabled() == ["HDMI-A-1", "eDP-1"]


def test_restore_leaves_a_running_engine_alone_and_tolerates_junk(tmp_path):
    p = tmp_path / "cast.json"
    p.write_text(json.dumps({"pid": os.getpid() + 0}))
    assert restore.restore(str(p), run=lambda a: (0, ""), ipc=lambda m, d=None: {}) == []      # our own pid: done
    p.write_text("{not json")
    assert restore.read(str(p)) is None
    p.write_text(json.dumps({"pid": 1, "screens_off": [{"name": "eDP-1", "mode": "1x1@1.000Hz"}]}))
    calls = []

    def run(argv):
        calls.append(argv)
        return (1, "") if "--mode" in argv else (0, "")
    restore.restore(str(p), run=run, ipc=lambda m, d=None: {})
    assert [c for c in calls if "--on" in c] == [
        ["wlr-randr", "--output", "eDP-1", "--on", "--mode", "1x1@1.000Hz"],
        ["wlr-randr", "--output", "eDP-1", "--on"]]                              # any mode, if the old is gone


def test_audio_without_a_sound_server_keeps_sound_here(tmp_path):
    f = restore.RestoreFile(str(tmp_path / "cast.json"))
    a = audio.CastAudio(f, lambda argv: (127, ""))
    assert a.start("TV") is None and "sink" not in f.data
    a.stop()


def test_audio_stop_puts_everything_back(tmp_path):
    d, f, s, seen = make(tmp_path)
    a = audio.CastAudio(f, d.run)
    a.start("TV")
    a.stop()
    assert d.default == "alsa_output.speaker" and d.modules == {} and set(d.inputs.values()) == {47}
    assert "sink" not in on_disk(f)


def test_screen_on_command():
    assert restore.screen_on_command({"name": "eDP-1", "mode": "2256x1504@59.999Hz", "position": [0, 0],
                                      "scale": 1.5, "transform": "90"}) == [
        "wlr-randr", "--output", "eDP-1", "--on", "--mode", "2256x1504@59.999Hz", "--pos", "0,0",
        "--scale", "1.5", "--transform", "90"]
    assert screens.mode_string({"width": 1920, "height": 1080, "refresh": 0}) == "1920x1080"
    assert audio.description("") == "Wireless display" and audio.description("A=B'\\") == "AB"


# ------------------------------------------------------- review findings --
def test_a_screen_that_will_not_come_back_keeps_the_cast_screen(tmp_path):
    """Review finding 3: never end with no screen on at all."""
    d, f, s, seen = make(tmp_path)
    s.apply("second", (1920, 1080), "TV")
    d.refuse_on = {"eDP-1", "HDMI-A-1"}
    s.end()
    assert d.enabled() == ["HEADLESS-1"]                         # the cast screen stays: something to see
    data = on_disk(f)
    assert {e["name"] for e in data["screens_off"]} == {"eDP-1", "HDMI-A-1"}
    assert data["outputs"] == [{"name": "HEADLESS-1", "display": "TV"}]
    # The same from kite-cast --restore: the file stays for another go.
    steps = restore.restore(f.path, run=d.run, ipc=d.ipc)
    assert d.enabled() == ["HEADLESS-1"] and os.path.exists(f.path)
    assert any("kept" in step for step in steps), steps
    d.refuse_on = set()
    restore.restore(f.path, run=d.run, ipc=d.ipc)
    assert d.enabled() == ["HDMI-A-1", "eDP-1"] and not os.path.exists(f.path)


def test_one_screen_back_is_enough_and_failed_entries_stay(tmp_path):
    d, f, s, seen = make(tmp_path)
    s.apply("second", (1920, 1080), "TV")
    d.refuse_on = {"HDMI-A-1"}
    s.end()
    assert d.enabled() == ["eDP-1"]                              # cast screen gone: eDP-1 is on
    assert [e["name"] for e in on_disk(f)["screens_off"]] == ["HDMI-A-1"]


def test_a_mode_that_does_not_match_is_retried_plain(tmp_path):
    """Review findings 3 and 10: --on --mode said yes but the screen stayed
    off: checked, and tried again without a mode."""
    d, f, s, seen = make(tmp_path)
    s.apply("second", (1920, 1080), "TV")
    d.ignore_mode_on = {"eDP-1", "HDMI-A-1"}
    s.end()
    assert d.enabled() == ["HDMI-A-1", "eDP-1"] and f.is_empty()


def test_saved_mode_is_plain_size_when_the_size_is_unique():
    """Review finding 10."""
    one = {"name": "eDP-1", "modes": [{"width": 1920, "height": 1200, "refresh": 60.001, "current": True,
                                       "preferred": True}],
           "position": (0, 0), "scale": 1.25, "transform": "normal", "enabled": True}
    assert screens.off_entry(one)["mode"] == "1920x1200"
    two = dict(one, modes=one["modes"] + [{"width": 1920, "height": 1200, "refresh": 48.0, "current": False,
                                           "preferred": False}])
    assert screens.off_entry(two)["mode"] == "1920x1200@60.001Hz"


def test_a_cast_screen_made_despite_a_timeout_is_removed_at_once(tmp_path):
    """Review finding 6."""
    import pytest as _pytest
    d, f, s, seen = make(tmp_path)
    d.create_then_fail = True
    with _pytest.raises(RuntimeError):
        s.apply("extend", (1920, 1080), "TV")
    assert d.enabled() == ["HDMI-A-1", "eDP-1"]                  # the stray one is gone
    assert "creating_output" not in on_disk(f)
    # Had it not been removable, the marker stays for kite-cast --restore.
    d, f, s, seen = make(tmp_path / "b")
    d.create_then_fail = True
    real_ipc = d.ipc

    def no_destroy(method, data=None):
        if method == "wayfire/destroy-headless-output":
            raise TimeoutError("timed out")
        return real_ipc(method, data)
    s.ipc = no_destroy
    with _pytest.raises(RuntimeError):
        s.apply("extend", (1920, 1080), "TV")
    assert on_disk(f)["creating_output"] == ["HDMI-A-1", "eDP-1"]
    restore.restore(f.path, run=d.run, ipc=d.ipc)
    assert d.enabled() == ["HDMI-A-1", "eDP-1"]


def test_malformed_entries_do_not_stop_the_rest(tmp_path):
    """Review finding 9."""
    d = FakeDesktop()
    d.find("eDP-1")["enabled"] = False
    d.ipc("wayfire/create-headless-output", {"width": 1280, "height": 720})
    d.default = "kite_cast"
    d.run(["pactl", "load-module", "module-null-sink", "sink_name=kite_cast"])
    p = tmp_path / "cast.json"
    p.write_text(json.dumps({
        "pid": 1,
        "screens_off": ["junk", {"name": 7}, {"name": "HDMI-A-1", "position": "x"},
                        {"name": "eDP-1", "scale": "big", "mode": None, "position": [0, 0]}],
        "outputs": [None, {"name": "HEADLESS-2"}, {"name": "HEADLESS-1"}],
        "sink": {"old_default": "alsa_output.speaker", "module": "zz"}}))
    restore.restore(str(p), run=d.run, ipc=d.ipc)
    assert d.enabled() == ["HDMI-A-1", "eDP-1"]
    assert d.default == "alsa_output.speaker" and d.modules == {}


def test_what_could_not_be_undone_stays_listed_for_the_next_go(tmp_path):
    d, f, s, seen = make(tmp_path)
    s.apply("second", (1920, 1080), "TV")
    d.refuse_on = {"eDP-1", "HDMI-A-1"}
    s.end()
    restore.restore(f.path, run=d.run, ipc=d.ipc)
    f.reload()
    assert [o["name"] for o in f.data["outputs"]] == ["HEADLESS-1"] and len(f.data["screens_off"]) == 2
    f.set_display("AA", "TV")                                   # the next cast keeps them listed
    assert len(on_disk(f)["screens_off"]) == 2
