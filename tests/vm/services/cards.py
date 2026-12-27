"""Memory cards and sticks with the real UDisks and GVfs: a card in the phone's slot (QEMU's SD card, a real mmc block device),
sticks that come and go. Files, Settings > Storage, App Centre > Storage, Backup."""
import os
import time

from .phone import SLOW, card

OPEN = "findmnt -rno TARGET,SOURCE,FSTYPE | grep -E ' /dev/(mmcblk|sd|dm-|mapper/luks)'"
AT = "$(findmnt -rno TARGET -S %s | sed 's/\\\\x20/ /g' | head -n 1)"


def put_in(phone, path):
    phone.vm.command("blockdev-change-medium", device="sd0", filename=path, format="raw")
    phone.until("[ $(cat /sys/class/block/mmcblk0/size 2>/dev/null || echo 0) != 0 ]", "the card", 30)
    phone.run("udevadm settle")


def pull_out(phone):
    phone.vm.command("eject", device="sd0", force=True)
    phone.until("[ ! -e /sys/class/block/mmcblk0 ]", "the empty slot", 30)


def stick(phone):
    return "/dev/" + phone.out("ls /sys/class/block | grep -E '^sd[a-z]$' | tail -n 1")


def plug_in(phone, path, name, rate=0):
    """RATE: bytes a second that it takes, or as many as come."""
    disk = {"driver": "raw", "file": {"driver": "file", "filename": path}}
    if rate:
        phone.vm.command("object-add", **{"qom-type": "throttle-group", "id": "slowly", "limits": {"bps-write": rate}})
        disk = {"driver": "throttle", "throttle-group": "slowly", "file": disk}
    phone.vm.command("blockdev-add", **dict(disk, **{"node-name": name}))
    phone.vm.command("device_add", driver="usb-storage", id="usb-" + name, bus="usb.0", drive=name, removable=True)
    phone.until("ls /dev/disk/by-id | grep -q usb-QEMU", "the stick", 30)
    time.sleep(4 * SLOW)
    phone.run("udevadm settle")


def unplug(phone, name):
    try:
        phone.vm.command("device_del", id="usb-" + name)
    except RuntimeError:                        # pulled out already
        pass
    time.sleep(4 * SLOW)
    for _again in range(5):
        try:
            phone.vm.command("blockdev-del", **{"node-name": name})
            break
        except RuntimeError:                    # the machine has not let go of it yet
            time.sleep(3)
    try:
        phone.vm.command("object-del", id="slowly")
    except RuntimeError:                        # there was none
        pass


def opened(phone, device, limit=40):
    return phone.until("findmnt -rno TARGET -S " + device, "the card open", limit)


def from_a_camera(phone):
    phone.vm.command("device_del", id="stick")              # what every test machine has in it: empty
    path = card(phone.vm, phone.vm.folder, "camera", 256)
    phone.run("modprobe sdhci-pci; modprobe mmc_block")
    put_in(phone, path)
    code, text = phone.run("printf 'label: dos\\n,,c\\n' | sfdisk -q /dev/mmcblk0; udevadm settle; mkfs.vfat -F 32 -n CANON /dev/mmcblk0p1; mkdir -p /run/c; "
                           "mount /dev/mmcblk0p1 /run/c && mkdir -p /run/c/DCIM/100CANON && cp /usr/share/backgrounds/kite/bloom.jpg /run/c/DCIM/100CANON/IMG_0001.JPG && umount /run/c", 90)
    phone.check("a card as a camera writes it", code == 0, text)
    pull_out(phone)
    phone.go_home()
    put_in(phone, path)
    phone.check("a card in the slot opens by itself", opened(phone, "/dev/mmcblk0p1"), phone.out(OPEN + "; udisksctl status; journalctl -b --no-pager -u udisks2 | tail -n 5"))
    options = phone.out("findmnt -rno OPTIONS -S /dev/mmcblk0p1")
    phone.check("what is on it cannot act as root", "nosuid" in options and "nodev" in options, options)
    phone.files()
    phone.shot("files-home")
    phone.check("Files shows it by its name, and nothing of the phone's own", phone.here("CANON", 20), " | ".join(phone.words()))
    phone.tap("CANON", 2)
    phone.tap("DCIM", 2)
    phone.tap("100CANON", 2)
    phone.check("its photos can be seen", phone.here("IMG_0001.JPG", 20), " | ".join(phone.words()))
    phone.shot("files-photos")
    phone.tap("IMG_0001.JPG", 6)
    phone.check("and opened", "review" in phone.state().get("app_id", ""), phone.state().get("app_id"))
    phone.shot("card-photo")
    phone.settings("storage")
    line = phone.see("CANON", limit=20)
    phone.check("Settings show it, too", line, " | ".join(phone.words())[:400])
    phone.check("with its room", phone.see("free of 26", "free of 25", limit=20), " | ".join(phone.words())[:400])
    phone.shot("settings-storage")


