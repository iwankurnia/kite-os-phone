"""The picture between the login page and the desktop (owner, 2026-12-22): its files, who shows them and when it
goes (kitelock/cover.py, kiteshell/cover.py, kite-greeter-cage, kite-session, the plug-in kite-cover,
patches/wayfire/02-first-frame.patch and patches/cage), and the one between the boot splash and the login page
(owner, 2026-12-23; kite-boot-handover). No screen, no compositor; the drawing itself is checked in a real session
(docs/HANDOFF.md)."""
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time

import pytest
import wf_fake

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(REPO, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
if SHELL not in sys.path:
    sys.path.insert(0, SHELL)

cairo = pytest.importorskip("cairo")
from kitelock import cover as pictures  # noqa: E402
from kiteshell import cover  # noqa: E402


def read(*path):
    with open(os.path.join(*path), encoding="utf-8") as f:
        return f.read()


def picture(width=160, height=100, colour=(0.4, 0.2, 0.6)):
    still = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    cr = cairo.Context(still)
    cr.set_source_rgb(*colour)
    cr.paint()
    return still


def bytes_of(surface):
    surface.flush()
    w = surface.get_width() * 4
    data, stride = bytes(surface.get_data()), surface.get_stride()
    return b"".join(data[y * stride:y * stride + w] for y in range(surface.get_height()))


# ------------------------------------------------------------- the files --
def test_what_is_written_is_what_is_read(tmp_path):
    still, spin = picture(), (60, 30, 40, 40)
    frames = pictures.ring_frames(still, spin, 1.0)
    target = pictures.path("welcome", 160, 100, str(tmp_path))
    assert pictures.write(target, 160, 100, still, spin, frames)
    assert os.listdir(str(tmp_path)) == ["welcome-160x100.cover"]
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o644           # the session reads what the login screen wrote
    width, height, again, place, back, step = pictures.read(target)
    assert (width, height, place, step) == (160, 100, spin, pictures.STEP)
    assert bytes_of(again) == bytes_of(still)
    assert [bytes_of(f) for f in back] == [bytes_of(f) for f in frames]
    assert len(set(bytes_of(f) for f in frames)) == pictures.FRAMES     # it turns
    assert os.path.getsize(target) == 40 + 4 * 160 * 100 + 4 * 40 * 40 * len(frames)


@pytest.mark.parametrize("harm", [lambda d: d[:-1], lambda d: d + b"x", lambda d: b"KITECOV2" + d[8:],
                                  lambda d: d[:8] + b"\xff\xff\xff\xff" + d[12:], lambda d: d[:20], lambda d: b""])
def test_a_damaged_file_is_no_file(tmp_path, harm):
    target = str(tmp_path / "login-160x100.cover")
    still, spin = picture(), (60, 30, 40, 40)
    pictures.write(target, 160, 100, still, spin, pictures.ring_frames(still, spin, 1.0))
    with open(target, "rb") as f:
        data = f.read()
    with open(target, "wb") as f:
        f.write(harm(data))
    assert pictures.read(target) is None


def test_the_format_is_the_c_header_s():
    header = read(SRC, "src", "kite-cover-file.h")
    assert '#define KITE_COVER_MAGIC "%s"' % pictures.MAGIC.decode() in header
    fields = re.search(r"struct kite_cover_header\s*\{(.*?)\};", header, re.S).group(1)
    names = re.findall(r"\b(\w+)(?=[,;\[])", re.sub(r"/\*.*?\*/", "", fields, flags=re.S))
    assert [n for n in names if n != "8"] == ["magic", "width", "height", "spin_x", "spin_y", "spin_w", "spin_h",
                                              "spin_frames", "spin_ms"]
    assert pictures.HEADER.size == 8 + 8 * 4


def test_words_go_under_the_spinner_and_nowhere_else():
    pytest.importorskip("gi")
    still, spin = picture(400, 300), (180, 100, 40, 40)
    before = bytes_of(still)
    try:
        pictures.words(still, spin, 1.0, "Signing out")
    except (ValueError, ImportError) as e:
        pytest.skip(str(e))
    after = bytes_of(still)
    rows = [y for y in range(300) if before[y * 1600:(y + 1) * 1600] != after[y * 1600:(y + 1) * 1600]]
    assert rows and rows[0] >= 140 and rows[-1] < 140 + 14 + 40


def test_the_console_s_colour_is_the_picture_s_average(tmp_path):
    pictures.save_tone(picture(333, 77, (1.0, 0.5, 0.0)), str(tmp_path))
    text = (tmp_path / "tone").read_text()
    assert re.match(r"^[0-9a-f]{6}\n$", text)
    red, green, blue = (int(text[i:i + 2], 16) for i in (0, 2, 4))
    assert red >= 253 and 125 <= green <= 130 and blue <= 2


def test_only_the_pictures_in_use_are_kept(tmp_path):
    for name in ("login-1x1.cover", "login-2x2.cover", "x.123.new", "index.json", "tone", "person"):
        (tmp_path / name).write_text("x")
    pictures.tidy({"login-1x1.cover", "index.json", "tone"}, str(tmp_path))
    assert sorted(os.listdir(str(tmp_path))) == ["index.json", "login-1x1.cover", "person", "tone"]


# ------------------------------------------------------- the login screen --
def cage_wrapper(tmp_path, tone=None, **more):
    """Runs kite-greeter-cage with stand-ins for the programs it starts; returns what they were told."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "log"
    for name in ("cage", "systemd-cat"):
        (bin_ / name).write_text('#!/bin/sh\n[ "$3" = true ] && exit %d\necho "%s $* KITE_COVER=$KITE_COVER" >> "%s"\n'
                                 % (more.get("journal", 0), name, log))
        (bin_ / name).chmod(0o755)
    covers = tmp_path / "covers"
    covers.mkdir()
    if tone is not None:
        (covers / "tone").write_text(tone)
    if "person" in more:
        (covers / "person").write_text(more["person"] + "\n")
        (covers / "login-1x1.cover").write_text("x")
    env = {"PATH": "%s:%s" % (bin_, os.environ["PATH"]), "KITE_KEYBOARD_FILE": str(tmp_path / "none"),
           "KITE_COVER_DIR": str(covers), "KITE_BOOT_RUN": str(tmp_path / "run")}
    command = ["sh", os.path.join(SHELL, "kite-greeter-cage")]
    if more.get("terminal"):
        command = ["script", "-qec", " ".join(command), "/dev/null"]
    out = subprocess.run(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE).stdout
    return log.read_text(), out, str(covers)


def test_the_login_screen_s_compositor_is_given_the_picture(tmp_path):
    said, out, covers = cage_wrapper(tmp_path, "7a7585\n")
    assert said == "systemd-cat -t kite-greeter cage -s -d -- /usr/lib/kite/shell/kite-greeter " \
                   "KITE_COVER=%s/boot-%%ux%%u.cover\n" % covers     # nobody's picture yet: the boot splash's look
    assert out == b""                                                # no terminal: nothing for the console


@pytest.mark.parametrize("person, stays", [("root", True), ("nobody-of-that-name", False), ("", False),
                                           ("--help", False), ("$(touch x)", False)])
def test_nobody_whose_account_is_gone_is_shown(tmp_path, person, stays):
    if not shutil.which("getent"):
        pytest.skip("no getent")
    _said, _out, covers = cage_wrapper(tmp_path, "7a7585\n", person=person)
    assert ("login-1x1.cover" in os.listdir(covers)) is stays
    assert pictures.person_is_there(covers) is stays
    assert "tone" in os.listdir(covers) and not os.path.exists("x")


def test_after_a_start_it_goes_on_with_the_boot_splash_s_look_once(tmp_path):
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "boot-cover").write_text("")
    for start, wanted in (("a", "boot"), ("b", "login")):       # b: after signing out, or a crash
        folder = tmp_path / start
        folder.mkdir()
        (folder / "run").symlink_to(tmp_path / "run")
        said, _out, covers = cage_wrapper(folder, person="root")
        assert "KITE_COVER=%s/%s-%%ux%%u.cover" % (covers, wanted) in said


def test_a_phone_goes_on_with_its_own_start_screen(tmp_path):
    """/usr/share/kite/start: kite-splash is told that it is a start, and each later sign-in has the page's own picture."""
    start = tmp_path / "start"
    start.mkdir()
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "boot-cover").write_text("")
    text = read(SHELL, "kite-greeter-cage")
    splash = tmp_path / "kite-splash"
    splash.write_text('#!/bin/sh\necho "$*" >> "%s"\n' % (tmp_path / "told"))
    splash.chmod(0o755)
    script = tmp_path / "wrapper"
    script.write_text(text.replace("/usr/lib/kite/compositor/kite-splash", str(splash)))
    (tmp_path / "covers").mkdir()
    (tmp_path / "covers" / "login-1x1.cover").write_text("x")
    env = {"PATH": str(tmp_path / "bin") + ":" + os.environ["PATH"], "KITE_START_DIR": str(start), "KITE_BOOT_RUN": str(tmp_path / "run"),
           "KITE_COVER_DIR": str(tmp_path / "covers"), "KITE_KEYBOARD_FILE": str(tmp_path / "none")}
    (tmp_path / "bin").mkdir()
    for name in ("cage", "systemd-cat"):
        (tmp_path / "bin" / name).write_text("#!/bin/sh\nexit 0\n")
        (tmp_path / "bin" / name).chmod(0o755)
    for _again in range(2):
        subprocess.run(["sh", str(script)], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True)
    assert (tmp_path / "told").read_text().splitlines() == [
        "--start %s/boot-%%ux%%u.cover" % start, "%s/login-%%ux%%u.cover" % (tmp_path / "covers")]


