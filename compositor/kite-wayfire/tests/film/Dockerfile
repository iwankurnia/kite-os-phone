# What the films of KiteOS's plug-ins need: Debian 13's Wayfire and wlroots with
# their headers and a compiler, Xwayland, a Wayland client in Python, and
# bubblewrap, which makes a sandbox as Flatpak does.
FROM debian:trixie
RUN apt-get update -q && apt-get install -y -q --no-install-recommends \
    wayfire wayfire-dev g++ meson ninja-build pkg-config nlohmann-json3-dev libgdk-pixbuf-2.0-dev wayland-protocols libwayland-bin \
    libinput-dev ccache gdb procps xwayland bubblewrap python3-gi python3-pywayland python3-cffi-backend python3-xlib python3-numpy python3-pil \
    fonts-dejavu-core shared-mime-info adwaita-icon-theme \
 && rm -rf /var/lib/apt/lists/*
