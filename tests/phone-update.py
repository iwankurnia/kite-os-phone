#!/usr/bin/python3
"""The checks of test-phone-update.sh, which starts this in a container."""
import contextlib
import hashlib
import http.client
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error

if not os.path.exists("/.dockerenv"):
    sys.exit("not here: it breaks the packages on purpose")
T = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
KU = T + "/kiteos/src/packages/kite-system/usr/bin/kite-update"
W = "/var/tmp/phone-update"
HUB = W + "/github"                                 # releases/<tag>/<file>
PHONE = "samsung-jackpotlte"
A, B = "20261225-0900", "20261226-0900"
failed = 0


def load(fault=None):
    """kite-update, with the folder HUB as GitHub. FAULT(url, data) may change what comes, or raise."""
    loader = importlib.machinery.SourceFileLoader("ku", KU)
    ku = importlib.util.module_from_spec(importlib.util.spec_from_loader("ku", loader))
    loader.exec_module(ku)
    ku.DEB = ku.deb_names("arm64")
    ku.repo = lambda: "iwankurnia/kite-os-phone"
    ku.KEYS, ku.KITE_KERNEL = W + "/keys", W + "/kite-kernel"
    ku.LOCK_WAIT, ku.RETRY = 5, (0.1, 0.1)

    def fetch(url, binary=False):
        if url.startswith("https://api."):
            with open(HUB + "/releases.json", encoding="utf-8") as f:
                data = f.read().encode()
        else:
            with open(url, "rb") as f:
                data = f.read()
        if fault:
            data = fault(url, data)
        return data if binary else data.decode()
    ku.fetch = fetch
    ku.os.execv = lambda _prog, argv: sys.exit(ku.main(argv[2:]))       # its own second run: this one again
    return ku


if sys.argv[1:2] == ["run"]:                        # in a process of its own, to be killed; "offline": nothing comes
    def gone(_url, _data):
        raise urllib.error.URLError(ConnectionResetError("no network"))
    sys.exit(load(gone if sys.argv[2] == "offline" else None).main(sys.argv[3:]))


def sh(*args):
    return subprocess.run(args, capture_output=True, text=True, check=False)


def must(*args):
    done = sh(*args)
    if done.returncode:
        raise RuntimeError("%s: %s%s" % (" ".join(args), done.stdout, done.stderr))
    return done.stdout


def check(what, good, detail=""):
    global failed
    failed += not good
    print("%s %s%s" % ("PASS" if good else "FAIL", what, "" if good else ": %s" % (detail,)), flush=True)


def deb(folder, name, version, arch="all", depends="", files=None, postinst=""):
    root = tempfile.mkdtemp(dir=W)
    os.chmod(root, 0o755)
    for path, data in {"/usr/share/%s/v" % name: version.encode(), **(files or {})}.items():
        os.makedirs(os.path.dirname(root + path), exist_ok=True)
        with open(root + path, "wb") as f:
            f.write(data)
    os.makedirs(root + "/DEBIAN")
    with open(root + "/DEBIAN/control", "w", encoding="ascii") as f:
        f.write("Package: %s\nVersion: %s\nArchitecture: %s\nInstalled-Size: 100\nMaintainer: Nobody <nobody@example.org>\n%sDescription: made up\n"
                % (name, version, arch, "Depends: %s\n" % depends if depends else ""))
    if postinst:
        with open(root + "/DEBIAN/postinst", "w", encoding="ascii") as f:
            f.write("#!/bin/sh\n" + postinst)
        os.chmod(root + "/DEBIAN/postinst", 0o755)
    os.makedirs(folder, exist_ok=True)
    out = "%s/%s_%s_%s.deb" % (folder, name, version, arch)
    must("dpkg-deb", "-Znone", "--root-owner-group", "-b", root, out)
    shutil.rmtree(root)
    return out


