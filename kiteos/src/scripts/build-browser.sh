#!/bin/bash
# Build the two compiled parts of kite-browser for this processor and put them
# into packages/kite-browser, for build-packages.sh to pack:
#   usr/lib/kite/browser/kite-browser-filters      ad-blocking lists -> WebKit's rules (Rust)
#   usr/lib/kite/browser/extension/kite-web.so     the part inside each tab (C)
#   scripts/build-browser.sh
# Needs gcc, pkg-config, libwebkit2gtk-4.1-dev and cargo (Rust 1.87 or later).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
SRC=$REPO/browser
TO=$REPO/packages/kite-browser/usr/lib/kite/browser
mkdir -p "$TO/extension"
# (word splitting is meant: pkg-config gives several words)
# shellcheck disable=SC2046
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -Wno-deprecated-declarations -shared -fPIC -fstack-protector-strong -D_FORTIFY_SOURCE=3 \
    $(pkg-config --cflags webkit2gtk-web-extension-4.1) "$SRC/extension/kite-web.c" -o "$TO/extension/kite-web.so" \
    -Wl,-z,relro,-z,now -Wl,--as-needed $(pkg-config --libs webkit2gtk-web-extension-4.1)
strip --strip-unneeded "$TO/extension/kite-web.so"
(cd "$SRC/filters" && cargo test --locked --release && cargo build --locked --release)
install -m 755 "$SRC/filters/target/release/kite-browser-filters" "$TO/kite-browser-filters"
arch=$(dpkg --print-architecture)
sed -i "s/^Architecture: .*/Architecture: $arch/" "$REPO/packages/kite-browser/DEBIAN/control"
ls -l "$TO/kite-browser-filters" "$TO/extension/kite-web.so"
