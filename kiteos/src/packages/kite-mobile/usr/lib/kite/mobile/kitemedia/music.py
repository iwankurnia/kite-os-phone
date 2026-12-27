"""Music on a phone (docs/design/screens/Music): Songs, Albums, Artists and the
queue, a small player over the foot of each page, and the player itself.

The library, the queue, GStreamer and the media controls (MPRIS: the shade,
the lock screen, a headset) are kite-music's MusicApp, unchanged; this window
answers to the same calls as the laptop's.

Out of sight it draws nothing: the clock that moves the slider stops
(`out_of_sight`), the song goes on. Closed while a song plays, the song goes on
too, with the shade's card as the remote.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk  # noqa: E402

from kiteapps import music  # noqa: E402
from kitefiles import trash as bin_  # noqa: E402
from kitemobile import metrics  # noqa: E402

from . import away, called, look, plug, plural, share, space  # noqa: E402
from .form import Sight, snack_over_foot  # noqa: E402
from .longlist import ROWS, TILES, Look, LongList  # noqa: E402
from .parts import FootPage, Note, letter_surface, number_surface, symbol_surface  # noqa: E402
from .pictures import Pictures  # noqa: E402

TABS = [("songs", "Songs"), ("albums", "Albums"), ("artists", "Artists"), ("queue", "Queue")]
SLEEP = [(0, "Off"), (15, "15 minutes"), (30, "30 minutes"), (60, "1 hour"), (-1, "At the end of this song")]


class Song:
    """A row of a list: the library's track (a dict cannot be told apart by identity in a set)."""
    __slots__ = ("track", "index")

    def __init__(self, track, index=0):
        self.track, self.index = track, index


class Group:
    """An album or an artist."""
    __slots__ = ("kind", "data")

    def __init__(self, kind, data):
        self.kind, self.data = kind, data


class _Volume:
    """MPRIS sets the volume through the laptop window's slider."""

    def __init__(self, app):
        self.app = app

    def get_value(self):
        return self.app.volume * 100

    def set_value(self, value):
        self.app.set_volume(value / 100.0)


class _Pace:
    """What the laptop's one-second tick (kiteapps/ticker.py) waits for: that the window was painted. What moves, the small
    player or the page of the song, asks for its own paint; the window need not be drawn whole each second."""

    def __init__(self, window):
        self.connect, self.get_realized, self.get_frame_clock = window.connect, window.get_realized, window.get_frame_clock

    def queue_draw(self):
        pass