def packages(folder, n, stamp, phone=PHONE, **shell):
    """What a release holds for one phone, at step N."""
    deb(folder, "kite-shell", "2.1.%d+phone1" % n, **shell)
    deb(folder, "kite-wayfire", "0.9.%d" % n, "arm64")
    deb(folder, "kite-device-phone", "0.1.%d" % n)
    deb(folder, "kite-device-" + phone, "0.1.%d" % n)
    kernel = "kite-kernel-%s-%s" % (phone, stamp)
    deb(folder, kernel, "7.3.%d" % n, "arm64", files={"/usr/lib/modules/7.3.%d/modules.dep" % n: b""})
    deb(folder, "kite-boot-" + phone, "7.3.%d" % n, "arm64", kernel, {"/usr/lib/kite/boot/boot.img": b"kernel %d" % n})


tags = {}


def publish(tag, key=None, said=None, **how):
    """Whatever is in the release's folder, with its checksums; with KEY signed, with several by each of them."""
    folder = "%s/%s" % (HUB, tag)
    names = sorted(n for n in os.listdir(folder) if n.endswith(".deb"))
    text = "# iwankurnia/kite-os-phone %s\n" % (said or tag)
    for name in names:
        with open(folder + "/" + name, "rb") as f:
            text += "%s  %s\n" % (hashlib.sha256(f.read()).hexdigest(), name)
    with open(folder + "/kite-packages.sha256", "w", encoding="ascii") as f:
        f.write(text)
    names.append("kite-packages.sha256")
    if key:
        with open(folder + "/kite-packages.sha256.sig", "wb") as f:
            for one in [key] if isinstance(key, str) else key:
                must("openssl", "pkeyutl", "-sign", "-inkey", one, "-rawin", "-in", folder + "/kite-packages.sha256", "-out", W + "/one.sig")
                with open(W + "/one.sig", "rb") as sig:
                    f.write(sig.read())
        names.append("kite-packages.sha256.sig")
    tags[tag] = {"tag_name": tag, "draft": False, "prerelease": False, **how,
                 "assets": [{"name": n, "browser_download_url": folder + "/" + n} for n in names]}
    with open(HUB + "/releases.json", "w", encoding="utf-8") as f:
        json.dump(list(tags.values()), f)


def have():
    rows = must("dpkg-query", "-W", "-f", "${Package} ${db:Status-Abbrev} ${Version}\n", "kite-*").splitlines()
    return {r.split()[0]: r.split()[2] for r in rows if r.split()[1] == "ii"}


def run(*args, fault=None):
    ku, out = load(fault), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = ku.main(list(args))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue()


def fresh():
    """The phone as it came: everything at step 1, the release of step 2 out."""
    must("dpkg", "--configure", "-a")
    left = [r.split()[0] for r in must("dpkg-query", "-W", "-f", "${Package}\n").splitlines() if r.startswith("kite-")]
    if left:
        must("dpkg", "--purge", "--force-depends", *left)
    for path in ("/var/cache/kite-update", "/var/lib/kite"):
        if os.path.ismount(path):
            must("umount", path)
        shutil.rmtree(path, ignore_errors=True)
    for path in (HUB, W + "/one", W + "/keys"):
        shutil.rmtree(path, ignore_errors=True)
    tags.clear()
    packages(W + "/one", 1, A)
    must("dpkg", "-i", *sorted(W + "/one/" + n for n in os.listdir(W + "/one")))
    shutil.copytree(W + "/one", HUB + "/v2026.12.19")    # what it came with is a release, too
    publish("v2026.12.19")
    packages(HUB + "/v2026.12.20", 2, B)
    publish("v2026.12.20")


ONE = {"kite-shell": "2.1.1+phone1", "kite-wayfire": "0.9.1", "kite-device-phone": "0.1.1", "kite-device-" + PHONE: "0.1.1",
       "kite-boot-" + PHONE: "7.3.1", "kite-kernel-%s-%s" % (PHONE, A): "7.3.1"}
TWO = {"kite-shell": "2.1.2+phone1", "kite-wayfire": "0.9.2", "kite-device-phone": "0.1.2", "kite-device-" + PHONE: "0.1.2",
       "kite-boot-" + PHONE: "7.3.2", "kite-kernel-%s-%s" % (PHONE, A): "7.3.1", "kite-kernel-%s-%s" % (PHONE, B): "7.3.2"}
PENDING = "/var/cache/kite-update/pending"


