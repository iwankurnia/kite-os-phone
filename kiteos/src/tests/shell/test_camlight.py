"""Light from the front camera (kiteshell/camlight.py): finding the camera,
reading v4l2-ctl's controls and the exposure arithmetic. No camera needed."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell import camlight as cl  # noqa: E402


def fake_v4l(tmp_path, nodes, usb=None):
    """NODES: {videoN: (name, index)}; USB: {videoN: {"panel": .., "removable": ..}},
    laid out like UVC: video4linux/videoN/device = the interface, its parent
    the USB device (removable there, physical_location on both)."""
    for node, (name, index) in nodes.items():
        folder = tmp_path / "class" / "video4linux" / node
        folder.mkdir(parents=True)
        (folder / "name").write_text(name + "\n")
        (folder / "index").write_text("%d\n" % index)
        attrs = (usb or {}).get(node)
        if attrs:
            device = tmp_path / "usb" / node
            iface = device / "iface"
            (iface / "physical_location").mkdir(parents=True)
            (iface / "physical_location" / "panel").write_text(attrs.get("panel", "unknown") + "\n")
            (device / "removable").write_text(attrs.get("removable", "fixed") + "\n")
            (folder / "device").symlink_to(iface)
    return str(tmp_path)


def test_no_camera(tmp_path):
    assert cl.find_camera(str(tmp_path)) is None


def test_first_colour_camera_skips_metadata_and_infrared(tmp_path):
    root = fake_v4l(tmp_path, {"video0": ("Integrated IR Camera", 0), "video1": ("Integrated IR Camera", 1),
                               "video2": ("Integrated Camera: Integrated C", 0),
                               "video3": ("Integrated Camera: Integrated C", 1)})
    assert cl.find_camera(root) == "/dev/video2"


def test_numeric_order(tmp_path):
    root = fake_v4l(tmp_path, {"video10": ("USB Camera", 0), "video2": ("HD Webcam", 0)})
    assert cl.find_camera(root) == "/dev/video2"


def test_infrared_words_only_as_words():
    assert cl.IR_WORDS.search("Integrated IR Camera")
    assert cl.IR_WORDS.search("Infrared camera")
    assert not cl.IR_WORDS.search("Chicony HD Webcam: Mirror")


CTRLS = """
User Controls

                     brightness 0x00980900 (int)    : min=-64 max=64 step=1 default=0 value=0
                           gain 0x00980913 (int)    : min=0 max=100 step=1 default=0 value=0

Camera Controls

                  auto_exposure 0x009a0901 (menu)   : min=0 max=3 default=3 value=3 (Aperture Priority Mode)
         exposure_time_absolute 0x009a0902 (int)    : min=3 max=2047 step=1 default=250 value=166 flags=inactive
