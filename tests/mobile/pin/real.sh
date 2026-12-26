#!/bin/bash
# In the container, as root: a real account, real PAM. A phone's owner can
# choose a six-digit PIN, and guessing it is slowed down by the login stack.
set -euo pipefail
cd /repo/kiteos/src/packages
cp -a --no-preserve=ownership kite-shell/usr/. /usr/
cp -a --no-preserve=ownership kite-shell/etc/pam.d/. /etc/pam.d/
cp -a --no-preserve=ownership kite-mobile/usr/. /usr/
cp /etc/pam.d/common-auth /tmp/before
sh kite-mobile/DEBIAN/postinst configure                # a computer that is not a phone: nothing changes
cmp /tmp/before /etc/pam.d/common-auth && [ ! -e /usr/share/pam-configs/kite-phone-pin ] && echo "ok   a laptop keeps its rules" || echo "FAIL a laptop is changed"
echo 'CHASSIS=handset' > /etc/machine-info
sh kite-mobile/DEBIAN/postinst triggered
grep -vE '^#|^$' /etc/pam.d/common-auth /etc/pam.d/common-password
status=0
grep -q kite-password-guard /etc/pam.d/common-auth && { echo "FAIL the laptops' counter counts as well"; status=1; } || echo "ok   one counter"
DEBIAN_FRONTEND=noninteractive pam-auth-update --package                # another package is installed later
grep -q kite-password-guard /etc/pam.d/common-auth && { echo "FAIL the laptops' counter came back"; status=1; } || echo "ok   and it stays the only one"
useradd --create-home sam && echo 'sam:204118' | chpasswd
cat > /tmp/try.py <<'P'
import os, sys, time
sys.path[:0] = ["/usr/lib/kite/shell", "/usr/lib/kite/mobile"]
from kitelock import auth
os.environ.setdefault("KITE_MOBILE", "1")
def lock(pin):
    began = time.monotonic()
    return auth.check("sam", pin)[0], round(time.monotonic() - began, 1)
def note(name, true, more=""):
    print("ok  " if true else "FAIL", name, more, flush=True)
    if not true:
        os.environ["BAD"] = "1"
if sys.argv[1] == "change":
    from kitesettings import password
    for old, new, wanted in (("204118", "951327", True), ("951327", "12345", False), ("111111", "204118", False)):
        ok, why = password.change(old, new)
        note("%s to %s: %s" % (old, new, "yes" if wanted else "no"), ok == wanted, why)
    note("the lock screen knows it is a PIN of six", open("/home/sam/.config/kite/pin").read() == "6\n")
    note("nobody else reads that", os.stat("/home/sam/.config/kite/pin").st_mode & 0o77 == 0)
else:
    for i in range(5):
        note("wrong PIN %d is refused" % (i + 1), not lock("000000")[0])
    right = lock("951327")
    note("after five the right one waits as well", not right[0], right)
    print(open("/var/lib/kite/tries/sam").read())
    from phonelock import tries
    seen = tries.Tries(name="sam")
    note("the screen can say how long", seen.wrong == 5 and 0 < seen.left() <= 30, seen.left())
    with open("/var/lib/kite/tries/sam", "w") as f:
        f.write("5 1\n")
    note("then it opens", lock("951327")[0])
    note("and the count begins again", open("/var/lib/kite/tries/sam").read().split()[0] == "0")
sys.exit(1 if os.environ.get("BAD") else 0)
P
# greetd's login page and sudo without a password: a session is opened and nobody was asked for anything
python3 - <<'P' && echo "ok   a session without a password check still gets its credentials" || { echo "FAIL a session without a password check is refused"; status=1; }
import ctypes, sys
pam = ctypes.CDLL("libpam.so.0")
class Conv(ctypes.Structure):
    _fields_ = [("call", ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)), ("data", ctypes.c_void_p)]
handle, conv = ctypes.c_void_p(), Conv(Conv._fields_[0][1](lambda *_a: 19), None)
said = pam.pam_start(b"other", b"sam", ctypes.byref(conv), ctypes.byref(handle)) or pam.pam_setcred(handle, 2)
print("pam_setcred without pam_authenticate:", said)
sys.exit(said)
P
as() { setpriv --reuid=sam --regid=sam --init-groups env HOME=/home/sam PYTHONDONTWRITEBYTECODE=1 "$@"; }
PAM_USER=sam /usr/lib/kite/mobile/kite-pin-guard check          # the sign-in after a start: root makes the files
ls -l /var/lib/kite/tries
as python3 /tmp/try.py change || status=1
as python3 /tmp/try.py guess || status=1
# root's programs count for themselves, where nobody can reset it
python3 - <<'P' || status=1
import sys, os
sys.path[:0] = ["/usr/lib/kite/shell"]
from kitelock import auth
for i in range(5):
    assert not auth.check("sam", "000000")[0]
assert not auth.check("sam", "951327")[0], "root's count does not hold"
assert open("/var/lib/kite/tries/sam.root").read().startswith("5 ")
print("ok   root's own count holds")
os.setuid(os.stat("/home/sam").st_uid)          # the question for an administrator runs as the person
from kitelock import tries
assert 0 < tries.left("sam", "polkit-1", "sam") <= 30, "it cannot say how long"
print("ok   and the administrator's question can say how long")
P
if as sh -c 'echo "0 0" > /var/lib/kite/tries/sam.root' 2>/dev/null; then echo "FAIL the person can reset root's count"; status=1; else echo "ok   and cannot be reset by the person"; fi
sh kite-mobile/DEBIAN/prerm remove && ! grep -q kite-pin-guard /etc/pam.d/common-auth && [ ! -e /usr/share/pam-configs/kite-phone-pin ] && echo "ok   removing the package takes it out again" || status=1
exit $status