def files_home(phone):
    phone.go_home()
    phone.run(phone.user("pkill -KILL -f kite-apphost; true"))            # Files at its first page
    time.sleep(2)
    phone.files()


def taken_out(phone):
    files_home(phone)
    phone.run("systemd-run --quiet --unit=kite-test-reader --uid=%s sh -c \"exec tail -f %s/DCIM/100CANON/IMG_0001.JPG\"" % (phone.account, AT % "/dev/mmcblk0p1"))
    phone.tap("More for CANON", 1.5)
    phone.shot("card-menu")
    phone.tap("Take out safely", 3)
    said = phone.see("still using it", "cannot be taken out", "can be taken out", limit=40)
    phone.shot("card-busy")
    phone.check("while a program reads it the phone says that it is in use", "using" in said or "cannot" in said, said)
    phone.check("and leaves it open", phone.ok("findmnt -S /dev/mmcblk0p1 && [ -e /sys/class/block/mmcblk0 ]"), phone.out(OPEN))
    phone.run("systemctl stop kite-test-reader")
    for button in ("OK", "Close", "Got it"):
        if phone.here(button):
            phone.tap(button, 1.5)
            break
    phone.tap("More for CANON", 1.5)
    phone.tap("Take out safely", 2)
    said = phone.see("can be taken out", limit=40)
    phone.check("then it lets go of it, and says so", said and not phone.ok("findmnt -S /dev/mmcblk0p1"), said + phone.out(OPEN))
    phone.shot("card-out")


def formatted(phone):
    path = os.path.join(phone.vm.folder, "camera.img")
    pull_out(phone)
    put_in(phone, path)
    opened(phone, "/dev/mmcblk0p1")
    name = "CANON"
    for kind, new, wanted in (("exFAT", "Holiday 26", "exfat"), ("FAT32", "MUSIC", "vfat"), ("ext4", "Attic", "ext4")):
        files_home(phone)
        phone.tap("More for " + name, 1.5)
        phone.tap("Format drive", 2)
        phone.shot("format-" + wanted)
        phone.tap(kind, 1)
        phone.over(name, new)
        phone.tap("Format…", 2)
        phone.shot("format-question-" + wanted)
        phone.tap("Format", 2)
        phone.pin_asked(limit=20)
        said = phone.see("is formatted", "could not", "Could not", limit=90)
        phone.run("udevadm settle")
        text = phone.out("blkid -p -s TYPE -s LABEL -o value /dev/mmcblk0p1 | sort | tr '\\n' ' '")
        phone.check("a card is formatted as %s, with its new name" % kind, wanted in text and new in text, said + " | " + text)
        phone.check("%s: it is open again, and the person may write on it" % kind, opened(phone, "/dev/mmcblk0p1") and
                    phone.ok(phone.user("touch \"%s/mine\"" % phone.out("echo \"%s\"" % (AT % "/dev/mmcblk0p1")))),
                    phone.out(OPEN + "; ls -ld " + "\"%s\"" % (AT % "/dev/mmcblk0p1")))
        name = new
    phone.shot("formatted")


