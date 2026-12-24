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
    json.dump(saved, open(desk.file, "w"))
    ring(desk, "alarm", "a1", "--due", str(saved["snoozed"]["a1"]["until"]), KITE_CLOCK_RING_S="60")
    assert desk.wait(lambda: desk.get("Alarm"), "it rings again")["text"].startswith("Snoozed from")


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
    desk.wait(lambda: not desk.owned("session", "org.kiteos.Phone1"), "gone")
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
