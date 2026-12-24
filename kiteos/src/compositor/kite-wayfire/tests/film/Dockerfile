# What the films of kite-mobile-motion need: Debian 13's Wayfire with its
# headers, a compiler, and a small Wayland client in Python.
FROM debian:trixie-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN printf 'path-exclude=/usr/share/doc/*\npath-exclude=/usr/share/man/*\npath-exclude=/usr/share/locale/*\n' > /etc/dpkg/dpkg.cfg.d/slim \
 && apt-get update -q && apt-get install -y -q --no-install-recommends \
    wayfire wayfire-dev g++ meson ninja-build pkg-config nlohmann-json3-dev libgdk-pixbuf-2.0-dev wayland-protocols \
    libwayland-bin libinput-dev libgl1-mesa-dri libegl1 libgles2 libgbm1 dbus procps ccache gdb librsvg2-common \
    python3 python3-cffi-backend python3-pywayland python3-numpy python3-pil fonts-inter fonts-dejavu-core shared-mime-info ca-certificates \
 && rm -rf /var/lib/apt/lists/*