def sound():
    return not sh("dpkg", "--audit").stdout.strip()


shutil.rmtree(W, ignore_errors=True)
os.makedirs(HUB)
# the made-up packages are for the phone's processor, whatever this runs on
if must("dpkg", "--print-architecture").strip() != "arm64":
    must("dpkg", "--add-architecture", "arm64")

print("== a good one")
fresh()
code, said = run("--check", "--json")
answer = json.loads(said)
check("the phone's packages are found, and the modules of the new kernel", code == 0 and answer["state"] == "updates" and
      {p[0] for p in answer["packages"]} == set(TWO) - {"kite-kernel-%s-%s" % (PHONE, A)}, answer)
code, said = run()
check("installed", code == 0 and have() == TWO, (code, said, have()))
check("the modules of the kernel that runs are still there", os.path.exists("/usr/lib/modules/7.3.1/modules.dep"))
check("nothing is left waiting, and the release is noted", not os.path.exists(PENDING) and
      open("/var/lib/kite/release", encoding="ascii").read().strip() == "v2026.12.20")
check("the phone's word for what comes next", "Restart the phone" in said, said)
code, said = run()
check("a second time there is nothing to do", code == 0 and "up to date" in said, said)
code, said = run("--previous", fault=lambda *_: 1 / 0)
check("--previous goes back, without the internet", code == 0 and have() == dict(TWO, **{k: v for k, v in ONE.items() if "kernel" not in k}),
      (code, said, have()))
with open(W + "/kite-kernel", "w", encoding="ascii") as f:
    f.write('#!/bin/sh\ncase $1 in unused) echo kite-kernel-%s-%s ;; --json) echo \'{"state": "ready"}\' ;; esac\n' % (PHONE, A))
os.chmod(W + "/kite-kernel", 0o755)
fresh()
code, said = run()
check("modules that no kernel needs any more go, and a new kernel is spoken of", code == 0 and
      have() == {k: v for k, v in TWO.items() if not k.endswith(A)} and "A new kernel is on the phone" in said, (said, have()))
with open(W + "/kite-kernel", "w", encoding="ascii") as f:
    f.write("#!/bin/sh\n[ $1 != unused ] || echo kite-shell\n")
fresh()
code, said = run()
check("nothing else goes, whatever that says", code == 0 and have() == TWO, (said, have()))
os.unlink(W + "/kite-kernel")

print("== a release that is not for this phone, or older")
fresh()
packages(HUB + "/v2026.12.21", 3, "20261227-0900", phone="nokia-n9")
publish("v2026.12.21")
code, said = run()
check("one for another phone is passed over: the newest for this one comes", code == 0 and have() == TWO, (said, have()))
fresh()
packages(HUB + "/v2026.12.22", 3, "20261227-0900", phone="nokia-n9")
packages(HUB + "/v2026.12.22", 3, "20261227-0901")
publish("v2026.12.22")
code, said = run()
check("one for several: only this phone's packages", code == 0 and not [p for p in have() if "nokia" in p] and
      have()["kite-boot-" + PHONE] == "7.3.3", (said, have()))
fresh()
packages(HUB + "/v2027.1.1", 0, "20261224-0900")
publish("v2027.1.1")
code, said = run()
check("older packages in a newer release: none is taken", code == 0 and have() == ONE and "up to date" in said, (said, have()))
fresh()
packages(HUB + "/v2027.1.2", 3, "20261227-0900")
publish("v2027.1.2", draft=True)
packages(HUB + "/v2027.1.3", 3, "20261227-0900")
publish("v2027.1.3", prerelease=True)
code, said = run()
check("drafts and trial releases are not offered", have() == TWO, (said, have()))

print("== a download that is not what it should be")


def nothing_changed(what, words, **how):
    code, said = run(**how)
    check(what, code == 1 and words in said and have() == ONE and sound() and not os.path.exists(PENDING), (code, said, have()))


fresh()
nothing_changed("one byte is another", "checksum does not match",
                fault=lambda url, d: d[:-1] + b"x" if "kite-boot" in url else d)
