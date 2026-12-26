# An installed KiteOS as far as the desk (tests/desk/desk) needs one: Debian 13, what KiteOS's
# packages depend on, and the packages of the last release themselves (debs/, put there by
# run.sh): the patched Wayfire, the plug-ins, icons, fonts, the look for Qt. The checkout lies
# over it when the desk runs, so this changes only with a release and is kept in GitHub's cache.
FROM debian:trixie
ENV DEBIAN_FRONTEND=noninteractive
RUN printf 'path-exclude=/usr/share/doc/*\npath-exclude=/usr/share/man/*\npath-exclude=/usr/share/locale/*\npath-include=/usr/share/locale/en_GB/*\n' > /etc/dpkg/dpkg.cfg.d/slim
COPY debs /debs
# What they depend on, by their own lists. Not kite-system's (printer drivers, the start-up image) and
# not the engines of kite-machines: no window needs those here, and they are half a gigabyte.
RUN set -eu; apt-get update -q; \
    wants=$(for d in /debs/kite-shell_* /debs/kite-storage_* /debs/kite-firewall_* /debs/kite-notes_* /debs/kite-phone_* /debs/kite-wayfire_* /debs/kite-wayfire-plugins_*; do \
        dpkg-deb -f "$d" Depends; echo ,; done | tr -d '\n' | tr ',' '\n' | sed 's/^ *//' | \
        grep -Ev '^(kite-|wayfire|cage|$)' | sort -u | paste -sd,); \
    apt-get satisfy -y -q --no-install-recommends "$wants"; \
    apt-get install -y -q --no-install-recommends bubblewrap python3-dbusmock python3-pil curl ca-certificates locales \
        pipewire pipewire-pulse wireplumber upower network-manager bluez psmisc libgl1-mesa-dri libegl1 libgles2 fonts-wqy-microhei \
        python3-libvirt gir1.2-libvirt-glib-1.0 gir1.2-spiceclientgtk-3.0 gir1.2-libosinfo-1.0 xdg-user-dirs at-spi2-core \
        systemd-sysv udev polkitd wpasupplicant iproute2 iputils-ping nftables kmod; \
    sed -i 's/^# *\(en_GB.UTF-8\)/\1/' /etc/locale.gen; locale-gen >/dev/null; \
    rm -rf /var/lib/apt/lists/*
# KiteOS as the packages bring it, unpacked: their scripts set up a real computer (greeter, udev, start-up image).
RUN set -eu; for d in /debs/*.deb; do dpkg-deb --fsys-tarfile "$d" | tar -x -C / --keep-directory-symlink --no-overwrite-dir; done; \
    glib-compile-schemas /usr/share/glib-2.0/schemas; \
    for t in /usr/share/icons/*/; do [ ! -f "$t/index.theme" ] || gtk-update-icon-cache -q -f "$t"; done; \
    rm -rf /debs
COPY themes.hook /tmp/themes.hook
RUN sh /tmp/themes.hook && rm /tmp/themes.hook
RUN useradd -m -u 1001 -c 'Alex Morgan' kite
