#!/bin/bash
# kite-password-guard with real PAM and a real account: who has to wait after wrong
# passwords, who never has to, and that whatever goes wrong in it lets PAM go on.
# It changes /etc/pam.d and makes accounts: root in a container only
# (tests/local/run.sh tests/test-password-guard.sh).
set -uo pipefail
if [ "$(id -u)" -ne 0 ] || { [ ! -e /.dockerenv ] && [ ! -e /run/.containerenv ] && [ "${CI:-}" != true ]; }; then
    echo "  skipped: needs root in a container"
    exit 0
fi
REPO=$(cd "$(dirname "$0")/.." && pwd)
P=$REPO/packages/kite-shell
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }
not() { ! "$@"; }

G=/usr/lib/kite/kite-password-guard
T=/var/lib/kite/tries
W=$(mktemp -d); chmod 755 "$W"
export DEBIAN_FRONTEND=noninteractive
cp /etc/pam.d/common-auth "$W/before"
install -D -m 755 "$P/usr/lib/kite/kite-password-guard" $G
install -m 644 "$P"/usr/share/pam-configs/kite-password-* /usr/share/pam-configs/
install -m 644 "$P/etc/pam.d/kite-lock" /etc/pam.d/kite-lock
for s in greetd polkit-1 sshd sudo; do printf '@include common-auth\n@include common-account\n' > /etc/pam.d/$s; done
for u in sam bob; do useradd --create-home $u 2>/dev/null; echo "$u:$u-right" | chpasswd; done
# the maintainer script's own lines
sed -n '/kite-password-guard: begin/,/kite-password-guard: end/p' "$P/DEBIAN/postinst" > "$W/postinst"
check "the postinst has the guard's part" grep -q pam-auth-update "$W/postinst"
sh -e "$W/postinst"
grep -vE '^#|^$' /etc/pam.d/common-auth | sed 's/^/       /'
check "the wait comes before the password" sh -c 'grep -nE "must-wait|pam_unix" /etc/pam.d/common-auth | head -1 | grep -q must-wait'
check "each person has a file of their own" [ "$(stat -c %U $T/sam)" = sam ]

cat > "$W/try.py" <<'PY'
"""try.py SERVICE USER PASSWORD [RUSER]; a password "a,b,c" is three tries of one program, as sudo's: 0 right, 1 refused, 2 the program gave up while it was asked; prints what PAM says."""
import ctypes
import sys
pam, libc = ctypes.CDLL("libpam.so.0"), ctypes.CDLL("libc.so.6")
class Message(ctypes.Structure):
    _fields_ = [("style", ctypes.c_int), ("text", ctypes.c_char_p)]
class Response(ctypes.Structure):
    _fields_ = [("text", ctypes.c_void_p), ("code", ctypes.c_int)]
Call = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.POINTER(Message)), ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)
class Conv(ctypes.Structure):
    _fields_ = [("call", Call), ("data", ctypes.c_void_p)]
libc.calloc.restype = ctypes.c_void_p
libc.strdup.restype = ctypes.c_void_p
service, user, words = sys.argv[1:4]
tries = words.split(",")
password = tries.pop(0)
def talk(n, messages, answers, _data):
    block = libc.calloc(n, ctypes.sizeof(Response))
    for i, answer in enumerate((Response * n).from_address(block)):
        if messages[i].contents.style in (1, 2):
            if password == "-":
                return 19                       # PAM_CONV_ERR: Ctrl+C, Escape
            answer.text = libc.strdup(password.encode())
        else:
            print(messages[i].contents.text.decode())
    answers[0] = block
    return 0
handle, conv = ctypes.c_void_p(), Conv(Call(talk), None)
pam.pam_start(service.encode(), user.encode(), ctypes.byref(conv), ctypes.byref(handle))
if len(sys.argv) > 4:
    pam.pam_set_item(handle, 8, sys.argv[4].encode())     # PAM_RUSER
if password == "setcred":
    sys.exit(pam.pam_setcred(handle, 2))
code = pam.pam_authenticate(handle, 0)
while code and tries:
    password = tries.pop(0)
    code = pam.pam_authenticate(handle, 0)