def test_without_a_journal_the_login_screen_still_comes(tmp_path):
    said, _out, _covers = cage_wrapper(tmp_path, journal=1)
    assert said.startswith("cage -s -d -- /usr/lib/kite/shell/kite-greeter ")


@pytest.mark.parametrize("tone, wanted", [("7a7585\n", b"\033]P07a7585\033[?25l"), (None, b""),
                                          ("\033]0;x\n", b""), ("7a75857\n", b""), ("", b"")])
def test_only_a_colour_reaches_the_console(tmp_path, tone, wanted):
    if not shutil.which("script"):
        pytest.skip("no script(1)")
    _said, out, _covers = cage_wrapper(tmp_path, tone, terminal=True)
    assert out == wanted


def test_the_session_takes_no_other_picture_from_its_environment():
    text = read(SHELL, "kite-session")
    part = text[text.index("case ${KITE_COVER:-} in"):text.index("export KITE_COVER") + len("export KITE_COVER")]
    boot = "/var/cache/kite-cover/boot-%ux%u.cover"
    for given, wanted in (("/var/cache/kite-cover/welcome-%ux%u.cover", "/var/cache/kite-cover/welcome-%ux%u.cover"),
                          ("/tmp/x-%ux%u.cover", boot), ("", boot),
                          ("/var/cache/kite-cover/welcome-1x1.cover", boot)):
        got = subprocess.run(["sh", "-euc", part + '\nprintf %s "$KITE_COVER"'], env=dict(os.environ, KITE_COVER=given),
                             stdout=subprocess.PIPE).stdout.decode()
        assert got == wanted
    assert text.index("export KITE_COVER") < text.index("exec wayfire")


