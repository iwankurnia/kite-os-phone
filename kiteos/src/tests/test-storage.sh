#!/bin/bash
# shellcheck disable=SC1090,SC2012,SC2001  # tests source the tool and list temp dirs
# Tests for kite-storage using a plain directory as the "external disk".
# Needs root (creates a throw-away user "kitetest" for the per-user tests,
# and deletes it again at the end; it used to stay behind on the laptop).
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
KS=$REPO/packages/kite-storage/usr/sbin/kite-storage
T=$(mktemp -d)
chmod 755 "$T"   # like a real mount point: other users may traverse it
made_user=
cleanup() {
    if [ -n "$made_user" ]; then
        # su's PAM session can leave a systemd user manager running as
        # kitetest, and userdel refuses a user with processes.
        loginctl terminate-user kitetest 2>/dev/null || true
        pkill -KILL -u kitetest 2>/dev/null || true
        userdel -r -f kitetest 2>&1 | grep -v 'mail spool' >&2 || true
    fi
    rm -rf "$T"
}
trap cleanup EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }

export KITE_STORAGE_CONF=$T/storage.conf
export KITE_STATE_DIR=$T/state
export KITE_EXT_MOUNT=$T/ext
export KITE_TEST_NO_MOUNTCHECK=1
export KITE_APPS_DB=$REPO/packages/kite-storage/usr/share/kite/storage/apps
export KITE_DESKTOP_OVERRIDES=$T/applications
mkdir -p "$T/ext/kite"
echo "machine=test" > "$T/ext/kite/.kite-storage"
printf 'EXT_UUID=test-uuid\nEXT_MOUNT=%s\n' "$T/ext" > "$KITE_STORAGE_CONF"

echo "== the power goes in the middle of a move"
CUT=$T/opt/cutapp; CUTEXT=$T/ext/kite/system$CUT
whole() { [ "$(cat "$CUT/a" "$CUT/b/c" 2>/dev/null)" = "one two" ]; }
tidy() { ! find "$T/opt" "$T/ext/kite" -name '*.kite-*' ! -name .kite-storage | grep -q .; }
made() { rm -rf "$CUT" "$CUT".* "$CUTEXT" "$CUTEXT".*; mkdir -p "$CUT/b"; printf 'one ' > "$CUT/a"; printf two > "$CUT/b/c"; }
for at in out0 out1 out2 out3 out4 out5; do
    made
    KITE_TEST_CUT=$at "$KS" move-dir "$CUT" >/dev/null 2>&1 || true
    "$KS" verify --repair >/dev/null 2>&1 || true
    check "cut at $at: the folder is there, whole, with nothing left beside it" bash -c "$(declare -f whole tidy); CUT='$CUT' T='$T'; whole && tidy"
    "$KS" move-dir "$CUT" >/dev/null 2>&1 || true
    check "  it can be moved" bash -c "$(declare -f whole tidy); CUT='$CUT' T='$T'; [ -L '$CUT' ] && whole && tidy && grep -q cutapp '$KITE_STATE_DIR/moved.tsv'"
    "$KS" restore-dir "$CUT" >/dev/null 2>&1 || true
    check "  and brought back" bash -c "$(declare -f whole tidy); CUT='$CUT' T='$T'; [ ! -L '$CUT' ] && whole && tidy && ! grep -q cutapp '$KITE_STATE_DIR/moved.tsv'"
done
for at in back1 back2 back3 back4 back5; do
    made; "$KS" move-dir "$CUT" >/dev/null
    KITE_TEST_CUT=$at "$KS" restore-dir "$CUT" >/dev/null 2>&1 || true
    "$KS" verify --repair >/dev/null 2>&1 || true
    check "bringing back, cut at $at: the folder is there, whole, with nothing left beside it" bash -c "$(declare -f whole tidy); CUT='$CUT' T='$T'; whole && tidy"
    "$KS" restore-dir "$CUT" >/dev/null 2>&1 || true
    check "  and it comes back" bash -c "$(declare -f whole tidy); CUT='$CUT' T='$T'; [ ! -L '$CUT' ] && whole && tidy && ! grep -q cutapp '$KITE_STATE_DIR/moved.tsv'"
