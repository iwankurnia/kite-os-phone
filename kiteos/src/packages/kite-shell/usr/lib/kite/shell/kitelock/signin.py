"""Signing in with a finger or a face on the lock and login screens. No GTK.

Which methods are on is what /usr/lib/kite/kite-signin wrote into the PAM
files (Settings > Sign-in options); this module only reads them. The words
come from the PAM modules themselves (pam_fprintd: "Place your right index
finger on the fingerprint reader"; Howdy: "Attempting facial
authentication"): `kind_of()` tells which method a message is about, so the
screen can show the right picture and plain words, and the password box is
always there beside it.

  lock_methods()          {"fingerprint", "face"}: on for the lock screen
  kind_of(text)           "fingerprint", "face" or None
  prompt_words(kind)      what the card says while a method is tried
  failed_words(kind)      what it says when the method did not let you in
  waiting_hint(), retry_hint()   the small line under those words (Pango
                          markup; the retry one has a "Try again" link)

The card shows these words on the screen, never in a tooltip: a lock
surface cannot show tooltips (it has no parent window for a pop-up).
"""
import os
import re

LOCK_SERVICE = "kite-lock-signin"       # see /etc/pam.d/kite-lock-signin
BEGIN = "# KiteOS sign-in (kite-signin): begin."
END = "# KiteOS sign-in (kite-signin): end"
ICONS = {"fingerprint": "auth-fingerprint-symbolic", "face": "auth-face-symbolic"}
_FINGER = re.compile(r"\b(finger\w*|swipe\w*|fingerprint|reader|fprint\w*)\b", re.I)
_FACE = re.compile(r"\b(face|facial|camera|howdy|infrared)\b", re.I)


def pam_dir():
    return os.environ.get("KITE_PAM_DIR", "/etc/pam.d")


def methods_in(text):
    """The methods kite-signin switched on in a PAM file's text."""
    start = (text or "").find(BEGIN)
    stop = (text or "").find(END)
    if start < 0 or stop < start:
        return set()
    found = set()
    for line in text[start:stop].splitlines():
        if line.lstrip().startswith("#") or "pam_exec.so" in line:
            continue
        if "pam_fprintd.so" in line:
            found.add("fingerprint")
        elif "pam_howdy.so" in line:
            found.add("face")
    return found


def lock_methods(folder=None, service=None):
    """What may unlock the lock screen (SERVICE: or sign in) besides the password. Empty when
    nothing is switched on or the file cannot be read: then the lock screen
    asks only for the password, as always."""
    try:
        with open(os.path.join(folder or pam_dir(), service or LOCK_SERVICE), encoding="utf-8", errors="replace") as f:
            return methods_in(f.read())
    except OSError:
        return set()


def kind_of(text, methods=()):
    """Which method a PAM message is about; with one method on, a message
    that names neither is taken to be about that one."""
    text = text or ""
    if _FINGER.search(text):
        return "fingerprint"
    if _FACE.search(text):
        return "face"
    if len(methods) == 1:
        return next(iter(methods))
    return None


RETRY_LINK = "retry"            # the "Try again" link's address (the card catches it)


def prompt_words(kind):
    """What the card says while the method is tried."""
    return {"fingerprint": "Touch the fingerprint reader",
            "face": "Look at the camera"}.get(kind, "Checking it is you…")


def waiting_hint():
    """The line under prompt_words() on the lock screen, where the password
    box is there all the time. (The login screen shows none: greetd asks
    PAM in turn, so its box follows only after the reader or the camera.)"""
    return "or type your password"


def failed_words(kind):
    return {"fingerprint": "Fingerprint not recognised",
            "face": "Face not recognised"}.get(kind, "Not recognised")


def retry_hint():
    """The line under failed_words(): a link that tries once more (as a
    click on the picture does), and the way that always works."""
    return '<a href="%s">Try again</a> or type your password' % RETRY_LINK


def retry_words(kind):
    """The picture's accessible name after a miss."""
    return {"fingerprint": "Try your fingerprint again", "face": "Try your face again"}.get(kind, "Try again")


def is_failure(text):
    """A PAM note that says a method gave up (shown as the failed state, not
    as an error in red: the password still works)."""
    return bool(re.search(r"\b(fail\w*|no match|not match\w*|timeout|timed out|unknown|not recogni[sz]ed)\b",
                          text or "", re.I))
