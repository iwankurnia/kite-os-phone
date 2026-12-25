#!/bin/bash
# shellcheck disable=SC2016  # the tests match literal $... text
# Tests for face sign-in on the ISO: the package kite-howdy (Howdy and dlib,
# built by scripts/build-howdy.sh when the ISO is made), kite-face knowing
# either package, the installer's step that takes it off a computer without
# an infrared camera, and the one place Howdy's version and checksum are
# written. The build itself needs the internet and a compiler and is not
# run here (docs/notes/howdy-on-the-iso.md says how it was checked). Safe:
# works only inside a temp directory, with stand-ins for dpkg-query, apt-get,
# pam-auth-update, v4l2-ctl, curl, python3 -m pip, howdy and kite-signin.
set -uo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

KF=$REPO/packages/kite-shell/usr/lib/kite/kite-face
KFS=$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/signin.py   # Settings > Sign-in options (the page's data)
BH=$REPO/scripts/build-howdy.sh
PARTS=$REPO/scripts/kite-howdy
LISTS=$REPO/live/config/package-lists
PY=$(command -v python3)
F=$T/face; mkdir -p "$F/bin"

# Stand-ins, driven by files under $F. Every call is written to $F/calls.
#   $F/installed   one package per line (what dpkg-query says is installed)
#   $F/orphans     packages apt would clear away anyway ("apt-get -s autoremove")
#   $F/needed      packages only kite-howdy needs
#   $F/apt-fails   when there, the real "apt-get purge" fails
cat > "$F/bin/dpkg-query" <<EOF
#!/bin/sh
for last; do :; done
if grep -qx "\$last" "$F/installed" 2>/dev/null; then printf 'ii '; exit 0; fi
if grep -qx "\$last" "$F/removed" 2>/dev/null; then printf 'rc '; exit 0; fi
echo "dpkg-query: no packages found matching \$last" >&2; exit 1
EOF
cat > "$F/bin/apt-get" <<EOF
#!/bin/sh
echo "apt-get \$*" >> "$F/calls"
case " \$* " in
    *" -s "*autoremove*) while read -r p; do echo "Remv \$p [1.0]"; done < "$F/orphans" ;;
    *" -s "*purge*) for p in kite-howdy \$(cat "$F/needed" "$F/orphans"); do echo "Purg \$p [1.0]"; done ;;
    *" purge "*) [ -e "$F/apt-fails" ] && exit 100
        for p in "\$@"; do grep -vx -e "\$p" "$F/installed" > "$F/installed.new"; mv "$F/installed.new" "$F/installed"; done ;;
esac
exit 0
EOF
for tool in pam-auth-update howdy kite-signin; do
    printf '#!/bin/sh\necho "%s $*" >> "%s/calls"\n' "$tool" "$F" > "$F/bin/$tool"
