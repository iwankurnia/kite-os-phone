#!/bin/bash
# The debug symbols of the programs and libraries under ROOT, as ROOT's own paths with ".debug" behind, in one
# archive. For scripts/explain-crash.sh.
#   scripts/keep-symbols.sh ROOT DEBUG OUT.tar.xz
# DEBUG: a folder with .build-id/xx/yyyy.debug (a Debian -dbgsym package's usr/lib/debug); "": they are still in the
# programs themselves.
set -euo pipefail
root=$(cd "$1" && pwd); debug=$2; out=$3
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
while IFS= read -r -d '' file; do
    id=$(readelf -n "$file" 2>/dev/null | sed -n 's/^ *Build ID: //p' | head -n 1)
    [ -n "$id" ] || continue
    to=$work/${file#"$root"/}.debug
    mkdir -p "$(dirname "$to")"
    if [ -z "$debug" ]; then
        objcopy --only-keep-debug --compress-debug-sections "$file" "$to"
    elif [ -f "$debug/.build-id/${id:0:2}/${id:2}.debug" ]; then
        cp "$debug/.build-id/${id:0:2}/${id:2}.debug" "$to"
    fi
done < <(find "$root" -type f \( -name '*.so*' -o -perm -u+x \) -print0)
[ -n "$(find "$work" -name '*.debug' -print -quit)" ] || { echo "keep-symbols: no symbols for $root" >&2; exit 1; }
chmod -R u+w,go+rX "$work"
tar -C "$work" --owner=0 --group=0 --sort=name -cJf "$out" .
echo "symbols: $out"
