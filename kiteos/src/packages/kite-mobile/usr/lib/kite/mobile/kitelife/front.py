"""The sign-in screen, as the owner's kite-powerd sees it while nobody is signed
in: after a restart, before the first PIN, and after signing out.

Their lingering systemd runs kite-powerd then, as it runs the alarms and the
calls, and sleep has the same rules as in a session (sleeper.py, policy.py).
One thing is different: there is no compositor to say whether the screen is
on. The page belongs to another account; what it can say to everybody is an
inhibitor at logind. While it is dark it has the power button, so that a press
lights it (phonelock/dark.py), and that is the word for "dark" here:

    the sign-in's account blocks handle-power-key     dark: the phone may sleep
    anything else                                     somebody may be there

So the phone stays awake while the page is lit, while a PIN is checked, during
the first start, while the session comes up, and when the page has crashed or
never came: a mistake here costs battery, never an alarm or a call. logind
tells of each inhibitor that comes or goes; nothing is asked on a timer, but
after logind has not answered."""
import os
import pwd

from gi.repository import GLib

ACCOUNT = os.environ.get("KITE_SIGN_IN_ACCOUNT", "_greetd")
AGAIN = 60                      # s: logind did not answer


class Front:
    def __init__(self, life):
        self.life, self.asked, self.timer = life, 0, 0
        try:
            self.uid = pwd.getpwnam(ACCOUNT).pw_uid
        except KeyError:
            self.uid = None             # another way to sign in: never dark
        self.ask()

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def is_dark(self, inhibitors):
        return any(uid == self.uid and mode == "block" and "handle-power-key" in what.split(":")
                   for what, _who, _why, mode, uid, _pid in inhibitors)

    def ask(self):
        """An inhibitor came or went. The last question counts, whoever is answered first."""
        self.asked += 1
        number = self.asked

        def told(answer):
            if number == self.asked:
                self.told(answer[0] if answer else None)
        self.life.sleeper.inhibitors(told)
        return False

    def told(self, inhibitors):
        """INHIBITORS: logind's list, None: no answer."""
        self.stop()
        if inhibitors is None:
            def again():
                self.timer = 0
                return self.ask()
            self.timer = GLib.timeout_add_seconds(AGAIN, again)
        self.life.set_screen(not self.is_dark(inhibitors or ()))
