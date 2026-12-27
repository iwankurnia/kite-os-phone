"""Clock on a phone: the ring from systemd's start to the answer, and the timers it asks
systemd for (a stand-in for systemctl and systemd-run writes down what it is asked)."""
import json
import os
import subprocess
import sys
import time

import pytest
from gi.repository import GLib
from rig import MOBILE, Rig

APPS = os.path.normpath(os.path.join(MOBILE, "..", "..", "..", "..", "..", "kite-shell", "usr", "lib", "kite", "apps"))
CLOCK = os.path.join(APPS, "kite-clock")
SHIM = """#!/bin/sh
echo "$(basename "$0") $*" >> "$KITE_LOG"
[ "$(basename "$0")" = systemd-run ] && [ -e "$KITE_LOG.norun" ] && exit 1
case "$*" in
    *WakeSystem*) [ -e "$KITE_LOG.nowake" ] && exit 1 ;;
    *is-active*) exit 3 ;;
    *restart*) [ -e "$KITE_LOG.nowake" ] && grep -q WakeSystem "$XDG_CONFIG_HOME"/systemd/user/kite-clock-alarm-*.timer && exit 1 ;;
esac
exit 0
"""


@pytest.fixture
def desk(tmp_path):
    shims = tmp_path / "bin"
    shims.mkdir()
    for name in ("systemctl", "systemd-run"):
        (shims / name).write_text(SHIM)
        (shims / name).chmod(0o755)
    one = Rig(env={"PATH": "%s:%s" % (shims, os.environ["PATH"]), "KITE_LOG": str(tmp_path / "asked"), "KITE_MOBILE": "1", "KITE_MOBILE_DIR": MOBILE,
                   "TZ": "Asia/Jakarta", "KITE_CLOCK_RING_S": "2", "KITE_SHELL_DIR": APPS + "/../shell"})
    one.asked = lambda: (tmp_path / "asked").read_text().splitlines() if (tmp_path / "asked").exists() else []
    one.tmp = tmp_path
    os.makedirs(one.env["XDG_CONFIG_HOME"] + "/kite", exist_ok=True)
    one.file = one.env["XDG_CONFIG_HOME"] + "/kite/clock.json"
    yield one
    text = one.log_text()
    one.close()
    assert "Traceback" not in text, text


def alarm(desk, ident="a1", ago=1, **more):
    """An alarm that is due now (or was AGO seconds ago: the minute it is in)."""
    due = time.time() - ago
    when = time.localtime(due + 7 * 3600 - time.localtime(due).tm_gmtoff)
    data = json.load(open(desk.file)) if os.path.exists(desk.file) else {"alarms": [], "timers": []}
    data["alarms"].append(dict({"id": ident, "hour": when.tm_hour, "minute": when.tm_min, "name": "Work", "days": [], "sound": "chimes",
                                "snooze": 10, "on": True}, **more))
    json.dump(data, open(desk.file, "w"))
    return data


def ring(desk, *args, **env):
    return desk.start([sys.executable, CLOCK, "--ring", *args], **env)


def data(desk):
    return json.load(open(desk.file))


def test_rings_and_is_stopped(desk):
    alarm(desk)
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    shown = desk.wait(lambda: desk.get("Alarm"), "the screen")
    assert (shown["title"], shown["snooze"], shown["kind"]) == ("Work", 10, "alarm")
    desk.wait(lambda: [e for e in desk.seen("buzz", "session") if e["event"] == "alarm-clock-elapsed"], "vibration")
    assert desk.seen("inhibit"), "nothing keeps the phone awake"
    second = ring(desk, "alarm", "a1")                              # systemd starts it twice: rings once
    assert second.wait(10) == 0 and desk.get("Alarm")["id"] == shown["id"]
    desk.calls("AlarmAnswer", "(us)", shown["id"], "dismiss")
    assert child.wait(10) == 0
    assert desk.get("Alarm") == {} and not data(desk)["alarms"][0]["on"]             # "only once" has had its turn
    desk.wait(lambda: desk.seen("still", "session"), "vibration ends")


