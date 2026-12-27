#!/bin/bash
# Build the three compiled parts of kite-browser for this processor and put them
# into packages/kite-browser, for build-packages.sh to pack:
#   usr/lib/kite/browser/kite-browser-filters      ad-blocking lists -> WebKit's rules (Rust)
#   usr/lib/kite/browser/kite-browser-sound        between pages and the sound server (Rust, nothing but its own code)
#   usr/lib/kite/browser/extension/kite-web.so     the part inside each tab (C)
#   scripts/build-browser.sh
# Needs gcc, pkg-config, libwebkit2gtk-4.1-dev and a newer Rust than Debian 13
# has; as root it installs what is missing, Rust from its makers (checked by the
# checksum below, and by theirs for the rest) into a folder that is thrown away.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
SRC=$REPO/browser
TO=$REPO/packages/kite-browser/usr/lib/kite/browser
RUSTUP=1.29.4
RUST=1.101.0
case $(uname -m) in
    aarch64) RUSTUP_SHA256=62688ed6e38d7331725d3d7d6029811188350be85d74f07f6edf22929a8a9125 ;;
    *) RUSTUP_SHA256= ;;
esac
mkdir -p "$TO/extension"
if ! command -v gcc >/dev/null || ! command -v curl >/dev/null || ! pkg-config --exists webkit2gtk-web-extension-4.1 2>/dev/null; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -q
    apt-get install -y -q --no-install-recommends gcc libc6-dev pkg-config libwebkit2gtk-4.1-dev ca-certificates curl
fi
if ! command -v cargo >/dev/null; then
    [ -n "$RUSTUP_SHA256" ] || { echo "build-browser: install cargo first (no checksum for $(uname -m) here)" >&2; exit 1; }
    RUST_HOME=$(mktemp -d)
    trap 'rm -rf "$RUST_HOME"' EXIT
    export CARGO_HOME=$RUST_HOME/cargo RUSTUP_HOME=$RUST_HOME/rustup
    curl -fsS --proto '=https' --retry 3 -o "$RUST_HOME/rustup-init" \
        "https://static.rust-lang.org/rustup/archive/$RUSTUP/$(uname -m)-unknown-linux-gnu/rustup-init"
    echo "$RUSTUP_SHA256  $RUST_HOME/rustup-init" | sha256sum -c -
    chmod +x "$RUST_HOME/rustup-init"
    "$RUST_HOME/rustup-init" -y -q --no-modify-path --profile minimal --default-toolchain "$RUST"
    PATH=$CARGO_HOME/bin:$PATH
fi
# (word splitting is meant: pkg-config gives several words)
# shellcheck disable=SC2046
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -Wno-deprecated-declarations -shared -fPIC -fstack-protector-strong -D_FORTIFY_SOURCE=3 \
    $(pkg-config --cflags webkit2gtk-web-extension-4.1) "$SRC/extension/kite-web.c" -o "$TO/extension/kite-web.so" \
    -Wl,-z,relro,-z,now -Wl,--as-needed $(pkg-config --libs webkit2gtk-web-extension-4.1)
strip --strip-unneeded "$TO/extension/kite-web.so"
(cd "$SRC/filters" && cargo test --locked --release && cargo build --locked --release)
install -m 755 "$SRC/filters/target/release/kite-browser-filters" "$TO/kite-browser-filters"
export CARGO_TARGET_DIR=$SRC/filters/target
(cd "$SRC/sound" && cargo test --locked --release && cargo build --locked --release)
install -m 755 "$CARGO_TARGET_DIR/release/kite-browser-sound" "$TO/kite-browser-sound"
arch=$(dpkg --print-architecture)
sed -i "s/^Architecture: .*/Architecture: $arch/" "$REPO/packages/kite-browser/DEBIAN/control"
ls -l "$TO/kite-browser-filters" "$TO/kite-browser-sound" "$TO/extension/kite-web.so"
