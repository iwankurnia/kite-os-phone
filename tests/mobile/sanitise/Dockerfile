# The image of the phone's screens with what it takes to build its compositor whole: libwayland, wlroots, wf-config
# and Wayfire from Debian's sources (their versions are Debian 13's), and our plug-ins. See build.sh.
FROM kite-mobile-ci
RUN sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/debian.sources \
 && apt-get update -q && apt-get install -y -q --no-install-recommends dpkg-dev build-essential ccache gdb valgrind \
    meson ninja-build pkg-config nlohmann-json3-dev libgdk-pixbuf-2.0-dev wayland-protocols libwayland-bin libinput-dev wayfire-dev \
 && apt-get build-dep -y -q --no-install-recommends --only-source wayland wlroots wf-config wayfire=0.9.0-5 \
 && mkdir -p /usr/src/compositor && cd /usr/src/compositor && chown _apt . \
 && apt-get source -q --only-source wayland wlroots wf-config wayfire=0.9.0-5 && rm -f ./*.tar.* ./*.dsc && ls \
 && rm -rf /var/lib/apt/lists/*
RUN apt-get update -q && apt-get install -y -q --no-install-recommends patchelf && rm -rf /var/lib/apt/lists/*