def test_snooze_and_the_ring_after_it(desk):
    alarm(desk, days=[0, 1, 2, 3, 4, 5, 6])
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    shown = desk.wait(lambda: desk.get("Alarm"), "the screen")
    assert desk.calls("Key", "(s)", "volume-up") == (True,)
    assert child.wait(10) == 0 and shown
    run, = [a for a in desk.asked() if a.startswith("systemd-run")]
    assert "WakeSystem=true" in run and "Slice=session.slice" in run and "--ring alarm a1 --due" in run
    snoozed = data(desk)["snoozed"]["a1"]
    assert 590 < snoozed["until"] - time.time() < 601
    saved = data(desk)
    saved["snoozed"]["a1"]["until"] = int(time.time())                              # ten minutes later
    del saved["snoozed"]["a1"]["held"]
    json.dump(saved, open(desk.file, "w"))
    ring(desk, "alarm", "a1", "--due", str(saved["snoozed"]["a1"]["until"]), KITE_CLOCK_RING_S="60")
    assert desk.wait(lambda: desk.get("Alarm"), "it rings again")["text"].startswith("Snoozed from")


def visit(desk, folder):
    """The sign-in screen's side of the door (phonelock/ringing.py), as another process has it."""
    code = ("import sys; sys.path[:0] = [%r]\nfrom gi.repository import GLib\nfrom kiteclock import door\n"
            "loop = GLib.MainLoop()\n"
            "def told():\n    about = seen.Alarm\n    print('there' if about else 'gone', sorted((about or {}).items()), flush=True)\n"
            "    seen.do('AlarmAnswer', '(us)', 1, sys.argv[1]) if about else loop.quit()\n"
            "seen = door.Visitor(told)\nGLib.timeout_add(8000, loop.quit)\nloop.run()\n" % MOBILE)
    return lambda word: subprocess.Popen([sys.executable, "-c", code, word], env=dict(desk.env, KITE_ALARM_DOORS=folder), stdout=subprocess.PIPE, text=True)


@pytest.mark.parametrize("snooze, says, answer", [(10, "dismiss", "stop"), (10, "snooze", "snooze"), (0, "snooze", None)])
def test_the_sign_in_screen_stops_it(desk, tmp_path, snooze, says, answer):
    """Before the first sign-in: a door in /run, only while it rings, with no name on it."""
    own = tmp_path / "doors" / str(os.getuid())
    own.mkdir(parents=True)
    alarm(desk, snooze=snooze, days=[0, 1, 2, 3, 4, 5, 6])
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="4" if answer is None else "60", KITE_ALARM_DOORS=str(tmp_path / "doors"))
    door = desk.wait(lambda: [p for p in own.iterdir() if p.name.isdigit()], "the door")[0]
    assert door.is_socket() and door.stat().st_mode & 0o777 == 0o660
    heard = visit(desk, str(tmp_path / "doors"))(says).communicate(timeout=20)[0]
    assert "Work" not in heard and "('kind', 'alarm')" in heard and "gone" in heard, heard
    assert child.wait(10) == 0 and not list(own.iterdir()), "the door stays"
    assert ("a1" in (data(desk).get("snoozed") or {})) == (answer == "snooze")


def test_nobody_answers(desk):
    """It snoozes by itself three times before it gives up."""
    alarm(desk)
    due = []
    for turn in range(4):
        child = ring(desk, "alarm", "a1", *due, KITE_CLOCK_RING_S="0.8")
        assert child.wait(15) == 0
        if turn < 3:
            saved = data(desk)
            assert saved["snoozed"]["a1"]["round"] == turn + 1
            saved["snoozed"]["a1"]["until"] = int(time.time())
            del saved["snoozed"]["a1"]["held"]
            json.dump(saved, open(desk.file, "w"))
            due = ["--due", str(saved["snoozed"]["a1"]["until"])]
    assert "a1" not in data(desk)["snoozed"]
    assert [n["title"] for n in desk.notes()] == ["Missed alarm"]


