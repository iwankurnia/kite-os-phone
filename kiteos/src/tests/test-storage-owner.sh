#!/bin/bash
# kite-storage works as root on names in people's homes. An ordinary account ("mal") does with its own
# folders whatever it may, before, between and during that: nothing outside may change, and nothing
# that mal cannot read may come into mal's hands. (Audit of 27 December 2026, S1 and S9.) As root,
# in a throw-away folder; the account is made and deleted.      tests/test-storage-owner.sh [ROUNDS]
# shellcheck disable=SC2088  # a ~ in the words of a check is a word
set -uo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
KS=${KS:-$REPO/packages/kite-storage/usr/sbin/kite-storage}
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
rounds=${1:-25}
id kitemal >/dev/null 2>&1 && { echo "there is an account kitemal already"; exit 1; }
T=$(mktemp -d); chmod 755 "$T"
trap 'pkill -KILL -u kitemal 2>/dev/null; userdel -f kitemal 2>/dev/null; rm -rf "$T"' EXIT
useradd --home-dir "$T/home/mal" --shell /bin/bash kitemal
export KITE_STORAGE_CONF=$T/storage.conf KITE_STATE_DIR=$T/state KITE_EXT_MOUNT=$T/ext KITE_TEST_NO_MOUNTCHECK=1
export KITE_APPS_DB=$REPO/packages/kite-storage/usr/share/kite/storage/apps KITE_DESKTOP_OVERRIDES=$T/applications KITE_FSTAB=$T/fstab
printf 'EXT_UUID=test-uuid\nEXT_MOUNT=%s\n' "$T/ext" > "$KITE_STORAGE_CONF"
H=$T/home/mal E=$T/ext/kite/home/kitemal pass=0 fail=0
check() { local msg=$1; shift; if "$@"; then echo "  ok   $msg"; pass=$((pass + 1)); else echo "  FAIL $msg"; fail=$((fail + 1)); fi; }
mal() { setpriv --reuid kitemal --regid kitemal --init-groups env HOME="$H" "$@"; }
ks() { "$KS" "$@" >> "$T/said" 2>&1; }

fresh() {               # what is root's ("etc"), and mal's folder a/unit.d
    pkill -KILL -u kitemal 2>/dev/null
    rm -rf "${T:?}"/{etc,ext,state,home,said}
    mkdir -p "$T/etc/unit.d/deep" "$T/etc/secret.d" "$T/ext/kite" "$T/home"
    echo "the system's" > "$T/etc/unit.d/one.conf"; echo deep > "$T/etc/unit.d/deep/two"
    echo "for root alone" > "$T/etc/secret.d/key"; chmod 600 "$T/etc/secret.d/key"
    echo machine=test > "$T/ext/kite/.kite-storage"
    install -d -o kitemal -g kitemal "$H" "$H/a" "$H/a/unit.d" "$H/a/secret.d"
    mal sh -c "echo mine > '$H/a/unit.d/mine'; echo mine > '$H/a/secret.d/mine'"
    before=$(state)
}
state() { (cd "$T/etc" && find . -printf '%p %y %U %G %m %l %s\n' | sort; find . -type f -exec cat {} +); }
same() { [ "$(state)" = "$before" ]; }
no_secret() { ! grep -rqs "for root alone" "$T/home" "$T/ext"; }
away() { mal sh -c "mv '$H/a' '$H/a.mine' && ln -s '$T/etc' '$H/a'"; }           # ~/a is /etc now
home_again() { mal sh -c "rm '$H/a' && mv '$H/a.mine' '$H/a'"; }

echo "== a folder above becomes a link, after a move"
fresh; ks move-dir "$H/a/unit.d" --user kitemal
check "mal's folder is on the disk, and mal's" bash -c "[ -L '$H/a/unit.d' ] && [ \"\$(stat -c %U '$E/a/unit.d')\" = kitemal ]"
mal rm "$H/a/unit.d"; away
ks verify --repair
check "verify --repair leaves the system's folder of that name alone" same
check "  and says so" grep -q "is not one kitemal may change" "$T/said"
ks restore-dir "$H/a/unit.d"; check "bringing it back does too" same
ks heal; check "and heal" same

