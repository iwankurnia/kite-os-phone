"""phonelock: the lock screen and the sign-in after a restart, in a phone's
form. kite-lock and kite-greeter stay what decides (PAM, the watcher that
starts a crashed lock screen again, "covered" before sleep, greetd): they ask
kitelock.ui for a Screen, and on a phone they get ours (screen(), below)."""
import os
import sys


def ui():
    """The module kite-lock and kite-greeter take their Screen from on a phone,
    or None on a computer."""
    parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if parent not in sys.path:
        sys.path.append(parent)
    try:
        import kitemobile
        if not kitemobile.active():
            return None
        from . import screen
        return screen
    except Exception as e:                  # the laptop's screen is better than none
        print("phonelock: %s: %s" % (type(e).__name__, e), file=sys.stderr, flush=True)
        return None