code = code or pam.pam_acct_mgmt(handle, 0)
pam.pam_end(handle, code)
sys.exit(1 if code else 0)
PY
as()    { setpriv --reuid=sam --regid=sam --init-groups env HOME=/home/sam "$@"; }
try()   { python3 "$W/try.py" "$@"; }
lock()  { as python3 "$W/try.py" kite-lock sam "$1"; }
login() { try greetd sam "$1"; }
bob()   { try polkit-1 sam "$1" bob; }
wrong_times() { local n=$1 i; shift; for ((i = 0; i < n; i++)); do "$@" nonsense >/dev/null & done; wait; }    # PAM's own 2 s only once
count() { cut -d' ' -f1 "$T/$1" 2>/dev/null; }
over()  { echo "$(count "$1") $(($(date +%s) - 1))" > "$T/$1"; }
seconds() { echo $(($(cut -d' ' -f2 "$T/$1") - $(date +%s))); }

echo "== the lock screen, which runs as the person"
check "the right password opens it" lock sam-right
check "nothing is counted then" [ ! -s $T/sam ]
wrong_times 4 lock
check "four wrong ones are counted" [ "$(count sam)" = 4 ]
check "and cost nothing" lock sam-right
check "the right one ends the count" [ ! -s $T/sam ]
wrong_times 5 lock
out=$(lock sam-right); code=$?
check "after five the right one has to wait too" [ $code = 1 ]
check "and it says how long: $out" grep -qE '^Too many wrong passwords\. Try again in [0-9]+ seconds\.$' <<<"$out"
check "a try while waiting is not counted" [ "$(count sam)" = 5 ]
check "the lock screen reads the same" as env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$P/usr/lib/kite/shell" \
    python3 -c 'from kitelock import tries; import sys; sys.exit(not 0 < tries.left("sam") <= 30)'
check "the login screen is not held up by it" login sam-right
check "a login ends the lock screen's count as well" lock sam-right

echo "== nobody makes somebody else wait"
wrong_times 7 bob
check "an administrator's question that somebody else was asked is slowed down" not bob sam-right >/dev/null
asked_by() { setpriv --ruid="$1" python3 "$W/try.py" polkit-1 sam sam-right; }      # as polkit's helper runs: root's rights, somebody's start
check "seen by who started the program, too" not asked_by bob >/dev/null
check "the person's own is not (by who started it)" asked_by sam
check "the person's own is not" try polkit-1 sam sam-right sam
check "nor the lock screen" lock sam-right
check "nor the login screen" login sam-right
wrong_times 6 try sshd sam
check "nonsense over ssh holds up ssh" not try sshd sam sam-right >/dev/null
check "and nothing else" login sam-right
check "the person cannot empty root's count" not as sh -c ': > /var/lib/kite/tries/sam~sshd' 2>/dev/null
check "nor put a file there" not as sh -c ': > /var/lib/kite/tries/x' 2>/dev/null

try sudo sam a,b,c sam; check "three tries of one program are three ($(count sam~sudo))" [ "$(count sam~sudo)" = 3 ]
echo "== how long"
wrong_times 5 login
for want in 60 120 300 900 900 900; do
    over sam~greetd; login nonsense >/dev/null
    s=$(seconds sam~greetd)
    check "then $want s ($s)" [ "$s" -le $want -a "$s" -gt $((want - 5)) ]
done
out=$(login sam-right); check "in words: $out" grep -q "in 15 minutes" <<<"$out"
echo "9 $(($(date +%s) + 9999999))" > $T/sam~greetd; login x >/dev/null
check "a clock that was put back: 15 minutes at most" [ "$(seconds sam~greetd)" -le 900 ]
over sam~greetd; check "when it is over the right one opens" login sam-right
echo "9 $(($(date +%s) - 90000))" > $T/sam~greetd; login nonsense >/dev/null
check "a day later all is forgotten" [ "$(count sam~greetd)" = 1 ]
: > $T/sam~greetd

echo "== what is no wrong password"
wrong_times 1 login; check "(a wrong one is counted here)" [ "$(count sam~greetd)" = 1 ]; : > $T/sam~greetd
for _ in 1 2 3 4 5 6; do login - >/dev/null; done
check "giving up while asked (Ctrl+C, Escape) is not counted" [ ! -s $T/sam~greetd ]
try greetd nobody-here x >/dev/null; check "a name that does not exist leaves no file" not ls $T/nobody-here* 2>/dev/null
check "a session that asks nobody still gets its credentials" try greetd sam setcred

