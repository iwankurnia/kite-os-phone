#!/usr/bin/python3
"""Inside the test machine of tests/kernel/run.sh: one line "RESULT ok|FAIL|note
what" for each thing the phone's system needs of its kernel."""
import glob
import os
import socket
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, "/usr/local/lib")
bad = 0


def result(word, what):
    print("RESULT %s %s" % (word, what), flush=True)


def run(*args, text=None, timeout=300):
    done = subprocess.run(args, input=text, text=True, capture_output=True, timeout=timeout)
    return done.returncode, (done.stdout + done.stderr).strip()


def check(what, *args, text=None):
    global bad
    try:
        code, said = run(*args, text=text)
    except (OSError, subprocess.TimeoutExpired) as e:
        code, said = 1, str(e)
    if code:
        bad += 1
    result("FAIL" if code else "ok", what + (": " + said.replace("\n", " | ")[:600] if code else ""))
    return code == 0


def true(what, good, said=""):
    global bad
    bad += not good
    result("ok" if good else "FAIL", what + ("" if good else ": " + str(said)[:600]))


def main():
    os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"
    print()
    # ------------------------------------------------------------- systemd --
    _code, failed = run("systemctl", "--failed", "--plain", "--no-legend")
    true("no unit has failed", not failed, failed)
    _code, said = run("journalctl", "-b", "-p", "warning", "-o", "cat", "--no-pager")
    for line in said.splitlines()[:80]:
        result("note", line)
    with open("/sys/fs/cgroup/cgroup.controllers", encoding="ascii") as f:
        have = set(f.read().split())
    true("cgroup controllers", {"cpu", "cpuset", "io", "memory", "pids"} <= have, have)
    true("memory pressure (oomd)", os.path.exists("/proc/pressure/memory"))
    check("systemd-oomd runs", "systemctl", "is-active", "systemd-oomd")
    check("a service with everything locked", "systemd-run", "--wait", "--pipe", "--quiet", "-p", "DynamicUser=yes",
          "-p", "ProtectSystem=strict", "-p", "PrivateUsers=yes", "-p", "PrivateNetwork=yes", "-p", "PrivateDevices=yes",
          "-p", "ProtectKernelTunables=yes", "-p", "ProtectKernelModules=yes", "-p", "ProtectControlGroups=yes",
          "-p", "RestrictNamespaces=yes", "-p", "MemoryDenyWriteExecute=yes", "-p", "SystemCallFilter=@system-service",
          "-p", "IPAddressDeny=any", "-p", "DevicePolicy=closed", "-p", "MemoryMax=100M", "-p", "TasksMax=20",
          "-p", "CPUQuota=50%", "-p", "PrivateTmp=yes", "-p", "LockPersonality=yes", "/bin/true")
    _code, said = run("journalctl", "-b", "-o", "cat", "--no-pager", "-g",
                      "not supported by|kernel (does not|lacks)|not compiled|BPF.*(missing|not supported)")
    for line in said.splitlines()[:40]:
        result("note", line)

    # ------------------------------------------------------------- sandbox --
    check("bubblewrap as a plain user (Flatpak)", "runuser", "-u", "nobody", "--", "bwrap", "--unshare-all", "--die-with-parent",
          "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--new-session", "/bin/true")
    code, _said = run("runuser", "-u", "nobody", "--", "dmesg")
    true("kernel messages are not for everybody", code != 0)

    # ------------------------------------------------------------- network --
    from kitefirewall import config, rules
    conf = {k: v for k, v in config.DEFAULTS.items()}
    check("KiteOS's firewall", "nft", "-f", "-", text=rules.build(conf, [{"device": "wlan0", "profile": "private"},
                                                                          {"device": "usb0", "profile": "shared"}]))
    check("a shared connection (NetworkManager)", "nft", "-f", "-", text="""
table ip nm-shared-t {
 chain nat_postrouting {
  type nat hook postrouting priority srcnat; policy accept;
  ip saddr 10.42.0.0/24 ip daddr != 10.42.0.0/24 masquerade
 }
 chain filter_forward {
  type filter hook forward priority filter; policy accept;
  ip daddr 10.42.0.0/24 oifname "wlan0" ct state { established, related } accept
  iifname "wlan0" oifname "wlan0" accept
  iifname "wlan0" reject
 }
}
""")
    check("WireGuard", "ip", "link", "add", "wg0", "type", "wireguard")
    check("tun", "sh", "-c", "modprobe tun && ip tuntap add mode tun name t0")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton("239.255.255.250") + socket.inet_aton("127.0.0.1"))
        with open("/proc/net/igmp", encoding="ascii") as f:
            true("multicast groups (mDNS, printers)", "FAFFFFEF" in f.read())

    # ------------------------------------------------------------ Bluetooth --
    for kind, name in (("hash", "cmac(aes)"), ("skcipher", "ecb(aes)"), ("hash", "hmac(sha256)")):
        try:
            with socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET) as s:
                s.bind((kind, name))
            true("AF_ALG " + name, True)
        except OSError as e:
            true("AF_ALG " + name, False, e)

    # --------------------------------------------------------- memory, disks --
    check("compressed memory", "sh", "-ec", "modprobe zram; echo zstd > /sys/block/zram0/comp_algorithm; "
          "echo 256M > /sys/block/zram0/disksize; mkswap -q /dev/zram0 || mkswap /dev/zram0; swapon -p 100 /dev/zram0; swapoff /dev/zram0")
    with tempfile.TemporaryDirectory(dir="/var/tmp") as d:
        check("an encrypted disk", "sh", "-ec", "cd %s; truncate -s 64M disk; printf pw > key; modprobe -a loop dm_crypt xts; "
              "L=$(losetup -f --show disk); cryptsetup luksFormat -q --pbkdf pbkdf2 --pbkdf-force-iterations 1000 $L key; "
              "cryptsetup open --key-file key $L secret; mkfs.ext4 -q /dev/mapper/secret; cryptsetup close secret; losetup -d $L" % d)
        # the owner's home (docs/ENCRYPTION.md), and with the processor's own instructions
        check("an encrypted home", "sh", "-ec", "useradd -m -u 1000 sam; echo secret > /home/sam/letter; chown sam /home/sam/letter; "
              "echo 204118 | kite-crypt create sam; kite-crypt lock; [ ! -e /home/sam/letter ]; "
              "echo 204118 | kite-crypt auth sam; grep -q secret /home/sam/letter; [ $(stat -c %U /home/sam/letter) = sam ]; "
              "if echo 111111 | kite-crypt auth sam; then exit 1; fi")
        # contents go through blk-crypto-fallback, which takes the kernel's best xts(aes): the first by priority
        _code, said = run("sh", "-c", "dmesg | grep 'fscrypt: AES'; awk -v RS= '/name +: xts\\(aes\\)/' /proc/crypto | grep -E '^(driver|priority)'")
        true("it is encrypted by the processor's instructions", "xts-aes-ce" in said and "cts-cbc-aes-ce" in said, said)
        result("note", "ciphers: " + said.replace("\n", " | "))
        _code, said = run("sh", "-c", "cd /home/sam; dd if=/dev/urandom of=big bs=1M count=64 2>/dev/null; sync; echo 3 > /proc/sys/vm/drop_caches; "
                          "dd if=big of=/dev/null bs=1M 2>&1 | tail -n 1")
        result("note", "read from an encrypted home, emulated: " + said)
        check("squashfs, overlay", "sh", "-ec", "cd %s; mkdir a b c m u w; echo x > a/f; mksquashfs a s.img -quiet -no-progress; "
              "mount -o loop s.img b; mount -t overlay -o lowerdir=b,upperdir=u,workdir=w none m; echo y > m/g; cat m/f; umount m b" % d)

    # ------------------------------------------------------------- modules --
    release = os.uname().release
    names = sorted({os.path.basename(p).split(".ko")[0] for p in
                    glob.glob("/usr/lib/modules/%s/**/*.ko*" % release, recursive=True)})
    # needs a name of a set of nodes, by design
    lost = []
    for name in names:
        if name in ("kite-dt-switch",):
            continue
        code, said = run("modprobe", name)
        if code and "No such device" not in said:
            lost.append(name + " (" + said.splitlines()[-1][-120:] + ")")
    true("%d modules load" % len(names), not lost, lost)
    for name in reversed(names):
        run("modprobe", "-r", name)
    for node in ("/dev/uhid", "/dev/uinput", "/dev/fuse"):
        run("modprobe", os.path.basename(node))
        time.sleep(0.2)
        true(node, os.path.exists(node))
    with open("/proc/meminfo", encoding="ascii") as f:
        result("note", " ".join(f.read().split("\n")[:3]))
    result("finished", "%d bad" % bad)


try:
    main()
except Exception as e:              # noqa: BLE001 - say it where it is read
    result("FAIL", "%s: %s" % (type(e).__name__, e))
