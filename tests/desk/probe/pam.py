"""Stands in for python3-pampy in the desk, where PAM cannot look into /etc/shadow: the lock screen's password is
"kite"; "slow" takes three seconds, "long" is refused with a long reason, anything else is wrong after half a second."""
import time


class pam:
    code, reason = 0, ""

    def authenticate(self, user, password, service="login", **_more):
        time.sleep({"slow": 3}.get(password, 0.5))
        self.code, self.reason = {"kite": (0, ""), "long": (11, "")}.get(password, (7, "Authentication failure"))
        return self.code == 0
