"""Automatic brightness (kiteshell/autobright.py): the curve, learning,
hysteresis, fades and the claim policy, on fake sysfs files. No screen, no
D-Bus."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell import autobright as ab  # noqa: E402


def fake_iio(tmp_path, files=(), name=None, device="iio_device0"):
    folder = tmp_path / "bus" / "iio" / "devices" / device
    folder.mkdir(parents=True)
    for f in files:
        (folder / f).write_text("1\n")
    if name is not None:
        (folder / "name").write_text(name + "\n")
    return str(tmp_path)


# ---------------------------------------------------------- detection --
def test_sensor_by_illuminance_channel(tmp_path):
    assert ab.has_sensor(fake_iio(tmp_path, files=["in_illuminance_raw"], name="whatever"))


def test_sensor_by_name(tmp_path):
    assert ab.has_sensor(fake_iio(tmp_path, name="acpi-als"))
    assert ab.has_sensor(fake_iio(tmp_path / "b", name="als"))
    assert ab.has_sensor(fake_iio(tmp_path / "c", name="apds9960 ambient light"))


def test_no_sensor(tmp_path):
    assert not ab.has_sensor(fake_iio(tmp_path, name="accel_3d"))
    assert not ab.has_sensor(str(tmp_path / "nothing"))
    assert not ab.has_sensor(fake_iio(tmp_path / "d", name="bmc150_magn"))


def test_chosen_default_on():
    assert ab.chosen({})
    assert ab.chosen({"auto_brightness": "true"})
    assert not ab.chosen({"auto_brightness": "false"})


# -------------------------------------------------------------- curve --
def test_default_curve_monotonic_and_bounded():
    for unit in ("lux", "vendor"):
        last = 0
        for level in [0, 1, 2, 5, 8, 10, 16, 30, 50, 100, 200, 500, 1000, 5000, 20000]:
            value = ab.target_for(level, [], unit)
            assert ab.MIN_PERCENT <= value <= 100
            assert value >= last
            last = value


def test_coarse_vendor_range_still_varies():
    values = [ab.target_for(v, [], "vendor") for v in (0, 8, 16)]
    assert values[0] < values[1] < values[2]


def test_learned_point_is_hit_exactly():
    points = ab.learn([], 50, 80)
    assert ab.target_for(50, points, "lux") == 80


def test_default_shape_carries_on_around_a_point():
    points = ab.learn([], 50, 80)
    assert ab.target_for(0, points, "lux") <= 80          # dimmer light never brighter
    assert ab.target_for(5000, points, "lux") >= 80       # brighter light never darker
    assert ab.target_for(0, points, "lux") == ab.target_for(0, [], "lux")


def test_curve_stays_monotonic_with_owner_points():
    points = []
    for level, percent in [(10, 60), (200, 30), (1000, 50), (0, 90), (3000, 20)]:
        points = ab.learn(points, level, percent)
        last = 0
        for lv in [0, 1, 3, 10, 30, 100, 200, 600, 1000, 3000, 8000]:
            v = ab.target_for(lv, points, "lux")
            assert v >= last
            last = v


def test_learn_replaces_similar_light_and_caps():
    points = ab.learn([], 100, 40)
    points = ab.learn(points, 110, 70)                    # nearly the same light
    assert len(points) == 1 and points[0][1] == 70
    points = []
    for i in range(20):
        points = ab.learn(points, 2 ** i, 10 + i)
    assert len(points) == ab.MAX_POINTS


def test_learn_keeps_order_rule():
    points = ab.learn(ab.learn([], 10, 30), 1000, 60)
    points = ab.learn(points, 100, 90)                    # darker light was set brighter: others follow
    by_x = sorted(points)
    assert [p for _, p in by_x] == sorted(p for _, p in by_x)


def test_points_roundtrip_and_unit_guard():
    points = ab.learn([], 50, 80)
    text = ab.dump_points(points, "lux")
    assert ab.parse_points(text, "lux") == [[round(points[0][0], 3), 80.0]]
    assert ab.parse_points(text, "vendor") == []
    assert ab.parse_points("not json", "lux") == []
    assert ab.parse_points("", "lux") == []


# ---------------------------------------------------------- hysteresis --
def run_until(brain, end):
    """Let the brain's own checks run up to END; the targets it chose."""
    out = []
    while brain.next_check is not None and brain.next_check <= end:
        want = brain.tick(brain.next_check)
        if want is not None:
            out.append(want)
    return out


def test_first_reading_counts_then_small_moves_ignored():
    brain = ab.Brain(unit="vendor")
    assert brain.on_light(8, now=0) is not None
    assert brain.on_light(8, now=1) is None
    first = brain.target
    # a real change of light counts only once both means have held past the
    # band (8 s for darker), and not before
    assert brain.on_light(0, now=30) is None
    assert brain.next_check is not None
    assert run_until(brain, 30 + ab.DARKEN_HOLD_S - 1) == []
    assert run_until(brain, 90) != []
    assert brain.target < first


