"""After a restart nobody has signed in: the owner's kite-powerd, the real one, decides when the phone sleeps, with
the real calls service beside it and logind, ModemManager, UPower and systemd played (standin.py). The sign-in
screen is this test: what it holds at logind says whether it is dark (phonelock/dark.py, kitelife/front.py)."""
import os
import pwd
import re
import sys
import time

import pytest
from gi.repository import Gio, GLib
from rig import MOBILE, Rig

SHELL = os.path.normpath(os.path.join(MOBILE, "..", "..", "..", "..", "..", "kite-shell", "usr", "lib", "kite", "shell"))
POWERD = os.path.join(SHELL, "kite-powerd")
LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
LEAD, SOONEST = 10, 5           # policy.ALARM_LEAD, SLEEP_AFTER


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


class Phone(Rig):
    def __init__(self, tmp, **env):
        self.sys = str(tmp / "sys")
        put(self.sys + "/power/wakeup_count", "5")
        put(self.sys + "/class/rtc/rtc0/hctosys", "1")
        self.clock_chip = put(self.sys + "/class/rtc/rtc0/wakealarm", "")
        for name in ("modem", "power key"):
            put("%s/class/wakeup/%s/name" % (self.sys, name[0]), name)
            put("%s/class/wakeup/%s/event_count" % (self.sys, name[0]), "0")
        uid = os.getuid()
        os.makedirs(str(tmp / "cg") + "/user.slice/user-%d.slice/user@%d.service/app.slice" % (uid, uid))
        shims = {"pw-dump": "echo '[]'", "kite-shell-config": "[ \"$1\" = get ] && echo 300; exit 0", "kite-lock": "echo x >> %s" % (tmp / "locks")}
        for name, does in shims.items():
            os.chmod(put(str(tmp / "bin" / name), "#!/bin/sh\n%s\n" % does), 0o755)
        super().__init__(env=dict({
            "KITE_SYS": self.sys, "KITE_CGROUP": str(tmp / "cg"), "KITE_LIFE": "1", "KITE_MOBILE": "1", "KITE_MOBILE_DIR": MOBILE, "KITE_POWERD_WAITS": "1",
            "KITE_SIGN_IN_ACCOUNT": pwd.getpwuid(uid).pw_name, "KITE_STANDIN_WITHOUT": "org.kiteos.Power1", "KITE_POWER_STATE": str(tmp / "power"),
            "KITE_CMDLINE": put(str(tmp / "cmdline"), "quiet"), "KITE_PWDUMP": str(tmp / "bin/pw-dump"), "KITE_LOCK": str(tmp / "bin/kite-lock"),
            "KITE_SHELL_CONFIG": str(tmp / "bin/kite-shell-config"), "KITE_BACKLIGHT_DIR": str(tmp / "none")}, **env))
        self.tmp, self.page = tmp, None
        self.desk("unit", name="kite-clock-alarm-none.timer", due=0, state="")

    def powerd(self, **env):
        self.daemon = self.start([sys.executable, POWERD, "--no-guard"], KITE_POWERD_SYSTEM_BUS=self.addresses["system"], **env)
        self.wait(lambda: self.owned("session", "org.kiteos.Life1"), "kite-powerd")
        self.wait(lambda: self.state() == "awake", "its state")
        return self

    def desk(self, what, **more):                       # due is a time here, not an id
        kinds = {str: "s", int: "d", float: "d"}
        return self._stand_in("session", "Do", GLib.Variant("(sa{sv})", (what, {k: GLib.Variant(kinds[type(v)], v) for k, v in more.items()})))

    def alarm(self, seconds):
        self.due = time.time() + seconds
        self.desk("unit", name="kite-clock-alarm-a1.timer", due=self.due)

    def state(self):
        return self.buses["session"].call_sync("org.kiteos.Life1", "/org/kiteos/Life1", "org.freedesktop.DBus.Properties", "Get",
                                               GLib.Variant("(ss)", ("org.kiteos.Life1", "SleepState")), None, 0, 3000, None).unpack()[0]

    def blocks(self, *what):
        """Something held at logind, until it is closed."""
        _a, fds = self.buses["system"].call_with_unix_fd_list_sync(*LOGIND, "Inhibit", GLib.Variant("(ssss)", what), None,
                                                                   Gio.DBusCallFlags.NONE, 3000, None, None)
        return fds.steal_fds()[0]

    def dark(self, yes=True):
        if self.page is not None:
            os.close(self.page)
            self.page = None
        if yes:
            self.page = self.blocks("handle-power-key", "Sign-in", "The button lights the screen", "block")

    def sleeps(self):
        return self.seen("asleep")

    def falls_asleep(self, times=1, seconds=14):
        """-> how long it took."""
        began = time.monotonic()
        self.wait(lambda: len(self.sleeps()) >= times, "sleep number %d (%s)" % (times, self.state()), seconds)
        return time.monotonic() - began

    def stays_awake(self, seconds=11):
        before = len(self.sleeps())
        self.spin(seconds)
        assert len(self.sleeps()) == before, self.log_text()[-2000:]

    def wakes(self, by=""):
        if by:
            put("%s/class/wakeup/%s/event_count" % (self.sys, by[0]), "%d" % time.time())
        self.world("wake")

    def close(self, wait=True):
        self.dark(False)
        super().close(wait)