done
made; KITE_TEST_CUT=out1 "$KS" move-dir "$CUT" >/dev/null 2>&1 || true
mkdir -p "$CUT"; echo new > "$CUT/profile"      # the app was opened meanwhile and made it anew
"$KS" verify --repair >/dev/null 2>&1 || true
check "a folder made anew after the cut is kept beside the real one" bash -c "$(declare -f whole); CUT='$CUT'; whole && [ \"\$(cat '$CUT'.new-*/profile)\" = new ]"
"$KS" verify --repair >/dev/null 2>&1 || true
check "... and told once, to the administrators" bash -c "[ \"\$(stat -c '%G %a' '$KITE_STATE_DIR'/notes/*)\" = 'sudo 440' ] && grep -qxP 'anew\t$CUT\t$CUT.new-\d+' '$KITE_STATE_DIR'/notes/*"
rm -rf "$CUT".new-*
# written to at the last moment, and the power goes before it has its name, or before it is told
for at in late1 late2; do
    made; rm -rf "$KITE_STATE_DIR/notes"
    # (a shell of its own: the cut ends $$, which in "( )" is this script)
    # shellcheck disable=SC2016
    KS=$KS CUT=$CUT KITE_TEST_CUT=$at bash -c 'set +u; . "$KS"; eval "real_$(declare -f moving_drop)"
        moving_drop() { real_moving_drop "$@"; echo late > "$CUT.kite-moving/late"; }
        cmd_move_dir "$CUT"; echo "not cut" > "$KITE_STATE_DIR/not-cut"' >/dev/null 2>&1 || true
    check "(the power went at $at)" test ! -e "$KITE_STATE_DIR/not-cut"
    "$KS" heal >/dev/null 2>&1 || true
    check "written to late, cut at $at: kept, and told once" bash -c "grep -qx late '$CUT'.kept-*/late && [ \"\$(cat '$KITE_STATE_DIR'/notes/* | wc -l)\" = 1 ] &&
        [ -e \"\$(cut -f3 '$KITE_STATE_DIR'/notes/*)/late\" ] && ! ls '$KITE_STATE_DIR'/notes/.[0-9]* 2>/dev/null"
done
rm -rf "$KITE_STATE_DIR/notes" "$CUT".kept-*; "$KS" restore-dir "$CUT" >/dev/null 2>&1
made; KITE_TEST_CUT=back1 bash -c '"$0" move-dir "$1" >/dev/null; KITE_TEST_CUT=back1 "$0" restore-dir "$1"' "$KS" "$CUT" >/dev/null 2>&1 || true
mv "$T/ext/kite" "$T/ext/away"; "$KS" verify --repair >/dev/null 2>&1 || true; mv "$T/ext/away" "$T/ext/kite"
"$KS" verify --repair >/dev/null 2>&1 || true
check "cut while the disk is taken away too: whole once it is back" bash -c "$(declare -f whole tidy); CUT='$CUT' T='$T'; whole && tidy"
"$KS" restore-dir "$CUT" >/dev/null 2>&1 || true
made; flock "$KITE_STATE_DIR/moving.lock" sleep 8 & sleep 0.3
KITE_TEST_CUT=out1 true; printf 'out\tdata\tfolder\t-\t%s\t%s\t%s\t1\n' "$CUT" "$CUTEXT" "$CUT.kite-moving" > "$KITE_STATE_DIR/moving.tsv"; mv "$CUT" "$CUT.kite-moving"
"$KS" verify --repair --quiet >/dev/null 2>&1 || true
check "a move that goes on is not taken for a broken one" test -d "$CUT.kite-moving"
wait; "$KS" verify --repair --quiet >/dev/null 2>&1 || true
check "  one that is over is" bash -c "$(declare -f whole); CUT='$CUT'; whole"
ln -s "$T/opt" "$T/way"; ( exec 8>>"$CUT/open"; sleep 6 ) & sleep 0.3
"$KS" move-dir "$T/way/cutapp" >/dev/null 2>&1 && said=moved || said=refused
check "in use, through a link on the way: refused" test "$said" = refused
wait; rm -rf "$T/way"; made; printf 'x' > "$CUT/tab"; mv "$CUT" "$CUT"$'\t'x
"$KS" move-dir "$CUT"$'\t'x >/dev/null 2>&1 && said=moved || said=refused
check "a tab in the name: refused, and nothing happened" bash -c "[ $said = refused ] && [ -d '$CUT'\$'\\t'x ]"
rm -rf "$CUT"*

made; KITE_TEST_CUT=out1 "$KS" move-dir "$CUT" >/dev/null 2>&1 || true; mv "$T/ext/kite" "$T/ext/away"
"$KS" heal >/dev/null 2>&1 || true; mv "$T/ext/away" "$T/ext/kite"
check "kite-storage heal, as at the start of the computer, without the disk: the folder is in its place" bash -c "$(declare -f whole); CUT='$CUT'; [ ! -L '$CUT' ] && whole"
rm -rf "$CUT"* "$CUTEXT"*

echo "== every cut, and what a person does before it is put right"
for n in 0 1 2 3; do "$REPO/tests/test-storage-cuts.sh" $n 4 > "$T/cuts-$n" 2>&1 & done; wait
for n in 0 1 2 3; do check "part $n: $(tail -1 "$T/cuts-$n")" grep -q ' 0 faults$' "$T/cuts-$n"; grep FAIL "$T/cuts-$n" || true; done

echo "== move-dir / restore-dir (system folder)"
APP=$T/opt/fakeapp
mkdir -p "$APP/bin" "$APP/share"
head -c 3000000 /dev/urandom > "$APP/share/data.bin"
printf '#!/bin/sh\necho hello-from-fakeapp\n' > "$APP/bin/fakeapp"
chmod 755 "$APP/bin/fakeapp"
ln -s ../share/data.bin "$APP/bin/link"
sum_before=$(sha256sum "$APP/share/data.bin" | cut -d' ' -f1)

"$KS" move-dir "$APP" >/dev/null
check "folder replaced by a symlink" test -L "$APP"
check "symlink points into the external disk" test "$(readlink "$APP")" = "$T/ext/kite/system$APP"
check "program still runs through the link" test "$("$APP/bin/fakeapp")" = hello-from-fakeapp
check "data intact" test "$(sha256sum "$APP/share/data.bin" | cut -d' ' -f1)" = "$sum_before"
check "inner symlink preserved" test -L "$T/ext/kite/system$APP/bin/link"
check "no leftovers" test ! -e "$APP.kite-moving"
check "recorded in state" grep -q "$APP" "$KITE_STATE_DIR/moved.tsv"

"$KS" restore-dir "$APP" >/dev/null
check "restored as a real folder" bash -c "[ -d '$APP' ] && [ ! -L '$APP' ]"
check "data intact after restore" test "$(sha256sum "$APP/share/data.bin" | cut -d' ' -f1)" = "$sum_before"
check "external copy removed" test ! -e "$T/ext/kite/system$APP"
check "state cleared" bash -c "! grep -q '$APP' '$KITE_STATE_DIR/moved.tsv'"

echo "== move-dir refuses dangerous folders"
for d in /boot /etc/ssh /var/lib/apt /home; do
    if "$KS" move-dir "$d" >/dev/null 2>&1; then bad "move-dir $d should be refused"; else ok "move-dir $d refused"; fi
done
check "/boot untouched" test -d /boot -a ! -L /boot
if "$KS" move-dir "$APP" --user root >/dev/null 2>&1; then bad "--user: a folder outside the home should be refused"
else ok "--user: a folder outside the home is refused"; fi
check "refused folder left in place" bash -c "[ -d '$APP' ] && [ ! -L '$APP' ]"
if (unset KITE_TEST_NO_MOUNTCHECK; . "$KS"; mkdir -p "$T/plain"; dir_is_protected "$T/plain") 2>/dev/null; then
    bad "an ordinary folder looked protected"; else ok "an ordinary folder is not protected"; fi
mkdir -p "$T/mnt-parent/inner"
if mount -t tmpfs none "$T/mnt-parent/inner" 2>/dev/null; then
    if (unset KITE_TEST_NO_MOUNTCHECK; . "$KS"; dir_is_protected "$T/mnt-parent"); then ok "a folder with a disk mounted inside is protected"
    else bad "a folder with a disk mounted inside should be protected"; fi
    umount "$T/mnt-parent/inner"
else
    echo "  skip mount-point check (cannot mount tmpfs here)"
fi

echo "== verify / repair"
"$KS" move-dir "$APP" >/dev/null
# Simulate something replacing the link with a real folder.
rm "$APP"; mkdir -p "$APP"; echo new > "$APP/file"
if "$KS" verify >/dev/null 2>&1; then bad "verify should report the broken link"; else ok "verify reports the broken link"; fi
"$KS" verify --repair >/dev/null 2>&1 || true
check "repair moved it back to the external disk" test -L "$APP"
check "repaired content kept" test "$(cat "$APP/file")" = new
"$KS" restore-dir "$APP" >/dev/null

echo "== per-user app data (brave-browser profile)"
if ! id kitetest >/dev/null 2>&1; then
    useradd -m -s /bin/bash kitetest
    made_user=1
fi
H=$(getent passwd kitetest | cut -d: -f6)
rm -rf "$H/.config/BraveSoftware" "$H/.cache/BraveSoftware" "$T/ext/kite/home"
install -d -o kitetest -g kitetest "$H/.config/BraveSoftware/Brave-Browser/Default"
echo '{"pref":1}' > "$H/.config/BraveSoftware/Brave-Browser/Default/Preferences"
chown -R kitetest:kitetest "$H/.config"

"$KS" move-data brave-browser --user kitetest >/dev/null
check "profile folder is a link" test -L "$H/.config/BraveSoftware"
check "cache folder created and linked (app not run yet)" test -L "$H/.cache/BraveSoftware"
check "profile readable through the link" grep -q pref "$H/.config/BraveSoftware/Brave-Browser/Default/Preferences"
check "external folders owned by the user" test "$(stat -c %U "$T/ext/kite/home/kitetest/.config")" = kitetest
check "user can write through the link" setpriv --reuid=kitetest --regid=kitetest --init-groups sh -c "touch '$H/.config/BraveSoftware/written-by-user'"

"$KS" restore-data brave-browser --user kitetest >/dev/null
check "profile back on internal disk" bash -c "[ -d '$H/.config/BraveSoftware' ] && [ ! -L '$H/.config/BraveSoftware' ]"
check "file written while external survived" test -f "$H/.config/BraveSoftware/written-by-user"
check "ownership kept after restore" test "$(stat -c %U "$H/.config/BraveSoftware/written-by-user")" = kitetest

echo "== APT pre-install hook"
printf 'app\tfakepkg\t-\t/opt/fakepkg\t%s\n' "$T/ext/kite/system/opt/fakepkg" >> "$KITE_STATE_DIR/moved.tsv"
hook_input() {
    printf 'VERSION 2\nAPT::Architecture=amd64\n\n'
    printf 'fakepkg 1.0 < 1.1 /var/cache/apt/archives/fakepkg_1.1_all.deb\n'
    printf 'otherpkg - < 2.0 /var/cache/apt/archives/otherpkg_2.0_all.deb\n'
}
if hook_input | "$KS" apt-pre-install >/dev/null 2>&1; then ok "allows upgrade while the disk is connected"; else bad "should allow upgrade while connected"; fi
mv "$T/ext/kite/.kite-storage" "$T/ext/kite/.kite-storage.off"
if hook_input | "$KS" apt-pre-install 2>/dev/null; then bad "should block upgrade while disconnected"; else ok "blocks upgrade while the disk is disconnected"; fi
printf 'VERSION 2\n\nfakepkg 1.0 > - **REMOVE**\n' | "$KS" apt-pre-install 2>/dev/null && bad "should block removal while disconnected" || ok "blocks removal while the disk is disconnected"
printf 'VERSION 2\n\notherpkg - < 2.0 /x/otherpkg_2.0_all.deb\n' | "$KS" apt-pre-install 2>/dev/null && ok "unrelated packages are not blocked" || bad "unrelated packages must not be blocked"
mv "$T/ext/kite/.kite-storage.off" "$T/ext/kite/.kite-storage"

echo "== remove"
if "$KS" remove kite-system >/dev/null 2>&1; then bad "remove must refuse KiteOS packages"; else ok "remove refuses KiteOS packages"; fi
if "$KS" remove no-such-package-kitetest >/dev/null 2>&1; then bad "remove must refuse packages that are not installed"; else ok "remove refuses packages that are not installed"; fi
if "$KS" remove --purge >/dev/null 2>&1; then bad "remove must refuse unknown options"; else ok "remove refuses unknown options"; fi

echo "== update and remove clear away only what they left over"
# A stand-in for apt: $A/unneeded is what an autoremove would take; an upgrade
# adds $A/dropped to it, removing an app $A/came-with. Like apt, it leaves out
# what APT::NeverAutoRemove names. dpkg-query knows $A/installed and $A/rc.
A=$T/apt; mkdir -p "$A/bin"
cat > "$A/bin/apt-get" <<'EOF'
#!/bin/bash
echo "apt-get $*" >> "$A/calls"
sim=0 keep=() cmd="" pkgs=()
while [ $# -gt 0 ]; do
    case "$1" in
        -o) shift; case "$1" in APT::NeverAutoRemove::=*) keep+=(-e "${1#*::=}") ;; esac ;;
        -s) sim=1 ;;
        -*) ;;
        *) if [ -z "$cmd" ]; then cmd=$1; else pkgs+=("$1"); fi ;;
    esac
    shift