echo "== the same after the power went, at every moment"
for cut in out0 out1 out2 out3 out4 out-drop out5 back1 back2 back3 back4 back5 back-drop back6; do
    fresh
    case $cut in back*) ks move-dir "$H/a/unit.d" --user kitemal; KITE_TEST_CUT=$cut ks restore-dir "$H/a/unit.d" ;;
        *) KITE_TEST_CUT=$cut ks move-dir "$H/a/unit.d" --user kitemal ;; esac
    away; ks heal; ks verify --repair
    check "cut at $cut: nothing of the system's is touched" same
    home_again; ks heal; ks restore-dir "$H/a/unit.d"
    check "  and once ~/a is mal's again the folder is whole" grep -qx mine "$H/a/unit.d/mine"
done 2>/dev/null

echo "== a name that was never mal's"
fresh; away
ks move-dir "$H/a/unit.d" --user kitemal && said=moved || said=refused
check "~/a/unit.d with ~/a -> /etc is refused" bash -c "[ $said = refused ] && [ ! -e '$E/a/unit.d' ]"
ks move-dir "$H/a/secret.d" && said=moved || said=refused
check "  also without a name" bash -c "[ $said = refused ]"
check "  and nothing happened" same
mkdir -p "$T/srv/films"; chown kitemal: "$T/srv/films"
ks move-dir "$T/srv/films" && said=moved || said=refused; check "nor a person's folder as one of the system's" test "$said" = refused
rm -rf "$T/srv"; fresh; touch "$H/a/unit.d/roots"
ks move-dir "$H/a/unit.d" --user kitemal && said=moved || said=refused; check "nor one with another account's files in it" test "$said" = refused

echo "== the end on the external disk"
fresh; ks move-dir "$H/a/unit.d" --user kitemal
mal sh -c "mv '$E/a' '$E/b' && ln -s '$T/etc' '$E/a'"
ks restore-dir "$H/a/unit.d"; ks verify --repair; ks move-dir "$H/a/unit.d" --user kitemal
check "a link in mal's folder there leads nobody astray" same
fresh; mkdir -p "$T/ext/kite/home"; ln -s "$T/etc" "$E"
ks move-dir "$H/a/unit.d" --user kitemal; check "nor one in the place of that folder" same
fresh; chown -R kitemal: "$T/ext"; mal sh -c "mkdir -p '$T/ext/films' '$T/ext/kite/system'"
ks move-dir "$H/a/unit.d" --user kitemal
check "a disk whose top was mal's: KiteOS's folders are root's now, mal's own are not touched" bash -c \
    "[ \"\$(stat -c '%u %a' '$T/ext')\" = '0 1777' ] && [ \"\$(stat -c %u '$T/ext/kite')\$(stat -c %u '$T/ext/kite/system')\" = 00 ] && [ \"\$(stat -c %U '$T/ext/films')\" = kitemal ]"
check "  and mal cannot put another in their place" bash -c "! setpriv --reuid kitemal --regid kitemal --clear-groups mv '$T/ext/kite' '$T/ext/x' 2>/dev/null"

fresh; rm -rf "$T/ext/kite"; chown kitemal: "$T/ext"; mal ln -s "$T/etc" "$T/ext/kite"
set_up() { bash -c '. "$1"; mark_ext' _ "$KS" >> "$T/said" 2>&1; }
set_up && said=changed || said=refused
check "a disk that mal prepared, with a link for KiteOS's folder, is not set up" bash -c "[ $said = refused ]"
check "  and nothing is made where it leads" same
for name in system home apt-archives .kite-storage; do
    mal rm "$T/ext/kite" 2>/dev/null; rm -rf "$T/ext/kite"; chown kitemal: "$T/ext"; mal mkdir "$T/ext/kite"
    if [ $name = .kite-storage ]; then mal ln -s "$T/etc/new.conf" "$T/ext/kite/$name"; else mal ln -s "$T/etc" "$T/ext/kite/$name"; fi
    set_up; check "  nor through its $name" same
