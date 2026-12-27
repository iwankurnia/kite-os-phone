FROM debian:trixie
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    network-manager dbus dnsmasq-base iproute2 iputils-ping python3 python3-gi gir1.2-nm-1.0 gir1.2-gtk-3.0 procps polkitd && \
    rm -rf /var/lib/apt/lists/*
