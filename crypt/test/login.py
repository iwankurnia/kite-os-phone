#!/usr/bin/python3
"""Run by login.sh as root. The parts of an ordinary program run as sam."""
import os
import pwd
import socket
import subprocess
import sys
import time

sys.path[:0] = ["/usr/lib/kite/shell", "/usr/lib/kite/mobile"]
os.environ["KITE_MOBILE"] = "1"
from kitelock import pamconv  # noqa: E402

PIN, SECOND, THIRD = "204118", "951327", "a much longer password"
bad = []


def note(what, good, more=""):
    print("%s  %s %s" % ("ok  " if good else "FAIL", what, more), flush=True)
    if not good:
        bad.append(what)


def tool(*args, secret=""):
    return subprocess.run(["/usr/sbin/kite-crypt", *args], input=secret, capture_output=True, text=True)


def pam(service, secret):
    said, began = [], time.monotonic()
    ok, code = pamconv.authenticate(service, "sam", lambda kind, text: said.append(text), lambda *_a: secret)
    return ok, code, " ".join(said), time.monotonic() - began


def as_sam(work):
    """WORK() in a process of sam's; its answer comes back through repr"""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            who = pwd.getpwnam("sam")
            os.initgroups("sam", who.pw_gid)
            os.setgid(who.pw_gid)
            os.setuid(who.pw_uid)
            os.environ.update(HOME=who.pw_dir, USER="sam", LOGNAME="sam")
            os.write(w, repr(work()).encode())
        except BaseException as e:      # noqa: BLE001
            os.write(w, repr(e).encode())
        os._exit(0)
    os.close(w)
    with os.fdopen(r) as f:
        text = f.read()
    os.waitpid(pid, 0)
    try:
        return eval(text, {})           # noqa: S307 - our own repr
    except Exception:                   # noqa: BLE001
        return text


def ask(*lines):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect("/run/kite-crypt/socket")
        s.sendall(("\n".join(lines) + "\n").encode())
        s.shutdown(socket.SHUT_WR)
        out = b""
        while True:
            some = s.recv(4096)
            if not some:
                return out.decode().split("\n")[:-1]
            out += some


def at_once():
    import threading
    said = []
    all_ = [threading.Thread(target=lambda i=i: said.append(ask("check", "sam", "%06d" % i)[0])) for i in range(10)]
    for one in all_:
        one.start()
    for one in all_:
        one.join()
    return said


def restart():
    """The keys go and the waiting home comes, as over a restart"""
    tool("lock")
    for uid in ("1000", "1002"):
        subprocess.run(["umount", "-l", "/run/kite-crypt/came/" + uid], capture_output=True)
    subprocess.run(["sh", "-c", "rm -rf /run/kite-crypt/private /run/kite-crypt/came"], check=True)
    return tool("boot").returncode


def no_waiting():
    for name in ("sam", "sam.root"):
        with open("/var/lib/kite/tries/" + name, "w") as f:
            f.write("0 0\n")
    subprocess.run("rm -f /run/kite-crypt/private/*.root", shell=True, check=True)


def shadow():
    with open("/etc/shadow") as f:
        return next(line.split(":")[1] for line in f if line.startswith("sam:"))


# (not "other": libpam reads that file twice, and so everything in it runs twice)
with open("/etc/pam.d/kite-test-root", "w") as f_:
    f_.write("@include common-auth\n@include common-account\n")

# --------------------------------------------- the first start makes the account --
subprocess.run(["useradd", "--create-home", "--uid", "1000", "sam"], check=True)
subprocess.run(["useradd", "--create-home", "--uid", "1001", "ann"], check=True)
subprocess.run(["chpasswd"], input="ann:602215\n", text=True, check=True)
r = tool("create", "sam", secret=PIN)
note("the home is encrypted", r.returncode == 0 and "encrypted=yes" in tool("status", "sam").stdout, r.stderr)
note("no hash of the PIN in /etc/shadow", shadow() == "*", shadow())
with open("/etc/shadow-") as f:
    note("nor in its backup", not [x for x in f if x.startswith("sam:") and "$" in x])
