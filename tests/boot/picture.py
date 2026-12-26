#!/usr/bin/python3
"""The start screen from the boot loader's first line to KiteOS's console, in QEMU: tests/boot/qemu.sh.

  picture.py <folder of image/start/make.py> <address of the framebuffer> <output folder> qemu-system-aarch64 ARGUMENT...

There is no display in this machine: the framebuffer is a piece of its memory, as on the phone, and this looks at it several
times a second. First it holds what stands for the maker's logo. Then every look must find the start screen, whole or drawn down
to some row, with one of the spinner's steps or none; until the test's ramdisk has the picture ended. Ends with 1 when not.
KITE_WORDS=1: volume down is held, so the boot loader has to say something instead; a picture of that.
"""
import glob
import json
import os
import socket
import struct
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "../../image/start"))
import make  # noqa: E402

LOGO = 0x5a


def qmp(sock, answers, name, **arguments):
    sock.sendall(json.dumps({"execute": name, "arguments": arguments}).encode() + b"\n")
    while True:
        line = answers.readline()
        if not line:
            raise EOFError
        answer = json.loads(line)
        if "return" in answer or "error" in answer:
            return answer


def main(folder, address, out, *command):
    os.makedirs(out, exist_ok=True)
    with open(glob.glob(os.path.join(folder, "boot-*.cover"))[0], "rb") as f:
        cover = f.read()
    _magic, width, height, sx, sy, sw, sh, count, _ms = struct.unpack_from("<8s8I", cover)
    line, size = 4 * width, 4 * width * height
    # Compared are three bytes of four: the fourth is nobody's
    still = [bytes(cover[40 + c:40 + size:4]) for c in range(3)]
    steps = [cover[40 + size + 4 * sw * sh * n:40 + size + 4 * sw * sh * (n + 1)] for n in range(count)]
    steps = [[s[c::4] for c in range(3)] for s in steps]
    memory, control, logo = (os.path.join(out, "." + n) for n in ("memory", "qmp", "logo"))
    with open(logo, "wb") as f:
        f.write(bytes([LOGO]) * size)
    serial = os.path.join(out, "serial.log")
    began = time.time()
    qemu = subprocess.Popen([*command, "-serial", "file:" + serial, "-qmp", "unix:%s,server=on,wait=off" % control,
                             "-device", "loader,file=%s,addr=%s,force-raw=on" % (logo, address)], stdin=subprocess.DEVNULL)
    sock = socket.socket(socket.AF_UNIX)
    for _i in range(100):
        try:
            sock.connect(control)
            break
        except OSError:
            time.sleep(0.05)
    answers = sock.makefile("rb")
    answers.readline()
    qmp(sock, answers, "qmp_capabilities")

    def same(planes, top, bottom, spin):
        """Rows TOP to BOTTOM are the picture's, with SPIN (three planes) where the spinner is, or black there."""
        for c in range(3):
            if planes[c][top * width:bottom * width] == still[c][top * width:bottom * width]:
                continue
            for y in range(top, bottom):
                want = still[c][y * width:(y + 1) * width]
                if spin and sy <= y < sy + sh:
                    at = (y - sy) * sw
                    want = want[:sx] + spin[c][at:at + sw] + want[sx + sw:]
                if planes[c][y * width:(y + 1) * width] != want:
                    return False
        return True

    def what(data):
        planes = [data[c::4] for c in range(3)]
        first = next((y for y in range(height) if data[y * line:y * line + 4] == bytes([LOGO]) * 4), height)
        if data[first * line:].count(LOGO) == len(data) - first * line and first < height:
            # (the row it is at may be half done)
            return "logo" if first == 0 else "drawing" if same(planes, 0, max(0, first - 1), None) else "?"
        # faded in at first: then its pixels are none of the steps', but grey ones
        box = [b"".join(p[(sy + y) * width + sx:(sy + y) * width + sx + sw] for y in range(sh)) for p in planes]
        if not same(planes, 0, sy, None) or not same(planes, sy + sh, height, None):
            return "?"
        if not any(box[0]):
            return "still"
        return "turning" if box in steps else "fading" if box[0] == box[1] == box[2] else "?"

    seen, frames = [], 0
    while qemu.poll() is None and time.time() - began < 900:
        with open(serial, "rb") as f:
            said = f.read()
        if b"KITE ends the picture" in said:
            break
        try:
            qmp(sock, answers, "pmemsave", val=int(address, 0), size=size, filename=memory)
        except (EOFError, OSError):
            break
        with open(memory, "rb") as f:
            data = f.read()
        now = what(data)
        frames += 1
        if os.environ.get("KITE_WORDS") and now == "?":
            time.sleep(0.1)                     # it writes letter by letter
            qmp(sock, answers, "pmemsave", val=int(address, 0), size=size, filename=memory)
            with open(memory, "rb") as f:
                data = f.read()
            rgb = bytearray(3 * width * height)
            rgb[0::3], rgb[1::3], rgb[2::3] = data[2::4], data[1::4], data[0::4]
            make.Picture(width, height, rgb).png(os.path.join(out, "boot-former-kernel.png"))
            lit = sum(1 for y in range(height) if any(rgb[3 * width * y:3 * width * (y + 1)]))
            good = 30 < lit < height // 2 and not any(rgb[:3 * width * 40])
            print("%s volume down: words on black instead of the start screen (%d rows)" % ("PASS" if good else "FAIL", lit))
            qemu.kill()
            return 0 if good else 1
        if not seen or seen[-1][1] != now:
            seen.append((time.time() - began, now))
            print("     %6.1f s: %s" % seen[-1], flush=True)
            if len(seen) < 20:
                rgb = bytearray(3 * width * height)
                rgb[0::3], rgb[1::3], rgb[2::3] = data[2::4], data[1::4], data[0::4]
                make.Picture(width, height, rgb).png(os.path.join(out, "boot-%02d-%s.png" % (len(seen), now.replace("?", "other"))))
        time.sleep(0.1)
    # and the screen is the console's again
    time.sleep(3)
    ended = b""
    try:
        qmp(sock, answers, "pmemsave", val=int(address, 0), size=size, filename=memory)
        with open(memory, "rb") as f:
            ended = f.read()
        rgb = bytearray(3 * width * height)
        rgb[0::3], rgb[1::3], rgb[2::3] = ended[2::4], ended[1::4], ended[0::4]
        make.Picture(width, height, rgb).png(os.path.join(out, "boot-99-console.png"))
    except (EOFError, OSError):
        pass
    qemu.kill()
    for path in (memory, control, logo):
        if os.path.exists(path):
            os.unlink(path)
    kinds = [k for _t, k in seen]
    bad = 0
    for words, good in (("%d looks: nothing but the start screen after the logo" % frames, "?" not in kinds),
                        ("the boot loader's is there before Linux turns the spinner",
                         "still" in kinds and "turning" in kinds and kinds.index("still") < kinds.index("turning")),
                        ("it does not go back to the logo", kinds.count("logo") <= 1),
                        ("told to end, the console has the screen, with its text", bool(ended) and what(ended) == "?")):
        print("%s %s" % ("PASS" if good else "FAIL", words))
        bad += not good
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