echo "== whatever is wrong with it, PAM goes on"
goes_on() { check "$1: the right password opens" login sam-right; check "$1: a wrong one does not" not login nonsense; }
for junk in "junk" "9" "" "-5 -5" "9 99999999999999999999999999" "99999999999999999999 9" "\$(reboot) 1"; do
    echo "$junk" > $T/sam~greetd; check "a count that says '$junk'" login sam-right
done
rm -f $T/sam~greetd; mkdir $T/sam~greetd; goes_on "its file is a folder"; rmdir $T/sam~greetd
chmod 0 $T/sam; check "the person's file cannot be opened" lock sam-right; rm $T/sam; check "the person's file is gone" lock sam-right
mv $G $G.away; goes_on "the program is gone"
printf '#!/bin/sh\nexit 77\n' > $G; chmod 755 $G; goes_on "it ends with an error"
printf '#!/nowhere\n' > $G; goes_on "it cannot run"
printf '#!/bin/sh\nkill -9 $$\n' > $G; goes_on "it is killed"
chmod 644 $G; goes_on "it is no program"
mv $G.away $G
mv $T $T.away; : > $T; goes_on "the folder is a file"; rm $T; goes_on "the folder is gone"
rm -rf $T; mv $T.away $T
mkdir "$W/bin"; mv /usr/bin/date "$W/bin/"; goes_on "there is no clock"; mv "$W/bin/date" /usr/bin/
mount -t tmpfs -o size=4k,nr_inodes=1 none $T 2>/dev/null && { goes_on "the disk is full"; umount $T; }

echo "== company accounts: PAM has sss alone (sss's own profile; its module is unix's under another name)"
lib=$(dirname "$(find /usr/lib -name pam_unix.so | head -1)")
cp "$lib/pam_unix.so" "$lib/pam_sss.so"
printf 'Name: SSS authentication\nDefault: yes\nPriority: 128\nAuth-Type: Primary\nAuth:\n\t[success=end default=ignore]\tpam_sss.so use_first_pass\nAuth-Initial:\n\t[success=end default=ignore]\tpam_sss.so forward_pass\n' > /usr/share/pam-configs/sss
sed 's/^        if messages\[i\].contents.style in (1, 2):$/&\n            print("ASKED")/' "$W/try.py" > "$W/try-asked.py"
asked() { python3 "$W/try-asked.py" "$@" | grep -c ASKED; }
pam-auth-update --package --enable sss
check "beside unix: the right password opens" login sam-right
check "  a wrong one does not" not login nonsense
check "  and it is asked for once, right or wrong" [ "$(asked greetd sam sam-right)$(asked greetd sam nonsense)" = 11 ]
check "  giving up while asked is not asked again ($(asked greetd sam -))" [ "$(asked greetd sam -)" = 1 ]
: > $T/sam~greetd
mv $G $G.away
check "  without the program too: asked for once, right or wrong" [ "$(asked greetd sam sam-right)$(asked greetd sam nonsense)" = 11 ]
mv $G.away $G
pam-auth-update --package --disable unix
check "sss is alone now" not grep -qE '^[^#]*pam_unix.so (try_first|nullok)' /etc/pam.d/common-auth
check "the right password opens" login sam-right
check "  a wrong one does not" not login nonsense
check "  the lock screen too" lock sam-right
check "  and it is asked for once" [ "$(asked greetd sam sam-right)" = 1 ]
mv $G $G.away; goes_on "sss alone, and the program is gone"; mv $G.away $G
pam-auth-update --package --disable kite-password-wait kite-password-ask kite-password-count kite-password-right
check "with KiteOS's switched off, sss asks for itself" login sam-right
pam-auth-update --package --enable unix kite-password-wait kite-password-ask kite-password-count kite-password-right
rm -f /usr/share/pam-configs/sss; pam-auth-update --package --remove sss; rm -f "$lib/pam_sss.so"
check "unix is back, and sss gone" login sam-right

echo "== taken out again"
sed -n '/kite-password-guard: begin/,/kite-password-guard: end/p' "$P/DEBIAN/prerm" > "$W/prerm"
( set -- remove; . "$W/prerm" )
check "removing the package puts PAM's file back" cmp "$W/before" /etc/pam.d/common-auth
rm -f /usr/share/pam-configs/kite-password-*
check "and passwords go on working" login sam-right
echo "password guard: $pass passed, $fail failed"
[ $fail = 0 ]
