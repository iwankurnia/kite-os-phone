"""Sleep before the first sign-in, in the virtual phone (docs/BACKGROUND.md, "Before the first sign-in"): called by
phonevm.py while the login page shows and the owner's home is shut. Real are the page, kite-powerd, kitelife, logind, polkit,
systemd's timers and the clock chip. Played are the battery (upower.py, the one of the tests of sleep in a session) and the
last step: systemd-suspend.service freezes everybody's programs, as systemd does, and lets them go on when the clock chip's
alarm is due or the test says so. What the processor itself does asleep only the phone can tell."""
import os
import time

HERE = os.path.dirname(os.path.realpath(__file__))
SLOW = 2                        # emulated: as phonevm's
SUSPEND = r"""#!/bin/sh
# NOW, the clock chip's own time, and its alarm
chip=/sys/class/rtc/rtc0
rm -f /run/wake
alarm=$(cat $chip/wakealarm)
echo 1 > /sys/fs/cgroup/user.slice/cgroup.freeze
echo "$(date +%s) $(cat $chip/since_epoch) ${alarm:-0}" >> /run/sleeps
while [ ! -e /run/wake ]; do
    if [ -n "$alarm" ] && [ "$(cat $chip/since_epoch)" -ge "$alarm" ]; then break; fi
    sleep 0.2
done
echo 0 > /sys/fs/cgroup/user.slice/cgroup.freeze
date +%s >> /run/wakes
"""
ALARM = """
import datetime, sys
sys.path[:0] = ["/usr/lib/kite/apps"]
from kiteapps import clockdata as cd
when = (datetime.datetime.now() + datetime.timedelta(minutes=%d)).replace(second=0, microsecond=0)
data = cd.load()
data["alarms"] = [cd.new_alarm(when.hour, when.minute, "Nobody may see this")]
cd.save(data)
print(cd.sync_units(data["alarms"])[2], int(when.timestamp()))
"""


