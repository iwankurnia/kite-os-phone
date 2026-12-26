"""The tablet layout (owner, 2026-12-13: "learn from android tablet, dont want
half bake layout"): a status bar along the top with notification icons, the
date and time and the tray; full-screen shades pulled down from it; new
notifications dropping in at the top centre; a swipe down from the top edge
over a full-screen app. Automatic in tablet mode, the Quick settings tile by
hand, as the on-screen keyboard. No screen: the rules, and the wiring read
from the sources."""
import datetime
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)
sys.path.insert(0, os.path.join(os.path.dirname(SHELL), "ui"))      # kiteui, for the Settings page

from kiteshell import clock, notify, popup, statusbar, tabletlayout  # noqa: E402


def read(name):
    with open(os.path.join(SHELL, "kiteshell", name), encoding="utf-8") as f:
        return f.read()


# ------------------------------------------------- when it is in force --
def test_auto_follows_tablet_mode():
    tabletlayout.reset()
    seen = []
    tabletlayout.listeners.append(lambda: seen.append(tabletlayout.active()))
    assert tabletlayout.choice() == "auto" and not tabletlayout.active()
    tabletlayout.set_auto(True)                 # keyboard off
    assert tabletlayout.active() and seen == [True]
    tabletlayout.set_auto(True)                 # nothing changed: nobody told
    assert seen == [True]
    tabletlayout.set_auto(False)
    assert not tabletlayout.active() and seen == [True, False]
    tabletlayout.reset()


def test_desktop_and_tablet_stay_whatever_tablet_mode_says():
    """Owner, 2026-12-14: "desktop and tablet: stay on the layout whatever in
    desktop mode or in tablet mode; auto: auto detect, like now"."""
    tabletlayout.reset()
    seen = []
    tabletlayout.listeners.append(lambda: seen.append(tabletlayout.active()))
    tabletlayout.choose("tablet", save=False)
    assert tabletlayout.active() and seen == [True]
    tabletlayout.set_auto(True)
    tabletlayout.set_auto(False)                # a keyboard back: still tablet
    assert tabletlayout.active() and seen == [True]
    tabletlayout.choose("desktop", save=False)
    tabletlayout.set_auto(True)                 # tablet mode: still desktop
    assert not tabletlayout.active() and seen == [True, False]
    tabletlayout.choose("auto", save=False)     # Auto again: tablet mode is on
    assert tabletlayout.active() and seen == [True, False, True]
    tabletlayout.reset()


def test_toggle_keeps_the_other_layout(monkeypatch):
    saved = []                                  # never the account's real shell.ini (it did, 2026-12-20)
    monkeypatch.setattr(tabletlayout, "_save", saved.append)
    tabletlayout.reset()
    tabletlayout.toggle()                       # `kite-shell-action tablet-layout`
    assert tabletlayout.choice() == "tablet" and tabletlayout.active()
    tabletlayout.set_auto(True)
    tabletlayout.toggle()
    assert tabletlayout.choice() == "desktop" and not tabletlayout.active()
    assert saved == ["tablet", "desktop"]
    tabletlayout.reset()


def test_wanted_and_parse():
    assert tabletlayout.wanted(True, "auto") and not tabletlayout.wanted(False, "auto")
    assert tabletlayout.wanted(False, "tablet") and not tabletlayout.wanted(True, "desktop")
    assert tabletlayout.parse(" Tablet ") == "tablet" and tabletlayout.parse(None) == "auto"
    assert tabletlayout.parse("sideways") == "auto"
    assert tabletlayout.label("desktop") == "Desktop layout" and tabletlayout.label("auto") == "Auto layout"


def test_the_choice_is_read_from_shell_ini_and_followed(tmp_path, monkeypatch):
    from kiteshell import shellconf
    monkeypatch.setattr(shellconf, "values", lambda: {"layout": "tablet"})
    monkeypatch.setattr(shellconf, "watch", lambda cb: None)
    tabletlayout.reset()
    tabletlayout._choice = None                 # not read yet
    assert tabletlayout.choice() == "tablet" and tabletlayout.active()
    monkeypatch.setattr(shellconf, "values", lambda: {"layout": "desktop"})
    tabletlayout._on_keys({"layout"})           # changed elsewhere (kite-shell-config)
    assert tabletlayout.choice() == "desktop" and not tabletlayout.active()
    tabletlayout.reset()


def test_quick_settings_tile_works_as_dark_mode():
    """Owner, 2026-12-14: "like light/dark mode": the tile named after the
    choice, a click switches, its › opens a chooser of the three."""
    source = read("quick.py")
    assert 'Tile(tabletlayout.TITLE, self.toggle_layout, lambda: self.show_page("layout")' in source
    assert "class LayoutPage(Page):" in source and "tabletlayout.choose(row.key)" in source
    assert 'self.stack.add_named(self.layout_page, "layout")' in source
    assert "self.layout_page.entered()" in source and "self.layout_page.left()" in source
    assert tabletlayout.CHOICES == ("desktop", "tablet", "auto")
    for word in tabletlayout.CHOICES:
        assert tabletlayout.EXPLAIN[word] and tabletlayout.NAMES[word]
        icon = os.path.join(SHELL, "..", "..", "..", "share", "icons", "KiteOS", "symbolic", "status",
                            tabletlayout.ICONS[word] + ".svg")
        assert os.path.exists(icon), icon


