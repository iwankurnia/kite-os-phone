"""Settings > Appearance: light, dark or mixed mode, the wallpaper (per
screen, how it fits, a slideshow), the accent colour, the taskbar, fonts,
pointer and icons, motion, and putting the desktop back as KiteOS sets it up.

Where each choice goes:
  mode                   kite-shell-config mode light|dark|mixed (kite-shell theme_mode;
                         kiteshell/thememode.py says what each means); the row follows a
                         change made elsewhere (the quick-settings tile) while it is shown
  wallpaper              ~/.config/kite/desktop.json "wallpaper" (the shell watches it
                         and runs kite-accent after a change)
  wallpaper per screen   kite-shell-config set kite-shell wallpaper_<OUTPUT> PATH
  fit, slideshow         kite-shell wallpaper_fit (fill, fit, stretch, centre, tile),
                         slideshow_folder, slideshow_minutes (0 = off)
  accent colour          desktop.json "accent" ("#RRGGBB"; none: from the wallpaper),
                         then kite-accent, which writes the theme every app follows;
                         the shell passes the new colour on to the compositor
                         (kite-shell-config look)
  taskbar                desktop.json "taskbar_align"; kite-shell taskbar_autohide,
                         dock_autohide (the tablet layout's dock)
                         (false, true, overlap, maximized: looks.AUTOHIDE),
                         taskbar_size, dock_size (their heights in px),
                         taskbar_all_desktops (true: apps of every desktop, the default)
  text, fonts, pointer,  GSettings org.gnome.desktop.interface (GTK reads it at once);
  icons                  the pointer also goes to the compositor ([input])
  reduce motion          kite-shell reduce_motion (the compositor's animations) and
                         GSettings enable-animations (GTK's own)
  reset                  kite-shell-config reset-desktop
  fonts                  the installed families are read with fc-list when the page is
                         shown; Font Viewer (kite-fonts) installs and uninstalls
"""
import os

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, PangoCairo  # noqa: E402

import kiteui  # noqa: E402
from kiteshell import thememode  # noqa: E402  (no GTK at import: the modes' names and words)

from .. import fontlist, looks, randr, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402
from ..swatches import Swatches  # noqa: E402

SCHEMA = "org.gnome.desktop.interface"
THUMB = (136, 77)
ACCENT_TOOL = "/usr/lib/kite/desktop/kite-accent"
EVERY_SCREEN = "*"
# Taskbar size, a slider (owner, 2026-12-16): kite-shell taskbar_size is the
# desktop layout's bar height in px; the same limits as kiteshell/panel.py
# (BAR_MIN, BAR_MAX, HEIGHT), kept apart as the dock's below are
BAR_MIN, BAR_MAX, BAR_STEP, BAR_NORMAL = 32, 72, 2, 40
# Dock size, a slider (owner, 2026-12-13): kite-shell dock_size is the tablet
# layout's dock height in px; the same limits and words as kiteshell/panel.py
# (DOCK_MIN, DOCK_MAX, DOCK_WORDS), kept apart so Settings needn't load the shell
DOCK_MIN, DOCK_MAX, DOCK_STEP = 44, 88, 2
DOCK_WORDS = {"small": 52, "medium": 60, "large": 72}


def bar_height(value):
    """shell.ini's taskbar_size as a height in px (kiteshell.panel.bar_height)."""
    try:
        return max(BAR_MIN, min(BAR_MAX, int(round(float(str(value or "").strip())))))
    except (ValueError, OverflowError):
        return BAR_NORMAL


def dock_height(value):
    """shell.ini's dock_size as a height in px (kiteshell.panel.dock_height)."""
    text = str(value or "").strip().lower()
    if text in DOCK_WORDS:
        return DOCK_WORDS[text]
    try:
        return max(DOCK_MIN, min(DOCK_MAX, int(round(float(text)))))
    except ValueError:
        return DOCK_WORDS["medium"]
# Show taskbar apps on (Windows 11): kite-shell taskbar_all_desktops true / false
TASKBAR_DESKTOPS = (("all", "All desktops"), ("current", "Only the desktop I'm using"))


