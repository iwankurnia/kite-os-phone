"""The on-screen keyboard's key sound (owner, 2026-12-10): a short tap at each
key, one kept player, switched in Settings > Keyboard."""
import os
import sys
import wave

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
SHELL = os.path.join(ROOT, "usr", "lib", "kite", "shell")
SOUNDS = os.path.join(ROOT, "usr", "share", "kite", "sounds")
sys.path.insert(0, SHELL)
from kiteshell import oskclick  # noqa: E402


def read(*parts):
    with open(os.path.join(SHELL, *parts), encoding="utf-8") as f:
        return f.read()


def test_the_sound_is_a_short_quiet_tap():
    with wave.open(os.path.join(SOUNDS, "osk-key.wav")) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == 22050
        ms = 1000.0 * w.getnframes() / w.getframerate()
        frames = w.readframes(w.getnframes())
    assert 20 <= ms <= 60, ms
    peak = max(abs(int.from_bytes(frames[i:i + 2], "little", signed=True)) for i in range(0, len(frames), 2))
    assert peak < 0.32 * 32767                     # quieter than the sticky keys' ticks
    render = open(os.path.join(ROOT, "..", "..", "artwork", "render-sounds.py"), encoding="utf-8").read()
    assert '"osk-key.wav": tap(),' in render       # made by the generator, nothing copied


def test_key_sounds_are_on_unless_switched_off():
    assert oskclick.chosen({}) is True and oskclick.chosen(None) is True     # missing; the login screen
    assert oskclick.chosen({"osk_sound": "false"}) is False
    assert oskclick.chosen({"osk_sound": "true"}) is True


class FakeGLib:
    """Timers by hand (no main loop in the tests)."""
    def __init__(self):
        self.timers, self.removed, self.n = {}, [], 0

    def timeout_add(self, ms, fn, *a):
        self.n += 1
        self.timers[self.n] = (ms, fn)
        return self.n

    def timeout_add_seconds(self, s, fn, *a):
        return self.timeout_add(s * 1000, fn)

    def source_remove(self, n):
        self.removed.append(n)
        self.timers.pop(n, None)


def fake_click(monkeypatch, tmp_path, have=("pw-play", "pw-cat"), **kw):
    wav = tmp_path / "osk-key.wav"
    wav.write_bytes(b"RIFF")
    ran = []
    kw.setdefault("buzz", lambda: False)                   # feedbackd not there
    click = oskclick.Click(path=str(wav), which=lambda p: ("/usr/bin/" + p) if p in have else None, **kw)
    monkeypatch.setattr(click, "spawn", lambda argv: ran.append(argv) or True)

    class Awake:
        def __init__(self):
            self.signals = []

        def send_signal(self, n):
            self.signals.append(n)
    awake = Awake()

    def keep():
        new = click.awake is None
        click.awake = awake
        return new
    glib = FakeGLib()
    import gi.repository
    monkeypatch.setattr(gi.repository, "GLib", glib, raising=False)
    return click, ran, awake, glib, keep


def test_nothing_plays_when_off_or_without_the_file_or_player(monkeypatch, tmp_path):
    monkeypatch.setattr(oskclick, "wanted", lambda: False)
    click, ran, _a, _g, _k = fake_click(monkeypatch, tmp_path)
    assert click.play() is False and ran == []             # switched off
    monkeypatch.setattr(oskclick, "wanted", lambda: True)
    nofile = oskclick.Click(path=str(tmp_path / "none.wav"), which=lambda p: "/usr/bin/" + p)
    assert nofile.play() is False                          # no sound file
    noplayer = oskclick.Click(path=str(tmp_path / "osk-key.wav"), which=lambda p: None)
    assert noplayer.play() is False                        # no pw-play


def test_a_key_after_quiet_wakes_the_path_and_plays_a_moment_later(monkeypatch, tmp_path):
    monkeypatch.setattr(oskclick, "wanted", lambda: True)
    click, ran, awake, glib, keep = fake_click(monkeypatch, tmp_path)
    started = []

    def keep_awake():
        started.append(click.awake is None)
        if click.sleep_timer:
            glib.source_remove(click.sleep_timer)
        click.sleep_timer = glib.timeout_add_seconds(oskclick.AWAKE_S, click.let_sleep)
        return keep()
    monkeypatch.setattr(click, "keep_awake", keep_awake)
    assert click.play()
    delayed = [t for t in glib.timers.values() if t[0] == oskclick.WAKE_MS]
    assert ran == [] and len(delayed) == 1                 # asleep: the tap waits WAKE_MS
    delayed[0][1]()
    assert ran == [oskclick.PLAY + [click.path]]
    assert click.play() and len(ran) == 2                  # awake: at once
    assert started == [True, False]
    # AWAKE_S after the last key the path may sleep: the silent stream is stopped
    sleepers = [t for t in glib.timers.values() if t[0] == oskclick.AWAKE_S * 1000]
    assert len(sleepers) == 1                              # one timer, moved at each key
    sleepers[0][1]()
    assert awake.signals == [15] and click.awake is None