def test_small_target_change_is_ignored():
    brain = ab.Brain(unit="lux")
    brain.on_light(200, now=0)
    held = brain.target
    assert brain.on_light(210, now=1) is None             # inside the 10 % band
    assert brain.next_check is None
    assert brain.tick(now=30) is None
    assert brain.target == held


# The Fujitsu's sensor in an evening room, recorded 2026-12-04 (half-second
# samples, lux): 8 and 0 taking turns every 1.5 to 9 s.
FLICKER = [(4, 8), (4, 0), (7, 8), (4, 0), (4, 8), (4, 0), (4, 8), (4, 0), (12, 8), (13, 0), (16, 8), (4, 0),
           (4, 8), (4, 0), (4, 8), (4, 0), (8, 8), (4, 0), (4, 8), (4, 0), (3, 8), (8, 0), (12, 8), (4, 0),
           (8, 8), (4, 0), (3, 8), (4, 0), (4, 8), (4, 0), (4, 8), (4, 0), (4, 8), (12, 0), (19, 8), (17, 0),
           (6, 0), (4, 8), (4, 0), (4, 8), (4, 0), (4, 8), (8, 0), (4, 8), (11, 0), (4, 8), (4, 0), (4, 8), (1, 0)]


def test_recorded_flicker_keeps_the_brightness_still():
    """Twelve minutes of the recorded flicker: at most one settling change
    (the first reading's level giving way to the average); the first version
    swung between 15 and 29 % nine times."""
    brain = ab.Brain(unit="lux")
    t, changes, wakes = 0.0, [], 0
    events = []
    for _ in range(5):
        for n, lux in FLICKER:
            events.append((t, lux))
            t += n * 0.5
    brain.on_light(events[0][1], now=0)
    for when, lux in events[1:]:
        while brain.next_check is not None and brain.next_check < when:
            wakes += 1
            want = brain.tick(brain.next_check)
            if want is not None:
                changes.append(want)
        want = brain.on_light(lux, now=when)
        if want is not None:
            changes.append(want)
    assert len(changes) <= 1
    assert wakes / (t / 60) < 20                          # checks every 2 s, only while past the band


def test_lights_on_is_quick_lights_off_is_gentle():
    brain = ab.Brain(unit="lux")
    brain.on_light(5, now=0)
    dim = brain.target
    brain.on_light(500, now=30)
    ups = run_until(brain, 40)
    assert ups and ups[-1] > dim                          # within 10 s, in one go
    assert len(ups) == 1
    bright = brain.target
    brain.on_light(5, now=100)
    assert run_until(brain, 100 + ab.DARKEN_HOLD_S - 1) == []
    downs = run_until(brain, 100 + ab.LONG_S + 30)       # about the long window to settle
    assert len(downs) >= 2 and downs[-1] < bright         # dims in steps
    assert abs(downs[-1] - ab.target_for(5, [], "lux")) <= ab.HYSTERESIS


def test_a_short_dip_does_not_dim():
    brain = ab.Brain(unit="lux")
    brain.on_light(200, now=0)
    assert brain.on_light(5, now=30) is None              # a hand over the sensor...
    assert run_until(brain, 33) == []
    assert brain.on_light(200, now=33) is None            # ...gone after 3 s
    assert run_until(brain, 90) == []


def test_mean_light_is_time_weighted():
    samples = [(0, 0.0), (5, 10.0)]
    assert ab.mean_light(samples, 10, 10) == 5.0
    assert ab.mean_light(samples, 10, 2) == 10.0
    assert ab.mean_light([], 10, 10) is None


def test_bands_have_a_floor_in_the_dark():
    up, down = ab.bands(0)
    assert up == 1.0 and down == -1.0                    # 0 lux never "drops" further
    up, down = ab.bands(100)
    assert round(up, 3) == 110 and round(down, 3) == 80


def test_user_adjustment_is_learnt_and_sets_target():
    brain = ab.Brain(unit="lux")
    assert not brain.on_user(70)                          # no light read yet
    brain.on_light(200, now=0)
    assert brain.on_user(75)
    assert brain.target == 75
    assert brain.on_light(200, now=1) is None             # the same light: stays where the owner put it
    assert ab.target_for(200, brain.points, "lux") == 75


def test_release_makes_next_reading_count():
    brain = ab.Brain(unit="lux")
    brain.on_light(200)
    brain.released()
    assert brain.on_light(200) is not None


def test_unit_change_drops_other_units_points():
    brain = ab.Brain(points=[[5.0, 50.0]], unit="lux")
    brain.set_unit("vendor", [])
    assert brain.points == [] and brain.target is None