# -------------------------------------------------------- the boot splash --
@pytest.fixture
def theme(tmp_path):
    """The boot splash's theme as kite-plymouth-theme makes it, from a small stand-in for Debian's "spinner"."""
    source = tmp_path / "spinner"
    source.mkdir()
    (source / "spinner.plymouth").write_text(
        "[Plymouth Theme]\nName=Spinner\nModuleName=two-step\n\n[two-step]\nImageDir=/x\nHorizontalAlignment=.5\n"
        "VerticalAlignment=.7\nWatermarkVerticalAlignment=.96\n\n[boot-up]\nUseEndAnimation=false\n")
    for n in range(1, 4):
        ring = cairo.ImageSurface(cairo.FORMAT_ARGB32, 32, 32)
        cr = cairo.Context(ring)
        cr.set_source_rgb(1, 1, 1)
        cr.rectangle(8 * n, 0, 4, 32)
        cr.fill()
        ring.write_to_png(str(source / ("throbber-%04d.png" % n)))
    mark = cairo.ImageSurface(cairo.FORMAT_ARGB32, 60, 50)
    cr = cairo.Context(mark)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    mark.write_to_png(str(tmp_path / "mark.png"))
    out = str(tmp_path / "theme")
    subprocess.run(["sh", os.path.join(REPO, "packages", "kite-system", "usr", "lib", "kite", "kite-plymouth-theme"),
                    str(source), out, str(tmp_path / "mark.png")], check=True)
    return out


def test_the_boot_splash_s_picture_is_where_plymouth_draws_it(theme):
    still, spin, frames, step = pictures.boot_picture(1000, 800, theme, scale=1)
    assert (still.get_width(), still.get_height(), len(frames)) == (1000, 800, 3)
    assert spin == (484, 464, 32, 32)               # .5 * 1000 - 16, .6 * 800 - 16
    assert step == 667                              # plymouth's ring takes two seconds
    data = bytes_of(still)

    def pixel(x, y):
        at = 4 * (1000 * y + x)
        return data[at + 2], data[at + 1], data[at]
    assert pixel(0, 0) == pixel(0, 799) == pixel(469, 450) == (0, 0, 0)
    assert pixel(470, 450) == pixel(529, 499) == (255, 255, 255) != pixel(530, 499)     # the mark: .5 * 940, .6 * 750
    _still, spin, frames, _step = pictures.boot_picture(2000, 1600, theme, scale=2)
    assert spin == (968, 928, 64, 64) and frames[0].get_width() == 64


def test_the_ring_turns_under_the_name_on_every_screen(tmp_path):
    """The real picture: what is in it ends above the ring, wherever Plymouth puts both."""
    mark = cairo.ImageSurface.create_from_png(os.path.join(REPO, "packages/kite-system/usr/share/kite/plymouth/watermark.png"))
    data, stride = bytes(mark.get_data()), mark.get_stride()
    end = max(y for y in range(mark.get_height()) if any(data[y * stride:(y + 1) * stride]))
    gaps = set()
    for high in (600, 768, 900, 1080, 1200, 1440, 2160):
        ring = int(high * .6 - 16)
        gaps.add(ring - (int(high * .6 - mark.get_height() * .6) + end))
    assert min(gaps) > 30 and max(gaps) - min(gaps) <= 1


def test_it_is_twice_as_large_where_plymouth_does_it():
    def edid(width, height, cm_wide, cm_high):
        data = bytearray(128)
        data[21], data[22] = cm_wide, cm_high
        data[56], data[58] = width & 255, width >> 4 & 0xF0
        data[59], data[61] = height & 255, height >> 4 & 0xF0
        return bytes(data)
    assert pictures.splash_scale(2560, 1600, [edid(2560, 1600, 30, 19)]) == 2       # 216 dots per inch
    assert pictures.splash_scale(1920, 1200, [edid(1920, 1200, 30, 19)]) == 1       # 162
    assert pictures.splash_scale(1366, 768, [edid(1366, 768, 9, 5)]) == 1           # never on a low screen
    assert pictures.splash_scale(2560, 1600, [edid(1920, 1200, 13, 8), b""]) == 1   # another screen's