done
drop() { grep -vxF "$1" "$A/$2" > "$A/tmp"; cat "$A/tmp" > "$A/$2"; }
case "$cmd" in
    full-upgrade)
        [ "$FAILS" != upgrade ] || exit 100
        if [ "$FAILS" = reader ]; then for n in 1 2 3 4 5; do echo "Unpacking $n"; sleep 0.2; done; echo unpacked >> "$A/calls"; fi
        cat "$A/dropped" >> "$A/unneeded" ;;
    install) for p in "${pkgs[@]}"; do [ $sim = 1 ] || { cp "$p" "$A/got.deb"; echo "got $p" >> "$A/calls"; }; done 2>/dev/null ;;
    clean) [ "$FAILS" != clean ] || exit 100 ;;
    remove)
        if [ $sim = 1 ]; then printf 'Remv %s [1]\n' "${pkgs[@]}"; exit 0; fi
        for p in "${pkgs[@]}"; do drop "$p" installed; done
        cat "$A/came-with" >> "$A/unneeded" ;;
    autoremove)
        [ "$FAILS" != simulation ] || exit 100
        while read -r p; do
            if [ ${#keep[@]} -gt 0 ] && grep -qE "${keep[@]}" <<< "${p%%:*}"; then continue; fi
            if [ $sim = 1 ]; then echo "Remv $p [1]"; continue; fi
            [ "$FAILS" != autoremove ] || exit 100
            drop "$p" installed; drop "$p" unneeded
            echo "$p" >> "$A/rc"
        done < <(cat "$A/unneeded") ;;
esac
exit 0
EOF
cat > "$A/bin/dpkg-query" <<'EOF'
#!/bin/bash
for p in "$@"; do
    case "$p" in -*) continue ;; esac
    if grep -qxF "$p" "$A/installed"; then echo "ii  $p"; elif grep -qxF "$p" "$A/rc"; then echo "rc  $p"; fi
done
EOF
cat > "$A/bin/apt-mark" <<'EOF'
#!/bin/bash
echo "apt-mark $*" >> "$A/calls"
if [ "$1" = showauto ] && [ "$2" = app-lib ]; then echo app-lib; fi
EOF
chmod 755 "$A/bin"/*
export A
# apt_run FAILS COMMAND...: an app, two packages unneeded before (one i386)
# and a kernel the automatic updates left behind, then kite-storage COMMAND.
apt_run() {
    export FAILS=$1; shift
    : > "$A/calls"; : > "$A/rc"
    printf '%s\n' orphan-c++1.0 orphan32:i386 linux-image-6.12.41+deb13-amd64 > "$A/unneeded"
    printf '%s\n' app-lib linux-image-6.12.48+deb13-amd64 linux-kbuild-6.12.48+deb13 > "$A/dropped"
    echo app-lib > "$A/came-with"
    { echo app; cat "$A/unneeded" "$A/dropped"; } > "$A/installed"
    rc=0; out=$(PATH=$A/bin:$PATH KITE_FLATPAK=$A/none "$KS" "$@" 2>&1) || rc=$?
}
there() { local p; for p in "$@"; do grep -qxF "$p" "$A/installed" || return 1; done; }
gone()  { local p; for p in "$@"; do ! grep -qxF "$p" "$A/installed" || return 1; done; }
called() { grep -qF -- "$1" "$A/calls"; }
says()  { grep -qF -- "$1" <<< "$out"; }
not()   { ! "$@"; }
old1=linux-image-6.12.41+deb13-amd64 old2=linux-image-6.12.48+deb13-amd64 old3=linux-kbuild-6.12.48+deb13

apt_run nothing update
check "update: succeeds" test "$rc" = 0
check "update: what was unneeded before stays" there orphan-c++1.0 orphan32:i386
check "update: what it left over goes" gone app-lib
check "update: old kernels go, also one that was unneeded before" gone $old1 $old2 $old3
check "update: ... they alone are purged; the leftovers' settings stay" test "$(grep -E -- 'purge' "$A/calls" | sed 's/.* purge //')" = "$old1 $old2 $old3"
check "update: apt is told what stays" called "-o APT::NeverAutoRemove::=^orphan-c[+][+]1[.]0\$ -o APT::NeverAutoRemove::=^orphan32\$ "
check "update: says what it kept" says "before this update either: orphan-c++1.0 orphan32:i386 ("
apt_run autoremove update
check "update: a failed clean-up does not fail it" test "$rc" = 0
check "update: ... it is a warning" says "warning: the update is installed, but what it left over could not be removed"
check "update: ... and what stayed is marked automatic again" called "apt-mark auto $old1 app-lib $old2 $old3"
apt_run simulation update
check "update: apt cannot say what was unneeded: a success, nothing removed" test "$rc" = 0 -a "$(wc -l < "$A/installed")" = 7
check "update: ... it says so" says "nothing was removed after it"
apt_run clean update
check "update: failing to empty the download folder does not fail it" test "$rc" = 0
apt_run upgrade update
check "update: a failed upgrade does fail" test "$rc" != 0
check "update: ... and nothing is cleared away" not called "-y autoremove"
apt_run nothing remove app
check "remove: the app and what only it needed go" gone app app-lib
check "remove: what was unneeded before stays, old kernels too" there orphan-c++1.0 orphan32:i386 $old1
check "remove: nothing is purged" not called purge
apt_run autoremove remove app
check "remove: a failed clean-up does not fail it" test "$rc" = 0
check "remove: ... it is a warning" says "warning: could not remove the packages only app needed"

apt_run nothing install app-lib
check "install: updating one automatic package leaves it automatic" called "apt-mark auto app-lib"
apt_run nothing install app
check "install: ... and one that was asked for stays so" not called "apt-mark auto"

echo "== the program that started it goes away"
export FAILS=reader; : > "$A/calls"
{ PATH=$A/bin:$PATH KITE_FLATPAK=$A/none "$KS" update 2>&1 || true; } | head -n 1 >/dev/null
for _ in 1 2 3 4 5 6 7 8 9 10; do if called "-y autoremove"; then break; fi; sleep 0.3; done
check "an update goes on to its end when nobody reads what it prints" called unpacked
check "... and clears up after itself" called "-y autoremove"

cat > "$A/bin/dpkg" <<'EOF'
#!/bin/bash
case "$*" in
    *--audit*) echo half-installed ;;
    *--configure*) for n in 1 2 3 4 5; do echo "Setting up $n"; sleep 0.2; done; echo configured >> "$A/calls" ;;
esac
EOF
chmod 755 "$A/bin/dpkg"; : > "$A/calls"
{ PATH=$A/bin:$PATH python3 "$REPO/packages/kite-system/usr/bin/kite-update" --repair 2>&1 || true; } | head -n 1 >/dev/null
for _ in 1 2 3 4 5 6 7 8 9 10; do if called configured; then break; fi; sleep 0.3; done
check "kite-update goes on too" called configured
rm "$A/bin/dpkg"

echo "== a .deb file"
mkdir -p "$T/deb/DEBIAN" "$T/downloads"
make_deb() { printf 'Package: %s\nVersion: 1\nArchitecture: all\nMaintainer: x <x@example.org>\nDescription: x\n' "$1" > "$T/deb/DEBIAN/control"
    dpkg-deb --build --nocheck "$T/deb" "$T/downloads/app.deb" >/dev/null; }
make_deb good
sum=$(sha256sum < "$T/downloads/app.deb" | cut -d' ' -f1)
apt_run nothing install --expect-sha256 "$sum" "$T/downloads/app.deb"
check "installed when it is the file that was looked at" test "$rc" = 0 -a "$(sha256sum < "$A/got.deb" | cut -d' ' -f1)" = "$sum"
check "... from root's copy, named after the package, which is gone afterwards" bash -c \
    "grep -q 'got /var/tmp/kite-deb.*/good.deb' '$A/calls' && ! ls -d /var/tmp/kite-deb.* 2>/dev/null"
rm -f "$A/got.deb"; make_deb other
apt_run nothing install --expect-sha256 "$sum" "$T/downloads/app.deb"
check "refused when it was exchanged after the question" test "$rc" != 0 -a ! -e "$A/got.deb"
check "... and says so" says "it has changed since you were asked about it"
make_deb ../../../../etc/evil
apt_run nothing install "$T/downloads/app.deb"
check "a package name that is a path is refused" test "$rc" != 0 -a ! -e "$A/got.deb" -a ! -e /etc/evil.deb

echo "== the external disk may not bring programs that run as root"
export KITE_FSTAB=$T/fstab
old_line="UUID=test-uuid $T/ext ext4 defaults,noatime,nofail,x-systemd.device-timeout=5s 0 2"
printf 'EXT_UUID=test-uuid\nEXT_MOUNT=%s\nEXT_FSTYPE=ext4\n' "$T/ext" > "$KITE_STORAGE_CONF"
start_fstab() { printf 'UUID=root / ext4 defaults 0 1\n%s\n' "$old_line" > "$KITE_FSTAB"; rm -f "$KITE_STATE_DIR/nosuid"; }
fakeapp=$T/ext/kite/system/opt/fakepkg; mkdir -p "$fakeapp"
pkg=$(dpkg-query -W -f='${Package}\n' | awk 'NR == 1')
printf 'app\t%s\t-\t%s\t%s\n' "$pkg" "$T/opt/fakepkg" "$fakeapp" > "$KITE_STATE_DIR/moved.tsv"
ln -s "$fakeapp" "$T/opt/fakepkg"
cp /bin/true "$fakeapp/helper"; chmod 4755 "$fakeapp/helper"
start_fstab; "$KS" verify --repair --quiet || true
check "an app on it needs its setuid helper: the line stays" grep -qxF "$old_line" "$KITE_FSTAB"
mv "$fakeapp/helper" "$fakeapp/chrome-sandbox"
"$KS" verify --repair --quiet || true
check "else a disk set up before gets nosuid and nodev" grep -qx "UUID=test-uuid $T/ext ext4 defaults,nosuid,nodev,noatime,.* 0 2" "$KITE_FSTAB"
check "... and the other lines are as they were" grep -qx 'UUID=root / ext4 defaults 0 1' "$KITE_FSTAB"
start_fstab; : > "$KITE_STATE_DIR/nosuid"; "$KS" verify --repair --quiet || true
check "... once: a line put back by hand is left alone" grep -qxF "$old_line" "$KITE_FSTAB"

echo "== a folder of a person's that is a real folder again"
mkdir -p "$T/ext/kite/home/kitetest/Videos" "$H/Videos"
echo old > "$T/ext/kite/home/kitetest/Videos/only-there"; echo new > "$H/Videos/new"; chown -R kitetest: "$H/Videos" "$T/ext/kite/home/kitetest/Videos"
printf 'data\tfolder\tkitetest\t%s\t%s\n' "$H/Videos" "$T/ext/kite/home/kitetest/Videos" > "$KITE_STATE_DIR/moved.tsv"
"$KS" verify --repair --quiet 2>/dev/null || true
check "goes back to the external disk, and what was there is kept beside it" bash -c \
    "[ -L '$H/Videos' ] && [ -e '$H/Videos/new' ] && grep -qx old '$T/ext/kite/home/kitetest/Videos.stale-'*/only-there"
check "... and told" grep -qxP "older\t$H/Videos\t$T/ext/kite/home/kitetest/Videos.stale-\d+" "$KITE_STATE_DIR"/notes/*
: > "$KITE_STATE_DIR/moved.tsv"

echo "== names that an ordinary account changes under root"
"$REPO/tests/test-storage-owner.sh" > "$T/owner" 2>&1 || true
check "$(tail -1 "$T/owner")" grep -q ' 0 failed$' "$T/owner"; grep FAIL "$T/owner" || true

echo "== a folder that changes while it is moved"
# CHANGE runs on the folder that is copied, right after the copy was compared
moving_with() {
    local change=$1; shift
    ( set +u; . "$KS"
      eval "whole_$(declare -f copy_verified)"
      # shellcheck disable=SC2317  # cmd_move_dir calls it
      copy_verified() { whole_copy_verified "$@"; (cd "$1" && eval "$change"); }
      "$@" )
}
V=$H/Films E=$T/ext/kite/home/kitetest/Films
films() { rm -rf "$V" "$E"; mkdir -p "$V/a"; echo one > "$V/a/1"; echo two > "$V/a/2"; echo three > "$V/3"; chown -R kitetest: "$V"; }
change='echo later > a/1; rm a/2; mkdir -p b; echo new > b/4; ln -s 3 link; chown -hR kitetest: .'
latest() { [ "$(cat "$1/a/1")" = later ] && [ ! -e "$1/a/2" ] && [ "$(cat "$1/b/4")" = new ] && [ "$(readlink "$1/link")" = 3 ] && [ "$(cat "$1/3")" = three ]; }
nothing_left() { ! ls -d "$V".kite-* "$E".kite-* >/dev/null 2>&1; }
films
moving_with "$change" cmd_move_dir "$V" --user kitetest >/dev/null || true
check "what changed after the comparison is on the disk" test -L "$V" -a "$(latest "$V" && echo yes)" = yes
check "... and nothing is left behind" nothing_left
moving_with 'echo back > 3' cmd_restore_dir "$V" >/dev/null || true
check "the same on the way back" test ! -L "$V" -a "$(cat "$V/3")" = back
check "... and nothing is left behind" nothing_left

films
exec 7>> "$V/a/1"
rc=0; out=$("$KS" move-dir "$V" --user kitetest 2>&1) || rc=$?
check "a folder with a file open for writing is not moved" test "$rc" != 0 -a ! -L "$V" -a ! -e "$E"
check "... and says which program it is" bash -c "grep -q 'is in use (.*test-storage' <<< \"\$1\"" _ "$out"
exec 7>&-
# opened during the copy: rolled back
rc=0; (moving_with "exec 7>> 3; sleep 20 & echo \$! > '$T/writer'" cmd_move_dir "$V" --user kitetest >/dev/null 2>&1) || rc=$?
check "one opened meanwhile: everything is as it was" test "$rc" != 0 -a ! -L "$V" -a -e "$V/a/1" -a ! -e "$E"
check "... and nothing is left behind" nothing_left
kill "$(cat "$T/writer")" 2>/dev/null || true
exec 7< "$V/a/1"
"$KS" move-dir "$V" --user kitetest >/dev/null
check "a file that is only read is no reason" test -L "$V"
exec 7<&-
if "$KS" move-dir "$V/a" --user kitetest >/dev/null 2>&1; then bad "a folder in a moved folder was moved again"
else check "a folder in a moved folder stays where it is" test -e "$V/a/1"; fi
mkdir -p "$H/Outer/inner"; chown -R kitetest: "$H/Outer"; "$KS" move-dir "$H/Outer/inner" --user kitetest >/dev/null
if "$KS" move-dir "$H/Outer" --user kitetest >/dev/null 2>&1; then bad "a folder with a moved one in it should be refused"
else check "a folder with a moved one in it is refused" test -d "$H/Outer/inner" -a ! -L "$H/Outer"; fi
"$KS" restore-dir "$H/Outer/inner" >/dev/null; "$KS" restore-dir "$V" >/dev/null
# something written to the old folder at the last moment (by a program that stands in it)
mkdir -p "$T/late/x"; since=$(date +%s.%N); sleep 0.05; echo x > "$T/late/x/y"
rm -rf "$KITE_STATE_DIR/notes"
# shellcheck disable=SC2034  # drop_moved's callers have these
( . "$KS"; orig=$H/Films user=kitetest; drop_moved "$T/late" "$since" "$H/Films" ) > "$T/said" 2>&1
check "a folder something was written to at the last moment is kept, beside the other" bash -c "[ ! -e '$T/late' ] && [ -e '$H/Films'.kept-*/x/y ]"
check "... App Centre is told so" grep -q "^kite-storage: partial: “$H/Films” was moved, but .*“$H/Films.kept-" "$T/said"
check "... and whoever's folder it is, in a note for them alone" bash -c \
    "[ \"\$(stat -c '%U %a' '$KITE_STATE_DIR'/notes/*)\" = 'kitetest 400' ] && grep -qP '^late\t$H/Films\t$H/Films.kept-' '$KITE_STATE_DIR'/notes/*"
