"""Print files, from the share sheet: CUPS's own `lp`, to a printer that CUPS has found (Settings > Printers shows the
same ones). CUPS turns pictures, PDFs and plain text into what a printer takes, and nothing else. No GTK here."""
import os
import subprocess

KINDS = ("application/pdf", "application/postscript", "image/jpeg", "image/png", "image/gif", "image/tiff", "image/bmp", "text/plain")


def can(kinds):
    """Can files of these types be printed? By what they are, not by what they could be read as: a program is text, too."""
    from kitesettings import printers
    return bool(kinds) and all(k in KINDS for k in kinds) and printers.available()


def found():
    """([(name, words)], the default one's name). Asks CUPS: off the main loop."""
    from kitesettings import printers
    known, default, _running = printers.read()
    names = [(p["name"], p["description"] or p["name"].replace("_", " ")) for p in known]
    out = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=15, env=dict(os.environ, LC_ALL="C"),
                         stdin=subprocess.DEVNULL).stdout
    have = {n for n, _w in names}               # and those it has only heard of on the Wi-Fi so far
    names += [(n, n.replace("_", " ")) for n in out.split() if n not in have]
    return names, default


def send(name, paths):
    """Hands them to CUPS; "" or why not. Off the main loop."""
    try:
        done = subprocess.run(["lp", "-d", name, "--", *paths], capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, LC_ALL="C"), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return "The printing service does not answer."
    if done.returncode == 0:
        return ""
    said = (done.stderr.strip().splitlines() or ["it did not say why"])[-1]
    return "The printing service says: %s" % said.removeprefix("lp: ")
