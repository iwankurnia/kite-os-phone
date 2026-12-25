#!/bin/bash
# In the browser's test container, as root: the browser's question for the PIN goes to a real polkitd with our policy,
# through a real agent, to real PAM as a phone has it. A wrong PIN is a no and is counted; after five even the right
# one waits. Not here: logind (a rule below stands in for "the person in front of the phone") and the shell's own card.
set -uo pipefail
cd /repo/kiteos/src/packages || exit 1
for part in kite-shell/usr kite-mobile/usr kite-browser/usr; do cp -a --no-preserve=ownership "$part/." /usr/; done
cp -a --no-preserve=ownership kite-shell/etc/pam.d/. /etc/pam.d/
echo 'CHASSIS=handset' > /etc/machine-info
sh kite-mobile/DEBIAN/postinst triggered > /dev/null 2>&1
echo 'kite:204118' | chpasswd
printf '%s\n' 'polkit.addRule(function(a) { if (a.id == "org.kiteos.browser.passwords") return polkit.Result.AUTH_SELF; });' > /etc/polkit-1/rules.d/00-test.rules
chmod 644 /etc/polkit-1/rules.d/00-test.rules
PAM_USER=kite /usr/lib/kite/mobile/kite-pin-guard check
mkdir -p /run/dbus && dbus-daemon --system --fork
/usr/lib/polkit-1/polkitd --no-debug > /tmp/polkitd.log 2>&1 &
for _ in $(seq 50); do pkaction --action-id org.kiteos.browser.passwords > /dev/null 2>&1 && break; sleep 0.1; done
pkaction --verbose --action-id org.kiteos.browser.passwords || { cat /tmp/polkitd.log; exit 1; }
cat > /tmp/ask.py <<'P'
import os, pty, select, sys, time
sys.path[:0] = ["/usr/lib/kite/ui", "/usr/lib/kite/mobile", "/usr/lib/kite/browser"]
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib
from kitebrowser import keeper
loop, bad = GLib.MainContext.default(), []
def ask(pin):
    """The agent (polkit's own, for a terminal) belongs to this process and types PIN."""
    me = os.getpid()
    child, end = pty.fork()
    if child == 0:
        os.execvp("pkttyagent", ["pkttyagent", "--process", str(me)])
    time.sleep(0.7)
    said, heard = [], b""
    keeper.Gate._question(lambda *answer: said.append(answer))
    until, typed = time.monotonic() + 15, False
    while not said and time.monotonic() < until:
        while loop.pending():
            loop.iteration(False)
        if select.select([end], [], [], 0.02)[0]:
            try:
                heard += os.read(end, 4000)
            except OSError:
                pass
        if not typed and b"assword:" in heard:
            typed = True
            os.write(end, pin.encode() + b"\n")
    os.kill(child, 15); os.waitpid(child, 0); os.close(end)
    return said[0] if said else ("no answer", heard[-300:])
def note(name, good, *more):
    print("ok  " if good else "FAIL", name, *(more if not good else ()), flush=True)
    if not good:
        bad.append(name)
said = ask("204118")
note("the right PIN is a yes", said[0] is True, said)
for n in range(5):
    said = ask("000000")
    note("wrong PIN %d is a no" % (n + 1), said[0] is False, said)
said = ask("204118")
note("after five the right one waits, too", said[0] is False, said)
said = []
keeper.Gate._question(lambda *answer: said.append(answer))          # nobody there to ask
end = time.monotonic() + 10
while not said and time.monotonic() < end:
    loop.iteration(False); time.sleep(0.01)
note("nobody to ask is a no", said and said[0][0] is False, said)
sys.exit(bool(bad))
P
bad=0
setpriv --reuid=kite --regid=kite --init-groups env HOME=/home/kite KITE_MOBILE=1 GDK_BACKEND=x11 PYTHONDONTWRITEBYTECODE=1 python3 -u /tmp/ask.py || bad=1
# Which file: Debian 13's helper is a setuid program, and pam_exec runs the counter as who started it, the person
wrong=$(cut -d' ' -f1 /var/lib/kite/tries/kite)
if [ "$wrong" = 5 ]; then echo "ok   they are counted with the lock screen's"; else echo "FAIL the count is $wrong"; bad=1; fi
if [ $bad = 0 ]; then echo "browser's PIN: all good"; else echo "browser's PIN: FAILED"; tail -n 5 /tmp/polkitd.log; fi
exit $bad
