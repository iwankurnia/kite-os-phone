#!/bin/bash
# Face sign-in for the ISO: Howdy (github.com/boltgolt/howdy), which Debian
# does not package, made into the KiteOS package kite-howdy so that a computer
# with an infrared camera has it straight from the stick: no download, no
# compiler and no building on that computer. (Howdy's own package builds the
# dlib library on the user's computer and so depends on cmake and
# build-essential: 1,042 MB and five minutes on a bare Debian 13.)
#
# What this does, as root on Debian 13 (build.sh runs it in its container):
#   1. downloads Howdy's own package, the one kite-face names: its version,
#      address and checksum are read from packages/kite-shell/usr/lib/kite/
#      kite-face, the one place they are written down;
#   2. builds dlib, in the version Howdy's own installer asks for, once, for
#      Debian 13's Python, and tries it on a picture (scripts/kite-howdy/
#      selftest.py) before going on;
#   3. downloads the three recognition models (public domain, see
#      scripts/kite-howdy/copyright.head) at a fixed revision;
#   4. packs it all as kite-howdy_<Howdy's version>+kite<N>_amd64.deb, which
#      Provides, Conflicts with and Replaces "howdy", depends only on what is
#      needed to run, and whose sign-in profile says "Default: no": Howdy is
#      in no password prompt until the owner ticks a place in Settings
#      (kite-signin).
#   scripts/build-howdy.sh [OUT_DIR]
#   scripts/build-howdy.sh --source    only say what it would build from (four
#                                      words: the package's version, Howdy's
#                                      version, address and checksum); needs
#                                      python3 and nothing else
# Every download is checked against a checksum fixed here or in kite-face.
# A new Howdy release means: read its changes, change the three lines in
# kite-face, and run this; when it asks for another dlib, the build stops
# until that version's checksum is added below.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
KF=$REPO/packages/kite-shell/usr/lib/kite/kite-face
PARTS=$REPO/scripts/kite-howdy

# KiteOS revision of the package: raise it when the package changes while
# Howdy's version stays (kite-update offers only a higher version).
REV=1

howdy_source() {    # Howdy's version, address and checksum, as kite-face has them
    python3 -I - "$KF" <<'PY'
import importlib.machinery, importlib.util, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("kite_face", sys.argv[1])
spec = importlib.util.spec_from_loader("kite_face", loader)
kf = importlib.util.module_from_spec(spec)
loader.exec_module(kf)
print(kf.VERSION, kf.URL, kf.SHA256)
PY
}
if [ "${1:-}" = --source ]; then
    read -r version url sum < <(howdy_source) || true
    echo "$version+kite$REV $version $url $sum"
    exit 0
fi

OUT=${1:-$REPO/out/debs}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
# dlib's source, by version: sha256 of github.com/davisking/dlib/archive/v<version>.tar.gz
DLIB_SUMS=(
"19.24.9|65ff8debc3ffea84430bdd4992982082caf505404e16d986b7493c00f96f44e9"
)
# The models: github.com/davisking/dlib-models at this revision (2025-05-28),
# file | sha256 of the .bz2 there
MODELS_REV=fd81b6308a6a73d4ce08859eb2f4b628a21e27a2
MODELS=(
"dlib_face_recognition_resnet_model_v1.dat|abb1f61041e434465855ce81c2bd546e830d28bcbed8d27ffbe5bb408b11553a"
"mmod_human_face_detector.dat|db9e9e40f092c118d5eb3e643935b216838170793559515541c56a2b50d9fc84"
"shape_predictor_5_face_landmarks.dat|6e787bbebf5c9efdb793f6cd1f023230c4413306605f24f299f12869f95aa472"
)
MODELS_LICENSE_SUM=6a1ee543e5282cd9061881edf462e6fdab181f328da71fc2c9a6950a80e94d01
# OpenCV: Debian 13's own source package, the version its python3-opencv is
# built from, fetched with apt (checked against the signed Sources index)
CV_VERSION=4.10.0+dfsg-5
CV_MIRROR="http://deb.debian.org/debian trixie main"

