"""The page to choose a sound: KiteOS's, those of one's own, and songs from Music, each with a
button to listen. For Phone, Contacts, Settings and Clock; what a sound is and where
it is kept: tones.py.

    tonesui.choose(window, "Ringtone", "ring", tones.RINGTONES, sound.tone, now, chosen, volume=0.6)

A tap on a row chooses it (and plays it once), the button at its end only plays. Nothing sounds
longer than the page is there. WINDOW is a km.PhoneWindow."""
import os
import threading

import kitemobile as km
import kiteui
from gi.repository import GLib, Gtk

from . import sound, tones

PLAY, STOP = "media-playback-start-symbolic", "media-playback-stop-symbolic"
PAGE = 40


def choose(window, title, kind, ours, file_of, now, chosen, usual=None, volume=0.6):
    """CHOSEN(value) for each choice. KIND "ring" or "text"; OURS ((name, title), ...); FILE_OF(name) its
    file. USUAL: words for a first row that means "none of its own", with the value ""."""
    page = TonePage(window, title, kind, ours, file_of, now, chosen, usual, volume)
    window.push(page)
    return page


class Listener:
    """One sound at a time, and the button that began it."""

    def __init__(self, volume):
        self.volume, self.player, self.button = volume, None, None

    def play(self, path, button=None):
        self.stop()
        self.player = sound.Player(path, "event", max(0.1, self.volume), loop=False)
        self.button = button
        if button is not None:
            self._look(STOP)
        self.player.on_end = self.stop

    def toggle(self, path, button):
        self.stop() if self.button is button else self.play(path, button)

    def _look(self, icon):
        self.button.image.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        km.set_name(self.button, ("Stop" if icon == STOP else "Listen to") + self.button.what)

    def stop(self):
        player, self.player = self.player, None
        if player is not None:
            player.on_end = None
            player.stop()
        if self.button is not None:
            self._look(PLAY)
            self.button = None


class Listening(km.Page):
    """A page with rows one can listen to."""

    def __init__(self, title, volume, **how):
        super().__init__(title, **how)
        self.listener = Listener(volume)
        self.on_left = self.listener.stop
        self.connect("unmap", lambda *_: self.listener.stop())

    def row(self, title, path, on_tap, ticked=None, second=None):
        """TICKED: None for a row without a tick."""
        button = km.IconButton(PLAY, "Listen to " + title)
        button.what = " " + title
        button.connect("clicked", lambda *_: self.listener.toggle(path, button))
        tick = None
        if ticked is not None:
            tick = kiteui.icon_image("object-select-symbolic", 24)
            kiteui.add_class(tick, "km-tick")
            tick.set_opacity(1.0 if ticked else 0.0)
        row = km.Row(title, second, icon=tick, control=button if path else None, on_activate=on_tap, chevron=False)
        km.set_name(row, ", ".join(w for w in (title, second, "chosen" if ticked else None) if w))
        return row