@pytest.fixture
def phone(tmp_path):
    one = Phone(tmp_path)
    yield one
    text = one.log_text()
    one.close()
    assert "Traceback" not in text, text


def test_dark_and_quiet_it_sleeps_with_the_alarm_set(phone):
    phone.powerd()
    phone.alarm(3600)
    phone.stays_awake(8)                                # the page is lit: somebody may be reading it
    phone.dark()
    assert SOONEST - 1 < phone.falls_asleep() < SOONEST + 4
    [slept] = phone.sleeps()
    assert not slept["late"], "logind had to wait for somebody"
    assert re.fullmatch(r"\+\d+", slept["alarm"]) and abs(slept["at"] + int(slept["alarm"]) - (phone.due - LEAD)) < 3, slept
    assert not (phone.tmp / "locks").exists(), "a lock screen where there is no session"
    # a text: it wakes the phone for a moment, and lights nothing
    phone.wakes("modem")
    assert SOONEST - 1 < phone.falls_asleep(2) < SOONEST + 4
    assert "woken by modem" in phone.log_text() or "did not sleep" in phone.log_text()
    # the button: the page is lit while somebody looks at it
    phone.wakes("power key")
    phone.dark(False)
    phone.stays_awake()
    phone.dark()
    phone.falls_asleep(3)


def test_the_alarm_rings_out(phone):
    """Woken before its time, awake until it rings, as long as it rings, and asleep again soon after."""
    phone.powerd()
    phone.alarm(40)
    phone.dark()
    phone.falls_asleep()
    wake = phone.sleeps()[0]
    phone.spin(max(0, wake["at"] + int(wake["alarm"]) - time.time()))
    assert LEAD - 3 < phone.due - time.time() < LEAD + 2
    phone.wakes()
    phone.spin(phone.due - time.time() + .5)            # systemd starts it, and Python takes its time: it has asked for nothing yet
    phone.desk("unit", name="kite-clock-alarm-a1.timer", due=phone.due + 86400)
    phone.desk("unit", name="kite-clock-alarm-a1.service", state="activating")
    phone.stays_awake(20)
    ring = phone.blocks("sleep", "Clock", "An alarm rings", "block")
    phone.desk("unit", name="kite-clock-alarm-a1.service", state="active")
    phone.stays_awake(6)
    phone.desk("unit", name="kite-clock-alarm-a1.service", state="")
    os.close(ring)
    assert phone.falls_asleep(2) < 6, "it hears that the ringing is over"
    assert not phone.seen("refused")                    # by a lock of our own


def test_the_page_goes_dark_while_somebody_blocks_sleep(phone):
    """logind says then that there is no sleep at all; it must be asked again when the lock is gone."""
    phone.powerd()
    lock = phone.blocks("sleep", "Somebody", "Copying", "block")
    phone.dark()
    phone.stays_awake(8)
    os.close(lock)
    assert phone.falls_asleep() < 10


def test_an_alarm_that_nobody_can_name(phone):
    """The owner's systemd does not answer: there may be an alarm."""
    phone.powerd()
    phone.desk("rule", name="systemd", value="silent")
    phone.dark()
    phone.stays_awake(14)
    assert phone.state() == "held" and "nobody says when the next alarm is" in phone.log_text()


def test_a_clock_chip_that_takes_no_alarm(phone):
    phone.powerd()
    os.unlink(phone.clock_chip)
    phone.alarm(3600)
    phone.dark()
    phone.stays_awake()
    assert phone.state() == "held" and "takes no alarm" in phone.log_text()
    phone.dark(False)
    phone.desk("unit", name="kite-clock-alarm-a1.timer", state="")          # without one nothing can be missed
    phone.spin(1)
    phone.dark()
    phone.falls_asleep()


