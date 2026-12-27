# window.py: KiteOS Phone's own window for a phone app (or the phone's own
# screen), in place of the scrcpy program where the graphics chip can decode
# the stream (SMOOTHER-STREAMING.md §4). It takes the very options the agent
# gives scrcpy (server.request_from_scrcpy_args) and behaves as scrcpy does
# for KiteOS: the app id from SDL_APP_ID, a click is a touch, a right click is
# Back (kite-decor's Back button sends one), the middle button Home, the
# wheel and touchpad scroll (kite-phone-keys has already tuned the touchpad),
# typing as text (--prefer-text), a window that follows its display
# (--flex-display) resizes the phone's display, and "INFO: N fps" once a
# second (--print-fps) for the agent.
#   kite-phone-window [scrcpy options]       a window
#   kite-phone-window --check h264|h265      exit 0 when this computer can
#
# Exit status: 0 when closed; 75 (EX_TEMPFAIL) when the picture could not
# be decoded or drawn before the first frame, so the agent opens the window
# with scrcpy instead; 1 on other errors.
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time

from gi.repository import GLib

from kitephone import encoder, sessions
from kitephone.client import android, control, geometry, keymap, keyplan, protocol, server

EX_NO_PICTURE = 75
RESIZE_AFTER_MS = 120           # a window being dragged asks for its size once it rests
QUICK_FIRST_FRAME = 10.0        # no picture by then (after connecting): give up
ENCODE_ERROR_FOR = 10.0         # a stream that ends this soon after the phone's encoder failed ended by that


def log(level, text):
    # in one piece: the agent reads whole lines, and two threads write them
    print("%s: %s\n" % (level, text), end="", flush=True)