class MusicWindow(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Music")
        look()
        self.app = app
        self.page = "albums"
        self.out_of_sight = False
        self.playing = False
        self.track = None
        self.seconds = 0.0
        self.elapsed = _Pace(self)
        self.modes = (False, "off")
        self.can = (False, False)
        self.sleep = (0, 0)                     # (minutes or -1, the timer)
        self.volume = _Volume(app)
        self.plug = plug.Plug(app.pause)        # headphones pulled out
        app.settings.setdefault("background", True)     # closed while playing: it plays on, as phones do
        app.volume = 1.0                        # one loudness on a phone, its own
        app.engine.set_volume(1.0)
        self.pics = Pictures(Gdk.Display.get_default().get_monitor(0).get_scale_factor())
        self.player = None
        self.shuffle_button = self
        self.set_tabs(TABS, {"songs": lambda: SongsPage(self), "albums": lambda: AlbumsPage(self),
                             "artists": lambda: ArtistsPage(self), "queue": lambda: QueuePage(self)}, on_change=self._tab, ahead=True)
        self.sight = Sight(self, self._front)
        snack_over_foot(self.kite_phone)
        self.connect("delete-event", lambda *_: app.window_closing())

    # -- what MusicApp asks of a window
    def show_modes(self, shuffle, repeat):
        self.modes = (shuffle, repeat)
        if self.player:
            self.player.show_modes()

    def show_volume(self, _muted):
        """The phone's volume keys and their panel."""

    def set_active(self, on):                   # MPRIS: `window.shuffle_button.set_active`
        self.app.set_shuffle(on)
        self.show_modes(self.app.queue.shuffle, self.app.queue.repeat)

    def refresh(self):
        """The library has changed."""
        for page in self.every_page():
            if hasattr(page, "stale"):
                page.stale = True
                if page.get_mapped():
                    page.fill_in()

    def show_page(self, page, keep_detail=False):
        if page in dict(TABS) and not keep_detail:
            self.show_tab(page)

    def refresh_queue(self):
        page = self.kite_phone.tab_pages.get("queue")
        if page is not None:
            page.fill_in()

    def show_now(self, track, playing, can_prev, can_next):
        changed = (track or {}).get("path") != (self.track or {}).get("path")
        self.track, self.can = track, (can_prev, can_next)
        if changed:
            self.seconds = 0.0
            for page in self.every_page():
                if isinstance(getattr(page, "longs", None), LongList) and page.longs.get_mapped():
                    page.longs.update()
        self.show_playing(playing)
        if self.player:
            self.player.show_track()

    def show_playing(self, playing):
        self.playing = playing
        self.plug.watch(playing)
        for page in self.every_page():
            if isinstance(page, FootPage):
                self.mini(page)
        if self.player:
            self.player.show_playing()

    def show_position(self, seconds):
        self.seconds = seconds
        if self.out_of_sight:
            return
        page = self.stack.top_page()
        if page is self.player:
            self.player.show_position()
        elif isinstance(page, FootPage):
            self.mini(page)

    # -- pages
    def every_page(self):
        tabs = list(self.kite_phone.tab_pages.values())
        return tabs + [p for p in self.stack.pages if p not in tabs]

    def _tab(self, page):
        self.page = page

    def _front(self, seen):
        """Out of sight nothing is drawn and no clock runs."""
        self.out_of_sight = not seen
        self.app.update_tick()
        if seen and self.playing and self.app.engine is not None:
            self.show_position(self.app.engine.position())

    def mini(self, page):
        """The small player over PAGE's foot."""
        note = page.bars.get("player")
        if self.track is None:
            page.foot_bar("player", None)
            return
        if note is None:
            play = km.IconButton("media-playback-start-symbolic", "Play", self.app.play_pause)
            note = Note(Art(self, metrics.PICTURE, metrics.ROUND_INNER), "", on_tap=self.open_player, buttons=[
                play, km.IconButton("media-skip-forward-symbolic", "Next", self.app.next)])
            note.play, note.says = play, "Open the player: "
            page.foot_bar("player", note)
        t = self.track
        note.set_words(t.get("title") or "", artist_of(t))
        note.image.show_art(t.get("art"))
        set_symbol(note.play, *(("media-playback-pause-symbolic", "Pause") if self.playing else
                                ("media-playback-start-symbolic", "Play")))
        note.set_part(min(1.0, self.seconds / t["duration"]) if t.get("duration") else 0.0)

    def open_player(self):
        if self.player is None:
            self.player = PlayerPage(self)
            self.player.on_left = lambda: setattr(self, "player", None)
            self.push(self.player)

    def cover(self, path, side, done):
        """A square cover, SIDE across, or None until it is there."""
        if not path:
            return None
        px = side * self.pics.scale

        def make():
            from kitefiles import thumbs
            _format, w, h = GdkPixbuf.Pixbuf.get_file_info(path)
            if thumbs.too_large(path, reduced=True) or max(w, h) > 8 * min(w, h):
                return None                     # a cover comes with the song, from anybody
            k = px / float(max(1, min(w, h)))
            pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, int(w * k + 0.5), int(h * k + 0.5), True)
            w, h = pix.get_width(), pix.get_height()
            edge = min(w, h)
            return pix.new_subpixbuf((w - edge) // 2, (h - edge) // 2, edge, edge).copy()
        return self.pics.get((path, side), make, lambda _k: done())

    def play(self, tracks, index=0, shuffle=None):
        self.app.play_list([t["path"] for t in tracks], index, shuffle=shuffle)

    # -- the menu of songs
    def songs_menu(self, title, tracks, queue_index=None):
        app = self.app
        paths = [t["path"] for t in tracks]
        one = tracks[0] if len(tracks) == 1 else None
        actions = [("media-skip-forward-symbolic", "Play next", lambda: (app.play_next(paths), self.snack("Plays next"))),
                   ("view-list-symbolic", "Add to the queue", lambda: (app.add_to_queue(tracks), self.snack("Added to the queue")))]
        if queue_index is not None:
            actions = [("list-remove-symbolic", "Take out of the queue", lambda: self.unqueue(queue_index))]
        if one:
            actions += [None,
                        ("media-optical-symbolic", "Go to the album", lambda: self.go_to("album", music.album_key(one))),
                        ("avatar-default-symbolic", "Go to the artist",
                         lambda: self.go_to("artist", one.get("album_artist") or music.UNKNOWN_ARTIST))]
        actions += [None, ("send-to-symbolic", "Share", lambda: share.files(self, paths))]
        if one:
            actions += [("folder-open-symbolic", "Show in Files", lambda: app.show_folder(one["path"])),
                        ("edit-delete-symbolic", "Move to the trash", lambda: self.throw_away(one))]
        km.ActionSheet(self, title, actions).open()

    def unqueue(self, index):
        app, was = self.app, self.app.queue.state()
        was = {k: list(v) if isinstance(v, list) else v for k, v in was.items()}
        app.remove_from_queue(index)

        def back():
            playing = app.queue.current()
            app.queue.restore(was)
            if app.queue.current() != playing and playing in app.queue.items:
                app.queue.pos = app.queue.order.index(app.queue.items.index(playing))
            app.queue_changed()
        self.snack("Taken out of the queue", undo=back)

    def throw_away(self, track):
        path = track["path"]
        thrown = away.throw(self, path)
        if thrown is None:
            return
        if self.app.current_path() == path:
            self.app.next()
        self.app.library.pop(path, None)
        self.refresh()

        def back():
            try:
                bin_.restore(thrown)
            except OSError as e:
                km.message(self, "Could not put it back", e.strerror or str(e))
            self.app.library[path] = track
            self.refresh()
        if thrown is True:
            self.snack("Deleted “%s”" % track.get("title"))
        else:
            self.snack("Moved “%s” to the trash" % track.get("title"), undo=back)

    def go_to(self, kind, key):
        tracks = self.app.tracks()
        for data in music.albums(tracks) if kind == "album" else music.artists(tracks):
            if (data["key"] if kind == "album" else data["name"]) == key:
                if self.stack.top_page() is self.player:
                    self.pop()
                self.push(GroupPage(self, kind, data))
                return

    # -- sleep
    def set_sleep(self, minutes):
        if self.sleep[1]:
            GLib.source_remove(self.sleep[1])
        self.sleep = (minutes, GLib.timeout_add_seconds(minutes * 60, self._slept) if minutes > 0 else 0)
        self.app.stop_after_this(minutes < 0)       # the song's own end is heard, with the screen off too

    def stopped_after_this(self):
        self.sleep = (0, 0)

    def _slept(self):
        self.sleep = (0, 0)
        self.app.pause()
        return False

    def choose_sleep(self):
        km.choose(self, "Stop playing", [(m, words) for m, words in SLEEP], self.sleep[0], self.set_sleep)

    # -- the library's folders
    def show_folders(self):
        self.push(FoldersPage(self))

    def menu(self):
        app = self.app
        km.ActionSheet(self, "Music", [
            ("folder-music-symbolic", "Folders with music", self.show_folders),
            ("view-refresh-symbolic", "Look for new songs", app.rescan),
            ("weather-clear-night-symbolic", "Stop playing" + ("" if not self.sleep[0] else ": is set"), self.choose_sleep)]).open()


def artist_of(track):
    return "" if track.get("artist") in (None, "", music.UNKNOWN_ARTIST) else track["artist"]


def set_symbol(button, icon, name):
    """Another symbol on an IconButton that keeps its place."""
    if getattr(button, "kk_symbol", None) != icon:
        button.kk_symbol = icon
        size = button.image.get_pixel_size()
        button.image.set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        button.image.set_pixel_size(size)
        km.set_name(button, name)


class Art(Gtk.DrawingArea):
    """A cover, or a note where there is none. SIZE 0: as large a square as
    there is room for, in the middle."""

    def __init__(self, window, size, radius):
        super().__init__()
        self.music, self.size, self.radius = window, size, radius
        self.path, self.surface = None, None
        if size:
            self.set_size_request(size, size)
            self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self._draw)

    def show_art(self, path):
        if path != self.path:
            self.path = path
            self.queue_draw()

    def _draw(self, _w, cr):
        from kitemobile import glass
        width, height = self.get_allocated_width(), self.get_allocated_height()
        side = min(width, height)
        x, y = (width - side) // 2, (height - side) // 2
        glass.outline(cr, x, y, side, side, self.radius, self.radius)
        cr.clip()
        surface = self.music.cover(self.path, self.size or 328, self.queue_draw) if self.path else None
        if surface is None:
            found, c = self.get_style_context().lookup_color("theme_fg_color")
            cr.set_source_rgba(c.red, c.green, c.blue, 0.08)
            cr.paint()
            small = metrics.ICON if side < 100 else 2 * metrics.TILE
            note = symbol_surface(self, "audio-x-generic-symbolic", small)
            if note is not None:
                cr.set_source_surface(note, x + (side - small) / 2.0, y + (side - small) / 2.0)
                cr.paint()
            return False
        k = side / (surface.get_width() / surface.get_device_scale()[0])
        cr.translate(x, y)
        cr.scale(k, k)
        cr.set_source_surface(surface, 0, 0)
        cr.paint()
        return False