def handover(tmp_path, **more):
    """Runs kite-boot-handover with stand-ins for everything it calls. Returns (what they were told, in order; the
    terminal in front at the end; whether kite-greeter-cage is told to go on with the splash's look)."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    log = tmp_path / "log"
    log.write_text("")
    fb = tmp_path / "fb0"
    fb.mkdir()
    drm = tmp_path / "drm"
    for name, status, modes in (("card1-eDP-1", "connected\n", more.get("size", "1920x1080\n1024x768\n")),
                                ("card1-HDMI-A-1", more.get("second", "disconnected\n"), "2560x1440\n1920x1080\n"),
                                ("card1-DP-1", "disconnected\n", "")):
        (drm / name).mkdir(parents=True)
        (drm / name / "status").write_text(status)
        (drm / name / "modes").write_text(modes)
    (fb / "state").write_text("0\n")
    active = tmp_path / "active"
    active.write_text("tty1\n")
    (tmp_path / "covers").mkdir()
    (tmp_path / "run").mkdir()
    theme = tmp_path / "theme"
    theme.mkdir()
    (theme / "kite.plymouth").write_text("x")
    if more.get("made"):
        (tmp_path / "covers" / "boot-1920x1080.cover").write_text("x")
        os.utime(str(theme / "kite.plymouth"), (1, 1))
    (tmp_path / "greetd.toml").write_text("[terminal]\nvt = %s\n" % more.get("vt", 7))
    there = tmp_path / "login-screen"               # the login screen has a session on its terminal
    if more.get("greetd", "comes") == "comes":
        there.write_text("")
    state = {"comes": "active", "stuck": "active", "never": "failed"}[more.get("greetd", "comes")]

    def stand_in(name, body, quiet=""):
        (bin_ / name).write_text('#!/bin/sh\n%s echo "%s $*" >>"%s"\n%s\n' % (quiet, name, log, body))
        (bin_ / name).chmod(0o755)
    stand_in("plymouth", more.get("plymouth", "case $1 in --ping) exit %d ;; esac" % (0 if more.get("splash", True)
                                                                                     else 1)),
             '[ "$1" = --ping ] ||')
    stand_in("systemctl", 'case "$*" in *Job*) echo %s ;; *ActiveState*) %s ;; *NRestarts*) %s ;; restart*) %s ;; '
             'is-system-running) echo %s ;; esac'
             % ('0; [ -e "%s/asked" ] || echo 123; : >"%s/asked"' % (tmp_path, tmp_path)
                if state == "failed" or "active" in more else more.get("job", "123"),
                more.get("active", "echo " + state).replace("DIR", str(tmp_path)),
                more.get("restarts", "echo 0").replace("DIR", str(tmp_path)),
                more.get("restart", ":").replace("THERE", str(there)), more.get("system", "running")),
             'case $1 in show|is-system-running) ;; *) false ;; esac ||')
    stand_in("loginctl", 'case $1 in show-seat) echo "c1 3" ;; *) echo 2; echo; [ ! -e "%s" ] || echo 7 ;; esac' % there,
             "false &&")
    stand_in("setpriv", "exit %d" % more.get("make", 0))
    stand_in("logger", "", "false &&")
    stand_in("sleep", "exec /usr/bin/sleep 0.15", "false &&")         # its seconds go by faster
    stand_in("chown", "", "false &&")
    stand_in("chvt", more.get("chvt", 'echo "tty$1" >"%s"' % active).replace("ACTIVE", str(active))
             .replace("THERE", str(there)))
    stand_in("kite-splash", more.get("quiet", 'echo 1 >"%s"' % (fb / "state")))
    env = {"PATH": "%s:%s" % (bin_, os.environ["PATH"]), "KITE_COVER_DIR": str(tmp_path / "covers"),
           "KITE_BOOT_THEME": str(theme), "KITE_FB": str(fb), "KITE_BOOT_RUN": str(tmp_path / "run"),
           "KITE_ACTIVE_FILE": str(active), "KITE_SPLASH": str(bin_ / "kite-splash"),
           "KITE_PLYMOUTH_PID": str(tmp_path / "pid"), "KITE_BOOT_STEP": "0.6",
           "KITE_DRM": str(drm), "KITE_GREETD_CONF": str(tmp_path / "greetd.toml"),
           "KITE_BOOT_LONGEST": "1", "KITE_BOOT_AGAIN": "1", "KITE_BOOT_RESTARTED": "2", "KITE_BOOT_PACE": "1",
           "KITE_BOOT_STAYS": "2", "KITE_BOOT_MOST": "4"}
    began = time.monotonic()
    done = subprocess.run(["sh", os.path.join(SHELL, "kite-boot-handover")], env=env, check=True, timeout=30,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert time.monotonic() - began < 12                # the start waits for it, and for nothing after it
    assert done.stdout == b""
    before = log.read_text().splitlines()
    held = more.get("wait", 0.0)
    if held:                                            # what is done in the background, afterwards
        time.sleep(0.5 + 0.4 * held)
    flag = os.path.exists(str(tmp_path / "run" / "boot-cover"))
    return before, log.read_text().splitlines()[len(before):], active.read_text().strip(), flag


def test_the_boot_splash_ends_unseen_and_before_anything_else_starts(tmp_path):
    before, after, front, flag = handover(tmp_path, wait=1.5)
    assert before[0].startswith("setpriv --reuid=_greetd --regid=_greetd --init-groups python3 ")
    assert before[0].endswith(" --boot %s/theme 1920x1080" % tmp_path)
    assert before[1:] == ["kite-splash --vt 7 %s/covers/boot-%%ux%%u.cover" % tmp_path, "chvt 7",
                          "plymouth quit --retain-splash"]
    assert (after, front, flag) == ([], "tty7", True)       # the login screen came: nothing more is done


def test_its_picture_is_made_once(tmp_path):
    before, _after, _front, _flag = handover(tmp_path, made=True)
    assert [line.split()[0] for line in before] == ["kite-splash", "chvt", "plymouth"]


def test_a_second_screen_has_its_own(tmp_path):
    before, _after, _front, _flag = handover(tmp_path, made=True, second="connected\n")
    assert before[0].endswith(" --boot %s/theme 2560x1440" % tmp_path)


def test_the_command_that_makes_them(theme, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pictures, "FOLDER", str(tmp_path))
    assert pictures.main(["--boot", theme, "320x200", "400x300", "320x200"]) == 0
    assert pictures.read(str(tmp_path / "boot-320x200.cover"))[:2] == (320, 200)
    assert pictures.read(str(tmp_path / "boot-400x300.cover"))[5] == 667
    assert pictures.main(["--boot", theme, "0x5"]) == 1 and pictures.main(["--boot", str(tmp_path), "3x3"]) == 1
    assert pictures.main([]) == 2


@pytest.mark.parametrize("more", [{"job": "0"}, {"job": "\"\""}, {"make": 1}, {"quiet": ":"}, {"quiet": "/usr/bin/sleep 5"},
                                  {"vt": 2}, {"vt": "\"next\""}, {"chvt": "/usr/bin/sleep 5"}])
def test_the_boot_splash_ends_as_ever_when_something_does_not_work(tmp_path, more):
    before, _after, front, _flag = handover(tmp_path, **more)
    assert before[-1] == "plymouth quit" and front == "tty1"


def test_without_a_splash_nothing_is_done(tmp_path):
    assert handover(tmp_path, splash=False, wait=1.0) == ([], [], "tty1", False)


def plymouthd(tmp_path):
    """A program of that name that does not answer: stopped, as a slow computer or a fault leaves it."""
    program = tmp_path / "plymouthd"
    shutil.copy(shutil.which("sleep"), str(program))
    daemon = subprocess.Popen([str(program), "60"])
    os.kill(daemon.pid, signal.SIGSTOP)
    (tmp_path / "pid").write_text("%d\n" % daemon.pid)
    return daemon


@pytest.mark.parametrize("answers", ["/usr/bin/sleep 9", "[ $1 = --ping ] || /usr/bin/sleep 9"])
def test_a_boot_splash_that_does_not_answer_is_ended_and_the_start_goes_on(tmp_path, answers):
    daemon = plymouthd(tmp_path)
    try:
        before, _after, front, _flag = handover(tmp_path, made=True, plymouth=answers, wait=0.2)
        assert daemon.wait(timeout=5) == -signal.SIGKILL
        assert front == "tty7" and "chvt 7" in before       # the login page's picture is shown all the same
    finally:
        if daemon.poll() is None:
            daemon.kill()


def test_only_the_boot_splash_is_ended_by_force(tmp_path):
    other = subprocess.Popen(["sleep", "60"])
    try:
        (tmp_path / "pid").write_text("%d\n" % other.pid)
        handover(tmp_path, made=True, plymouth="[ $1 = --ping ] || exit 1", wait=0.2)
        assert other.poll() is None
    finally:
        other.kill()
        other.wait()


def test_a_login_screen_that_waits_for_its_terminal_gets_it(tmp_path):
    before, after, front, _flag = handover(
        tmp_path, made=True, greetd="stuck", wait=6,
        chvt='if [ -e ACTIVE.1 ]; then echo "tty$1" >ACTIVE; : >THERE; else : >ACTIVE.1; fi')
    assert before[-1] == "plymouth quit"                    # the first change of the terminal came to nothing
    assert [line for line in after if not line.startswith("plymouth")] == ["chvt 7"] and front == "tty7"


def test_greetd_is_started_again_once(tmp_path):
    _before, after, _front, _flag = handover(tmp_path, made=True, greetd="stuck", restart=": >THERE", wait=7)
    assert [line for line in after if not line.startswith("plymouth")] == \
        ["chvt 7", "systemctl restart --no-block greetd.service"]


def test_at_last_the_text_login_is_shown_and_greetd_never_started_in_a_loop(tmp_path):
    _before, after, front, _flag = handover(tmp_path, made=True, greetd="stuck", wait=12)
    assert [line for line in after if not line.startswith("plymouth")] == \
        ["chvt 7", "systemctl restart --no-block greetd.service", "chvt 1"]
    assert front == "tty1"


def test_a_greetd_that_has_given_up_is_not_waited_for(tmp_path):
    _before, after, front, _flag = handover(tmp_path, made=True, greetd="never", wait=4)
    assert (after, front) == (["chvt 1"], "tty1")


def test_a_login_screen_that_ends_at_every_start_has_not_come(tmp_path):
    # greetd's own limit: it is started again a few times and has given up then
    count = 'n=$(cat DIR/n 2>/dev/null || echo 0); echo $((n + 1)) >DIR/n; echo $n'
    _before, after, front, _flag = handover(tmp_path, made=True, wait=9, restarts=count,
                                            active='if [ "$(cat DIR/n)" -ge 4 ]; then echo failed; else echo active; fi')
    assert (after, front) == (["chvt 1"], "tty1")


def test_one_that_comes_and_goes_for_ever_is_stopped_at_last(tmp_path):
    count = 'n=$(cat DIR/n 2>/dev/null || echo 0); echo $((n + 1)) >DIR/n; echo $n'
    _before, after, front, _flag = handover(tmp_path, made=True, wait=26, restarts=count)
    assert [line for line in after if not line.startswith("plymouth")] == \
        ["chvt 7", "systemctl restart --no-block greetd.service", "systemctl stop --no-block greetd.service", "chvt 1"]
    assert front == "tty1"


@pytest.mark.parametrize("step", ["chvt 7", "systemctl restart --no-block greetd.service"])
def test_somebody_who_signs_in_elsewhere_meanwhile_stays_there(tmp_path, step):
    more = {"chvt": 'echo "tty$1" >ACTIVE; [ ! -e ACTIVE.1 ] || echo tty2 >ACTIVE; : >ACTIVE.1'} if "chvt" in step \
        else {"restart": 'echo tty2 >"%s"' % (tmp_path / "active")}
    _before, after, front, _flag = handover(tmp_path, made=True, greetd="stuck", wait=12, **more)
    assert [line for line in after if not line.startswith("plymouth")][-1] == step and front == "tty2"


def test_nothing_is_done_once_the_computer_is_switched_off(tmp_path):
    _before, after, front, _flag = handover(tmp_path, made=True, greetd="never", wait=4, system="stopping")
    assert (after, front) == ([], "tty7")


def test_a_damaged_picture_is_made_again_at_once(tmp_path):
    shown = '[ ! -e "%s" ] || echo 1 >"%s"; : >"%s"' % (tmp_path / "once", tmp_path / "fb0" / "state",
                                                       tmp_path / "once")
    before, _after, front, _flag = handover(tmp_path, made=True, quiet=shown)
    assert [line.split()[0] for line in before] == ["kite-splash", "setpriv", "kite-splash", "chvt", "plymouth"]
    assert before[1].endswith(" --mend %s/theme 1920x1080" % tmp_path) and front == "tty7"
    other = tmp_path / "other"
    other.mkdir()
    before, _after, front, _flag = handover(other, made=True, quiet=":", make=1)
    assert [line.split()[0] for line in before] == ["kite-splash", "setpriv", "plymouth"]       # nothing to mend
    assert front == "tty1"


@pytest.mark.parametrize("harm", ["short", "huge", "link", "pipe", "folder", "none"])
def test_only_a_damaged_picture_is_mended_and_no_link_is_followed(theme, tmp_path, monkeypatch, capsys, harm):
    monkeypatch.setattr(pictures, "FOLDER", str(tmp_path / "covers"))
    os.makedirs(pictures.FOLDER)
    assert pictures.main(["--boot", theme, "320x200"]) == 0
    target, secret = pictures.path("boot", 320, 200), tmp_path / "secret"
    secret.write_text("x" * os.path.getsize(target))
    if harm == "short":
        os.truncate(target, 1000)
    elif harm == "huge":
        os.truncate(target, 40 << 30)                       # it is never read into memory
    elif harm != "none":
        os.unlink(target)
        {"link": lambda: os.symlink(str(secret), target), "pipe": lambda: os.mkfifo(target),
         "folder": lambda: os.mkdir(target)}[harm]()
    assert pictures.sane(target, 320, 200) is (harm == "none")
    assert (pictures.read(target) is None) is (harm != "none")
    assert pictures.main(["--mend", theme, "320x200"]) == (1 if harm in ("none", "folder") else 0)
    assert pictures.sane(target, 320, 200) is (harm != "folder")
    assert secret.read_text() == "x" * len(secret.read_text()) and secret.stat().st_size > 0


def test_nobody_is_taken_away_from_another_terminal(tmp_path):
    _before, after, front, _flag = handover(tmp_path, made=True, greetd="stuck", wait=6, chvt="echo tty2 >ACTIVE")
    assert (after, front) == ([], "tty2")


def test_nothing_starts_while_the_boot_splash_still_has_its_terminal():
    """getty@tty1 hangs that terminal up; plymouthd could then not let go of it, and greetd waited for ever
    (review, 2026-12-24). They start after plymouth-quit-wait.service, which has to stay Debian's."""
    units = os.path.join(PKG, "usr", "lib", "systemd", "system")
    ending = read(units, "plymouth-quit.service.d", "kite.conf")
    assert "ExecStart=\nExecStart=-/bin/sh -c 'sh /usr/lib/kite/shell/kite-boot-handover || plymouth quit'" in ending
    assert not os.path.exists(os.path.join(units, "plymouth-quit-wait.service.d"))
    text = read(SHELL, "kite-boot-handover")
    limits = sum(int(n) + 1 for n in (3, 2, 5, 2, 5, 2, 2, 5))      # each step's limit, and a second to be ended
    assert int(re.search(r"TimeoutStartSec=(\d+)", ending).group(1)) > limits
    code = re.sub(r"(?m)^\s*#.*$", "", text)
    calls = [line for line in code.splitlines()
             if re.search(r'plymouth (quit|--ping)|systemctl |loginctl |chvt |setpriv |"\$SPLASH" --', line)]
    assert len(calls) >= 14
    for call in calls:
        assert "within " in call, call                      # nothing is waited for without a limit