def interface_settings():
    source = Gio.SettingsSchemaSource.get_default()
    if source is None or source.lookup(SCHEMA, True) is None:
        return None
    return Gio.Settings.new(SCHEMA)


def accent_tool():
    return os.environ.get("KITE_ACCENT", ACCENT_TOOL)


def wallpaper_accent():
    """The colour kite-accent takes from the wallpaper ("#RRGGBB"), or None."""
    tool = accent_tool()
    if not os.access(tool, os.X_OK):
        return None
    rc, out = util.run([tool, "--wallpaper"], timeout=20)
    return looks.parse_colour(out.split()[0]) if rc == 0 and out.strip() else None


def run_accent():
    """Apply the accent now (kite-accent writes the theme copy and switches
    to it); detached, since it waits a few seconds before tidying up."""
    tool = accent_tool()
    if os.access(tool, os.X_OK):
        util.run(["setsid", "-f", tool], timeout=10)


def font_families(widget):
    """[(name, name)] of the installed font families, Inter first."""
    names = sorted({f.get_name() for f in PangoCairo.FontMap.get_default().list_families()}, key=str.lower)
    return [(n, n) for n in sorted(names, key=lambda n: (n != "Inter", n.lower()))]


class Page(BasePage):
    id = "appearance"
    title = "Appearance"
    icon = "preferences-desktop-appearance-symbolic"
    keywords = ("wallpaper", "background", "picture", "theme", "colour", "color", "accent", "font", "fonts",
                "text size",
                "cursor", "pointer", "icons", "look", "personalise", "personalize", "slideshow", "taskbar",
                "animation", "motion", "reset", "dark", "light", "mixed", "mode", "night")
    rows = (("mode", "Choose your mode", "dark mode light mode mixed theme colour scheme black night"),
            ("wallpaper", "Wallpaper", "background picture desktop"),
            ("screen", "Choose for", "wallpaper each screen monitor second display"),
            ("fit", "Fit the picture", "fill fit stretch centre center tile wallpaper style"),
            ("slideshow", "Slideshow", "wallpaper change every pictures folder"),
            ("accent", "Accent colour", "color theme highlight wallpaper preset"),
            ("taskbar-align", "Taskbar alignment", "taskbar start centre center left panel"),
            ("taskbar-size", "Taskbar size", "taskbar size height bigger smaller larger icons panel"),
            ("autohide", "Hide the taskbar",
             "taskbar autohide auto hide panel maximised maximized full screen"),
            ("dock-autohide", "Hide the dock",
             "dock autohide auto hide tablet layout maximised maximized full screen"),
            ("dock-size", "Dock size", "dock size bigger smaller icons tablet layout"),
            ("taskbar-desktops", "Show taskbar apps on", "taskbar desktops all virtual workspaces apps windows"),
            ("text-size", "Text size", "font bigger larger smaller"),
            ("font", "Font", "interface font typeface inter"),
            ("document-font", "Document font", "font documents reading"),
            ("cursor-theme", "Pointer style", "cursor mouse arrow theme"),
            ("cursor-size", "Pointer size", "cursor mouse arrow bigger"),
            ("icons", "Icons", "icon theme pack"),
            ("fonts", "Fonts", "install fonts font families typeface uninstall ttf otf"),
            ("motion", "Reduce motion", "animation effects animations zoom slide fade"),
            ("reset", "Reset the desktop", "default restore start again layout"))

    def build(self):
        self.settings = interface_settings()
        self.children = {}              # wallpaper path -> its flow box child
        self.current = None
        self.pictured = False           # KiteOS's own wallpapers are in the list
        self.outputs = []
        self.shell = {}
        self.target = EVERY_SCREEN
        self.mode_monitor = None

        # ---- light, dark or mixed ----
        self.mode_group = kiteui.pill_group([(m, thememode.NAMES[m]) for m in thememode.MODES], self.on_mode,
                                            active="light")
        self.mode_row = self.row("mode", thememode.DESCRIBE["light"], self.mode_group,
                                 icon="kite-theme-mixed-symbolic")
        mode_card = kiteui.Card()
        mode_card.add_row(self.mode_row)

        # ---- wallpaper ----
        self.screen_drop = widgets.dropdown([(EVERY_SCREEN, "Every screen")], EVERY_SCREEN, self.on_target)
        self.screen_card = kiteui.Card()
        self.screen_card.add_row(self.row("screen", "A picture for every screen, or one for each",
                                          self.screen_drop, icon="video-display-symbolic"))
        self.flow = Gtk.FlowBox()
        kiteui.add_class(self.flow, "kite-pictures")
        self.flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.flow.set_activate_on_single_click(True)
        self.flow.set_homogeneous(True)
        self.flow.set_min_children_per_line(2)
        self.flow.set_max_children_per_line(4)
        self.flow.set_column_spacing(4)
        self.flow.set_row_spacing(4)
        self.flow.connect("child-activated", self.on_wallpaper)
        choose = kiteui.pill_button("Choose a picture…", icon="folder-pictures-symbolic")
        choose.connect("clicked", self.on_choose)
        choose.set_halign(Gtk.Align.START)
        choose.set_margin_start(14)
        choose.set_margin_bottom(14)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.pack_start(self.flow, False, False, 0)
        box.pack_start(choose, False, False, 0)
        kiteui.add_class(box, "kite-card")
        self.anchor("wallpaper", box)

        self.fit = widgets.dropdown(looks.FITS, "fill", self.on_fit)
        self.slideshow = widgets.switch(False, self.on_slideshow)
        self.folder_button = kiteui.pill_button("Choose a folder…", icon="folder-symbolic", compact=True)
        self.folder_button.connect("clicked", self.on_folder)
        self.minutes = widgets.dropdown([(str(m), label) for m, label in looks.SLIDESHOW_MINUTES], "30",
                                        self.on_minutes)
        background = kiteui.Card()
        background.add_row(self.row("fit", "How the picture fills a screen of another shape", self.fit))
        background.add_row(self.row("slideshow", "Show the pictures of a folder in turn", self.slideshow))
        self.folder_row = background.add_row(kiteui.Row("Pictures from", None, control=self.folder_button))
        self.minutes_row = background.add_row(kiteui.Row("Change the picture every", "Every change wakes the "
                                                         "computer briefly; fewer changes save a little battery",
                                                         control=self.minutes))

        # ---- accent colour ----
        self.swatches = Swatches(self.on_swatch)
        self.swatches.set_colours(looks.ACCENTS)
        self.swatches.set_margin_end(14)
        self.swatches.set_margin_bottom(12)
        self.accent_row = self.row("accent", "", icon="applications-graphics-symbolic")
        kiteui.add_class(self.accent_row, "kite-joined")      # no line between it and its swatches
        holder = Gtk.ListBoxRow()
        holder.set_activatable(False)
        holder.set_selectable(False)
        holder.set_can_focus(False)
        holder.add(self.swatches)
        self.swatches.set_margin_start(46)                    # under the row's text, past its icon
        accent = kiteui.Card()
        accent.add_row(self.accent_row)
        accent.add_row(holder)

        # ---- taskbar ----
        self.align = kiteui.pill_group((("center", "Centre"), ("left", "Left")), self.on_align,
                                       active=util.read_desktop().get("taskbar_align", "center"))
        self.autohide = widgets.dropdown(looks.AUTOHIDE, "false",
                                         lambda value: self.set_shell("taskbar_autohide", value))
        self.dock_autohide = widgets.dropdown(looks.AUTOHIDE, "false",
                                              lambda value: self.set_shell("dock_autohide", value))
        # the bar follows as the knob rests; windows filling the screen are fitted
        # above it again each time, so it waits a little longer than the dock
        self.taskbar_size = widgets.slider(BAR_MIN, BAR_MAX, BAR_STEP, BAR_NORMAL,
                                           lambda value: self.set_shell("taskbar_size", str(int(round(value)))),
                                           settle_ms=200, width=200, marks=(BAR_NORMAL,))
        # the dock follows as the knob moves (it only restyles itself)
        self.dock_size = widgets.slider(DOCK_MIN, DOCK_MAX, DOCK_STEP, DOCK_WORDS["medium"],
                                        lambda value: self.set_shell("dock_size", str(int(round(value)))),
                                        settle_ms=120, width=200, marks=(DOCK_WORDS["medium"],))
        self.taskbar_desktops = widgets.dropdown(TASKBAR_DESKTOPS, "all",
                                                 lambda value: self.set_shell("taskbar_all_desktops",
                                                                              value == "all"))
        taskbar = kiteui.Card()
        taskbar.add_row(self.row("taskbar-align", "Where Start and the apps sit on the taskbar", self.align))
        taskbar.add_row(self.row("taskbar-size", "Its icons, buttons and clock follow. The mark under the slider is the usual size",
                                 self.taskbar_size))
        taskbar.add_row(self.row("autohide", "It comes back when the pointer reaches the bottom edge or a "
                                             "finger swipes up from it",
                                 self.autohide))
        taskbar.add_row(self.row("dock-autohide", "The taskbar in the tablet layout. It comes back the same way",
                                 self.dock_autohide))
        taskbar.add_row(self.row("dock-size", "The taskbar in the tablet layout, and its keyboard button",
                                 self.dock_size))
        taskbar.add_row(self.row("taskbar-desktops", "Apps with windows on another desktop have a shorter, "
                                                     "fainter line", self.taskbar_desktops))

        # ---- text, pointer and icons ----
        self.text_size = widgets.dropdown([("%.2f" % v, label) for v, label in looks.TEXT_SIZES], None,
                                          self.on_text_size)
        self.font_button = self.font_control("font-name", "Choose the font")
        self.document_button = self.font_control("document-font-name", "Choose the document font")
        self.cursor_theme = widgets.dropdown([], None, self.on_cursor_theme)
        self.cursor_size = widgets.dropdown([(str(v), label) for v, label in looks.CURSOR_SIZES], None,
                                            self.on_cursor_size)
        self.icons = widgets.dropdown([], None, self.on_icons)
        sizes = kiteui.Card()
        sizes.add_row(self.row("text-size", "For every app that follows the system's setting", self.text_size))
        sizes.add_row(self.row("font", "Menus, buttons and window titles", self.font_button))
        sizes.add_row(self.row("document-font", "Apps that show documents to read", self.document_button))
        sizes.add_row(self.row("cursor-theme", "How the mouse pointer looks", self.cursor_theme))
        sizes.add_row(self.row("cursor-size", "New windows show the new size", self.cursor_size))
        sizes.add_row(self.row("icons", "The pictures of apps and files", self.icons))

        # ---- the installed fonts (Font Viewer installs and removes them) ----
        self.fonts = fontlist.FontsPanel()
        self.fonts_section = self.anchor("fonts", widgets.section("Fonts", self.fonts.widget))

        # ---- motion, reset ----
        self.motion = widgets.switch(False, self.on_motion)
        effects = kiteui.Card()
        effects.add_row(self.row("motion", "Windows and menus appear and close with a short fade, without "
                                           "zooming or sliding", self.motion))
        reset = kiteui.pill_button("Reset…", compact=True)
        reset.connect("clicked", self.on_reset)
        start_again = kiteui.Card()
        start_again.add_row(self.row("reset", "The wallpaper, colours, taskbar, Start and desktop icons as "
                                              "KiteOS sets them up", reset))

        self.wallpaper_section = widgets.section("Wallpaper", self.screen_card, box, background)
        parts = [widgets.section("Mode", mode_card),
                 self.wallpaper_section, widgets.section("Colour", accent), widgets.section("Taskbar", taskbar),
                 widgets.section("Text, pointer and icons", sizes), self.fonts_section,
                 widgets.section("Effects", effects),
                 widgets.section("Start again", start_again)]
        if self.settings is None:
            for control in (self.text_size, self.cursor_size, self.cursor_theme, self.icons, self.font_button,
                            self.document_button):
                control.set_sensitive(False)
            parts.append(widgets.note("The desktop's settings store (gsettings-desktop-schemas) is not "
                                      "installed, so sizes, fonts and icons cannot be changed here."))
        widgets.show(self.screen_card, False)
        return widgets.column(*parts)

    def font_control(self, key, title):
        # a button that opens a searchable list, as Date and time's time zone
        button = widgets.shrinkable(kiteui.pill_button("Inter"))
        button.connect("clicked", lambda _b: self.on_font(key, title))
        return button

    # ----------------------------------------------------------------- showing --
    def show_mode(self, *_args):
        mode = thememode.normalise(looks.shell_choices().get(thememode.KEY))
        if self.mode_group.get_active_id() != mode:
            self.mode_group.set_active_id(mode)
        self.mode_row.set_subtitle(thememode.DESCRIBE[mode])

    def on_mode(self, mode):
        self.mode_row.set_subtitle(thememode.DESCRIBE[mode])
        self.save(lambda: util.run([util.shell_config(), "mode", mode], timeout=30)[0] == 0)

    def hidden(self):
        if getattr(self, "fonts", None) is not None:
            self.fonts.stop()
        if self.mode_monitor is not None:
            self.mode_monitor.cancel()
            self.mode_monitor = None

    def reread(self):
        self.show_mode()
        self.later(self.read_state, self.fill_state)

    def shown(self):
        # the mode can change from quick settings while this page is open:
        # one file monitor on shell.ini, only while the page is on screen
        self.show_mode()
        if self.mode_monitor is None:
            try:
                self.mode_monitor = Gio.File.new_for_path(looks.shell_ini_path()).monitor_file(
                    Gio.FileMonitorFlags.NONE, None)
                self.mode_monitor.set_rate_limit(200)
                self.mode_monitor.connect("changed", lambda *_a: self.show_mode())
            except GLib.Error:
                self.mode_monitor = None
        desktop = util.read_desktop()
        self.align.set_active_id(desktop.get("taskbar_align", "center"))
        self.later(self.read_state, self.fill_state)
        self.later(looks.read_font_families, self.fonts.fill, extra=True)
        self.show_accent(desktop, None)
        if not self.pictured:
            self.current = desktop.get("wallpaper")
            self.later(self.load_thumbnails, self.fill_wallpapers, extra=True)
        if self.settings is not None:
            scale = self.settings.get_double("text-scaling-factor")
            self.text_size.set_quietly("%.2f" % looks.nearest(looks.TEXT_SIZES, scale))
            self.cursor_size.set_quietly(str(looks.nearest(looks.CURSOR_SIZES, self.settings.get_int("cursor-size"))))
            self.motion.set_quietly(not self.settings.get_boolean("enable-animations"))
            for key, button in (("font-name", self.font_button), ("document-font-name", self.document_button)):
                family, size = looks.split_font(self.settings.get_string(key))
                widgets.button_words(button, family)
            self.later(lambda: (looks.icon_themes(), looks.cursor_themes()), self.fill_themes, extra=True)

    @staticmethod
    def read_state():
        """Off the main loop: the screens, the shell's choices, the
        wallpaper's own colour."""
        outputs = randr.read_outputs()
        return outputs, looks.shell_choices(), wallpaper_accent()

    def fill_state(self, state):
        self.outputs, self.shell, wall_colour = state
        names = [o["name"] for o in self.outputs]
        if len(names) >= 2:
            items = [(EVERY_SCREEN, "Every screen")] + [(o["name"], self.screen_title(o)) for o in self.outputs]
            if self.target not in names:
                self.target = EVERY_SCREEN
            self.screen_drop.set_items(items, self.target)
        else:
            self.target = EVERY_SCREEN
        widgets.show(self.screen_card, len(names) >= 2)
        self.fit.set_quietly(self.shell.get("wallpaper_fit") if self.shell.get("wallpaper_fit") in
                             dict(looks.FITS) else "fill")
        try:
            minutes = int(self.shell.get("slideshow_minutes", "0") or 0)
        except ValueError:
            minutes = 0
        folder = self.shell.get("slideshow_folder") or ""
        self.slideshow.set_quietly(minutes > 0 and bool(folder))
        if minutes > 0:
            self.minutes.set_quietly(str(looks.nearest([(m, l) for m, l in looks.SLIDESHOW_MINUTES], minutes)))
        self.show_folder(folder)
        self.show_slideshow_rows(minutes > 0 and bool(folder))
        self.autohide.set_quietly(looks.autohide_choice(self.shell.get("taskbar_autohide", "false")))
        # the dock hides as the taskbar does until it has a choice of its own
        self.dock_autohide.set_quietly(looks.autohide_choice(self.shell.get("dock_autohide")
                                                             or self.shell.get("taskbar_autohide", "false")))
        self.taskbar_size.set_quietly(bar_height(self.shell.get("taskbar_size")))
        self.dock_size.set_quietly(dock_height(self.shell.get("dock_size")))
        self.taskbar_desktops.set_quietly("all" if looks.truthy(self.shell.get("taskbar_all_desktops") or "true")
                                          else "current")
        if self.settings is None:
            self.motion.set_quietly(looks.truthy(self.shell.get("reduce_motion", "false")))
        self.show_accent(util.read_desktop(), wall_colour)
        self.mark_current()

    @staticmethod
    def screen_title(out):
        title = randr.title(out)
        return title if title == out["name"] else "%s (%s)" % (title, out["name"])

    def show_folder(self, folder):
        if folder:
            widgets.button_words(self.folder_button, os.path.basename(folder.rstrip("/")) or folder)
        else:
            widgets.button_words(self.folder_button, "Choose a folder…")

    def show_slideshow_rows(self, on):
        widgets.show(self.folder_row, on)
        widgets.show(self.minutes_row, on)

    def show_accent(self, desktop, wall_colour):
        own = looks.chosen_accent(desktop)
        if wall_colour:
            self.wall_colour = wall_colour
            self.swatches.set_wallpaper_colour(wall_colour)
        presets = [c for c, _ in looks.ACCENTS]
        if own and own not in presets and not self.swatches.has(own):
            self.swatches.set_colours(looks.ACCENTS, getattr(self, "wall_colour", None), custom=own)
        self.swatches.set_chosen(own or "wallpaper")
        if own:
            name = dict(looks.ACCENTS).get(own, "your own colour")
            self.accent_row.set_subtitle("Buttons, switches and highlights use %s. Choose “From wallpaper” "
                                         "to follow the wallpaper again." % name.lower() if own in presets
                                         else "Buttons, switches and highlights use your own colour (%s). "
                                         "Choose “From wallpaper” to follow the wallpaper again." % own)
        else:
            self.accent_row.set_subtitle("From wallpaper: buttons, switches and highlights take the "
                                         "wallpaper's colour and change with it. Or choose a colour.")

    def load_thumbnails(self):
        """[(path, name, pixbuf)] for KiteOS's wallpapers and, if it is not
        one of them, the picture in use. Runs off the main loop."""
        items = looks.wallpapers()
        if self.current and self.current not in [p for p, _ in items] and os.path.isfile(self.current):
            items.append((self.current, "Your picture"))
        out = []
        for path, name in items:
            try:
                out.append((path, name, widgets.load_cover(path, *THUMB)))
            except GLib.Error:
                continue
        return out

    def fill_wallpapers(self, items):
        self.pictured = True
        for path, name, pixbuf in items:
            self.add_thumbnail(path, name, pixbuf)
        if not items:
            self.flow.add(kiteui.label("No wallpapers are installed. Choose a picture of your own.",
                                       "kite-muted", wrap=True))
        self.flow.show_all()
        self.mark_current()

    def add_thumbnail(self, path, name, pixbuf):
        """The one place for PATH's picture: a second answer replaces it."""
        have = self.children.pop(path, None)
        if have is not None:
            self.flow.remove(have)
        picture = widgets.Picture(THUMB[0], THUMB[1], radius=6)
        picture.set_pixbuf(pixbuf)
        child = Gtk.FlowBoxChild()
        child.add(picture)
        child.path = path
        child.set_halign(Gtk.Align.CENTER)
        widgets.speak(child, name)
        self.children[path] = child
        self.flow.add(child)
        child.show_all()
        return child

    def load_own(self, path, done=None):
        """A picture of the person's own joins the list, read off the main
        loop (a photograph takes a moment)."""
        def fill(pixbuf):
            self.add_thumbnail(path, "Your picture", pixbuf)
            (done or self.mark_current)()

        def failed(error):
            if done is not None:
                kiteui.message(self.window, "That picture could not be opened",
                               getattr(error, "message", str(error)), error=True)
        kiteui.run_async(lambda: widgets.load_cover(path, *THUMB), fill, failed)

    def target_picture(self):
        """The picture of the screen being chosen for (else the shared one)."""
        if self.target != EVERY_SCREEN:
            own = self.shell.get(looks.wallpaper_key(self.target))
            if own:
                return own
        return util.read_desktop().get("wallpaper")

    def mark_current(self):
        current = self.target_picture()
        if current and current not in self.children and self.pictured and os.path.isfile(current):
            self.load_own(current)
        for path, child in self.children.items():
            context = child.get_style_context()
            if path == current:
                context.add_class("kite-chosen")
            else:
                context.remove_class("kite-chosen")

    def fill_themes(self, found):
        themes, cursors = found
        current = self.settings.get_string("icon-theme")
        if current and current not in [t[0] for t in themes]:
            themes = [(current, current)] + themes
        self.icons.set_items(themes, current)
        cursor = self.settings.get_string("cursor-theme")
        if cursor and cursor not in [t[0] for t in cursors]:
            cursors = [(cursor, cursor)] + cursors
        self.cursor_theme.set_items(cursors, cursor)

    # ----------------------------------------------------------------- changes --
    def set_shell(self, key, value):
        """A choice of the shell's (kite-shell-config set kite-shell KEY VALUE)."""
        if isinstance(value, bool):
            value = "true" if value else "false"
        self.shell[key] = str(value)
        self.save(lambda: util.wf_set("kite-shell", key, value))

    def on_target(self, value):
        self.target = value
        self.mark_current()

    def set_wallpaper(self, path):
        if self.target != EVERY_SCREEN:
            self.set_shell(looks.wallpaper_key(self.target), path)
            self.mark_current()
            return
        try:
            util.write_desktop(wallpaper=path)
        except OSError as e:
            kiteui.message(self.window, "The wallpaper could not be saved", str(e), error=True)
            return
        # one picture for every screen: the screens' own ones go
        own = [k for k in self.shell if k.startswith("wallpaper_") and k != "wallpaper_fit"]
        for key in own:
            self.shell.pop(key, None)
        if own:
            kiteui.run_async(lambda: [util.wf_unset("kite-shell", k) for k in own])
        self.current = path
        self.mark_current()
        if looks.chosen_accent(util.read_desktop()) is None:
            # the swatch "From wallpaper" shows the new picture's colour
            self.later(wallpaper_accent, lambda colour: colour and self.swatches.set_wallpaper_colour(colour),
                       extra=True)

    def on_wallpaper(self, _flow, child):
        if getattr(child, "path", None):
            self.set_wallpaper(child.path)

    def on_choose(self, _button):
        path = widgets.choose_picture(self.window, "Choose a wallpaper")
        if not path:
            return
        if path in self.children:
            self.set_wallpaper(path)
        else:
            self.load_own(path, lambda: self.set_wallpaper(path))

    def on_fit(self, value):
        if value == "fill":
            self.shell.pop("wallpaper_fit", None)
            self.save(lambda: util.wf_unset("kite-shell", "wallpaper_fit"))
        else:
            self.set_shell("wallpaper_fit", value)

    def on_slideshow(self, on):
        folder = self.shell.get("slideshow_folder")
        if on and not folder:
            folder = self.ask_folder()
            if not folder:
                self.slideshow.set_quietly(False)
                return
            self.set_shell("slideshow_folder", folder)
            self.show_folder(folder)
        self.set_shell("slideshow_minutes", (self.minutes.get_active_id() or "30") if on else "0")
        self.show_slideshow_rows(on)

    def ask_folder(self):
        dialog = Gtk.FileChooserNative(title="Pictures for the slideshow", transient_for=self.window,
                                       action=Gtk.FileChooserAction.SELECT_FOLDER, accept_label="Choose")
        folder = self.shell.get("slideshow_folder") or GLib.get_user_special_dir(
            GLib.UserDirectory.DIRECTORY_PICTURES)
        if folder and os.path.isdir(folder):
            dialog.set_current_folder(folder)
        path = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        return path

    def on_folder(self, _button):
        folder = self.ask_folder()
        if folder:
            self.set_shell("slideshow_folder", folder)
            self.show_folder(folder)

    def on_minutes(self, value):
        if self.slideshow.get_active():
            self.set_shell("slideshow_minutes", value)

    def on_swatch(self, key):
        if key == "custom":
            key = self.ask_colour()
            if key is None:
                return
        colour = None if key == "wallpaper" else looks.parse_colour(key)
        try:
            util.write_desktop(accent=colour)
        except OSError as e:
            kiteui.message(self.window, "The colour could not be saved", str(e), error=True)
            return
        self.show_accent(util.read_desktop(), None)
        kiteui.run_async(run_accent)

    def ask_colour(self):
        dialog = Gtk.ColorChooserDialog(title="Choose an accent colour", transient_for=self.window, modal=True)
        kiteui.add_class(dialog, "kite-window")
        own = looks.chosen_accent(util.read_desktop())
        start = Gdk.RGBA()
        start.parse(own or getattr(self, "wall_colour", None) or "#0078D4")
        dialog.set_rgba(start)
        dialog.set_use_alpha(False)
        answer = dialog.run()
        rgba = dialog.get_rgba()
        dialog.destroy()
        if answer != Gtk.ResponseType.OK:
            return None
        return "#%02X%02X%02X" % tuple(int(round(c * 255)) for c in (rgba.red, rgba.green, rgba.blue))

    def on_align(self, value):
        try:
            util.write_desktop(taskbar_align=value)
        except OSError as e:
            kiteui.message(self.window, "The setting could not be saved", str(e), error=True)

    def on_text_size(self, value):
        self.settings.set_double("text-scaling-factor", float(value))

    def on_font(self, key, title):
        family, size = looks.split_font(self.settings.get_string(key))
        chosen = widgets.choose_from_list(self.window, title, font_families(self.window), family,
                                          placeholder="Search fonts")
        if chosen:
            self.settings.set_string(key, looks.join_font(chosen, size))
            button = self.font_button if key == "font-name" else self.document_button
            widgets.button_words(button, chosen)

    def on_cursor_theme(self, value):
        self.settings.set_string("cursor-theme", value)
        self.save(lambda: util.wf_set("input", "cursor_theme", value))

    def on_cursor_size(self, value):
        self.settings.set_int("cursor-size", int(value))
        self.save(lambda: util.wf_set("input", "cursor_size", int(value)))

    def on_icons(self, theme):
        self.settings.set_string("icon-theme", theme)

    def on_motion(self, reduce):
        if self.settings is not None:
            self.settings.set_boolean("enable-animations", not reduce)
        self.set_shell("reduce_motion", reduce)

    def on_reset(self, _button):
        if not kiteui.confirm(
                self.window, "Reset the desktop?",
                "These go back to how KiteOS sets them up:\n"
                "•  the wallpaper (every screen and the slideshow) and the accent colour\n"
                "•  the theme and icons\n"
                "•  the taskbar: pinned apps, alignment and auto-hide\n"
                "•  Start's pinned apps and folders\n"
                "•  where the desktop icons are, and the number of desktops\n\n"
                "Your files, your apps and their settings stay as they are. The taskbar and the desktop "
                "start again, which takes a moment.",
                ok="Reset", destructive=True):
            return

        def done(ok):
            if not ok:
                kiteui.message(self.window, "The desktop could not be reset",
                               "kite-shell-config reset-desktop did not finish.", error=True)
            elif self.on_screen:
                self.shown()

        kiteui.run_async(lambda: util.run([util.shell_config(), "reset-desktop"], timeout=60)[0] == 0, done)