"""


def test_parse_ctrls():
    ctrls = cl.parse_ctrls(CTRLS)
    assert ctrls["auto_exposure"]["value"] == 3
    assert ctrls["exposure_time_absolute"] == {"min": 3, "max": 2047, "step": 1, "default": 250, "value": 166}
    assert ctrls["brightness"]["min"] == -64


def test_luma_mean_reads_every_other_byte():
    assert cl.luma_mean(bytes([100, 0, 200, 255])) == 150.0


def test_light_value_doubles_with_light():
    a = cl.light_value(110, 166)
    assert abs(cl.light_value(110, 83) - a - 1.0) < 0.02      # half the exposure, same picture
    assert abs(cl.light_value(220, 166) - a - 1.0) < 0.02     # twice as bright a picture


def test_next_exposure_aims_and_stays_in_range():
    assert cl.next_exposure(100, 55, 3, 2047) == 200
    assert cl.next_exposure(100, 1, 3, 2047) == 800          # at most 8 times
    assert cl.next_exposure(2000, 10, 3, 2047) == 2047
    assert cl.next_exposure(5, 250, 3, 2047) == 3


class FakeCamera:
    """The controls of one camera: v4l2-ctl --list-ctrls reads them back and
    set_ctrl changes them, as a UVC driver does."""

    def __init__(self, auto=3, exposure=166, refuse=()):
        self.auto, self.exposure, self.refuse, self.calls = auto, exposure, set(refuse), []

    def run(self, args, binary=False):
        camera = self

        class Done:
            returncode = 0
            stdout = CTRLS.replace("value=3 (Aperture", "value=%d (Aperture" % camera.auto) \
                          .replace("default=250 value=166", "default=250 value=%d" % camera.exposure)
        return Done()

    def set_ctrl(self, dev, name, value):
        self.calls.append((name, value))
        if name in self.refuse:
            return False
        if name == "auto_exposure":
            self.auto = value
        elif name == "exposure_time_absolute":
            self.exposure = value
        return True


def fake_camera(monkeypatch, tmp_path, grab=None, **kw):
    """A FakeCamera wired into camlight, notes in TMP_PATH/run, and the
    camera's sysfs name under TMP_PATH/sys."""
    cam = FakeCamera(**kw)
    (tmp_path / "run").mkdir()
    fake_v4l(tmp_path / "sys", FUJITSU)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    monkeypatch.setenv("KITE_SYS", str(tmp_path / "sys"))
    monkeypatch.setattr(cl, "run", cam.run)
    monkeypatch.setattr(cl, "set_ctrl", cam.set_ctrl)
    monkeypatch.setattr(cl, "grab", grab or (lambda dev, skip: bytes([110, 128]) * 8))
    return cam


def note_file(tmp_path, node="video2"):
    return tmp_path / "run" / ("kite-camlight-%s.json" % node)


def test_measure_puts_exposure_back_before_auto(monkeypatch, tmp_path):
    # A UVC driver ignores an exposure written while auto exposure is on
    # (flags=inactive), so the saved exposure must go back first (seen on
    # the Fujitsu's two cameras, 2026-12-07).
    cam = fake_camera(monkeypatch, tmp_path)
    cl.measure("/dev/video2")
    assert cam.calls[-2:] == [("exposure_time_absolute", 166), ("auto_exposure", 3)]
    assert (cam.auto, cam.exposure) == (3, 166)
    assert not note_file(tmp_path).exists()          # put back: nothing left to heal


def test_settings_are_noted_before_the_camera_is_changed(monkeypatch, tmp_path):
    seen = []

    def grab(dev, skip):
        seen.append(note_file(tmp_path).exists())
        return bytes([110, 128]) * 8

    fake_camera(monkeypatch, tmp_path, grab=grab)
    cl.measure("/dev/video2")
    assert seen == [False, True]                      # not for the busy check; yes once manual


def test_a_killed_reading_is_healed_by_the_next(monkeypatch, tmp_path):
    # The Fujitsu's front camera, 2026-12-12: a reading stopped half-way
    # left it on manual exposure (dark in every app), and each later reading
    # took manual for the camera's own setting and kept it so.
    def killed(dev, skip):
        if skip > 1:                                  # the first frame after going manual
            raise KeyboardInterrupt                   # stands in for SIGKILL: no clean-up
        return bytes([110, 128]) * 8

    cam = fake_camera(monkeypatch, tmp_path, grab=killed)
    put_back = cl._put_back
    monkeypatch.setattr(cl, "_put_back", lambda dev, saved: None)     # killed: never runs
    try:
        cl.measure("/dev/video2")
    except KeyboardInterrupt:
        pass
    assert cam.auto == 1 and note_file(tmp_path).exists()

    cam = FakeCamera(auto=1, exposure=626)            # as the stuck camera was found
    monkeypatch.setattr(cl, "_put_back", put_back)
    monkeypatch.setattr(cl, "run", cam.run)
    monkeypatch.setattr(cl, "set_ctrl", cam.set_ctrl)
    monkeypatch.setattr(cl, "grab", lambda dev, skip: bytes([110, 128]) * 8)
    cl.measure("/dev/video2")
    assert cam.calls[:2] == [("exposure_time_absolute", 166), ("auto_exposure", 3)]   # healed first
    assert cam.calls[-2:] == [("exposure_time_absolute", 166), ("auto_exposure", 3)]  # and kept so
    assert not note_file(tmp_path).exists()


