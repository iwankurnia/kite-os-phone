#!/usr/bin/python3
"""The packages of a new release beside those of the last one, before anybody gets them.

  compare.py <folder of the last release> <folder of the new one>

A phone installs a package when its version is higher, and for no other reason. So a package that
has changed and kept its version would never arrive, and one with a lower version neither: both are
faults here. One that has not changed is replaced by the file of the last release, so that the same
name and version always mean the same bytes. Ends with 1 when something has to be raised first.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile

DEB = re.compile(r"^(kite-[a-z0-9-]+)_([^_]+)_(all|arm64)\.deb$")


def debs(folder):
    """{package: (version, path)}"""
    out = {}
    for name in sorted(os.listdir(folder)):
        m = DEB.match(name)
        if m and m[1] in out:
            sys.exit("compare: two files of %s in %s" % (m[1], folder))
        if m:
            out[m[1]] = (m[2], os.path.join(folder, name))
    return out


def content(path):
    """What a package holds and does, without the times at which it was packed."""
    h = hashlib.sha256()
    control = subprocess.run(["dpkg-deb", "-f", path], capture_output=True, text=True, check=True).stdout
    h.update("".join(r for r in control.splitlines(True) if not r.startswith("Installed-Size:")).encode())
    for part in ("--fsys-tarfile", "--ctrl-tarfile"):
        with subprocess.Popen(["dpkg-deb", part, path], stdout=subprocess.PIPE) as child, \
                tarfile.open(fileobj=child.stdout, mode="r|") as tar:
            rows = []
            for m in tar:
                if part == "--ctrl-tarfile" and m.name.lstrip("./") in ("control", "md5sums"):
                    continue
                data = hashlib.sha256(tar.extractfile(m).read()).hexdigest() if m.isreg() else ""
                rows.append("%s %o %s %s %d %d\n" % (m.name, m.mode, m.type, m.linkname, m.uid, m.gid) + data)
            h.update("".join(sorted(rows)).encode())
    return h.hexdigest()


def newer(a, b):
    return subprocess.run(["dpkg", "--compare-versions", a, "gt", b], check=False).returncode == 0


def main(old_folder, new_folder):
    old, new, faults = debs(old_folder), debs(new_folder), []
    for name, (version, path) in new.items():
        if name not in old:
            print("  new      %s %s" % (name, version))
            continue
        before, file = old[name]
        if version == before:
            if content(path) == content(file):
                shutil.copyfile(file, path)
                print("  same     %s %s" % (name, version))
            else:
                faults.append("%s has changed and is still %s" % (name, version))
        elif newer(version, before):
            print("  newer    %s %s -> %s" % (name, before, version))
        else:
            faults.append("%s went from %s back to %s" % (name, before, version))
    for name in old:
        if name not in new and not re.match(r"^kite-kernel-.*-\d{8}-\d{4}$", name):
            faults.append("%s was in the last release and is not in this one" % name)
    for f in faults:
        print("compare: " + f, file=sys.stderr)
    if faults:
        print("compare: raise PHONE_REVISION in kiteos/version.conf, or the version of the package itself "
              "(compositor, kite-wayfire, kite-cage, kite-qt-style, modem)", file=sys.stderr)
    return 1 if faults else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