done
# "python3 -m pip uninstall dlib" must never reach a real pip
printf '#!/bin/sh\necho "python3 $*" >> "%s/calls"\n' "$F" > "$F/bin/python3"
printf '#!/bin/sh\necho "curl $*" >> "%s/calls"\nwhile [ "$1" != -o ]; do shift; done\necho "not the real package" > "$2"\n' "$F" > "$F/bin/curl"
printf '#!/bin/sh\ncase "$2" in /dev/video0) echo "[0]: '"'"'MJPG'"'"' (Motion-JPEG)"; echo "[1]: '"'"'YUYV'"'"' (YUYV 4:2:2)" ;; /dev/video2) echo "[0]: '"'"'GREY'"'"' (8-bit Greyscale)" ;; *) exit 1 ;; esac\n' > "$F/bin/v4l2-ctl"
chmod 755 "$F/bin"/*

# kf_py CODE: run CODE with kite-face loaded as "kf", on an empty computer:
# no cameras, nothing installed. Helpers: put(), video(), have(), calls().
kf_py() { KITE_SYS="$F/sys" KITE_HOWDY_ETC="$F/etc" KITE_SIGNIN="$F/bin/kite-signin" KITE_FACE_CACHE="$F/cache" KITE_TEST="$F" PATH="$F/bin:$PATH" "$PY" - "$KF" >/dev/null <<KFEOF
import importlib.machinery, importlib.util, os, shutil, sys
sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("kf", sys.argv[1])
spec = importlib.util.spec_from_loader("kf", loader); kf = importlib.util.module_from_spec(spec); loader.exec_module(kf)
F = os.environ["KITE_TEST"]
for d in (os.environ["KITE_SYS"], kf.ETC, kf.CACHE): shutil.rmtree(d, ignore_errors=True)
for f in ("calls", "installed", "removed", "orphans", "needed", "apt-fails"):
    if os.path.exists(F + "/" + f): os.remove(F + "/" + f)
os.makedirs(os.environ["KITE_SYS"] + "/class")
def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
def video(n, name, index="0"):
    d = os.environ["KITE_SYS"] + "/class/video4linux/video%d" % n; put(d + "/name", name + "\n"); put(d + "/index", index + "\n")
def have(*packages, orphans=(), needed=("libopencv-core410", "python3-opencv")):
    put(F + "/installed", "".join(p + "\n" for p in packages)); put(F + "/orphans", "".join(p + "\n" for p in orphans))
    put(F + "/needed", "".join(p + "\n" for p in needed))
def calls():
    return open(F + "/calls").read().splitlines() if os.path.exists(F + "/calls") else []
def changed():
    return [c for c in calls() if not c.startswith("apt-get -s ")]
CONFIG = "# Howdy config\n[core]\ndetection_notice = false\nno_confirmation = false\n\n[video]\n# the camera\ndevice_path = none\ncertainty = 3.5\ntimeout = 4\ndark_threshold = 60\n"
def ready():
    """As kite-howdy leaves a computer: settings as Howdy ships them, the models there."""
    put(kf.CONFIG, CONFIG); put(kf.MODELS + "/shape_predictor_5_face_landmarks.dat", "model")
$1
KFEOF
}

echo "== one place for Howdy's version, address and checksum"
check "the build script holds none of them itself: it reads them from kite-face" bash -c \
    "! grep -q 'releases/download' '$BH' && ! grep -q '6c48fea3e231bb2a' '$BH' && ! grep -qE '(^|[^0-9.])3\.0\.[0-9]' '$BH' && ! grep -rqE 'releases/download|6c48fea3e231bb2a' '$PARTS' && grep -q 'kf.VERSION, kf.URL, kf.SHA256' '$BH' && grep -q 'usr/lib/kite/kite-face' '$BH'"
src=$(bash "$BH" --source 2>&1)
check "\"build-howdy.sh --source\" says what kite-face says, and names the package after Howdy's version" kf_py \
    "words = '''$src'''.split()
assert words == [kf.VERSION + '+kite' + words[0].rsplit('kite', 1)[1], kf.VERSION, kf.URL, kf.SHA256], words
assert len(kf.SHA256) == 64 and kf.VERSION in kf.URL and kf.URL.endswith('_amd64.deb') and kf.URL.startswith('https://github.com/boltgolt/howdy/releases/download/')"
mkdir -p "$T/tree/scripts" "$T/tree/packages/kite-shell/usr/lib/kite"
cp "$BH" "$T/tree/scripts/"
sed -e 's/^VERSION = .*/VERSION = "9.8.7"/' -e 's/^SHA256 = .*/SHA256 = "'"$(printf 'ab%.0s' {1..32})"'"/' "$KF" > "$T/tree/packages/kite-shell/usr/lib/kite/kite-face"
check "a new Howdy version is changed in kite-face only: the build follows" bash -c \
    "[ \"\$(bash '$T/tree/scripts/build-howdy.sh' --source)\" = '9.8.7+kite1 9.8.7 https://github.com/boltgolt/howdy/releases/download/v9.8.7/howdy_9.8.7_amd64.deb $(printf 'ab%.0s' {1..32})' ]"
check "the build stops when a download is not the fixed file, when Howdy asks for a dlib it has no checksum for, and when the profile would be on by default" bash -c \
    "grep -q 'sha256sum -c' '$BH' && grep -q 'add its checksum to DLIB_SUMS' '$BH' && grep -q \"sed 's/^Default: yes\\\$/Default: no/'\" '$BH' && grep -q \"grep -qx 'Default: no'\" '$BH' && grep -q 'dlib-models/raw/\$MODELS_REV/' '$BH' && [ \"\$(grep -c '^\"[a-z0-9_]*\\.dat|[0-9a-f]\\{64\\}\"\$' '$BH')\" = 3 ]"

