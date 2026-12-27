#!/usr/bin/env python3
"""For the pictures of saved passwords: shown.py save [shut] fills a keyring and a file with made-up ones; shown.py STATE
ADDRESS... is the browser itself, brought into a state that takes a person: with the PIN given (there is no polkit
here), with the question after a sign-in, with a file brought in."""
import os
import sys
import time

for folder in ("/usr/lib/kite/ui", "/usr/lib/kite/mobile", "/usr/lib/kite/browser"):
    sys.path.insert(0, folder)
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Secret", "1")
from gi.repository import Gio, GLib  # noqa: E402
import kitebrowser  # noqa: E402,F401
from kitebrowser import keys, vault  # noqa: E402

LOGINS = (("example.org", "anna@example.org", "Kite-over-the-sea-7", "The club's account.\nAsk Ben about the shed."), ("example.org", "treasurer", "Two-lines-28", ""),
          ("login.example.org", "anna@example.org", "Kite-old-1", ""), ("kitefestival.test", "anna", "Swift-diamond-4", ""), ("shop.weather.test", "anna@example.org", "x", ""),
          ("recipes.test", "", "Soup-after-3", ""), ("harbour.test:8443", "harbourmaster-of-the-old-harbour@harbour-office.example.org", "x", ""),
          ("club.test", "anna@example.org", "x", ""), ("forms.test", "anna", "x", ""), ("weather.test", "anna", "x", ""))


def save(how):
    loop, said = GLib.MainContext.default(), []
    ring = keys.Keyring()
    ring.unlock("204118", said.append)                  # (shut by the picture before this one)
    while not said:
        loop.iteration(True)
    said.clear()
    store = vault.Vault(GLib.get_user_data_dir() + "/kite-browser", ring)
    store.ready(said.append)
    while not said:
        loop.iteration(True)
    assert said == [vault.OPEN], said
    now = time.time()
    for n, login in enumerate(LOGINS):
        store.add(*login, now=now - 86400 * n * 9)
    store.change(store.logins()[0]["id"], secret="Kite-over-the-sea-8")       # (so that there is one before it)
    store.set_never("news.test")
    store.set_never("bank.example.org")
    if how == "shut":
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.freedesktop.secrets", "/org/freedesktop/secrets", "org.freedesktop.Secret.Service", "Lock",
                      GLib.Variant("(ao)", (["/org/freedesktop/secrets/collection/login"],)), None, 0, 5000, None)


def run(state):
    from kitebrowser import app, keeper, passpages, signin, ui
    keeper.Gate._question = staticmethod(lambda answered: answered(True))
    sys.argv[1:2] = []

    def later(act, ms=1800):
        shown = ui.Browse.show

        def show(self, tab):
            shown(self, tab)
            ui.Browse.show = shown
            GLib.timeout_add(ms, lambda: act(self) and False)
        ui.Browse.show = show
    if state in ("offer", "update"):
        attempt = signin.Attempt("example.org", "login", "anna@example.org", "x", "")
        later(lambda b: b.show_offer(keeper.Offer(b, attempt, [{"id": "1", "name": "anna@example.org"}] if state == "update" else [])))
    elif state == "downloads":
        def fill(b):
            from kitebrowser import downloads
            folder, now = downloads.folder(), time.time()
            os.makedirs(folder, exist_ok=True)
            with open(folder + "/Programme 2027.pdf", "wb") as f:
                f.write(b"%PDF-1.4\n" + b"x" * 420000)
            for ago, host, url, name, size, how, why in (
                    (60, "kitefestival.test", "", "Programme 2027.pdf", 420009, "done", ""), (3600, "maps.test", "https://maps.test/a", "Harbour, the whole map.zip", 73400320, "running", ""),
                    (7200, "recipes.test", "https://recipes.test/b", "Soup after the beach.epub", 0, "failed", "the server closed the connection"),
                    (90000, "weather.test", "", "Winds of December.csv", 18220, "done", "")):
                b.app.store.download(None, now - ago, host, url, folder + "/" + name, name, size, how, why)
            b.app.downloads.items = []
            b.app.downloads.load(b.app.store)
            b.app.show_downloads()
        later(fill)
    elif state == "fraud":
        def known(b):
            from kitebrowser import fraud
            f = b.app.filters.fraud
            f.data, f.count = b"".join(sorted(map(fraud.key, ("harbour.test",)))), 1
            b.go("https://harbour.test/")
        later(known)
    elif state == "unsaved":                # a strong password, and a phone that is full
        def full(b):
            def no(_data):
                raise vault.Problem("The phone's storage is full.")
            b.app.keeper.vault._write = no
            b.app.keeper.made(b, signin.Attempt("example.org", "new", "ben@example.org", "x", ""))
        later(full)
    elif state == "list":
        later(lambda b: b.app.show_passwords())
    elif state == "brought":
        def take(b):
            page = passpages.Passwords(b)
            b.window_.push(page)
            rows = [("club%d.test" % n, "anna", "x", "") for n in range(23)]
            GLib.timeout_add(900, lambda: page._take("/none", (0, 0), rows, {"app": 4, "address": 0, "empty": 0, "other": 0, "codes": 2, "broken": 1, "letters": 0, "torn": 0}) and False)
        later(take)
    sys.exit(app.main())


save(sys.argv[2]) if sys.argv[1] == "save" else run(sys.argv[1])