# ------------------------------------------------------- the status bar --
def test_zones_landscape_three_parts():
    """Owner: "on landscape mode, make it 3 section of swipe ... quick setting,
    calendar only, notification", then "make left and right is 35%"."""
    assert statusbar.zone_for(0, 1000) == "notes" and statusbar.zone_for(349, 1000) == "notes"
    assert statusbar.zone_for(350, 1000) == "calendar" and statusbar.zone_for(649, 1000) == "calendar"
    assert statusbar.zone_for(650, 1000) == "quick" and statusbar.zone_for(999, 1000) == "quick"
    assert statusbar.shade_part("notes", False) == "notes" and statusbar.shade_part("calendar", False) == "calendar"
    # "on potrait should also like that": the same three zones
    assert statusbar.zone_for(349, 1000, portrait=True) == "notes"
    assert statusbar.zone_for(500, 1000, portrait=True) == "calendar"
    assert statusbar.zone_for(700, 1000, portrait=True) == "quick"
    assert statusbar.shade_part("notes", True) == "notes" and statusbar.shade_part("quick") is None
    cal = read("clock.py")
    geo = cal[cal.index("def shade_geometry"):cal.index("def shade_solid")]
    assert 'part == "notes"' in geo and 'part == "calendar"' in geo
    assert 'self.shade_part = getattr(self, "next_part", None) if self.shade else None' in read("popup.py")


def test_bell_count_and_hover_groups():
    source = read("statusbar.py")
    assert "panel.badge_text(count)" in source and "status-badge" in source
    assert "notifications-disabled-symbolic" in source                # Do not disturb crosses the bell
    for name in ("status-notes-group", "status-clock-group", "status-icons-group"):
        assert 'group_button("%s")' % name in source
    assert "popup.opened_hooks.append" in source and '"open"' in source
    assert "self.statusbar.set_notes(history, dnd, count)" in read("panel.py")


def test_clock_text_one_line():
    now = datetime.datetime(2026, 12, 13, 9, 41)                # a Sunday
    gap = chr(0x2002)                                           # an en space between date and time
    day, month = clock.weekday_abbr(6), clock.month_abbr(12)    # the language in use ("Sun", "Dec")
    assert statusbar.clock_text(now, True, "dmy") == "%s 13 %s%s09:41" % (day, month, gap)
    assert statusbar.clock_text(now, True, "ymd") == "%s 13 %s%s09:41" % (day, month, gap)
    text = statusbar.clock_text(now, False, "mdy")
    assert text.startswith("%s %s 13%s" % (day, month, gap)) and "9:41" in text


def test_note_icons_three_apps_newest_first_and_a_dot_for_more():
    history = [{"app_name": a, "desktop_entry": ""} for a in ("Mail", "Chat", "Mail", "News", "Files")]
    picked, more = statusbar.note_apps(history)
    assert [n["app_name"] for n in picked] == ["Mail", "Chat", "News"] and more
    picked, more = statusbar.note_apps(history[:3])
    assert [n["app_name"] for n in picked] == ["Mail", "Chat"] and not more
    assert statusbar.note_apps([]) == ([], False)


def test_status_bar_is_a_top_layer_surface_with_its_exclusive_zone():
    source = read("statusbar.py")
    assert "GtkLayerShell.Edge.TOP" in source and "set_exclusive_zone(self.window, HEIGHT)" in source
    assert "Layer.TOP" in source and "Layer.OVERLAY" in source      # under a full-screen app; over it when revealed
    assert statusbar.HEIGHT == 30 and statusbar.NOTE_ICONS == 3
    # a pull claims only once it is one: a tap on a tray icon stays the icon's
    assert "PropagationPhase.CAPTURE" in source and "EventSequenceState.CLAIMED" in source
    # each app's own icon in its colours (owner chose these over monochrome after trying both)
    icon = source[source.index("def note_icon"):source.index("class StatusBar")]
    assert "Gtk.Image.new_from_gicon(gicon" in icon and "saturate" not in icon
    assert "application-x-executable" in icon                       # no icon: the generic app icon, not a second bell


def test_taskbar_hands_its_right_end_over():
    source = read("panel.py")
    layout = source[source.index("def apply_layout"):source.index("# ---- the keyboard ----")]
    for needle in ("take_tray(self.tray.widget)", "self.right.hide()", "self.desktop_button.hide()",
                   "give_tray()", "self.right.show()", "popup.close_all()"):
        assert needle in layout, needle
    assert "tabletlayout.listeners.append(self.apply_layout)" in source
    assert "self.statusbar.set_status(names, tip, charge)" in source
    assert "self.statusbar.set_notes(history, dnd, count)" in source


def test_tablet_mode_and_the_tile_are_wired():
    assert "tabletlayout.set_auto(on)" in read("tablet.py")
    quick = read("quick.py")
    assert "Tile(tabletlayout.TITLE, self.toggle_layout" in quick
    assert "wanted.append(self.layout_tile)" in quick


# ------------------------------------------------------------ the shades --
def test_shade_comes_down_from_the_top():
    assert popup.shade_y(400, 1.0) == popup.GAP
    assert popup.shade_y(400, 0.0) == popup.GAP - 400 - popup.GAP
    assert popup.shade_y(400, 0.5) == popup.GAP - 204
    assert popup.shade_y(400, 0.0, slide=False) == popup.GAP          # Reduce motion: it fades


def test_quick_settings_top_right_in_landscape_centred_in_portrait():
    x, w, h = popup.shade_box(1920, 1048, 420, 600)
    assert (x, w, h) == (1920 - 420 - popup.GAP, 420, 600)
    x, w, h = popup.shade_box(1048, 1888, 420, 600)
    assert w == popup.portrait_width(1048) and x == (1048 - w) // 2    # portrait: centred, 90 % wide
    assert popup.shade_box(1920, 500, 420, 900)[2] == 500 - 2 * popup.GAP    # never taller than the room


def test_shade_wiring():
    source = read("popup.py")
    assert 'SHADE_NAMESPACE = "kite-shade"' in source
    assert "set_exclusive_zone(win, -1)" in source                    # over the taskbar too
    assert "GtkLayerShell.Edge.TOP, statusbar.HEIGHT" in source       # under the status bar
    assert "fullscreen_in_front()" in source
    assert 'edge == "top"' in source


