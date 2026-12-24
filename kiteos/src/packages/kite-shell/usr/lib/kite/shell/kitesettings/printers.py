"""The printers CUPS knows, from lpstat. No GTK here.

    parse_lpstat(text)    the text of `LC_ALL=C lpstat -l -p -d`
                          -> ([{"name", "state", "words", "description", "location", "reason"}], default name)
    read()                the same and whether CUPS is running
    set_default(name)     this account's default printer (lpoptions -d, no password)
"""
import os
import re

from . import util

_PRINTER = re.compile(r"^printer (\S+) (?:is (idle|disabled)|now printing (\S+?))\.?\s")
_DEFAULT = re.compile(r"^system default destination: (\S+)")


def parse_lpstat(text):
    printers, default, current = [], "", None
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        m = _PRINTER.match(line + " ")
        if m:
            name, state, job = m.group(1), m.group(2), m.group(3)
            state = state or "printing"
            current = {"name": name, "state": state, "description": "", "location": "", "reason": "",
                       "job": job or ""}
            printers.append(current)
            continue
        m = _DEFAULT.match(line)
        if m:
            default = m.group(1)
            current = None
            continue
        if current is None or not raw.startswith(("\t", " ")):
            continue
        body = line.strip()
        for key in ("Description", "Location"):
            if body.startswith(key + ":"):
                current[key.lower()] = body.split(":", 1)[1].strip()
        if current["state"] == "disabled" and not current["reason"] and body and ":" not in body \
                and body.lower() != "reason unknown":
            current["reason"] = body
    for printer in printers:
        printer["words"] = state_words(printer)
    return printers, default


def state_words(printer):
    if printer["state"] == "printing":
        return "Printing"
    if printer["state"] == "disabled":
        return "Paused" + (": %s" % printer["reason"] if printer.get("reason") else "")
    return "Ready"


def available():
    return bool(util.which("lpstat"))


def read():
    """([printers], default name, running); ([], "", False) when CUPS does
    not answer."""
    if not available():
        return [], "", False
    rc, out = util.run(["lpstat", "-l", "-p", "-d"], timeout=10, env=dict(os.environ, LC_ALL="C"))
    found, default = parse_lpstat(out)
    # lpstat fails ("Scheduler is not running", on stderr) without CUPS;
    # with CUPS and no printer it says "no system default destination", 0
    return found, default, rc == 0 or bool(found)


def set_default(name):
    return util.run(["lpoptions", "-d", name], timeout=10)[0] == 0


def manager():
    """The program that adds and sets up printers (system-config-printer)."""
    return util.which("system-config-printer")