echo "== the package: nothing downloaded or compiled where it is installed"
check "its scripts are plain sh, download nothing, build nothing, switch nothing on" bash -c \
    "for f in postinst prerm postrm; do sh -n '$PARTS/'\$f && head -n1 '$PARTS/'\$f | grep -qx '#!/bin/sh' || exit 1; done
! grep -vh '^ *#' '$PARTS/postinst' '$PARTS/prerm' '$PARTS/postrm' | grep -qE 'curl|wget|pip|cmake|make |gcc|g\+\+|apt-get|install\.sh|--enable|--force'"
check "installing tells PAM the profile exists and no more; removing unticks every place first and forgets the profile" bash -c \
    "grep -q '^ *pam-auth-update --package || true' '$PARTS/postinst' && [ \"\$(grep -c 'pam-auth-update' '$PARTS/postinst')\" = 2 ] && grep -q 'kite-signin face all off' '$PARTS/prerm' && grep -q 'pam-auth-update --package --remove howdy' '$PARTS/prerm' && grep -B5 'kite-signin face all off' '$PARTS/prerm' | grep -q 'remove|deconfigure' && grep -q 'purge' '$PARTS/postrm'"
check "the package depends on what runs, never on what builds; it stands in for Howdy's own package" bash -c \
    "grep -q '^Provides: howdy' '$BH' && grep -qx 'Conflicts: howdy' '$BH' && grep -qx 'Replaces: howdy' '$BH' && grep -q 'dpkg-shlibdeps' '$BH' && grep -q 'depends=\"\$libs, \$py, python3-numpy, \$abi\"\$' '$BH' && ! grep -q 'python3-opencv\"' '$BH' && grep -q \"grep -qiE 'cmake|build-essential\" '$BH' && grep -q 'usr/lib/python3/dist-packages' '$BH' && ! grep -rq 'usr/local' '$PARTS' && ! grep -v '^#' '$BH' | grep -q 'usr/local'"
check "the library is built the same on every builder and for every processor: no AVX, no graphics card, no window system" bash -c \
    "grep -q -- '--no USE_AVX_INSTRUCTIONS --set USE_SSE4_INSTRUCTIONS=ON' '$BH' && grep -q -- '--no DLIB_USE_CUDA' '$BH' && grep -q -- '--set DLIB_NO_GUI_SUPPORT=ON' '$BH' && grep -q -- '--no DLIB_USE_BLAS' '$BH'"
check "the build tries the library on a picture before it packs it; the try-out is honest about its arguments" bash -c \
    "grep -q 'selftest.py\" \"\$site\" \"\$cv2dir\" \"\$WORK/models\"' '$BH' && '$PY' -m py_compile '$PARTS/selftest.py' && '$PY' -I '$PARTS/selftest.py' 2>/dev/null; [ \$? = 2 ]"
check "the try-out checks every cv2 name Howdy's code uses, that cv2 has V4L2, and reads frames as a picture, an image sequence and an MJPEG film" bash -c \
    "grep -q 'cv2\\\\.(\[A-Za-z_\]\[A-Za-z0-9_\]\*)' '$PARTS/selftest.py' && grep -q 'hasattr(cv2, n)' '$PARTS/selftest.py' && grep -q 'backends != \[\"V4L2\"\]' '$PARTS/selftest.py' && grep -q 'cv2.CAP_IMAGES' '$PARTS/selftest.py' && grep -q 'cv2.CAP_OPENCV_MJPEG' '$PARTS/selftest.py'"
check "OpenCV: Debian's own source of a fixed version, only Howdy's modules, static, nothing fetched by its build, no FFmpeg, GStreamer or windows; Howdy's own copy" bash -c \
    "grep -q '^CV_VERSION=[0-9.]*+dfsg-[0-9]*\$' '$BH' && grep -q 'source -q --download-only \"opencv=\$CV_VERSION\"' '$BH' && grep -q 'signed-by=/usr/share/keyrings/debian-archive-keyring.gpg' '$BH' && grep -q -- '-DBUILD_LIST=core,imgproc,imgcodecs,videoio,highgui,python3 -DBUILD_SHARED_LIBS=OFF' '$BH' && grep -q -- '-DVIDEOIO_ENABLE_PLUGINS=OFF' '$BH' && for f in IPP ADE FFMPEG GSTREAMER GTK QT OPENCL VTK; do grep -q -- \"-DWITH_\$f=OFF\" '$BH' || exit 1; done && grep -q -- '-DWITH_V4L=ON' '$BH' && grep -q 'cv2dir=\$root/usr/lib/security/howdy\$' '$BH' && ! grep -q 'curl.*opencv' '$BH'"
