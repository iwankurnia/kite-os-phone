"""Camera on a phone (docs/design/screens/Camera). What runs the camera, takes
the photo and records is kite-camera's own window class; here are its screens,
a picture that GTK does not copy (under.py), the flash, and a tap to focus.

Where the cameras come from: libcamera (its GStreamer plug-in, else PipeWire),
because a phone's sensors give raw data that V4L2 alone cannot turn into a
picture. Without either, V4L2 is asked as on a laptop.

The volume keys take the photo: the shell owns them, and hands a press to the
app in front that has an action "shutter" (docs/MOBILE-APPS.md).
"""
import os
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gst", "1.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gst, Gtk  # noqa: E402

from kiteapps import awake  # noqa: E402
from kitemobile import metrics  # noqa: E402

from . import lens, space, torch, under  # noqa: E402
from .form import Form, Sight, light, round_button, snack_over_foot  # noqa: E402
from .parts import on_night  # noqa: E402
from .shade import Line  # noqa: E402

ENCODERS = ("v4l2h264enc",)     # the phone's codec block, where its driver can encode
SHUTTER = 80
THUMB = 48
FLASH_LEAD = 550                # ms the light is on before the photo: the exposure has to follow it
SIZES = ((2304, 1728), (1920, 1080), (1600, 1200), (1280, 960), (1280, 720), (640, 480))
PHOTO_PIXELS = 4200000          # the largest picture asked for all the time (2304 x 1728)
VIDEO_LONG = 1280               # a video's longer side: what the processor encodes without the chip's help
CODE_STAYS = 1500               # ms a code's name stays after the last look that found it
COVERED_AFTER = 2100            # ms (with Sight's own) without the focus: another app or Home is in front


def provider():
    for name in ("libcameraprovider", "pipewiredeviceprovider"):
        found = Gst.DeviceProviderFactory.get_by_name(name)
        if found is not None:
            return found
    return None


def facing(cam):
    """"front" or "back" as the device tree says it, or None."""
    device = getattr(cam, "device", None)
    props = device.get_properties() if device is not None else None
    if props is None:
        return None
    for key in ("api.libcamera.location", "Location", "camera.location"):
        value = props.get_string(key) if props.has_field(key) else None
        if value:
            value = value.lower()
            return "front" if "front" in value else "back" if "back" in value else None
    return None


def make_sink():
    """(element, sink, widget, "own") or None: then as on a laptop."""
    picture = under.Picture()
    if picture.sink is None:
        return None
    chain = Gst.Bin.new("view")
    convert = Gst.ElementFactory.make("videoconvert", None)
    for element in (convert, picture.sink):
        chain.add(element)
    convert.link(picture.sink)
    chain.add_pad(Gst.GhostPad.new("sink", convert.get_static_pad("sink")))
    return chain, picture.sink, picture, "own"


def phone_choice(choices, video=False):
    """The size to run the camera in. A photo is the next picture of the stream,
    so the stream is as large as it stays smooth; 4:3, because that is the
    whole sensor. Video: near Full HD, it is made smaller for the encoder."""
    smooth = [c for c in choices if c[2].fps >= 15 and c[0] * c[1] <= PHOTO_PIXELS] or \
        [c for c in choices if c[0] * c[1] <= PHOTO_PIXELS] or choices
    if not smooth:
        return None

    def order(c):
        whole = abs(c[0] / float(c[1]) - 4 / 3.0) < 0.02
        return (whole or video, c[0] * c[1])
    if video:
        fit = [c for c in smooth if c[0] <= 1920]
        return max(fit or smooth, key=order)
    return max(smooth, key=order)


def record_size(width, height, longest=VIDEO_LONG):
    k = min(1.0, longest / float(max(width, height)))
    return int(width * k) // 2 * 2, int(height * k) // 2 * 2