def test_notification_shade_columns():
    source = read("clock.py")
    arrange = source[source.index("def arrange(self, shade, portrait)"):source.index("def set_compact")]
    assert "Orientation.HORIZONTAL" in arrange and "SHADE_CALENDAR" in arrange
    assert "set_compact(True" in arrange                               # portrait: the week
    # landscape: the notifications left, the calendar right (owner, after trying it)
    assert "(self.cal_card, self.notes_col) if portrait else (self.notes_col, self.cal_card)" in arrange
    assert "self.notes_col.set_halign(Gtk.Align.START)" in arrange
    days = [(datetime.date(2026, 11, 30) + datetime.timedelta(days=i), True) for i in range(42)]
    assert clock.week_row(days, datetime.date(2026, 12, 13)) == 1
    assert clock.week_row(days, datetime.date(2026, 11, 30)) == 0
    assert clock.week_row(days, datetime.date(2027, 3, 1)) == 0


def test_swipe_a_notification_away_in_the_list():
    assert clock.swipe_dismisses(140, 400)
    assert not clock.swipe_dismisses(100, 400)
    assert clock.swipe_dismisses(-40, 400, speed=-1.0)                 # a flick
    assert not clock.swipe_dismisses(40, 400, speed=-1.0)              # flicked back


# --------------------------------------------------- notifications at the top --
def test_heads_up_swipes():
    assert notify.swipe_outcome(0, -60, True) == "away"
    assert notify.swipe_outcome(0, -60, False) is None                # bottom right: up does nothing
    assert notify.swipe_outcome(150, 10, True) == "dismiss"
    assert notify.swipe_outcome(150, 10, False) == "dismiss"
    assert notify.swipe_outcome(20, -10, True) is None


def test_heads_up_drops_from_the_top_centre():
    source = read("notify.py")
    place = source[source.index("def place_window"):source.index("def show_window")]
    assert "Edge.TOP, top" in place and "Edge.RIGHT, not top" in place
    assert "SLIDE_DOWN" in source and "reorder_child(card.revealer, 0)" in source
    assert "self.owner.close(self.note.id, EXPIRED)" in source         # away: still in the list


# ----------------------------------------------------------- the top edge --
def test_top_edge_over_full_screen_apps():
    source = read("gestures.py")
    assert 'TOP_METHOD = "kite-edge/top"' in source
    assert 'edge == "top" and phase == "begin"' in source and "bar.reveal()" in source
    assert "tabletlayout.listeners.append(self.follow_layout)" in source
    bar = read("statusbar.py")
    assert bar.count("top_edge_changed()") >= 3


def test_mica_under_the_status_bar_and_the_shades():
    bar, pop, mica = read("statusbar.py"), read("popup.py"), read("mica.py")
    assert "def paint_at(cr, widget, monitor, x, y, alpha=1.0)" in mica
    assert "mica.paint_at(cr, widget, monitor, 0, 0)" in bar
    assert "cr.paint_with_alpha(level)" in pop                         # the backdrop fades in with the shade
    clock_src = read("clock.py")
    assert "self.notes_col.set_size_request(SHADE_NOTES, -1)" in clock_src  # a readable column, not the whole width


def test_desktop_icons_stay_below_the_status_bar():
    source = read("desktop.py")
    reserve = source[source.index("def reserve_bar(self)"):source.index("def set_keyboard")]
    assert "top = statusbar.HEIGHT" in reserve and "set_margin_top(top)" in reserve
    assert "tabletlayout.listeners.append(self.reserve_bar)" in source


def test_shade_slides_smoothly():
    """Measured on the Fujitsu (owner: "why animation when open shade not
    smooth?"): 13 frames a second, the backdrop 55 ms a frame. Now the
    frosted backdrop is made once at device pixels and only blended, ahead of
    the card, and the cards drop their soft shadows while they move: 60."""
    assert popup.backdrop_level(0.5) == 0.8 and popup.backdrop_level(0.7) == 1.0
    assert popup.backdrop_level(0.0) == 0.0
    source, mica = read("popup.py"), read("mica.py")
    assert "mica.screen_surface(" in source and "scale=widget.get_scale_factor()" in source
    assert "def screen_surface(" in mica and "set_device_scale(scale_factor, scale_factor)" in mica
    assert '"sliding"' in source


def test_shade_closes_as_smoothly_as_it_opens():
    """Owner: "close animatiion?" (it took 90 ms, five frames). A shade goes
    back up over SHADE_CLOSE_MS, speeding up as it leaves; part way, its share."""
    assert popup.SHADE_CLOSE_MS >= 200 and popup.SHADE_OPEN_MS >= 240
    assert popup.shade_ms(220, 1.0) == 220 and popup.shade_ms(220, 0.5) == 110
    assert popup.shade_ms(220, 0.05) == 73                              # never under a third
    assert popup.ease_in(0.5) == 0.25 and popup.ease_out(0.5) == 0.75
    assert "shade_ms(SHADE_CLOSE_MS, self.level), ease_in)" in read("popup.py")


def test_a_click_opens_the_card_a_finger_the_shade():
    """Owner: "only swipe down or touch that bring full screen shade, click
    will simply bring popup like in the taskbar before"."""
    bar, pop = read("statusbar.py"), read("popup.py")
    end = bar[bar.index("def on_end"):bar.index("def group_at")]
    assert "elif self.touch:" in end and "shade.open(None, shade=True)" in end
    assert "shade=False)" in end                                       # the mouse: the card
    assert "get_current_sequence() is not None" in bar                 # a touch has a sequence
    assert "self.window.kite_statusbar = True" in bar
    assert "def open(self, anchor=None, dragging=False, shade=None):" in pop
    assert 'getattr(anchor.get_toplevel(), "kite_statusbar", False)' in pop


def test_cards_dropped_from_the_status_bar():
    """Owner: "I mean popup from the topbar" (the calendar slid in from the
    right) and "make quick setting popup from top bar have same layout as in
    notification shade"."""
    pop = read("popup.py")
    place = pop[pop.index("def place_drop"):]
    assert 'place(getattr(self, "centre", None), w, width)' in place and "drop_y(h, self.level" in place
    # "make the animation from top, like the animation for calendar": its whole height, from behind the bar
    assert popup.drop_y(300, 0.0) == popup.GAP - 300 - popup.GAP and popup.drop_y(300, 1.0) == popup.GAP
    assert popup.DROP_OPEN_MS >= 200 and "self.animate(0.0, DROP_CLOSE_MS, ease_in)" in pop
    assert 'if shade or getattr(self, "from_top", False):' in read("quick.py")
    assert "DROP_CALENDAR" in read("clock.py")


