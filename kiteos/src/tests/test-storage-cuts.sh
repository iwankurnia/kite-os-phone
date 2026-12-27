#!/bin/bash
# kite-storage's folder moves: the power goes at every moment there is a name for, then a person does
# something with the link, the folder or the disk, then kite-storage puts it right (and may be cut off
# at that too). Whatever comes out, no file may be gone. In a throw-away folder, as root.
#   tests/test-storage-cuts.sh [PART PARTS]        (test-storage.sh runs its parts side by side)
set -uo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
KS=$REPO/packages/kite-storage/usr/sbin/kite-storage
part=${1:-0} parts=${2:-1}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
export KITE_STORAGE_CONF=$T/storage.conf KITE_STATE_DIR=$T/state KITE_EXT_MOUNT=$T/ext KITE_TEST_NO_MOUNTCHECK=1
export KITE_APPS_DB=$REPO/packages/kite-storage/usr/share/kite/storage/apps KITE_DESKTOP_OVERRIDES=$T/applications
printf 'EXT_UUID=test-uuid\nEXT_MOUNT=%s\n' "$T/ext" > "$KITE_STORAGE_CONF"
C="$T/opt/my \\films"; X=$T/ext/kite/system$C
FILES="one two three four five six"
OUT="out0 out1 out2 out3 out4 out-drop half-out out5"; BACK="back1 back2 back3 back4 back5 back-drop half-back back6"
MEDDLE="nothing link-gone link-new link-elsewhere disk-away other-disk second-disk disk-lost parent-link heal1 heal2 heal3 heal4 heal5"
bad=0 n=0 i=0

say() { echo "  FAIL cut at $at, then $what: $*"; bad=$((bad + 1)); }
there() {               # every file, wherever it is
    local f
    for f in $FILES; do grep -rqx "film $f" "$T" 2>/dev/null || { say "$f is gone after $1"; return 1; }; done
    [ ! -e "$T/made" ] || grep -rqx "made anew" "$T/opt" "$T/ext" 2>/dev/null || { say "what was made anew is gone after $1"; return 1; }
}
told() {                # each folder that was kept beside another has its note, and only one
    local d
    while read -r d; do
        [ "$(cat "$T/state/notes/"[0-9]* 2>/dev/null | cut -f3 | grep -cxF "$d")" = 1 ] || { say "nobody is told of $d after $1"; return 1; }
    done < <(find "$T/opt/" "$T/ext/" \( -name '*.kept-*' -o -name '*.new-*' -o -name '*.stale-*' \) -prune 2>/dev/null |
        sed 's,//,/,; s,/ext/second/,/ext/kite/,')          # (the disk with another name, below)
}
quiet() { ( "$@"; exit $? ) >> "$T/said" 2>&1; }          # (a shell of its own: "Killed" goes to the file too)

