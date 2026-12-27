# Where kite-browser is built and tested: the image of the phone's screens
# (tests/mobile) with WebKitGTK, and Rust for the list converter. CI only.
FROM kite-mobile-ci
RUN printf 'deb http://deb.debian.org/debian-security trixie-security main\n' > /etc/apt/sources.list.d/security.list \
 && apt-get update -q && apt-get install -y -q --no-install-recommends \
    gir1.2-webkit2-4.1 gir1.2-soup-3.0 libwebkit2gtk-4.1-dev bubblewrap xdg-dbus-proxy gcc libc6-dev pkg-config openssl \
    glib-networking xdg-utils desktop-file-utils fonts-dejavu-core gstreamer1.0-plugins-good gstreamer1.0-libav gstreamer1.0-gl \
 && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL https://static.rust-lang.org/rustup/dist/$(uname -m)-unknown-linux-gnu/rustup-init -o /tmp/rustup-init \
 && chmod +x /tmp/rustup-init && CARGO_HOME=/opt/cargo RUSTUP_HOME=/opt/rustup /tmp/rustup-init -y -q --profile minimal \
      --default-toolchain stable && rm /tmp/rustup-init
ENV CARGO_HOME=/opt/cargo RUSTUP_HOME=/opt/rustup PATH=/opt/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
# saved passwords: the keyring their key lies in
RUN apt-get update -q && apt-get install -y -q --no-install-recommends gnome-keyring gir1.2-secret-1 python3-cryptography wl-clipboard polkitd && rm -rf /var/lib/apt/lists/*
# printing to a real CUPS with a printer that is a program (ippeveprinter), and a real sound server for the microphone
RUN apt-get update -q && apt-get install -y -q --no-install-recommends cups-daemon cups-client cups-filters cups-ipp-utils avahi-daemon poppler-utils \
    pipewire pipewire-pulse wireplumber pulseaudio-utils libasound2-plugins alsa-utils gstreamer1.0-pipewire strace && rm -rf /var/lib/apt/lists/*
RUN apt-get update -q && apt-get install -y -q --no-install-recommends libpulse-dev xdg-desktop-portal xdg-desktop-portal-gtk && rm -rf /var/lib/apt/lists/*