class Session:
    """The server on the phone and the two sockets; the picture goes to
    VIDEO, control messages go out through send()."""

    def __init__(self, request, adb, server_path, env):
        self.r = request
        self.adb = adb
        self.server_path = server_path
        self.env = env
        self.scid = server.random_scid()
        self.port = protocol.free_port()
        self.proc = None
        self.video_sock = None
        self.control_sock = None
        self.closing = False
        self.display_id = None          # the app's display on the phone, from the server's words
        self.back_checking = False
        self.encode_error_at = None     # when the server last said the phone's encoder failed
        self.lines = None               # the thread reading the server's words
        self.out = queue.Queue(maxsize=server.CONTROL_QUEUE_LIMIT)

    def run_adb(self, args):
        p = subprocess.run([self.adb] + args, env=self.env, capture_output=True, text=True, timeout=30)
        if p.returncode != 0:
            raise RuntimeError("adb %s: %s" % (args[2] if len(args) > 2 else "", (p.stdout + p.stderr).strip()))

    def start(self):
        """Pushes and starts the server, connects both sockets: VideoStart."""
        for kind, args in server.start_steps(self.r, self.scid, self.port, self.server_path):
            if kind == "shell":
                self.proc = subprocess.Popen([self.adb] + args, env=self.env, stdout=subprocess.PIPE,
                                             stderr=subprocess.STDOUT, text=True)
                self.lines = threading.Thread(target=self._server_lines, daemon=True)
                self.lines.start()
            else:
                self.run_adb(args)
        try:
            self.video_sock = protocol.connect_video(
                self.port, stopped=lambda: self.closing or self.proc.poll() is not None)
            if self.video_sock is None:
                raise RuntimeError("the phone's server did not answer")
            self.control_sock = protocol.connect_control(self.port)
            if self.control_sock is None:
                raise RuntimeError("no control connection")
        finally:
            subprocess.run([self.adb] + server.forward_remove_command(self.r, self.port), env=self.env,
                           capture_output=True, timeout=10)
        start = protocol.read_video_start(self.video_sock)
        threading.Thread(target=self._writer, daemon=True).start()
        threading.Thread(target=self._device_messages, daemon=True).start()
        for msg in server.after_connect_messages(self.r):
            self.send(msg)
        return start

    def _server_lines(self):
        for line in self.proc.stdout:
            line = line.rstrip()
            if self.display_id is None and server.display_id_of(line) is not None:
                self.display_id = server.display_id_of(line)
            if sessions.ENCODE_ERROR in line:
                self.encode_error_at = time.monotonic()
            if line and ("ERROR" in line or "WARN" in line or "Exception" in line):
                log("WARN", "server: " + line)

    def encoder_failed(self):
        """The stream has ended: because the phone's encoder failed? The
        server's last words may come a moment after the picture's socket
        closes. Not on the main loop."""
        if self.lines is not None:
            self.lines.join(1.0)
        return self.encode_error_at is not None and time.monotonic() - self.encode_error_at < ENCODE_ERROR_FOR

    def app_shown(self):
        """Does the app still show on its display? (True when it cannot be
        told: then nothing is done.) One adb call."""
        if self.display_id is None or not self.r.package:
            return True
        try:
            p = subprocess.run([self.adb] + server.shown_command(self.r), env=self.env, capture_output=True,
                               text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return True
        if p.returncode != 0 or "Display #" not in p.stdout:
            return True
        return server.app_shown(p.stdout, self.display_id, self.r.package)

    def check_after_back(self):
        """A moment after Back (a thread): the app gone from its display, it
        is started again, so the window never stays empty."""
        if self.back_checking or self.closing:
            return
        self.back_checking = True
        try:
            if not self.app_shown() and not self.closing:
                msg = server.start_again_message(self.r)
                if msg:
                    log("INFO", "the app left its display after Back: started again")
                    self.send(msg)
        finally:
            self.back_checking = False

    def send(self, msg):
        try:
            self.out.put_nowait(msg)
        except queue.Full:
            if not control.is_droppable(msg):
                self.out.put(msg)

    def _writer(self):
        while not self.closing:
            msg = self.out.get()
            if msg is None or not protocol.write_all(self.control_sock, msg):
                return

    def _device_messages(self):
        reader = protocol.DeviceMessageReader()
        while not self.closing:
            try:
                chunk = self.control_sock.recv(65536)
            except OSError:
                return
            if not chunk:
                return
            try:
                reader.feed(chunk)      # clipboard and the like: the companion carries those
            except protocol.ProtocolError:
                return

    def packets(self):
        return protocol.read_packets(self.video_sock)

    def stop(self):
        self.closing = True
        try:
            self.out.put_nowait(None)
        except queue.Full:
            pass
        for s in (self.video_sock, self.control_sock):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


class PhoneWindow:
    def __init__(self, request, options, session, scale):
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk, Gtk
        from kitephone.client import video
        self.Gdk, self.Gtk = Gdk, Gtk
        self.r = request
        self.opts = options
        self.session = session
        self.scale = scale
        self.frame = (0, 0)             # the picture's size in pixels, from the stream
        self.asked = None               # the display size last asked for (flex)
        # what the phone's encoder takes (KITE_PHONE_LIMITS, the agent's
        # encoder.Limits), None when it has not said
        self.limits = encoder.from_text(os.environ.get("KITE_PHONE_LIMITS"))
        self.resize_id = 0
        self.touches = {}               # GdkEventSequence -> pointer id
        self.held_keys = {}             # hardware keycode -> repeat count
        self.first_frame_at = None
        self.status = 0
        self.shown_before = 0
        # mapped keys (KEY-MAPPER.md): an app's keys play touches; Ctrl+Alt+K
        # or the title bar's keyboard button switches them off to type
        self.package = request.package
        self.keys = None
        self.note_pop = None
        self.note_id = 0
        self.editor = None              # the key editor while it is open (editor.KeyEditor)
        # the picture quality the phone draws at, in per cent (the agent's
        # KITE_PHONE_QUALITY); a step chosen in quality_menu goes back to the
        # agent, which opens the window again at it
        try:
            self.quality = int(os.environ.get("KITE_PHONE_QUALITY") or 0) or None
        except ValueError:
            self.quality = None
        if self.package:
            self.keys = keyplan.KeyMapper(session.send, lambda: self.frame, self.schedule)
            self.load_keys()

        self.win = Gtk.Window(title=options.window_title or "Phone")
        # no title bar of GTK's own: KiteOS's (kite-decor) is drawn instead,
        # with Back and the fit switch on a phone window, as for scrcpy's
        self.win.set_decorated(False)
        self.area = Gtk.DrawingArea()
        self.area.set_can_focus(True)
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                             Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.SCROLL_MASK |
                             Gdk.EventMask.SMOOTH_SCROLL_MASK | Gdk.EventMask.TOUCH_MASK |
                             Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.KEY_RELEASE_MASK)
        self.area.connect("draw", self.on_draw)
        self.area.connect("button-press-event", self.on_button)
        self.area.connect("button-release-event", self.on_button)
        self.area.connect("motion-notify-event", self.on_motion)
        self.area.connect("scroll-event", self.on_scroll)
        self.area.connect("touch-event", self.on_touch)
        self.area.connect("key-press-event", self.on_key)
        self.area.connect("key-release-event", self.on_key)
        self.area.connect("size-allocate", self.on_size)
        self.win.add(self.area)
        self.win.connect("delete-event", lambda *a: self.quit(0))
        # no finger left down when the keyboard goes elsewhere
        self.win.connect("focus-out-event", lambda *a: self.keys and self.keys.release_all())
        self.video = video.Video(request.video_codec, self.area, options.video_buffer_ms,
                                 on_error=self.on_video_error, rect=self.window_rect)

    # ------------------------------------------------------------ start
    def open(self, start):
        """START: the stream's VideoStart. The window opens at the picture's
        size in points (one pixel a pixel on the screen, as scrcpy with
        SDL_VIDEO_WAYLAND_SCALE_TO_DISPLAY), and the stream starts."""
        self.on_frame_size(start.width, start.height)
        w, h = self.initial_points()
        self.win.set_default_size(w, h)
        self.win.show_all()
        self.area.grab_focus()
        self.video.start()
        threading.Thread(target=self.read_stream, daemon=True).start()
        GLib.timeout_add(1000, self.tick)

    def initial_points(self):
        # a picture kept smaller than the window for the phone's encoder: the
        # agent says the window's size (sessions' "WxH", in points)
        m = re.fullmatch(r"(\d{1,5})x(\d{1,5})", os.environ.get("KITE_PHONE_POINTS") or "")
        if m and int(m.group(1)) and int(m.group(2)):
            return int(m.group(1)), int(m.group(2))
        fw, fh = self.frame
        if self.r.flex and self.r.display_width > 0:
            fw, fh = self.r.display_width, self.r.display_height
        if self.r.max_size and max(fw, fh) > self.r.max_size:
            k = self.r.max_size / float(max(fw, fh))
            fw, fh = fw * k, fh * k
        return max(1, round(fw / self.scale)), max(1, round(fh / self.scale))

    def read_stream(self):
        config = b""
        try:
            for head, payload in self.session.packets():
                if self.session.closing:
                    return
                if isinstance(head, protocol.SessionHeader):
                    GLib.idle_add(self.on_frame_size, head.width, head.height)
                    continue
                if head.config:
                    config = payload
                    continue
                if config:
                    payload, config = config + payload, b""
                self.video.push(payload, head.pts)
        except (OSError, EOFError, protocol.ProtocolError) as e:
            if not self.session.closing:
                log("INFO", "the stream ended: %s" % e)
        # an encoder that failed: 1, for the agent to open the window smaller
        failed = not self.session.closing and self.session.encoder_failed()
        GLib.idle_add(self.quit, 0 if self.first_frame_at and not failed else 1)

    def tick(self):
        shown = self.video.shown
        if shown and self.first_frame_at is None:
            self.first_frame_at = time.monotonic()
            log("INFO", "picture: %s" % self.video.describe())
        if self.opts.print_fps:
            log("INFO", "%d fps" % (shown - self.shown_before))
        self.shown_before = shown
        return True

    def on_video_error(self, text):
        log("ERROR", "picture: " + text)
        self.quit(EX_NO_PICTURE if self.first_frame_at is None else 1)
        return False

    def on_frame_size(self, w, h):
        self.frame = (w, h)
        if not self.r.flex:
            log("SIZE", "%dx%d" % (w, h))   # the phone's own picture (sessions.size_of)
        self.place()
        return False

    def quit(self, status=0):
        self.status = status
        if self.keys:
            self.keys.release_all()
        self.session.stop()
        self.video.stop()
        self.Gtk.main_quit()
        return True

    # ---------------------------------------------------------- drawing
    def picture_rect(self):
        a = self.area.get_allocation()
        fw, fh = self.frame
        if fw <= 0 or fh <= 0:
            return 0, 0, a.width, a.height
        return geometry.fit_rect(fw, fh, a.width, a.height)

    def window_rect(self):
        """The picture's area in the window, in points: all of it. waylandsink
        centres the picture in it with bars (as picture_rect() does for
        input), so the area's corner never moves: a subsurface's new position
        applies only when the window itself next commits, and GTK does not
        for a still window, so a moving corner left the picture a step behind
        (on opening, in full screen) until the window lost focus (owner's
        screenshots, 2026-12-11)."""
        a = self.area.get_allocation()
        return a.x, a.y, a.width, a.height

    def place(self):
        self.video.place()
        self.area.queue_draw()

    def on_draw(self, widget, cr):
        cr.set_source_rgb(0, 0, 0)      # bars around a picture of another shape
        cr.paint()
        return False

    def on_size(self, widget, alloc):
        self.place()
        if self.editor is not None:
            self.editor.place()
        if self.r.flex:
            if self.resize_id:
                GLib.source_remove(self.resize_id)
            self.resize_id = GLib.timeout_add(RESIZE_AFTER_MS, self.ask_display_size)

    def ask_display_size(self):
        """A display that follows its window: the window's area in pixels."""
        self.resize_id = 0
        a = self.area.get_allocation()
        size = geometry.display_pixels(a.width, a.height, self.scale, limits=self.limits, fps=self.r.max_fps)
        if size and size != self.asked:
            self.asked = size
            log("SIZE", "%dx%d" % size)     # for the agent, should the phone's encoder fail at it
            self.session.send(control.resize_display(*size))
        return False

    # ------------------------------------------------------------ input
    def position(self, x, y):
        a = self.area.get_allocation()
        fw, fh = self.frame
        return geometry.position(x, y, a.width, a.height, fw, fh)

    def back_check_soon(self):
        """Back at the app's first screen must not leave the window empty
        (owner, 2026-12-15): looked at once, a moment after the last Back
        (Android's closing animation first); nothing runs otherwise."""
        if not self.r.package:
            return
        if getattr(self, "back_check_id", 0):
            GLib.source_remove(self.back_check_id)

        def check():
            self.back_check_id = 0
            threading.Thread(target=self.session.check_after_back, daemon=True).start()
            return False
        self.back_check_id = GLib.timeout_add(server.BACK_CHECK_MS, check)

    def on_button(self, widget, ev):
        Gdk = self.Gdk
        widget.grab_focus()
        if ev.type not in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
            return True         # double and triple presses: the single ones already went
        down = ev.type == Gdk.EventType.BUTTON_PRESS
        if ev.get_source_device() and ev.get_source_device().get_source() == Gdk.InputSource.TOUCHSCREEN:
            return True         # a finger comes as touch events too
        if ev.button == 3:      # Back (kite-decor's Back button is a right click)
            self.session.send(control.back_or_screen_on(android.KeyAction.DOWN if down else android.KeyAction.UP))
            if not down:
                self.back_check_soon()
            return True
        if ev.button == 2:
            self.session.send(control.inject_keycode(android.KeyAction.DOWN if down else android.KeyAction.UP,
                                                     android.Key.HOME))
            return True
        if ev.button != 1:
            return True
        pos = self.position(ev.x, ev.y)
        if pos is None:
            return True
        b = android.MotionButton.PRIMARY
        self.session.send(control.inject_touch(
            android.MotionAction.DOWN if down else android.MotionAction.UP, control.POINTER_ID_MOUSE, pos,
            1.0 if down else 0.0, action_button=b, buttons=b if down else 0))
        return True

    def on_motion(self, widget, ev):
        if not ev.state & self.Gdk.ModifierType.BUTTON1_MASK:
            return False
        src = ev.get_source_device()
        if src and src.get_source() == self.Gdk.InputSource.TOUCHSCREEN:
            return True
        pos = self.position(ev.x, ev.y)
        if pos is not None:
            b = android.MotionButton.PRIMARY
            self.session.send(control.inject_touch(android.MotionAction.MOVE, control.POINTER_ID_MOUSE, pos,
                                                   1.0, buttons=b))
        return True

    def on_touch(self, widget, ev):
        Gdk = self.Gdk
        seq = ev.sequence
        if ev.type == Gdk.EventType.TOUCH_BEGIN:
            used = set(self.touches.values())
            self.touches[seq] = next(i for i in range(32) if i not in used)
            action = android.MotionAction.DOWN
        elif ev.type == Gdk.EventType.TOUCH_UPDATE:
            action = android.MotionAction.MOVE
        elif ev.type in (Gdk.EventType.TOUCH_END, Gdk.EventType.TOUCH_CANCEL):
            action = android.MotionAction.UP if ev.type == Gdk.EventType.TOUCH_END else android.MotionAction.CANCEL
        else:
            return False
        pid = self.touches.get(seq)
        if pid is None:
            return True
        if action in (android.MotionAction.UP, android.MotionAction.CANCEL):
            self.touches.pop(seq, None)
        pos = self.position(ev.x, ev.y)
        if pos is not None:
            self.session.send(control.inject_touch(action, pid, pos,
                                                   0.0 if action == android.MotionAction.UP else 1.0))
        return True

    def on_scroll(self, widget, ev):
        pos = self.position(ev.x, ev.y)
        if pos is None:
            return True
        ok, dx, dy = ev.get_scroll_deltas()
        if ok:
            # one unit a wheel notch, as SDL: a touchpad comes already scaled
            # and held to one axis by kite-phone-keys (its glide included)
            h, v = geometry.scroll_amount(dx, dy)
        else:
            h, v = geometry.scroll_direction_amount(int(ev.direction))
        if h or v:
            self.session.send(control.inject_scroll(pos, h, v))
        return True

    # ------------------------------------------------------- mapped keys
    def schedule(self, ms, work):
        GLib.timeout_add(max(0, int(ms)), lambda: (work(), False)[1])

    def load_keys(self):
        try:
            km = keymap.load(self.package)
        except (OSError, ValueError) as e:
            log("WARN", "keys: %s" % e)
            return
        self.keys.set_keymap(km)

    def keys_on(self):
        return bool(self.keys and self.keys.keymap is not None and self.keys.keymap.enabled)

    def toggle_keys(self, *args):
        if not self.keys:
            return False
        on = not self.keys_on()
        try:
            km = keymap.set_enabled(self.package, on)
        except (OSError, ValueError) as e:
            log("WARN", "keys: %s" % e)
            return False
        self.keys.set_keymap(km)          # lets every finger go
        has = bool(km.bindings)
        self.note("Keys on" if on and has else "Keys off" if not on else "Keys on (none set)")
        return False

    def note(self, text):
        """A short note over the picture (a pop-over: the picture's own
        surface lies over the window, a pop-over over both)."""
        Gtk = self.Gtk
        if self.note_pop is None:
            self.note_pop = Gtk.Popover(relative_to=self.area, modal=False)
            self.note_pop.set_position(Gtk.PositionType.BOTTOM)
            label = Gtk.Label()
            for side in ("start", "end"):
                getattr(label, "set_margin_" + side)(14)
            label.set_margin_top(8)
            label.set_margin_bottom(8)
            label.show()
            self.note_pop.add(label)
        a = self.area.get_allocation()
        r = self.Gdk.Rectangle()
        r.x, r.y, r.width, r.height = a.width // 2, 24, 1, 1
        self.note_pop.set_pointing_to(r)
        self.note_pop.get_child().set_text(text)
        self.note_pop.popup()
        if self.note_id:
            GLib.source_remove(self.note_id)
        self.note_id = GLib.timeout_add(1200, self.hide_note)

    def hide_note(self):
        self.note_id = 0
        if self.note_pop:
            self.note_pop.popdown()
        return False

    def keys_menu(self, *args):
        """The title bar's keyboard button (phonectl keys -> SIGUSR1)."""
        if not self.keys:
            return True
        Gtk = self.Gtk
        menu = Gtk.Menu()
        on = Gtk.CheckMenuItem(label="Mapped keys")
        on.set_active(self.keys_on())
        on.connect("toggled", lambda item: self.toggle_keys())
        menu.append(on)
        menu.append(Gtk.SeparatorMenuItem())
        edit = Gtk.MenuItem(label="Edit keys\u2026")
        edit.connect("activate", lambda item: GLib.idle_add(self.edit_keys))
        menu.append(edit)
        menu.show_all()
        menu.attach_to_widget(self.area, None)
        # under the title bar's keyboard button: kite-decor's sixth 46-point
        # cell from the right (close, maximise, minimise, full screen, fit)
        a = self.area.get_allocation()
        r = self.Gdk.Rectangle()
        r.x, r.y, r.width, r.height = max(0, a.width - 6 * 46), 0, 46, 1
        menu.popup_at_rect(self.area.get_window(), r, self.Gdk.Gravity.NORTH_WEST, self.Gdk.Gravity.NORTH_WEST, None)
        self.win.present()
        return True

    def quality_menu(self, *args):
        """The title bar's quality button (phonectl quality -> SIGUSR2): the
        steps, the window's own ticked. A step chosen is printed for the
        agent ("QUALITY: 60"), which opens the window again at it."""
        if not self.package:
            return True
        Gtk = self.Gtk
        menu = Gtk.Menu()
        head = Gtk.MenuItem(label="Picture quality")
        head.set_sensitive(False)
        menu.append(head)
        group = None
        for q in sessions.QUALITY_STEPS:
            item = Gtk.RadioMenuItem.new_with_label_from_widget(group, "%d %%" % q)
            group = group or item
            item.set_active(q == self.quality)
            item.connect("activate", self.on_quality, q)
            menu.append(item)
        menu.show_all()
        menu.attach_to_widget(self.area, None)
        # under the title bar's quality button: kite-decor's seventh 46-point
        # cell from the right (close, maximise, minimise, full screen, fit, keys)
        a = self.area.get_allocation()
        r = self.Gdk.Rectangle()
        r.x, r.y, r.width, r.height = max(0, a.width - 7 * 46), 0, 46, 1
        menu.popup_at_rect(self.area.get_window(), r, self.Gdk.Gravity.NORTH_WEST, self.Gdk.Gravity.NORTH_WEST, None)
        self.win.present()
        return True

    def on_quality(self, item, q):
        if item.get_active() and q != self.quality:
            log("QUALITY", "%d" % q)

    def edit_keys(self):
        """Edit keys...: the editor over the picture; Done or Escape saves."""
        if not self.keys or self.editor is not None:
            return False
        from kitephone.client import editor
        try:
            current = keymap.load(self.package)
        except (OSError, ValueError) as e:
            log("WARN", "keys: %s" % e)
            return False
        self.keys.release_all()
        self.editor = editor.KeyEditor(self.win, self.area, current, keymap.preset_for(self.package),
                                       lambda: self.frame, self.keys_edited)
        return False

    def keys_edited(self, edited):
        self.editor = None
        try:
            keymap.save(edited, self.package)
        except (OSError, ValueError) as e:
            log("WARN", "keys: %s" % e)
        self.keys.set_keymap(edited)
        n = len(edited.bindings)
        self.note("%d key%s saved" % (n, "" if n == 1 else "s") if n else "No keys mapped")
        self.area.grab_focus()

    def on_key(self, widget, ev):
        Gdk = self.Gdk
        if self.editor is not None:
            return self.editor.key(ev)      # while editing, every key is the editor's
        down = ev.type == Gdk.EventType.KEY_PRESS
        ctrl_alt = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK
        if self.keys and ev.keyval in (Gdk.KEY_k, Gdk.KEY_K) and (ev.state & ctrl_alt) == ctrl_alt:
            if down:
                self.toggle_keys()
            return True
        if self.keys_on():
            evdev = keymap.evdev_from_gtk_hardware_keycode(ev.hardware_keycode)
            if evdev is not None:
                if down:
                    repeat = ev.hardware_keycode in self.held_keys
                    if self.keys.key_down(evdev, int(ev.state), repeat=repeat):
                        self.held_keys[ev.hardware_keycode] = self.held_keys.get(ev.hardware_keycode, -1) + 1
                        return True
                elif self.keys.key_up(evdev):
                    self.held_keys.pop(ev.hardware_keycode, None)
                    return True
        mode = self.opts.key_mode
        code = android.key_event_keycode(ev.keyval, ev.state, mode)
        if code is None:
            if down:
                ch = Gdk.keyval_to_unicode(ev.keyval)
                text = chr(ch) if ch else ""
                if text and text.isprintable() and android.text_is_injected(text, mode):
                    self.session.send(control.inject_text(text))
            return True
        if down:
            repeat = self.held_keys.get(ev.hardware_keycode, -1) + 1
            self.held_keys[ev.hardware_keycode] = repeat
        else:
            repeat = 0
            self.held_keys.pop(ev.hardware_keycode, None)
        meta = android.meta_state(ev.state, ev.keyval, down)
        self.session.send(control.inject_keycode(android.KeyAction.DOWN if down else android.KeyAction.UP,
                                                 code, repeat, meta))
        return True