"$KS" heal
check "... which stays while both are there" bash -c "[ -e '$KITE_STATE_DIR'/notes/* ]"
rm -rf "$H/Films".kept-*; "$KS" heal
check "... and goes with the other one" bash -c "! ls '$KITE_STATE_DIR'/notes/* 2>/dev/null"
mkdir -p "$T/late"; sleep 0.05
# shellcheck disable=SC2034
( . "$KS"; orig=$T/late; drop_moved "$T/late" "$(date +%s.%N)" "$T/late" )
check "... and else it goes" test ! -e "$T/late"

echo "== the Trash on the external disk"
uid=$(id -u kitetest)
"$KS" verify --repair --quiet || true
check "is made for each person, for them alone" test "$(stat -c '%U %a' "$T/ext/.Trash-$uid" 2>/dev/null)" = "kitetest 700"
check "... and for nobody else" test "$(find "$T/ext" -maxdepth 1 -name '.Trash-*' -uid -1000 | wc -l)" = 0
rmdir "$T/ext/.Trash-$uid"; mkdir "$T/target"; ln -s "$T/target" "$T/ext/.Trash-$uid"
"$KS" verify --repair --quiet || true
check "a link of that name is not followed" test "$(stat -c %U "$T/target")" = root -a -L "$T/ext/.Trash-$uid"
rm "$T/ext/.Trash-$uid"
mv "$T/ext/kite/.kite-storage" "$T/ext/kite/.off"; "$KS" verify --repair --quiet || true
check "nothing is made where the disk is not connected" test ! -e "$T/ext/.Trash-$uid"
mv "$T/ext/kite/.off" "$T/ext/kite/.kite-storage"
"$KS" move-dir "$V" --user kitetest >/dev/null
check "the next thing done with the disk makes it too" test -d "$T/ext/.Trash-$uid"
check "Files can use it" setpriv --reuid=kitetest --regid=kitetest --init-groups env HOME="$H" \
    python3 -c "import sys; sys.path.insert(0, '$REPO/packages/kite-shell/usr/lib/kite/apps')