def test_bell_and_clock_drop_their_own_cards():
    """Owner: "separate notification and calendar on popup from top bar"."""
    bar, cal, pop = read("statusbar.py"), read("clock.py"), read("popup.py")
    assert 'self.notes_group.kite_part = "notes"' in bar and 'self.clock_group.kite_part = "calendar"' in bar
    assert 'getattr(anchor, "kite_part", None) if self.from_top else None' in pop
    assert 'part == "notes"' in cal and 'getattr(self, "notes_alone", None) == "calendar"' in cal
    assert "shade.close(animate=False)" in bar                          # the other part clicked: switch


def test_swipe_up_follows_the_finger():
    """Owner: "swipe up on notification shade should follow finger while swipe"."""
    pop = read("popup.py")
    assert "lift.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)" in pop
    press = pop[pop.index("    def on_press"):pop.index("    # ---- the fade and slide")]
    assert "the lift gesture decides" in press                         # no close at the press
    update = pop[pop.index("    def on_lift_update"):pop.index("    def on_lift_end")]
    assert "self.apply_level()" in update and "self.stop_animation()" in update
    end = pop[pop.index("    def on_lift_end"):pop.index("    # ---- dropped from the status bar")]
    assert "lift_tap" in end and "self.close()" in end
    assert "def shade_own_swipes(self):" in read("clock.py")            # the month keeps its swipe


def test_quick_settings_tiles_in_pages_of_nine():
    """Owner: "paginated quick setting into 3*3 (do the same for the one from taskbar)"."""
    from kiteshell import quick
    tiles = list(range(13))
    pages = quick.tile_pages(tiles)
    assert [len(p) for p in pages] == [9, 4] and quick.TILE_PAGE == 9
    assert quick.tile_pages(list(range(9))) == [list(range(9))] and quick.tile_pages([]) == []
    assert quick.page_step(-60) == 1 and quick.page_step(60) == -1 and quick.page_step(10) == 0   # up: next
    # "make the pagination on the quick setting vertical"
    assert "StackTransitionType.SLIDE_UP_DOWN" in read("quick.py")
    assert "def shade_own_swipes(self):" in read("quick.py")             # a swipe up over the tiles pages them
    source = read("quick.py")
    assert "vhomogeneous=True" in source[source.index("self.tile_pages = Gtk.Stack"):][:200]   # no jump between pages
    assert "self.show_tile_page(0, animate=False)" in source             # opens on the first page


def test_soft_shadow_under_the_status_bar():
    """Owner: "give some shadow from top bar": a see-through strip under the
    bar with a fading shadow; only the bar takes clicks and keeps windows away."""
    source = read("statusbar.py")
    assert statusbar.SHADOW > 0 and 0 < statusbar.SHADOW_ALPHA < 0.3
    stops = statusbar.shadow_stops()                                    # "more smooth": an eased fade
    assert stops[0] == (0.0, statusbar.SHADOW_ALPHA) and stops[-1] == (1.0, 0.0) and len(stops) >= 10
    assert all(a >= b for (_o, a), (_p, b) in zip(stops, stops[1:]))
    assert "set_size_request(-1, HEIGHT + SHADOW)" in source
    assert "set_exclusive_zone(self.window, HEIGHT)" in source
    assert "input_shape_combine_region(cairo.Region(cairo.RectangleInt(0, 0, width, HEIGHT))" in source


def test_wheel_and_finger_turn_the_tile_pages():
    """Owner: "scroll with mousewheel show turn the page, also it bit hard to
    swipe with finger". As the calendar's month: the event box has its own
    window (the wheel reaches it over a tile), the swipe is never claimed and
    turns the page on the lift, and that touch is no tap on a tile."""
    from kiteshell import quick
    source = read("quick.py")
    assert "pages_events.set_visible_window(True)" in source
    swipe = source[source.index("def on_tiles_swipe_update"):source.index("def on_tiles_scroll")]
    assert "CLAIMED" not in swipe and "set_tiles_swiped(True)" in swipe
    assert "None if tiles_swiped() else on_toggle()" in source
    assert quick.swipe_started(3, 14) and not quick.swipe_started(14, 13) and not quick.swipe_started(0, 8)
    assert quick.page_step(-30) == 1


def test_the_bar_shadow_shows_over_the_shade():
    """Owner: "I dont see the shadow in notification shade"."""
    pop = read("popup.py")
    back = pop[pop.index("def draw_backdrop"):pop.index("def inside")]
    assert "statusbar.shadow_stops(alpha=statusbar.SHADOW_ALPHA * level)" in back


def test_no_shadow_over_a_full_screen_app():
    """Owner: "disable the shadow when focus app in fullscreen". A full-screen
    window covers the bar and its shadow (checked on the Fujitsu); when the
    bar comes in over it (the top edge) it comes without its shadow."""
    source = read("statusbar.py")
    reveal = source[source.index("    def reveal(self):"):source.index("    def revealed(self):")]
    assert "self.shadow.hide()" in reveal
    assert source.count("self.show_shadow()") >= 2


def test_no_shadow_under_a_maximised_window():
    """Owner: "app full screen I mean maximized"."""
    source = read("statusbar.py")
    check = source[source.index("    def check_fill"):source.index("    def show_shadow")]
    assert "autohide.focused(" in check and "autohide.fills(view, output)" in check
    assert "self.shadow.set_visible(not self.filled and not self.revealed())" in source
    assert "wf.Watch(lambda _e: self.fill_soon(), panel_module.COVER_EVENTS, again=self.fill_soon)" in source
    assert "self.fill_watch.close()" in source                         # stops with the bar


