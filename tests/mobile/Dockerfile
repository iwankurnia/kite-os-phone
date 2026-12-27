# What a KiteOS phone screen needs to be opened and photographed without a phone:
# Debian 13, Wayfire on a headless screen (llvmpipe), GTK 3 and KiteOS's theme and
# fonts. KiteOS itself is not in here: run.sh lays it over from the checkout, so
# the image changes only when this file does and is kept in the workflow's cache.
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN printf 'path-exclude=/usr/share/doc/*\npath-exclude=/usr/share/man/*\npath-exclude=/usr/share/locale/*\n' > /etc/dpkg/dpkg.cfg.d/slim \
 && apt-get update -q && apt-get install -y -q --no-install-recommends \
    wayfire dbus dbus-user-session wlr-randr grim libgl1-mesa-dri libegl1 libgles2 libgbm1 \
    libglib2.0-bin dconf-gsettings-backend dconf-cli gsettings-desktop-schemas \
    python3 python3-gi python3-gi-cairo python3-cairo python3-pil python3-pytest python3-pampy \
    gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0 gir1.2-gtklayershell-0.1 gir1.2-gtksessionlock-0.1 libgtk-session-lock0 \
    gir1.2-gtksource-4 gir1.2-vte-2.91 gir1.2-poppler-0.18 gir1.2-libxfce4windowing-0.0 gir1.2-dbusmenu-gtk3-0.4 \
    gir1.2-nm-1.0 gir1.2-upowerglib-1.0 gir1.2-accountsservice-1.0 gir1.2-polkit-1.0 gir1.2-gstreamer-1.0 \
    gir1.2-gst-plugins-base-1.0 gir1.2-appstream-1.0 gstreamer1.0-plugins-base gstreamer1.0-gtk3 python3-mutagen librsvg2-common \
    adwaita-icon-theme hicolor-icon-theme dmz-cursor-theme fonts-inter fonts-jetbrains-mono fonts-noto-color-emoji \
    gir1.2-gtk-4.0 python3-pyqt6 qt6-wayland xwayland \
    procps psmisc curl ca-certificates sassc gtk-update-icon-cache jq \
 && rm -rf /var/lib/apt/lists/*
# the media apps: the sink that draws under a window, the test camera, an H.264 encoder, archives, GtkSourceView's styles
RUN apt-get update -q && apt-get install -y -q --no-install-recommends gstreamer1.0-plugins-good gstreamer1.0-plugins-bad \
    gstreamer1.0-plugins-ugly gstreamer1.0-tools libarchive-tools shared-mime-info qpdf git python3-cryptography wf-recorder \
 && rm -rf /var/lib/apt/lists/*
COPY themes.hook /tmp/themes.hook
RUN sh /tmp/themes.hook && rm /tmp/themes.hook
RUN useradd -m -u 1001 kite