from kitefiles import trash
t = trash.TrashDir('$T/ext/.Trash-$uid', topdir='$T/ext')
item = t.put('$V/3')
sys.exit(not (t.usable() and item in t.items() or [i.name for i in t.items()] == ['3']))"
"$KS" restore-dir "$V" >/dev/null

echo "== launcher overrides"
# awk reads everything (head would SIGPIPE dpkg-query under pipefail), and
# dpkg-query exits 1 when any launcher has no owner, as on CI runners.
pkg=$(dpkg-query -S /usr/share/applications/*.desktop 2>/dev/null |
      awk -F': ' 'NR == 1 { sub(/[,:].*/, "", $1); print $1 }' || true)
if [ -n "$pkg" ]; then
    # shellcheck source=/dev/null
    ( . "$KS"; write_desktop_overrides "$pkg" )
    f=$(ls "$KITE_DESKTOP_OVERRIDES"/*.desktop 2>/dev/null | head -n1 || true)
    check "override written for $pkg" test -n "$f"
    check "Exec wrapped with kite-ext-run" grep -q '^Exec=/usr/bin/kite-ext-run ' "$f"
    ( . "$KS"; remove_desktop_overrides "$pkg" )
    check "override removed" bash -c "! ls '$KITE_DESKTOP_OVERRIDES'/*.desktop >/dev/null 2>&1"
fi

echo "== candidate detection on real packages"
out=$("$KS" candidates dpkg coreutils 2>&1)
check "never proposes shared system folders" bash -c "! grep -Eq '  /(usr|usr/share|usr/lib|opt|etc)$' <<< \"\$1\"" _ "$out"
lo=$(dpkg-query -W -f='${Package}\n' 'libreoffice-core*' 2>/dev/null | head -n1 || true)
if [ -n "$lo" ]; then
    out=$("$KS" candidates "$lo" 2>&1)
    echo "$out" | sed 's/^/     /'
    check "shared folder /usr/lib/libreoffice not offered for one package" bash -c "! grep -q '/usr/lib/libreoffice$' <<< \"\$1\"" _ "$out"
fi

echo
echo "== clean-up"
cleanup; made_user=
check "throw-away user kitetest removed (not left on the laptop or its login screen)" bash -c "! id kitetest >/dev/null 2>&1 && [ ! -e /home/kitetest ]"

echo
echo "storage tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