def checked(phone):
    """A card that was pulled out while something was written: FAT's mark "not closed", and a file whose chain leads nowhere."""
    phone.run("umount /dev/mmcblk0p1; wipefs -qa /dev/mmcblk0; printf 'label: dos\\n,,c\\n' | sfdisk -q /dev/mmcblk0; udevadm settle; mkfs.vfat -F 32 -n CANON /dev/mmcblk0p1; "
              "mount /dev/mmcblk0p1 /run/c; for i in 1 2 3 4; do head -c 300000 /dev/urandom > /run/c/PHOTO$i.JPG; done; sync; umount /run/c; "
              "printf '\\001' | dd of=/dev/mmcblk0p1 bs=1 seek=65 conv=notrunc 2>/dev/null; "
              # the second copy of the table says something else than the first
              "python3 -c \"f = open('/dev/mmcblk0p1', 'r+b'); b = f.read(512); r = b[14] | b[15] << 8; n = int.from_bytes(b[36:40], 'little'); "
              "f.seek((r + n) * 512 + 40); f.write(bytes(40)); f.flush()\"; sync", 90)
    phone.check("the card is damaged now", not phone.ok("fsck.vfat -n /dev/mmcblk0p1"), phone.out("fsck.vfat -n /dev/mmcblk0p1"))
    pull_out(phone)
    put_in(phone, os.path.join(phone.vm.folder, "camera.img"))
    opened(phone, "/dev/mmcblk0p1", 20)
    files_home(phone)
    phone.tap("More for CANON", 1.5)
    phone.tap("Check and repair", 2)
    phone.shot("check")
    phone.check("the check says that the card has problems", phone.see("has problems", limit=90), " | ".join(phone.words())[:300])
    phone.tap("Repair", 3)
    said = phone.see("is repaired", "could not", "Could not", limit=90)
    phone.shot("check-done")
    phone.run("udevadm settle; umount /dev/mmcblk0p1")
    phone.check("Check and repair says what it found, and mends it", "epair" in said and phone.ok("fsck.vfat -n /dev/mmcblk0p1"),
                said + " | " + phone.out("fsck.vfat -n /dev/mmcblk0p1"))
    phone.run("mount /dev/mmcblk0p1 /run/c")
    phone.check("with every photo", phone.out("ls /run/c | grep -c PHOTO; umount /run/c") == "4")


def carried(phone, name, megabytes, to):
    phone.run("head -c %dM /dev/urandom > '%s/Documents/%s'; chown %s: '%s/Documents/%s'" % (megabytes, phone.home, name, phone.account, phone.home, name), 90)
    files_home(phone)
    phone.tap("Documents", 2)
    phone.tap("More for " + name, 1.5)
    phone.tap("Copy", 2)
    for _i in range(4):
        if phone.here("More for " + to):
            break
        phone.back()
    phone.tap(to, 2)
    phone.tap("Put them here", 1)


def full(phone):
    pull_out(phone)
    put_in(phone, os.path.join(phone.vm.folder, "camera.img"))
    opened(phone, "/dev/mmcblk0p1", 20)
    carried(phone, "Long film.mkv", 300, "CANON")
    said = phone.see("room", "full", "space", limit=60)
    phone.shot("card-full")
    phone.check("what does not fit is said before anything is written", said and not phone.ok("ls \"%s\" | grep -qi film" % (AT % "/dev/mmcblk0p1")),
                said + phone.out("ls -la \"%s\"" % (AT % "/dev/mmcblk0p1")))
    phone.run("rm -f '%s/Documents/Long film.mkv'" % phone.home)


def pulled_out(phone):
    """In the middle of a copy, to one that is slow enough to have a middle. (A stick: QEMU's card holds the whole machine up while it writes.)"""
    pull_out(phone)
    path = card(phone.vm, phone.vm.folder, "slow", 256)
    plug_in(phone, path, "slow")
    dev = stick(phone)
    phone.run("printf 'label: dos\\n,,c\\n' | sfdisk -q %s; udevadm settle; mkfs.vfat -F 32 -n FERRY %s1" % (dev, dev), 90)
    unplug(phone, "slow")
    plug_in(phone, path, "slow", 400000)
    dev = stick(phone) + "1"
    if not opened(phone, dev, 20):
        files_home(phone)
        phone.tap("FERRY", 4)
    carried(phone, "Film.mkv", 120, "FERRY")
    time.sleep(8 * SLOW)
    running = " | ".join(phone.words())
    half = phone.out("ls -la --time-style=+ \"%s\"" % (AT % dev))
    phone.shot("copy-running")
    phone.vm.command("device_del", id="usb-slow")
    said = phone.see("no longer connected", limit=120)
    phone.shot("copy-pulled-out")
    phone.check("pulled out in the middle of a copy: one sentence that says so", said, "%s; before: %s; %s" % (said, running[:200], half))
    phone.check("the original is whole", phone.out("stat -c %%s '%s/Documents/Film.mkv'" % phone.home) == str(120 << 20))
    phone.until("! findmnt -S %s" % dev, "nothing left of it", 60)
    phone.check("nothing of it stays mounted", not phone.ok("findmnt -S %s" % dev), phone.out(OPEN))
    if phone.here("Close"):
        phone.tap("Close", 1)
    unplug(phone, "slow")
    plug_in(phone, path, "slow")
    dev = stick(phone) + "1"
    opened(phone, dev, 20)
    files_home(phone)
    if not phone.ok("findmnt -S %s" % dev):
        phone.tap("FERRY", 4)
        files_home(phone)
    phone.shot("copy-offered")
    phone.check("back again, Files offers to go on", phone.see("was not finished", limit=20), " | ".join(phone.words())[:400])
    phone.tap("Go on", 3)
    there = phone.until("cmp '%s/Documents/Film.mkv' \"%s/Film.mkv\"" % (phone.home, AT % dev), "the whole film", 120)
    phone.check("and then the copy is whole", there, phone.out("ls -la \"%s\"" % (AT % dev)))
    phone.run("rm -f '%s/Documents/Film.mkv'" % phone.home)
    unplug(phone, "slow")


