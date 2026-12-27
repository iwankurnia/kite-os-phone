"""Settings > Firmware: updates from the computer's maker for its own
firmware (BIOS, SSD, docks, some keyboards and cameras), through fwupd and
the makers' service (LVFS). No GTK here.

Nothing is looked up until the person presses "Check for updates": KiteOS
has no background check (it would wake the network on battery). fwupd asks
for an administrator's password itself where it wants one.

  fwupdmgr get-devices --json     what can be updated (shown at once)
  fwupdmgr refresh --force        the makers' list (on the button)
  fwupdmgr get-updates --json     what is new (exit 2: nothing)
  fwupdmgr update -y --no-reboot-check
"""
import json
import os
import re
import shutil
import subprocess

NOT_INSTALLED = "Firmware updates are not installed on this computer (the fwupd package)."


def tool():
    return os.environ.get("KITE_FWUPDMGR", "fwupdmgr")


def installed():
    return shutil.which(tool()) is not None


def run(*args, timeout=900):
    """(exit status, what it said) of fwupdmgr with these arguments."""
    try:
        r = subprocess.run((tool(),) + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL, timeout=timeout)
        return r.returncode, r.stdout.decode("utf-8", "replace").strip()
    except FileNotFoundError:
        return 127, NOT_INSTALLED
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def _json(text):
    start = text.find("{")
    if start < 0:
        return None
    try:
        return json.loads(text[start:])
    except ValueError:
        return None


def said(text):
    """An error as fwupdmgr --json writes it, as one line; TEXT when it is
    not one."""
    data = _json(text)
    error = data.get("Error") if isinstance(data, dict) else None
    message = error.get("Message") if isinstance(error, dict) else None
    return re.sub(r"GDBus\.Error:[^\s:]+:\s*", "", message) if message else text


def devices(text):
    """[{name, vendor, version, updatable}] from get-devices --json; None
    when the words are not JSON (an old fwupd, or an error)."""
    data = _json(text)
    if not isinstance(data, dict):
        return None
    out = []
    for d in data.get("Devices") or []:
        flags = d.get("Flags") or []
        name = d.get("Name") or ""
        if not name or "internal" in flags and "updatable" not in flags and not d.get("Version"):
            continue
        out.append({"name": name, "vendor": d.get("Vendor") or "", "version": d.get("Version") or "",
                    "updatable": "updatable" in flags or "updatable-hidden" in flags})
    out.sort(key=lambda d: (not d["updatable"], d["name"].lower()))
    return out


def updates(text):
    """[{name, current, new, summary}] from get-updates --json; None when not JSON."""
    data = _json(text)
    if not isinstance(data, dict):
        return None
    out = []
    for d in data.get("Devices") or []:
        releases = d.get("Releases") or []
        if not releases:
            continue
        top = releases[0]
        out.append({"name": d.get("Name") or "", "current": d.get("Version") or "",
                    "new": top.get("Version") or "", "summary": top.get("Summary") or ""})
    return out


def verdict(status, text, found=None):
    """One plain line for what get-updates answered."""
    low = text.lower()
    if status == 127:
        return "Not available"
    if found:
        return "Updates are available"
    if status == 2 or found == [] or "no updates" in low or "no updatable devices" in low or "no upgrades" in low:
        return "Everything is up to date"
    if status == 0 and text and found is None:
        return "Updates are available"
    return "Could not check"


def device_line(d):
    parts = [p for p in (d["vendor"], "version %s" % d["version"] if d["version"] else "") if p]
    if not d["updatable"]:
        parts.append("not updated through this service")
    return " · ".join(parts)


def read_devices():
    status, text = run("get-devices", "--json", timeout=60)
    found = devices(text) if status == 0 else None
    return status, said(text) if found is None else text, found


def check():
    """The makers' list, then what is new: (title, rows or None, words)."""
    status, text = run("refresh", "--force")
    if status == 127:
        return "Not available", None, text
    status, text = run("get-updates", "--json")
    found = updates(text) if status == 0 else ([] if status == 2 else None)
    return verdict(status, text, found), found, said(text) if found is None else ""


def install():
    status, text = run("update", "-y", "--no-reboot-check", timeout=3600)
    return ("Installed. Restart to finish." if status == 0 else "The update did not finish"), text
