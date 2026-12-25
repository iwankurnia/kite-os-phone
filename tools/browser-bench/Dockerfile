# The machine the browsers are measured in: Debian 13 as on the phone, a
# compositor without a screen, and the three engines. Built in CI only.
FROM debian:trixie
RUN printf 'deb http://deb.debian.org/debian-security trixie-security main\n' > /etc/apt/sources.list.d/security.list \
 && apt-get update -q \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends \
    ca-certificates curl python3 python3-gi python3-pil gir1.2-gtk-3.0 gir1.2-webkit2-4.1 \
    chromium chromium-sandbox sway grim dbus dbus-x11 ffmpeg bubblewrap xdg-dbus-proxy fonts-inter fonts-dejavu-core \
    gstreamer1.0-plugins-good gstreamer1.0-plugins-base gstreamer1.0-libav gstreamer1.0-gl libgl1-mesa-dri libegl1 \
    adwaita-icon-theme procps libjs-leaflet libjs-jquery node-react node-react-dom libjs-lodash python3-websockets gcc libc6-dev
RUN curl -fsSLo /usr/share/keyrings/brave.gpg https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg \
 && echo 'deb [signed-by=/usr/share/keyrings/brave.gpg] https://brave-browser-apt-release.s3.brave.com/ stable main' > /etc/apt/sources.list.d/brave.list \
 && apt-get update -q && apt-get install -y -q --no-install-recommends brave-browser
RUN useradd -m bench
COPY . /bench
RUN gcc -O2 -shared -fPIC /bench/ram.c -o /usr/lib/libram.so -ldl