def several_parts(phone):
    path = card(phone.vm, phone.vm.folder, "parts", 256)
    plug_in(phone, path, "parts")
    dev = "/dev/" + phone.out("ls /sys/class/block | grep -E '^sd[a-z]$' | tail -n 1")
    phone.run("printf 'label: gpt\\n,80M\\n,80M\\n,40M\\n,\\n' | sfdisk -q %s; udevadm settle; mkfs.vfat -F 32 -n BOOTS %s1; mkfs.ext4 -q -F -L Papers %s2; "
              "echo -n maple-harbour | cryptsetup -q luksFormat --pbkdf pbkdf2 --pbkdf-force-iterations 1000 %s3 -; "
              "echo -n maple-harbour | cryptsetup open %s3 kt -; mkfs.ext4 -q -F -L Secrets /dev/mapper/kt; mount /dev/mapper/kt /run/c; echo hidden > /run/c/note.txt; chmod 777 /run/c; umount /run/c; cryptsetup close kt" % (
                  dev, dev, dev, dev, dev), 200)
    unplug(phone, "parts")
    plug_in(phone, path, "parts")
    time.sleep(6 * SLOW)
    files_home(phone)
    words = " | ".join(phone.words())
    phone.shot("stick-parts")
    phone.check("a stick with several partitions: each is there by its name, the locked and the empty one say what they are",
                all(w in words for w in ("BOOTS", "Papers", "Locked")), words)
    # (GVfs opens by itself what appears within five seconds of its drive: here the second partition may be later)
    if not phone.ok("findmnt -S %s2" % dev):
        phone.tap("Papers", 4)
    phone.check("a partition that Linux wrote can be opened", phone.until("findmnt -S %s2" % dev, "the partition open", 60), phone.out(
        phone.user("gio mount -li | grep -A12 Papers; timeout 60 udisksctl mount -b %s2" % dev)))
    files_home(phone)
    lock = next((c for c in phone.ask("controls") if "ocked" in c or "encrypted" in c), "")
    phone.tap(lock.split(",")[0] if lock else "encrypted", 2)
    phone.shot("stick-locked")
    phone.check("a locked one asks for its password", phone.see("locked with a password", limit=20), " | ".join(phone.words())[:300])
    phone.type("wrong")
    phone.tap("Open", 3)
    phone.shot("stick-wrong")
    phone.check("a wrong password is said to be one", phone.see("was not right", limit=30), " | ".join(phone.words())[:300])
    if not phone.see("locked with a password", limit=15):
        for button in ("OK", "Close"):
            if phone.here(button):
                phone.tap(button, 1)
                break
        phone.tap(lock.split(",")[0] if lock else "encrypted", 2)
    phone.type("maple-harbour")
    phone.tap("Open", 3)
    opens = phone.until(OPEN + " | grep -q /Secrets", "the stick open", 60) and phone.see("Secrets", limit=30)
    phone.r.note("The keyring, which remembers its password", phone.out(phone.user(
        "busctl --user get-property org.freedesktop.secrets /org/freedesktop/secrets/aliases/default org.freedesktop.Secret.Collection Locked; pgrep -af 'keyring|gcr'")))
    phone.check("and opens with the right one", opens, " | ".join(phone.words())[:300] + phone.out(OPEN))
    phone.shot("stick-open")
    files_home(phone)
    name = next((c for c in phone.ask("controls") if c.startswith("More for") and ("BOOTS" in c)), "More for BOOTS")
    phone.tap(name, 1.5)
    phone.shot("stick-menu")
    phone.tap("Take out safely", 4)
    said = phone.see("can be taken out", "cannot", limit=40)
    phone.check("taking one out lets go of all of the stick", "can be" in said and not phone.ok(OPEN + " | grep -E '/dev/sd|/dev/dm|mapper'"), said + phone.out(OPEN))
    unplug(phone, "parts")