def check(codec):
    from kitephone.client import video
    return 0 if video.available(codec) else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 2 and argv[0] == "--check":
        return check(argv[1])
    try:
        request, options = server.request_from_scrcpy_args(argv)
    except server.BuildError as e:
        log("ERROR", str(e))
        return 1
    # GTK would read some of scrcpy's options (--display) as its own
    sys.argv[1:] = []
    app_id = os.environ.get("SDL_APP_ID")
    if app_id:
        GLib.set_prgname(app_id)        # the Wayland app id KiteOS knows phone windows by
    # the pixels a point the phone draws at (sessions.own_draw_scale, from
    # the agent), else the screen's own
    try:
        scale = float(os.environ.get("KITE_PHONE_DRAW") or 0)
    except ValueError:
        scale = 0
    scale = scale if scale >= sessions.MIN_DRAW else (sessions.screen()[0] or 1.0)
    adb = os.environ.get("ADB") or "adb"
    server_path = os.environ.get("SCRCPY_SERVER_PATH") or "/usr/lib/kite/phone/tools/scrcpy-server"
    session = Session(request, adb, server_path, dict(os.environ))
    try:
        start = session.start()
    except Exception as e:      # adb, the server, the sockets: scrcpy's own words where it has them
        session.encoder_failed()        # (its last words first)
        log("ERROR", str(e))
        session.stop()
        return 1
    log("INFO", "Device: %s, %dx%d, own window (GPU)" % (start.device_name, start.width, start.height))
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    Gtk.Widget.set_default_direction(Gtk.TextDirection.LTR)     # English words: see kiteui.py
    try:                        # KiteOS's own window: not the theme's controls for other apps
        sys.path.append("/usr/lib/kite/ui")
        import kitetheme
        kitetheme.mark_own()
    except Exception as e:      # (an older kite-shell)
        log("INFO", "kitetheme: %s" % e)
    try:
        window = PhoneWindow(request, options, session, scale)
    except Exception as e:      # no decoder or no Wayland sink after all: scrcpy instead
        log("ERROR", "picture: %s" % e)
        session.stop()
        return EX_NO_PICTURE
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, window.quit, 0)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, window.quit, 0)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, window.keys_menu)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, window.quality_menu)

    def no_picture():
        if window.first_frame_at is None and not session.closing:
            log("ERROR", "no picture after %d s" % QUICK_FIRST_FRAME)
            window.quit(EX_NO_PICTURE)
        return False

    GLib.timeout_add(int(QUICK_FIRST_FRAME * 1000), no_picture)
    window.open(start)
    Gtk.main()
    return window.status