def window(Base, cd, _gst, handing=None):       # noqa: N803 - a class
    """HANDING: ("photo" | "video" | "both", folder): what is taken is for another app (pick.py)."""
    only = handing[0] if handing and handing[0] != "both" else None
    if handing:
        cd.special_dir = lambda *_a, **_k: handing[1]

        class Prefs(cd.Prefs):
            """Photo or video, as it was asked for; what one likes for oneself stays as it was."""
            mode = cd.VIDEO if only == "video" else cd.PHOTO

            def get(self, name):
                return self.mode if name == "mode" else super().get(name)

            def set(self, name, value):
                if name == "mode":
                    self.mode = value
                else:
                    super().set(name, value)
        cd.Prefs = Prefs
    cd.STANDARD_SIZES = SIZES                   # what is offered where a camera takes any size

    class PhoneCamera(Base):
        """See kite-camera's CameraWindow: only what is seen is new."""

        def __init__(self, app):
            self.torch = torch.Torch.found()
            self.lens = None
            self.search = None
            self.light_on = False
            self.hold = None                    # the phone stays awake for a video, with another app in front too
            self.covered_id = 0
            self.phone = None
            # while a video goes on behind another app, the shade says so and can stop it
            self.line = Line("Camera", "kite-camera", on_open=lambda: self.present())
            super().__init__(app)
            app_action = Gio.SimpleAction.new("shutter", None)
            app_action.connect("activate", lambda *_: self.press())
            app.add_action(app_action)
            self.sight = Sight(self, self._front)
            GLib.idle_add(self._find_lens)
            GLib.idle_add(lambda: self.screen_changed() and False)

        # what the laptop does before the window is there comes after it: it took half a second of the start
        @staticmethod
        def read_screen_turn():
            return 0

        def _find_last_capture(self):
            """The last photo or video, looked for off the main loop."""
            if handing:
                return
            from kitefiles import thumbs
            from .video import still

            def work():
                path = cd.newest_capture([cd.special_dir(cd.PHOTO), cd.special_dir(cd.VIDEO)])
                if path is None:
                    return None
                return path, thumbs.load(path, 160) if cd.capture_kind(path) == cd.PHOTO else still(path, 160)
            kiteui.run_async(work, lambda found: found and self.last_path is None and self._set_last(*found))

        def _find_lens(self):
            self.lens = lens.Lens.found()
            return False

        # ------------------------------------------------------- screen --
        def _build(self, widget):
            self.phone = Form(self, pages=False)
            self.picture = widget
            seen = under.see_through(self)
            if hasattr(widget, "ready"):
                light(self, seen, "kk-see-through")
            self.area = Gtk.EventBox(visible_window=False)
            self.area.set_above_child(True)     # the viewfinder has a window of its own, which would take the finger
            self.area.add(widget)
            over = self.over = Gtk.Overlay()
            over.add(self.area)
            self._touch()

            def lay(child, halign, valign, through=True):
                child.set_halign(halign)
                child.set_valign(valign)
                over.add_overlay(child)
                if through:
                    over.set_overlay_pass_through(child, True)
                return child
            centre, start, end, fill = Gtk.Align.CENTER, Gtk.Align.START, Gtk.Align.END, Gtk.Align.FILL
            self.note_starting = lay(km.Label("Starting the camera…", "kk-cam-note", xalign=0.5), centre, centre)
            self.flash = lay(Gtk.Box(), fill, fill)
            kiteui.add_class(self.flash, "kite-camera-flash")
            self.count_label = lay(km.Number("", "kk-cam-count"), centre, centre)
            self.focus_ring = Gtk.DrawingArea()
            self.focus_ring.connect("draw", self._draw_ring)
            self.ring = None                    # (x, y, "looking" | "found")
            lay(self.focus_ring, fill, fill)

            # over the picture's upper end: is it on, the light, the settings
            top = self.top_row = Gtk.Box(spacing=space.CARD_GAP)
            top.set_size_request(-1, metrics.EDGE)              # with and without a button at its end
            self.status = Gtk.Box(spacing=space.HEAD_GAP)
            kiteui.add_class(self.status, "kk-over-chip")
            self.status.set_valign(centre)
            dot = Gtk.Box(valign=centre)
            kiteui.add_class(dot, "kk-dot")
            self.status_label = km.Label("Camera off", use="tab")
            self.status.pack_start(dot, False, False, 0)
            self.status.pack_start(self.status_label, False, False, 0)
            top.pack_start(self.status, False, False, 0)
            self.settings_button = km.IconButton("emblem-system-symbolic", "Camera settings", self.show_settings, side="end")
            kiteui.add_class(self.settings_button, "kk-over")
            self.torch_icon = "kite-torch-symbolic" if self._has("kite-torch-symbolic") else "weather-clear-symbolic"
            self.light_button = round_button(self.torch_icon, "Light: off", self.toggle_light, kind="kk-over")
            for button in (self.light_button, self.settings_button):
                button.set_no_show_all(True)
                button.get_child().show()
            self.settings_button.show()
            top.pack_end(self.settings_button, False, False, 0)
            top.pack_end(self.light_button, False, False, 0)
            lay(top, fill, start, through=True)

            self.rec = Gtk.Box(spacing=space.HEAD_GAP)
            kiteui.add_class(self.rec, "kk-over-chip", "recording")
            dot = Gtk.Box(valign=centre)
            kiteui.add_class(dot, "kk-dot")
            self.rec_label = km.Label("0:00", use="tab")
            self.rec.pack_start(dot, False, False, 0)
            self.rec.pack_start(self.rec_label, False, False, 0)
            self.rec.set_no_show_all(True)      # the chip at the top says it: once is enough
            self.modes = km.Segmented([(cd.PHOTO, "Photo", "camera-photo-symbolic"), (cd.VIDEO, "Video", "camera-video-symbolic")],
                                      self._mode_chosen, self.prefs.get("mode"), name="Photo or video")
            kiteui.add_class(self.modes, "kk-cam-modes")
            self.modes.set_no_show_all(True)
            lay(self.modes, centre, end, through=False)
            self.modes.set_margin_bottom(space.CARD_GAP)

            self.message = Gtk.Box()
            kiteui.add_class(self.message, "kk-cam-message", "kk-on-black")
            # what a QR code before the lens says; a tap says more. Over the modes, where the thumb is
            self.code_button, self.code, self.code_gone, self.looking = Gtk.Button(), None, 0, None
            kiteui.add_class(self.code_button, "kk-cam-code")
            inside = Gtk.Box(spacing=space.HEAD_GAP)
            self.code_icon = kiteui.icon_image("qr-code-symbolic", metrics.MINOR)
            self.code_label = km.Label("", use="tab")
            inside.pack_start(self.code_icon, False, False, 0)
            inside.pack_start(self.code_label, False, False, 0)
            self.code_button.add(inside)
            inside.show_all()
            self.code_button.set_no_show_all(True)
            self.code_button.connect("clicked", lambda *_: self.show_code())
            lay(self.code_button, centre, end, through=False)
            self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
            self.stack.add_named(over, "live")
            self.stack.add_named(self.message, "message")
            body = self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            body.pack_start(self.stack, True, True, 0)
            self.bar = Gtk.Box()
            on_night(self.bar, None)
            kiteui.add_class(self.bar, "kk-cam-bar")
            body.pack_start(self.bar, False, False, 0)
            self._controls()
            self.phone.fill(body)
            snack_over_foot(self.phone.frame, lambda: 0 if self._across else self.bar.get_allocated_height())
            self.phone.on_fit(self._fit)
            self._across = None
            self.connect("size-allocate", self._turned)
            self._fit()
            self._update_timer()
            self._update_mic_icon()

        @staticmethod
        def _has(icon):
            return Gtk.IconTheme.get_default().has_icon(icon)

        def _controls(self):
            """[last picture] [timer] (shutter) [switch] [light or sound]: five places
            at equal distances from edge to edge, the shutter in the middle of the
            screen. They stay where they are, whatever is chosen: the last one has
            the light for a photo and the microphone for a video."""
            self.thumb = Gtk.Button()
            kiteui.add_class(self.thumb, "kite-camera-thumb", "kk-cam-thumb")
            km.set_name(self.thumb, "Photos")
            self.thumb_area = Gtk.DrawingArea()
            self.thumb_area.set_size_request(THUMB, THUMB)
            self.thumb_area.connect("draw", self._draw_thumb)
            self.thumb.add(self.thumb_area)
            self.thumb.connect("clicked", lambda *_: self.open_last())
            self.timer_button = round_button("kite-camera-timer-symbolic", "Timer: off", self.cycle_timer, kind="kk-round")
            self.timer_label = km.Label("", "kk-cam-seconds", use="hint")
            image = self.timer_button.get_child()
            self.timer_button.remove(image)
            inner = Gtk.Overlay()
            inner.add(image)
            self.timer_label.set_halign(Gtk.Align.CENTER)
            self.timer_label.set_valign(Gtk.Align.END)
            self.timer_label.set_no_show_all(True)
            inner.add_overlay(self.timer_label)
            self.timer_button.add(inner)
            self.shutter = Gtk.Button()
            kiteui.add_class(self.shutter, "kite-camera-shutter", "kk-cam-shutter")
            self.shutter.connect("clicked", lambda *_: self.press())
            self.shutter_icon = kiteui.icon_image("camera-photo-symbolic", metrics.APP)
            self.shutter.add(self.shutter_icon)
            self.switch_button = round_button("kite-camera-switch-symbolic", "Switch camera", self.next_camera,
                                              kind="kk-round")
            self.switch_slot = Gtk.Stack()
            self.switch_slot.add_named(self.switch_button, "button")
            self.switch_slot.add_named(Gtk.Box(), "none")
            self.mic_button = Gtk.ToggleButton()
            self.mic_button.add(kiteui.icon_image("audio-input-microphone-symbolic", 24))
            kiteui.add_class(self.mic_button, "km-icon", "kk-round", "kk-cam-sound")     # its symbol says on or off
            self.mic_button.set_active(bool(self.prefs.get("sound")))
            self.mic_button.connect("toggled", self._mic_toggled)
            self.level = Gtk.LevelBar(min_value=0, max_value=1, valign=Gtk.Align.END, halign=Gtk.Align.FILL)
            kiteui.add_class(self.level, "kite-camera-level")
            for name in ("low", "high", "full"):
                self.level.remove_offset_value(name)
            self.level.set_no_show_all(True)
            self.mic_box = Gtk.Overlay()
            self.mic_box.add(self.mic_button)
            self.mic_box.add_overlay(self.level)
            self.light_low = round_button(self.torch_icon, "Light: off", self.toggle_light, kind="kk-round")
            self.last = Gtk.Stack()
            for name, child in (("sound", self.mic_box), ("light", self.light_low), ("settings", round_button(
                    "emblem-system-symbolic", "Camera settings", self.show_settings, kind="kk-round"))):
                child.show_all()
                self.last.add_named(child, name)

            self.slots, self.gaps = [], []
            for child, size in ((self.thumb, THUMB), (self.timer_button, 48), (self.shutter, SHUTTER), (self.switch_slot, 48),
                                (self.last, 48)):
                if self.slots:
                    self.gaps.append(Gtk.Box())
                    self.bar.pack_start(self.gaps[-1], True, True, 0)
                slot = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
                slot.set_size_request(size, size)
                child.set_halign(Gtk.Align.CENTER)
                child.set_valign(Gtk.Align.CENTER)
                slot.pack_start(child, True, True, 0)
                self.slots.append(slot)
                self.bar.pack_start(slot, False, False, 0)

        def _turned(self, _w, area):
            across = area.width > area.height
            if across != self._across:
                self._across = across
                GLib.idle_add(self._lay)

        def _lay(self):
            """Upright the bar is at the foot; across at the right hand, the
            shutter in the middle of the screen's height."""
            way = Gtk.Orientation
            self.body.set_orientation(way.HORIZONTAL if self._across else way.VERTICAL)
            self.bar.set_orientation(way.VERTICAL if self._across else way.HORIZONTAL)
            light(self.bar, self._across, "kk-across")
            self._fit()
            return False

        def _fit(self):
            top, _right, bottom, _left = self.phone.insets()
            self.top_row.set_margin_top(top)
            self.top_row.set_margin_start(space.MARGIN)     # at the other end the button brings its own
            foot = space.CARD_GAP + (bottom if self._across else 0)
            if self._across:
                self.bar.set_margin_bottom(0)
            self.modes.set_margin_bottom(foot)
            self.code_button.set_margin_bottom(foot + metrics.OFTEN + space.CARD_GAP)
            light(self.bar, True, "kk-over-gestures")

        # ------------------------------------------- what is said and seen --
        def _show_note(self, text):
            self.phone.snack(text)

        def _hide_note(self):
            self.note_id = 0
            return False

        def _refresh(self):
            state = self.machine.state
            video = self.modes.get_active_id() == cd.VIDEO
            live = state in (cd.LIVE, cd.RECORDING)
            broken = state in cd.ERRORS or state == cd.NONE
            if broken:
                self._show_message(state)
            self.stack.set_visible_child_name("message" if broken else "live")
            if hasattr(self.picture, "set_shown"):
                self.picture.set_shown(live)
            self.note_starting.set_visible(state in (cd.STARTING, cd.PAUSED, cd.SAVING))
            self.note_starting.set_text("Saving the video…" if state == cd.SAVING else
                                        "Camera paused" if state == cd.PAUSED else "Starting the camera…")
            busy = bool(self.recording) or state == cd.SAVING
            if busy and self.hold is None and hasattr(awake, "Work"):
                self.hold = awake.Work("kite-camera", "Recording a video")
            elif not busy and self.hold is not None:
                self.hold.done()
                self.hold = None
            if not busy:
                self.line.close()
            running = state in (cd.STARTING, cd.LIVE, cd.RECORDING, cd.SAVING)
            light(self.status, running and not busy, "on")
            light(self.status, busy, "recording")
            if not busy:
                self.status_label.set_text("Camera on" if running else "Camera off")
            elif not self.tick_id:
                self.status_label.set_text("Recording")
            for name, on in (("video", video and not self.recording and not self.count_id),
                             ("recording", bool(self.recording)), ("counting", bool(self.count_id))):
                light(self.shutter, on, name)
            icon, words = ("window-close-symbolic", "Cancel the timer") if self.count_id else \
                ("media-playback-stop-symbolic", "Stop recording") if self.recording else \
                ("media-record-symbolic", "Start recording") if video else ("camera-photo-symbolic", "Take a photo")
            self.shutter_icon.set_from_icon_name(icon, Gtk.IconSize.DIALOG)
            self.shutter_icon.set_pixel_size(metrics.APP)
            km.set_name(self.shutter, words)
            self.shutter.set_sensitive(state == cd.LIVE or (state == cd.RECORDING and bool(self.recording)))
            for slot in self.slots[1:4]:                            # without a camera: their room stays, nothing jumps
                slot.set_opacity(0.0 if broken else 1.0)
                slot.set_sensitive(not broken)
            self.mic_button.set_sensitive(not busy)
            self.modes.set_visible(only is None and not busy and not self.count_id and state in (cd.STARTING, cd.LIVE, cd.PAUSED))
            self.switch_slot.set_visible_child_name("button")       # with one camera it is grey: the place is not empty
            self.switch_button.set_sensitive(not busy and len(getattr(getattr(self, "cameras", None), "list", ())) > 1)
            if not self.recording:
                self.level.hide()
            has_light = self.torch is not None and self.facing() == "back" and not broken
            place = "settings" if broken else "sound" if video else "light" if has_light else "settings"
            self.last.set_visible_child_name(place)
            self.light_button.set_visible(has_light and video)
            self.settings_button.set_visible(place != "settings")
            if self.light_on and (not running or self.facing() != "back"):
                self._light(False)
            self._look(live and not video and not busy and not handing and not self.count_id)

        # --------------------------------------------------- a QR code --
        def _look(self, on):
            """Codes are looked for while a photo could be taken, and at no other time (kiteqr/look.py has what it costs)."""
            tee = self.pipeline.get_by_name("cam-tee") if on and getattr(self, "pipeline", None) is not None else None
            if self.looking is not None and self.looking.tee is not tee:
                self.looking.stop()
                self.looking = None
                self._show_code([])
            if tee is not None and self.looking is None:
                from kiteqr import look
                self.looking = look.Looking(tee, self._show_code)

        def _show_code(self, found):
            """The chip stays for as long as the code is there, and a moment more: a hand shakes."""
            if self.code_gone:
                GLib.source_remove(self.code_gone)
                self.code_gone = 0
            if not found:
                if self.code is not None and self.looking is not None:
                    self.code_gone = GLib.timeout_add(CODE_STAYS, self._no_code)
                elif self.code is not None:
                    self._no_code()
                return
            raw = self.code.raw if self.code is not None and self.code.raw in found else found[0]
            if self.code is None or self.code.raw != raw:
                from kiteqr import sheet, words
                self.code = words.parse(raw)
                self.code_label.set_text(self.code.title)
                self.code_icon.set_from_icon_name(sheet.ICONS[self.code.kind], Gtk.IconSize.BUTTON)
                self.code_icon.set_pixel_size(metrics.MINOR)
                km.set_name(self.code_button, "QR code: %s" % ", ".join(t for t in (self.code.title, self.code.second) if t))
                km.haptic("tick")
            self.code_button.show()

        def _no_code(self):
            self.code, self.code_gone = None, 0
            self.code_button.hide()
            return False

        def show_code(self):
            if self.code is not None:
                from kiteqr import sheet
                sheet.show(self, self.code.raw, self.phone.snack)

        def _show_message(self, state):
            others = [c for c in self.cameras.list if self.cam is None or c.id != self.cam.id]
            other = others[0] if others and state in (cd.GONE, cd.FAILED) else None
            for child in self.message.get_children():
                child.destroy()
            icon, title, text, words = cd.state_text(state, self.cam.name if self.cam else "the camera",
                                                     other.name if other else None)
            if state == cd.NONE:
                title, text = "No camera found", "KiteOS sees no camera in this phone. If it worked before, restart the phone; " \
                    "if it never did, its driver is not ready yet."
                words = None
            elif state == cd.FAILED:
                text = "%s did not start." % (self.cam.name if self.cam else "The camera")
                if other is not None:
                    words = "Use %s" % other.name
            button = None
            if words:
                button = (words, (lambda: self.use_camera(other)) if other is not None and words.startswith("Use") else
                          (lambda: self._act(self.machine.retry())))
            from kitemobile.window import StateView
            page = StateView("failed" if state != cd.NONE else "empty", title, text, icon, button)
            page.set_hexpand(True)
            self.message.pack_start(page, True, True, 0)
            self.message.show_all()

        def _update_timer(self):
            seconds = self.prefs.get("timer")
            self.timer_label.set_text("%d s" % seconds if seconds else "")
            self.timer_label.set_visible(bool(seconds))
            km.set_name(self.timer_button, "Timer: %d seconds" % seconds if seconds else "Timer: off")
            light(self.timer_button, bool(seconds), "on")

        def _update_mic_icon(self):
            on = bool(self.prefs.get("sound"))
            self.mic_button.get_child().set_from_icon_name(
                "audio-input-microphone-symbolic" if on else "microphone-disabled-symbolic", Gtk.IconSize.BUTTON)
            self.mic_button.get_child().set_pixel_size(24)
            km.set_name(self.mic_button, "Record sound: on" if on else "Record sound: off")

        # ------------------------------------------------------- settings --
        def show_settings(self):
            busy = bool(self.recording) or bool(self.count_id)
            sheet = km.Sheet(self, "Camera")
            if self.cam is not None and self.cam.choices:
                chosen = cd.find_size(self.cam.choices, self.prefs.size_for(self.cam.id))
                now = self.choice()

                def pick():
                    sheet.close()
                    items = [("auto", "Automatic", "The whole picture, as large as it stays smooth")]
                    items += [(cd.size_key(w, h), "%d × %d" % (w, h), "%.0f pictures a second" % mode.fps)
                              for w, h, mode in self.cam.choices]
                    km.choose(self, "Picture size", items, "auto" if chosen is None else cd.size_key(*chosen[:2]), self._set_size)
                row = km.Row("Picture size", value=("%d × %d" % now[:2]) if now else "", on_activate=pick)
                row.set_sensitive(not busy)
                sheet.add(km.Card(row))
            mirror = km.SwitchRow("Mirror the front camera", "While you look at yourself",
                                  active=bool(self.prefs.get("mirror_preview")), on_change=lambda _on: self.toggle_mirror())
            saved = km.SwitchRow("Keep them mirrored", "Photos and videos of the front camera",
                                 active=bool(self.prefs.get("mirror_saved")), on_change=lambda on: self.prefs.set("mirror_saved", on))
            for row in (mirror, saved):
                row.set_sensitive(not busy)
            sheet.add(km.Card(mirror, saved))
            if not handing:
                sheet.add(km.Card(km.Row(*(("Videos", "Videos › Camera") if self.modes.get_active_id() == cd.VIDEO else
                                           ("Photos", "Pictures › Camera")),
                                         on_activate=lambda: (sheet.close(), self.open_folder()))))
            sheet.open()

        def _menu_changed(self):
            pass                                # no menu stays open here

        def open_last(self):
            from . import launch
            path = self.last_path
            if handing:
                if path and os.path.exists(path):
                    self._hand_over(path, self.last_pixbuf)
                return
            if path and os.path.exists(path):
                launch.open_files([path], self)
                return
            if path:
                self._show_note("The last photo or video is no longer there")
                self.last_path = self.last_pixbuf = None
                self._name_thumb()
                return
            app = Gio.DesktopAppInfo.new("kite-preview.desktop")
            if app is not None:
                launch.start(app, [], self)

        def _set_last(self, path, pixbuf):
            super()._set_last(path, pixbuf)
            self._name_thumb()
            if handing and os.path.dirname(path) == handing[1]:
                self._hand_over(path, pixbuf)

        def _write_thumbnail(self, path, pixbuf):
            if not handing:                     # (a small picture of it for Files would outlive it)
                super()._write_thumbnail(path, pixbuf)

        def _hand_over(self, path, pixbuf):
            """What was taken, large, and whether it is the one."""
            film, side = cd.capture_kind(path) == cd.VIDEO, 320 * self.get_scale_factor()
            chosen = []

            def closed(_why):
                if chosen:
                    print(path, flush=True)
                    self.get_application().quit()
                    return
                try:
                    os.unlink(path)
                except OSError:
                    pass
                self.last_path = self.last_pixbuf = None
                self._name_thumb()
            sheet = km.Sheet(self, "Use this %s?" % ("video" if film else "photo"), close_button=False, on_closed=closed)
            area = Gtk.DrawingArea()
            room = 320 if self.get_allocated_height() > 480 else 140
            wide = self.get_allocated_width() - 2 * metrics.MARGIN
            area.set_size_request(-1, min(room, wide * pixbuf.get_height() // pixbuf.get_width()) if pixbuf is not None else room)
            area.picture = None

            def draw(area, cr):
                if area.picture is None:
                    return
                from kitemobile import glass
                width, height = area.get_allocated_width(), area.get_allocated_height()
                w, h = area.picture.get_width(), area.picture.get_height()
                k = min(width / w, height / h)
                cr.translate((width - w * k) / 2, (height - h * k) / 2)
                glass.outline(cr, 0, 0, w * k, h * k, metrics.ROUND, metrics.ROUND)
                cr.clip()
                cr.scale(k, k)
                Gdk.cairo_set_source_pixbuf(cr, area.picture, 0, 0)
                cr.paint()

            def there(picture):
                area.picture = picture
                area.queue_draw()
            area.connect("draw", draw)
            kiteui.run_async(lambda: pixbuf if film else GdkPixbuf.Pixbuf.new_from_file_at_scale(path, side, side, True), there, lambda _e: None)
            sheet.add(area)
            row = Gtk.Box(spacing=metrics.GAP, homogeneous=True)
            row.pack_start(km.BigButton("Again", sheet.close, kind="plain"), True, True, 0)
            row.pack_start(km.BigButton("Use it", lambda: (chosen.append(path), sheet.close())), True, True, 0)
            sheet.set_foot(row)
            sheet.open()

        def _name_thumb(self):
            kind = cd.capture_kind(self.last_path) if self.last_path else None
            km.set_name(self.thumb, "Photos" if kind is None else "Open the last video" if kind == cd.VIDEO else
                        "Open the last photo")
            self.thumb_area.queue_draw()

        def _draw_thumb(self, area, cr):
            """The last photo or video, round as other pictures are; a symbol until there is one."""
            from kitemobile import glass
            from .parts import symbol_surface
            side, pixbuf = area.get_allocated_width(), self.last_pixbuf
            glass.outline(cr, 0, 0, side, side, metrics.ROUND, metrics.ROUND)
            cr.clip()
            cr.set_source_rgba(1, 1, 1, 0.14)
            cr.paint()
            if pixbuf is not None:
                w, h = pixbuf.get_width(), pixbuf.get_height()
                k = max(side / float(w), side / float(h))
                cr.save()
                cr.translate((side - w * k) / 2, (side - h * k) / 2)
                cr.scale(k, k)
                Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
                cr.paint()
                cr.restore()
            video = self.last_path and cd.capture_kind(self.last_path) == cd.VIDEO
            if pixbuf is None or video:
                if video and pixbuf is not None:
                    cr.set_source_rgba(0, 0, 0, 0.35)
                    cr.paint()
                symbol = symbol_surface(area, "media-playback-start-symbolic" if video else "image-x-generic-symbolic",
                                        metrics.ICON, "kk_on_night")
                if symbol is not None:
                    cr.set_source_surface(symbol, (side - metrics.ICON) / 2.0, (side - metrics.ICON) / 2.0)
                    cr.paint()
            return False

        # -------------------------------------------------------- camera --
        def _choose_camera(self, ident=None):
            """The one of last time, else the one at the back."""
            if not (ident and self.cameras.find(ident)):
                back = next((c for c in self.cameras.list if c.facing == "back"), None)
                ident = back.id if back is not None else None
            super()._choose_camera(ident)

        def choice(self):
            if self.cam is None:
                return None
            wanted = cd.find_size(self.cam.choices, self.prefs.size_for(self.cam.id))
            return wanted or phone_choice(self.cam.choices, self.modes.get_active_id() == cd.VIDEO)

        def _mode_chosen(self, mode):
            before = self.choice()
            super()._mode_chosen(mode)
            self._light(self.light_on)          # a light that was chosen: on now for a video, not before a photo
            if self.choice() != before and self.machine.state == cd.LIVE:
                self._act(self.machine.restart())

        def _build_pipeline(self, mode, record):
            pipe = super()._build_pipeline(mode, record)
            if hasattr(self.picture, "ready") and not self.picture.ready():
                raise RuntimeError("the picture has no place on the screen")
            return pipe

        def _error(self, src, err, debug):
            super()._error(src, err, debug)
            self.picture = self.sink_widget     # another one when this one could not draw

        def record_size(self, mode):
            return record_size(mode.width, mode.height)

        def record_caps(self, mode):
            return "video/x-raw,format=NV12,width=%d,height=%d" % record_size(mode.width, mode.height)

        # -- in sight?
        def _watch(self):
            """GTK draws nothing while the picture runs, so its frames say nothing
            by themselves: one point is asked for each second, and when that
            is not drawn the window is not seen."""
            if self.recording and not self.sight.seen:
                # the compositor lets covered windows rest, but a video goes on; the lock ends it (_watch_sleep)
                self.stall = 0
                return True
            clock = self.get_frame_clock()
            count = clock.get_frame_counter() if clock is not None else -1
            self.stall = self.stall + 1 if count == self.last_frame else 0
            self.last_frame = count
            if self.stall >= 2:
                self.watch_id = 0
                self._unpainted()
                return False
            self.queue_draw_area(0, 0, 1, 1)
            return True

        def _watch_sleep(self):
            """The lock ends a video too: a camera that runs in a pocket is what nobody wants."""
            super()._watch_sleep()
            self.lock_sub = 0
            try:
                self.session_bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error:
                return
            self.lock_sub = self.session_bus.signal_subscribe(
                None, "org.freedesktop.ScreenSaver", "ActiveChanged", None, None, Gio.DBusSignalFlags.NONE,
                lambda *a: self._reason("locked", bool(a[5].unpack()[0])))

        def _front(self, seen):
            """Another app, Home or the lock is in front: the camera goes off soon.
            A video goes on until the person or the lock ends it: the shade says
            that it does and has a Stop button, and the screen may go off, which
            ends it too."""
            if self.covered_id:
                GLib.source_remove(self.covered_id)
                self.covered_id = 0
            if seen:
                self.line.close()
                if self.recording and self.recording.get("start"):
                    self.awake.hold(self.get_window())
                self._reason("covered", False)
            else:
                if self.recording:
                    self.awake.release()
                    self._tell_shade()
                self.covered_id = GLib.timeout_add(COVERED_AFTER, self._covered)

        def _tell_shade(self):
            self.line.show("Camera is recording a video", "Tap to go back to it.", quiet=True,
                           actions=[("stop", "Stop and save", self.stop_recording)])

        def _covered(self):
            self.covered_id = 0
            if not self.recording:
                self._reason("covered", True)
            return False

        def _finished(self, ok=True):
            if not self.sight.seen:             # stopped from the shade: nobody looks, so the camera does not go on
                self._reason("covered", True)
            super()._finished(ok)

        # ---------------------------------------------------------- light --
        def toggle_light(self):
            """A photo: the light comes on for it. A video: it is on now."""
            self._light(not self.light_on)

        def _light(self, on):
            self.light_on = on
            for button in (self.light_button, self.light_low):
                light(button, on, "on")
                km.set_name(button, "Light: on" if on else "Light: off")
            if self.torch is not None:
                self.torch.set(on and self.modes.get_active_id() == cd.VIDEO, 0.5)

        def take_photo(self):
            if self.torch is None or not self.light_on or self.facing() != "back":
                super().take_photo()
                return
            self.torch.set(True)

            def now():
                Base.take_photo(self)
                GLib.timeout_add(200, lambda: self.torch.set(self.modes.get_active_id() == cd.VIDEO and self.light_on, 0.5))
                return False
            GLib.timeout_add(FLASH_LEAD, now)

        # ---------------------------------------------------------- touch --
        def _touch(self):
            """A tap focuses, a swipe up opens the settings... of the picture only
            the tap is used: everything else has a button in sight."""
            tap = self.tap = Gtk.GestureMultiPress.new(self.area)
            tap.set_button(1)
            tap.connect("released", lambda _g, _n, x, y: self.focus_at(x, y))

        def focus_at(self, x, y):
            if self.machine.state not in (cd.LIVE, cd.RECORDING) or self.search is not None or self.facing() != "back":
                return
            source = self.pipeline.get_by_name("cam-src")
            area = self.picture.get_allocation()
            part = self._in_picture(x / area.width, y / area.height)
            if part is None:
                return
            if source.find_property("af-trigger") is not None and source.find_property("af-windows") is not None:
                self._ask_libcamera(source)
            elif self.lens is not None:
                self._search_focus(*part)
            else:
                self._show_note("This camera focuses by itself")
                return
            self.ring = (x, y, "looking")
            self.focus_ring.queue_draw()

        def _in_picture(self, x, y):
            """Where a point of the area (0 to 1) is on the sensor's picture."""
            mode = self.mode
            turns = self.turns()
            w, h = (mode.height, mode.width) if turns % 2 else (mode.width, mode.height)
            area = self.picture.get_allocation()
            k = min(area.width / float(w), area.height / float(h))
            shown_w, shown_h = w * k / area.width, h * k / area.height
            x, y = (x - (1 - shown_w) / 2) / shown_w, (y - (1 - shown_h) / 2) / shown_h
            if not (0 <= x <= 1 and 0 <= y <= 1):
                return None
            for _ in range(turns % 4):          # turned clockwise on the screen: back again
                x, y = y, 1 - x
            return x, y

        def _ask_libcamera(self, source):
            Gst.util_set_object_arg(source, "af-mode", "auto")
            Gst.util_set_object_arg(source, "af-trigger", "start")
            GLib.timeout_add(900, self._focused)

        def _focused(self):
            self.search = None
            if self.ring:
                self.ring = self.ring[:2] + ("found",)
                self.focus_ring.queue_draw()
                km.haptic("tick")
                GLib.timeout_add(1200, self._no_ring)
            return False

        def _no_ring(self):
            if self.search is None:
                self.ring = None
                self.focus_ring.queue_draw()
            return False

        def _search_focus(self, x, y):
            try:
                self.search = lens.Search(self.lens, self._focused)
            except OSError as e:
                self.lens, self.search = None, None
                print("kite-camera: the lens: %s" % e, flush=True)
                return
            pad = self.pipeline.get_by_name("cam-tee").get_static_pad("sink")
            began = time.monotonic()

            def probe(pad_, info):
                search = self.search
                if search is None or search.over or time.monotonic() - began > 4:
                    GLib.idle_add(self._focused)
                    return Gst.PadProbeReturn.REMOVE
                buf, caps = info.get_buffer(), pad_.get_current_caps()
                if buf is not None and caps is not None and not search.wait:
                    value = grey_sharpness(buf, caps, x, y)
                else:
                    value = 0
                GLib.idle_add(lambda: self.search is search and search.frame(value) and False)
                return Gst.PadProbeReturn.OK
            pad.add_probe(Gst.PadProbeType.BUFFER, probe)

        def _draw_ring(self, _w, cr):
            if not self.ring:
                return False
            x, y, how = self.ring
            cr.set_source_rgba(1, 1, 1, 0.95 if how == "found" else 0.7)
            cr.set_line_width(2.5 if how == "found" else 1.5)
            cr.arc(x, y, 28 if how == "found" else 36, 0, 6.2832)
            cr.stroke()
            return False

        # ----------------------------------------------------------- keys --
        def _key(self, _w, event):
            """A headset's or keyboard's key; the phone's volume keys come from the shell."""
            if event.keyval in (Gdk.KEY_space, Gdk.KEY_Return, Gdk.KEY_WebCam, Gdk.KEY_AudioRaiseVolume,
                                Gdk.KEY_AudioLowerVolume):
                if not isinstance(self.get_focus(), Gtk.Button) or event.keyval not in (Gdk.KEY_space, Gdk.KEY_Return):
                    self.press()
                    return True
            return False

        def shutdown(self):
            if self.torch is not None:
                self.torch.set(False)
            if self.lens is not None:
                self.lens.close()
            self.line.close()
            self._look(False)
            if self.lock_sub:
                self.session_bus.signal_unsubscribe(self.lock_sub)
                self.lock_sub = 0
            if self.covered_id:
                GLib.source_remove(self.covered_id)
                self.covered_id = 0
            super().shutdown()
    return PhoneCamera


def grey_sharpness(buf, caps, x, y):
    """lens.sharpness of a camera buffer: its first plane (NV12, I420), every
    second byte (YUY2), or one colour (RGB kinds)."""
    s = caps.get_structure(0)
    width, height, kind = s.get_value("width"), s.get_value("height"), s.get_value("format") or ""
    apart = 2 if kind in ("YUY2", "YVYU", "UYVY") else 3 if kind in ("RGB", "BGR") else 4 if len(kind) == 4 and kind[:3] in (
        "RGB", "BGR", "xRG", "xBG", "ARG", "ABG") else 1
    ok, info = buf.map(Gst.MapFlags.READ)
    if not ok:
        return 0
    try:
        stride = (width * apart + 3) & ~3
        data = memoryview(info.data)
        if apart == 1:
            return lens.sharpness(data, stride, width, height, x, y)
        return lens.sharpness(data[1::apart], stride // apart, width, height, x, y)
    finally:
        buf.unmap(info)