def at_the_sign_in(vm, r, account, at_rest):
    from encryption import as_owner

    def file(path, text, mode="644"):
        vm.run("cat > %s <<'KITE_END'\n%s\nKITE_END\nchmod %s %s" % (path, text.strip("\n"), mode, path))

    def lines(name):
        return [[int(n) for n in line.split()] for line in vm.run("cat /run/%s 2>/dev/null" % name)[1].splitlines()]

    def until(test, seconds):
        end = time.time() + seconds * SLOW
        while time.time() < end:
            if test():
                return True
            time.sleep(1)
        return False

    def bright():
        return vm.look()[2] > 1

    def darken():
        if bright():
            vm.key("power")
        return until(lambda: not bright(), 20)

    def plugged(yes):
        vm.run("%s /run/life-plugged; systemctl kill -s HUP kite-test-upower.service" % ("touch" if yes else "rm -f"))

    def journal():
        # (who sleeps when, what the alarm's own service does, and what is frozen)
        return vm.run("journalctl -b --no-pager -o short-monotonic | grep -E ' (kite-powerd|kite-login|kite-clock|systemd-logind)\\[|kite-clock|uspend' "
                      "| tail -n 70; date +%s; paste -d' ' /run/sleeps /run/wakes; "
                      "grep -l 1 $(find /sys/fs/cgroup/user.slice -name cgroup.freeze) /dev/null; cat /sys/class/rtc/rtc0/wakealarm", 60)[1]
    running = as_owner(account, "systemctl --user is-active -q kite-powerd.service")
    r.check("the owner's kite-powerd runs before the sign-in", vm.wait(running, "kite-powerd", 60))
    _code, text = vm.run("ps -eo user:20,args | grep '[k]ite/mobile/kite-callsd\\|[k]ite/shell/kite-powerd'; loginctl list-sessions --no-legend; "
                         "systemctl show -p ExecStart ModemManager.service")
    users = [line.split()[0] for line in text.splitlines() if "/usr/lib/kite/" in line]
    r.check("the services of the owner run once, and not for the sign-in screen's account", users == [account] * 2, text)
    r.check("ModemManager keeps the modem while the phone sleeps", "--test-no-suspend-resume" in text, text)
    file("/run/suspend.sh", SUSPEND, "755")
    with open(os.path.join(HERE, "../../kiteos/src/tests/life/vm/upower.py"), encoding="utf-8") as f:
        file("/run/upower.py", f.read())
    vm.run("mkdir -p /run/systemd/sleep.conf.d /run/systemd/system/systemd-suspend.service.d; "
           "printf '[Sleep]\\nAllowSuspend=yes\\n' > /run/systemd/sleep.conf.d/99-kite-test.conf; "
           "printf '[Service]\\nExecStart=\\nExecStart=/run/suspend.sh\\n' > /run/systemd/system/systemd-suspend.service.d/test.conf; "
           "touch /run/life-plugged; systemctl daemon-reload; systemctl mask --runtime --now upower.service; "
           "systemd-run -q --unit=kite-test-upower python3 /run/upower.py")
    try:
        time.sleep(3 * SLOW)
        plugged(True)
        r.check("the button darkens the page", darken())
        _code, text = vm.run(at_rest, 150)      # a minute and more, dark and on the charger
        r.note("At rest, the sign-in dark", text)
        r.check("dark, on the charger it does not sleep", not lines("sleeps"), journal() if lines("sleeps") else "")
        vm.key("power")
        r.check("the button lights it", until(bright, 10))
        plugged(False)
        file("/run/alarm.py", ALARM % 6)
        _code, text = vm.run(as_owner(account, "python3 /run/alarm.py"), 90)
        due = int(text.split()[-1]) if text.split()[:1] == ["True"] else 0
        r.check("(an alarm in five minutes and more)", due > 0, text)
        r.check("a lit page keeps it awake", bright() and not lines("sleeps") or not bright())
        darken()
        ok = until(lambda: lines("sleeps"), 40)
        if not r.check("dark, on battery: logind is told to sleep", ok, "" if ok else journal()):
            return
        now, chip, alarm = lines("sleeps")[0]
        r.check("the clock chip is set before that, for ten seconds before the alarm", abs(now + alarm - chip - (due - 10)) <= 3,
                "it wakes %d s before" % (due - now - alarm + chip) if alarm else "no alarm in the clock chip")
        # somebody writes: the phone is awake for a moment
        vm.run("touch /run/wake")
        ok = until(lambda: len(lines("sleeps")) > 1, 40)
        r.check("woken for nothing the page stays dark, and the phone sleeps again", ok and not bright(),
                "%d s awake" % (lines("sleeps")[1][0] - lines("wakes")[0][0]) if ok else journal())
        # the button: its press comes while everything is frozen
        vm.key("power")
        vm.run("touch /run/wake")
        r.check("woken by the button the page is lit", until(bright, 10))
        vm.shot("02-login-woken", 1, 6)
        count = len(lines("sleeps"))
        ok = until(lambda: len(lines("sleeps")) > count, 60)
        r.check("nobody touches it: dark and asleep again", ok and not bright(), "" if ok else journal())
        count, woken = len(lines("sleeps")), len(lines("wakes"))
        ok = until(lambda: len(lines("wakes")) > woken, due - time.time() + 60)
        at = lines("wakes")[-1][0]
        r.check("the clock chip wakes it before the alarm", ok and 2 <= due - at <= 13, "%d s before" % (due - at))
        door = "/run/kite-alarm/1000"
        ok = vm.wait("ls %s | grep -q ." % door, "the alarm", 60)
        r.check("the alarm rings", ok, "" if ok else journal())
        r.check("and lights the page", until(bright, 15))
        vm.shot("02-login-woken-alarm", 2, 12)
        time.sleep(15 * SLOW)
        r.check("nobody lets the phone sleep while it rings", len(lines("sleeps")) == count, journal() if len(lines("sleeps")) != count else "")
        vm.drag(40, 660, 320, 660)
        r.check("the slide stops it", vm.wait("! ls %s | grep -q ." % door, "the alarm's end", 30))
        ok = until(lambda: len(lines("sleeps")) > count, 90)
        r.check("and the phone sleeps again by itself", ok, "" if ok else journal())
        r.note("kite-powerd and logind before the sign-in", journal())
    finally:
        vm.run("touch /run/life-plugged /run/wake; systemctl kill -s HUP kite-test-upower.service; sleep 1; touch /run/wake; "
               "echo 0 > /sys/fs/cgroup/user.slice/cgroup.freeze; rm -rf /run/systemd/sleep.conf.d/99-kite-test.conf /run/systemd/system/systemd-suspend.service.d; "
               "systemctl daemon-reload")
        if not bright():
            vm.key("power")
