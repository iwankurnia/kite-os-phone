"""Sound Recorder on a phone: the recordings as a list, the red button under the
thumb; one page while it records, one for a recording that is played.

The engine, the player, names, formats and the rescue of a recording that was
cut off are kite-recorder's own (kiteapps.recorder, recorderdata).

A stream that records or plays keeps the app going when another one is in
front (docs/BACKGROUND.md), with the screen off too. Closing the app while it
records stops and saves: nothing asks behind a card that was swiped away.
"""
import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

from kitefiles import trash  # noqa: E402
from kitemobile import metrics  # noqa: E402

from . import launch, plural, share, space  # noqa: E402
from .form import Form, Nothing, Sight, light  # noqa: E402
from .longlist import Look, LongList  # noqa: E402
from .parts import ToolBar, symbol_surface  # noqa: E402
from .shade import Line  # noqa: E402

SKIP = 10                       # s


class Rec:
    """A recording in the list (its place in memory is its identity there)."""

    def __init__(self, facts):
        self.facts = facts


def window(Base, Wave, rd):                 # noqa: N803 - classes
    class PhoneRecorder(Base):
        def _build(self):
            self.phone = Form(self)
            self.now, self.throwing, self.renaming, self.device_names = "record", False, False, []
            for name in ("list", "layout", "format_button", "quality_group", "format_note", "speed_button"):
                setattr(self, name, Nothing())
            self.pages = self                   # `pages.set_visible_child_name(...)`
            self.mic = Nothing()
            self.wave = Wave()
            self.time_label = km.Number("00:00:00")
            self.status = km.Label("", use="second", xalign=0.5)
            self.play_title = km.Label("", use="head", xalign=0.5, lines=2)
            self.play_date = km.Label("", use="second", xalign=0.5)
            self.pos_label, self.len_label = (km.Label("0:00", "kk-figures", use="value") for _ in range(2))
            self.seek = km.Slider(0, 0, 1, 0.1, name="How far the recording is")
            self.seek.connect("change-value", self._seek_changed)
            self.seek.connect("state-flags-changed", self._seek_touched)
            self.play_button = km.IconButton("media-playback-start-symbolic", "Play", self.toggle_play, size=metrics.APP)
            kiteui.add_class(self.play_button, "kk-play")
            self.record_button = self._big_red("Record", self.toggle_record)
            self.pause_button = km.IconButton("media-playback-pause-symbolic", "Pause", self.toggle_pause)
            kiteui.add_class(self.pause_button, "kk-round")
            self.home = self._home()
            self.recording_page = self.play_page = None
            # a microphone that is open while something else is in front: the shade says so and can stop it
            self.line = Line("Sound Recorder", "kite-recorder", on_open=self.present)
            self.sight = Sight(self, lambda _seen: self._tell_shade())
            self.connect("destroy", lambda *_: self.line.close())
            self.phone.push(self.home)

        # -- what the laptop's code asks of things a phone has not
        def set_visible_child_name(self, name):
            self.now = name

        def get_visible_child_name(self):
            return self.now

        @staticmethod
        def _big_red(name, callback):
            button = Gtk.Button()
            button.add(Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER))
            kiteui.add_class(button, "kk-record")
            km.set_name(button, name)
            button.connect("clicked", lambda *_: callback())
            return button

        # -------------------------------------------------------- the list --
        def _home(self):
            """[microphone] (record) [format]: the red button in the middle."""
            self.mic_button = km.IconButton("audio-input-microphone-symbolic", "Microphone", self.choose_mic)
            self.kind_button = km.IconButton("preferences-system-symbolic", "Format", self.choose_format)
            foot = Gtk.Box(spacing=space.MARGIN, halign=Gtk.Align.CENTER)
            for button in (self.mic_button, self.record_button, self.kind_button):
                if button is not self.record_button:
                    kiteui.add_class(button, "kk-round")
                foot.pack_start(button, False, False, 0)
            page = km.Page("Recordings", foot=foot, on_refresh=lambda: (self.refresh_list(), page.refreshed()))
            self.longs = LongList(page.scroller, self.describe, self.open_recording, self.menu, self.menu)
            page.add(self.longs)
            return page

        def describe(self, item):
            rec = item.facts
            length = self.lengths.get((rec["path"], rec["mtime"], rec["size"]))
            facts = [rd.date_text(rec["mtime"])] + ([rd.length_text(length)] if length else [])
            return Look(rec["name"], " · ".join(facts), symbol=symbol_surface(self, "audio-input-microphone-symbolic", metrics.ICON))

        def refresh_list(self, select=None):
            recording = self.engine.path if self.engine is not None else None
            recs = [r for r in rd.list_recordings(self.folder) if r["path"] != recording]
            old = {i.facts["path"]: i for i in self.longs.items()}
            items = []
            for rec in recs:
                item = old.get(rec["path"]) or Rec(rec)
                item.facts = rec
                items.append(item)
            if [i.facts for i in self.longs.items()] != recs or not recs:
                self.longs.set_sections([(None, items)])
            self.longs.update()
            self.home.set_subtitle(plural(len(items), "recording") if items else "")
            if items:
                self.home.set_state("ready")
            else:
                self.home.set_state("empty", "No recordings yet", "Tap the red button and speak, sing or play.",
                                    "audio-input-microphone-symbolic")
            keys = [(r["path"], r["mtime"], r["size"]) for r in recs]
            missing = [k for k in keys if k not in self.lengths]
            if missing:
                kiteui.run_async(lambda: [(k, self._measure(k[0])) for k in missing], self._measured)

        def _measured(self, found):
            for key, seconds in found:
                self.lengths[key] = seconds or 0
            self.longs.update()
            if self.selected and self.player and not self.player.duration():
                self._show_selected()

        def open_recording(self, item):
            self.select_recording(item.facts)
            self.toggle_play()

        def menu(self, item):
            self.selected = item.facts
            km.ActionSheet(self, item.facts["name"], [
                ("send-to-symbolic", "Share", self.share), ("edit-rename-symbolic", "Rename", self.rename),
                ("folder-open-symbolic", "Show in Files", self.show_in_folder), None,
                ("edit-delete-symbolic", "Move to the trash", self.delete)]).open()

        def share(self):
            if self.selected:
                share.files(self, [self.selected["path"]])

        def show_in_folder(self):
            launch.open_files([self.folder], self, "inode/directory")

        # -------------------------------------------------------- playing --
        def select_recording(self, rec):
            if self.throwing or self.renaming and self.play_page is None:
                return                          # renamed from the list: that opens nothing
            super().select_recording(rec)
            if self.play_page is None:
                self.play_page = self._player_page()
                self.phone.pop(self.home)
                self.phone.push(self.play_page)

        def _tell_shade(self):
            state = self.state()
            if self.sight.seen or state not in (rd.RECORDING, rd.PAUSED):
                self.line.close()
                return
            self.line.show("Recording is paused" if state == rd.PAUSED else "Recording sound", "Tap to go back to it.",
                           quiet=True, actions=[("stop", "Stop and save", self.stop_recording)])

        def _player_page(self):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.SECTION_GAP, valign=Gtk.Align.CENTER)
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.SMALL)
            for label in (self.play_title, self.play_date):
                self._free(label)
                words.pack_start(label, False, False, 0)
            line = Gtk.Box(spacing=space.CARD_GAP)
            sides = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.HORIZONTAL)    # the bar stays in the middle
            for widget in (self.pos_label, self.seek, self.len_label):
                self._free(widget)
                line.pack_start(widget, widget is self.seek, True, 0)
                if widget is not self.seek:
                    sides.add_widget(widget)
            self.len_label.set_xalign(1.0)
            keys = Gtk.Box(spacing=space.HEAD_GAP, halign=Gtk.Align.CENTER)
            self.speed_words = km.TextButton(rd.speed_text(self.settings["speed"]), self.choose_speed)
            kiteui.add_class(self.speed_words, "kk-speed")
            km.set_name(self.speed_words, "Speed, %s" % rd.speed_text(self.settings["speed"]))
            self._free(self.play_button)
            for key in (self.speed_words, km.IconButton("media-seek-backward-symbolic", "Back 10 seconds", lambda: self.skip(-SKIP)),
                        self.play_button, km.IconButton("media-seek-forward-symbolic", "On 10 seconds", lambda: self.skip(SKIP)),
                        km.IconButton("media-skip-backward-symbolic", "From the start", lambda: self.skip(None))):
                keys.pack_start(key, False, False, 0)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP)
            kiteui.add_class(card, "kite-card", "km-card", "kk-player")
            card.pack_start(line, False, False, 0)
            card.pack_start(keys, False, False, 0)
            image = kiteui.icon_image("audio-x-generic", metrics.TILE)
            image.show()
            image.set_no_show_all(True)
            words.show_all()
            words.set_no_show_all(True)
            box.pack_start(image, False, False, 0)
            box.pack_start(words, False, False, 0)
            box.pack_start(card, False, False, 0)
            for side in ("start", "end"):
                getattr(box, "set_margin_" + side)(space.MARGIN)
            page = km.Page("Recording", scroll=False, foot=ToolBar([
                ("send-to-symbolic", "Share", self.share), ("edit-rename-symbolic", "Rename", self.rename),
                ("folder-open-symbolic", "In Files", self.show_in_folder), ("edit-delete-symbolic", "Delete", self.delete)]))
            page.fill(km.Scroller(box))         # in the middle, or scrolled where it is higher than the screen
            page.on_left = self._player_left

            def turned(_page, area):
                """On its side the screen has room for the buttons alone: the name goes into the title."""
                across = area.width > area.height
                if words.get_visible() == across:
                    GLib.idle_add(lay, across)

            def lay(across):
                image.set_visible(not across)
                words.set_visible(not across)
                light(card, across, "kk-lying")
                page.set_title(self.play_title.get_text() if across else "Recording")
                return False
            page.connect("size-allocate", turned)
            return page

        @staticmethod
        def _free(widget):
            if widget.get_parent() is not None:
                widget.get_parent().remove(widget)

        def _player_left(self):
            for widget in (self.play_title, self.play_date, self.pos_label, self.seek, self.len_label, self.play_button):
                self._free(widget)              # they are used again; what is left on the page goes with it
            self.play_page = None
            if self.player is not None:
                self.player.stop()
                self._play_state()
            self.selected = None

        def skip(self, step):
            if self.player and self.selected:
                at = 0 if step is None else max(0, min(self.player.position() + step, max(0, self.player.duration() - 0.2)))
                self.player.seek(at)
                self.seek.set_value(at)
                self.pos_label.set_text(rd.length_text(at))

        def choose_speed(self):
            def chosen(speed):
                self.settings["speed"] = speed
                self.save_settings()
                self.speed_words.get_child().set_text(rd.speed_text(speed))
                km.set_name(self.speed_words, "Speed, %s" % rd.speed_text(speed))
                if self.player:
                    self.player.set_rate(speed)
            km.choose(self, "Speed", [(s, rd.speed_text(s)) for s in rd.SPEEDS], self.settings["speed"], chosen)

        def _play_state(self):
            from .music import set_symbol
            playing = bool(self.player and self.player.playing)
            set_symbol(self.play_button, *(("media-playback-pause-symbolic", "Pause") if playing else
                                           ("media-playback-start-symbolic", "Play")))
            self.play_tick.set_running(playing)

        def _seek_touched(self, scale, _before):
            held = bool(scale.get_state_flags() & Gtk.StateFlags.ACTIVE)
            if held != self.dragging:
                self.dragging = held
                if not held and self.player:
                    self.player.seek(scale.get_value())

        # ------------------------------------------------------ recording --
        def _record_page(self):
            for widget in (self.time_label, self.wave, self.status, self.pause_button):
                self._free(widget)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.SECTION_GAP, valign=Gtk.Align.CENTER)
            box.pack_start(self.time_label, False, False, 0)
            box.pack_start(self.wave, False, False, 0)
            box.pack_start(self.status, False, False, 0)
            for side in ("start", "end"):
                getattr(box, "set_margin_" + side)(space.MARGIN)
            foot = Gtk.Box(spacing=space.MARGIN, halign=Gtk.Align.CENTER)
            self.stop_red = self._big_red("Stop and save", self.toggle_record)
            kiteui.add_class(self.stop_red, "recording")
            self.throw_button = km.IconButton("edit-delete-symbolic", "Throw it away", self.throw_away)
            kiteui.add_class(self.throw_button, "kk-round")
            for button in (self.pause_button, self.stop_red, self.throw_button):
                foot.pack_start(button, False, False, 0)
            page = km.Page("New recording", scroll=False, foot=foot)
            page.fill(km.Scroller(box))
            page.quiet_back = True
            page.on_back = lambda: self.phone.snack("It goes on recording until you stop it") or True
            return page

        def start_recording(self):
            """One tap: it records while the page comes in."""
            super().start_recording()
            if self.engine is not None and self.recording_page is None:
                self.recording_page = self._record_page()
                self.phone.push(self.recording_page)
                self._show_state()

        def _off(self):
            if self.recording_page is not None:
                page, self.recording_page = self.recording_page, None
                for widget in (self.time_label, self.wave, self.status, self.pause_button):
                    self._free(widget)
                page.quiet_back = False
                if page in self.phone.stack.pages:
                    self.phone.pop(self.home)

        def _saved(self, path):
            throwing, self.throwing = self.throwing, False
            self._off()
            if throwing:
                self.engine = None
                self._show_state()
                self._to_trash(path)
                return
            super()._saved(path)

        def _failed(self, text):
            self.throwing = False
            self._off()
            return super()._failed(text)

        def throw_away(self):
            if self.engine is not None:
                self.throwing = True
                self.stop_recording()

        def _show_state(self):
            state = self.state()
            paused, over = state == rd.PAUSED, state == rd.STOPPING
            self.status.set_text({rd.RECORDING: "Recording", rd.PAUSED: "Paused", rd.STOPPING: "Saving…"}.get(state, ""))
            if self.recording_page is not None:
                from .music import set_symbol
                set_symbol(self.pause_button, *(("media-record-symbolic", "Go on") if paused else
                                                ("media-playback-pause-symbolic", "Pause")))
                for button in (self.pause_button, self.stop_red, self.throw_button):
                    button.set_sensitive(not over)
                light(self.time_label, paused, "km-second")
            if state == rd.IDLE:
                self.time_label.set_text("00:00:00")
            self.clock.set_running(state == rd.RECORDING)
            if paused:
                self._tick()
            self._tell_shade()

        def _delete(self, *_):
            """Swiped away: what was recorded so far is saved, then the app goes."""
            if self.state() == rd.IDLE:
                return False
            self.close_after = True
            if self.state() != rd.STOPPING:
                self.stop_recording()
            self.hide()
            return True

        # ---------------------------------------------------- what is set --
        def load_mics(self):
            def done(found):
                self.device_names, self.default_mic = found
            kiteui.run_async(Base.load_mics.__globals__["list_microphones"], done)

        def choose_mic(self):
            names = dict(self.device_names)
            default = names.get(getattr(self, "default_mic", ""), "")
            items = [("", "The phone chooses", default)] + [(n, d) for n, d in self.device_names]

            def chosen(name):
                self.settings["device"] = rd.sanitise_device(name)
                self.save_settings()
            km.choose(self, "Microphone", items, self.settings.get("device", "") if self.settings.get("device") in names else "",
                      chosen)

        def choose_format(self):
            sheet = km.Sheet(self, "Format")
            note = km.Label("", use="second", lines=3)
            quality = km.Segmented(list(rd.QUALITIES), lambda v: changed(quality=v), self.settings["quality"], name="Quality")

            def changed(**what):
                self.settings.update(what)
                self.save_settings()
                kind = self.settings["format"]
                quality.set_sensitive(kind != "wav")
                if kind == "wav":
                    note.set_text("Nothing is lost; about 11 MB a minute.")
                else:
                    kbps = rd.BITRATE[kind][self.settings["quality"]]
                    note.set_text("About %.1f MB a minute. %s" % (kbps * 60 / 8 / 1000, "Plays everywhere." if kind == "mp3" else
                                                                  "The smallest files."))
            sheet.add(km.Segmented(list(rd.FORMATS), lambda v: changed(format=v), self.settings["format"], name="Format"),
                      km.Section("Quality"), quality, note)
            changed()
            sheet.open()

        # ---------------------------------------------------- the file --
        def rename(self):
            self.renaming = True
            try:
                super().rename()
            finally:
                self.renaming = False

        def delete(self):
            rec = self.selected
            if rec is None:
                return
            if self.player:
                self.player.stop()
            if self.play_page is not None:
                self.phone.pop(self.home)
            self.selected = None
            self._to_trash(rec["path"])

        def _to_trash(self, path):
            try:
                thrown = trash.trash(path)
            except OSError as e:
                km.message(self, "Could not move it to the trash", e.strerror or str(e))
                return
            self.refresh_list()

            def back():
                try:
                    trash.restore(thrown)
                except OSError as e:
                    km.message(self, "Could not put it back", e.strerror or str(e))
                self.refresh_list()
            GLib.idle_add(lambda: self.phone.snack("Moved to the trash", undo=back) and False)
    return PhoneRecorder
