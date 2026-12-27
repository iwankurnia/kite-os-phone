"""The moment at which the compositor died once (image run 52092111093, 27 December 2026): the first sheet with a field, and the first
keyboard, after a sign-in. Again and again; its trace is kept (phone.alive). Only by name, never with the others: only=services:stress."""
import time

from . import signed_in
from .phone import SLOW, alive


def sheets(phone):
    phone.settings("network")
    for n in range(6):
        phone.tap("Harbour", 1)
        phone.type("wrong")
        phone.tap("Cancel", .5 + n % 3)
        if n == 3:                              # and with the app closed under it
            phone.tap("Harbour", .3)
            phone.go_home()
            phone.settings("network")
            if phone.here("Cancel"):
                phone.tap("Cancel", 1)


def first_ones(phone):
    began, times = time.time(), 0
    while time.time() - began < 75 * 60 and alive(phone):
        try:
            sheets(phone)
        except Exception as e:                  # noqa: BLE001 - what counts is whether it lives
            print("     %s: %s" % (type(e).__name__, str(e)[:160]), flush=True)
        times += 1
        if not alive(phone):
            break
        phone.run("loginctl terminate-user %s" % phone.account, 60)
        phone.vm.wait("pgrep -f shell/kite-greeter$", "the login page", 120)
        time.sleep(8 * SLOW)
        if not signed_in(phone.vm, phone):
            break
    phone.check("the compositor lived through the first sheets of %d sign-ins" % times, alive(phone))


TESTS = (first_ones,)
