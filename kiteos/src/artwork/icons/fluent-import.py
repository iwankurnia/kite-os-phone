#!/usr/bin/env python3
"""Takes the Fluent System Icons that KiteOS uses out of Microsoft's own package.

    python3 artwork/icons/fluent-import.py svg-icons-1.1.348.tgz    write artwork/icons/fluent/icons.json
    python3 artwork/icons/fluent-import.py --url                    print where that file comes from

The symbols of KiteOS are Microsoft's Fluent System Icons (MIT, owner, 2026-12-23: "use all
windows symbol for kite os"): the open drawings of Windows 11's own symbols. Windows' fonts
(Segoe Fluent Icons, Segoe MDL2 Assets) may not be passed on and are used nowhere here.

One version is pinned, by its checksum. Which icons are taken is what symbols.py names, and
each is taken at 16, 20 and 24 px where Microsoft drew it. The path data goes into icons.json
unchanged; kite-icons.py makes the theme from that, so building needs neither this script nor
the internet. Run it again after naming a new icon in symbols.py, or to move to a newer version
(change VERSION and SHA256 here). Standard library only.
"""
import hashlib
import importlib.util
import json
import os
import re
import sys
import tarfile

VERSION = "1.1.348"
SHA256 = "480f00b88a01e901091be5fe3dfa2aeece46d3ad31da68414327a7e6161b0183"
URL = f"https://registry.npmjs.org/@fluentui/svg-icons/-/svg-icons-{VERSION}.tgz"
SOURCE = "https://github.com/microsoft/fluentui-system-icons"
SIZES = (16, 20, 24)
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "fluent", "icons.json")


def symbols():
    spec = importlib.util.spec_from_file_location("kite_symbols", os.path.join(HERE, "symbols.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def path_data(svg, name, size):
    """The path data of one upstream file; anything but plain filled paths is refused.
    None for a file whose box is not the size in its name (person_passkey_20 is one)."""
    if f'viewBox="0 0 {size} {size}"' not in svg:
        print(f"{name}: left out at {size}, its box is another size", file=sys.stderr)
        return None
    body = re.sub(r"</?svg[^>]*>", "", svg)
    paths = re.findall(r'<path d="([^"]+)"/>', body)
    if not paths or re.sub(r'<path d="[^"]+"/>', "", body).strip():
        raise SystemExit(f"{name}: more than plain paths in it")
    return "".join(paths[:1] + [absolute(d) for d in paths[1:]])


def absolute(d):
    """Path data that may follow other path data: a small "m" at its start would count from there."""
    m = re.match(r"m[\s,]*([-+]?(?:\d+\.?\d*|\.\d+))[\s,]*([-+]?(?:\d+\.?\d*|\.\d+))", d)
    if not m:
        return d
    rest = d[m.end():]
    return f"M{m[1]} {m[2]}" + ("l" if re.match(r"[\s,]*[-+.\d]", rest) else "") + rest


def take(archive):
    with open(archive, "rb") as fh:
        found = hashlib.sha256(fh.read()).hexdigest()
    if found != SHA256:
        raise SystemExit(f"{archive}: not version {VERSION} (its checksum is {found})")
    icons, missing = {}, []
    with tarfile.open(archive) as tar:
        there = {m.name: m for m in tar.getmembers() if m.isfile()}
        for name in sorted(symbols().wanted()):
            base, style = (name[:-1], "filled") if name.endswith("*") else (name, "regular")
            sizes = {}
            for size in SIZES:
                member = there.get(f"package/icons/{base}_{size}_{style}.svg")
                data = member and path_data(tar.extractfile(member).read().decode("utf-8"), name, size)
                if data:
                    sizes[str(size)] = data
            if sizes:
                icons[name] = sizes
            else:
                missing.append(name)
    if missing:
        raise SystemExit("not in Fluent: " + " ".join(missing))
    return icons


def main(argv):
    if argv == ["--url"]:
        print(URL)
        return 0
    if len(argv) != 1:
        print(__doc__.split("\n\n")[1], file=sys.stderr)
        return 2
    icons = take(argv[0])
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"source": SOURCE, "version": VERSION, "sha256": SHA256, "licence": "MIT, see LICENSE", "icons": icons},
                  fh, indent=0, sort_keys=True)
        fh.write("\n")
    print(f"{len(icons)} icons of Fluent {VERSION} in {os.path.relpath(OUT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
