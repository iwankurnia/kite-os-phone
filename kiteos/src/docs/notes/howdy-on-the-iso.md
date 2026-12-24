# Face sign-in on the ISO: the kite-howdy package

Written 2026-12-01 on the Windows laptop, in Debian 13 containers. The
package is built by `scripts/build-howdy.sh` with its own small OpenCV (the
owner's choice over Debian's python3-opencv) and has been installed and
removed offline on a KiteOS-like base. It adds about **40 MB** to the ISO.

## State (2026-12-01)

Proved, and how:
- `scripts/build-howdy.sh /out` ran to the end in a fresh `debian:trixie`
  container: **8 min 0 s** in all (apt, downloads, the dlib and OpenCV
  builds, the try-out, packing; 4 cores). The try-out said: "dlib 19.24.9,
  cv2 4.10.0 with all 40 names Howdy uses, V4L2 there; faces 24 (imread),
  24 (image sequence), 24 (MJPEG film); 128 numbers each, two faces 0.46
  apart". Result: `kite-howdy_3.0.2+kite1_amd64.deb`, **32 MB** (33,557,312
  bytes), Installed-Size 53,492 KB: Howdy's Python and `pam_howdy.so`, the
  10 MB dlib module, the 11.9 MB cv2 module, the three models (32 MB), the
  copyright file, the profile with `Default: no`. Depends: libc6,
  libevdev2, libgcc-s1, libinireader0, libjpeg62-turbo, libpam0g,
  libpng16-16t64, libstdc++6, zlib1g, python3 (>= 3.13~, << 3.14),
  python3-numpy, python3-numpy2-abi0. (lintian, on the build before OpenCV:
  only the Maintainer address, shared by every KiteOS package, no changelog,
  and Howdy's own executable `cli.py`.)
- Offline install test: a KiteOS-like base (every package in the ISO's lists
  that is in Debian, firmware list and vendor packages left out, no
  Recommends: 970 packages), the 7 dependency .debs downloaded there with
  `apt-get install --download-only`, then the container's network taken
  away. `dpkg -i` of the pool and kite-howdy, then `apt-mark auto` on the
  dependencies (as apt leaves them in the ISO), `apt-get check` fine.
  `import dlib` says 19.24.9; the three models load; `import cv2` fails for
  any other program; a script in Howdy's folder gets Howdy's cv2 4.10.0 with
  numpy 2.2.4 and the camera back ends `['V4L2']`; `howdy -U <user> version`
  says "Howdy 3.0.2"; `howdy test` fails (rc 14: no window system, as
  intended); postinst made Howdy's cache files. Every file in `/etc/pam.d`
  byte for byte as before installing. `kite-signin face lock|login|admin on`
  put the block in xfce4-screensaver (Debian's own file, copied in: the
  base has no kite-screensaver), lightdm, sudo, sudo-i and a copy of
  polkit-1; common-auth still without howdy; `face lock off` restored
  xfce4-screensaver byte for byte; `face all off` restored every file and
  removed the polkit-1 copy. `kite-face trim` (no video devices): "removed,
  with 7 packages only it needed" in 4 s; afterwards the package list is the
  970 of before, nothing in dpkg's "rc" state, no file left behind (the only
  new files were the test user's), `/etc/pam.d` as before.
- Fixed on the way: a first trim (with python3-opencv) left **iso-codes**
  behind, because apt keeps a package that something installed Recommends or
  Suggests. `only_for()` in kite-face asks apt with
  `APT::AutoRemove::RecommendsImportant=false` and `SuggestsImportant=false`.
  A first small-OpenCV build also offered GStreamer, uEye and Orbbec camera
  back ends through OpenCV's plugin loader; they are switched off and the
  try-out now insists on V4L2 alone.
- `tests/test-howdy.sh` 32 passed; `tests/run-all.sh`: system 419, hardware
  110, howdy 32, storage 42, all passed, 64 shell scripts shellcheck clean
  (system shows 419, not 427, because the container skips checks that need
  plymouth-themes and xfce4-settings).
- Earlier, by hand: speed on the Core Ultra 7 155H, one 481x320 frame: no
  AVX 105 ms to find faces + 105 ms face to numbers; AVX 73 + 113; AVX with
  OpenBLAS 76 + 457. So: no AVX in dlib (runs on every processor), no BLAS.
- Not possible here: a real V4L2 camera (the container has none), so
  VideoCapture was proved on an image sequence and an MJPEG film only.

## Size on the ISO

Measured on the KiteOS-like base above (970 packages); download size stands
in for squashfs growth.

| | with Debian's python3-opencv | with the small OpenCV (built) |
| --- | --- | --- |
| kite-howdy itself | 29 MB, 41 MB installed | 32 MB, 52 MB installed |
| its dependencies | 109 packages, 132 MB, 615 MB installed | 7 packages, 8.3 MB, 38 MB installed |
| **the ISO grows by** | **about 161 MB** | **about 40 MB** |
| kept on a laptop with the camera | 656 MB | about 90 MB (`du` grew by 105 MB, with Python's cache files) |
| left after `trim` without the camera | nothing | nothing |
| build time added to the ISO | 8 min 50 s | 8 min 0 s (the earlier run shared the machine; OpenCV adds a few minutes at most) |

The 7 dependencies: python3-numpy (28 MB installed), liblapack3, libgfortran5,
python3-numpy-dev, libblas3, libinireader0, libinih1.

**The small OpenCV.** Debian 13's own source package, `opencv
4.10.0+dfsg-5` (the version its python3-opencv is built from), is fetched
with `apt-get source` through a private source list signed by the Debian
archive keyring, so apt checks it against the signed index and the build
container's apt setup is left alone. Built static into one Python module
with only core, imgproc, imgcodecs (Debian's libjpeg, libpng, zlib),
videoio (V4L2 only: no FFmpeg, GStreamer, plugins, uEye or Orbbec) and
highgui with no window system; no IPP or ADE (they would be downloaded), no
OpenCL, TIFF, WebP, JPEG 2000 or OpenEXR, no tests, examples, docs or
contrib. The default processor baseline (SSE3) with run-time dispatch, so it
runs on every 64-bit processor.

**How Howdy gets it, and nothing else does.** The module is
`/usr/lib/security/howdy/cv2.cpython-313-x86_64-linux-gnu.so`. Howdy's
programs are all started as `python3 /lib/security/howdy/<file>.py` (the
sign-in module runs `compare.py`, `/usr/bin/howdy` runs `cli.py`), so Python
looks in that folder first and finds this cv2. No other program has that
folder on its path, so `import cv2` elsewhere fails, and a python3-opencv
installed later shares no file with it and serves every other program.

**What the try-out checks** (`scripts/kite-howdy/selftest.py`, before
packing): every `cv2.<name>` found in Howdy's code with a regular expression
(40 names, from `VideoCapture` and `CAP_PROP_*` to `createCLAHE`,
`putText` and the window calls) exists in the built module, so a Howdy that
needs more of OpenCV stops the build, not a sign-in; the camera back ends
are exactly V4L2; frames read through cv2 as a picture, an image sequence
and an MJPEG film each give 24 faces with dlib.

**`howdy test` no longer works** (Howdy's live camera window: highgui has no
window system). Nothing in KiteOS calls it; KiteOS's tools use `howdy add`
and `howdy clear` only. To check the camera, use Settings > Face Sign-in >
Add your face: Settings says so after adding a face when the camera saw only darkness
(its infrared light did not come on), and `kite-face` (status) names the
camera Howdy uses.

## Shared files still to change (not touched here)

- `tests/run-all.sh` and `tests/test-hardware.sh`: changed in this tree
  (test-howdy.sh after test-hardware.sh, selftest.py in the py_compile list,
  the two hardware checks rewritten for kite-howdy on the ISO); the main
  checkout's test-hardware.sh has moved on, so those two checks are merged
  by hand.
- `docs/USING.md` (face paragraph), `docs/INSTALL.md` line 51,
  `docs/HANDOFF.md` to-do 11: no longer "downloads and builds at install".
- `kite-update`: no change needed (the release attaches `kite-*.deb`).

## What it is

Face sign-in in KiteOS is [Howdy](https://github.com/boltgolt/howdy), which
Debian does not package. Until now `kite-face install` fetched Howdy's own
.deb, and that package's installer downloaded the dlib library's source,
compiled it on the user's computer with pip, and downloaded three recognition
models. Its Depends therefore name the build tools (cmake, build-essential,
python3-dev, python3-pip...): a bare Debian 13 grew by 231 packages and
1,042 MB in 310 seconds, with the internet, and kept a compiler afterwards.
The installer ran that on every laptop with an infrared camera.

Now the ISO carries **kite-howdy**, KiteOS's own package of the same Howdy:

- Howdy 3.0.2, unchanged, out of its maker's .deb (same address and SHA-256
  as before);
- dlib 19.24.9, built once when the ISO is made, for Debian 13's Python
  3.13, owned by the package in `/usr/lib/python3/dist-packages` (not pip in
  `/usr/local`);
- the three models in `/usr/share/howdy/dlib-data`, with links from
  `/etc/howdy/dlib-data`, where Howdy looks;
- Depends on what it runs with and nothing else:
  the libraries its three binaries link to (worked out by dpkg-shlibdeps),
  python3 (3.13), python3-numpy and its ABI (a small OpenCV is inside, see
  "Size on the ISO");
- `Provides`, `Conflicts` and `Replaces: howdy`;
- maintainer scripts that download nothing and compile nothing.

On a computer it is installed on, nothing is downloaded or built, and there
is no compiler.

## How it is built

`scripts/build-howdy.sh [OUT_DIR]`, as root on Debian 13; `build.sh` calls
it once, after `build-patched.sh`, and the .deb goes to `out/debs` and from
there into `live/config/packages.chroot/` with the other KiteOS packages.
`live/config/package-lists/kite-peripherals.list.chroot` names `kite-howdy`,
so it is in the live system and in every fresh install until the installer's
step decides (below).

1. **One place for Howdy's version, address and checksum:** the three lines
   in `packages/kite-desktop/usr/lib/kite/kite-face` (`VERSION`, `URL`,
   `SHA256`). The build script loads that file with Python and reads them;
   it holds none of them itself. `scripts/build-howdy.sh --source` prints
   what it would build from. A new Howdy release is a change to kite-face
   only (and to `REV` in the script, back to 1).
2. **dlib:** the version is read out of Howdy's own installer
   (`dlib_version = "19.24.9"` in its postinst), so the package always has
   the dlib its Howdy was written for; the SHA-256 of that source archive is
   in the script (`DLIB_SUMS`). When a new Howdy asks for another dlib the
   build stops and says which checksum to add. It is built with dlib's own
   `setup.py bdist_wheel` (the same build pip runs), with every switch set so
   the result is the same on any builder:
   - **no AVX** (`--no USE_AVX_INSTRUCTIONS`, SSE4 on). dlib's build switches
     AVX on when the *building* computer has it; the library would then stop
     with "illegal instruction" on a processor without it (Celeron and
     Pentium laptops up to about 2021, the Chromebook's N4020 among them).
     SSE4 is in every 64-bit Intel and AMD processor since about 2008 (Atoms
     since 2013). What that costs is under "Speed" below.
   - no CUDA, no BLAS/LAPACK, no window system, no GIF, WebP, JPEG XL, SQLite.
     PNG and JPEG reading stay (dlib's Python module does not compile without
     JPEG) and use Debian's libpng and libjpeg: the script installs their
     -dev packages so dlib never falls back to compiling in its own old
     copies.
3. **A try-out before packing** (`scripts/kite-howdy/selftest.py`): the built
   library, loaded from the package tree, runs Howdy's three steps on a
   picture from dlib's examples (find the faces, find eyes and nose, turn
   each face into 128 numbers), checks that the same face gives the same
   numbers and two different faces do not, and loads the fourth model. A
   build that cannot do that never becomes a package.
4. **The models:** from github.com/davisking/dlib-models at a fixed revision
   (`MODELS_REV`, 2025-05-28), each .bz2 checked against a SHA-256 in the
   script.
5. **Depends** are worked out by `dpkg-shlibdeps` from the three binaries
   (Howdy's `pam_howdy.so`, taken as its maker built it, the dlib module and
   the cv2 module), plus Python in the version both were built for,
   python3-numpy and the numpy ABI cv2 was built against (Howdy also imports
   cv2, which is inside the package; the
   optional recorders `ffmpeg` and `pyv4l2` and the `keyboard` module of an
   optional extra check are not installed by Howdy's own package either).
   The script refuses to pack if the list names a compiler, a -dev package,
   pip, X11, BLAS or CUDA.

Build time: the whole script, with OpenCV, took 8 min 0 s in a fresh
container (the dlib build alone 5 min 33 s with 4 jobs, by hand). It adds
that to every ISO build.

## Never in a password prompt by itself

Howdy's own profile (`/usr/share/pam-configs/howdy`) says `Default: yes`:
installing Howdy's package puts it in `common-auth`, in front of every
password prompt, and kite-face then takes it out. kite-howdy ships the same
profile with **`Default: no`** (the build changes that one line and stops if
it cannot). Its postinst runs `pam-auth-update --package`, which only records
that the profile exists. kite-signin still needs the file: it reads the
module's path from it, and it keeps running `pam-auth-update --disable howdy`.

Proved offline: every file in `/etc/pam.d` is byte for byte the same before
and after installing kite-howdy, and after ticking and unticking every
place.

Removing the package (prerm) first runs `kite-signin face all off`, so no
sign-in is left pointing at a module that is gone, then
`pam-auth-update --package --remove howdy`. `purge` also deletes the faces
(`/etc/howdy/models`) and `/var/log/howdy`.

## The installer: kept with an infrared camera, taken off without

`shellprocess@kite-signin` (in the new system, after the initramfs, never
failing the install) now runs two commands:

1. **`kite-face trim`**: when KiteOS's own build is installed and the
   computer has no infrared camera, it is purged together with the packages
   that are there only for it. Those are found by asking apt twice without
   changing anything (`apt-get -s autoremove`, then
   `apt-get -s purge --auto-remove kite-howdy`, both with Recommends and
   Suggests not counting as a reason to keep) and taking the difference, so
   nothing that was an orphan for another reason goes with it. It keeps the
   package when `/sys` cannot be read, when there is an infrared camera, and
   when there is a camera but `v4l2-ctl` is missing (its kind cannot be
   told). It leaves Howdy's maker's package alone. Like `kite-drivers trim`
   it always returns 0.
2. **`kite-face install`**: with an infrared camera it now only sets Howdy up
   (the camera's stable path, `detection_notice`, `no_confirmation`), offline,
   in a second; without one it stops at once.

So the Chromebook (an ordinary camera, 32 GB) loses the package and
python3-numpy's few packages during the install, and the Lenovo keeps them.
Nothing is ticked by the installer.

The **live session** has kite-howdy too and no installer step: `kite-face
add` now sets the camera up first when nobody has yet, so the stick itself
can be used to try the Lenovo's infrared camera before installing anything.

## kite-face and Settings

- `installed()` is true for `kite-howdy` or `howdy`; the first line of
  `kite-face` says which ("Howdy 3.0.2, KiteOS's own build").
- `install`: camera check first, as before. Then only where neither package
  is installed does it go the long way (Howdy's maker's package, compiler,
  1 GB): a system installed before this, updated with `kite-update`, or a
  computer the installer took it off. The setting-up part is shared.
- `remove`: KiteOS's own build goes with the packages only it needed;
  Howdy's maker's package is removed exactly as before.
- Settings > Face Sign-in: the note under "not installed" now says why it is
  not there and what installing costs; no other change.

## Licences

| Part | Licence | May KiteOS pass it on? |
| --- | --- | --- |
| Howdy 3.0.2 | MIT (c) 2018 boltgolt | Yes, with the notice |
| `recorders/v4l2.py` inside Howdy | GPL-2+ or BSD (the file says so) | Yes; unchanged, source is the file |
| dlib 19.24.9 | Boost Software License 1.0 | Yes; the notice is not even required for binaries, it is included |
| pybind11 (compiled into the dlib module) | BSD 3-clause (c) 2016 Wenzel Jakob | Yes, with the notice |
| OpenCV 4.10.0 (Debian's source, the small cv2 module) | Apache License 2.0 | Yes, with the licence text (in the copyright file) |
| `dlib_face_recognition_resnet_model_v1.dat` | CC0 1.0 / public domain | Yes |
| `mmod_human_face_detector.dat` | CC0 1.0 / public domain | Yes |
| `shape_predictor_5_face_landmarks.dat` | CC0 1.0 / public domain | Yes |

The models: the dlib-models repository's LICENSE file is the CC0 1.0
Universal text, and its README opens with "As far as I am concerned, anyone
can do whatever they want with these model files as I've released them into
the public domain" (Davis King, read 2026-12-01 at revision fd81b63). The
README gives two models a restriction, `shape_predictor_68_face_landmarks`
and its GTX variant (their training data excludes commercial use). **Howdy
uses neither**; none of its three has a restriction, so all three are in the
package and nothing is fetched at first use. For the record, the README also
says where the training pictures came from: the recognition model from face
scrub, VGG and pictures "scraped from the internet", the detector from
ImageNet, AFLW, Pascal VOC, VGG, WIDER and face scrub, the landmark model
from pictures "downloaded from the internet". That is why Debian itself would
not carry them in main; it is not a limit on passing the files on.

All five licence texts are in `/usr/share/doc/kite-howdy/copyright`, the one
file under `/usr/share/doc` that a KiteOS system keeps, with the versions
and checksums of the build.

## Sizes, speed, decisions

See "State" and "Size on the ISO" for the numbers. Open decisions for the
owner: no AVX and no BLAS in dlib (measured above); models in
`/usr/share/howdy` with links from `/etc/howdy`; `trim` removes on "no
infrared camera found" (a camera switched off by a laptop's kill switch
during the install looks the same); removing kite-howdy later means the long
way back; no `howdy test`. Decided by the owner: the small OpenCV (about
40 MB on the ISO instead of 161 MB).

## Battery

Nothing runs between sign-ins: no service, no timer. A face check runs
Howdy's `compare.py` once per prompt in the places that were ticked, for at
most the "keep looking for" time (4 s by default). What a sign-in costs in
energy can only be measured on the Lenovo.

## Not verified

Nothing here has seen an infrared camera, a real PAM prompt (only the files
were checked), Calamares or an ISO build (`build.sh` with kite-howdy in it
has not run). Not done: `howdy add`/compare end to end with a film as the
camera; the size against a bare Debian; the small cv2 with a real V4L2
camera (a container has none).