def test_without_the_phones_service(desk):
    desk.service.kill()
    desk.service.wait()
    alarm(desk)
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    note = desk.wait(lambda: desk.notes(), "a notification to answer")[0]
    assert "snooze" in note["actions"] and desk.seen("buzz", "session")
    desk.start_service()                                                            # it comes back: the screen after all
    desk.wait(lambda: desk.get("Alarm"), "the screen")
    desk.wait(lambda: not desk.notes(), "no notification beside it")
    desk.calls("AlarmAnswer", "(us)", desk.get("Alarm")["id"], "dismiss")
    assert child.wait(10) == 0


def test_the_service_starts_anew_while_it_rings(desk):
    alarm(desk)
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    desk.wait(lambda: desk.get("Alarm"), "the screen")
    desk.service.kill()
    desk.service.wait()
    desk.wait(lambda: not desk.owned("session", "org.kiteos.Calls1"), "gone")
    desk.start_service()
    shown = desk.wait(lambda: desk.get("Alarm"), "the screen again")
    desk.calls("AlarmAnswer", "(us)", shown["id"], "dismiss")
    assert child.wait(10) == 0


def test_a_call_comes_first(desk):
    """During a call it only vibrates; the call's screen is over the alarm's."""
    desk.world("ring")
    t = desk.wait(lambda: desk.talk(ringing=True), "ringing")
    desk.calls("Answer", "(us)", t["id"], "")
    desk.wait(lambda: desk.talk(state="active"), "the call")
    alarm(desk)
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    shown = desk.wait(lambda: desk.get("Alarm"), "the alarm")
    desk.wait(lambda: [e for e in desk.seen("buzz", "session") if e["event"] == "alarm-clock-elapsed"], "vibration")
    assert desk.talk(state="active")
    desk.calls("AlarmAnswer", "(us)", shown["id"], "dismiss")
    assert child.wait(10) == 0 and desk.talk(state="active")


def test_late(desk):
    """The phone was starting: within ten minutes it still rings, later it says so."""
    alarm(desk, ago=5 * 60)
    ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    desk.wait(lambda: desk.get("Alarm"), "it rings")
    alarm(desk, "a2", ago=30 * 60)
    assert ring(desk, "alarm", "a2").wait(10) == 0
    desk.wait(lambda: [n for n in desk.notes() if n["title"] == "Missed alarm"], "it says so")


def test_timer(desk):
    json.dump({"alarms": [], "timers": [{"id": "b1", "name": "Tea", "total": 240, "left": 0, "deadline": time.time(), "unit": "x"}]},
              open(desk.file, "w"))
    child = ring(desk, "timer", "b1", KITE_CLOCK_RING_S="60")
    shown = desk.wait(lambda: desk.get("Alarm"), "the screen")
    assert (shown["kind"], shown["title"]) == ("timer", "Tea")
    desk.calls("AlarmAnswer", "(us)", shown["id"], "restart")
    assert child.wait(10) == 0
    assert 235 < data(desk)["timers"][0]["deadline"] - time.time() < 241


def test_a_timer_that_does_not_start_again(desk):
    (desk.tmp / "asked.norun").write_text("")
    json.dump({"alarms": [], "timers": [{"id": "b1", "name": "Tea", "total": 240, "left": 0, "deadline": time.time(), "unit": "x"}]},
              open(desk.file, "w"))
    child = ring(desk, "timer", "b1", KITE_CLOCK_RING_S="60")
    desk.calls("AlarmAnswer", "(us)", desk.wait(lambda: desk.get("Alarm"), "the screen")["id"], "restart")
    assert child.wait(10) == 0
    assert [n["title"] for n in desk.notes()] == ["The timer did not start"] and data(desk)["timers"][0]["deadline"] is None