# ------------------------------------------------------------ lists --
class MusicPage(FootPage):
    """A page with a LongList of Songs or Groups. sections() gives what is in
    it; `stale` when the library has changed since."""
    kind = ROWS

    def __init__(self, window, title, subtitle=None, top=None, actions=()):
        super().__init__(title, order=("player",), subtitle=subtitle, top=top, actions=actions)
        self.music, self.app = window, window.app
        self.stale = True
        self.numbered = False
        self.head_box = None
        self.make()
        self.longs = LongList(self.scroller, self.describe, self.tapped, self.menu, self.menu if self.kind == ROWS else None,
                              kind=self.kind, columns=2, ratio=1.0)
        self.add(self.longs)
        self.connect("map", lambda *_: self.stale and self.fill_in())
        self.fill_in()

    def make(self):
        """What stands over the list."""

    def sections(self):
        raise NotImplementedError

    def fill_in(self):
        self.stale = False
        found = self.sections()
        self.longs.set_sections(found)
        if self.longs.sections:
            self.set_state("ready")
        elif self.app.scanning and not self.app.library:
            self.set_state("loading", "Looking for music")
        else:
            self.nothing()
        self.music.mini(self)

    def nothing(self):
        self.set_state("empty", "No music yet", "Copy songs into the Music folder, or say where they are.",
                       "folder-music-symbolic", ("Folders with music", self.music.show_folders))

    def describe(self, item):
        if isinstance(item, Group):
            return self._group(item)
        t = item.track
        playing = self.music.track is not None and t["path"] == self.music.track["path"]
        second = " · ".join(p for p in (artist_of(t), "" if self.numbered else t.get("album") if t.get("album") !=
                                        music.UNKNOWN_ALBUM else "", music.fmt_time(t.get("duration"))) if p)
        picture = self.music.cover(t.get("art"), metrics.PICTURE, lambda: self.longs.update(item)) if not self.numbered else None
        symbol = number_surface(self, t["track"]) if self.numbered and t.get("track") else \
            symbol_surface(self, "audio-x-generic-symbolic", metrics.ICON)
        return Look(t.get("title") or "", second, picture, full=not self.numbered, marked=playing, symbol=symbol)

    def _group(self, item):
        g = item.data
        if item.kind == "artist":
            return Look(g["name"], "%s · %s" % (plural(len(g["albums"]), "album"), plural(len(g["tracks"]), "song")),
                        letter_surface(g["name"], scale=self.music.pics.scale))
        return Look(g["title"], g["artist"], self.music.cover(g["art"], 160, lambda: self.longs.update(item)), full=True,
                    symbol=symbol_surface(self, "audio-x-generic-symbolic", metrics.TILE))

    def tapped(self, item):
        if isinstance(item, Group):
            self.music.push(GroupPage(self.music, item.kind, item.data))
        else:
            songs = [i.track for i in self.longs.items() if isinstance(i, Song)]
            self.music.play(songs, songs.index(item.track))

    def menu(self, item):
        if isinstance(item, Group):
            self.music.songs_menu(item.data.get("title") or item.data.get("name"), item.data["tracks"])
        else:
            self.music.songs_menu(item.track.get("title"), [item.track])