started=$(date +%s)
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
# libpng-dev and libjpeg-dev: so dlib uses Debian's libraries whatever else is
# in the container, instead of compiling its own old copies in. libinireader0,
# libevdev2 and libpam0g: what Howdy's sign-in module is linked to, for
# dpkg-shlibdeps. python3-numpy: OpenCV's Python module is built against it.
# zlib1g-dev and debian-archive-keyring: OpenCV, and its source from Debian.
apt-get install -y -q --no-install-recommends build-essential cmake python3 python3-dev python3-setuptools \
    python3-numpy libpng-dev libjpeg-dev zlib1g-dev libinireader0 libevdev2 libpam0g dpkg-dev binutils bzip2 \
    curl ca-certificates debian-archive-keyring

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

fetch() {   # fetch ADDRESS FILE SHA256
    curl -fsSL --retry 8 --retry-delay 20 --retry-all-errors -o "$2" "$1" || { echo "build-howdy: could not download $1" >&2; exit 1; }
    echo "$3  $2" | sha256sum -c --quiet - >/dev/null 2>&1 \
        || { echo "build-howdy: $1 is not the file KiteOS knows (its checksum differs)" >&2; exit 1; }
}

# --- 1. Howdy's own package, as kite-face names it ---------------------------------------
read -r version url sum < <(howdy_source) || true
if [ -z "$version" ] || [ -z "$url" ] || [ "${#sum}" != 64 ]; then
    echo "build-howdy: could not read Howdy's version, address and checksum from $KF" >&2; exit 1
fi
new="$version+kite$REV"
echo "==> kite-howdy $new (Howdy $version from its maker, dlib built here)"
fetch "$url" "$WORK/howdy.deb" "$sum"
up=$WORK/upstream
dpkg-deb -R "$WORK/howdy.deb" "$up"
[ "$(dpkg-deb -f "$WORK/howdy.deb" Architecture)" = amd64 ] || { echo "build-howdy: Howdy's package is not for amd64" >&2; exit 1; }

