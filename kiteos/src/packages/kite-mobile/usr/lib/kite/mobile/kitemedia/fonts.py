"""Font Viewer on a phone: the fonts that are there as a list, and one font with
its letters, its sizes and the one thing to do with it at the foot. What a font
is, installing and removing are kite-fonts' own.
"""
import gi

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gtk  # noqa: E402

from . import plural, space  # noqa: E402
from .form import Form, Nothing  # noqa: E402
from .longlist import Look, LongList  # noqa: E402


class Family:
    def __init__(self, name, styles):
        self.name, self.styles = name, styles


class Act(km.BigButton):
    def set_label(self, text):              # as the laptop's button is told
        self.words.set_text(text)


def window(Base, Sample, fonts):            # noqa: N803 - classes
    class PhoneFonts(Base):
        def _build(self):
            self.phone = Form(self)
            self.page = None
            self.chosen = 0
            self.choice = self              # (which font of a file: chips here)
            self.state_icon = Nothing()
            self.title_label = km.Label("", use="head", lines=3)
            self.facts, self.about, self.problem = (km.Label("", "km-second", lines=n, use="second") for n in (2, 12, 3))
            self.state = km.Label("", use="second", xalign=0.5)
            self.state_box = Gtk.Box()
            self.state_box.pack_start(self.state, True, True, 0)
            self.sample = Sample()
            self.sample.wrapped = True
            self.sample.set_size_request(-1, 200)       # it finds its height while it draws: something to draw on
            self.install = Act("Install", lambda: self.on_install(False))
            self.install_all = Nothing()    # one person uses a phone
            self.uninstall = Act("Uninstall", self.on_uninstall, kind="plain")
            for widget in (self.state_box, self.install, self.uninstall, self.about, self.problem):
                widget.show_all()
                widget.set_no_show_all(True)
                widget.hide()
            self.list = km.Page("Fonts", actions=[km.IconButton("document-open-symbolic", "Open a font file", self.open_file)])
            self.longs = LongList(self.list.scroller, lambda f: Look(f.name, plural(f.styles, "style")), self.show_family,
                                  pictures=False)
            self.list.add(self.longs)
            if self.files or self.family:
                self._push()
            else:
                self.phone.push(self.list)

        def _push(self):
            foot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP)
            for widget in (self.state_box, self.install, self.uninstall):
                if widget.get_parent() is not None:
                    widget.get_parent().remove(widget)
                foot.pack_start(widget, False, False, 0)
            self.page = km.Page("Font", foot=foot)
            self.style_row = km.Row("Style", value="", on_activate=self.choose_style)
            self.style_card = km.Card(self.style_row)
            self.style_card.show_all()
            self.style_card.set_no_show_all(True)
            self.style_card.hide()
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.SMALL)
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            kiteui.add_class(card, "kite-card", "km-card", "kk-player")
            for box, inside in ((words, (self.facts, self.about, self.problem)), (card, (self.sample,))):
                for widget in inside:
                    if widget.get_parent() is not None:
                        widget.get_parent().remove(widget)
                    box.pack_start(widget, False, False, 0)
            self.page.add(self.style_card, card, words)
            self.page.on_left = self._left
            self.phone.push(self.page)

        def _left(self):
            """What is used again for the next font is taken out: the page goes with all that is on it."""
            for widget in (self.state_box, self.install, self.uninstall, self.facts, self.about, self.problem, self.sample):
                if widget.get_parent() is not None:
                    widget.get_parent().remove(widget)
            self.page = None

        def show_family(self, item):
            self.files, self.family = [], item.name
            self._push()
            self.load()

        def open_file(self):
            dialog = Gtk.FileChooserNative(title="Open a font", transient_for=self, action=Gtk.FileChooserAction.OPEN,
                                           accept_label="Open")
            only = Gtk.FileFilter()
            for ext in fonts.EXTENSIONS:
                only.add_pattern("*" + ext)
                only.add_pattern("*" + ext.upper())
            dialog.add_filter(only)
            files = dialog.get_filenames() if dialog.run() == Gtk.ResponseType.ACCEPT else []
            dialog.destroy()
            if files:
                self.files, self.family = files, None
                self._push()
                self.load()

        def load(self):
            if self.page is not None:
                super().load()
                return
            self.list.set_state("loading")

            def there(known):
                styles = {}
                for font in known:
                    styles[font.family] = styles.get(font.family, 0) + 1
                self.longs.set_sections([(None, [Family(n, styles[n]) for n in sorted(styles, key=str.lower)])])
                self.list.set_state("ready")
            kiteui.run_async(fonts.installed, there)

        def loaded(self, result):
            if self.page is not None:
                super().loaded(result)

        # -- the choice between a file's fonts, as the laptop's code uses its box
        def remove_all(self):
            self.names, self.fresh = [], True

        def style(self, index):
            return self.faces[index].style or self.names[index]

        def choose_style(self):
            km.choose(self, "Style", [(n, self.style(n)) for n in range(len(self.names))], self.chosen, self.set_active)

        def append_text(self, text):
            self.names.append(text)

        def get_active(self):
            return self.chosen

        def set_active(self, index):        # noqa: D102 - (Gtk.ComboBox's word)
            if self.fresh:                      # a family begins with its plain style, not with "Black Italic"
                self.fresh = False
                index = next((n for n, face in enumerate(self.faces) if face.style == "Regular"), index)
            self.chosen = index
            if self.page is not None:
                self.style_row.set_value(self.style(index))
            self.show_face()

        def set_centre(self, widget):
            if self.page is not None:
                self.style_card.set_visible(widget is not None)

        def set_title(self, title):
            super().set_title(title)
            if getattr(self, "page", None) is not None:
                self.page.set_title(title.rpartition(" (")[0] or title)
    return PhoneFonts