def test_wheel_turns_the_tile_pages_and_cards_sit_under_the_bar():
    """Owner: "mouse whell still not work in quick action" (the handler
    called a method GTK has not: is_stop_event) and "popup notification too
    far from top bar" (the bar's height counted twice)."""
    source = read("quick.py")
    assert "is_scroll_stop_event()" in source and "is_stop_event()" not in source.replace("is_scroll_stop_event()", "")
    place = read("notify.py")
    place = place[place.index("def place_window"):place.index("def show_window")]
    assert "GtkLayerShell.Edge.TOP, 0)" in place


def test_status_bar_28_px_and_the_taskbar_tint():
    """Owner: "make the top bar 28 px, and the tint to 70%", then "put back 85% tint"."""
    here = os.path.join(SHELL, "..", "..", "..", "share", "kite", "shell")
    with open(os.path.join(here, "shell.css"), encoding="utf-8") as f:
        light = f.read()
    with open(os.path.join(here, "shell-dark.css"), encoding="utf-8") as f:
        dark = f.read()
    assert "@define-color shell_statusbar alpha(@theme_bg_color, 0.85);" in light
    assert "@define-color shell_statusbar alpha(@kite_dark_page, 0.85);" in dark
    assert "background-color: @shell_statusbar;" in light
    assert "@define-color shell_bar alpha(@theme_bg_color, 0.85);" in light     # the taskbar keeps 85 %


def test_portrait_shades_centred_at_their_own_width():
    """Owner: "in potrait make every notification shade content in the
    middle, it dont need use full width"."""
    cal = read("clock.py")
    geo = cal[cal.index("def shade_geometry"):cal.index("def shade_solid")]
    assert "portrait = height > width" in geo and "(width - w) // 2" in geo


def test_quick_settings_pages_in_landscape_only():
    """Owner: "disable pagination" meant portrait ("the one I ask is in potrait
    not landscape"): every tile at once in portrait, pages of nine in landscape."""
    from kiteshell import quick
    assert quick.tile_pages(list(range(13)), 0) == [list(range(13))]   # portrait: one page
    assert [len(p) for p in quick.tile_pages(list(range(13)), quick.TILE_PAGE)] == [9, 4]
    source = read("quick.py")
    assert "size = 0 if (portrait or screen_is_portrait()) else TILE_PAGE" in source
    assert "tile_pages(wanted, self.page_size)" in source


def test_portrait_shades_are_wider():
    """Owner: "in potrait, make the content more wider"."""
    assert popup.PORTRAIT_SHARE >= 0.85 and popup.portrait_width(700) == 630
    assert "popup.portrait_width(width)" in read("clock.py")


def test_shade_cards_lie_flat():
    """Owner: the notification content's shadow "looks weird" (it was off
    while sliding and popped back on landing): no drop shadow in a shade."""
    here = os.path.join(SHELL, "..", "..", "..", "share", "kite", "shell")
    with open(os.path.join(here, "shell.css"), encoding="utf-8") as f:
        css = f.read()
    assert ".kite-popup-card.shade .kite-subcard," in css
    rule = css[css.index(".kite-popup-card.shade .kite-subcard,"):]
    rule = rule[:rule.index("}")]
    assert "inset 0 1px @shell_glass_shine" in rule and "24px" not in rule


def test_shade_clock_over_the_notifications():
    """Owner: "put time in on top of notification in notification shade (like ios)"."""
    cal = read("clock.py")
    assert "self.notes_col.pack_start(self.shade_clock, False, False, 0)" in cal
    assert "def show_shade_clock(self):" in cal and "ms_to_next_minute(time.time())" in cal
    arrange = cal[cal.index("def arrange(self, shade, portrait)"):cal.index("def size_days")]
    assert "self.shade_clock.hide()" in arrange and 'if part != "calendar":' in arrange


def test_portrait_calendar_keeps_its_shape():
    """Owner: "make the calendar heigher in potrait (mantain aspect ratio)"."""
    side = clock.portrait_day_side(691)                                # the Fujitsu turned: 691 px wide
    assert 56 <= side <= clock.PORTRAIT_DAY_MAX
    assert clock.portrait_day_side(0) == -1 and clock.portrait_day_side(4000) == clock.PORTRAIT_DAY_MAX
    assert "cell.set_size_request(side, side)" in read("clock.py")      # square cells


def test_dock_in_the_tablet_layout():
    """Owner: "on tablet mode, make the taskbar into dock like mac os"."""
    from kiteshell import panel
    source = read("panel.py")
    dock = source[source.index("    def set_dock(self, on):"):source.index("    # ---- the floating keyboard button")]
    for needle in ("autohide.HEIGHT = self.height", "Gtk.Align.CENTER if on else Gtk.Align.FILL",
                   "set_margin_bottom(DOCK_GAP if on else 0)", "set_icon_size(icon", '"dock"'):
        assert needle in dock, needle
    assert "self.set_dock(True)" in source and "self.set_dock(False)" in source
    assert panel.DOCK_HEIGHT > panel.HEIGHT and panel.DOCK_ICON > panel.APP_ICON
    # the taskbar's own glass, not Mica (owner: "why dont use one like the taskbar ... instead of mica.py")
    assert "on_dock_draw" not in source and "mica." not in source
    assert 'getattr(panel, "height", panel_module.HEIGHT)' in read("desktop.py")
    assert "def set_icon_size(self, px, evened=False):" in read("taskbar.py")


def test_keyboard_button_floats_on_the_left():
    """Owner: "as for the keyboard toggle button, make it floating on the right side"."""
    source = read("panel.py")
    assert "GtkLayerShell.Edge.LEFT, True" in source and "kite-key-float" in source     # "should be on the left"
    show = source[source.index("    def show_key_button(self):"):source.index("    def make_key_button")]
    assert "self.hide_kb.hide()" in show                               # not on the dock too
    assert "self.place_key_button()" in source[source.index("    def set_lift(self, v):"):]   # lifted with the keyboard