def test_sigterm_mid_reading_puts_the_settings_back(monkeypatch, tmp_path):
    import signal

    def stopped(dev, skip):
        if skip > 1:
            os.kill(os.getpid(), signal.SIGTERM)      # kite-shell's session ending
        return bytes([110, 128]) * 8

    cam = fake_camera(monkeypatch, tmp_path, grab=stopped)
    old = signal.signal(signal.SIGTERM, cl._stop)
    try:
        cl.measure("/dev/video2")
        raise AssertionError("SIGTERM did not stop the reading")
    except SystemExit as e:
        assert e.code == 128 + signal.SIGTERM
    finally:
        signal.signal(signal.SIGTERM, old)
    assert (cam.auto, cam.exposure) == (3, 166)
    assert not note_file(tmp_path).exists()


def test_a_refused_write_keeps_the_note_for_next_time(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path, refuse={"auto_exposure"})
    cl.measure("/dev/video2")
    assert note_file(tmp_path).exists()
    cam.refuse.clear()
    assert cl.heal("/dev/video2") is True
    assert cam.auto == 3 and not note_file(tmp_path).exists()


def test_a_note_about_another_camera_is_dropped_untouched(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path, auto=1)
    note_file(tmp_path).write_text('{"camera": "USB Webcam", "controls": [["auto_exposure", 3]]}')
    assert cl.heal("/dev/video2") is False
    assert cam.calls == [] and cam.auto == 1 and not note_file(tmp_path).exists()


def test_an_unreadable_note_is_dropped(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path)
    note_file(tmp_path).write_text("{half a note")
    assert cl.heal("/dev/video2") is False
    assert cam.calls == [] and not note_file(tmp_path).exists()


def test_no_note_no_writes(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path)
    assert cl.heal("/dev/video2") is False
    assert cam.calls == []


def test_a_camera_found_on_manual_gets_its_default_back(monkeypatch, tmp_path):
    # The Fujitsu's front camera, 2026-12-22: manual exposure 446 with no note
    # (the note went with a restart, the camera kept its controls). A reading
    # must not put manual back as the camera's own setting.
    cam = fake_camera(monkeypatch, tmp_path, auto=1, exposure=446)
    cl.measure("/dev/video2")
    assert cam.calls[-2:] == [("exposure_time_absolute", 250), ("auto_exposure", 3)]
    assert cam.auto == 3 and not note_file(tmp_path).exists()


def test_the_note_names_the_default_for_a_camera_found_on_manual(monkeypatch, tmp_path):
    seen = []

    def grab(dev, skip):
        if note_file(tmp_path).exists():
            seen.append(json.loads(note_file(tmp_path).read_text())["controls"])
        return bytes([110, 128]) * 8

    fake_camera(monkeypatch, tmp_path, grab=grab, auto=1, exposure=446)
    cl.measure("/dev/video2")
    assert seen[0] == [["exposure_time_absolute", 250], ["auto_exposure", 3]]


def test_own_settings_keeps_manual_when_that_is_the_default():
    ctrls = cl.parse_ctrls(CTRLS.replace("default=3 value=3", "default=1 value=1"))
    assert cl.own_settings(ctrls, "exposure_time_absolute", "auto_exposure") == \
        {"exposure_time_absolute": 166, "auto_exposure": 1}


def test_own_settings_keeps_the_automatic_modes():
    for mode in (0, 2, 3):
        ctrls = cl.parse_ctrls(CTRLS.replace("default=3 value=3", "default=3 value=%d" % mode))
        assert cl.own_settings(ctrls, "exposure_time_absolute", "auto_exposure")["auto_exposure"] == mode