def test_closing_the_board_lets_the_path_sleep_and_rereads_the_choice(monkeypatch, tmp_path):
    monkeypatch.setattr(oskclick, "wanted", lambda: True)
    click, _ran, awake, _glib, keep = fake_click(monkeypatch, tmp_path)
    keep()
    click.on = True
    click.close()
    assert awake.signals == [15] and click.awake is None and click.on is None


def test_the_login_screen_plays_without_a_persons_choice(monkeypatch, tmp_path):
    monkeypatch.setattr(oskclick, "wanted", lambda: False)  # would be off, but nobody is signed in
    click, ran, _a, glib, keep = fake_click(monkeypatch, tmp_path, values_known=False)
    monkeypatch.setattr(click, "keep_awake", lambda: False)
    assert click.play() and ran == [oskclick.PLAY + [click.path]]


def test_feedbackd_buzzes_with_each_tap_and_never_alone(monkeypatch, tmp_path):
    buzzed = []
    monkeypatch.setattr(oskclick, "wanted", lambda: True)
    click, ran, _a, _g, _k = fake_click(monkeypatch, tmp_path, buzz=lambda: buzzed.append(1) or True)
    monkeypatch.setattr(click, "keep_awake", lambda: False)
    assert click.play() and click.play()
    assert len(buzzed) == 2 and ran == [oskclick.PLAY + [click.path]] * 2   # the tap still played by KiteOS
    monkeypatch.setattr(oskclick, "wanted", lambda: False)                  # Key sounds off: no buzz either
    off, _ran, _a, _g, _k = fake_click(monkeypatch, tmp_path, buzz=lambda: buzzed.append(1) or True)
    assert off.play() is False and len(buzzed) == 2


def test_the_default_buzz_is_feedbackds_quiet_key_press(monkeypatch):
    from kiteshell import feedback
    asked = []
    monkeypatch.setattr(feedback, "trigger", lambda event, **kw: asked.append((event, kw)) or False)
    assert oskclick.haptic() is False
    assert asked == [("key-pressed", {"profile": "quiet"})]


def test_the_board_sounds_each_key_and_lets_the_player_go():
    view = read("kiteshell", "oskview.py")
    begin = view[view.index("    def begin(self, ident, x, y):"):view.index("    def act_on_press")]
    assert begin.index("self.click.play()") < begin.index("self.act_on_press(press, key)")
    assert "self.board.click.close()" in view[view.index("    def unmap(self):"):]
    ui = read("kitelock", "ui.py")
    assert "self.keyboard.board.click.close()" in ui
    assert "oskclick.Click(values_known=person)" in read("kitelock", "keyboard.py")
    assert "self.view.add_keyboard(person=False)" in read("kite-greeter")


def test_taps_through_pipewire_and_a_silent_stream_keeps_the_path_awake():
    code = read("kiteshell", "oskclick.py")
    assert oskclick.PLAY[0] == "pw-play" and oskclick.AWAKE[:2] == ["pw-cat", "--playback"]
    assert oskclick.SILENCE == "/dev/zero" and "set_stdin_file_path(SILENCE)" in code
    assert 1 <= oskclick.AWAKE_S <= 30 and 100 <= oskclick.WAKE_MS <= 400
    assert "Gst" not in code                               # no GStreamer player (it lost taps)
    view = read("kiteshell", "oskview.py")
    assert "self.board.click.prepare()" in view            # the path wakes when the board opens
    assert "self.keyboard.board.click.prepare()" in read("kitelock", "ui.py")


def test_settings_has_the_switch():
    page = read("kitesettings", "pages", "keyboard.py")
    assert '"osk_sound": util.truthy(values["kite-shell", "osk_sound"], True)' in page
    assert 'title="Key sounds"' in page and 'util.wf_set("kite-shell", "osk_sound"' in page