# ---------------------------------------------------------------- fade --
def test_fade_values():
    assert ab.fade_values(50, 50) == [50]
    assert ab.fade_values(50, 51) == [51]
    steps = ab.fade_values(20, 80)
    assert steps[-1] == 80 and len(steps) == ab.FADE_STEPS
    assert steps == sorted(steps)
    down = ab.fade_values(80, 20)
    assert down[-1] == 20 and down == sorted(down, reverse=True)


# ---------------------------------------------------------- claim policy --
def test_claim_policy():
    assert ab.wants_claim(True, True, True, False, False)
    assert not ab.wants_claim(False, True, True, False, False)    # Auto off
    assert not ab.wants_claim(True, False, True, False, False)    # no sensor
    assert not ab.wants_claim(True, True, False, False, False)    # asleep
    assert not ab.wants_claim(True, True, True, True, False)      # locked
    assert not ab.wants_claim(True, True, True, False, True)      # idle-dimmed


# ---------------------------------------------------------- calibrate --
def test_camera_default_off_sensor_default_on():
    assert ab.chosen({}) is True
    assert ab.chosen({}, default=False) is False
    assert ab.chosen({"auto_brightness": "true"}, default=False) is True


def test_calibrate_slides_the_curve_to_the_owner():
    brain = ab.Brain(unit=ab.CAMERA)
    brain.on_light(30.0, now=0.0)
    assert brain.calibrate(72)
    assert brain.points == [] and brain.shift != 0.0
    assert ab.target_for(30.0, brain.points, ab.CAMERA, brain.shift) == 72
    # the rest of the curve keeps its shape: brighter is brighter, darker darker
    assert ab.target_for(300.0, [], ab.CAMERA, brain.shift) > 72
    assert ab.target_for(3.0, [], ab.CAMERA, brain.shift) < 72


def test_calibrate_beyond_the_curve_keeps_a_point():
    brain = ab.Brain(unit="lux")
    brain.on_light(5000.0, now=0.0)
    assert brain.calibrate(100)
    assert ab.target_for(5000.0, brain.points, "lux", brain.shift) == 100
    brain.on_light(0.0, now=100.0)
    brain2 = ab.Brain(unit="lux")
    brain2.on_light(0.0, now=0.0)
    assert brain2.calibrate(5)
    assert ab.target_for(0.0, brain2.points, "lux", brain2.shift) == 5


def test_calibrate_needs_a_reading():
    assert not ab.Brain(unit=ab.CAMERA).calibrate(50)


def test_learning_after_calibrate_stays_on_the_slid_scale():
    brain = ab.Brain(unit=ab.CAMERA)
    brain.on_light(30.0, now=0.0)
    brain.calibrate(70)
    brain.on_user(80)
    assert ab.target_for(30.0, brain.points, ab.CAMERA, brain.shift) == 80


def test_reset_forgets_points_and_shift():
    brain = ab.Brain(unit=ab.CAMERA)
    brain.on_light(30.0, now=0.0)
    brain.calibrate(90)
    brain.on_user(95)
    target = brain.reset()
    assert brain.points == [] and brain.shift == 0.0
    assert target == ab.target_for(30.0, [], ab.CAMERA)


def test_shift_saved_and_read_back():
    text = ab.dump_points([[1.0, 50.0]], ab.CAMERA, 1.25)
    assert ab.parse_shift(text, ab.CAMERA) == 1.25
    assert ab.parse_shift(text, "lux") == 0.0
    assert ab.parse_points(text, ab.CAMERA) == [[1.0, 50.0]]
    assert "shift" not in ab.dump_points([], "lux")


# ---- the light source the owner chooses, and a curve per source (2026-12-07) ----
def test_source_for_prefers_the_sensor_and_honours_the_choice():
    cams = ["FJ 5M Camera", "FJ Camera"]
    front = lambda: "FJ Camera"                                   # noqa: E731
    assert ab.source_for({}, True, cams, front) == "sensor"
    assert ab.source_for({}, False, cams, front) == "camera:FJ Camera"
    assert ab.source_for({}, False, []) is None
    assert ab.source_for({ab.SOURCE_KEY: "camera:FJ 5M Camera"}, True, cams, front) == "camera:FJ 5M Camera"
    assert ab.source_for({ab.SOURCE_KEY: " Sensor "}, True, cams, front) == "sensor"
    # the older plain "camera" and a camera that has gone: the front one
    assert ab.source_for({ab.SOURCE_KEY: "camera"}, True, cams, front) == "camera:FJ Camera"
    assert ab.source_for({ab.SOURCE_KEY: "camera:Gone"}, True, cams, front) == "camera:FJ Camera"
    # a choice the computer cannot follow falls back to what is there
    assert ab.source_for({ab.SOURCE_KEY: "camera:FJ Camera"}, True, []) == "sensor"
    assert ab.source_for({ab.SOURCE_KEY: "sensor"}, False, cams, front) == "camera:FJ Camera"
    assert ab.source_for({}, False, cams) == "camera:FJ 5M Camera"   # no facing answer: the first