class TonePage(Listening):
    def __init__(self, window, title, kind, ours, file_of, now, chosen, usual, volume):
        super().__init__(title, volume)
        self.of, self.kind, self.ours, self.file_of, self.now, self.chosen, self.usual = window, kind, ours, file_of, now, chosen, usual
        self.build()

    def build(self):
        self.listener.stop()
        self.clear()
        if self.usual:
            self.add(km.Card(self.row(self.usual, None, lambda: self.pick("", None), ticked=not self.now)))
        self.add(km.Section("KiteOS"), km.Card(*[
            self.row(title, self.file_of(name), lambda n=name: self.pick(n, self.file_of(n)), ticked=self.now == name) for name, title in self.ours]))
        own = tones.own(self.kind)
        self.add(km.Section("Your own"))
        card = km.Card()
        for path, title in own:
            row = self.row(title, path, lambda p=path: self.pick(p, p), ticked=self.now == path)
            box = row.get_child()                       # a list row has no window to feel a finger with
            row.remove(box)
            holder = Gtk.EventBox(visible_window=False)
            holder.add(box)
            km.on_long_press(holder, lambda p=path, t=title: self.menu(p, t))
            row.add(holder)
            row.connect("popup-menu", lambda *_a, p=path, t=title: self.menu(p, t) or True)
            card.add_row(row)
        card.add_row(km.Row("Add a song from Music", icon="list-add-symbolic", on_activate=lambda: self.of.push(SongPage(self))))
        self.add(card, km.Label("The first %d seconds of a song are copied, so it rings even when the song is deleted.%s"
                                % (tones.SECONDS[self.kind], " Hold one of your own to delete it." if own else ""), use="second", lines=4))
        self.column.show_all()

    def pick(self, value, path):
        self.now = value
        self.chosen(value)
        self.build()
        if path:
            self.listener.play(path)

    def menu(self, path, title):
        def delete():
            os.replace(path, path + ".gone")
            before = self.now
            if self.now == path:
                self.now = "" if self.usual else self.ours[0][0]
                self.chosen(self.now)
            self.build()

            def back():
                os.replace(path + ".gone", path)
                if before == path:
                    self.now = path
                    self.chosen(path)
                self.build()
            self.of.snack("%s deleted" % title, undo=back, on_final=lambda: os.path.exists(path + ".gone") and os.unlink(path + ".gone"))
        km.ActionSheet(self.of, title, [("edit-delete-symbolic", "Delete", delete, "danger")]).open()


class SongPage(Listening):
    """Music's songs, by title, with a field to search."""

    def __init__(self, tone_page):
        self.field = km.SearchField("Songs and artists")
        super().__init__("Choose a song", tone_page.listener.volume, top=self.field)
        self.to, self.songs, self.limit, self.there, self.busy = tone_page, None, PAGE, False, False
        self.field.connect("search-changed", lambda *_: self.look(PAGE))
        self.scroller.get_vadjustment().connect("value-changed", self.near_end)
        self.set_state("loading")
        self.on_shown = self.read

    def aside(self, work, done):
        """WORK on a thread, DONE(its result or the error) here if the page is still there."""
        def run():
            try:
                result = work()
            except Exception as e:                      # noqa: BLE001 - DONE says it
                result = e
            GLib.idle_add(lambda: (self.get_parent() is not None and done(result)) and False)
        threading.Thread(target=run, daemon=True).start()

    def read(self):
        def there(songs):
            self.songs = songs if isinstance(songs, list) else []
            self.look(PAGE)
        self.aside(tones.songs, there)

    def look(self, limit):
        if self.songs is None:
            return
        self.limit = limit
        words = self.field.get_text().casefold().split()
        found = [s for s in self.songs if all(w in (s[1] + " " + s[2]).casefold() for w in words)]
        self.there = len(found) > limit
        self.listener.stop()
        self.clear()
        if not found:
            self.set_state("empty", "No song found" if self.songs else "No music on this phone",
                           "" if self.songs else "Put songs into the folder Music, then they are here, too.", icon="folder-music-symbolic")
            return
        self.set_state("ready")
        self.add(km.Card(*[self.row(title, path, lambda p=path, t=title: self.take(p, t), second=artist or None) for path, title, artist in found[:limit]]))
        self.column.show_all()

    def near_end(self, adj):
        if self.there and adj.get_value() > adj.get_upper() - 2 * adj.get_page_size():
            self.there = False

            def longer():
                value = adj.get_value()
                self.look(self.limit + PAGE)
                GLib.idle_add(lambda: adj.set_value(value) and False)
                return False
            GLib.idle_add(longer)

    def take(self, path, title):
        if self.busy:
            return
        self.busy = True
        self.listener.stop()
        self.to.of.snack("Copying %s…" % title)

        def done(result):
            self.busy = False
            if isinstance(result, str):
                self.to.of.pop()
                self.to.pick(result, result)
            elif isinstance(result, OSError):
                self.to.of.snack("Not copied: the phone's storage is full" if not isinstance(result, FileNotFoundError) else "This song is gone")
            elif isinstance(result, tones.TooMany):
                self.to.of.snack("%d are enough: delete one of your own first" % tones.MOST)
            else:
                self.to.of.snack("This phone cannot play that song")
        self.aside(lambda: tones.take(path, title, self.to.kind), done)
