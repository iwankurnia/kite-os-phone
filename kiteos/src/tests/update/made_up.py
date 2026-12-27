#!/usr/bin/python3
"""kite-update with a real dpkg and apt, made-up packages and a made-up GitHub (hub.py):
a good update, every way in which one can go wrong, and one that is cut off at many
moments and finished without the internet. tests/test-update.sh starts it, in a container
that is thrown away: it breaks the packages on purpose.

  made_up.py [CUTS]      how many moments an update is cut off at (8)
"""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import hub  # noqa: E402
from hub import HUB, must, publish  # noqa: E402

TOP = os.path.realpath(__file__).rsplit("/", 3)[0]
KU = TOP + "/packages/kite-system/usr/bin/kite-update"
W = "/var/tmp/made-up"
CACHE = "/var/cache/kite-update"
PENDING = CACHE + "/pending"
KEYS = "/usr/share/kite/keys/releases"
CUTS = int(sys.argv[1]) if len(sys.argv) > 1 else 8
failed = 0
server = None


def sh(*args, **how):
    return subprocess.run(args, capture_output=True, text=True, check=False, **how)


def check(what, good, detail=""):
    global failed
    failed += not good
    print("%s %s%s" % ("PASS" if good else "FAIL", what, "" if good else ": %s" % (detail,)), flush=True)


def online(on=True):
    global server
    if on and server is None:
        server = subprocess.Popen([sys.executable, hub.__file__, "serve"])
        for _ in range(100):
            if sh("curl", "-sf", "-o", "/dev/null", "https://api.github.com/repos/%s/releases" % hub.REPO).returncode == 0 or \
                    sh(sys.executable, "-c", "import urllib.request as u; u.urlopen('https://api.github.com/repos/%s/releases')"
                       % hub.REPO).returncode == 0:
                return
            time.sleep(0.05)
        raise RuntimeError("the made-up GitHub does not answer")
    if not on and server is not None:
        server.kill()
        server.wait()
        server = None


def deb(folder, name, version, depends="", more="", files=None, postinst=""):
    root = tempfile.mkdtemp(dir=W)
    os.chmod(root, 0o755)
    for path, data in {"/usr/share/%s/v" % name: version, **{"/usr/share/%s/%d" % (name, i): version * 500 for i in range(150)},
                       **(files or {})}.items():
        os.makedirs(os.path.dirname(root + path), exist_ok=True)
        with open(root + path, "w", encoding="ascii") as f:
            f.write(data)
    os.makedirs(root + "/DEBIAN")
    with open(root + "/DEBIAN/control", "w", encoding="ascii") as f:
        f.write("Package: %s\nVersion: %s\nArchitecture: all\nInstalled-Size: 100\nMaintainer: Nobody <nobody@example.org>\n"
                "%s%sDescription: made up\n" % (name, version, "Depends: %s\n" % depends if depends else "", more))
    if postinst:
        with open(root + "/DEBIAN/postinst", "w", encoding="ascii") as f:
            f.write("#!/bin/sh\n" + postinst)
        os.chmod(root + "/DEBIAN/postinst", 0o755)
    os.makedirs(folder, exist_ok=True)
    out = "%s/%s_%s_all.deb" % (folder, name, version)
    must("dpkg-deb", "-Znone", "--root-owner-group", "-b", root, out)
    shutil.rmtree(root)
    return out


def packages(folder, n, postinst="sleep 0.1\n"):
    """KiteOS at step N: a desktop that needs the plug-ins of the same step (and the other way
    round, as kite-shell and kite-wayfire-plugins do), from step 2 on something of Debian's."""
    deb(folder, "kite-shell", "2.1.%d" % n, "kite-wayfire-plugins (>= 0.5.%d), kite-system (>= 1.5.%d)" % (n, n) + (", madeup-new" if n > 1 else ""),
        more="Provides: kite-desktop\nBreaks: kite-desktop (<< 2.0~)\nReplaces: kite-desktop (<< 2.0~)\n", postinst=postinst)
    deb(folder, "kite-wayfire-plugins", "0.5.%d" % n, more="Breaks: kite-shell (<< 2.1.%d)\n" % n, postinst=postinst)
    deb(folder, "kite-system", "1.5.%d" % n, postinst=postinst)
    deb(folder, "kite-storage", "1.3.%d" % n, "kite-shell (>= 2.1.%d)" % n, postinst=postinst)
    if n > 1:
        deb(folder, "kite-wayfire", "0.9.0+kite%d" % n, more="Provides: wayfire (= 0.9.0)\nConflicts: wayfire\nReplaces: wayfire\n")