def test_the_console_may_be_kept_from_drawing_by_the_group_video_only():
    rule = read(PKG, "usr", "lib", "udev", "rules.d", "74-kite-splash.rules")
    assert 'RUN+="/bin/chgrp video /sys%p/state", RUN+="/bin/chmod g+w /sys%p/state"' in rule
    splash = read(SRC, "src", "kite-splash.c")
    assert int(re.search(r"#define QUIET (\d+)u", splash).group(1)) <= 10000
    keeper = splash[splash.index("This one only waits"):splash.index("signal(SIGBUS, quit);")]
    assert "waitpid(child" in keeper and "console_quiet(state_open(device), 0)" in keeper
    assert "= KEEPER;" in splash and "alarm(until_off ? (unsigned)limit + KEEPER : keeper_for);" in keeper and \
        "kill(child, SIGKILL);" in keeper         # one that stands still, too
    assert int(re.search(r"#define KEEPER (\d+)u", splash).group(1)) * 1000 > \
        int(re.search(r"#define QUIET (\d+)u", splash).group(1))


def test_the_console_is_not_given_back_while_the_computer_goes_off():
    """--until-off: not when the program is ended with all others, and not while the shutdown screen has the screen."""
    splash = read(SRC, "src", "kite-splash.c")
    assert "if (taken && *quiet && !until_off)" in splash and "if (hush && !until_off && (now - begun >= quiet_for))" in splash
    assert "if (*quiet && !until_off)" in splash[splash.index("This one only waits"):]
    draw = read(SRC, "tests", "kite-splash-draw.c")                     # what it does is tried there
    assert "until_the_end();" in draw[draw.index("int main("):]


