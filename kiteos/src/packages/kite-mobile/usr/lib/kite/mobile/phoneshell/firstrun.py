"""What was chosen at the first start and belongs to the person's session (kite-setup-apply choices), taken over once.

How often apps look for messages is kitelife's to keep, and in the first minutes of a new phone that may start after the
shell: the choice is owed (it says so in the mark) until the service has taken it. Sent once and forgotten, it was lost
(image test, run 52065276523: "Often" was chosen, "Normally" is what the phone did)."""
import json
import os

CHOSEN = "/var/lib/kite/first-run.json"
OWED = "checkins"


def mark():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kite", "first-run-done")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="ascii") as f:
        f.write(text)


def take_over(ask, looks, chosen=None):
    """ASK(value, answered) tells kitelife and calls answered(None) when it did not take it; LOOKS(choices) does the rest. To be
    called at the shell's start and whenever kitelife appears; does nothing once all is done."""
    path = mark()
    try:
        with open(path, encoding="ascii") as f:
            owed = f.read().strip()
    except (OSError, ValueError):
        owed = None                             # nothing has been taken over yet
    if owed == "":
        return
    try:
        with open(chosen or CHOSEN, encoding="utf-8") as f:
            choices = json.load(f)
    except (OSError, ValueError):
        return
    checkins = choices.get("checkins")
    known = checkins in ("often", "normal", "rarely")
    if owed is None:
        looks(choices)                          # once: what the person changes afterwards stays
        _write(path, OWED if known else "")
    if known:
        ask(checkins, lambda answer: None if answer is None else _write(path, ""))
