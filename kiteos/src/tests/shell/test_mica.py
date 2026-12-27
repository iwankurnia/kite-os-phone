"""kiteshell.mica: the desktop's wallpaper, frosted, under KiteOS Phone's
column (owner, 2026-12-12: "for kite-phone use the blur from wallpaper one").
No compositor, no screen: the picture's size, the blur, the cache key, where
a window lies on its output, and the phone app's use of it.

Runs with pytest or plain python (python3 tests/shell/test_mica.py)."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")
PHONE = os.path.join(REPO, "packages", "kite-phone", "usr", "lib", "kite", "phone", "kite-phone")
sys.path.insert(0, SHELL)

from kiteshell import mica  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_worked_out_small():
    assert mica.small_size(1536, 864) == (213, 120)
    assert mica.small_size(1920, 1080) == (213, 120)
    assert mica.small_size(200, 100) == (200, 100)        # never enlarged


def test_frost_blurs_and_keeps_colour():
    """A sharp black and white edge comes out as a ramp; a flat colour stays
    (more saturated, never shifted to another hue)."""
    width, height = 40, 10
    data = bytearray()
    for _y in range(height):
        for x in range(width):
            v = 0 if x < width // 2 else 255
            data += bytes((v, v, v, 255))
    out = mica.frost(bytes(data), width, height, 3.0)
    row = [out[(5 * width + x) * 4] for x in range(width)]
    assert row[0] < 20 and row[-1] > 235, row
    assert len([v for v in row if 20 <= v <= 235]) >= 6, row
    flat = mica.frost(bytes((40, 120, 200, 255)) * (8 * 8), 8, 8, 2.0)   # BGRx: an orange
    b, g, r = flat[0], flat[1], flat[2]
    assert r > g > b, (b, g, r)                          # still the same orange ...
    assert r >= 200 and b <= 40, (b, g, r)               # ... a touch more colourful


def test_the_frost_is_even_up_to_the_edges():
    """1366 x 768 held upright: rounding left a part of the last row free, and the blur drew a dark foot."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "grey.png")
        grey = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 320, 180)
        grey.fill(0xc0c0c0ff)
        grey.savev(path, "png", [], [])
        for width, height in ((768, 1366), (360, 740), (1366, 768)):
            data = bytes(mica.make(path, "fill", width, height).get_data())
            assert min(data[0::4]) >= 190, (width, height, min(data[0::4]))


def test_picture_key_follows_the_file_and_fit():
    with tempfile.NamedTemporaryFile(suffix=".jpg") as f:
        a = mica.picture_key(f.name, "fill")
        assert a == mica.picture_key(f.name, "fill")
        assert a != mica.picture_key(f.name, "fit")
        f.write(b"x")
        f.flush()
        os.utime(f.name, ns=(1, 1))
        assert a != mica.picture_key(f.name, "fill")


class FakeWindow:
    def __init__(self, title="Phone"):
        self.title = title

    def get_title(self):
        return self.title


def follow_for(view, output):
    f = mica.Follow.__new__(mica.Follow)
    f.window, f.changed, f.watch, f.ids = FakeWindow(), None, None, []
    f.drag_watch, f.dragged = None, None
    f.view, f.output = view, output
    f.outputs = {output[0]: output} if output else {}
    return f


def test_origin_is_the_window_corner_on_its_desktop():
    """The compositor's geometry (no shadow), never its bbox: seen on the
    Chromebook, a restarted Phone window at (173, 74) had its bbox at (424, 74)
    and then (23, 441) while it opened."""
    out = ("eDP-1", 1536, 864)
    f = follow_for({"geometry": {"x": 173, "y": 74}, "bbox": {"x": 23, "y": 441}}, out)
    assert f.origin() == (173, 74)
    # off the left edge (seen dragging the Phone window: x -117): it keeps its
    # place, never wrapped to the screen's right side
    f = follow_for({"geometry": {"x": -117, "y": 40, "width": 1202, "height": 676}}, out)
    assert f.origin() == (-117, 40)
    f = follow_for({"geometry": {"x": 1536 + 200, "y": 40, "width": 600, "height": 400}}, out)
    assert f.origin() == (200, 40)                        # on the next desktop
    f = follow_for({"geometry": {"x": -1536 + 10, "y": 40, "width": 600, "height": 400}}, out)
    assert f.origin() == (10, 40)                         # on the one before
    assert follow_for(None, out).origin() is None
    assert follow_for({"geometry": {}}, None).origin() is None


def test_a_drag_report_moves_the_picture_with_the_window():
    """Wayfire moves a dragged window only at the drop; kite-place's
    drag-watch reports where it is drawn meanwhile (plug-ins 0.5.25)."""
    calls = []
    out = ("eDP-1", 1536, 864)
    f = follow_for({"id": 7, "geometry": {"x": 100, "y": 50, "width": 1202, "height": 676}}, out)
    f.changed = lambda: calls.append(f.origin())
    f.refresh = lambda: None
    f.on_drag({"event": "view-drag", "view-id": 8, "x": 1, "y": 1})      # another window
    assert calls == [] and f.origin() == (100, 50)
    f.on_drag({"event": "view-drag", "view-id": 7, "x": 300, "y": 220})
    assert calls == [(300, 220)]
    f.on_drag({"event": "view-drag", "view-id": 7, "x": -40, "y": 230})
    assert f.origin() == (-40, 230)                       # partly off the left edge
    f.on_drag({"event": "view-drag-done", "view-id": 7})
    assert f.dragged is None and f.origin() == (100, 50)  # its geometry again (moved by then)