def test_bedtime(desk):
    alarm(desk, "e1", kind="bedtime", quiet=True, days=[0, 1, 2, 3, 4, 5, 6], name="Bedtime")
    later = time.time() + 8 * 3600
    alarm(desk, "a1", ago=-8 * 3600, days=[0, 1, 2, 3, 4, 5, 6])
    assert ring(desk, "alarm", "e1").wait(10) == 0
    note = desk.wait(lambda: desk.notes(), "a word")[0]
    assert note["title"] == "Time to sleep" and time.strftime("%H:%M", time.gmtime(later + 7 * 3600)) in note["body"]
    quiet = desk.env["XDG_CONFIG_HOME"] + "/kite/notifications.json"
    assert json.load(open(quiet))["do-not-disturb"] is True
    assert ring(desk, "alarm", "morning").wait(10) == 0
    assert json.load(open(quiet))["do-not-disturb"] is False


def test_the_phone_restarts_in_a_quiet_night(desk):
    """systemd has forgotten the morning by then, and Do not disturb stands on the disk: it must not stay on for ever."""
    alarm(desk, "e1", kind="bedtime", quiet=True, days=[0, 1, 2, 3, 4, 5, 6], name="Bedtime")
    alarm(desk, "a1", ago=-8 * 3600, days=[0, 1, 2, 3, 4, 5, 6])
    folder = desk.env["XDG_CONFIG_HOME"] + "/kite/"

    def quiet():
        return json.load(open(folder + "notifications.json"))["do-not-disturb"]

    def restart():
        assert desk.start([sys.executable, CLOCK, "--restore"]).wait(15) == 0
        return [a for a in desk.asked() if a.startswith("systemd-run") and "--ring alarm morning" in a]
    assert ring(desk, "alarm", "e1").wait(10) == 0 and quiet()
    assert len(restart()) == 2 and quiet(), "the morning is set again"
    json.dump({"until": int(time.time()) - 60}, open(folder + "bedtime-quiet", "w"))
    restart()
    assert not quiet() and not os.path.exists(folder + "bedtime-quiet"), "it was off all morning"
    # who has Do not disturb on anyway keeps it
    json.dump({"do-not-disturb": True}, open(folder + "notifications.json", "w"))
    assert ring(desk, "alarm", "e1").wait(10) == 0
    assert ring(desk, "alarm", "morning").wait(10) == 0 and quiet()


def units(desk, code):
    return subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, %r)\nfrom kiteapps import clockdata as cd\n%s" % (APPS, code)],
                          env=desk.env, check=True, stdout=subprocess.PIPE, text=True).stdout


def test_systemd_wakes_the_phone(desk):
    alarm(desk)
    assert units(desk, "print(cd.sync_units(cd.load()['alarms'])[2])").strip() == "True"
    folder = desk.env["XDG_CONFIG_HOME"] + "/systemd/user/"
    assert "WakeSystem=true" in open(folder + "kite-clock-alarm-a1.timer").read()
    assert "Slice=session.slice\n" in open(folder + "kite-clock-alarm-a1.service").read()       # no app: never paused


def test_systemd_may_not_set_the_clock_chip(desk):
    """Then the timer is made without it: an alarm that rings only while the phone is awake,
    or is woken by kite-powerd, and not one that systemd refused."""
    (desk.tmp / "asked.nowake").write_text("")
    alarm(desk)
    assert units(desk, "print(cd.sync_units(cd.load()['alarms'])[2])").strip() == "True"
    folder = desk.env["XDG_CONFIG_HOME"] + "/systemd/user/"
    assert "WakeSystem" not in open(folder + "kite-clock-alarm-a1.timer").read()
    assert units(desk, "print(cd.schedule('u', 1, 'alarm', 'a1', 'x'))").strip() == "True"