def two_buttons(first, second):
    """Side by side, sharing the width."""
    box = Gtk.Box(spacing=space.CARD_GAP, homogeneous=True)
    for icon, words, callback, kind in (first, second):
        # with large type the words alone: "Shuffle" says it, half of it does not
        button = km.BigButton(words, callback, icon=icon if metrics.text_scale() <= metrics.CUT_SCALE else None, kind=kind)
        box.pack_start(button, True, True, 0)
    return box


class TabPage(MusicPage):
    def __init__(self, window, title):
        super().__init__(window, title, actions=[km.IconButton("edit-find-symbolic", "Search", self.search),
                                                 km.IconButton("view-more-symbolic", "More", window.menu)])

    def search(self):
        self.music.push(SearchPage(self.music))


class SongsPage(TabPage):
    def __init__(self, window):
        super().__init__(window, "Songs")

    def make(self):
        self.head_box = two_buttons(("media-playback-start-symbolic", "Play", lambda: self.play(False), "main"),
                                    ("media-playlist-shuffle-symbolic", "Shuffle", lambda: self.play(True), "plain"))
        self.add(self.head_box)

    def play(self, shuffle):
        songs = [i.track for i in self.longs.items()]
        if songs:
            self.music.play(songs, 0, shuffle)

    def sections(self):
        songs = music.songs(self.app.tracks())
        self.set_subtitle("%s · %s" % (plural(len(songs), "song"), music.total_time(songs)) if songs else "")
        return [(None, [Song(t) for t in songs])]