began = time.monotonic()
r = tool("recovery", "sam", secret=PIN)
key = r.stdout.strip()
print("      one try takes %.2f s on this machine" % (time.monotonic() - began))
note("the recovery key", len(key) == 39)

# --------------------------------------------------------------- signed in --
note("root's programs: the right PIN", pam("kite-test-root", PIN)[0])
note("and a wrong one", not pam("kite-test-root", "000000")[0])
no_waiting()
ok, code, said, took = as_sam(lambda: pam("kite-lock", PIN))
note("the lock screen, as sam: the right PIN", ok, "%s %s" % (code, said))
note("in less than a second", took < 1, "%.2f s" % took)
note("a wrong one", not as_sam(lambda: pam("kite-lock", "000000"))[0])
no_waiting()
note("somebody whose home is not encrypted signs in as before", pamconv.authenticate("kite-test-root", "ann", None, lambda *_a: "602215")[0] and
     not pamconv.authenticate("kite-test-root", "ann", None, lambda *_a: "602216")[0])
no_waiting()
subprocess.run(["sh", "-c", "echo 'sam ALL=(ALL) ALL' > /etc/sudoers.d/sam; chmod 440 /etc/sudoers.d/sam"], check=True)
counted = open("/var/lib/kite/tries/ann.root").read()
for _ in range(7):
    as_ann = (os.setresuid(1001, 1001, 0), ask("check", "ann", "602215"), os.setresuid(0, 0, 0))[1]
note("for whom nothing is encrypted nothing is counted", as_ann == ["plain"] and open("/var/lib/kite/tries/ann.root").read() == counted, as_ann)
note("sudo", as_sam(lambda: subprocess.run(["sudo", "-S", "-p", "", "id", "-u"], input=PIN + "\n", capture_output=True, text=True).stdout) == "0\n")



def past_everybody(name, secrets):
    """pam_unix's own helper, asked by the person's program without PAM"""
    who = pwd.getpwnam(name)
    return [subprocess.run(["setpriv", "--reuid=%d" % who.pw_uid, "--regid=%d" % who.pw_gid, "--clear-groups", "/usr/sbin/unix_chkpwd", name, "nullok"],
                           input=s + "\0", capture_output=True, text=True).returncode for s in secrets]


answers = past_everybody("ann", ["%06d" % i for i in range(8)] + ["602215"])
note("known: without encryption a program tries PINs with nobody counting", 0 not in answers[:8] and answers[8] == 0, answers)
answers = past_everybody("sam", [PIN])
note("with it that way knows nothing", answers != [0], answers)

# ------------------------------------------- what the keyring is given --
KEEP = """#!/usr/bin/python3
import sys
open("/tmp/token", "w").write(sys.stdin.read().rstrip("\\0"))
"""


def token(secret):
    pam("kite-test-keyring", secret)
    with open("/tmp/token") as f:
        return f.read()


with open("/usr/local/bin/keep-token", "w") as f:
    f.write(KEEP)
os.chmod("/usr/local/bin/keep-token", 0o755)
with open("/etc/pam.d/kite-test-keyring", "w") as f:
    f.write("@include common-auth\nauth optional pam_exec.so expose_authtok quiet /usr/local/bin/keep-token\n@include common-account\n")
ring = token(PIN)
note("the login keyring gets a password of its own, not the PIN", len(ring) == 64 and PIN not in ring, len(ring))