find "$PARTS" -name __pycache__ -prune -exec rm -rf {} +
check "the licences travel with the package: Howdy's, dlib's, pybind11's and the models' public-domain dedication" bash -c \
    "grep -q 'MIT' '$PARTS/copyright.head' && grep -q 'Boost Software License' '$PARTS/copyright.head' && grep -q 'pybind11' '$PARTS/copyright.head' && grep -q 'CC0 1.0' '$PARTS/copyright.head' && grep -q 'usr/share/doc/kite-howdy/copyright' '$BH' && grep -q 'LICENSE.txt' '$BH' && grep -q 'pybind11/LICENSE' '$BH' && grep -q 'models.LICENSE' '$BH'"

echo "== kite-face: Howdy may already be there"
check "installed: KiteOS's own build or Howdy's maker's; a removed package's leftovers do not count" kf_py \
    'assert kf.package() is None and not kf.installed()
have("howdy"); assert kf.package() == "howdy" and kf.installed()
have("kite-howdy"); assert kf.package() == "kite-howdy" and kf.installed()
have("v4l-utils"); put(F + "/removed", "kite-howdy\nhowdy\n"); assert kf.package() is None and not kf.installed()'
check "with KiteOS's own build and an infrared camera, install only sets it up: offline, nothing downloaded" kf_py \
    'have("kite-howdy"); ready(); video(0, "Integrated Camera: Integrated C"); video(2, "Integrated Camera: Integrated I")
assert kf.install() == 0, calls()
assert calls() == ["pam-auth-update --disable howdy"], calls()
t = open(kf.CONFIG).read()
assert "device_path = /dev/video2\n" in t and "detection_notice = true\n" in t and "no_confirmation = true\n" in t and "# the camera\n" in t and "certainty = 3.5" in t, t'
check "with KiteOS's own build and no infrared camera, install stops at once and changes nothing" kf_py \
    'have("kite-howdy"); ready(); video(0, "HP TrueVision HD Camera")
assert kf.install() == 1 and calls() == [] and open(kf.CONFIG).read() == CONFIG, calls()'
check "without either package the long way is still there: package lists, then the download, checked against the fixed checksum" kf_py \
    'video(2, "Integrated IR Camera"); assert kf.install() == 1
c = calls(); assert c[0] == "apt-get update -q" and c[1].startswith("curl ") and kf.URL in c[1] and len(c) == 2, c
assert not os.path.exists(os.path.join(kf.CACHE, kf.DEB))'
check "adding a face where nobody has told Howdy its camera yet (the live session) sets that up first" kf_py \
    'import pwd; other = [u for u in pwd.getpwall() if u.pw_uid not in (0, os.getuid())][0]
os.environ.pop("SUDO_UID", None); os.environ["PKEXEC_UID"] = str(other.pw_uid)
have("kite-howdy"); ready(); video(2, "Integrated IR Camera")
assert kf.add() == 0 and "device_path = /dev/video2\n" in open(kf.CONFIG).read() and calls()[-1] == "howdy -U %s -y add" % other.pw_name, calls()
n = len(calls()); assert kf.add() == 0 and calls()[n:] == ["howdy -U %s -y add" % other.pw_name], calls()
shutil.rmtree(os.environ["KITE_SYS"] + "/class/video4linux"); put(kf.CONFIG, CONFIG); n = len(calls())
assert kf.add() == 1 and not [c for c in calls()[n:] if c.startswith("howdy")], calls()'
check "status says which build it is, in words Settings still reads as installed" kf_py \
    'import contextlib, io
def words():
    b = io.StringIO()
    with contextlib.redirect_stdout(b): kf.status()
    return b.getvalue()
assert words() == "Face sign-in: not installed\n"
have("kite-howdy"); ready(); assert words().startswith("Face sign-in: installed (Howdy %s, KiteOS%ss own build)\n" % (kf.VERSION, chr(39))), words()
have("howdy"); assert words().startswith("Face sign-in: installed (Howdy %s)\n" % kf.VERSION), words()'

echo "== the installer's step: off a computer without an infrared camera"
check "no camera at all: KiteOS's own build goes, with the packages only it needed and no others; out of every place first" kf_py \
    'have("kite-howdy", "python3-opencv", "libopencv-core410", "old-kernel", "v4l-utils", orphans=("old-kernel",)); ready()