def test_exposure_names_old_and_new_kernels():
    assert cl.exposure_names(cl.parse_ctrls(CTRLS)) == ("exposure_time_absolute", "auto_exposure")
    old = CTRLS.replace("auto_exposure", "exposure_auto").replace("exposure_time_absolute", "exposure_absolute")
    assert cl.exposure_names(cl.parse_ctrls(old)) == ("exposure_absolute", "exposure_auto")
    assert cl.exposure_names(cl.parse_ctrls(CTRLS.replace("auto_exposure", "focus_auto"))) is None


def test_unstick_puts_a_manual_camera_back_on_automatic(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path, auto=1, exposure=446)
    assert cl.unstick("/dev/video2") is True
    assert cam.calls == [("exposure_time_absolute", 250), ("auto_exposure", 3)]


def test_unstick_leaves_an_automatic_camera_alone(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path, auto=3)
    assert cl.unstick("/dev/video2") is False
    assert cam.calls == []


def test_unstick_from_the_command_line(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path, auto=1)
    assert cl.main(["camlight.py", "--unstick", "/dev/video2"]) == 0
    assert cam.auto == 3
    assert cl.main(["camlight.py", "--unstick", "/etc/passwd"]) == 2
    assert cl.main(["camlight.py", "--unstick"]) == 2


def test_the_udev_rule_runs_unstick_on_capture_nodes():
    rule = open(os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "udev", "rules.d",
                             "73-kite-camera.rules")).read()
    line = [x for x in rule.splitlines() if x and not x.startswith("#")]
    assert len(line) == 1
    assert 'SUBSYSTEM=="video4linux"' in line[0] and 'ACTION=="add"' in line[0]
    assert 'ATTR{index}=="0"' in line[0]
    assert "/usr/lib/kite/shell/kiteshell/camlight.py --unstick $devnode" in line[0]


def test_importing_leaves_the_signals_alone():
    # autobright imports this module inside kite-shell: only main() may
    # change how the process takes SIGTERM.
    import signal
    assert signal.getsignal(signal.SIGTERM) is not cl._stop


FUJITSU = {"video0": ("FJ 5M Camera: FJ 5M Camera", 0), "video1": ("FJ 5M Camera: FJ 5M Camera", 1),
           "video2": ("FJ Camera: FJ Camera", 0), "video3": ("FJ Camera: FJ Camera", 1)}
FUJITSU_PIXELS = {"/dev/video0": 1920 * 1440, "/dev/video2": 1280 * 720}


def test_tablet_rear_camera_loses_on_resolution(tmp_path):
    # Fujitsu FARQ27011: both built in, panel unknown, names say nothing.
    root = fake_v4l(tmp_path, FUJITSU, {"video0": {}, "video2": {}})
    assert cl.find_camera(root, pixels=FUJITSU_PIXELS.get) == "/dev/video2"


def test_front_and_rear_names(tmp_path):
    root = fake_v4l(tmp_path, {"video0": ("Microsoft Camera Rear", 0), "video2": ("Microsoft Camera Front", 0)})
    assert cl.find_camera(root, pixels=lambda dev: 1 / 0) == "/dev/video2"   # no v4l2-ctl needed


def test_panel_location_says_which_way(tmp_path):
    root = fake_v4l(tmp_path, {"video0": ("Camera A", 0), "video2": ("Camera B", 0)},
                    {"video0": {"panel": "back"}, "video2": {"panel": "front"}})
    assert cl.find_camera(root, pixels=lambda dev: 1 / 0) == "/dev/video2"


def test_built_in_before_plugged_in(tmp_path):
    root = fake_v4l(tmp_path, {"video0": ("USB Webcam", 0), "video2": ("Integrated Camera", 0)},
                    {"video0": {"removable": "removable"}, "video2": {"removable": "fixed"}})
    assert cl.find_camera(root, pixels=lambda dev: 1 / 0) == "/dev/video2"


def test_unknown_size_counts_last_and_ties_keep_node_order(tmp_path):
    root = fake_v4l(tmp_path, {"video0": ("Camera A", 0), "video2": ("Camera B", 0)})
    assert cl.find_camera(root, pixels=lambda dev: 0 if dev == "/dev/video0" else 640 * 480) == "/dev/video2"
    assert cl.find_camera(root, pixels=lambda dev: 640 * 480) == "/dev/video0"


