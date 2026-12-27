"""The encrypted home in the virtual phone (docs/ENCRYPTION.md): called by phonevm.py
after the first start's setup, before and after the sign-in of the second start, and
once the machine is off, when its storage is searched."""
import os
import time

PAD = (84, 180, 276), (319, 407, 495, 583)       # the sign-in's number pad
SLOW = 2                        # emulated: as phonevm's

LETTER = "the-badger-has-left-the-harbour"
FILE = "letter-to-the-badger.txt"
ALARM = "Appointment-with-the-badger"
MAKE_ALARM = """
import datetime, os, sys
sys.path[:0] = ["/usr/lib/kite/apps"]
from kiteapps import clockdata as cd
when = datetime.datetime.now() + datetime.timedelta(minutes=4)
data = cd.load()
data["alarms"] = [cd.new_alarm(when.hour, when.minute, "%s")]
cd.save(data)
print(cd.sync_units(data["alarms"]), cd.unit_base(data["alarms"][0]["id"]))
""" % ALARM

HELP = "Badger-stings"
# what a helper may see: written by the owner, read at the sign-in by the sign-in's own account (kitecalls/helpinfo.py)
WRITE_HELP = """python3 -c 'import sys; sys.path.insert(0, "/usr/lib/kite/mobile"); from kitecalls import helpinfo as h; """ \
    """print(h.save({"allergies": "%s", "people": [{"name": "A", "number": "0855 0000 0001"}]}))'""" % HELP
READ_HELP = """python3 -c 'import sys; sys.path.insert(0, "/usr/lib/kite/mobile"); from kitecalls import helpinfo as h; print(h.shown("%s"))'"""


def as_owner(account, command):
    return "setpriv --reuid=%s --regid=%s --init-groups env HOME=/home/%s XDG_RUNTIME_DIR=/run/user/1000 " \
           "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus KITE_MOBILE=1 %s" % (account, account, account, command)


def after_setup(vm, r, account):
    """Signed in for the first time."""
    code, text = vm.run("kite-crypt status %s" % account)
    good = r.check("the home is encrypted by the first start", code == 0 and "encrypted=yes" in text and "keyfiles=2" in text, " ".join(text.split()))
    _code, text = vm.run("getent shadow %s | cut -d: -f2; ls -A /home; ls -l /var/lib/kite/crypt /var/lib/kite/crypt.second; dmesg | grep -i fscrypt" % account)
    r.check("no hash of the PIN in /etc/shadow", text.splitlines()[0] == "*" if text else False, text.splitlines()[0] if text else "")
    r.note("Key files, and what encrypts", text)
    vm.run("printf '%s\\n' > /home/%s/%s; chown %s: /home/%s/%s; cat > /tmp/alarm.py <<'E'\n%s\nE" % (
        " ".join([LETTER] * 200), account, FILE, account, account, FILE, MAKE_ALARM))
    vm.run("rm -f /home/%s/.config/kite/clock.json" % account)
    _code, text = vm.run(as_owner(account, "python3 /tmp/alarm.py"), 90)
    ok = vm.wait("grep -q '\"hour\"' /var/lib/kite/waiting/1000/waiting.json", "the alarm in the clear", 60)
    code, clear = vm.run("cat /var/lib/kite/waiting/1000/waiting.json; stat -c %a /var/lib/kite/waiting/1000/waiting.json")
    r.check("the alarm's time lies in the clear, its name does not", ok and ALARM not in clear, text + " " + clear[:300])
    _code, text = vm.run(as_owner(account, WRITE_HELP), 60)
    code, rights = vm.run("stat -c '%a %U %G' /var/lib/kite/help/1000 /var/lib/kite/help/1000/info.json")
    r.check("emergency information has its place outside the home", "True" in text and rights.split() == ["2750", account, "_greetd", "640", account, "_greetd"],
            text + " " + rights)
    return good


def before_the_pin(vm, r, account):
    """The second start, at the sign-in: nobody has the key."""
    code, text = vm.run("kite-crypt status %s; ls -A /home/%s; findmnt -no FSTYPE /home/%s" % (account, account, account))
    r.check("after a restart the home is shut, a waiting one lies over it",
            "open=no" in text and FILE not in text and text.endswith("tmpfs"), " ".join(text.split()))
    ok = vm.wait(as_owner(account, "systemctl --user is-active -q kite-calls.service"), "the calls service", 120)
    r.check("the calls service runs before the sign-in", ok)
    _code, text = vm.run("runuser -u _greetd -- env HOME=/tmp " + READ_HELP % account, 60)
    _code, other = vm.run("runuser -u nobody -- env HOME=/tmp " + READ_HELP % account, 60)
    r.check("the sign-in can read the emergency information with the home shut, and nobody else", HELP in text and "None" in other, text + " " + other)
    ok = vm.wait(as_owner(account, "systemctl --user show 'kite-clock-alarm-*.service' -p ExecMainStartTimestampMonotonic") + " | grep -q '=[1-9]'",
                 "the alarm", 300)
    _code, text = vm.run(as_owner(account, "systemctl --user list-timers --all --no-pager") + "; journalctl -b --no-pager -o cat | grep -i 'kite-clock\\|kite-waiting' | tail -n 20", 60)
    r.check("an alarm that comes due rings before the sign-in", ok)
    r.note("Alarms before the sign-in", text)
    vm.wait("ls /run/kite-alarm/1000 | grep -q .", "the alarm's door", 60)
    time.sleep(4 * SLOW)
    vm.shot("02-login-real-alarm", 2, 20)
    vm.drag(40, 660, 320, 660)
    r.check("and is stopped there, with the home shut", vm.wait("! ls /run/kite-alarm/1000 | grep -q .", "the alarm's end", 30))
    _code, text = vm.run("journalctl -b --no-pager -o short-monotonic -u kite-crypt -u user@1000 | tail -n 30", 60)
    r.note("The start of the encrypted home", text)