def test_the_picture_is_drawn_again_when_the_console_gets_the_screen():
    """What was written while a compositor had it is in memory only (stripes, then a ring without its kite)."""
    splash = read(SRC, "src", "kite-splash.c")
    got = splash[splash.index("the console has the screen, %s"):]
    assert got.index("whole = 1;") < got.index("settled = starting ? SETTLES : 0;") < got.index("taken = 0;")


def test_a_newer_splash_answers_for_the_quiet_console_before_it_gets_it():
    splash = read(SRC, "src", "kite-splash.c")
    part = splash[splash.index("static int splash_once("):splash.index("static void awake(")]
    assert part.index("*quiet = 1;") < part.index("turn_take(fd)")


def test_the_journal_holds_nobody_up():
    for text in (read(SRC, "src", "kite-splash.c"), read(SRC, "src", "kite-cover.cpp"),
                 read(REPO, "patches", "cage", "02-kite-fade.patch"),
                 read(REPO, "patches", "wayfire", "08-login-journal.patch")):
        assert "SOCK_NONBLOCK" in text and "syslog(LOG" not in text
    greeter = read(SHELL, "kite-greeter")
    assert "journal.setblocking(False)" in greeter[greeter.index("def say("):greeter.index("def load_state(")]


def test_the_login_page_asks_only_the_compositor_that_knows_the_signal():
    greeter = read(SHELL, "kite-greeter")
    leaving = greeter[greeter.index("def leave(self):"):greeter.index("def gone(self):")]
    assert leaving.index('os.environ.get("KITE_CAGE")') < leaving.index("os.kill(os.getppid(), signal.SIGUSR1)")
    assert "GLib.timeout_add(COVER_LIMIT, self.gone)" in leaving
    patch = read(REPO, "patches", "cage", "02-kite-fade.patch")
    assert '+\t\t\tsetenv("KITE_CAGE", "1", true);' in patch and "+\t\t\tkill(server->client_pid, SIGUSR1);" in patch
    wrapper = read(SHELL, "kite-greeter-cage")
    assert 'KITE_COVER_LEAVE="$COVERS/welcome-%ux%u.cover"' in wrapper