def unreadable(phone):
    path = card(phone.vm, phone.vm.folder, "blank", 256)
    pull_out(phone)
    put_in(phone, path)
    time.sleep(5 * SLOW)
    phone.settings("storage")
    phone.check("a card without anything on it: Settings say what can be done", phone.see("cannot read", "Not in use", limit=20), " | ".join(phone.words())[:400])
    phone.shot("settings-blank")
    files_home(phone)
    phone.shot("files-blank")
    phone.r.note("A blank card in Files", " | ".join(phone.words()))


def for_apps(phone):
    """App Centre sets the blank card up, an app moves onto it and back."""
    phone.run("""d=/run/kite-test/deb; mkdir -p $d/DEBIAN $d/opt/tide-tables $d/usr/share/applications; cd $d
printf 'Package: tide-tables\\nVersion: 1\\nArchitecture: all\\nMaintainer: Nobody <nobody@example.org>\\nDescription: Tide tables\\n' > DEBIAN/control
head -c 6000000 /dev/urandom > opt/tide-tables/tables; printf '#!/bin/sh\\nexec sleep 60\\n' > opt/tide-tables/run; chmod 755 opt/tide-tables/run
printf '[Desktop Entry]\\nType=Application\\nName=Tide Tables\\nExec=/opt/tide-tables/run\\nIcon=text-x-generic\\n' > usr/share/applications/tide-tables.desktop
dpkg-deb -b $d /run/kite-test/tide.deb && dpkg -i /run/kite-test/tide.deb""", 120)
    phone.open("kite-app-centre --page storage", "kite-apps")
    time.sleep(6 * SLOW)
    phone.shot("store-storage")
    phone.tap("Memory card", 3)
    phone.shot("store-setup")
    phone.tap("Erase it and set it up", 4)
    phone.check("App Centre asks for the PIN before it erases a card", phone.pin_asked(limit=40), " | ".join(phone.words())[:300])
    ok = phone.until("findmnt -rno SOURCE,OPTIONS | grep mmcblk0p1", "the card set up", 120)
    options = phone.out("grep mmc /proc/mounts; grep -v '^#' /etc/fstab")
    phone.check("and sets it up for apps", ok and "ext4" in options and "nosuid,nodev" in options, options)
    phone.see("The card is ready", limit=30)
    phone.shot("store-card")
    phone.check("App Centre offers what can move, and only that", phone.see("Tide Tables", limit=40) and "XTerm" not in " ".join(phone.words()).split("Could move", 1)[-1],
                " | ".join(phone.words())[:400])
    phone.tap("Tide Tables", 3)
    phone.tap("Move", 4)
    phone.pin_asked(limit=20)
    said = phone.see("is on the card", "was not moved", limit=120)
    where = phone.out("kite-storage status; ls -la /opt; ls -la /opt/tide-tables/")
    phone.check("an app lies on the card", "is on" in said and "[ok]" in where and "tide-tables" in where, said + where)
    phone.shot("store-moved")
    phone.check("and is whole", phone.out("cmp /opt/tide-tables/tables /run/kite-test/deb/opt/tide-tables/tables && echo same") == "same")
    phone.run("kite-storage restore-app tide-tables; dpkg -P tide-tables", 90)


def set_up_before(phone):
    """A card of the time before nosuid,nodev: the package's own step after an update sees to it."""
    phone.run("sed -i 's/,nosuid,nodev//' /etc/fstab; systemctl daemon-reload; m=$(awk '/x-systemd.device-timeout/ {print $2}' /etc/fstab); umount $m; mount $m")
    before = phone.out("grep mmcblk /proc/mounts")
    code, text = phone.run("/var/lib/dpkg/info/kite-storage.postinst configure 0", 90)
    after = phone.out("grep mmcblk /proc/mounts; grep x-systemd.device /etc/fstab")
    phone.check("a card set up long ago loses its rights to act as root at the next update", code == 0 and "nosuid" not in before and
                after.count("nosuid") == 2 and after.count("nodev") == 2, "%s | %s | %s" % (before, after, text))


TESTS = (from_a_camera, taken_out, formatted, checked, full, pulled_out, several_parts, unreadable, for_apps, set_up_before)
