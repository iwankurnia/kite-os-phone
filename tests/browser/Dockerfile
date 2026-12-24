# Where kite-browser is built and tested: Debian 13 with Wayfire on a screen
# that is not there, WebKitGTK, GTK 3, and Rust for the list converter. CI only.
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN printf 'deb http://deb.debian.org/debian-security trixie-security main\n' > /etc/apt/sources.list.d/security.list \
 && apt-get update -q && apt-get install -y -q --no-install-recommends \
    wayfire dbus dbus-user-session grim libgl1-mesa-dri libegl1 libgles2 libgbm1 python3 python3-gi python3-gi-cairo python3-cairo python3-pil \
    gir1.2-gtk-3.0 gir1.2-webkit2-4.1 gir1.2-soup-3.0 gir1.2-gdkpixbuf-2.0 gir1.2-gtklayershell-0.1 libwebkit2gtk-4.1-dev bubblewrap xdg-dbus-proxy \
    gcc libc6-dev pkg-config curl ca-certificates openssl procps psmisc glib-networking gsettings-desktop-schemas dconf-gsettings-backend dconf-cli \
    adwaita-icon-theme hicolor-icon-theme fonts-inter fonts-dejavu-core fonts-noto-color-emoji librsvg2-common xdg-utils desktop-file-utils \
    gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-libav gstreamer1.0-gl sassc gtk-update-icon-cache \
 && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL https://static.rust-lang.org/rustup/dist/aarch64-unknown-linux-gnu/rustup-init -o /tmp/rustup \
 && chmod +x /tmp/rustup && CARGO_HOME=/opt/cargo RUSTUP_HOME=/opt/rustup /tmp/rustup -y -q --profile minimal --component clippy \
      --default-toolchain stable && rm /tmp/rustup
ENV CARGO_HOME=/opt/cargo RUSTUP_HOME=/opt/rustup PATH=/opt/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
RUN useradd -m -u 1001 kite