def test_dock_follows_the_platforms():
    """Owner: "please learn ios, macos and android doc": open apps get a small
    dot under the icon (macOS "Show indicators for open applications"), and a
    divider keeps the pinned apps apart from the other open ones (the macOS and
    iPadOS Docks keep recent apps after a divider)."""
    bar = read("taskbar.py")
    place = bar[bar.index("    def place_buttons"):bar.index("    def ", bar.index("    def place_buttons") + 10)]
    assert "self.docked and 0 < pinned < len(shown)" in place and "self.inline.reorder_child(self.split, pinned)" in place
    assert "self.taskbar.set_docked(on)" in read("panel.py")
    here = os.path.join(SHELL, "..", "..", "..", "share", "kite", "shell")
    with open(os.path.join(here, "shell.css"), encoding="utf-8") as f:
        css = f.read()
    assert "separator.dock-split" in css and ".panel-bar.dock button.task.running .mark { min-width: 5px; }" in css


def test_dock_has_no_outer_shadow():
    """Owner: "why the dock getting weirder as i hover?": an outer box-shadow in
    the bar's see-through window stacked up on every partial redraw."""
    here = os.path.join(SHELL, "..", "..", "..", "share", "kite", "shell")
    with open(os.path.join(here, "shell.css"), encoding="utf-8") as f:
        css = f.read()
    for sel in ("window.kite-panel .panel-bar.dock {", "window.kite-key-float button.key-float {"):
        rule = css[css.index(sel):]
        rule = rule[:rule.index("}")]
        assert "box-shadow: inset 0 1px @shell_glass_shine;" in rule, sel


def test_see_through_windows_redraw_from_clear():
    """Owner: the dock got "weirder" with every hover and a hover "sometimes
    stuck": GTK keeps a see-through window's last picture and draws a redrawn
    part over it; the taskbar, the status bar and the pop-ups now clear it first."""
    from kiteshell import panel
    assert 'self.window.connect("draw", clear_window)' in read("panel.py")
    assert "panel_module.clear_window" in read("statusbar.py")
    assert 'win.connect("draw", _clear)' in read("popup.py")
    assert callable(panel.clear_window)


def test_dock_fits_a_turned_screen_and_a_calm_keyboard_button():
    """Owner: the keyboard button "looks weird" in portrait: the dock had kept
    its landscape count of apps and ran off the screen, crowding the button,
    and the button turned an accent colour while the keyboard was up."""
    from kiteshell import panel
    source = read("panel.py")
    assert "self.room_soon()        # the screen turned" in source
    assert panel.DOCK_SIDE >= panel.KEY_BUTTON + 32                     # room for the button beside the dock
    assert "self.set_key_icon(up)" in source                           # the keyboard fills while it is up
    here = os.path.join(SHELL, "..", "..", "..", "share", "kite", "shell")
    with open(os.path.join(here, "shell.css"), encoding="utf-8") as f:
        css = f.read()
    assert "button.key-float.keyboard-up { background-color: @shell_statusbar; }" in css


def test_filled_keyboard_and_concentric_dock():
    """Owner: "for keyboard use fills icon when keyboard is open. for dock,
    please make dock rounded align with content (the hover rounded)"."""
    here = os.path.join(SHELL, "..", "..", "..", "share", "kite", "shell")
    assert os.path.isfile(os.path.join(here, "icons", "keyboard-filled-symbolic.svg"))
    with open(os.path.join(here, "shell.css"), encoding="utf-8") as f:
        css = f.read()
    dock = css[css.index("window.kite-panel .panel-bar.dock {"):]
    dock = dock[:dock.index("}")]
    assert "border-radius: 16px;" in dock and "padding: 0 3px;" in dock     # + 1 px border = 4 px gap, 12 + 4 radius
    tiles = css[css.index(".panel-bar.dock .panel-group button.task {"):][:200]
    assert "min-width: 52px;" in tiles and "min-height: 52px;" in tiles      # square: the same 12 px round every icon
    assert "border-radius: 12px;" in css[css.index(".panel-bar.dock .panel-group button.task {"):][:200]


def test_keyboard_button_lines_up_with_the_split_button(tmp_path):
    """Owner: "on tablet mode for keyboard button, please align that with dock
    when keyboard hide, and align with split keyboard button when show"."""
    from kiteshell import panel
    f = tmp_path / "osk-split-button"
    assert panel.split_button_place(str(f)) is None                     # no keyboard: the dock's line
    f.write_text("28.5 21.8 6\n")
    assert panel.split_button_place(str(f)) == (28.5, 21.8, 6.0)
    f.write_text("none\n")
    assert panel.split_button_place(str(f)) is None
    source = read("panel.py")
    place = source[source.index("    def place_key_button(self):"):source.index("    def split_button", source.index("    def place_key_button(self):")) if "    def split_button" in source[source.index("    def place_key_button(self):"):] else None]
    assert "int(round(lift + above - radius))" in place and "left, bottom = side," in place
    assert "lift = self.lift or self.key_lift" in place
    assert 'size = dock_metrics(dock_h)["tile"]' in place                 # hidden: as big as the dock's tiles
    assert "DOCK_GAP + (dock_h - size) // 2 + lift" in place          # on the dock's middle line