def test_a_call(phone):
    """It rings (the real service), somebody hangs up, and the phone sleeps again."""
    phone.powerd()
    phone.dark()
    phone.falls_asleep()
    phone.world("ring")
    phone.wakes("modem")
    phone.wait(lambda: phone.talk(ringing=True), "ringing")
    phone.stays_awake()
    phone.world("hang_up")
    phone.falls_asleep(2, 20)


def test_the_charger(phone):
    phone.powerd()
    phone.world("plug", on=True)
    phone.dark()
    phone.stays_awake()
    assert phone.state() == "charging"
    phone.world("plug", on=False)
    phone.falls_asleep()


def test_the_modem_starts(phone):
    """Asleep before it is in a network, nobody could call."""
    phone.world("state_of_modem", state=1)
    phone.rig_rule = phone.world("rule", name="enable", value="refuse")
    phone.powerd()
    phone.dark()
    phone.stays_awake()
    assert phone.state() == "held"
    phone.world("state_of_modem", state=8)
    assert phone.falls_asleep() < 6


def test_what_is_not_the_dark_sign_in(phone):
    """The page crashed, another program with the same words, logind that does not answer: awake."""
    phone.env["KITE_SIGN_IN_ACCOUNT"] = "nobody"
    phone.powerd()
    phone.dark()
    phone.stays_awake()
    phone.daemon.terminate()
    phone.daemon.wait(5)
    phone.dark(False)
    phone.env["KITE_SIGN_IN_ACCOUNT"] = pwd.getpwuid(os.getuid()).pw_name
    phone.powerd()
    phone.world("rule", name="logind", value="silent")
    phone.dark(False)
    phone.dark()
    phone.stays_awake()


def test_somebody_else_says_sleep(phone):
    """systemctl suspend: the alarm is read and set before logind is let go, though kite-powerd did not know of it."""
    phone.powerd()
    phone.alarm(1800)
    phone.buses["system"].call_sync(*LOGIND, "Suspend", GLib.Variant("(b)", (False,)), None, 0, 3000, None)
    phone.falls_asleep()
    [slept] = phone.sleeps()
    assert slept["alarm"] and abs(slept["at"] + int(slept["alarm"]) - (phone.due - LEAD)) < 3 and not slept["late"], slept


def test_two_people_with_accounts(phone):
    """The other one's kite-powerd wants the phone awake before our alarm, and there is one clock chip. And who decides
    about sleep knows nothing of an alarm of ours that is about to ring: a lock at logind says it."""
    wakes = phone.tmp / "wakes"
    wakes.mkdir()
    phone.powerd(KITE_WAKES=str(wakes))
    other = int(time.time()) + 900
    (wakes / "4711").write_text("%d %d\n" % (os.getpid(), other))
    phone.alarm(40)
    phone.dark()
    phone.falls_asleep()
    [slept] = phone.sleeps()
    assert abs(slept["at"] + int(slept["alarm"]) - (phone.due - LEAD)) < 3, slept
    phone.spin(max(0, phone.due - LEAD - time.time()))
    phone.wakes()

    def locks():
        return [b[2] for b in phone.buses["system"].call_sync(*LOGIND, "ListInhibitors", None, None, 0, 3000, None).unpack()[0] if b[3] == "block"]
    phone.wait(lambda: "An alarm is about to ring" in locks(), "the lock")
    with open(phone.clock_chip) as f:
        assert abs(time.time() + int(f.read()) - other) < 4                    # ours is over: the chip has the other's
    phone.desk("unit", name="kite-clock-alarm-a1.timer", due=0, state="")
    phone.falls_asleep(2, LEAD + 25)                    # a short ring: the lock is let go for the next sleep, or logind would refuse it
    assert not phone.seen("refused") and "An alarm is about to ring" not in locks()


def test_where_it_waits(phone):
    """A session whose compositor is not there (any more) is a sign-in screen; and only on a phone."""
    gone = dict(WAYLAND_DISPLAY="wayland-9")
    phone.powerd(**gone)
    assert "nobody is signed in" in phone.log_text()
    phone.daemon.terminate()
    assert phone.daemon.wait(5) == 0
    for more in ({}, gone):
        child = phone.start([sys.executable, POWERD, "--no-guard"], KITE_POWERD_SYSTEM_BUS="none", **dict(more, KITE_LIFE="0"))
        assert child.wait(15) == 0