class AlbumsPage(TabPage):
    kind = TILES

    def __init__(self, window):
        super().__init__(window, "Albums")

    def make(self):
        SongsPage.make(self)

    def play(self, shuffle):
        songs = [t for i in self.longs.items() for t in i.data["tracks"]]
        if songs:
            self.music.play(songs, 0, shuffle)

    def sections(self):
        albums = music.albums(self.app.tracks())
        self.set_subtitle(plural(len(albums), "album") if albums else "")
        return [(None, [Group("album", a) for a in albums])]


class ArtistsPage(TabPage):
    def __init__(self, window):
        super().__init__(window, "Artists")

    def sections(self):
        artists = music.artists(self.app.tracks())
        self.set_subtitle(plural(len(artists), "artist") if artists else "")
        return [(None, [Group("artist", a) for a in artists])]


class QueuePage(TabPage):
    def __init__(self, window):
        super().__init__(window, "Queue")
        self.actions.get_children()[0].destroy()
        self.actions.pack_start(km.IconButton("edit-clear-all-symbolic", "Empty the queue", self.empty), False, False, 0)
        self.actions.show_all()
        self.actions.reorder_child(self.actions.get_children()[-1], 0)

    def sections(self):
        view = self.app.queue.view()
        tracks = [self.app.track_for(p) for p in view]
        self.set_subtitle("%s · %s" % (plural(len(tracks), "song"), music.total_time(tracks)) if tracks else "")
        at = max(0, self.app.queue.pos)
        items = [Song(t, i) for i, t in enumerate(tracks)]
        return [("Played", items[:at]), ("Now", items[at:at + 1]), ("Next", items[at + 1:])]

    def nothing(self):
        self.set_state("empty", "Nothing in the queue", "Songs that you play line up here.", "view-list-symbolic")

    def tapped(self, item):
        self.app.jump(item.index)
        self.fill_in()

    def menu(self, item):
        self.music.songs_menu(item.track.get("title"), [item.track], queue_index=item.index)

    def empty(self):
        app = self.app
        if not len(app.queue):
            return
        was = {k: list(v) if isinstance(v, list) else v for k, v in app.queue.state().items()}
        app.clear_queue()

        def back():
            app.queue.restore(was)
            app.queue_changed()
        self.music.snack("The queue is empty", undo=back)