def test_after_a_restart(desk):
    alarm(desk, days=[0, 1, 2, 3, 4, 5, 6])
    alarm(desk, "a2")
    saved = data(desk)
    now = time.time()
    saved["snoozed"] = {"a1": {"until": now + 300, "unit": "gone"}, "a2": {"until": now - 7200, "unit": "gone"}}
    saved["timers"] = [{"id": "b1", "name": "Tea", "total": 240, "left": 0, "deadline": now + 60, "unit": "gone"}]
    json.dump(saved, open(desk.file, "w"))
    assert desk.start([sys.executable, CLOCK, "--restore"]).wait(15) == 0
    runs = [a for a in desk.asked() if a.startswith("systemd-run")]
    assert len(runs) == 2 and any("--ring alarm a1" in r for r in runs) and any("--ring timer b1" in r for r in runs)
    assert "a2" not in data(desk)["snoozed"]
    desk.wait(lambda: [n for n in desk.notes() if n["title"] == "Missed alarm"], "the one that is long over")


def test_a_laptop_sees_nothing_of_it(desk):
    desk.env["KITE_MOBILE"] = "0"
    alarm(desk)
    assert "WakeSystem" not in units(desk, "print(cd.timer_text(cd.load()['alarms'][0]))")
    assert units(desk, "import time; print(cd.ring_or_missed(time.time() - 300, time.time()))").strip() == "missed"


def test_silent_mode(desk):
    folder = desk.env["XDG_CONFIG_HOME"] + "/kite/"
    with open(folder + "shell.ini", "w") as f:
        f.write("[kite-shell]\nring_mode = silent\n")
    desk.wait(lambda: desk.get("RingMode") == "silent", "the shell's switch is followed")
    alarm(desk, silent=False)
    desk.env["KITE_PHONE_SINK"] = "filesink location=%s" % (desk.tmp / "heard")
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    shown = desk.wait(lambda: desk.get("Alarm"), "the screen")
    desk.spin(0.6)
    assert not (desk.tmp / "heard").exists()
    desk.calls("AlarmAnswer", "(us)", shown["id"], "dismiss")
    child.wait(10)
    alarm(desk, "a2")
    ring(desk, "alarm", "a2", KITE_CLOCK_RING_S="60")
    desk.wait(lambda: (desk.tmp / "heard").exists(), "it rings on silent, as it should")
    assert GLib


def test_a_full_disk(desk):
    """Nothing can be written: it rings, and is stopped."""
    alarm(desk)
    child = desk.start(["bash", "-c", "ulimit -f 0; trap '' XFSZ; exec %s %s --ring alarm a1 2>/dev/null" % (sys.executable, CLOCK)], KITE_CLOCK_RING_S="60")
    shown = desk.wait(lambda: desk.get("Alarm"), "the alarm")
    desk.calls("AlarmAnswer", "(us)", shown["id"], "dismiss")
    assert child.wait(10) == 0


def test_settings_without_room(desk):
    """They live in memory until there is room again; a timer is one of them."""
    alarm(desk)
    code = """
from kiteapps import common
real = common.save_json
def full(path, data, sync=False):
    if path == cd.settings_path():
        raise OSError(28, "No space left on device")
    real(path, data)
common.save_json = full
data = cd.load()
data["timers"] = [cd.new_timer(60, "Tea")]
try:
    cd.save(data)
except OSError:
    print("said so", [t["name"] for t in cd.load()["timers"]], len(cd.load()["alarms"]))
common.save_json = real
cd.save(cd.load())
import os
print(os.path.exists(cd.spare_path()), [t["name"] for t in cd.load()["timers"]])"""
    assert units(desk, code).splitlines() == ["said so ['Tea'] 1", "False ['Tea']"]


def test_a_file_that_cannot_be_read(desk):
    """systemd knows of an alarm: it rings without its name."""
    with open(desk.file, "w") as f:
        f.write('{"alarms": [{"id": "a1", "ho')
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    shown = desk.wait(lambda: desk.get("Alarm"), "the alarm")
    assert shown["title"] == "Alarm"
    desk.calls("AlarmAnswer", "(us)", shown["id"], "dismiss")
    assert child.wait(10) == 0
    assert open(desk.file).read().startswith('{"alarms": [{"id": "a1", "ho')         # not written over
    # one that was deleted, and whose timer comes once more, does not
    json.dump({"alarms": [], "timers": []}, open(desk.file, "w"))
    assert ring(desk, "alarm", "a1").wait(10) == 0 and desk.get("Alarm") == {}