# ------------------------------------------------- questions without PAM --
note("status is told to everybody", ask("status", "sam")[:3] == ["ok", "encrypted=yes", "open=yes"])
note("the recovery key for sam and the PIN", as_sam(lambda: ask("recovery", "sam", PIN)) == ["ok", key])
note("not for somebody else, with the PIN", (os.setresuid(1001, 1001, 0), ask("recovery", "sam", PIN), os.setresuid(0, 0, 0))[1] == ["failed"])
no_waiting()
answers = as_sam(lambda: [ask("check", "sam", "%06d" % i)[0] for i in range(7)])
note("a program of sam's that guesses past PAM has to wait as well", answers == ["wrong"] * 5 + ["wait"] * 2, answers)
no_waiting()
note("ten at once have no more tries than one after the other", sorted(as_sam(at_once))[:6] == ["wait"] * 5 + ["wrong"], "")
note("also with the right one", as_sam(lambda: ask("check", "sam", PIN)) == ["wait"])
as_sam(lambda: open("/var/lib/kite/tries/sam.root", "w").write("0 0\n"))
note("and cannot set that back", not open("/var/lib/kite/tries/sam.root").read().startswith("0"))
no_waiting()
for junk in (b"", b"\n\n\n", b"check\nsam\n" + b"9" * 5000 + b"\n", b"\0" * 100, b"recover\nsam\n\n\n", b"status\n../../etc\n"):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect("/run/kite-crypt/socket")
        s.sendall(junk)
        s.shutdown(socket.SHUT_WR)
        said = s.recv(200)
    if not said or said.startswith(b"ok") and not junk.startswith(b"status"):
        note("nonsense is refused", False, "%r: %r" % (junk[:20], said))
no_waiting()

# ----------------------------------------------- Settings changes the PIN --
from kitesettings import password  # noqa: E402

for old, new, wanted in ((PIN, SECOND, True), (SECOND, "12345", False), (SECOND, SECOND, False), ("111111", PIN, False),
                         (SECOND, THIRD, True), (THIRD, SECOND, True)):
    ok, why = as_sam(lambda o=old, n=new: password.change(o, n))
    note("%s to %s: %s" % (old, new, "yes" if wanted else "no"), ok == wanted, why)
no_waiting()
answers = [as_sam(lambda i=i: password.change("%06d" % i, "771177"))[1] for i in range(6)]
note("passwd is no way round the waits", "Too many" in answers[5] and "Too many" not in answers[4], answers[4:])
note("not even with the right one", not as_sam(lambda: password.change(SECOND, "771177"))[0])
no_waiting()


def without_files():
    """passwd with a caller who forbids it to write files"""
    import resource
    import signal
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    return [password.change("%06d" % i, "771177")[1] for i in range(6)]


answers = as_sam(without_files)
note("nor for somebody who takes its files away", "Too many" in answers[5], answers[4:])
no_waiting()


# ---------------------------- a caller who freezes the control group they are in --
def frozen():
    """su in a group of our own, which stands still as soon as kite-crypt works; -> where kite-crypt was then"""
    group = "/sys/fs/cgroup/kite-test"
    os.makedirs(group, exist_ok=True)
    child = subprocess.Popen(["sh", "-c", "echo 0 > %s/cgroup.procs; exec setpriv --reuid=1000 --regid=1000 --clear-groups su sam -c true" % group],
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)
    child.stdin.write("000000\n")
    child.stdin.close()
    end, found = time.monotonic() + 20, None
    while found is None and time.monotonic() < end:
        for pid in subprocess.run(["pgrep", "-x", "kite-crypt"], capture_output=True, text=True).stdout.split():
            try:
                with open("/proc/%s/cgroup" % pid) as one, open("/proc/%s/cmdline" % pid) as two, open("/proc/%s/stat" % pid) as three:
                    # past its first steps: it holds the lock, or waits for the PIN
                    if "auth" in two.read() and int(three.read().rsplit(")", 1)[1].split()[11]) > 0:
                        found = one.read().strip()
            except OSError:
                pass
    with open(group + "/cgroup.freeze", "w") as f:
        f.write("1")
    began = time.monotonic()
    ok = as_sam(lambda: pam("kite-lock", SECOND))[0]
    took = time.monotonic() - began
    with open(group + "/cgroup.freeze", "w") as f:
        f.write("0")
    child.wait()
    return found, ok, took