def test_any_camera_never_runs_v4l2_ctl(tmp_path, monkeypatch):
    monkeypatch.setattr(cl, "run", lambda *a, **k: 1 / 0)
    assert cl.any_camera(fake_v4l(tmp_path, FUJITSU))
    assert not cl.any_camera(str(tmp_path / "none"))


def test_max_pixels_reads_the_largest_size(monkeypatch):
    class Out:
        stdout = "\tSize: Discrete 640x480\n\tSize: Discrete 1920x1440\n\tSize: Discrete 1280x720\n"
    monkeypatch.setattr(cl, "run", lambda *a, **k: Out())
    assert cl.max_pixels("/dev/video0") == 1920 * 1440


def test_named_cameras_and_a_chosen_one(tmp_path):
    root = fake_v4l(tmp_path, dict(FUJITSU, video4=("FJ Camera: FJ Camera", 0)))
    assert cl.named_cameras(root) == [("FJ 5M Camera", "/dev/video0"), ("FJ Camera", "/dev/video2"),
                                      ("FJ Camera 2", "/dev/video4")]
    assert cl.find_camera(root, name="FJ 5M Camera") == "/dev/video0"
    assert cl.find_camera(root, name="FJ Camera 2") == "/dev/video4"
    # gone: the one that faces the user
    assert cl.find_camera(root, pixels=FUJITSU_PIXELS.get, name="Gone") == "/dev/video2"
    assert cl.camera_name("", "video7") == "video7"


def test_overlapping_readings_take_turns(monkeypatch, tmp_path):
    # The Fujitsu's front camera, 2026-12-13: a calibration read the camera
    # while another reading had it on manual (exposure 447). The second took
    # that for the camera's own setting, the two notes overwrote each other,
    # and the camera was left on manual with nothing to heal it.
    import threading
    first_in, go_on = threading.Event(), threading.Event()

    def grab(dev, skip):
        if threading.current_thread().name == "first" and skip > 1:
            first_in.set()                            # the first reading is on manual now
            assert go_on.wait(5)
        return bytes([110, 128]) * 8

    cam = fake_camera(monkeypatch, tmp_path, grab=grab)
    first = threading.Thread(target=cl.measure, args=("/dev/video2",), name="first")
    first.start()
    assert first_in.wait(5) and cam.auto == 1
    calls_then = len(cam.calls)
    second = threading.Thread(target=cl.measure, args=("/dev/video2",), name="second")
    second.start()
    second.join(0.4)
    assert second.is_alive() and len(cam.calls) == calls_then      # it waits, touching nothing
    go_on.set()
    first.join(5)
    second.join(5)
    assert not first.is_alive() and not second.is_alive()
    assert (cam.auto, cam.exposure) == (3, 166)
    assert not note_file(tmp_path).exists()


def test_a_reading_that_never_finishes_makes_the_next_give_up(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path)
    monkeypatch.setattr(cl, "LOCK_WAIT", 0.3)
    held = cl._lock("/dev/video2")
    try:
        try:
            cl.measure("/dev/video2")
            raise AssertionError("measured while another reading held the camera")
        except LookupError as e:
            assert "did not finish" in str(e)
        assert cam.calls == []
    finally:
        held.close()
    cl.measure("/dev/video2")                         # free again
    assert (cam.auto, cam.exposure) == (3, 166)


def test_other_cameras_are_not_held_up(monkeypatch, tmp_path):
    fake_camera(monkeypatch, tmp_path)
    monkeypatch.setattr(cl, "LOCK_WAIT", 0.3)
    held = cl._lock("/dev/video0")
    try:
        cl.measure("/dev/video2")
    finally:
        held.close()


def test_no_lock_file_still_measures(monkeypatch, tmp_path):
    cam = fake_camera(monkeypatch, tmp_path)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "gone"))
    cl.measure("/dev/video2")
    assert (cam.auto, cam.exposure) == (3, 166)