for at in $OUT $BACK; do for what in $MEDDLE; do
    i=$((i + 1)); [ $((i % parts)) = "$part" ] || continue
    n=$((n + 1))
    sed -i 's/=second/=test-uuid/' "$KITE_STORAGE_CONF"
    rm -rf "$T/opt" "$T/ext" "$T/state" "$T/away" "$T/other" "$T/said" "$T/made"
    mkdir -p "$C/sub" "$T/ext/kite" "$T/other"; echo machine=test > "$T/ext/kite/.kite-storage"
    for f in $FILES; do echo "film $f" > "$C/$f"; done; mv "$C/four" "$C/five" "$C/sub/"
    cut=$at
    case $at in half-out) cut=out-drop ;; half-back) cut=back-drop ;; esac
    case $at in
        out*|half-out) KITE_TEST_CUT=$cut quiet "$KS" move-dir "$C" ;;
        *) quiet "$KS" move-dir "$C"; KITE_TEST_CUT=$cut quiet "$KS" restore-dir "$C" ;;
    esac
    # the old copy was being deleted when it happened
    case $at in half-out) rm -f "$C".kite-moving/{one,two,sub/four} ;; half-back) rm -f "$X".kite-moving/{one,two,sub/four} ;; esac
    there "the cut" || continue
    kept=
    case $what in
        link-gone) [ ! -L "$C" ] || rm "$C" ;;
        link-new) [ ! -L "$C" ] || rm "$C"; if [ ! -e "$C" ]; then mkdir "$C"; echo "made anew" > "$C/one"; touch "$T/made"; fi ;;
        link-elsewhere) if [ -L "$C" ]; then rm "$C"; ln -s "$T/other" "$C"; fi ;;
        parent-link)            # the folder above is on the disk now, by hand: both names lead to one folder
            if [ -d "$X" ]; then rm -rf "$T/opt"; ln -s "$T/ext/kite/system$T/opt" "$T/opt"; fi ;;
        disk-away) mv "$T/ext/kite" "$T/away"; kept=yes ;;
        other-disk) mv "$T/ext/kite" "$T/away"; kept=yes; mkdir -p "$X"; echo machine=other > "$T/ext/kite/.kite-storage"; echo "made anew" > "$X/one"; touch "$T/made" ;;
        second-disk)            # a new one was set up in place of the first
            mv "$T/ext/kite" "$T/away"; kept=yes; mkdir -p "$T/ext/kite"; echo machine=other > "$T/ext/kite/.kite-storage"
            sed -i 's/=test-uuid/=second/' "$KITE_STORAGE_CONF" ;;
        disk-lost) if [ -d "$C" ] || [ -d "$C.kite-restored" ] || [ -d "$C.kite-restoring" ]; then
                       case $at in half-out|out-drop|out5) ;; *) [ -L "$C" ] && [ -d "$X" ] || rm -rf "$X" "$X".kite-moving; esac; fi
                   there "losing the disk's copy" >/dev/null || { bad=$((bad - 1)); continue; } ;;      # (then nobody can help)
        heal*) KITE_TEST_CUT=$what quiet "$KS" verify --repair ;;
    esac
    there "$what" || continue
    quiet "$KS" verify --repair; there "putting it right" && told "putting it right" || { tail -5 "$T/said"; continue; }
    quiet "$KS" restore-dir "$C"; there "bringing it back at once" || { tail -5 "$T/said"; continue; }
    if [ -n "$kept" ]; then
        if [ "$what" = other-disk ]; then mv "$T/ext/kite" "$T/ext/second"; fi
        if [ "$what" = second-disk ]; then
            quiet "$KS" move-dir "$C"; there "a move to the second disk" || { tail -5 "$T/said"; continue; }
            quiet "$KS" restore-dir "$C"; mv "$T/ext/kite" "$T/ext/second"; sed -i 's/=second/=test-uuid/' "$KITE_STORAGE_CONF"
        fi
        mv "$T/away" "$T/ext/kite"
        quiet "$KS" verify --repair; there "the disk is back" || { tail -5 "$T/said"; continue; }
    fi
    quiet "$KS" move-dir "$C"; there "the next move" || { tail -5 "$T/said"; continue; }
    quiet "$KS" restore-dir "$C"; there "the next way back" || { tail -5 "$T/said"; continue; }
    quiet "$KS" move-dir "$C"; quiet "$KS" restore-dir "$C"; there "one more of each" && told "it all" || { tail -5 "$T/said"; continue; }
    [ ! -e "$T/state/moving.tsv" ] || say "still in the list: $(cat "$T/state/moving.tsv")"
    case $what in nothing|disk-away|heal*)          # nobody touched it: as if nothing had been
        for f in one two three six sub/four sub/five; do grep -qx "film ${f##*/}" "$C/$f" 2>/dev/null || { say "$f is not in its place"; break; }; done
        [ ! -L "$C" ] || say "still a link"
        rest=$(find "$T/opt" "$T/ext" \( -name '*.kite-*' ! -name .kite-storage -o -name '*.kept-*' -o -name '*.new-*' \) | head -3)
        [ -z "$rest" ] || say "left behind: $rest" ;;
    esac
done; done
echo "$n cuts, $bad faults"
[ "$bad" = 0 ]