# --- 2. dlib, the version Howdy's installer would build ----------------------------------
dlib=$(sed -n 's/^dlib_version = "\([0-9.]*\)"$/\1/p' "$up/DEBIAN/postinst")
[ -n "$dlib" ] || { echo "build-howdy: Howdy's installer no longer says which dlib it wants" >&2; exit 1; }
dlib_sum=
for row in "${DLIB_SUMS[@]}"; do
    if [ "${row%%|*}" = "$dlib" ]; then dlib_sum=${row#*|}; fi
done
[ -n "$dlib_sum" ] || { echo "build-howdy: Howdy $version wants dlib $dlib; add its checksum to DLIB_SUMS in $0" >&2; exit 1; }
fetch "https://github.com/davisking/dlib/archive/v$dlib.tar.gz" "$WORK/dlib.tar.gz" "$dlib_sum"
mkdir "$WORK/dlib"
tar -xzf "$WORK/dlib.tar.gz" -C "$WORK/dlib" --strip-components=1
echo "==> building dlib $dlib for $(python3 --version) (several minutes)"
# Every switch is set, so the result does not depend on what else is
# installed in the container or on the processor it is built on:
#  - no AVX: dlib's build would switch it on because THIS computer has it,
#    and the library would then stop with "illegal instruction" on a
#    processor without it (the Celerons and Pentiums of many small laptops);
#    SSE4 is in every 64-bit processor since about 2008 (Atoms: 2013);
#  - no graphics card (CUDA), no BLAS/LAPACK, no window system, no GIF, WebP,
#    JPEG XL or SQLite: Howdy uses none of it. PNG and JPEG stay, from
#    Debian's libraries.
(cd "$WORK/dlib" && python3 setup.py bdist_wheel \
    --no USE_AVX_INSTRUCTIONS --set USE_SSE4_INSTRUCTIONS=ON --set DLIB_NO_GUI_SUPPORT=ON \
    --no DLIB_USE_CUDA --no DLIB_USE_BLAS --no DLIB_USE_LAPACK --no DLIB_USE_MKL_FFT \
    --no DLIB_GIF_SUPPORT --no DLIB_WEBP_SUPPORT --no DLIB_JXL_SUPPORT --no DLIB_LINK_WITH_SQLITE3 \
    > "$WORK/dlib.log" 2>&1) || { tail -n 40 "$WORK/dlib.log" >&2; exit 1; }
wheel=$(find "$WORK/dlib/dist" -name "dlib-$dlib-*.whl" | head -n1)
[ -n "$wheel" ] || { echo "build-howdy: dlib built, but there is no wheel" >&2; exit 1; }

# --- 2b. a small OpenCV, only what Howdy calls ------------------------------------------
# Debian's python3-opencv depends on every OpenCV module (3D viewer, neural
# networks, GDAL...): 109 packages and 132 MB on the ISO. Howdy calls the
# core, picture processing, JPEG/PNG reading and writing, and the camera
# (V4L2); scripts/kite-howdy/selftest.py checks every cv2 name Howdy's code
# uses. The source is Debian's, fetched with a private apt list so the
# container's own apt setup is left as it was.
apt=$WORK/apt
mkdir -p "$apt/lists/partial" "$apt/parts" "$WORK/cvsrc"
echo "deb-src [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] $CV_MIRROR" > "$apt/sources.list"
aptsrc=(-o "Dir::Etc::SourceList=$apt/sources.list" -o "Dir::Etc::SourceParts=$apt/parts" -o "Dir::State::Lists=$apt/lists"
        -o "APT::Sandbox::User=root")      # the private folders are root's; apt checks the files as before
apt-get "${aptsrc[@]}" update -q >/dev/null
(cd "$WORK/cvsrc" && apt-get "${aptsrc[@]}" source -q --download-only "opencv=$CV_VERSION" >/dev/null) \
    || { echo "build-howdy: Debian's opencv $CV_VERSION source is not to be had; change CV_VERSION to what python3-opencv is built from" >&2; exit 1; }
dpkg-source -q -x "$WORK/cvsrc/opencv_${CV_VERSION#*:}.dsc" "$WORK/opencv" >/dev/null
echo "==> building OpenCV $CV_VERSION, small: core, imgproc, imgcodecs, videoio (V4L2), highgui without windows"
# Static inside one Python module, nothing downloaded by the build (IPP and
# ADE off), Debian's libjpeg, libpng and zlib, no FFmpeg, GStreamer, GTK, Qt,
# OpenCL, TIFF, WebP, JPEG 2000, OpenEXR or threads libraries. The default
# processor baseline (SSE3) with run-time dispatch to newer instructions, so
# it runs on every 64-bit processor.
cmake -S "$WORK/opencv" -B "$WORK/opencv/kite-build" -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_LIST=core,imgproc,imgcodecs,videoio,highgui,python3 -DBUILD_SHARED_LIBS=OFF \
    -DBUILD_opencv_python3=ON -DBUILD_opencv_python2=OFF -DPYTHON3_EXECUTABLE=/usr/bin/python3 \
    -DOPENCV_SKIP_PYTHON_LOADER=ON -DBUILD_TESTS=OFF -DBUILD_PERF_TESTS=OFF -DBUILD_EXAMPLES=OFF \
    -DBUILD_DOCS=OFF -DBUILD_opencv_apps=OFF -DBUILD_JAVA=OFF -DOPENCV_GENERATE_PKGCONFIG=OFF \
    -DWITH_V4L=ON -DWITH_FFMPEG=OFF -DWITH_GSTREAMER=OFF -DWITH_1394=OFF -DWITH_GPHOTO2=OFF \
    -DVIDEOIO_ENABLE_PLUGINS=OFF -DWITH_OBSENSOR=OFF -DWITH_UEYE=OFF -DWITH_ARAVIS=OFF \
    -DWITH_GTK=OFF -DWITH_QT=OFF -DWITH_OPENGL=OFF -DWITH_VTK=OFF -DWITH_WAYLAND=OFF -DWITH_FRAMEBUFFER=OFF \
    -DWITH_OPENCL=OFF -DWITH_IPP=OFF -DWITH_ADE=OFF -DWITH_PROTOBUF=OFF -DWITH_ITT=OFF \
    -DWITH_TBB=OFF -DWITH_OPENMP=OFF -DWITH_LAPACK=OFF -DWITH_EIGEN=OFF -DWITH_VA=OFF -DWITH_VA_INTEL=OFF \
    -DWITH_JPEG=ON -DBUILD_JPEG=OFF -DWITH_PNG=ON -DBUILD_PNG=OFF -DBUILD_ZLIB=OFF \
    -DWITH_TIFF=OFF -DWITH_WEBP=OFF -DWITH_OPENJPEG=OFF -DWITH_JASPER=OFF -DWITH_OPENEXR=OFF \
    -DWITH_AVIF=OFF -DWITH_IMGCODEC_HDR=OFF -DWITH_IMGCODEC_SUNRASTER=OFF -DWITH_IMGCODEC_PXM=OFF \
    -DWITH_IMGCODEC_PFM=OFF > "$WORK/opencv.log" 2>&1 \
    && cmake --build "$WORK/opencv/kite-build" --target opencv_python3 -j "$(nproc)" >> "$WORK/opencv.log" 2>&1 \
    || { tail -n 40 "$WORK/opencv.log" >&2; exit 1; }
cv2so=$(find "$WORK/opencv/kite-build/lib" -name 'cv2.cpython-*.so' | head -n1)
[ -n "$cv2so" ] || { echo "build-howdy: OpenCV built, but there is no cv2 module" >&2; exit 1; }
if grep -qE 'FFMPEG: +YES|GStreamer: +YES|GTK[^:]*: +YES' "$WORK/opencv.log"; then
    echo "build-howdy: OpenCV picked up FFmpeg, GStreamer or GTK; it must not" >&2; exit 1
fi

# --- 3. the recognition models ------------------------------------------------------------
mkdir "$WORK/models"
for row in "${MODELS[@]}"; do
    name=${row%%|*}
    fetch "https://github.com/davisking/dlib-models/raw/$MODELS_REV/$name.bz2" "$WORK/models/$name.bz2" "${row#*|}"
    bzip2 -d "$WORK/models/$name.bz2"
done
fetch "https://github.com/davisking/dlib-models/raw/$MODELS_REV/LICENSE" "$WORK/models.LICENSE" "$MODELS_LICENSE_SUM"

# --- 4. the package -----------------------------------------------------------------------
root=$WORK/root
site=$root/usr/lib/python3/dist-packages
mkdir -p "$root/DEBIAN" "$site" "$root/usr/lib/security" "$root/usr/share/howdy/dlib-data" \
    "$root/etc/howdy/dlib-data" "$root/usr/share/pam-configs" "$root/usr/share/doc/kite-howdy"
# Howdy itself, unchanged. Debian 13 has /lib inside /usr; the sign-in module
# and its profile keep saying /lib/security/howdy, which is the same place.
cp -a "$up/lib/security/howdy" "$root/usr/lib/security/howdy"
cp -a "$up/usr/bin" "$root/usr/bin"
cp -a "$up/usr/share/howdy/." "$root/usr/share/howdy/"
for d in bash-completion man; do
    if [ -d "$up/usr/share/$d" ]; then cp -a "$up/usr/share/$d" "$root/usr/share/$d"; fi
done
cp "$up/etc/howdy/config.ini" "$root/etc/howdy/config.ini"
# The models where a package's data belongs; Howdy looks in /etc/howdy/dlib-data.
for row in "${MODELS[@]}"; do
    name=${row%%|*}
    cp "$WORK/models/$name" "$root/usr/share/howdy/dlib-data/$name"
    ln -s "/usr/share/howdy/dlib-data/$name" "$root/etc/howdy/dlib-data/$name"
done
# Howdy's sign-in profile, but not switched on by installing the package
sed 's/^Default: yes$/Default: no/' "$up/usr/share/pam-configs/howdy" > "$root/usr/share/pam-configs/howdy"
if ! grep -qx 'Default: no' "$root/usr/share/pam-configs/howdy" || ! grep -q 'pam_howdy\.so' "$root/usr/share/pam-configs/howdy"; then
    echo "build-howdy: Howdy's sign-in profile is not as expected; it must say Default: no" >&2; exit 1
fi
# dlib, owned by the package (Howdy's installer puts it in /usr/local with pip)
python3 -m zipfile -e "$wheel" "$site"
info=$site/dlib-$dlib.dist-info
if [ ! -d "$info" ] || [ ! -f "$site/dlib/__init__.py" ]; then
    echo "build-howdy: the dlib wheel is not laid out as expected" >&2; exit 1
fi
rm -f "$info/RECORD"
echo debian > "$info/INSTALLER"         # as Debian's own Python packages say: pip leaves it alone
so=$(find "$site" -maxdepth 1 -name '_dlib_pybind11*.so' | head -n1)
[ -n "$so" ] || { echo "build-howdy: the dlib library is missing from the wheel" >&2; exit 1; }
strip --strip-unneeded "$so"
# The small OpenCV goes into Howdy's own folder, not into Python's: Howdy's
# programs are started as "python3 /lib/security/howdy/<file>.py", so Python
# looks in that folder first and Howdy gets this cv2, while every other
# program never sees it. A python3-opencv installed later shares no file
# with it and is left to everything else.
cv2dir=$root/usr/lib/security/howdy
install -m 644 "$cv2so" "$cv2dir/"
cv2so=$cv2dir/$(basename "$cv2so")
strip --strip-unneeded "$cv2so"

echo "==> trying the build: every cv2 name Howdy uses, frames through cv2, faces through dlib"
python3 -I "$PARTS/selftest.py" "$site" "$cv2dir" "$WORK/models" "$WORK/dlib/examples/faces/bald_guys.jpg"
find "$root" -name __pycache__ -prune -exec rm -rf {} +

# who made what, and under which terms (the one file under /usr/share/doc a KiteOS system keeps)
{
    cat "$PARTS/copyright.head"
    printf 'This build: Howdy %s (sha256 %s),\ndlib %s (sha256 of its source %s),\nmodels at revision %s.\n' \
        "$version" "$sum" "$dlib" "$dlib_sum" "$MODELS_REV"
    printf '\n---- Howdy: MIT licence ----\n\n'
    cat "$up/usr/share/doc/howdy/copyright"
    printf '\n---- dlib: Boost Software License 1.0 ----\n\n'
    cat "$WORK/dlib/LICENSE.txt"
    printf '\n\n---- pybind11: BSD 3-clause licence ----\n\n'
    cat "$WORK/dlib/dlib/external/pybind11/LICENSE"
    printf '\n---- OpenCV %s (Debian source package): Apache License 2.0 ----\n\n' "$CV_VERSION"
    cat "$WORK/opencv/LICENSE"
    printf '\n---- the recognition models: CC0 1.0 Universal ----\n\n'
    cat "$WORK/models.LICENSE"
} > "$root/usr/share/doc/kite-howdy/copyright"

# what it needs to run: the libraries the three binaries are linked to, Python
# in the version dlib and cv2 were built for, and numpy in the ABI cv2 was
# built against (Howdy's other import, cv2, is inside the package)
mkdir -p "$WORK/shlibs/debian"
printf 'Source: kite-howdy\n\nPackage: kite-howdy\nArchitecture: amd64\n' > "$WORK/shlibs/debian/control"
libs=$(cd "$WORK/shlibs" && dpkg-shlibdeps -O -e"$root/usr/lib/security/howdy/pam_howdy.so" -e"$so" -e"$cv2so" 2>"$WORK/shlibs.log" | sed -n 's/^shlibs:Depends=//p')
[ -n "$libs" ] || { cat "$WORK/shlibs.log" >&2; echo "build-howdy: could not work out the libraries kite-howdy needs" >&2; exit 1; }
py=$(python3 -c 'import sys; print("python3 (>= %d.%d~), python3 (<< %d.%d)" % (sys.version_info[0], sys.version_info[1], sys.version_info[0], sys.version_info[1] + 1))')
abi=$(dpkg-query -W -f '${Provides}' python3-numpy | tr ',' '\n' | sed -n 's/^ *\(python3-numpy[0-9]*-abi[0-9]*\).*/\1/p' | head -n1)
[ -n "$abi" ] || { echo "build-howdy: python3-numpy names no ABI to depend on" >&2; exit 1; }
depends="$libs, $py, python3-numpy, $abi"
for want in libinireader0 libevdev2 libpam0g libstdc++6; do
    case ", $depends" in *", $want"*) ;; *) echo "build-howdy: $want is missing from Depends ($depends)" >&2; exit 1 ;; esac
