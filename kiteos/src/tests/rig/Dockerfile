# The KiteOS desktop test rig: Debian 13 with a headless Wayland compositor,
# shown in a browser through wayvnc + noVNC. Software OpenGL (llvmpipe), so it
# proves behaviour and looks, never speed or battery use.
#
#   tests/rig/rig.sh build       # this image (about 2.1 GB unpacked)
#   tests/rig/rig.sh up [name] [port]
#
# Nothing here is installed on the host; the image and its containers are
# removed with `tests/rig/rig.sh down` and `docker rmi kite2-rig`.
FROM debian:trixie

ENV DEBIAN_FRONTEND=noninteractive
RUN printf 'path-exclude=/usr/share/doc/*\npath-exclude=/usr/share/man/*\n' \
        > /etc/dpkg/dpkg.cfg.d/kite-slim \
 && apt-get update \
 && apt-get install -y --no-install-recommends \
    # compositors under trial, and what shows them in a browser
    wayfire labwc xwayland wayvnc novnc websockify \
    # the session's plumbing
    dbus dbus-user-session dbus-x11 greetd cage swayidle swaybg wlr-randr brightnessctl \
    libglib2.0-bin dconf-gsettings-backend dconf-cli gsettings-desktop-schemas slurp \
    # what the KiteOS apps are written with (terminal, text editor, archives, icons)
    gir1.2-vte-2.91 gir1.2-gtksource-4 libarchive-tools gvfs udisks2 librsvg2-bin python3-pil \
    libgl1-mesa-dri libegl1 libgles2 libgbm1 mesa-utils \
    # what the KiteOS shell is written with
    python3 python3-gi python3-gi-cairo python3-cairo python3-pam python3-pampy python3-dbus python3-dbusmock \
    libgtk-session-lock0 \
    gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0 gir1.2-gtklayershell-0.1 gir1.2-gtksessionlock-0.1 \
    gir1.2-libxfce4windowing-0.0 gir1.2-nm-1.0 gir1.2-upowerglib-1.0 \
    gir1.2-dbusmenu-gtk3-0.4 gir1.2-accountsservice-1.0 gir1.2-pango-1.0 gir1.2-rsvg-2.0 \
    gir1.2-notify-0.7 librsvg2-common \
    # looks
    adwaita-icon-theme dmz-cursor-theme fonts-inter fonts-jetbrains-mono fonts-noto-color-emoji \
    # windows to manage come from KiteOS's own apps (Files, Terminal, Text
    # Editor): no XFCE apps or foot here, so the rig shows what the ISO ships
    pavucontrol network-manager-applet \
    # services the Settings pages talk to (mocked or real, never started by default)
    network-manager upower accountsservice bluez bluez-obexd pipewire pipewire-pulse wireplumber pulseaudio-utils \
    network-manager-openvpn network-manager-openvpn-gnome \
    # polkit, and the typelibs the shell's own polkit agent needs (rig-logind
    # stands in for logind so polkitd sees an active session)
    libnotify-bin polkitd pkexec gir1.2-polkit-1.0 \
    # driving and checking
    grim wtype wlrctl wl-clipboard imagemagick procps psmisc curl ca-certificates git sudo \
    shellcheck libxml2-utils python3-yaml python3-pytest xz-utils jq less file \
    # building rig-keys (real key codes for the compositor's bindings)
    gcc libc6-dev libwayland-dev libwayland-bin libxkbcommon-dev pkg-config \
 && rm -rf /var/lib/apt/lists/*

# The Fluent theme and the white pointer, exactly as the ISO hooks set them.
COPY 0600-kite-layout-themes.hook.chroot /tmp/themes.hook
COPY 0610-kite-cursor.hook.chroot /tmp/cursor.hook
RUN sh /tmp/themes.hook && sh /tmp/cursor.hook && rm /tmp/themes.hook /tmp/cursor.hook \
 && for t in /usr/share/icons/*/; do \
        [ -f "$t/index.theme" ] && gtk-update-icon-cache -q -f "$t" || true; done

RUN useradd -m -u 1000 -s /bin/bash -G video,audio,sudo kite \
 && echo 'kite:kite' | chpasswd \
 && echo 'kite ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/kite \
 && mkdir -p /run/user/1000 && chown kite:kite /run/user/1000 && chmod 700 /run/user/1000

COPY in/ /rig/
RUN chmod +x /rig/* && /rig/rig-keys --build && /rig/rig-drag --build
ENV PATH=/rig:$PATH
EXPOSE 6080
CMD ["/rig/entry"]