done
check "  (the last one is set up, with a mark of its own)" bash -c "[ -f '$T/ext/kite/.kite-storage' ] && [ ! -L '$T/ext/kite/.kite-storage' ] && [ -d '$T/ext/kite/home' ]"

echo "== while root is at it"
cat > "$T/race.py" <<'PY'
"""Swap two names for ever (renameat2, RENAME_EXCHANGE): now the folder, now the link."""
import ctypes, sys, time
libc = ctypes.CDLL(None)
a, b = (p.encode() for p in sys.argv[1:3])
while True:
    libc.renameat2(-100, a, -100, b, 2)
    time.sleep(float(sys.argv[3]))
PY
fresh
mal ln -s "$T/etc" "$H/a.link"
for n in $(seq "$rounds"); do
    name=unit.d; [ $((n % 2)) = 0 ] || name=secret.d
    mal python3 "$T/race.py" "$H/a" "$H/a.link" "0.00$((n % 7))" & racer=$!
    ks move-dir "$H/a/$name" --user kitemal; ks verify --repair; ks heal; ks restore-dir "$H/a/$name"; ks verify --repair
    { kill -KILL $racer; wait $racer; } 2>/dev/null; pkill -KILL -u kitemal
done
check "$rounds rounds with ~/a changing all the time: the system's folder is as it was" same
check "  and mal got nothing that is root's alone" no_secret
fresh
mal ln -s "$T/etc" "$H/a.link"; ks move-dir "$H/a/unit.d" --user kitemal; mal ln -s "$T/etc" "$E/a.link"
for n in $(seq "$rounds"); do
    mal python3 "$T/race.py" "$E/a" "$E/a.link" "0.00$((n % 7))" & racer=$!
    ks restore-dir "$H/a/unit.d"; ks move-dir "$H/a/unit.d" --user kitemal; ks verify --repair
    { kill -KILL $racer; wait $racer; } 2>/dev/null; pkill -KILL -u kitemal
done
check "the same on the external disk" same
check "  and nothing of root's alone" no_secret

echo "== a note is no question to root"
fresh; mkdir -p "$T/state/notes" "$T/hidden"; chmod 700 "$T/hidden"; touch "$T/hidden/there"
for name in there not-there; do
    printf 'kept\t%s\t%s\n' "$H/a" "$T/hidden/$name" > "$T/state/notes/20260101-$name"; chown kitemal "$T/state/notes/20260101-$name"
done
ks heal
check "what mal may not see is answered the same, there or not" test "$(find "$T/state/notes" -type f | wc -l)" != 1

echo "== Files > Properties as an administrator (kite-file-access)"
FA=$REPO/packages/kite-shell/usr/lib/kite/kite-file-access; export KITE_FILES_LIB=$REPO/packages/kite-shell/usr/lib/kite/apps
change() { echo "[$1]" | env ${ASKED:+PKEXEC_UID=$ASKED} python3 -B "$FA" >> "$T/said" 2>&1; }
fresh; install -d -o kitemal -g kitemal "$H/a/unit.d/deep"; mal touch "$H/a/unit.d/deep/x"; mal ln -s "$T/etc/unit.d/one.conf" "$H/a/unit.d/link"
change "{\"op\": \"owner\", \"path\": \"$H/a/unit.d\", \"user\": \"root\", \"recursive\": true}"
check "an owner is changed, with all in it, and a link itself" test "$(stat -c %U "$H/a/unit.d" "$H/a/unit.d/deep/x" "$H/a/unit.d/link" "$T/etc/unit.d/one.conf" | sort | uniq -c | tr -d ' \n')" = 4root
change "{\"op\": \"owner\", \"path\": \"$H/a/unit.d\", \"user\": \"kitemal\", \"recursive\": true}"
change "{\"op\": \"inside\", \"path\": \"$H/a/unit.d\", \"levels\": [\"none\", \"none\", \"none\"]}"
check "rights are changed inside, also when nobody may go in after" test "$(stat -c %a "$H/a/unit.d/deep" "$H/a/unit.d/deep/x" | tr '\n' ' ')" = "0 0 "
check "  and what a link leads to is as it was" same
fresh; away
for op in '"op": "mode", "mode": 511' '"op": "owner", "user": "kitemal", "recursive": true' '"op": "readonly", "on": false, "recursive": true'; do
    change "{$op, \"path\": \"$H/a/unit.d\"}" && said=changed || said=refused
    check "~/a -> /etc: $op is refused" bash -c "[ $said = refused ]"