def test_systemd_does_not_take_the_snooze(desk):
    """Somebody has turned over to sleep on: it rings again all the same."""
    (desk.tmp / "asked.norun").write_text("")
    alarm(desk)
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60", KITE_TEST_SPEED="0.004")
    shown = desk.wait(lambda: desk.get("Alarm"), "the alarm")
    desk.calls("AlarmAnswer", "(us)", shown["id"], "snooze")
    desk.wait(lambda: not desk.get("Alarm"), "quiet")
    assert child.poll() is None
    again = desk.wait(lambda: desk.get("Alarm"), "it rings again", 15)
    assert again["text"].startswith("Snoozed from")
    desk.calls("AlarmAnswer", "(us)", again["id"], "dismiss")
    assert child.wait(10) == 0


def test_the_service_dies_in_a_call_that_kept_it_quiet(desk):
    desk.world("ring")
    t = desk.wait(lambda: desk.talk(ringing=True), "ringing")
    desk.calls("Answer", "(us)", t["id"], "")
    desk.wait(lambda: desk.talk(state="active"), "the call")
    alarm(desk)
    heard = desk.tmp / "heard"
    desk.env["KITE_PHONE_SINK"] = "filesink location=%s" % heard
    child = ring(desk, "alarm", "a1", KITE_CLOCK_RING_S="60")
    desk.wait(lambda: desk.get("Alarm"), "the alarm")
    desk.spin(0.8)
    if heard.exists():                                              # it began before it had heard of the call
        heard.unlink()
    desk.spin(0.5)
    assert not heard.exists()
    desk.service.kill()
    desk.service.wait()
    desk.wait(lambda: heard.exists(), "it rings aloud", 10)
    child.kill()


def test_the_day_summer_time_begins(desk):
    """systemd leaves out a time that does not exist that day."""
    desk.env["TZ"] = "Europe/Berlin"
    code = """
import datetime, subprocess, zoneinfo
tz = zoneinfo.ZoneInfo("Europe/Berlin")
now = datetime.datetime(2027, 3, 27, 12, tzinfo=tz)
alarm = cd.new_alarm(2, 30, days=range(7))
print(cd.skipped(alarm, now, tz), cd.skipped(cd.new_alarm(2, 30, days=[0]), now, tz), cd.skipped(cd.new_alarm(7, 0, days=range(7)), now, tz))
print(cd.skipped(alarm, now, zoneinfo.ZoneInfo("Asia/Jakarta")), cd.next_ring(alarm, now, tz).strftime("%d %H:%M"))
print(cd.timer_text(alarm).count("OnCalendar="), flush=True)
for when in ["*-*-* 02:30:00"] + cd.skipped(alarm, now, tz)[:1]:
    subprocess.run(["systemd-analyze", "calendar", "--base-time=2027-03-27 12:00", when], check=True)"""
    out = units(desk, code)
    lines = out.splitlines()
    assert lines[0] == "['2027-03-28 03:30:00', '2028-03-26 03:30:00'] [] []" and lines[1] == "[] 28 03:30" and int(lines[2]) >= 2
    if "Next elapse" in out:
        assert "Mon 2027-03-29 02:30" in out and "Sun 2027-03-28 03:30" in out


# ----------------------------------------------------- the clock is set --
COUNTS = """
import os, time
cd.on_phone()
from kiteapps import clockring
from kiteclock import ring
class Ran(list):                                        # what systemctl and systemd-run were told
    def __init__(self): self.clear()
    def clear(self): open(os.environ["RAN"], "w").close()
    def lines(self): return [line.split("|") for line in open(os.environ["RAN"]).read().splitlines()]
ran = Ran()
def started(): return [a for a in ran.lines() if a[0] == "systemd-run"]
def stopped(): return [a[-1] for a in ran.lines() if a[:3] == ["systemctl", "--user", "stop"]]
def shift(seconds):                                     # as if somebody set the clock
    before = time.time
    time.time = lambda: before() + seconds
"""