def test_a_drag_over_another_screen_shows_that_screens_wallpaper():
    f = follow_for({"id": 7, "geometry": {"x": 100, "y": 50, "width": 600, "height": 400}}, ("eDP-1", 1536, 960))
    f.outputs["HDMI-A-1"] = ("HDMI-A-1", 1920, 1080)
    f.refresh = lambda: None
    f.on_drag({"event": "view-drag", "view-id": 7, "output": "HDMI-A-1", "x": 1500, "y": 900})
    assert f.output[0] == "HDMI-A-1" and f.origin() == (1500, 900)       # low on the screen above: not wrapped


def test_kite_place_reports_drags():
    src = os.path.join(REPO, "compositor", "kite-wayfire", "src", "kite-place.cpp")
    code = read(src)
    assert 'ipc->register_method("kite-place/drag-watch", on_drag_watch);' in code
    assert "drag_helper->connect(&on_drag_motion);" in code
    assert "get_transformer<wf::move_drag::scale_around_grab_t>()" in code
    assert "if (drag_watchers.empty() || !view || !out)" in code      # nothing unless watched
    meson = read(os.path.join(REPO, "compositor", "kite-wayfire", "meson.build"))
    assert "place_args += ['-DKITE_HAVE_IPC']" in meson
    assert mica.DRAG_WATCH == "kite-place/drag-watch"


def test_pause_keeps_the_drag_reports():
    closed = []

    class W:
        def __init__(self, name):
            self.name = name

        def close(self):
            closed.append(self.name)
    f = follow_for({"id": 7, "geometry": {"x": 0, "y": 0, "width": 10, "height": 10}}, ("o", 100, 100))
    f.watch, f.drag_watch = W("events"), W("drags")
    f.pause()
    assert closed == ["events"] and f.watch is None and f.drag_watch is not None
    f.dragged = (5, 5)
    assert f.dragging()
    f.stop()
    assert closed == ["events", "drags"] and not f.dragging()


def test_only_this_process_window_is_followed():
    f = follow_for(None, None)
    me = {"pid": os.getpid(), "type": "toplevel", "title": "Phone"}
    assert f.mine(me)
    assert not f.mine(dict(me, pid=os.getpid() + 1))
    assert not f.mine(dict(me, title="X"))               # a phone app's own window
    assert not f.mine(dict(me, type="panel"))


def test_every_kite_window_has_mica_and_phone_uses_it():
    """Owner: "now apply the same to all kite apps": kiteui.Window paints Mica
    under every title bar; side columns opt in with kiteui.mica_side."""
    ui = read(os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "ui", "kiteui.py"))
    assert "        self._mica_setup()\n" in ui
    assert 'self.header.connect("draw", self._draw_header)' in ui
    assert "Gtk.STYLE_PROVIDER_PRIORITY_USER + 5" in ui and "headerbar.kite-header.kite-mica" in ui
    assert "MICA_TINT = 0.90" in ui
    # the bar's own colour: the tab row's in a tabbed window, dark in dark and mixed mode
    assert 'name = ("kite_dark_" if dark else "kite_") + ("tabbar" if tabbed else "page")' in ui
    # only focused or dragged (the compositor's drag takes the focus)
    assert "return f is not None and (self.is_active() or f.dragging())" in ui
    assert "self._mica_follow.pause()" in ui
    code = read(PHONE)
    assert "self.side = kiteui.mica_side(side)" in code
    assert "draw_header" not in code and "mica.Follow" not in code     # kiteui's now
    assert ".kite-phone-side { background-color: alpha(mix(@theme_bg_color, @theme_fg_color, 0.03), 0.90);" in code
    # no empty notice strip above it: the notice boxes hide while empty
    assert 'box.connect("remove", lambda b, _child: b.set_visible(bool(b.get_children())))' in code
    assert "self.other_box.show_all()" not in code      # show_all skips a no-show-all box


def test_app_side_columns_opt_in():
    usr = os.path.join(REPO, "packages", "kite-shell", "usr")
    for path, css, rule in (
            ("lib/kite/apps/kitefiles/sidebar.py", "share/kite/apps/files.css",
             ".kite-files-side { background-color: alpha(@kf_surface, 0.90); }"),
            ("bin/kite-tasks", "share/kite/apps/tasks.css",
             "background-color: alpha(@kite_page, 0.90); }"),
            ("lib/kite/apps/kite-music", "share/kite/apps/music.css",
             ".kite-music-side { background-color: alpha(@kite_page, 0.90); }"),
            ("lib/kite/shell/kitesettings/app.py", "share/kite/shell/settings.css",
             ".kite-settings-side { background-color: alpha(@kite_page, 0.90); }"),
            # "in camera give this bar mica as well": the shutter bar
            ("lib/kite/apps/kite-camera", "share/kite/apps/camera.css",
             ".kite-camera-bar { background-color: alpha(@kite_page, 0.90);")):
        assert "kiteui.mica_side(" in read(os.path.join(usr, path)), path
        assert rule in read(os.path.join(usr, css)), css


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("ok", name)