nothing_changed("a part is missing", "checksum does not match", fault=lambda url, d: d[:len(d) // 2] if "kite-device-phone" in url else d)


def cut(url, data):
    if "kite-wayfire" in url:
        raise http.client.IncompleteRead(data[:99], len(data))
    return data


nothing_changed("the connection breaks off", "Could not reach the KiteOS releases", fault=cut)
times = []


def once(url, data):
    times.append(url)
    return cut(url, data) if times.count(url) < 3 else data


code, said = run(fault=once)
check("it breaks off twice, and then does not", code == 0 and have() == TWO, (code, said))
fresh()
nothing_changed("the checksum list knows nothing of a file", "checksum does not match",
                fault=lambda url, d: b"\n".join(r for r in d.split(b"\n") if b"kite-boot" not in r) if url.endswith("sha256") else d)


def early(_url, _data):
    e = ssl.SSLCertVerificationError("certificate is not yet valid")
    e.verify_code = 9
    raise urllib.error.URLError(e)


code, said = run(fault=early)
check("a wrong clock is said to be one", code == 1 and "clock says" in said and time.strftime("%Y") in said, said)

print("== signed")
must("openssl", "genpkey", "-algorithm", "ed25519", "-out", W + "/key")
must("openssl", "genpkey", "-algorithm", "ed25519", "-out", W + "/other")
fresh()
os.makedirs(W + "/keys")
must("openssl", "pkey", "-in", W + "/key", "-pubout", "-out", W + "/keys/owner.pem")
code, said = run()
check("a phone that asks for a signature gets none", "is not signed yet" in said and have() == ONE and sound() and not os.path.exists(PENDING), said)
code, said = run("--check", "--json")
check("... and App Centre offers nothing", code == 0 and json.loads(said)["state"] == "building", said)
publish("v2026.12.20", key=W + "/other")
nothing_changed("one of somebody else", "not good")
publish("v2026.12.20", key=W + "/key", said="v2026.12.19")
nothing_changed("a good one of another release", "not good")
publish("v2026.12.20", key=W + "/key")
nothing_changed("a good one, and the list changed afterwards", "not good", fault=lambda url, d: d + b"\n" if url.endswith("sha256") else d)
nothing_changed("a signature that is cut off", "not good", fault=lambda url, d: d[:63] if url.endswith(".sig") else d)
nothing_changed("a good one with something behind it", "not good", fault=lambda url, d: d + b"x" if url.endswith(".sig") else d)
# The files of an older release, whose list was signed once, put up as the newest: old packages with holes, or none for ever
for name in os.listdir(HUB + "/v2026.12.19"):
    os.makedirs(HUB + "/v2026.12.30", exist_ok=True)
    shutil.copy(HUB + "/v2026.12.19/" + name, HUB + "/v2026.12.30/" + name)
packages(HUB + "/v2026.12.30", 3, "20261227-0900")
publish("v2026.12.30", key=W + "/key", said="v2026.12.19")
nothing_changed("an old list, once good, for a newer release", "not good")
del tags["v2026.12.30"]
publish("v2026.12.20", key=(W + "/other", W + "/key"))
nothing_changed("two signatures, over another list", "not good", fault=lambda url, d: d + b"\n" if url.endswith("sha256") else d)
code, said = run()
check("signed with a newer key too, that this phone does not know", code == 0 and have() == TWO, said)
fresh()
os.makedirs(W + "/keys")
must("openssl", "pkey", "-in", W + "/key", "-pubout", "-out", W + "/keys/owner.pem")
publish("v2026.12.20", key=W + "/key")
code, said = run()
check("a good one", code == 0 and have() == TWO, said)
real = sorted(os.listdir(T + "/packages/kite-device-phone/usr/share/kite/keys/releases"))
check("phones have a key from the first image on", bool(real) and all(
    "ED25519 Public-Key" in must("openssl", "pkey", "-pubin", "-noout", "-text", "-in", T + "/packages/kite-device-phone/usr/share/kite/keys/releases/" + k)
    for k in real), real)

fresh()
os.makedirs(W + "/keys")
must("openssl", "pkey", "-in", W + "/key", "-pubout", "-out", W + "/keys/owner.pem")
publish("v2026.12.20", key=W + "/key", said="v2026.12.19\n# iwankurnia/kite-os-phone v2026.12.20")
nothing_changed("the name of the release anywhere but in the first line", "not good")

print("== dpkg's own notes")
fresh()
check("none are left after an installation: the phone's start does not take it for one that was cut off", os.listdir("/var/lib/dpkg/updates") == [],
      os.listdir("/var/lib/dpkg/updates"))
root = deb(W + "/slow", "kite-slow", "1", postinst="kill -9 $PPID\n")
sh("dpkg", "-i", root)
check("there are some when dpkg is cut off", os.listdir("/var/lib/dpkg/updates") != [])
sh("dpkg", "--purge", "--force-all", "kite-slow")

print("== two at once")
fresh()
must("mkdir", "-p", PENDING)
open(PENDING + "/somebody's", "w", encoding="ascii").close()
holder = subprocess.Popen(["flock", "/run/kite-update.lock", "sleep", "3"])
time.sleep(0.5)
code, said = run()
check("the second one leaves the first alone", code == 1 and "being updated already" in said and have() == ONE and os.path.exists(PENDING + "/somebody's"), (code, said))
code, said = run("--check")
check("looking is allowed meanwhile", code == 0 and "Updates in KiteOS" in said, said)
holder.wait()
code, said = run()
check("afterwards it goes", code == 0 and have() == TWO, said)

print("== a full disk")
fresh()
os.makedirs("/var/cache/kite-update")
must("mount", "-t", "tmpfs", "-o", "size=20m", "none", "/var/cache/kite-update")
nothing_changed("too little room for the installation", "not enough room")
must("mount", "-o", "remount,size=100k", "/var/cache/kite-update")
nothing_changed("not even for the download", "Nothing was changed")
must("umount", "/var/cache/kite-update")

print("== it would take a package away")
fresh()
packages(HUB + "/v2026.12.23", 3, "20261227-0900")
must("dpkg", "-i", deb(W + "/mine", "my-app", "1"))
control = deb(HUB + "/v2026.12.23", "kite-wayfire", "0.9.3", "arm64")
root = tempfile.mkdtemp(dir=W)
must("dpkg-deb", "-R", control, root)
with open(root + "/DEBIAN/control", "a", encoding="ascii") as f:
    f.write("Conflicts: my-app\n")
must("dpkg-deb", "-Znone", "-b", root, control)
publish("v2026.12.23")
code, said = run()
check("then it does not install, and says which", code == 1 and "my-app" in said and have() == ONE, (code, said, have()))
must("dpkg", "--purge", "my-app")

print("== a power cut")


def cut_off(*args, when):
    """Run it in a process of its own and end everything the moment WHEN is there."""
    child = subprocess.Popen([sys.executable, "-B", os.path.realpath(__file__), "run", "online", *args],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(600):
        if when() or child.poll() is not None:
            break
        time.sleep(0.05)
    seen = when()
    for _ in range(3):
        sh("pkill", "-9", "-f", "phone-update.py run")
        sh("pkill", "-9", "-x", "apt-get")
        sh("pkill", "-9", "-x", "dpkg")
        sh("pkill", "-9", "-f", "kite-.*postinst")
    child.wait()
    return seen


fresh()
packages(HUB + "/v2026.12.20", 2, B, postinst="touch /run/began; [ -e /run/quick ] || sleep 60\n")
publish("v2026.12.20")
check("cut while a package is set up", cut_off(when=lambda: os.path.exists("/run/began")) and not sound())
open("/run/quick", "w", encoding="ascii").close()
done = sh(sys.executable, "-B", os.path.realpath(__file__), "run", "offline", "--repair")
check("  Repair updates finishes it, without the internet", done.returncode == 0 and sound(), done.stdout + done.stderr)
code, said = run()
check("  the next update does the rest", code == 0 and have() == TWO, (said, have()))

fresh()
os.makedirs(PENDING)
for name in os.listdir(HUB + "/v2026.12.20"):
    shutil.copy(HUB + "/v2026.12.20/" + name, PENDING)
sh("dpkg", "--unpack", "--force-depends", "%s/kite-boot-%s_7.3.2_arm64.deb" % (PENDING, PHONE))
check("cut between a kernel's file and its modules, which no apt source has", not sound())
done = sh(sys.executable, "-B", os.path.realpath(__file__), "run", "offline", "--repair")
check("  finished from what had been fetched, without the internet", done.returncode == 0 and have() == TWO, (done.stdout + done.stderr, have()))
check("  and nothing is left of it", not os.path.exists(PENDING))

fresh()
os.makedirs(PENDING)
for name in os.listdir(HUB + "/v2026.12.20"):
    shutil.copy(HUB + "/v2026.12.20/" + name, PENDING)
with open(PENDING + "/go.json", "w", encoding="ascii") as f:
    f.write('{"release": "v2026.12.20"}')
open(PENDING + "/started", "w", encoding="ascii").close()
sh("dpkg", "--unpack", "--force-depends", "%s/kite-boot-%s_7.3.2_arm64.deb" % (PENDING, PHONE))
done = sh(sys.executable, "-B", os.path.realpath(__file__), "run", "offline", "--finish")
check("  the same by the phone itself, at its next start", done.returncode == 0 and have() == TWO and not os.path.exists(PENDING) and
      open("/var/lib/kite/release", encoding="ascii").read() == "v2026.12.20\n", (done.stdout + done.stderr, have()))
fresh()
os.makedirs(PENDING)
for name in os.listdir(HUB + "/v2026.12.20"):
    shutil.copy(HUB + "/v2026.12.20/" + name, PENDING)
with open(PENDING + "/go.json", "w", encoding="ascii") as f:
    f.write('{"release": "v2026.12.20"}')
open(PENDING + "/started", "w", encoding="ascii").close()
must("dpkg", "-i", PENDING + "/kite-wayfire_0.9.2_arm64.deb")
check("cut between two packages: dpkg finds nothing wrong", sound() and have() != TWO)
done = sh(sys.executable, "-B", os.path.realpath(__file__), "run", "offline", "--finish")
check("  the rest is installed all the same", done.returncode == 0 and have() == TWO and not os.path.exists(PENDING) and
      open("/var/lib/kite/release", encoding="ascii").read() == "v2026.12.20\n", (done.stdout + done.stderr, have()))
fresh()
os.makedirs(PENDING)
for name in os.listdir(HUB + "/v2026.12.20"):
    shutil.copy(HUB + "/v2026.12.20/" + name, PENDING)
done = sh(sys.executable, "-B", os.path.realpath(__file__), "run", "offline", "--finish")
check("  one that had not begun is not begun by a start", done.returncode == 0 and have() == ONE and not os.path.exists(PENDING), (done.stdout, have()))
must("dpkg", "-i", *sorted(HUB + "/v2026.12.20/" + n for n in os.listdir(HUB + "/v2026.12.20") if n.endswith(".deb")))
os.makedirs(PENDING)
for name in os.listdir(W + "/one"):
    shutil.copy(W + "/one/" + name, PENDING)
with open(PENDING + "/kite-packages.sha256", "w", encoding="ascii") as f:
    f.write(must("sh", "-c", "cd %s && sha256sum *.deb" % PENDING))
sh("dpkg", "--unpack", "--force-depends", deb(W + "/mine", "kite-half", "1", depends="kite-nowhere"))
sh(sys.executable, "-B", os.path.realpath(__file__), "run", "offline", "--finish")
check("  older leftovers are never put over newer packages", {k: v for k, v in have().items() if k in TWO} == TWO, have())
must("dpkg", "--purge", "--force-depends", "kite-half")

fresh()
os.makedirs(PENDING)
for name in os.listdir(HUB + "/v2026.12.20"):
    shutil.copy(HUB + "/v2026.12.20/" + name, PENDING)
with open("%s/kite-boot-%s_7.3.2_arm64.deb" % (PENDING, PHONE), "r+b") as f:
    f.write(b"damaged")
code, said = run()
check("damaged leftovers of a former try are not used: it fetches again", code == 0 and have() == TWO, (said, have()))

print("%d failed" % failed if failed else "all good")
sys.exit(1 if failed else 0)