def kites():
    rows = must("dpkg-query", "-W", "-f", "${Package} ${db:Status-Abbrev} ${Version}\n").splitlines()
    return {r.split()[0]: r.split()[2] for r in rows if r.split()[1] == "ii" and r.startswith(("kite-", "wayfire", "madeup"))}


ONE = {"kite-shell": "2.1.1", "kite-wayfire-plugins": "0.5.1", "kite-system": "1.5.1", "kite-storage": "1.3.1", "wayfire": "0.9.0"}
TWO = {"kite-shell": "2.1.2", "kite-wayfire-plugins": "0.5.2", "kite-system": "1.5.2", "kite-storage": "1.3.2",
       "kite-wayfire": "0.9.0+kite2", "madeup-new": "1"}
THREE = {"kite-shell": "2.1.3", "kite-wayfire-plugins": "0.5.3", "kite-system": "1.5.3", "kite-storage": "1.3.3",
         "kite-wayfire": "0.9.0+kite3", "madeup-new": "1"}
KITE = ("kite-shell", "kite-wayfire-plugins", "kite-system", "kite-storage")


def sound():
    return not sh("dpkg", "--audit").stdout.strip() and sh("apt-get", "check").returncode == 0


def release():
    try:
        with open("/var/lib/kite/release", encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return None


def run(*args, **env):
    done = sh(sys.executable, KU, *args, env=dict(os.environ, **env))
    return done.returncode, done.stdout + done.stderr


def debian():
    """The made-up Debian: wayfire (whose place KiteOS's takes) and madeup-new, which step 2 needs."""
    folder = HUB + "/debian"
    if not os.path.exists(folder + "/Packages"):
        deb(folder, "madeup-new", "1")
        deb(folder, "wayfire", "0.9.0")
        with open(folder + "/Packages", "w", encoding="ascii") as f:
            subprocess.run(["dpkg-scanpackages", "."], cwd=folder, stdout=f, stderr=subprocess.DEVNULL, check=True)
    for path in ("/etc/apt/sources.list.d", "/etc/apt/apt.conf.d/docker-clean"):
        shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else os.path.exists(path) and os.unlink(path)
    os.makedirs("/etc/apt/sources.list.d")
    with open("/etc/apt/sources.list", "w", encoding="ascii") as f:
        f.write("deb [trusted=yes] http://127.0.0.1/ ./\n")


def fresh(step_two=True):
    """The computer as it came: step 1 installed, the release of step 2 out, apt with its lists."""
    online(False)
    names = [r for r in must("dpkg-query", "-W", "-f", "${Package}\n").split() if r.startswith(("kite-", "wayfire", "madeup"))]
    if names:
        must("dpkg", "--purge", "--force-all", *names)
    for path in (CACHE, "/var/lib/kite", KEYS, W + "/one", "/var/cache/apt/archives"):
        if os.path.ismount(path):
            must("umount", path)
        shutil.rmtree(path, ignore_errors=True)
    os.makedirs("/var/cache/apt/archives/partial")
    for tag in os.listdir(HUB + "/releases"):
        shutil.rmtree(HUB + "/releases/" + tag)
    packages(W + "/one", 1)
    must("dpkg", "-i", HUB + "/debian/wayfire_0.9.0_all.deb", *sorted(W + "/one/" + n for n in os.listdir(W + "/one")))
    shutil.copytree(W + "/one", HUB + "/releases/v2026.12.19")
    publish("v2026.12.19")
    if step_two:
        packages(HUB + "/releases/v2026.12.20", 2)
        publish("v2026.12.20")
    online()
    must("apt-get", "update")


def nothing_changed(what, words, *args, **env):
    code, said = run(*args, **env)
    check(what, code == 1 and words in said and kites() == ONE and sound() and not os.path.exists(PENDING), (code, said, kites()))


def signed_by(*keys):
    """This computer asks for a signature; the release has those of KEYS."""
    fresh()
    os.makedirs(KEYS)
    must("openssl", "pkey", "-in", W + "/owner", "-pubout", "-out", KEYS + "/owner.pem")
    publish("v2026.12.20", keys=[W + "/" + k for k in keys])


def cut(*args, after=None, when=None):
    """Run kite-update and end everything AFTER seconds, or as soon as WHEN(). True when it was still at work."""
    child = subprocess.Popen([sys.executable, KU, *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    end = time.monotonic() + (after if after is not None else 60)
    while time.monotonic() < end and child.poll() is None and not (when and when()):
        time.sleep(0.005)
    running = child.poll() is None
    # everything at once, as far as that goes: first stopped, then ended
    for sign in (signal.SIGSTOP, signal.SIGKILL):
        for _ in range(3):
            for pid in processes(child.pid):
                try:
                    os.kill(pid, sign)
                except ProcessLookupError:
                    pass
    child.wait()
    return running


def processes(leader):
    """kite-update and what it started: its session, and apt's own one for dpkg."""
    out = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/stat" % pid, encoding="utf-8", errors="replace") as f:
                name, rest = f.read().rsplit(")", 1)
        except OSError:
            continue
        if int(rest.split()[3]) == leader or name.split("(", 1)[1] in ("dpkg", "apt-get", "http", "store") or "postinst" in name:
            out.append(int(pid))
    return out


def debians(*args, **how):
    """A package of the made-up Debian's anew, and its list."""
    deb(HUB + "/debian", *args, **how)
    with open(HUB + "/debian/Packages", "w", encoding="ascii") as f:
        subprocess.run(["dpkg-scanpackages", "."], cwd=HUB + "/debian", stdout=f, stderr=subprocess.DEVNULL, check=True)
    must("apt-get", "update")


def without(kept, name="madeup-new"):
    return {k: v for k, v in kept.items() if k != name}


def torn(*names):
    """At step 2, with NAMES half unpacked and nothing on the disk to go on with."""
    fresh()
    must(sys.executable, KU)
    shutil.rmtree(CACHE)
    with open("/var/lib/dpkg/status", encoding="utf-8") as f:
        paragraphs = f.read().split("\n\n")
    for i, p in enumerate(paragraphs):
        if p.split("\n", 1)[0].removeprefix("Package: ") in names:
            paragraphs[i] = p.replace("Status: install ok installed", "Status: install reinstreq half-installed")
    with open("/var/lib/dpkg/status", "w", encoding="utf-8") as f:
        f.write("\n\n".join(paragraphs))


def beside_debian():
    print("== going back beside a package of Debian's that cannot be set up")
    fresh()
    debians("madeup-new", "1", postinst="exit 1\n")
    code, said = run()
    check("the update brings one, and says that it did not finish", code != 0 and "did not finish" in said, (code, said))
    code, said = run("--previous")
    check("--previous goes back, and takes it off again", code == 0 and kites() == ONE and sound() and not os.path.exists(PENDING), (code, said, kites()))
    check("  so says what it did", "went back to the earlier packages" in said and "did not work" not in said, said)
    debians("madeup-new", "1")

    fresh(step_two=False)
    packages(HUB + "/releases/v2026.12.20", 2)
    os.unlink(HUB + "/releases/v2026.12.20/kite-wayfire_0.9.0+kite2_all.deb")
    publish("v2026.12.20")
    must(sys.executable, KU)
    bad = deb(W + "/mine", "madeup-bad", "1", postinst="exit 1\n")
    sh("dpkg", "-i", bad)
    code, said = run("--previous")
    check("one that somebody installed: KiteOS goes back, and it is said that the other is not in order",
          code == 0 and without(kites()) == ONE and "madeup-bad" in said and "apt-get -f install" in said and release() != "v2026.12.20", (code, said, kites()))
    check("  it is left alone", "madeup-bad" in must("dpkg-query", "-W"))
    must("dpkg", "--purge", "madeup-bad")

    fresh()
    must(sys.executable, KU)
    sh("dpkg", "-i", bad)
    code, said = run("--previous")
    check("where Debian's own cannot take its place back meanwhile, that is said", code == 1 and "kite-wayfire is still there" in said and
          {k: v for k, v in kites().items() if k in KITE} == {k: v for k, v in ONE.items() if k in KITE}, (code, said, kites()))
    must("dpkg", "--purge", "madeup-bad")
    code, said = run("--previous")
    check("  and a second time it does", code == 0 and without(kites()) == ONE and sound(), (code, said, kites()))


def no_record():
    print("== going back when nothing was kept (installed from the USB stick, or a second time)")
    fresh()
    must(sys.executable, KU)
    shutil.rmtree(CACHE)
    code, said = run("--previous")
    check("to the release before the installed one, from GitHub", code == 0 and {k: v for k, v in kites().items() if k in KITE} ==
          {k: v for k, v in ONE.items() if k in KITE} and sound() and release() == "v2026.12.19", (code, said, kites(), release()))
    shutil.rmtree(CACHE)
    code, said = run("--previous")
    check("  before the first one there is none, and it says so", code == 1 and "no KiteOS release before v2026.12.19" in said, (code, said))


def short_release():
    print("== a release that lacks one of its own files")
    fresh()
    os.unlink(HUB + "/releases/v2026.12.20/kite-wayfire-plugins_0.5.2_all.deb")
    nothing_changed("an update does not begin", "is not complete on GitHub")
    fresh()
    deb(HUB + "/releases/v2026.12.20", "kite-unheard-of", "1.0")
    deb(HUB + "/releases/v2026.12.20", "kite-storage", "1.3.2", "kite-shell (>= 2.1.2), kite-unheard-of")
    publish("v2026.12.20")
    code, said = run()
    check("one that needs a new package of the release's gets it", code == 0 and kites() == dict(TWO, **{"kite-unheard-of": "1.0"}) and sound(), (code, said, kites()))
    fresh()
    shutil.rmtree(HUB + "/releases/v2026.12.20")
    deb(HUB + "/releases/v2026.12.20", "kite-storage", "1.3.2", "kite-desktop")
    publish("v2026.12.20")
    code, said = run()
    check("one that needs what an installed one stands for goes in", code == 0 and kites()["kite-storage"] == "1.3.2" and sound(), (code, said, kites()))
    for name in ("kite-shell", "kite-storage"):
        torn(name)
        packages(HUB + "/releases/v2026.12.21", 3)
        os.unlink(HUB + "/releases/v2026.12.21/kite-wayfire-plugins_0.5.3_all.deb")
        publish("v2026.12.21")
        code, said = run("--repair")
        check("%s torn: one --repair is enough" % name, code == 0 and kites() == TWO and sound() and release() == "v2026.12.20"
              and not os.path.exists(PENDING), (code, said, kites()))
    torn("kite-storage")
    packages(HUB + "/releases/v2026.12.21", 3)
    os.unlink(HUB + "/releases/v2026.12.21/kite-storage_1.3.3_all.deb")
    publish("v2026.12.21")
    code, said = run("--repair")
    check("the file that is lacking is the torn one's: the same", code == 0 and kites() == TWO and sound(), (code, said, kites()))


def kept_back():
    print("== a package that somebody keeps back (apt-mark hold)")

    def holds(name):
        return must("dpkg-query", "-W", "-f", "${db:Status-Abbrev}", name).startswith("h")
    fresh()
    must("apt-mark", "hold", "kite-shell")
    code, said = run("--check", "--json")
    check("it is offered while nobody knows", json.loads(said)["state"] == "updates", said)
    code, said = run()
    check("what the others need is kept back: said, and nothing is changed", code == 1 and "kite-shell is kept back" in said and
          "unhold" in said and kites() == without(ONE, "kite-shell") and not os.path.exists(PENDING), (code, said, kites()))
    code, said = run("--check", "--json")
    check("  and the desktop does not offer it again", json.loads(said)["state"] == "current", said)
    must("apt-mark", "unhold", "kite-shell")
    code, said = run("--check", "--json")
    check("  until it is let go", json.loads(said)["state"] == "updates", said)
    fresh()
    must("apt-mark", "hold", "kite-storage")
    code, said = run()
    check("nothing needs it: the others go on", code == 0 and kites() == without(TWO, "kite-storage") and holds("kite-storage"), (code, said, kites()))
    code, said = run("--check", "--json")
    check("  and it is not offered", json.loads(said)["state"] == "current", said)
    fresh()
    must("apt-mark", "hold", "wayfire")
    code, said = run()
    check("Debian's own, whose place KiteOS's would take, is kept back: it stays", code == 0 and holds("wayfire") and "wayfire is kept back" in said
          and {k: v for k, v in kites().items() if k in KITE} == {k: v for k, v in TWO.items() if k in KITE}, (code, said, kites()))
    torn("kite-shell")
    must("apt-mark", "hold", "kite-storage")
    packages(HUB + "/releases/v2026.12.21", 3)
    publish("v2026.12.21")
    code, said = run("--repair")
    check("--repair of another one leaves it alone", code == 0 and sound() and holds("kite-storage") and
          kites() == without(THREE, "kite-storage") and "1.3.2" in must("dpkg-query", "-W", "kite-storage"), (code, said, kites()))
    torn("kite-storage")
    must("sed", "-i", "s/^Status: install reinstreq half-installed/Status: hold reinstreq half-installed/", "/var/lib/dpkg/status")
    packages(HUB + "/releases/v2026.12.21", 3)
    publish("v2026.12.21")
    code, said = run("--repair")
    check("torn itself, it comes back as it was", code == 0 and sound() and "1.3.2" in must("dpkg-query", "-W", "kite-storage"), (code, said, kites()))


def main():
    shutil.rmtree(W, ignore_errors=True)
    os.makedirs(W)
    hub.setup()
    debian()

    print("== a good one")
    fresh()
    code, said = run("--check", "--json")
    answer = json.loads(said)
    check("found", code == 0 and answer["state"] == "updates" and {p[0] for p in answer["packages"]} == set(KITE) | {"kite-wayfire"}, answer)
    code, said = run()
    check("installed, with what Debian has to add", code == 0 and kites() == TWO and sound(), (code, said, kites()))
    check("nothing is left waiting, and the release is noted", not os.path.exists(PENDING) and release() == "v2026.12.20", release())
    code, said = run()
    check("a second time there is nothing to do", code == 0 and "up to date" in said, said)
    online(False)
    code, said = run("--repair")
    check("--repair finds all in order, without the internet", code == 0 and "in order" in said, said)
    code, said = run("--previous")
    check("--previous goes back, without the internet", code == 0 and {k: v for k, v in kites().items() if k != "madeup-new"} == ONE and sound()
          and not os.path.exists(PENDING), (code, said, kites()))

    print("== it does not begin")
    fresh()
    with open(HUB + "/releases/v2026.12.20/kite-system_1.5.2_all.deb", "ab") as f:
        f.write(b"x")
    nothing_changed("a file is not what the list says", "checksum does not match")
    fresh()
    nothing_changed("too little room for it", "not enough room", KITE_UPDATE_CACHE="/dev/shm/kite-update")     # 64 MB, in a container
    sh("dd", "if=/dev/zero", "of=/dev/shm/full", "bs=64k")
    nothing_changed("not even for the download", "Nothing was changed", KITE_UPDATE_CACHE="/dev/shm/kite-update")
    os.unlink("/dev/shm/full")
    holder = subprocess.Popen(["flock", "/run/kite-update.lock", "sleep", "4"])
    time.sleep(0.3)
    nothing_changed("two at once: the second one leaves the first alone", "being updated already")
    code, said = run("--check")
    check("  looking is allowed meanwhile", code == 0 and "Updates in KiteOS" in said, said)
    holder.wait()
    online(False)
    nothing_changed("no network", "Could not reach")

    print("== signed")
    for name in ("owner", "other"):
        must("openssl", "genpkey", "-algorithm", "ed25519", "-out", W + "/" + name)
    signed_by()
    code, said = run()
    check("a computer that asks for a signature gets none: not signed yet, not a fault", "not signed yet" in said and kites() == ONE, (code, said))
    code, said = run("--check", "--json")
    check("  the same for the desktop's count", json.loads(said)["state"] == "building", said)
    signed_by("other")
    nothing_changed("one of somebody else", "not good")
    signed_by("owner")
    publish("v2026.12.20", said="v2026.12.19", keys=[W + "/owner"])
    nothing_changed("a good one of another release", "not good")
    publish("v2026.12.20", said="v2026.12.19\n# %s v2026.12.20" % hub.REPO, keys=[W + "/owner"])
    nothing_changed("the name of the release anywhere but in the first line", "not good")
    signed_by("owner")
    sums = HUB + "/releases/v2026.12.20/" + hub.SUMS
    with open(sums, "a", encoding="ascii") as f:
        f.write("\n")
    nothing_changed("a good one, and the list changed afterwards", "not good")
    signed_by("owner")
    with open(sums + ".sig", "ab") as f:
        f.write(b"x")
    nothing_changed("a good one with something behind it", "not good")
    os.truncate(sums + ".sig", 63)
    nothing_changed("one that is cut off", "not good")
    signed_by("other", "owner")
    code, said = run()
    check("signed with a newer key too, that this computer does not know: taken", code == 0 and kites() == TWO, said)
    signed_by("owner")
    packages(HUB + "/releases/v2026.12.21", 3)
    publish("v2026.12.21")
    code, said = run()
    check("a newer release that is not signed yet: the newest signed one is taken", code == 0 and kites() == TWO and release() == "v2026.12.20", said)

    print("== scripts/sign-release.sh, with a throw-away key and a gh that only copies")
    fresh()
    shutil.rmtree(W + "/bin", ignore_errors=True)
    os.makedirs(W + "/bin")
    with open(W + "/bin/gh", "w", encoding="ascii") as f:
        f.write("""#!/bin/sh
case $2 in
    download) cp "%s/releases/$3"/* "$7" ;;
    upload) cp "$4" "%s/releases/$3/" ;;
esac
""" % (HUB, HUB))
    os.chmod(W + "/bin/gh", 0o755)
    env = dict(os.environ, PATH=W + "/bin:" + os.environ["PATH"], KITE_KEY_PASS="pass:only a test", KEYS=KEYS)
    tool, key, here = TOP + "/scripts/sign-release.sh", W + "/release.pem", HUB + "/releases/v2026.12.20"
    os.path.exists(key) and os.unlink(key)

    def signs(*args):
        done = sh(tool, *args, env=env)
        return done.returncode, done.stdout + done.stderr
    code, said = signs("new-key", key)
    check("a key: the private half is locked and only the owner's, the public half in the package",
          code == 0 and "ENCRYPTED" in open(key, encoding="ascii").read() and os.stat(key).st_mode & 0o77 == 0 and
          len(os.listdir(KEYS)) == 1 and "PUBLIC KEY" in open(KEYS + "/" + os.listdir(KEYS)[0], encoding="ascii").read(), said)
    code, said = signs("new-key", key)
    check("  never over another one", code == 1 and "exists" in said, said)
    code, said = signs("check", here, "v2026.12.20")
    check("not signed yet", code == 1 and "is not signed" in said, said)
    code, said = signs("sign", here, "v2026.12.20", W + "/other")
    check("a key that computers do not know signs nothing", code == 1 and not os.path.exists(here + "/" + hub.SUMS + ".sig"), said)
    code, said = signs("sign", here, "v2026.12.21", key)
    check("nor does the right key the list of another release", code == 1 and "not that of" in said, said)
    code, said = signs("release", "v2026.12.20", key)
    check("a release is fetched, looked at and signed", code == 0 and "kite-shell_2.1.2_all.deb" in said, said)
    code, said = signs("check", here, "v2026.12.20")
    check("  and is good", code == 0, said)
    code, said = run()
    check("  a computer with the public half takes it", code == 0 and kites() == TWO, said)
    deb(here, "kite-more", "1")
    code, said = signs("check", here, "v2026.12.20")
    check("a package that the list does not name is noticed", code == 1 and "kite-more" in said, said)
    os.unlink(here + "/kite-more_1_all.deb")
    with open(here + "/kite-system_1.5.2_all.deb", "ab") as f:
        f.write(b"x")
    code, said = signs("sign", here, "v2026.12.20", key)
    check("a file that was changed is not signed for", code == 1 and "not what the checksum list says" in said, said)

    print("== looking at the room never installs")
    fresh()
    looked = sh(sys.executable, "-c", """if 1:
        import glob, importlib.machinery, importlib.util, sys
        loader = importlib.machinery.SourceFileLoader("ku", sys.argv[1])
        ku = importlib.util.module_from_spec(importlib.util.spec_from_loader("ku", loader)); loader.exec_module(ku)
        print(ku.room_for_debian([], glob.glob(sys.argv[2] + "/kite-w*.deb") + glob.glob(sys.argv[2] + "/kite-s*.deb")))
        print(ku.room_for_debian([], glob.glob(sys.argv[2] + "/kite-system*.deb")))""", KU, HUB + "/releases/v2026.12.20").stdout.split()
    check("with something of Debian's to add, and with nothing to ask about", len(looked) == 2 and int(looked[0]) > int(looked[1])
          and int(looked[0]) > 100000 and kites() == ONE and sound(), (looked, kites()))

    print("== a power cut")
    fresh()
    began = time.monotonic()
    code, said = run()
    whole = time.monotonic() - began
    check("one that is not cut takes %.1f s" % whole, code == 0 and kites() == TWO, said)

    def second():
        """At step 2, and step 3 is out, which needs nothing new of Debian's: apt has nothing to ask."""
        fresh()
        must(sys.executable, KU)
        packages(HUB + "/releases/v2026.12.21", 3)
        publish("v2026.12.21")
    seen = {}
    for i in range(CUTS):
        (second if i % 2 else fresh)()
        old, new, tag = (TWO, THREE, "v2026.12.21") if i % 2 else (ONE, TWO, "v2026.12.20")
        at, noted = whole * (i + 0.5) / CUTS, release()
        running = cut(after=at)
        before, clean, waiting = kites(), not sh("dpkg", "--audit").stdout.strip(), os.path.exists(PENDING + "/" + hub.SUMS)
        online(False)
        code, said = run("--finish")
        now = kites()
        # all of the new one, or, when dpkg had not begun, all of the old one
        good = code == 0 and sound() and not os.path.exists(PENDING) and (
            now == new and release() == tag or now == before == old and release() == noted)
        state = "had not begun" if before == old and clean else "between two packages" if clean and before != new else "over" if before == new else "half a package"
        seen[state] = seen.get(state, 0) + 1
        check("cut after %.2f s (%s%s): finished without the internet" % (at, state, "" if running else ", over"), good,
              (code, said, before, waiting, now, release()))
        online()
        code, said = run()
        check("  and the next update finds it so", code == 0 and kites() == new and release() == tag, (code, said, kites()))
    print("   (%s)" % ", ".join("%d %s" % (n, s) for s, n in sorted(seen.items())))

    fresh()
    must("mkdir", "-p", PENDING)
    for name in os.listdir(HUB + "/releases/v2026.12.20"):
        shutil.copy(HUB + "/releases/v2026.12.20/" + name, PENDING)
    code, said = run("--finish")
    check("one that had not begun is not begun by a start", code == 0 and kites() == ONE and not os.path.exists(PENDING), (said, kites()))

    fresh()
    must("mkdir", "-p", PENDING)
    for name in os.listdir(HUB + "/releases/v2026.12.20"):
        shutil.copy(HUB + "/releases/v2026.12.20/" + name, PENDING)
    open(PENDING + "/started", "w", encoding="ascii").close()
    online(False)
    code, said = run("--finish")
    check("cut while apt was still fetching Debian's part: nothing is half there, and that is no failure", code == 0 and kites() == ONE and sound()
          and not os.path.exists(PENDING), (code, said, kites()))

    print("== going back is cut off")
    fresh()
    must(sys.executable, KU)
    began = time.monotonic()
    must(sys.executable, KU, "--previous")
    whole = time.monotonic() - began
    for i in range(max(CUTS // 2, 3)):
        fresh()
        must(sys.executable, KU)
        online(False)
        at = whole * (i + 0.5) / max(CUTS // 2, 3)
        cut("--previous", after=at)
        before = kites()
        code, said = run("--finish")
        now = kites()
        now.pop("madeup-new", None)
        check("cut after %.2f s: finished without the internet" % at, code == 0 and sound() and not os.path.exists(PENDING) and
              now in (ONE, {k: v for k, v in TWO.items() if k != "madeup-new"}), (code, said, before, now))

    print("== a package of KiteOS's that cannot be set up")

    def stuck():
        fresh()
        packages(HUB + "/releases/v2026.12.20", 2)
        deb(HUB + "/releases/v2026.12.20", "kite-storage", "1.3.2", "kite-shell (>= 2.1.2)", postinst="exit 1\n")
        publish("v2026.12.20")
        code, said = run()
        check("the update says so", code != 0 and "did not finish" in said and not sound(), (code, said))
    stuck()
    code, said = run("--previous")
    now = {k: v for k, v in kites().items() if k != "madeup-new"}
    check("--previous goes back all the same", code == 0 and now == ONE and sound() and not os.path.exists(PENDING), (code, said, now))
    stuck()
    code, said = run("--repair")
    check("--repair cannot, while there is no better one, and says what can", code == 1 and "--previous" in said, (code, said))
    online(False)
    code, said = run("--previous")
    now = {k: v for k, v in kites().items() if k != "madeup-new"}
    check("  which it does, without the internet too", code == 0 and now == ONE and sound(), (code, said, now))
    for words, args in (("the next update", ()), ("--repair", ("--repair",))):
        stuck()
        packages(HUB + "/releases/v2026.12.21", 3)
        publish("v2026.12.21")
        code, said = run(*args)
        check("a mended release is out: %s brings it" % words, code == 0 and kites() == THREE and sound() and release() == "v2026.12.21"
              and not os.path.exists(PENDING), (code, said, kites()))

    print("== half unpacked, and nothing on the disk to go on with (an update by 2026.12.19)")

    for names in (("kite-storage",), ("kite-shell", "kite-wayfire-plugins")):
        torn(*names)
        check("%s torn" % " and ".join(names), not sound())
        code, said = run("--repair")
        check("  --repair fetches it", code == 0 and kites() == TWO and sound() and not os.path.exists(PENDING), (code, said, kites()))
    torn("kite-shell")
    online(False)
    code, said = run("--repair")
    check("  not without the internet, and nothing gets worse", code == 1 and "Could not reach" in said, (code, said))
    online()
    code, said = run("--repair")
    check("  then with it", code == 0 and kites() == TWO and sound(), (code, said))

    beside_debian()
    no_record()
    short_release()
    kept_back()

    print("== what a start does about it (kite-finish-picture)")
    shutil.rmtree(PENDING, ignore_errors=True)
    units, tool = TOP + "/packages/kite-system/usr/lib/systemd/system", TOP + "/packages/kite-system/usr/lib/kite/kite-finish-picture"
    env = dict(os.environ, KITE_UNITS=units, KITE_RUN=W + "/run")
    copy = W + "/run/kite/finish-picture"
    for n, result in enumerate(("signal", "timeout", "signal", "exit-code"), 1):
        sh("sh", tool, "begin", env=env)
        held = os.path.exists(W + "/run/systemd/system/kite-update-finish.service") and os.path.exists(W + "/run/kite/finishing-update")
        sh("sh", copy, "end", env=env)                                  # (ExecStartPost or not: twice is no more than once)
        sh("sh", copy, "end", env=dict(env, SERVICE_RESULT=result))
        check("start %d, %s: held by copies, let go of%s" % (n, result, ", and given up after the second failure" if n == 4 else ""),
              held and not os.path.exists(W + "/run/kite/finishing-update") and not os.path.exists(W + "/run/systemd/system/kite-update-finish.service")
              and os.path.exists(PENDING + "/gave-up") == (n == 4), os.listdir(W + "/run"))
    code, said = run("--repair")
    check("--repair begins the count anew", code == 0 and not os.path.exists(PENDING), said)

    print("== leftovers")
    fresh()
    must(sys.executable, KU)
    must("mkdir", "-p", PENDING)
    for name in os.listdir(HUB + "/releases/v2026.12.19"):
        shutil.copy(HUB + "/releases/v2026.12.19/" + name, PENDING)
    sh("dpkg", "--unpack", "--force-depends", deb(W + "/mine", "madeup-half", "1", "madeup-nowhere"))
    code, said = run("--finish")
    check("older ones are never put over newer packages", {k: v for k, v in kites().items() if k in TWO} == TWO, (said, kites()))
    must("dpkg", "--purge", "--force-depends", "madeup-half")

    online(False)
    shutil.rmtree(W)
    print("%d failed" % failed if failed else "update tests: all passed")
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    finally:
        online(False)