def countdown(desk, code):
    tools = desk.tmp / "tools"
    tools.mkdir()
    for name in ("systemctl", "systemd-run"):
        (tools / name).write_text("#!/bin/sh\nIFS='|'\nprintf '%s\\n' \"${0##*/}|$*\" >> \"$RAN\"\n")
        (tools / name).chmod(0o755)
    desk.env.update(RAN=str(tools / "ran"), PATH="%s:%s" % (tools, desk.env["PATH"]))
    return units(desk, COUNTS + code)


def test_a_countdown_and_the_clock(desk):
    """Put forward by an hour and back by two: the timer and the snooze go on for as long as they would have."""
    out = countdown(desk, """
data = cd.load()
timer, alarm = cd.new_timer(240, "Tea"), cd.new_alarm(7, 0)
data.update(timers=[timer], alarms=[alarm])
cd.timer_start(timer, time.time())
assert clockring.snooze(data, alarm["id"], 10, time.time())
cd.save(data)
ran.clear()
assert ring.clock_set() == 0 and not ran.lines()                # nothing is as it should not be
for hours in (1, -2):
    unit, end = timer["unit"], timer["deadline"]
    shift(hours * 3600)
    left = cd.timer_left(cd.load()["timers"][0], time.time())
    assert 230 < left <= 240, left
    ran.clear()
    if hours > 0:                                       # systemd takes the time for passed, and rings at once
        assert ring.main(["timer", timer["id"], "--due", str(int(round(end)))]) == 0
    else:
        ring.clock_set()
    timer = cd.load()["timers"][0]
    assert timer["unit"] != unit and unit + ".timer" in stopped()
    assert abs(timer["deadline"] - time.time() - 240) < 10 and cd.timer_state(timer, time.time()) == "running"
    dues = sorted(int(a[-1]) - time.time() for a in started())
    assert len(dues) == 2 and 225 < dues[0] < 242 and 580 < dues[1] < 602, dues
    snoozed = cd.load()["snoozed"][alarm["id"]]
    assert 580 < snoozed["until"] - time.time() < 602
# and now each rings when its time has come, by the clock as it is
data = cd.load()
timer = data["timers"][0]
plan = clockring.prepare("timer", timer["id"], round(timer["deadline"]), timer["deadline"] + 0.2, cd.local_zone(), data)
assert plan and plan["verdict"] == "ring", plan
until = data["snoozed"][alarm["id"]]["until"]
plan = clockring.prepare("alarm", alarm["id"], round(until), until + 0.2, cd.local_zone(), data)
assert plan and plan["verdict"] == "ring", plan
print("done")
""")
    assert out.strip().endswith("done")


def test_a_countdown_from_before_a_restart_goes_by_the_wall(desk):
    out = countdown(desk, """
data = cd.load()
timer = cd.new_timer(240, "Tea")
data["timers"] = [timer]
end = cd.timer_start(timer, time.time())
cd.sw_start(data["stopwatch"], time.time())
cd.save(data)
assert timer["held"]["boot"] == cd.boot_id()
shift(600)
assert cd.sw_elapsed(cd.load()["stopwatch"], time.time()) < 5       # nor does the stopwatch jump
cd.boot_id = lambda: "another start"
assert abs(cd.load()["timers"][0]["deadline"] - end) < 1
assert ring.clock_set() == 0 and not started()
print("done")
""")
    assert out.strip().endswith("done")


def test_a_laptop_keeps_its_countdowns(desk):
    desk.env["KITE_MOBILE"] = "0"
    out = units(desk, """
import time
timer = cd.new_timer(60)
cd.timer_start(timer, time.time())
print("held" in timer)""")
    assert out.strip() == "False"