# ------------------------------------------------------------- the shell --
class Plugin:
    """kite-cover, as far as its IPC goes."""

    def __init__(self, monkeypatch, *states):
        self.asked, self.states = [], list(states)
        wf_fake.answer_with(monkeypatch, cover.wf, self.call)
        monkeypatch.setattr(cover.time, "sleep", lambda s: None)

    def call(self, method, data=None, timeout=None):
        self.asked.append((method.split("/")[1], data))
        if not self.states:
            raise cover.wf.Error("no such method")
        if method.endswith("/state"):
            return self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {"result": "ok"}


OPEN, COMING, COVERED = ({"active": a, "covered": c} for a, c in ((False, False), (True, False), (True, True)))


def test_hold_waits_until_the_screen_is_covered(monkeypatch):
    plugin = Plugin(monkeypatch, COMING, COMING, COVERED)
    assert cover.hold(limit=900) is True
    assert [what for what, _ in plugin.asked] == ["hold", "state", "state", "state"]
    assert plugin.asked[0][1] == {"limit": 900}


def test_a_screen_that_is_off_holds_nothing_up(monkeypatch):
    plugin = Plugin(monkeypatch, COMING)
    assert cover.hold(wait=0.02) is False
    assert plugin.asked[-1] == ("release", {"delay": 0, "fade": 0})     # and nothing is left behind


def test_without_the_plug_in_nothing_waits(monkeypatch):
    Plugin(monkeypatch)
    assert cover.hold() is False
    assert cover.release() is False
    assert cover.gone() is True
    assert cover.goodbye() is False
    assert cover.ready(lambda: pytest.fail("must not be called")) is None


def test_a_shell_that_starts_again_later_leaves_the_screen_alone(monkeypatch):
    plugin = Plugin(monkeypatch, OPEN)
    assert cover.ready(lambda: None) is None
    assert [what for what, _ in plugin.asked] == ["state"]


