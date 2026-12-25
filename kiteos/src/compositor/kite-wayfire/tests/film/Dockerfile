# What the films of kite-mobile-motion need: the image of the phone's screens
# (tests/mobile/Dockerfile: Debian 13's Wayfire, GTK, KiteOS's theme and fonts)
# with Wayfire's headers and a compiler.
FROM kite-mobile-ci
RUN apt-get update -q && apt-get install -y -q --no-install-recommends \
    wayfire-dev g++ meson ninja-build pkg-config nlohmann-json3-dev libgdk-pixbuf-2.0-dev wayland-protocols \
    libwayland-bin libinput-dev ccache gdb xwayland bubblewrap python3-cffi-backend python3-pywayland python3-numpy python3-pil fonts-dejavu-core shared-mime-info \
 && rm -rf /var/lib/apt/lists/*
