#!/bin/bash
# Which lines of the source a crash of KiteOS's window manager went through.
#   scripts/explain-crash.sh wayfire-crash-1766312400.log SYMBOLS...
# The record is in ~/.local/state/kite and in what "Report a problem" makes (kiteos-logs/). SYMBOLS: the archives
# kite-wayfire-symbols_*.tar.xz and kite-wayfire-plugins-symbols_*.tar.xz of the same versions, from the release's
# files or the run of build-compositor.yml (or folders they are unpacked in). Needs addr2line and readelf (binutils).
set -euo pipefail
[ $# -ge 2 ] || { sed -n '2,8s/^# \{0,1\}//p' "$0" >&2; exit 2; }
record=$1; shift
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
dirs=()
for s in "$@"; do
    if [ -d "$s" ]; then dirs+=("$s"); else d=$work/${#dirs[@]}; mkdir "$d"; tar -C "$d" -xf "$s"; dirs+=("$d"); fi
done
other=""
while IFS= read -r line; do
    printf '%s\n' "$line"
    [[ $line =~ ^\#([0-9]+)\ (/[^ ]+)\ \+\ 0x([0-9a-f]+)\ ([0-9a-f]*) ]] || continue
    step=${BASH_REMATCH[1]} at=$((16#${BASH_REMATCH[3]})) id=${BASH_REMATCH[4]}
    # /lib is /usr/lib; a step is where the call comes back to, the line before it is meant (not for where it happened)
    file=${BASH_REMATCH[2]}; [[ $file == /lib* ]] && file=/usr$file
    [ "$step" = 0 ] || at=$((at - 1))
    for d in "${dirs[@]}"; do
        sym=$d$file.debug
        [ -f "$sym" ] || continue
        [ "$(readelf -n "$sym" 2>/dev/null | sed -n 's/^ *Build ID: //p' | head -n 1)" = "$id" ] || other=1
        addr2line -Cfipe "$sym" "$(printf '0x%x' "$at")" | sed 's/^/        /'
        break
    done
done <"$record"
[ -z "$other" ] || printf '\n(Some symbols are of another build than the one that crashed: right only when the source was the same.)\n'
