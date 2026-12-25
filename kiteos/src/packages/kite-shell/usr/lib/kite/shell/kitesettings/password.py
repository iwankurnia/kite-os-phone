"""Changing your own password (Settings > Your account). No GTK here.

The change goes through `passwd`, as GNOME's Settings does: it is set-uid,
asks PAM, so the rules of /etc/pam.d/common-password (pam_unix's
"obscure" checks, or pam_pwquality where it is installed) apply exactly as
they do in a terminal, and nothing here needs root. passwd talks to a
terminal, so it runs on a pseudo-terminal of its own and its questions are
answered in order: the current password, the new one, the new one again.

    strength("correct horse")     -> (score 0..4, words)
    change(old, new)              -> (True, "") or (False, why, in plain words)
"""
import os
import re
import select
import subprocess
import time

TIMEOUT = 30                      # seconds passwd gets in all (PAM may wait on a slow disk)
LATE = "That took too long. Your old PIN or password is the right one still, or the new one is already: try both."
MIN_LENGTH = 8                    # what the hint asks for; PAM has the last word

# Prompts, in the C locale. Debian's passwd and pam_unix ask "Current password:",
# "New password:", "Retype new password:"; older ones "(current) UNIX password:".
_CURRENT = re.compile(r"(current|old)[^:\n]*password\s*:\s*$", re.I)
_NEW = re.compile(r"new[^:\n]*password\s*:\s*$", re.I)
_AGAIN = re.compile(r"(retype|again|repeat|re-enter|confirm)[^:\n]*:\s*$", re.I)

COMMON = {"password", "passw0rd", "123456", "12345678", "123456789", "qwerty", "qwertyuiop", "letmein",
          "welcome", "iloveyou", "admin", "abc123", "monkey", "dragon", "football", "baseball",
          "sunshine", "princess", "trustno1", "kiteos", "debian", "linux", "chromebook"}
WORDS = ("Too short", "Weak", "Fair", "Strong", "Very strong")


def strength(password, name=""):
    """(score 0..4, words) for a hint under the field. A guide only: PAM
    decides what is accepted."""
    if not password:
        return 0, ""
    if len(password) < MIN_LENGTH:
        return 0, "%s: use at least %d characters" % (WORDS[0], MIN_LENGTH)
    low = password.lower()
    if low in COMMON or (name and name.lower() in low) or len(set(password)) <= 2:
        return 1, "%s: easy to guess" % WORDS[1]
    kinds = sum(bool(re.search(p, password)) for p in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
    score = 1
    if len(password) >= 10 or kinds >= 3:
        score = 2
    if (len(password) >= 12 and kinds >= 2) or (len(password) >= 10 and kinds >= 3):
        score = 3
    if len(password) >= 16 and kinds >= 3 or len(password) >= 20:
        score = 4
    return score, WORDS[score]


def explain(output, code):
    """passwd's last words as one sentence for people."""
    text = output or ""
    low = text.lower()
    if code == 0 and ("success" in low or "updated" in low or not low.strip()):
        return ""
    for needle, words in (
            ("too many wrong tries", "Too many wrong tries. Wait a while, then try again."),
            # a phone whose home is encrypted (pam_kite_crypt): not the person's mistake
            ("key on this phone is damaged", "The key on this phone is damaged, so your PIN cannot be changed. Have your recovery key ready: "
                                             "after a restart only that opens the phone."),
            ("could not be checked just now", "Your PIN could not be checked just now. Try again."),
            ("new pin could not be kept", "The new PIN could not be kept: is the phone full? The old one is still right."),
            ("authentication token manipulation", "The current password is not right."),
            ("authentication failure", "The current password is not right."),
            ("authentication information cannot be recovered", "The current password is not right."),
            ("you must wait longer", "The password was changed too recently; try again later."),
            ("too short", "The new password is too short."),
            ("longer password", "The new password is too short."),
            ("too simple", "The new password is too simple: make it longer or mix in other characters."),
            ("palindrome", "The new password reads the same backwards: choose another."),
            ("too similar", "The new password is too much like the old one."),
            ("same as the old", "The new password is the same as the old one."),
            ("was already used", "That password was used before: choose another."),
            ("dictionary word", "The new password is a dictionary word: choose another."),
            ("do not match", "The two new passwords are not the same."),
            ("sorry, passwords do not match", "The two new passwords are not the same."),
            ("password unchanged", "The password was not changed."),
            ("have exhausted", "The password was not accepted."),
    ):
        if needle in low:
            return words
    for line in reversed([ln.strip() for ln in text.splitlines() if ln.strip()]):
        if line.upper().startswith("BAD PASSWORD:"):
            return "The new password was not accepted: %s." % line.split(":", 1)[1].strip().rstrip(".")
    if code == 127:
        return "The passwd program is not installed."
    return "The password was not changed."


def _read(fd, until, deadline):
    """Read from FD until the text so far matches one of UNTIL (regexes) or
    passwd ends; (text, index of the match or None)."""
    text = ""
    while time.monotonic() < deadline:
        for i, pattern in enumerate(until):
            if pattern.search(text):
                return text, i
        ready, _, _ = select.select([fd], [], [], max(0.0, deadline - time.monotonic()))
        if not ready:
            break
        try:
            chunk = os.read(fd, 1024)
        except OSError:                       # the other end closed: passwd ended
            break
        if not chunk:
            break
        text += chunk.decode("utf-8", "replace").replace("\r", "")
    return text, None


def change(old, new, program="passwd"):
    """Change this account's password; (True, "") or (False, reason)."""
    try:
        master, slave = os.openpty()
    except (AttributeError, OSError):
        return False, "Passwords cannot be changed here."
    env = dict(os.environ, LC_ALL="C", LANG="C", LANGUAGE="C")
    try:
        proc = subprocess.Popen([program], stdin=slave, stdout=slave, stderr=slave, env=env,
                                start_new_session=True, close_fds=True)
    except OSError:
        os.close(master)
        os.close(slave)
        return False, explain("", 127)
    os.close(slave)
    deadline = time.monotonic() + TIMEOUT
    said = ""
    answers = {0: old, 1: new, 2: new}
    asked = set()
    refused = late = False
    try:
        while True:
            text, which = _read(master, (_CURRENT, _AGAIN, _NEW), deadline)
            said += text
            if which is None:
                break
            key = {0: 0, 1: 2, 2: 1}[which]           # current, again, new
            if key in asked:                           # asked again: the answer was refused
                refused = True
                break
            asked.add(key)
            os.write(master, (answers[key] + "\n").encode("utf-8"))
        if refused:
            proc.kill()
        try:
            code = proc.wait(timeout=max(1.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            proc.kill()
            late = 1 in asked                      # who changes it may go on without passwd
            code = proc.wait()
        if refused and code == 0:
            code = 1
        tail, _ = _read(master, (), time.monotonic() + 0.2)
        said += tail
    finally:
        os.close(master)
    if code == 0:
        keep_pin(new)
        return True, ""
    return False, LATE if late else explain(said, code)


def keep_pin(new, home=None):
    """How many digits a PIN has (0: it is a password now), for the lock
    screen of a phone, which shows a number pad for it (phonelock/tries.py).
    Only where that file is there or this is a phone; never the digits."""
    path = os.path.join(home or os.path.expanduser("~"), ".config", "kite", "pin")
    pin = len(new) if new.isdigit() and 6 <= len(new) <= 12 else 0
    if not pin and not os.path.exists(path) and not os.path.exists("/var/lib/kite/pins"):
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write("%d\n" % pin)
    except OSError:
        pass
