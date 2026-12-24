# kite-vmtest-builder: debian:trixie with the tools build.sh and its scripts
# install, so a vmtest build does not download and set them up every time.
# Built by tests/vmware/kitevmw.ps1 build (from the local debian:trixie image;
# nothing is pulled when it is there). The scripts still run their own
# "apt-get install", which then finds everything in place: a list that has
# grown is simply topped up. Test bed only; release and CI builds never use it.
ARG BASE=debian:trixie
FROM ${BASE}
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y -q --no-install-recommends \
    live-build debootstrap xorriso squashfs-tools dosfstools mtools grub-efi-amd64-bin grub-common \
    dpkg-dev gnupg curl ca-certificates file mount \
    wayfire-dev g++ meson ninja-build pkg-config nlohmann-json3-dev libgdk-pixbuf-2.0-dev \
    build-essential cmake python3 python3-dev python3-setuptools python3-numpy libpng-dev libjpeg-dev \
    zlib1g-dev libinireader0 libevdev2 libpam0g binutils bzip2 debian-archive-keyring \
 && rm -rf /var/lib/apt/lists/*