def test_signing_out_shows_the_login_page_s_picture_with_its_own_words(monkeypatch, tmp_path):
    monkeypatch.setattr(pictures, "FOLDER", str(tmp_path / "covers"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    os.makedirs(str(tmp_path / "covers"))
    os.makedirs(str(tmp_path / "run"))
    still, spin = picture(400, 300), (180, 100, 40, 40)
    pictures.write(pictures.path("login", 400, 300), 400, 300, still, spin, pictures.ring_frames(still, spin, 1.0))
    pictures.save_person("root", str(tmp_path / "covers"))
    said = []
    monkeypatch.setattr(pictures, "words", lambda s, p, scale, text: said.append((p, scale, text)))
    plugin = Plugin(monkeypatch, OPEN, COVERED)
    assert cover.goodbye() is True
    assert said == [(spin, 1.0, "Signing out")]
    shown = [data for what, data in plugin.asked if what == "show"][0]
    assert shown["file"] == str(tmp_path / "run" / "kite" / "cover" / "goodbye-%ux%u.cover")
    assert os.path.isfile(shown["file"].replace("%ux%u", "400x300"))
    pictures.save_person("nobody-of-that-name", str(tmp_path / "covers"))
    assert cover.goodbye() is False
    # nobody has signed in at the login page yet (an automatic sign-in): on the boot splash's look
    os.rename(pictures.path("login", 400, 300), pictures.path("boot", 400, 300))
    del said[:]
    Plugin(monkeypatch, OPEN, COVERED)
    assert cover.goodbye() is True and [text for _spin, _scale, text in said] == ["Signing out"]


def test_the_last_picture_of_a_session_outlives_it(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(subprocess, "run", lambda command, **k: ran.append(command) or
                        subprocess.CompletedProcess(command, 0))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("XDG_VTNR", "7")
    monkeypatch.setattr(cover, "SPLASH", "/bin/sh")
    assert cover.last() is False and ran == []                  # no picture was shown: nothing to go on with
    folder = tmp_path / "kite" / "cover"
    folder.mkdir(parents=True)
    (folder / "goodbye-1x1.cover").write_text("x")
    assert cover.last() is True
    assert ran[0][:2] == ["systemd-run", "--user"] and "--setenv=XDG_VTNR=7" in ran[0]
    assert ran[0][-2:] == ["/bin/sh", str(folder / "goodbye-%ux%u.cover")]
    quick = read(SHELL, "kiteshell", "quick.py")
    ending = quick[quick.index("def sign_out("):]
    assert ending.index("cover.goodbye()") < ending.index("before_session_end_command()") < \
        ending.index("cover.last()") < ending.index("for command in session_end_commands(")


def test_the_desktop_is_shown_before_the_parts_nobody_sees_are_started():
    text = read(SHELL, "kiteshell", "app.py")
    modules = re.search(r"^MODULES = \((.*?)\)", text, re.S | re.M).group(1)
    seen = re.findall(r'"(\w+)"', re.search(r"^SEEN = \((.*?)\)", text, re.M).group(1))
    assert re.findall(r'"(\w+)"', modules)[:len(seen)] == seen


# ------------------------------------------------------------ compositor --
def test_the_plug_in_is_loaded_described_and_required():
    meson = read(SRC, "meson.build")
    assert "'kite-cover'" in meson and "test('cover-state'" in meson and "test('kite-splash-draw'" in meson
    assert '("kite-cover", "ipc")' in read(PKG, "usr", "bin", "kite-shell-config")
    version = tuple(map(int, re.search(r"version: '([\d.]+)'", meson).group(1).split(".")))
    wants = re.search(r"kite-wayfire-plugins \(>= ([\d.]+)\)", read(PKG, "DEBIAN", "control")).group(1)
    assert version >= tuple(map(int, wants.split("."))) >= (0, 5, 40)


def test_the_pointer_comes_back_when_a_cover_goes_by_itself():
    code = re.sub(r"//.*", "", read(SRC, "src", "kite-cover.cpp"))
    going = code[code.index("void go()"):code.index("void redraw()")]
    assert going.index("end();") < going.index("on_gone();")
    assert "on_gone = [this] () { hide_cursor(cursor_hidden && any()); };" in code
    assert code.count("hide_cursor(cursor_hidden && any());") == 4      # and with a screen that comes or goes
    asked = code[code.index("release = [this] (nlohmann::json data)"):code.index("state = [this] (nlohmann::json)")]
    assert "hide_cursor(false)" not in asked                    # not over the picture that is still fading


def test_a_cover_over_a_cover_does_not_let_the_unfinished_desktop_through():
    code = re.sub(r"//.*", "", read(SRC, "src", "kite-cover.cpp"))
    show = code[code.index("void show("):code.index("void hold(")]
    assert show.index("const bool under_another = covered();") < show.index("end();\n") < \
        show.index("begin(what_t::PICTURE, under_another ? 0 : fade, limit);")


def test_no_cover_stays_for_ever():
    code = re.sub(r"//.*", "", read(SRC, "src", "kite-cover.cpp"))
    longest = int(re.search(r"LONGEST\s*=\s*(\d+)", code).group(1))
    assert longest <= 20000
    assert "LONGEST) : fallback" in code                    # what is asked for
    assert "clamp<int64_t>(limit, 100, START_MOST)" in code # and what is kept: a phone's start has a minute
    assert int(re.search(r"START_MOST\s*=\s*(\d+)", code).group(1)) <= 60000
    assert "clamp<int64_t>(atoll(limit), START_LIMIT, START_MOST) : START_LIMIT" in code
    assert "unsetenv(\"KITE_COVER\")" in code and "unsetenv(\"KITE_COVER_LIMIT\")" in code
    for source in ("first-frame.cpp",):
        patch = read(REPO, "patches", "wayfire", "02-first-frame.patch")
        assert source in patch and "output->commit_seq" in patch


def test_the_arithmetic():
    gxx = shutil.which("g++")
    if not gxx:
        pytest.skip("no compiler")
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        out = os.path.join(folder, "state")
        subprocess.run([gxx, "-std=c++17", "-I", os.path.join(SRC, "src"), "-o", out,
                        os.path.join(SRC, "tests", "cover-state.cpp")], check=True)
        assert subprocess.run([out], stdout=subprocess.DEVNULL).returncode == 0


def test_the_lock_screen_holds_fades_and_only_then_says_it_covers():
    text = read(SHELL, "kite-lock")
    assert text.index("self.held = not os.environ.get(") < text.index("self.lock.lock_lock()")
    said = text[text.index("def on_covered("):text.index("def announce(")]
    assert "GLib.timeout_add(fade + 30, self.when_seen," in said and "tell(" not in said
    assert "if not cover.gone() and time.monotonic() < end:" in said
    # before sleep nothing is held: the lock screen is what the computer sleeps and wakes with
    assert "not os.environ.get(\"KITE_LOCK_AT_ONCE\") and" in text[:text.index("self.lock.lock_lock()")]
    powerd = read(SHELL, "kiteshell", "powerd.py")
    assert "KITE_LOCK_AT_ONCE=1" in powerd
    before = powerd[powerd.index("def lock_before_sleep("):powerd.index("def watch_upower(")]
    assert "self.spawn_lock(finished, at_once=True)" in before
    leaving = text[text.index("held = cover.hold(limit=1500)"):]
    assert leaving.index("unlock_and_destroy()") < leaving.index("display.sync()") < leaving.index("cover.release(")