done
check "  and nothing happened" same
ASKED=$(id -u kitemal) change "{\"op\": \"mode\", \"mode\": 420, \"path\": \"$H/a.mine/unit.d/mine\"}"
check "a link of whoever asks is theirs to use" bash -c "[ \$(stat -c %a '$H/a.mine/unit.d/mine') = 644 ]"
fresh; mal ln -s "$T/etc" "$H/a.link"; mal python3 "$T/race.py" "$H/a" "$H/a.link" 0 & racer=$!
for n in $(seq "$rounds"); do change "{\"op\": \"owner\", \"path\": \"$H/a/unit.d\", \"user\": \"kitemal\", \"recursive\": true}"; done
kill -KILL $racer; wait $racer 2>/dev/null; pkill -KILL -u kitemal
check "while ~/a changes all the time: nothing of the system's is given away" bash -c "[ -z \"\$(find '$T/etc' -user kitemal)\" ]"
# the same inside: a folder that is a link when root comes to it
fresh; mal ln -s "$T/etc" "$H/a/link"; mal python3 "$T/race.py" "$H/a/unit.d" "$H/a/link" 0 & racer=$!
for n in $(seq "$rounds"); do change "{\"op\": \"owner\", \"path\": \"$H/a\", \"user\": \"kitemal\", \"recursive\": true}"; done
kill -KILL $racer; wait $racer 2>/dev/null; pkill -KILL -u kitemal
check "  nor when it changes inside" bash -c "[ -z \"\$(find '$T/etc' -user kitemal)\" ]"

echo "== the login screen's picture (kite-login-theme)"
LT=$REPO/packages/kite-shell/usr/bin/kite-login-theme
export KITE_LOGIN_CONF=$T/login.conf KITE_LOGIN_STORE=$T/store KITE_ACCENT=$T/accent
printf '#!/bin/sh\nid -u >> "%s/who"\necho css\n' "$T" > "$T/accent"; chmod 755 "$T/accent"; install -m 666 /dev/null "$T/who"
fresh; printf '\211PNG and more' > "$T/etc/secret.d/shot.png"; chmod 600 "$T/etc/secret.d/shot.png"
mal sh -c "printf '\211PNG mine' > '$H/me.png'; ln -s '$T/etc/secret.d/shot.png' '$H/not.png'"
PKEXEC_UID=$(id -u kitemal) "$LT" "$H/me.png" > /dev/null
check "a picture of one's own is taken, and looked into without root's rights" bash -c "grep -q mine '$T/store/login-background.png' && [ \"\$(tail -1 '$T/who')\" = 65534 ]"
PKEXEC_UID=$(id -u kitemal) "$LT" "$H/not.png" > /dev/null 2>&1
check "one that only root may read is not, and the old one stays" bash -c "grep -q mine '$T/store/login-background.png' && ! grep -rqs 'and more' '$T/store' && [ \"\$(ls -A '$T/store' | grep -c background)\" = 1 ]"

echo "names under root: $pass passed, $fail failed"
[ $fail = 0 ]