def test_the_facing_camera_is_only_asked_for_when_needed():
    asked = []
    ab.source_for({}, True, ["A", "B"], lambda: asked.append(1))
    ab.source_for({ab.SOURCE_KEY: "camera:B"}, True, ["A", "B"], lambda: asked.append(1))
    assert asked == []


def test_each_camera_has_its_own_curve_starting_from_the_older_one():
    assert ab.is_camera("camera") and ab.is_camera("camera:FJ Camera") and not ab.is_camera("lux")
    assert ab.default_curve("camera:FJ Camera") == ab.DEFAULT_CAMERA
    old = '{"unit": "camera", "points": [[3.0, 40.0]], "shift": 1.5}'
    assert ab.parse_shift(old, "camera:FJ Camera") == 1.5      # starts from the older curve
    text = ab.dump_points([], "camera:FJ Camera", -0.5, old)
    assert ab.parse_shift(text, "camera:FJ Camera") == -0.5
    assert ab.parse_shift(text, "camera:FJ 5M Camera") == 1.5   # not calibrated yet


def test_each_source_keeps_its_own_curve():
    text = ab.dump_points([[1.0, 50.0]], "lux", 0.5)
    text = ab.dump_points([[2.0, 60.0]], ab.CAMERA, -1.0, text)
    assert ab.parse_points(text, "lux") == [[1.0, 50.0]] and ab.parse_shift(text, "lux") == 0.5
    assert ab.parse_points(text, ab.CAMERA) == [[2.0, 60.0]] and ab.parse_shift(text, ab.CAMERA) == -1.0
    # Reset writes with no earlier text: only the source in use is left, empty
    assert ab.parse_curves(ab.dump_points([], "lux")) == {"lux": {"points": []}}


def test_the_older_one_curve_file_is_still_read():
    old = '{"unit": "camera", "points": [[3.0, 40.0]], "shift": 1.5}'
    assert ab.parse_points(old, ab.CAMERA) == [[3.0, 40.0]] and ab.parse_shift(old, ab.CAMERA) == 1.5
    assert ab.parse_points(old, "lux") == []
    both = ab.dump_points([[1.0, 50.0]], "lux", 0.0, old)
    assert ab.parse_shift(both, ab.CAMERA) == 1.5 and ab.parse_points(both, "lux") == [[1.0, 50.0]]
    assert ab.parse_curves("[1, 2]") == {} and ab.parse_curves("") == {}


def test_calibration_gives_the_percent_at_that_light():
    for unit, light in (("lux", 0.0), ("lux", 120.0), (ab.CAMERA, 2.0 ** 1.8), ("vendor", 16)):
        points, shift = ab.calibration(light, 55, unit)
        assert ab.target_for(light, points, unit, shift) == 55


def test_calibrate_reads_and_calibrates_the_source_not_in_use(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    part = ab.Part(app=None)
    part.sensor_found = part.sensor_here = True
    part.camera_names = ["FJ 5M Camera", "FJ Camera"]
    part.unit = "lux"
    part.save_curve("lux", [], 0.7)                          # the sensor's own calibration
    read = []
    light = {"FJ 5M Camera": 0.11, "FJ Camera": 3.5}

    def camera(name, done, then=None):
        read.append(name)
        done("camera:" + name, light[name])
        if then:
            then()
    monkeypatch.setattr(part, "read_camera_once", camera)
    monkeypatch.setattr(part, "read_sensor_once", lambda done: read.append("sensor"))
    part.calibrate_others(40)
    assert read == ["FJ 5M Camera", "FJ Camera"]           # every camera, one after another
    with open(ab.state_path(), encoding="utf-8") as f:
        text = f.read()
    for name, level in light.items():
        unit = "camera:" + name
        assert ab.target_for(level, ab.parse_points(text, unit), unit, ab.parse_shift(text, unit)) == 40
    assert ab.parse_shift(text, "lux") == 0.7               # kept


def test_calibrate_with_a_camera_in_use_reads_the_sensor_and_the_other_camera(monkeypatch):
    part = ab.Part(app=None)
    part.sensor_found, part.camera_here, part.camera = True, True, "FJ Camera"
    part.camera_names = ["FJ 5M Camera", "FJ Camera"]
    read = []
    monkeypatch.setattr(part, "read_camera_once", lambda name, done, then=None: read.append(name))
    monkeypatch.setattr(part, "read_sensor_once", lambda done: read.append("sensor"))
    part.calibrate_others(40)
    assert read == ["sensor", "FJ 5M Camera"]