def test_dock_size_setting_and_auto_hide_wording():
    """Owner: "I want to resize the dock in the setting, also change wording
    auto hide ... to accomodate dock as well", then "change the size using
    slider, change dock size also change keyboard toggle size"."""
    from kiteshell import panel
    from kitesettings.pages import appearance
    assert panel.dock_height("") == panel.DOCK_HEIGHT == 60
    assert panel.dock_height("large") == 72 and panel.dock_height("small") == 52   # the old words still read
    assert panel.dock_height("70") == 70 and panel.dock_height("500") == panel.DOCK_MAX
    assert panel.dock_height("1") == panel.DOCK_MIN and panel.dock_height("huge") == 60
    for h in range(panel.DOCK_MIN, panel.DOCK_MAX + 1, 2):
        m = panel.dock_metrics(h)
        assert m["tile"] == h - 8 and m["radius"] == m["pill"] + 4            # 4 px round a tile, concentric
        assert m["tile"] >= m["icon"] + 4
        assert "border-radius: %dpx" % m["radius"] in panel.dock_css(m)
    m = panel.dock_metrics(60)
    assert (m["tile"], m["pill"], m["radius"], m["icon"]) == (52, 12, 16, panel.DOCK_ICON)   # shell.css's medium dock
    # Settings keeps the same limits and reading without loading the shell
    assert (appearance.DOCK_MIN, appearance.DOCK_MAX, appearance.DOCK_WORDS) == \
        (panel.DOCK_MIN, panel.DOCK_MAX, panel.DOCK_WORDS)
    for v in ("", "small", "large", "70", "500", "x"):
        assert appearance.dock_height(v) == panel.dock_height(v)
    source = read("panel.py")
    assert '(DOCK_SIZE_KEY if self.dock else BAR_SIZE_KEY) in keys' in source and "self.size_dock()" in source
    assert "self.style_dock(dock_h)" in source
    with open(os.path.join(SHELL, "kitesettings", "pages", "appearance.py"), encoding="utf-8") as f:
        page = f.read()
    assert '"Hide the taskbar"' in page and '("dock-size", "Dock size"' in page
    assert "self.dock_size = widgets.slider(DOCK_MIN, DOCK_MAX, DOCK_STEP" in page
    assert 'self.set_shell("dock_size", str(int(round(value))))' in page


def test_taskbar_size_setting():
    """Owner, 2026-12-16: "adjust taskbar size on setting"."""
    from kiteshell import autohide, panel
    from kitesettings.pages import appearance
    assert panel.bar_height("") == panel.bar_height(None) == panel.bar_height("large") == panel.HEIGHT == 40
    assert panel.bar_height("56") == 56 and panel.bar_height("55.6") == 56
    assert panel.bar_height("1") == panel.BAR_MIN and panel.bar_height("500") == panel.BAR_MAX
    assert panel.bar_height("inf") == panel.bar_height("nan") == 40
    # the usual size is shell.css's own: nothing is added, so nothing can change
    assert panel.bar_css(panel.bar_metrics(40)) == ""
    m = panel.bar_metrics(40)
    assert (m["tile_w"], m["tile_h"], m["icon"], m["glyph"], m["status"], m["pill"]) == \
        (40, 36, panel.APP_ICON, panel.ICON, panel.STATUS_ICON, 5)
    last = None
    for h in range(panel.BAR_MIN, panel.BAR_MAX + 1, 2):
        m = panel.bar_metrics(h)
        assert m["icon"] % 2 == m["glyph"] % 2 == m["status"] % 2 == 0         # on whole pixels
        assert m["tile_h"] >= m["icon"] + 8 and m["tile_h"] < h and m["status"] < m["row"] < h
        if last:
            assert all(m[k] >= last[k] for k in m)
        last = m
        if h != 40:
            css = panel.bar_css(m)
            assert "min-width: %dpx; min-height: %dpx;" % (h, h - 4) in css and "%(" not in css
    # Settings keeps the same limits and reading without loading the shell
    assert (appearance.BAR_MIN, appearance.BAR_MAX, appearance.BAR_NORMAL) == (panel.BAR_MIN, panel.BAR_MAX, panel.HEIGHT)
    for v in ("", None, "56", "500", "x", "nan"):
        assert appearance.bar_height(v) == panel.bar_height(v)
    # what asks whether a window covers the bar's place reads its height now
    win = {"role": "toplevel", "output-id": 1, "geometry": {"x": 0, "y": 0, "width": 800, "height": 710}}
    out = {"id": 1, "geometry": {"width": 1366, "height": 768}}
    was = autohide.HEIGHT
    try:
        autohide.HEIGHT = 40
        assert not autohide.covers(win, out)
        autohide.HEIGHT = 72
        assert autohide.covers(win, out) and autohide.zone("off", False) == 72
    finally:
        autohide.HEIGHT = was
    assert "(DOCK_SIZE_KEY if self.dock else BAR_SIZE_KEY) in keys" in read("panel.py")
    with open(os.path.join(SHELL, "kitesettings", "pages", "appearance.py"), encoding="utf-8") as f:
        page = f.read()
    assert '("taskbar-size", "Taskbar size"' in page
    assert 'self.set_shell("taskbar_size", str(int(round(value))))' in page
    with open(os.path.join(os.path.dirname(SHELL), "..", "..", "bin", "kite-shell-config"), encoding="utf-8") as f:
        assert '"taskbar_size"' in f.read()


def test_dock_has_its_own_hide_choice():
    """Owner, 2026-12-14: "separate taskbar and dock hide setting"."""
    from kiteshell import autohide
    assert autohide.DOCK_KEY == "dock_autohide" and autohide.KEY in autohide.KEYS
    # the taskbar reads only its own key
    assert autohide.mode_for({"taskbar_autohide": "maximized", "dock_autohide": "true"}, False) == "maximized"
    # the dock reads its own, and the taskbar's while it has none (as before the split)
    assert autohide.mode_for({"taskbar_autohide": "maximized", "dock_autohide": "true"}, True) == "always"
    assert autohide.mode_for({"taskbar_autohide": "false", "dock_autohide": "overlap"}, True) == "overlap"
    assert autohide.mode_for({"taskbar_autohide": "true", "dock_autohide": "false"}, True) == "off"
    assert autohide.mode_for({"taskbar_autohide": "maximized"}, True) == "maximized"
    assert autohide.mode_for({"taskbar_autohide": "true", "dock_autohide": " "}, True) == "always"
    assert autohide.mode_for({}, True) == "off" and autohide.mode_for({}, False) == "off"
    was = autohide.docked()
    try:
        autohide.set_docked(True)
        assert autohide.docked()
    finally:
        autohide.set_docked(was)
    source = read("panel.py")
    body = source[source.index("    def set_dock(self, on):"):source.index("    def dock_size(self):")]
    assert "autohide.set_docked(on)" in body and "self.apply_autohide()" in body
    assert "if keys & set(autohide.KEYS):" in source
    with open(os.path.join(SHELL, "kitesettings", "pages", "appearance.py"), encoding="utf-8") as f:
        page = f.read()
    assert '("dock-autohide", "Hide the dock"' in page
    assert 'self.set_shell("dock_autohide", value)' in page
    assert 'self.shell.get("dock_autohide")' in page
    with open(os.path.join(os.path.dirname(SHELL), "..", "..", "bin", "kite-shell-config"), encoding="utf-8") as f:
        assert '"dock_autohide"' in f.read()


