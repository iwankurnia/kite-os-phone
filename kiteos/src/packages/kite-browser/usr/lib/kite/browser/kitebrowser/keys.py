"""The key of the saved passwords, in the login keyring (gnome-keyring, which every KiteOS session has and the sign-in
opens). Asked for when it is needed, over an encrypted session of libsecret; nothing here waits, and nothing here ever
makes the keyring ask anybody anything by itself: a shut one is reported as shut."""
import base64
import os
import time

import gi

from gi.repository import Gio, GLib

from .vault import LOCKED, NONE, OPEN

LABEL = "Key of the browser's saved passwords"
SECONDS = 10                    # a keyring that does not answer is none
UNLOCKER = "org.gnome.keyring.InternalUnsupportedGuiltRiddenInterface"      # (GNOME's own sign-in uses it, too)


def _secret():
    gi.require_version("Secret", "1")
    from gi.repository import Secret
    return Secret


def _schema(Secret):
    text = Secret.SchemaAttributeType.STRING
    return Secret.Schema.new("org.kiteos.Browser.Passwords", Secret.SchemaFlags.NONE, {"use": text, "name": text})


class Keyring:
    def _start(self, then, failed):
        """THEN(Secret, service, cancellable, end): what END is called with goes to the asker, once."""
        over, stop, timer = [], Gio.Cancellable(), [0]

        def end(*answer):
            if not over:
                over.append(True)
                if timer[0]:
                    GLib.source_remove(timer[0])
                    timer[0] = 0
                failed(*answer)

        def late():
            timer[0] = 0
            stop.cancel()
            end(NONE, None, None)
            return False
        try:
            Secret = _secret()
        except (ImportError, ValueError):
            return end(NONE, None, None)
        timer[0] = GLib.timeout_add_seconds(SECONDS, late)

        def got(_source, result):
            try:
                service = Secret.Service.get_finish(result)
            except GLib.Error:
                return end(NONE, None, None)
            then(Secret, service, stop, end)
        return Secret.Service.get(Secret.ServiceFlags.OPEN_SESSION, stop, got)

    def get(self, name, done):
        """DONE(state, name, key). NAME: the file's key (8 bytes), or None for the one there is. A key of None with
        "open": the keyring is open and has none."""
        def search(Secret, service, stop, end):
            wanted = {"use": "saved passwords"}
            if name is not None:
                wanted["name"] = name.hex()

            def found(_service, result):
                try:
                    items = service.search_finish(result)
                except GLib.Error:
                    return end(NONE, None, None)
                newest = sorted(items, key=lambda item: -item.get_created())
                for item in newest:
                    value = None if item.get_locked() else item.get_secret()
                    try:
                        key = base64.b64decode(value.get_text() or "") if value is not None else b""
                        mine = bytes.fromhex(item.get_attributes().get("name", ""))
                    except (ValueError, TypeError):
                        continue
                    if len(key) == 32 and len(mine) == 8:
                        return end(OPEN, mine, key)
                if any(item.get_locked() for item in newest):
                    return end(LOCKED, None, None)
                return Secret.Collection.for_alias(service, Secret.COLLECTION_DEFAULT, Secret.CollectionFlags.NONE, stop, whole)

            def whole(_source, result):
                try:
                    ring = Secret.Collection.for_alias_finish(result)
                except GLib.Error:
                    ring = None
                end(NONE if ring is None else LOCKED if ring.get_locked() else OPEN, None, None)
            flags = Secret.SearchFlags.ALL | Secret.SearchFlags.LOAD_SECRETS
            service.search(_schema(Secret), wanted, flags, stop, found)
        self._start(search, done)

    def make(self, done):
        """A new key, kept and read back before anybody uses it."""
        name, key = os.urandom(8), os.urandom(32)

        def read_back(state, ident, again):
            done(state, ident, again) if state != OPEN or again == key else done(NONE, None, None)

        def store(Secret, _service, stop, end):
            def stored(_source, result):
                try:
                    fine = Secret.password_store_finish(result)
                except GLib.Error:
                    fine = False
                end(OPEN if fine else NONE, None, None)
            Secret.password_store(_schema(Secret), {"use": "saved passwords", "name": name.hex()}, Secret.COLLECTION_DEFAULT, LABEL,
                                  base64.b64encode(key).decode(), stop, stored)

        def kept(state, _ident, _key):
            self.get(name, read_back) if state == OPEN else done(state, None, None)

        def looked(state, _ident, _key):        # (a shut keyring would ask by itself, in a window that is not the phone's)
            self._start(store, kept) if state == OPEN else done(state, None, None)
        self.get(name, looked)

    @staticmethod
    def set_aside():
        """Nobody knows any more what opens the login keyring: its file gets another name, and the next sign-in makes a new
        one with the PIN of then. True when there was one."""
        path = os.path.join(GLib.get_user_data_dir(), "keyrings", "login.keyring")
        try:
            os.rename(path, "%s.%s" % (path, time.strftime("old-%Y%m%d-%H%M%S")))
        except OSError:
            return False
        return True

    def unlock(self, password, done):
        """Open the login keyring with PASSWORD, the PIN it was last opened with. DONE(True or False)."""
        def go(Secret, service, stop, end):
            try:
                word = service.encode_dbus_secret(Secret.Value.new(password, -1, "text/plain"))
            except (GLib.Error, TypeError):
                return end(False)

            def ring(_source, result):
                try:
                    found = Secret.Collection.for_alias_finish(result)
                except GLib.Error:
                    found = None
                if found is None:
                    return end(False)
                return service.get_connection().call(
                    service.get_name(), "/org/freedesktop/secrets", UNLOCKER, "UnlockWithMasterPassword",
                    GLib.Variant.new_tuple(GLib.Variant("o", found.get_object_path()), word), None, Gio.DBusCallFlags.NONE, SECONDS * 1000, stop, opened)

            def opened(bus, result):
                try:
                    bus.call_finish(result)
                    end(True)
                except GLib.Error:
                    end(False)
            return Secret.Collection.for_alias(service, Secret.COLLECTION_DEFAULT, Secret.CollectionFlags.NONE, stop, ring)
        self._start(go, lambda *answer: done(answer[0] is True))
