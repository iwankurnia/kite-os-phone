#!/usr/bin/env python3
"""Make the list of checksums on a finished ISO true, and check the ISO by it.

    iso-checksums.py ISO           correct the list, then check every file
    iso-checksums.py --check ISO   only check; the ISO is not touched

The stick's boot menu has "Verify integrity of the boot medium", which checks
the files by /sha256sum.txt and stops with "Verification failed" at the first
that differs. live-build writes that list before it makes the ISO, and making
the ISO changes one file: xorriso notes in GRUB's BIOS image where on the disc
it is (-boot-info-table, --grub2-boot-info). live-build leaves such files off
its list, but not under the name this one has, so every good stick failed.

The right checksum is as long as the wrong one, so it goes in its place and
nothing else on the ISO moves. Only the files below may be corrected: any
other difference is a real fault, and ends the build (exit 1).

Needs xorriso (it says where on the ISO each file is); mounts nothing.
"""
import hashlib
import re
import subprocess
import sys

LIST = "/sha256sum.txt"
CHANGED_BY_XORRISO = ("/boot/grub/grub_eltorito",)
SECTOR = 2048
LINE = re.compile(rb"([0-9a-f]{64}) [ *]\.(/[^\n]+)\n")


class Fault(Exception):
    """The ISO is not as it should be."""


def places(iso):
    """{path: [(offset, bytes), ...]} of every file, in reading order."""
    out = subprocess.run(["xorriso", "-indev", iso, "-find", "/", "-type", "f", "-exec", "report_lba", "--"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="surrogateescape")
    found = {}
    for line in out.stdout.splitlines():
        # File data lba:  0 ,    41 ,    1 ,    622 , '/.disk/info'
        # (section, first sector, sectors, size, path; ' in a path is '"'"')
        m = re.match(r"File data lba:\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*'(.*)'$", line)
        if m:
            section, start, sectors, size = (int(m.group(i)) for i in range(1, 5))
            path = m.group(5).replace("'\"'\"'", "'")
            found.setdefault(path, []).append((section, start * SECTOR, sectors * SECTOR, size))
    if not found:
        raise Fault("xorriso finds no files on it: " + (out.stderr.strip().splitlines() or ["(no message)"])[-1])
    result = {}
    for path, sections in found.items():
        left, runs = sections[0][3], []
        for _section, offset, room, _size in sorted(sections):
            runs.append((offset, min(left, room)))
            left -= runs[-1][1]
        if left:
            raise Fault(f"{path}: {left} bytes of it are nowhere on the ISO")
        result[path] = runs
    return result


def read(image, runs, piece=4 << 20):
    for offset, left in runs:
        image.seek(offset)
        while left:
            data = image.read(min(piece, left))
            if not data:
                raise Fault("the ISO ends in the middle of a file")
            left -= len(data)
            yield data


def digest(image, runs):
    h = hashlib.sha256()
    for data in read(image, runs):
        h.update(data)
    return h.hexdigest().encode()


def entries(text):
    """[(checksum, path, where the checksum is in the list), ...]"""
    result, at = [], 0
    while at < len(text):
        m = LINE.match(text, at)
        if not m:
            raise Fault(f"{LIST}: cannot read the line at byte {at}")
        result.append((m.group(1), m.group(2).decode(errors="surrogateescape"), at))
        at = m.end()
    if not result:
        raise Fault(f"{LIST} is empty")
    return result


def run(iso, correct):
    """How many files were checked, and which entries were corrected."""
    where = places(iso)
    if LIST not in where:
        raise Fault(f"there is no {LIST} on it")
    corrected, wrong = [], []
    with open(iso, "r+b" if correct else "rb") as image:
        listed = entries(b"".join(read(image, where[LIST])))
        for path in CHANGED_BY_XORRISO:
            if correct and path not in {p for _sum, p, _at in listed}:
                raise Fault(f"{path} is not in {LIST}: has live-build changed? (see the top of {sys.argv[0]})")
        for wanted, path, at in listed:
            if path not in where:
                wrong.append(f"{path}: listed, but not on the ISO")
                continue
            got = digest(image, where[path])
            if got == wanted:
                continue
            if not (correct and path in CHANGED_BY_XORRISO):
                wrong.append(f"{path}: differs from its checksum")
                continue
            if len(where[LIST]) != 1:
                raise Fault(f"{LIST} is in several pieces")
            image.seek(where[LIST][0][0] + at)
            image.write(got)
            corrected.append(path)
        if corrected:
            image.flush()
            for wanted, path, _at in entries(b"".join(read(image, where[LIST]))):
                if path in corrected and digest(image, where[path]) != wanted:
                    wrong.append(f"{path}: the corrected checksum did not reach the ISO")
    if wrong:
        raise Fault("\n  ".join(["these files are not as listed:", *wrong]))
    return len(listed), corrected


def main(args):
    correct = "--check" not in args
    names = [a for a in args if a != "--check"]
    if len(names) != 1 or names[0].startswith("-"):
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    try:
        count, corrected = run(names[0], correct)
    except (Fault, OSError) as e:
        print(f"iso-checksums: {names[0]}: {e}", file=sys.stderr)
        return 1
    for path in corrected:
        print(f"  corrected in {LIST}: {path}")
    print(f"  {count} files on the ISO are as listed")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