class GroupPage(MusicPage):
    """An album, or an artist with their albums and songs."""

    def __init__(self, window, kind, data):
        self.group, self.data = kind, data
        super().__init__(window, data.get("title") or data.get("name"), data["artist"] if kind == "album" else
                         "%s · %s" % (plural(len(data["albums"]), "album"), plural(len(data["tracks"]), "song")),
                         actions=[km.IconButton("view-more-symbolic", "More", self.group_menu)])

    def make(self):
        self.numbered = self.group == "album"
        if self.group == "album":
            art = Art(self.music, 0, metrics.ROUND_TILE)
            art.set_size_request(-1, 200)
            art.show_art(self.data["art"])
            words = " · ".join(p for p in (str(self.data["year"]) if self.data["year"] else "",
                                           plural(len(self.data["tracks"]), "song"), music.total_time(self.data["tracks"])) if p)
            self.add(art, km.Label(words, xalign=0.5, use="second"))
        self.add(two_buttons(("media-playback-start-symbolic", "Play", lambda: self.music.play(self.data["tracks"]), "main"),
                             ("media-playlist-shuffle-symbolic", "Shuffle", lambda: self.music.play(self.data["tracks"], 0, True),
                              "plain")))

    def sections(self):
        fresh = music.albums(self.app.tracks()) if self.group == "album" else music.artists(self.app.tracks())
        key = "key" if self.group == "album" else "name"
        self.data = next((d for d in fresh if d[key] == self.data[key]), dict(self.data, tracks=[], albums=[]))
        if self.group == "album":
            return [(None, [Song(t) for t in self.data["tracks"]])]
        return [(a["title"], [Song(t) for t in a["tracks"]]) for a in self.data["albums"]]

    def nothing(self):
        self.set_state("empty", "These songs are gone", "They were moved or deleted.", "folder-music-symbolic",
                       ("Go back", self.music.back))

    def group_menu(self):
        self.music.songs_menu(self.title_label.get_text(), self.data["tracks"])


class SearchPage(MusicPage):
    def __init__(self, window):
        self.field = km.SearchField("Songs, albums, artists", self.typed)
        self.query = ""
        super().__init__(window, "Search", top=self.field)
        self.on_shown = lambda: self.field.grab_focus()
        self.field.connect("stop-search", lambda *_: window.back())

    def typed(self, text):
        self.query = text
        self.fill_in()

    def sections(self):
        if not self.query.strip():
            return []
        found = music.search(self.app.tracks(), self.query)
        words = self.query.casefold().split()

        def named(text):
            return all(w in (text or "").casefold() for w in words)
        artists = [a for a in music.artists(found) if named(a["name"])]
        albums = [a for a in music.albums(found) if named(a["title"])]
        return [("Artists", [Group("artist", a) for a in artists[:5]]), ("Albums", [Group("album", a) for a in albums[:10]]),
                ("Songs", [Song(t) for t in music.songs(found)])]

    def _group(self, item):
        if item.kind == "artist":
            return super()._group(item)
        g = item.data
        return Look(g["title"], g["artist"], self.music.cover(g["art"], metrics.PICTURE, lambda: self.longs.update(item)), full=True,
                    symbol=symbol_surface(self, "audio-x-generic-symbolic", metrics.ICON))

    def nothing(self):
        if self.query.strip():
            self.set_state("empty", "Nothing found", "No song, album or artist has these words.", "edit-find-symbolic")
        else:
            self.set_state("empty", "Search your music", "By song, album, artist or kind of music.", "edit-find-symbolic")


