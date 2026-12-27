"""What hangs on the login keyring: open after the sign-in with the PIN, without a question, and still after the PIN was changed in Settings
(docs/handover/passwords.md: never tried)."""
import time

import keyring

from .phone import SLOW

KEEP = ("import gi; gi.require_version('Secret', '1'); from gi.repository import Secret; s = Secret.Schema.new('org.kiteos.Test', 0, {'of': 0}); ")
STORE = KEEP + "print(Secret.password_store_sync(s, {'of': 'boat'}, None, 'A test', 'maple', None))"
LOOK = KEEP + "print(Secret.password_lookup_sync(s, {'of': 'boat'}, None))"


def after_the_sign_in(phone):
    keyring.check(phone.vm, phone.r, phone.account)
    text = phone.out(phone.user('timeout 40 python3 -c "%s"' % STORE), 60)
    phone.shot("keyring")
    phone.check("a program keeps a password there without asking anybody", text == "True" and phone.out(phone.user('timeout 40 python3 -c "%s"' % LOOK), 60) == "maple", text)


def another_pin(phone):
    new = "951327"
    phone.settings("security")
    phone.tap("Change PIN or password", 3)
    phone.shot("pin-change")
    phone.r.note("Changing the PIN: the form", " | ".join(phone.words()))
    for name, code in (("The one now", phone.pin), ("The new one", new), ("The new one again", new)):
        phone.fill(name, code)
    phone.shot("pin-change-filled")
    phone.tap("Change", 4)
    phone.check("the PIN is changed in Settings", phone.see("changed", limit=40), " | ".join(phone.words())[:300])
    text = phone.out(phone.user('timeout 40 python3 -c "%s"' % LOOK), 60)
    phone.check("what was kept is still there at once", text == "maple", text)
    phone.run("systemctl restart greetd", 60)
    phone.vm.wait("pgrep -f shell/kite-greeter$", "the login page", 120)
    time.sleep(12 * SLOW)
    phone.vm.touch(180, 60)
    phone.vm.pin(new, (84, 180, 276), (319, 407, 495, 583))
    phone.check("the new PIN signs in", phone.vm.wait("pgrep -u %s -f kite-mobile-shell$" % phone.account, "Home", 120))
    phone.pin = new
    time.sleep(20 * SLOW)
    phone.remember_compositor()
    keyring.check(phone.vm, phone.r, phone.account, "after a sign-in with the new PIN")
    text = phone.out(phone.user('timeout 40 python3 -c "%s"' % LOOK), 60)
    phone.check("and what was kept can be read", text == "maple", text)


TESTS = (after_the_sign_in, another_pin)