def test_start_opens_over_the_dock_in_the_middle():
    """Owner: "when taskbar alignment is left start menu from dock also shows
    from left, please fix that"."""
    from kiteshell import start
    source = read("start.py")
    assert "drawer_x(start_align(), geometry.width)" in source
    assert "drawer_x(taskbar_align(), geometry.width)" not in source
    body = source[source.index("def start_align():"):source.index("def drawer_x(")]
    assert "tabletlayout.active()" in body and 'return "center"' in body
    assert start.drawer_x("center", 1536) == (1536 - start.WIDTH) // 2


def test_dock_stays_centred_whatever_the_taskbar_alignment():
    """Owner: "why taskbar allignment toggling give extra space on the left side?"
    Left alignment packed the dock's apps at its start with the taskbar's 8 px."""
    source = read("panel.py")
    align = source[source.index("    def set_align(self, align):"):source.index("    def watch_config")]
    assert 'if getattr(self, "dock", False) and align != "center":' in align
    assert "self.align_before_dock = align" in align


def test_hidden_dock_comes_back_for_the_pointer():
    """Owner: "when autohide on, I cant bring dock back with mouse". Hidden, the
    surface is the 2 px strip but the shape was the dock's own, out of sight."""
    source = read("panel.py")
    inp = source[source.index("    def update_input(self):"):source.index("    def keyboard_available")]
    dock = inp[inp.index("        if self.dock:"):]
    assert "if not self.bar_up and self.slide_pos >= 1.0:" in dock
    assert "self.window.input_shape_combine_region(None)" in dock          # the whole strip
    assert "max(1, height - spot[1] - self.lift)" in dock                   # the gap below it, to the edge
    assert "shape.union(cairo.RectangleInt(0, max(0, height - self.lift - strip)" in dock
    done = source[source.index("    def slide_done"):source.index("    def cover_soon")]
    assert "self.update_input()" in done


def test_keyboard_button_rides_above_the_keyboard_while_the_dock_hides():
    """Owner: "when dock hide and I open keyboard, the keyboard toggle button is
    missing": an auto-hiding bar is not lifted, and the button rode its lift."""
    source = read("panel.py")
    move = source[source.index("    def move_lift(self, line):"):source.index("    def lift_step")]
    hiding = move[move.index("        if self.zone() == 0:"):move.index("            return", move.index("self.move_key_lift(line)"))]
    assert "self.move_key_lift(line)" in hiding
    assert "self.move_key_lift(None)" in move                  # with the bar lifted, the bar's lift
    key = source[source.index("    def move_key_lift(self, line):"):source.index("    def settle_window")]
    assert "self.set_key_lift(int(line.h))" in key and "oskmodel.lift_at(" in key
    assert "self.place_key_button()" in key


def test_keyboard_button_floats_over_a_hidden_taskbar_too():
    """Owner: "please also inspect with taskbar, i think the behaviour is the
    same": the taskbar's keyboard button hid with the bar, under the keyboard."""
    from kiteshell import panel
    source = read("panel.py")
    show = source[source.index("    def show_key_button(self):"):source.index("    def make_key_button")]
    assert "want = (self.kb_available or up) and self.zone() == 0 and (up or self.bar_hidden())" in show
    # owner: "on taskbar mode, when taskbar is hidden, make keyboard button
    # floating like in tablet mode": shown as the bar goes, gone as it comes back
    shown = source[source.index("    def show_bar(self):"):source.index("    def hide_bar(self):")]
    assert "self.show_key_button()" in shown
    done = source[source.index("    def slide_done"):source.index("    def cover_soon")]
    assert "self.show_key_button()" in done
    place = source[source.index("    def place_key_button(self):"):source.index("    # ---- the keyboard ----")]
    assert "size = KEY_BUTTON_BAR" in place and "left, bottom = 16, DOCK_GAP + lift" in place
    zone = source[source.index("    def apply_zone(self):"):source.index("    # ---- auto-hide ----")]
    assert "self.show_key_button()" in zone
    assert panel.KEY_BUTTON_BAR >= 40


def test_bar_slides_whole_and_eased():
    """Owner: "make taskbar and dock animation show hide smoothher". The surface
    keeps its size and slides past the edge on layer-shell's margin; it comes up
    decelerating and goes accelerating, with TRIGGER px left on screen."""
    from kiteshell import autohide
    source = read("panel.py")
    assert "Gtk.RevealerTransitionType.NONE" in source and "on_revealed" not in source
    assert "set_size_request(-1, autohide.TRIGGER)" not in source        # never shrunk to the strip
    slide = source[source.index("    def slide_to(self, end, ms):"):source.index("    def slide_done")]
    assert "motion.reduced()" in slide and "add_tick_callback(step)" in slide
    assert "autohide.ease_out(t) if end < start else autohide.ease_in(t)" in slide
    assert "self.window.get_allocated_height() - autohide.strip(self.shared)" in slide
    assert "GtkLayerShell.Edge.BOTTOM, -int(round(pos * travel))" in slide
    assert autohide.SHOW_MS > autohide.HIDE_MS >= 150
    assert autohide.ease_out(0) == 0 and autohide.ease_out(1) == 1 and autohide.ease_out(0.5) > 0.5
    assert autohide.ease_in(0) == 0 and autohide.ease_in(1) == 1 and autohide.ease_in(0.5) < 0.5