class FoldersPage(km.Page):
    def __init__(self, window):
        super().__init__("Folders with music", foot=km.BigButton("Add a folder", self.add_one))
        self.music, self.app = window, window.app
        self.fill_in()

    def fill_in(self):
        self.clear()
        card = km.Card()
        for folder in self.app.folders():
            inside = sum(1 for t in self.app.tracks() if t["path"].startswith(folder.rstrip("/") + "/"))
            card.add_row(km.Row(called(folder), plural(inside, "song") if os.path.isdir(folder) else
                                "Not there now", icon="folder-music-symbolic",
                                control=km.IconButton("list-remove-symbolic", "Take off this list", lambda f=folder: self.drop(f))))
        self.add(km.Label("Songs in these folders, and in the folders inside them, are in Music.", use="second", lines=4))
        if card.get_children():
            self.add(card)

    def drop(self, folder):
        self.app.remove_folder(folder)
        self.fill_in()

        def back():
            self.app.add_folder(folder)
            self.fill_in()
        self.music.snack("Taken off the list. The songs are still on the phone.", undo=back)

    def add_one(self):
        chooser = Gtk.FileChooserDialog(title="Add a folder", transient_for=self.music,
                                        action=Gtk.FileChooserAction.SELECT_FOLDER)
        chooser.add_button("Cancel", Gtk.ResponseType.CANCEL)
        chooser.add_button("Add", Gtk.ResponseType.OK)
        answer, folder = chooser.run(), chooser.get_filename()
        chooser.destroy()
        if answer == Gtk.ResponseType.OK and folder:
            self.app.add_folder(folder)
            self.fill_in()


