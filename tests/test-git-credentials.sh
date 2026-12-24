#!/bin/bash
# shellcheck disable=SC2016  # snippets for other shells are passed as literal text
# Tests for kite-git-credentials: its fetch script with a made-up release, its
# line in /etc/gitconfig, and git really asking the helper. Offline, and safe on
# any computer: HOME and git's system and global files are in a scratch folder.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
PKG=$REPO/packages/kite-git-credentials
FETCH=$REPO/scripts/fetch-git-credential-manager.sh
SETTINGS=/usr/share/kite/git-credentials/gitconfig
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

for v in $(env | sed -n 's/^\(GIT_[A-Z_]*\|GCM_[A-Z_]*\)=.*/\1/p'); do unset "$v"; done
export HOME=$W/home XDG_CONFIG_HOME=$W/home/.config LC_ALL=C.UTF-8
export GIT_CONFIG_SYSTEM=$W/gitconfig GIT_CONFIG_GLOBAL=$W/home/.gitconfig GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=
mkdir -p "$HOME"
cd "$W"

echo "== fetching the pinned release"
mkdir -p rel
for f in git-credential-manager libSkiaSharp.so libHarfBuzzSharp.so libmsalruntime.so NOTICE; do echo "$f" > "rel/$f"; done
tar -czf good.tar.gz -C rel .
rm rel/libSkiaSharp.so; tar -czf short.tar.gz -C rel .
conf() { printf 'GCM_VERSION=1\nGCM_ASSET=%s\nGCM_SHA256=%s\n' "$1" "$2" > conf; }
fetch() { GCM_CONF=$W/conf GCM_URL=file://$W/$1 KITE_GCM_CACHE=$W/cache "$FETCH" "$W/dest" > fetch.log 2>&1; }
sum() { sha256sum "$1" | cut -d' ' -f1; }
# Downloading needs curl, which the CI's test container may lack: the cache is
# filled by hand then, and only the wrong-checksum download is left out.
mkdir -p cache
conf good.tar.gz "$(sum good.tar.gz)"
command -v curl >/dev/null || cp good.tar.gz cache/
check "a release with the right checksum goes into the tree" fetch good.tar.gz
check "with the program, its two drawing libraries and NOTICE, and without the Intune broker" \
    [ "$(cd dest && echo *)" = "NOTICE git-credential-manager libHarfBuzzSharp.so libSkiaSharp.so" ]
check "the program can run" [ -x dest/git-credential-manager ]
if command -v curl >/dev/null; then
    conf bad.tar.gz "$(printf '0%.0s' {1..64})"; cp good.tar.gz bad.tar.gz
    check "a wrong checksum is refused" bash -c '! "$@"' _ env GCM_CONF="$W/conf" GCM_URL="file://$W/bad.tar.gz" \
        KITE_GCM_CACHE="$W/cache" "$FETCH" "$W/dest"
    check "and leaves the tree and the cache as they were" [ -x dest/git-credential-manager -a ! -e cache/bad.tar.gz ]
fi
conf short.tar.gz "$(sum short.tar.gz)"; cp short.tar.gz cache/
if fetch short.tar.gz; then bad "a release without one of the files is refused"; else ok "a release without one of the files is refused"; fi

echo "== /etc/gitconfig"
includes() { git config --system --get-all include.path 2>/dev/null | grep -cxF "$SETTINGS" || true; }
sh "$PKG/DEBIAN/postinst" configure ""
sh "$PKG/DEBIAN/postinst" configure 0.9
check "installed and updated: the settings are included once" [ "$(includes)" = 1 ]
sh "$PKG/DEBIAN/prerm" upgrade 1.1
check "an upgrade keeps the line" [ "$(includes)" = 1 ]
sh "$PKG/DEBIAN/prerm" remove
check "removed: a file with nothing else in it goes" [ ! -e "$GIT_CONFIG_SYSTEM" ]
sh "$PKG/DEBIAN/prerm" remove
ok "removing twice does no harm"
git config --system core.editor nano; git config --system include.path /etc/mine
sh "$PKG/DEBIAN/postinst" configure ""
sh "$PKG/DEBIAN/prerm" remove
check "somebody's own system settings and includes stay" \
    [ "$(git config --system core.editor) $(git config --system --get-all include.path)" = "nano /etc/mine" ]

echo "== git asks the helper"
# The real settings file, with a stand-in for the program that writes down what
# it is asked.
cat > helper <<EOF
#!/bin/sh
{ echo "\$1"; cat; } >> "$W/asked"
[ "\$1" = get ] && printf 'username=sam\npassword=token\n'
exit 0
EOF
chmod 755 helper
sed "s#/usr/bin/git-credential-manager#$W/helper#" "$PKG$SETTINGS" > settings
git config --system include.path "$W/settings"
fill() { : > asked; printf 'url=%s\n\n' "$1" | git credential fill 2>&1; }
check "a sign-in for GitHub comes from the helper" grep -qx password=token <(fill https://github.com/a/b)
check "GitHub is one sign-in for every repository (no path)" bash -c '! grep -q ^path= asked'
fill https://dev.azure.com/org/project/_git/repo >/dev/null
check "Azure Repos is told the organisation (path)" grep -q '^path=org/' asked
check "sign-ins go to the keyring, without the Intune broker" \
    [ "$(git config credential.credentialStore) $(git config credential.msauthUseBroker)" = "secretservice false" ]
git config --global credential.credentialStore cache
check "a person's own ~/.gitconfig wins" [ "$(git config credential.credentialStore)" = cache ]
printf '[credential "https://github.com"]\n\thelper =\n\thelper = "!f() { echo username=gh; echo password=gh; }; f"\n' >> "$GIT_CONFIG_GLOBAL"
check "GitHub's own tool, once set up (gh auth setup-git), is asked instead" bash -c '
    printf "url=https://github.com/a/b\n\n" | git credential fill | grep -qx password=gh'
check "and the helper was not asked for it" bash -c '! grep -q "host=github.com" asked'

echo "== the package"
check "its scripts parse" sh -n "$PKG/DEBIAN/postinst" "$PKG/DEBIAN/prerm" "$PKG/usr/bin/git-credential-manager"
check "the command starts the program in the package" \
    grep -q '^exec /usr/lib/kite/git-credential-manager/git-credential-manager "\$@"$' "$PKG/usr/bin/git-credential-manager"
check "the libraries it opens by itself are in Depends (ICU: it does not start without)" bash -c '
    for d in libicu76 libssl3t64 libsecret-1-0 libx11-6 libice6 libsm6 libfontconfig1 xwayland gnome-keyring; do
        grep -q "[ ,]$d\(,\|$\)" "$0" || { echo "missing $d"; exit 1; }
    done' "$PKG/DEBIAN/control"
check "a KiteOS extra: App Centre, first start and kite-update know it, the ISO leaves it out" bash -c '
    cd "$0" && for f in packages/kite-storage/usr/bin/kite-app-centre packages/kite-system/usr/bin/kite-update \
        packages/kite-shell/usr/lib/kite/setup/kite-setup-apply packages/kite-shell/usr/lib/kite/setup/kitesetup/pages.py; do
        grep -q "\"kite-git-credentials\"" "$f" || { echo "not in $f"; exit 1; }
    done; grep -q "^rm -f live/config/packages.chroot/kite-git-credentials_" build.sh' "$REPO"

echo "git credentials: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