assert kf.trim() == 0
assert changed() == ["kite-signin face all off", "pam-auth-update --disable howdy", "apt-get purge -y -q kite-howdy libopencv-core410 python3-opencv"], changed()
assert open(F + "/installed").read().split() == ["old-kernel", "v4l-utils"] and not os.path.exists(kf.ETC) and not kf.installed()'
check "an ordinary camera only (the Chromebook): it goes" kf_py \
    'have("kite-howdy"); ready(); video(0, "HP TrueVision HD Camera"); video(1, "HP TrueVision HD Camera", index="1")
assert kf.trim() == 0 and not kf.installed() and changed()[-1].startswith("apt-get purge -y -q kite-howdy"), changed()'
check "an infrared camera: it stays, and nothing is touched" kf_py \
    'have("kite-howdy"); ready(); video(0, "Integrated Camera: Integrated C"); video(2, "Integrated Camera: Integrated I")
assert kf.trim() == 0 and kf.installed() and calls() == [] and open(kf.CONFIG).read() == CONFIG, calls()'
check "it stays when the hardware cannot be read, and when a camera is there whose kind cannot be told" kf_py \
    'have("kite-howdy"); ready(); shutil.rmtree(os.environ["KITE_SYS"])
assert kf.trim() == 0 and kf.installed() and calls() == [], calls()
os.makedirs(os.environ["KITE_SYS"] + "/class"); video(0, "USB Camera"); real = shutil.which; shutil.which = lambda name, *a, **k: None if name == "v4l2-ctl" else real(name, *a, **k)
assert shutil.which("v4l2-ctl") is None and kf.trim() == 0 and kf.installed() and calls() == [], calls()
video(1, "Integrated IR Camera"); assert kf.trim() == 0 and kf.installed() and calls() == []'
check "it only takes off what the stick put there: Howdy's maker's package, asked for in Settings, is left alone" kf_py \
    'have("howdy"); assert kf.trim() == 0 and kf.installed() and calls() == []
have(); assert kf.trim() == 0 and calls() == []'
check "it never fails the installer: not when apt does, not when something unexpected happens" kf_py \
    'have("kite-howdy"); ready(); put(F + "/apt-fails", "")
assert kf.trim() == 0 and kf.installed()
os.geteuid = lambda: 0
def broken(): raise RuntimeError("no such thing")
kf.trim = broken; assert kf.main(["trim"]) == 0'
check "what only it needed: apt asked twice without changing anything, the difference taken; nothing when apt cannot say" kf_py \
    'have("kite-howdy", orphans=("old-kernel", "libold1"), needed=("python3-opencv", "libgdal36", "libopencv-core410"))
assert kf.only_for("kite-howdy") == ["libgdal36", "libopencv-core410", "python3-opencv"], kf.only_for("kite-howdy")
o = "-o APT::AutoRemove::RecommendsImportant=false -o APT::AutoRemove::SuggestsImportant=false"
assert calls() == ["apt-get -s -q %s autoremove" % o, "apt-get -s -q %s purge --auto-remove kite-howdy" % o], calls()
os.environ["PATH"] = "/nonexistent"; assert kf.only_for("kite-howdy") == []'
check "Remove in Settings: KiteOS's own build with what only it needed; Howdy's maker's package as before, with the library pip built" kf_py \
    'have("kite-howdy", "python3-opencv", "libopencv-core410"); ready(); assert kf.remove() == 0
assert changed() == ["kite-signin face all off", "pam-auth-update --disable howdy", "apt-get purge -y -q kite-howdy libopencv-core410 python3-opencv"], changed()
os.remove(F + "/calls"); have("howdy", "cmake"); ready(); assert kf.remove() == 0
assert calls() == ["kite-signin face all off", "pam-auth-update --disable howdy", "apt-get purge -y howdy", "python3 -m pip uninstall -y dlib"], calls()
assert open(F + "/installed").read().split() == ["cmake"] and not os.path.exists(kf.ETC)'
check "kite-face: \"trim\" is a known word, needs root like every change, and nothing ever switches Howdy on by itself" bash -c \
    "grep -q '^  kite-face trim ' '$KF' && '$PY' '$KF' nonsense 2>&1 | grep -q 'kite-face trim' && ! grep -q -- '--enable' '$KF' && grep -q '\"pam-auth-update\", \"--disable\", \"howdy\"' '$KF' && ! grep -q 'pam\.d' '$KF' && if [ \"\$(id -u)\" != 0 ]; then '$PY' '$KF' trim 2>&1 | grep -q 'run it as root'; fi"
