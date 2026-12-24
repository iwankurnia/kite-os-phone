"""The lock screen's password check, through PAM (service "kite-lock").

check() blocks while PAM works (a wrong password takes about two seconds on
purpose), so the lock screen calls it from a worker thread. The password is
handed to PAM and to nothing else: it is never logged, printed or kept.

Two Python bindings are known: `pam` (Debian's python3-pampy: it lets other
threads run while PAM works, so the screen stays alive) and `PAM` (Debian's
python3-pam: it works, but holds the whole program still meanwhile). The
first one found is used.
"""

import sys

SERVICE = "kite-lock"
WRONG = "That password is not right. Try again."
UNAVAILABLE = ("The password cannot be checked on this computer. "
               "Ask the person who looks after it.")
# The details of what went wrong go to the log (stderr), never on screen.

# PAM's result codes that matter here (security/_pam_types.h).
PAM_SUCCESS, PAM_AUTH_ERR, PAM_USER_UNKNOWN, PAM_MAXTRIES = 0, 7, 10, 11
PAM_NEW_AUTHTOK_REQD, PAM_ACCT_EXPIRED, PAM_PERM_DENIED = 12, 13, 6
PAM_AUTHINFO_UNAVAIL = 9


def explain(code, reason=""):
    """A sentence for a PAM result that is not success."""
    if code in (PAM_AUTH_ERR, PAM_USER_UNKNOWN):
        return WRONG
    if code == PAM_MAXTRIES:
        return "Too many wrong passwords. Wait a little, then try again."
    if code == PAM_ACCT_EXPIRED:
        return "This account has expired."
    if code == PAM_PERM_DENIED:
        return "This account may not be used now."
    if code == PAM_AUTHINFO_UNAVAIL:
        return "The password cannot be checked just now. Try again."
    reason = (reason or "").strip()
    if reason:
        print("kitelock.auth: PAM said: %s (code %s)" % (reason, code), file=sys.stderr)
    return WRONG


def _check_pampy(pam, user, password, service):
    p = pam.pam()
    ok = p.authenticate(user, password, service=service)
    code = getattr(p, "code", PAM_SUCCESS if ok else PAM_AUTH_ERR)
    # A password that is right but due for a change still unlocks the screen.
    if ok or code == PAM_NEW_AUTHTOK_REQD:
        return True, ""
    return False, explain(code, getattr(p, "reason", ""))


def _check_pypam(PAM, user, password, service):
    def conversation(_auth, queries, _data=None):
        asks = (PAM.PAM_PROMPT_ECHO_OFF, PAM.PAM_PROMPT_ECHO_ON)
        return [(password if kind in asks else "", 0) for _text, kind in queries]

    p = PAM.pam()
    p.start(service)
    p.set_item(PAM.PAM_USER, user)
    p.set_item(PAM.PAM_CONV, conversation)
    try:
        p.authenticate()
    except PAM.error as e:
        code = e.args[1] if len(e.args) > 1 else PAM_AUTH_ERR
        return False, explain(code, str(e.args[0]) if e.args else "")
    try:
        p.acct_mgmt()
    except PAM.error as e:
        code = e.args[1] if len(e.args) > 1 else PAM_PERM_DENIED
        if code != PAM_NEW_AUTHTOK_REQD:
            return False, explain(code, str(e.args[0]) if e.args else "")
    return True, ""


def check(user, password, service=SERVICE):
    """(True, "") when the password is the user's, else (False, why)."""
    if not password:
        return False, WRONG
    try:
        import pam
        binding = _check_pampy
    except ImportError:
        try:
            import PAM as pam
            binding = _check_pypam
        except ImportError:
            print("kitelock.auth: no PAM binding (python3-pampy or python3-pam)", file=sys.stderr)
            return False, UNAVAILABLE
    try:
        return binding(pam, user, password, service)
    except Exception as e:      # a broken PAM set-up must not unlock, nor crash the locker
        print("kitelock.auth: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        return False, "The password could not be checked just now. Try again."