done
# the point of it all: nothing that builds, nothing graphical or for a graphics card
if echo "$depends" | grep -qiE 'cmake|build-essential|gcc-[0-9]|g\+\+|-dev|python3-pip|libx11|blas|lapack|cuda'; then
    echo "build-howdy: kite-howdy would depend on something it must not: $depends" >&2; exit 1
fi

find "$root" -type d -exec chmod 755 {} +
find "$root" -type f -exec chmod 644 {} +
chmod 755 "$root/usr/bin/howdy" "$root/usr/lib/security/howdy/cli.py"
for f in postinst prerm postrm; do
    install -m 755 "$PARTS/$f" "$root/DEBIAN/$f"
done
echo /etc/howdy/config.ini > "$root/DEBIAN/conffiles"
(cd "$root" && find . -path ./DEBIAN -prune -o -type f -printf '%P\0' | LC_ALL=C sort -z | xargs -0 md5sum) > "$root/DEBIAN/md5sums"
chmod 644 "$root/DEBIAN/conffiles" "$root/DEBIAN/md5sums"
cat > "$root/DEBIAN/control" <<CONTROL
Package: kite-howdy
Version: $new
Section: admin
Priority: optional
Architecture: amd64
Maintainer: KiteOS builder <root@localhost>
Installed-Size: $(du -sk --exclude=DEBIAN "$root" | cut -f1)
Depends: $depends
Suggests: v4l-utils
Provides: howdy (= $new)
Conflicts: howdy
Replaces: howdy
Homepage: https://github.com/boltgolt/howdy
Description: face sign-in with an infrared camera (Howdy, KiteOS build)
 Howdy $version from its maker, with the dlib $dlib library and a small
 OpenCV (only what Howdy calls; Howdy's own copy, which no other program
 sees) built for Debian 13, and the three recognition models inside the
 package, so nothing is downloaded or compiled on the computer it is
 installed on. Howdy's live camera window ("howdy test") is not included.
 .
 Installing it switches nothing on: its sign-in profile says "Default: no".
 KiteOS uses a face only in the places ticked in Settings > Face Sign-in,
 and the password works everywhere, always. Howdy's makers say it is not as
 secure as a password.
CONTROL
deb=$OUT/kite-howdy_${new}_amd64.deb
dpkg-deb --root-owner-group -Zxz --build "$root" "$deb" >/dev/null
echo "built $deb ($(du -h "$deb" | cut -f1); $(( $(date +%s) - started )) s)"
echo "  Depends: $depends"