find "$REPO/packages" -name __pycache__ -prune -exec rm -rf {} +

echo "== the ISO and the installer"
# The installer's back end (kiteinstall), as its --dry-run lists the commands
# of a fresh install (tests/install-dry-run.py); nothing is run.
NOTED='   (a failure is only noted)'
check "the installer takes it off or sets it up in the new system, after the live packages and the drivers, before finish; never fails the install" \
    "$PY" -I "$REPO/tests/install-dry-run.py" --in-order "cleanup chroot /target sh -c 'set --; for p in live-boot*" \
        "drivers chroot /target /usr/sbin/kite-drivers trim$NOTED" \
        "signin chroot /target /usr/lib/kite/kite-face trim$NOTED" "signin chroot /target /usr/lib/kite/kite-face install$NOTED" \
        "finish chroot /target /usr/lib/kite/installer/finish-install$NOTED"
check "kite-howdy is on the ISO with the peripherals, and the tool that tells cameras apart with it" bash -c \
    "grep -qx kite-howdy '$LISTS/kite-peripherals.list.chroot' && grep -qx v4l-utils '$LISTS/kite-peripherals.list.chroot' && [ \"\$(cat '$LISTS'/*.chroot | grep -v '^#' | grep -ci 'howdy\|dlib\|opencv')\" = 1 ]"
check "build.sh builds it once, with the other KiteOS packages, before they go into the ISO" bash -c \
    "[ \"\$(grep -cE 'scripts/build-howdy.sh out/debs|^build_slow howdy scripts/build-howdy.sh ' '$REPO/build.sh')\" = 1 ] && a=\$(grep -n 'scripts/build-packages.sh' '$REPO/build.sh' | cut -d: -f1) && b=\$(grep -n 'scripts/build-howdy.sh' '$REPO/build.sh' | cut -d: -f1) && c=\$(grep -n 'cp out/debs/\*.deb live/config/packages.chroot/' '$REPO/build.sh' | cut -d: -f1) && [ \"\$a\" -lt \"\$b\" ] && [ \"\$b\" -lt \"\$c\" ]"
check "its name lets kite-update carry it like the other KiteOS packages (the release attaches kite-*.deb)" bash -c \
    "'$PY' - '$REPO/packages/kite-system/usr/bin/kite-update' <<'PYEOF'
import importlib.machinery, importlib.util, sys
sys.dont_write_bytecode = True
l = importlib.machinery.SourceFileLoader('ku', sys.argv[1]); s = importlib.util.spec_from_loader('ku', l); ku = importlib.util.module_from_spec(s); l.exec_module(ku)
m = ku.DEB.match('kite-howdy_3.0.2+kite1_' + ku.ARCH + '.deb'); assert m and m.group(1) == 'kite-howdy' and m.group(2) == '3.0.2+kite1'
rel = {'assets': [{'name': 'kite-howdy_3.0.2+kite2_' + ku.ARCH + '.deb'}]}
newer = lambda a, b: a > b
assert [p[:3] for p in ku.plan(rel, installed=lambda p: '3.0.2+kite1' if p == 'kite-howdy' else None, is_newer=newer)] == [('kite-howdy', '3.0.2+kite1', '3.0.2+kite2')]
assert ku.plan(rel, installed=lambda p: None, is_newer=newer) == []    # not put on a computer that does not have it
PYEOF"
check "Settings > Sign-in options: true for both: there from the start with a camera, the long way where it is not" bash -c \
    "'$PY' - '$KFS' <<'PYEOF'
import os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(sys.argv[1])))
from kitesettings import signin as m
a = m.face_words('Face sign-in: installed (Howdy 3.0.2, KiteOS\'s own build)\nInfrared camera: Integrated IR (/dev/video2)\nYour face: not added yet')
assert (a['installed'], a['face'], a['camera']) == (True, False, True), a
assert 'not on this computer' in m.FACE_COST and 'only where its installer finds an infrared camera' in m.FACE_COST and 'about 1 GB' in m.FACE_COST
assert 'not as secure as a password' in m.FACE_WARNING
PYEOF"

echo
echo "howdy tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]
