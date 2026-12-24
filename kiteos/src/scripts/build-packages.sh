#!/bin/bash
# Build the KiteOS .deb packages from packages/<name>/ into OUT_DIR.
#   scripts/build-packages.sh [OUT_DIR]
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$REPO/out/debs}
mkdir -p "$OUT"
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

# kite-phone carries scrcpy and adb (scripts/phone-tools.conf), and
# kite-git-credentials Git Credential Manager (scripts/git-credential-manager.conf):
# fetched and checked before the packages are built. KITE_NO_DOWNLOADS=1 (or its
# older name, KITE_NO_PHONE_TOOLS=1) skips both (no network); the two packages
# are then built without them and are not for release.
if [ -z "${KITE_NO_DOWNLOADS:-${KITE_NO_PHONE_TOOLS:-}}" ]; then
    if [ -d "$REPO/packages/kite-phone" ]; then "$REPO/scripts/fetch-phone-tools.sh"; fi
    if [ -d "$REPO/packages/kite-git-credentials" ]; then "$REPO/scripts/fetch-git-credential-manager.sh"; fi
fi

for src in "$REPO"/packages/*/; do
    name=$(basename "$src")
    root=$WORK/$name
    cp -a "$src" "$root"
    find "$root" -name '__pycache__' -prune -exec rm -rf {} +
    # A Windows checkout may carry CRLF line endings (a "\r" in the control
    # file even ends up in the package's version) and makes every file
    # executable: text files lose the "\r", and only scripts (#!) and
    # programs (ELF) keep the executable bit.
    { grep -rIl $'\r' "$root" 2>/dev/null || true; } | while IFS= read -r f; do sed -i 's/\r$//' "$f"; done
    find "$root" -type f -perm -u+x ! -path "$root/DEBIAN/*" | while IFS= read -r f; do
        case $(head -c 4 "$f" | od -An -c | tr -d ' ') in
            '#!'*|'177ELF') ;;
            *) chmod a-x "$f" ;;
        esac
    done

    # The icon theme is kept with its aliases as copies (a Windows checkout has
    # no symlinks); in the package they are links to the one picture.
    if [ -f "$root/usr/share/icons/KiteOS/index.theme" ]; then
        python3 "$REPO/artwork/icons/kite-icons.py" "$root/usr/share/icons/KiteOS" >/dev/null
    fi

    # Every file under /etc is a conffile (user edits survive upgrades).
    if [ -d "$root/etc" ]; then
        (cd "$root" && find etc -type f | sort | sed 's#^#/#') > "$root/DEBIAN/conffiles"
    fi
    # Normalise permissions.
    find "$root" -type d -exec chmod 755 {} +
    find "$root" -type f ! -perm -u+x -exec chmod 644 {} +
    find "$root" -type f -perm -u+x -exec chmod 755 {} +
    for f in postinst postrm prerm preinst config; do
        [ -f "$root/DEBIAN/$f" ] && chmod 755 "$root/DEBIAN/$f"
    done
    [ -f "$root/DEBIAN/conffiles" ] && chmod 644 "$root/DEBIAN/conffiles"
    [ -f "$root/DEBIAN/triggers" ] && chmod 644 "$root/DEBIAN/triggers"

    size=$(du -sk --exclude=DEBIAN "$root" | cut -f1)
    sed -i "/^Installed-Size:/d" "$root/DEBIAN/control"
    sed -i "s/^Architecture:/Installed-Size: $size\nArchitecture:/" "$root/DEBIAN/control"

    version=$(sed -n 's/^Version: //p' "$root/DEBIAN/control")
    arch=$(sed -n 's/^Architecture: //p' "$root/DEBIAN/control")
    dpkg-deb --root-owner-group -Zxz --build "$root" "$OUT/${name}_${version}_${arch}.deb" >/dev/null
    echo "built $OUT/${name}_${version}_${arch}.deb"
done