def after_the_pin(vm, r, account):
    code, text = vm.run("kite-crypt status %s; findmnt -no FSTYPE /home/%s; grep -c %s /home/%s/%s" % (account, account, LETTER, account, FILE))
    r.check("the PIN opens the home", "open=yes" in text and "tmpfs" not in text and text.endswith("1"), " ".join(text.split()))
    ok = vm.wait(as_owner(account, "systemctl --user is-active -q kite-calls.service"), "the calls service", 90)
    _code, text = vm.run("for p in $(pgrep -u %s -f kite-callsd); do ls -l /proc/$p/fd | grep -c /home/%s/.local/share/kite/calls/phone.db; done" % (account, account))
    r.check("the services have started anew, in the real home", ok and text.split()[:1] not in ([], ["0"]), text)
    code, text = vm.run("tr -d ' \\n' < /home/%s/.config/kite/clock.json" % account)
    r.check("the alarm that rang is taken over with its name", ALARM in text and '"on":true' not in text, text[:300])
    _code, text = vm.run("journalctl -b --no-pager -o short-monotonic -t kite-crypt -t kite-waiting -u kite-crypt@* ; systemd-analyze blame | grep -i 'crypt\\|user@'", 60)
    r.note("kite-crypt's journal", text)


def forgotten(vm, r, account, pin, lit):
    """At the sign-in of a restarted phone (with a keyboard on the cable): a wrong PIN, "Forgot your
    PIN?", the recovery key, a new PIN, and Home."""
    _code, key = vm.run("printf '%s\\n' | kite-crypt recovery %s 2>/dev/null" % (pin, account), 60)
    vm.wait("pgrep -f shell/kite-greeter$", "the login page", 240)
    end = time.time() + 90 * SLOW               # a careful start draws with the processor: the pad may take its time
    # (the start screen is lit as well, and black at its edge)
    while max(vm.point(8, 300)) < 24 and time.time() < end:
        time.sleep(2)
    time.sleep(12 * SLOW)
    for _try in range(2):                       # digits that came before the pad did are taken away again
        if not lit(vm):             # nobody has touched it for a minute; the touch that lights it is for nothing else
            vm.key("power")
            time.sleep(4 * SLOW)
        vm.pin("111111", *PAD)
        if vm.wait("grep -q '^1 ' /var/lib/kite/tries/%s.root" % account, "the wrong PIN counted", 40):
            break
        for _digit in range(6):
            vm.touch(276, 583, 0.35)
    # the answer lights the page for a minute, and with it "Forgot your PIN?"
    time.sleep(8 * SLOW)
    if not r.check("after a wrong PIN the page is there to be read", lit(vm)):
        vm.key("power")
        time.sleep(3 * SLOW)
    vm.shot("13-forgot", 2, 12)
    vm.touch(180, 228, 5 * SLOW)
    vm.shot("13-key", 2, 8)

    def words(text):
        for c in text:
            vm.key(c)
            time.sleep(0.25)
        vm.key("ret")
        time.sleep(2 * SLOW)
    words(key.replace("-", "").lower())
    vm.shot("13-new-pin", 2, 12)
    new = "951327"
    words(new)
    words(new)
    ok = vm.wait("kite-crypt status %s | grep -q open=yes" % account, "the home to open", 120)
    # The home is open before the new PIN has been written, and until then the page says "One moment...": digits for a pad that
    # is not there yet are lost (run 52039633727). Where the first field was, white, the pad's page is dark.
    end = time.time() + 120 * SLOW
    while max(vm.point(330, 273)) > 200 and time.time() < end:
        time.sleep(1)
    time.sleep(1 * SLOW)
    vm.shot("13-open-again", 2, 12)
    r.check("a forgotten PIN: the recovery key opens the phone at the sign-in", len(key) == 39 and ok, "" if len(key) == 39 else key)
    vm.pin(new, *PAD)
    ok = vm.wait("pgrep -u %s -x wayfire" % account, "Home with the new PIN", 120)
    _code, text = vm.run("grep -c %s /home/%s/%s; journalctl -b --no-pager -o cat -t kite-crypt" % (LETTER, account, FILE))
    r.check("and the new PIN signs in, to the same home", ok and text.startswith("1"), text)


def switched_off(folder, r):
    """Everything that is on the storage, and what it must not hold."""
    wanted = {"a letter's words": LETTER.encode(), "its name": FILE.encode(), "an alarm's name": ALARM.encode()}
    found, keep = {}, max(len(w) for w in wanted.values())
    path = os.path.join(folder, "disk.img")
    began, size = time.time(), os.path.getsize(path)
    seen = 0
    with open(path, "rb") as f:
        at = 0
        while at < size:
            try:
                at = os.lseek(f.fileno(), at, os.SEEK_DATA)
            except OSError:
                break                           # nothing but holes to the end
            end = os.lseek(f.fileno(), at, os.SEEK_HOLE)
            tail = b""
            f.seek(at)
            while at < end:
                block = f.read(min(1 << 24, end - at))
                if not block:
                    break
                for name, word in wanted.items():
                    where = (tail + block).find(word)
                    if where >= 0 and name not in found:
                        found[name] = "%d: %r" % (at - len(tail) + where, (tail + block)[max(0, where - 60):where + 60])
                tail = block[-keep:]
                at += len(block)
                seen += len(block)
    r.check("switched off, the storage holds neither a letter, nor its name, nor an alarm's", not found and seen > 1 << 30,
            "%d MB read in %d s %s" % (seen >> 20, time.time() - began, found))