if os.path.exists("/sys/fs/cgroup/cgroup.procs") and os.access("/sys/fs/cgroup", os.W_OK):
    restart()                       # then checking a PIN takes a second and more: time enough to freeze it
    where, ok, took = frozen()
    note("a caller cannot freeze kite-crypt together with itself", where is not None and "kite-test" not in where and ok and took < 20,
         "%s, unlocked %s after %.1f s" % (where, ok, took))
    no_waiting()
else:
    note("(no control groups here: freezing was not tried)", os.environ.get("CI") is None)
for _ in range(6):
    subprocess.run(["setpriv", "--reuid=1001", "--regid=1001", "--clear-groups", "su", "sam", "-c", "true"], input="000000\n",
                   capture_output=True, text=True)
note("another account's guesses do not shut sam out", pam("kite-test-root", SECOND)[0], os.listdir("/var/lib/kite/tries"))
note("but are counted", any(".by-1001" in name for name in os.listdir("/var/lib/kite/tries")))
no_waiting()
note("still no hash anywhere", shadow() == "*")
note("the keyring's password is the same with another PIN", token(SECOND) == ring)
no_waiting()
note("the new one is the one", pam("kite-test-root", SECOND)[0] and not pam("kite-test-root", PIN)[0])
no_waiting()
r = subprocess.run(["chpasswd"], input="sam:777123\n", capture_output=True, text=True)
note("root cannot set one without the old one", r.returncode != 0 and shadow() == "*", r.stderr.strip()[-100:])
note("ann's goes the usual way", subprocess.run(["chpasswd"], input="ann:314159\n", text=True).returncode == 0 and
     pamconv.authenticate("kite-test-root", "ann", None, lambda *_a: "314159")[0])

# ------------------------------------------ a first try that went wrong --
subprocess.run(["useradd", "--create-home", "--uid", "1002", "eve"], check=True)
subprocess.run(["chpasswd"], input="eve:602215\n", text=True, check=True)
r = tool("create", "eve", secret="602215")
found = [line for name in ("/etc/shadow", "/etc/shadow-") for line in open(name) if line.startswith("eve:") and "$" in line]
note("a hash that was there is gone, from the backup too", r.returncode == 0 and not found, found)
note("the others' passwords stand there as before", pamconv.authenticate("kite-test-root", "ann", None, lambda *_a: "314159")[0])
# ---------------------------------------------------- the account is renamed --
subprocess.run(["usermod", "--login", "eva", "eve"], check=True)
note("a renamed account finds its key files", tool("auth", "eva", secret="602215").returncode == 0)
note("which nobody can take away under the old name", tool("forget", "eve").returncode == 4 and tool("auth", "eva", secret="602215").returncode == 0)
restart()
note("and which have the new name after a restart", sorted(os.listdir("/var/lib/kite/crypt.second")) == ["eva.key", "sam.key"] and
     tool("auth", "eva", secret="602215").returncode == 0, os.listdir("/var/lib/kite/crypt.second"))
subprocess.run(["userdel", "eva"], check=False)
subprocess.run(["rm", "-rf", "/home/eve"], check=True)
tool("forget", "eva")
note("gone with the account", os.listdir("/var/lib/kite/crypt.second") == ["sam.key"])
note("sam is open again", pam("kite-test-root", SECOND)[0])

# ------------------------------------------------------------- a restart --
with open("/home/sam/diary", "w") as f:
    f.write("dear diary")
restart()
note("after a restart the home is a waiting one", os.listdir("/home/sam") == [] and os.path.exists("/run/kite-crypt/locked/sam"))
ok, code, said, _ = pam("kite-lock-signin", None)
sys.stdout.flush()
subprocess.run(["sh", "-c", "printf 'auth required pam_permit.so\\n@include common-account\\n' > /etc/pam.d/kite-test-face"], check=True)
subprocess.run(["sh", "-c", "printf 'auth required pam_permit.so\\n@include common-account\\n' > /etc/pam.d/systemd-user"], check=True)
ok, code, said, _ = pam("kite-test-face", None)
note("a face alone does not sign in", not ok and "PIN is needed once" in said, said)
note("the owner's services start all the same", pam("systemd-user", None)[0])
note("a wrong PIN does not open it", not pam("kite-test-root", PIN)[0] and os.listdir("/home/sam") == [])
no_waiting()
note("the PIN does", pam("kite-test-root", SECOND)[0] and open("/home/sam/diary").read() == "dear diary")
note("then a face will do", pam("kite-test-face", None)[0])
restart()
note("a recovery key with a slip is refused", (os.setresuid(1001, 1001, 0), ask("recover", "sam", "A" + key[1:] if key[0] != "A" else "B" + key[1:], PIN),
                                               os.setresuid(0, 0, 0))[1] == ["wrong"])
