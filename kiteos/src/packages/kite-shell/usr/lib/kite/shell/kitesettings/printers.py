"""The printers CUPS knows, from lpstat. No GTK here.

    parse_lpstat(text)    the text of `LC_ALL=C lpstat -l -p -d`
                          -> ([{"name", "state", "words", "description", "location", "reason"}], default name)
    read()                the same and whether CUPS is running
    on_network(have)      the printers that only say on the network that they are there: [{"name", "words"}]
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


def shown(name):
    """A queue's name in words. CUPS makes each sign it does not take in a name an underscore, so "ET-2850 Series
    (USB)" has two in a row and one at the end."""
    return " ".join(name.replace("_", " ").split()) or name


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


def parse_network(text, have=()):
    """`lpstat -l -e`: "NAME network|permanent|temporary URI DEVICE" a line; those without a queue of HAVE's."""
    known, out = {h.lower() for h in have}, []
    for line in (text or "").splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[1] not in ("network", "temporary") or parts[0].lower() in known:
            continue
        known.add(parts[0].lower())
        out.append({"name": parts[0], "title": shown(parts[0])})
    return out


def on_network(have=()):
    """Asked for on the network, which takes some seconds. Print dialogs offer them as they are."""
    if not available():
        return []
    rc, out = util.run(["lpstat", "-l", "-e"], timeout=20, env=dict(os.environ, LC_ALL="C"))
    return parse_network(out, have) if rc == 0 else []


def own_default(path=None):
    """What was chosen here before (lpoptions -d); lpstat names it only when it has a queue."""
    for line in util.read_text(path or os.path.expanduser("~/.cups/lpoptions")).splitlines():
        if line.startswith("Default "):
            return line.split()[1]
    return ""


def set_default(name):
    # it looks for the printers in the network first: that takes its time
    if util.run(["lpoptions", "-d", name], timeout=25)[0] != 0:
        return False
    if own_default() != name:
        # CUPS (2.4) keeps no choice, and says that all went well, while its server has no queue at all: a printer in the
        # network has none before the first page is printed (cupsSetDests2)
        path = os.path.expanduser("~/.cups/lpoptions")
        others = [line for line in util.read_text(path).splitlines() if not line.startswith("Default ")]
        try:
            os.makedirs(os.path.dirname(path), 0o700, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(["Default %s" % name, *others]) + "\n")
        except OSError:
            return False
    return True


def manager():
    """The program that adds and sets up printers (system-config-printer)."""
    return util.which("system-config-printer")