# ------------------------------------------------------------ player --
class PlayerPage(km.Page):
    """Cover, words, how far, buttons: one under the other round one axis."""

    def __init__(self, window):
        super().__init__("Playing", scroll=False, actions=[
            km.IconButton("view-list-symbolic", "Queue", self.queue), km.IconButton("view-more-symbolic", "More", self.menu)])
        self.music, self.app = window, window.app
        body = self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.MARGIN)
        for side in ("start", "end", "bottom"):
            getattr(body, "set_margin_" + side)(space.MARGIN)
        self.art = Art(window, 0, metrics.ROUND_TILE)
        body.pack_start(self.art, True, True, 0)
        rest = self.rest = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP, valign=Gtk.Align.CENTER)
        self.song = km.Label("", xalign=0.5, use="head", lines=2)
        self.song.set_justify(Gtk.Justification.CENTER)
        self.artist = km.Label("", xalign=0.5, use="second")
        self.slider = km.Slider(0, 0, 1, 1, name="How far the song is")
        self.held = False
        self.slider.connect("change-value", self._moved)
        self.slider.connect("button-release-event", self._let_go)
        self.slider.connect("state-flags-changed", self._touched)
        times = Gtk.Box()
        self.now, self.total = km.Label("0:00", use="hint"), km.Label("0:00", use="hint", xalign=1.0)
        for label in (self.now, self.total):
            kiteui.add_class(label, "kk-figures")
        times.pack_start(self.now, False, False, 0)
        times.pack_end(self.total, False, False, 0)
        keys = Gtk.Box(spacing=space.MARGIN, halign=Gtk.Align.CENTER)       # as Video's: equal gaps, play in the middle
        self.shuffle = km.IconButton("media-playlist-shuffle-symbolic", "Shuffle: off", self._shuffle)
        self.before = km.IconButton("media-skip-backward-symbolic", "Previous", self.app.previous)
        self.play = km.IconButton("media-playback-start-symbolic", "Play", self.app.play_pause, size=metrics.APP)
        kiteui.add_class(self.play, "kk-play")
        self.after = km.IconButton("media-skip-forward-symbolic", "Next", self.app.next)
        self.repeat = km.IconButton("media-playlist-repeat-symbolic", "Repeat: off", self.app.cycle_repeat)
        for key in (self.shuffle, self.before, self.play, self.after, self.repeat):
            keys.pack_start(key, False, False, 0)
        for part in (self.song, self.artist, self.slider, times, keys):
            rest.pack_start(part, False, False, 0)
        body.pack_start(rest, False, False, 0)
        self.fill(body)
        self.show_track()
        self.show_playing()
        self.show_modes()
        self.across = False
        self.connect("size-allocate", self._sized)

    def _sized(self, _w, area):
        """On its side: the cover at the left margin, all else beside it up to the right one."""
        across = area.width > area.height
        if across != self.across:
            self.across = across
            GLib.idle_add(self._lay, across, max(120, area.height - 160))

    def _lay(self, across, side):
        self.body.set_orientation(Gtk.Orientation.HORIZONTAL if across else Gtk.Orientation.VERTICAL)
        self.body.set_spacing(space.SECTION_GAP if across else space.MARGIN)
        self.art.set_size_request(side if across else -1, -1)
        for part, all_of_it in ((self.art, not across), (self.rest, across)):
            self.body.set_child_packing(part, all_of_it, True, 0, Gtk.PackType.START)
        return False

    def show_track(self):
        t = self.music.track
        if t is None:
            GLib.idle_add(lambda: self.music.stack.top_page() is self and self.music.pop() and False)
            return
        self.song.set_text(t.get("title") or "")
        self.artist.set_text(" · ".join(p for p in (artist_of(t), t.get("album") if t.get("album") != music.UNKNOWN_ALBUM
                                                    else "") if p) or music.UNKNOWN_ARTIST)
        self.art.show_art(t.get("art"))
        length = max(1.0, t.get("duration") or 1.0)
        self.slider.get_adjustment().set_upper(length)
        self.total.set_text(music.fmt_time(t.get("duration")))
        self.before.set_sensitive(True)
        self.after.set_sensitive(self.music.can[1])
        self.show_position()

    def show_playing(self):
        set_symbol(self.play, *(("media-playback-pause-symbolic", "Pause") if self.music.playing else
                                ("media-playback-start-symbolic", "Play")))

    def show_position(self):
        if not self.held:
            self.slider.get_adjustment().set_value(self.music.seconds)
            self.now.set_text(music.fmt_time(self.music.seconds))

    def show_modes(self):
        shuffle, repeat = self.music.modes
        for button, on in ((self.shuffle, shuffle), (self.repeat, repeat != "off")):
            ctx = button.get_style_context()
            (ctx.add_class if on else ctx.remove_class)("kk-on")
        km.set_name(self.shuffle, "Shuffle: on" if shuffle else "Shuffle: off")
        set_symbol(self.repeat, "media-playlist-repeat-song-symbolic" if repeat == "one" else "media-playlist-repeat-symbolic", "")
        km.set_name(self.repeat, {"off": "Repeat: off", "all": "Repeat: all", "one": "Repeat: this song"}[repeat])

    def _shuffle(self):
        self.app.set_shuffle(not self.music.modes[0])
        self.music.show_modes(self.app.queue.shuffle, self.app.queue.repeat)

    # -- the slider: the song jumps when the finger lets go
    def _touched(self, slider, _before):
        held = bool(slider.get_state_flags() & Gtk.StateFlags.ACTIVE)
        if self.held and not held:
            self.app.seek(slider.get_value())
        elif held and not self.held:
            GLib.timeout_add(100, self._follow)
        self.held = held

    def _follow(self):
        self.now.set_text(music.fmt_time(self.slider.get_value()))
        return self.held

    def _moved(self, _slider, _how, value):
        if not self.held:                       # keys, the screen reader
            self.app.seek(max(0, value))
        return False

    def _let_go(self, *_):
        return False

    def queue(self):
        self.music.pop()
        self.music.stack.pop(self.music.stack.pages[0])
        self.music.show_tab("queue")

    def menu(self):
        t = self.music.track
        if t is None:
            return
        km.ActionSheet(self.music, t.get("title"), [
            ("media-optical-symbolic", "Go to the album", lambda: self.music.go_to("album", music.album_key(t))),
            ("avatar-default-symbolic", "Go to the artist",
             lambda: self.music.go_to("artist", t.get("album_artist") or music.UNKNOWN_ARTIST)),
            ("send-to-symbolic", "Share", lambda: share.files(self.music, [t["path"]])),
            ("weather-clear-night-symbolic", "Stop playing", self.music.choose_sleep)]).open()
