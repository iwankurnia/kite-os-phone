#!/usr/bin/python3
"""Pack a kernel as the second one of a later boot image (devices/*/boot/uniLoader-second-kernel.patch has the format).

  second-kernel.py pack NAME IMAGE DTB RAMDISK OUTPUT   (needs python3-lz4)
  second-kernel.py name FILE                            the kernel's release, as uname -r says it
"""
import struct
import sys

HEAD = struct.Struct("<8s5I68s")
MAGIC = b"KITE2ND1"


def checksum(data):
    """second_sum() of uniLoader's main/second.c"""
    total, full = 0, (1 << 64) - 1
    for word, in struct.iter_unpack("<Q", data):
        total = ((total << 1 & full | total >> 63) + word) & full
    return (total ^ total >> 32) & 0xffffffff


def pack(name, image, dtb, ramdisk):
    import lz4.block
    if not name or len(name) > 67 or not name.isascii() or not name.isprintable():
        raise SystemExit("second-kernel: %r is no name for a kernel" % name)
    packed = lz4.block.compress(image, mode="high_compression", compression=12, store_size=False)
    if lz4.block.decompress(packed, uncompressed_size=len(image)) != image:
        raise SystemExit("second-kernel: it does not unpack to what it was")

    def even(data):
        return data + bytes(-len(data) % 8)
    body = even(packed) + even(dtb) + even(ramdisk)
    return HEAD.pack(MAGIC, len(packed), len(image), len(dtb), len(ramdisk), checksum(body), name.encode()) + body


def read(path):
    with open(path, "rb") as f:
        return f.read()


def main(args):
    if len(args) == 6 and args[0] == "pack":
        data = pack(args[1], *map(read, args[2:5]))
        with open(args[5], "wb") as f:
            f.write(data)
        print("%s: %s, %d bytes" % (args[5], args[1], len(data)))
    elif len(args) == 2 and args[0] == "name":
        magic, *_sizes, name = HEAD.unpack(read(args[1])[:HEAD.size])
        if magic != MAGIC:
            raise SystemExit("second-kernel: %s is none" % args[1])
        print(name.rstrip(b"\0").decode("ascii"))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