note("the sign-in screen brings the right one and a new PIN",
     (os.setresuid(1001, 1001, 0), ask("recover", "sam", key.lower(), PIN), os.setresuid(0, 0, 0))[1] == ["ok"])
note("which opens it from now on", pam("kite-test-root", PIN)[0] and open("/home/sam/diary").read() == "dear diary")
restart()
note("after a restart, too", pam("kite-test-root", PIN)[0])
note("the keyring opens as before the PIN was forgotten", token(PIN) == ring)

# ------------------------------------------------- KiteOS does not start any more --
restart()
subprocess.run(["sh", "-c", "umount -l /home/sam; mkdir -p /sysroot && mount --bind / /sysroot && mount --bind /home /sysroot/home"], check=True)
rescue = [subprocess.run(["sh", "/repo/image/initramfs/open-home", *who], input=typed, capture_output=True, text=True)
          for who, typed in (((), "000000\n"), (("sam",), key + "\n12345\n"), (("nobody",), ""), ((), PIN + "\n"))]
note("the rescue mode opens a home with the PIN", [r.returncode for r in rescue] == [1, 1, 1, 0] and "Open: /sysroot/home/sam" in rescue[3].stdout and
     open("/sysroot/home/sam/diary").read() == "dear diary", [r.stdout + r.stderr for r in rescue])
tool("lock")
r = subprocess.run(["sh", "/repo/image/initramfs/open-home", "sam"], input=key.lower() + "\n" + SECOND + "\n", capture_output=True, text=True)
note("and with the recovery key", r.returncode == 0 and open("/sysroot/home/sam/diary").read() == "dear diary", r.stdout + r.stderr)
r = subprocess.run(["sh", "/repo/image/initramfs/open-home", "sam"], input=SECOND + "\n", capture_output=True, text=True)
note("and leaves nothing mounted", r.returncode == 0 and subprocess.run(["umount", "/sysroot/home", "/sysroot"]).returncode == 0, r.stdout + r.stderr)
restart()
note("the phone takes the new PIN", pam("kite-test-root", SECOND)[0] and subprocess.run(
    ["/usr/sbin/kite-crypt", "change", "sam"], input=SECOND + "\n" + PIN, text=True).returncode == 0)

for folder in ("crypt", "crypt.second"):
    with open("/var/lib/kite/%s/sam.key" % folder, "r+b") as f:
        f.write(b"xx")
ok, why = as_sam(lambda: password.change(PIN, THIRD))
note("Settings says that the key is damaged, not that the PIN is wrong", not ok and "damaged" in why, why)
note("while the home is open the PIN still unlocks the screen", as_sam(lambda: pam("kite-lock", PIN))[0])
restart()
ok, code, said, _ = pam("kite-test-root", PIN)
note("both key files damaged: PAM says so in words", not ok and "damaged" in said, said)
no_waiting()
note("and the recovery key opens", tool("recover", "sam", secret=key + "\n" + SECOND).returncode == 0 and pam("kite-test-root", SECOND)[0])
r = subprocess.run(["dpkg", "--remove", "kite-crypt"], capture_output=True, text=True)
note("the package cannot be removed while somebody needs it", r.returncode != 0 and os.path.exists("/usr/sbin/kite-crypt") and pam("kite-test-root", SECOND)[0])
print("%d failed: %s" % (len(bad), bad))
sys.exit(1 if bad else 0)
