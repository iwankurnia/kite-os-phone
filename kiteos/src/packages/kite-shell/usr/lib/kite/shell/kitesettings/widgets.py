"""Widgets the Settings pages share, on top of the KiteOS toolkit (kiteui).

Controls made here take an `on_change` callback that is called only when the
person changes the control: setting a value from code goes through
`set_quietly()`, so a page can show the state of the system without telling
the system to change.
"""
import math
import os
import re
import unicodedata

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo  # noqa: E402

import kitetouch  # noqa: E402
import kiteui  # noqa: E402


# ------------------------------------------------------------------ layout --
class Clamp(Gtk.Bin):
    """Gives its child the width it is given, up to a maximum, centred: a
    page's column fills a small window and stays readable in a wide one."""

    def __init__(self, maximum=720):
        super().__init__()
        self.maximum = maximum

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        child = self.get_child()
        if child is None or not child.get_visible():
            return 0, 0
        minimum, natural = child.get_preferred_width()
        return minimum, max(minimum, min(natural, self.maximum))

    def do_get_preferred_height(self):
        child = self.get_child()
        if child is None or not child.get_visible():
            return 0, 0
        return child.get_preferred_height()

    def do_get_preferred_height_for_width(self, width):
        child = self.get_child()
        if child is None or not child.get_visible():
            return 0, 0
        return child.get_preferred_height_for_width(min(width, self.maximum))

    def do_get_preferred_width_for_height(self, _height):
        return self.do_get_preferred_width()

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        child = self.get_child()
        if child is None or not child.get_visible():
            return
        width = min(allocation.width, self.maximum)
        rect = Gdk.Rectangle()
        rect.x = allocation.x + (allocation.width - width) // 2
        rect.y = allocation.y
        rect.width = width
        rect.height = allocation.height
        child.size_allocate(rect)


class DialogColumn(Gtk.Box):
    """What a dialog holds, WIDTH px wide at the normal text size and wider
    with larger text. A label's own wish (60 characters) made a dialog of
    440 px 690 wide at 125 %, with room under it for lines it did not have."""

    def __init__(self, width, spacing=0):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        self.kite_width = round(width * max(1.0, kiteui.text_scale()))

    def do_get_preferred_width(self):
        minimum = Gtk.Box.do_get_preferred_width(self)[0]
        return min(minimum, self.kite_width), max(minimum, self.kite_width)


def column(*children, spacing=18):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for child in children:
        if child is not None:
            box.pack_start(child, False, False, 0)
    return box


def section(title, *children):
    """A small muted heading over a card (or several widgets)."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.pack_start(kiteui.section_label(title), False, False, 0)
    for child in children:
        box.pack_start(child, False, False, 0)
    return box


def note(text):
    """A muted line under a card."""
    label = kiteui.label(text, "kite-muted", "kite-small", wrap=True)
    label.set_margin_start(4)
    label.set_margin_end(4)
    label.set_max_width_chars(80)
    return label


def error_card(title, detail=None, button=None):
    """What a page shows in place of itself when it could not be built or
    filled in; BUTTON (Try again) goes under the words."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    head = Gtk.Box(spacing=10)
    head.pack_start(kiteui.icon_image("dialog-warning-symbolic", 20), False, False, 0)
    head.pack_start(kiteui.label(title, "kite-row-title", wrap=True), True, True, 0)
    box.pack_start(head, False, False, 0)
    if detail:
        text = kiteui.label(detail, "kite-muted", "kite-small", "kite-mono", wrap=True, selectable=True)
        box.pack_start(text, False, False, 0)
    if button is not None:
        button.set_halign(Gtk.Align.START)
        button.set_margin_top(6)
        box.pack_start(button, False, False, 0)
    card = kiteui.card_box(box)
    kiteui.add_class(card, "kite-error-card")
    return card


# ------------------------------------------------- rows that change by signals --
def focusable(widget, found=None):
    """The controls in WIDGET the keyboard can reach, in order."""
    found = [] if found is None else found
    if widget.get_can_focus():
        found.append(widget)
    if isinstance(widget, Gtk.Container):
        widget.forall(focusable, found)
    return found


def row_of(widget):
    while widget is not None and not isinstance(widget, Gtk.ListBoxRow):
        widget = widget.get_parent()
    return widget


def row_key(row):
    """What tells ROW from the others after its card was made again."""
    title = getattr(row, "title", None)
    return getattr(row, "kite_key", None) or (title.get_text() if isinstance(title, Gtk.Label) else None)


def keep_focus(box, work):
    """WORK() makes rows in BOX again; the keyboard's focus stays on the same
    control of the same row (it went nowhere, and Tab began at the top)."""
    window = box.get_toplevel()
    focus = window.get_focus() if isinstance(window, Gtk.Window) else None
    row = row_of(focus) if focus is not None and focus.is_ancestor(box) else None
    if row is None:
        work()
        return
    key, controls = row_key(row), focusable(row)
    place = controls.index(focus) if focus in controls else 0
    work()
    if focus.is_ancestor(box):
        if window.get_focus() is not focus:
            focus.grab_focus()
        return
    for new in all_rows(box):
        if row_key(new) == key and focusable(new):
            controls = focusable(new)
            controls[min(place, len(controls) - 1)].grab_focus()
            return


def all_rows(widget, found=None):
    found = [] if found is None else found
    if isinstance(widget, Gtk.ListBoxRow):
        found.append(widget)
    elif isinstance(widget, Gtk.Container):
        widget.foreach(all_rows, found)
    return found


def sync_rows(card, wanted):
    """Show WANTED in CARD: [(key, looks, make)] in order. MAKE() -> row is
    called only for a new KEY or when LOOKS is not what its row shows now;
    the other rows are left alone, so a click, an open drop-down or a switch
    on its way is not lost to a signal that changed nothing to see."""
    def work():
        keys = [key for key, _looks, _make in wanted]
        have = {}
        for row in card.get_children():
            if getattr(row, "kite_key", None) in keys:
                have[row.kite_key] = row
            else:
                card.remove(row)
        for place, (key, looks, make) in enumerate(wanted):
            row = have.get(key)
            if row is not None and row.kite_looks == looks:
                if row.get_index() != place:
                    card.remove(row)
                    card.insert(row, place)
                continue
            if row is not None:
                card.remove(row)
            row = make()
            row.kite_key, row.kite_looks = key, looks
            card.insert(row, place)
            row.show_all()
        measure_rows(card)
    keep_focus(card, work)


def measure_rows(card):
    """After rows of CARD came, went or moved: which one is last (it has no
    line under it) changed, and GTK 3 may go on taking an earlier one for it,
    without its line. Only a new look at its style helps."""
    for row in card.get_children():
        row.reset_style()


# ---------------------------------------------------------------- controls --
def speak(widget, name):
    """What a screen reader calls a control that shows no words of its own."""
    accessible = widget.get_accessible()
    if accessible is not None and name:
        accessible.set_name(name)
    return widget


def speak_inside(widget, name):
    """The same for the nameless controls in WIDGET (a slider beside its
    value): kiteui.Row names only a control that is the row's own."""
    if isinstance(widget, (Gtk.Switch, Gtk.Scale, Gtk.ComboBox, Gtk.SpinButton)):
        accessible = widget.get_accessible()
        if accessible is not None and not accessible.get_name():
            accessible.set_name(name)
    elif isinstance(widget, Gtk.Container):
        widget.foreach(speak_inside, name)


def words_of(button):
    """The label in BUTTON, beside its icon or alone."""
    inside = button.get_child()
    parts = inside.get_children() if isinstance(inside, Gtk.Box) else [inside]
    return next((part for part in parts if isinstance(part, Gtk.Label)), None)


def button_words(button, text):
    """Change a button's words. Gtk.Button.set_label() puts a new label in
    place of all it holds: the icon and the limit on long words go with it."""
    label = words_of(button)
    if label is not None:
        label.set_text(text)
    else:
        button.set_label(text)


def shrinkable(button, chars=12):
    """BUTTON shows its words whole where there is room, and ends them in "…"
    in a narrow window, down to CHARS characters (a language's or a font's
    name). Change the words with button_words()."""
    label = words_of(button)

    def allow(*_):
        label.set_ellipsize(Pango.EllipsizeMode.END)
        label.set_width_chars(min(chars, len(label.get_text())))
    allow()
    label.connect("notify::label", allow)       # after kiteui.short_words's own
    return button


def set_quietly(widget, change):
    """Run CHANGE() on a control without its on_change being called."""
    widget.kite_quiet = True
    try:
        change()
    finally:
        widget.kite_quiet = False


def switch(active=False, on_change=None):
    widget = Gtk.Switch(active=bool(active))
    widget.kite_quiet = False
    widget.set_valign(Gtk.Align.CENTER)

    def changed(sw, _param):
        if not sw.kite_quiet and on_change:
            on_change(sw.get_active())

    widget.connect("notify::active", changed)
    widget.set_quietly = lambda value: set_quietly(widget, lambda: widget.set_active(bool(value)))
    return widget


DROP_WIDTH = 240           # every drop-down is this wide (more at a larger text size)
DROP_CHARS = 26            # ... or as wide as this many characters, if that is more
DROP_SMALLEST = 180        # ... but a narrow window may make it as small as this
SLIDER_SMALLEST = 140      # px a slider may shrink to in a narrow window


class _Drop(Gtk.ComboBoxText):
    """A ComboBoxText that asks for one fixed width, whatever its items say:
    a long name (an 82-character HDMI output) is cut with "..." in the
    button instead of pushing the row's title out, every drop-down on a
    page is the same width, and the open list still shows names in full."""

    def do_get_preferred_width(self):
        layout = self.create_pango_layout("0" * DROP_CHARS)
        text_width = layout.get_pixel_size()[0]
        width = max(DROP_WIDTH, text_width + 48)     # 14 px before, the arrow and 8 px after
        # a narrow window may take it down to DROP_SMALLEST (kiteui.SMALLEST)
        return min(width, DROP_SMALLEST), width

    def do_get_preferred_width_for_height(self, _height):
        return self.do_get_preferred_width()


def dropdown(items, active=None, on_change=None, width=None):
    """A choice from a short list: ITEMS is [(id, label)]. `set_items(items,
    active)` replaces the list, `set_quietly(id)` chooses without a call.
    WIDTH is kept for old callers: every drop-down is DROP_WIDTH wide (A4-23)."""
    combo = _Drop()
    kiteui.add_class(combo, "kite-drop")
    combo.kite_quiet = False
    combo.set_valign(Gtk.Align.CENTER)
    for cell in combo.get_cells():
        if isinstance(cell, Gtk.CellRendererText):
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)

    def side(*_):
        """With nothing to choose it reads as a value (settings.css), at the
        right end of its row like the other values (owner, 2026-12-25)."""
        for cell in combo.get_cells():
            cell.set_property("xalign", 0.0 if combo.get_sensitive() else 1.0)
    combo.connect("notify::sensitive", side)

    def fill(new_items, new_active=None):
        new_items = [(str(item_id), label) for item_id, label in new_items]

        def work():
            # the same list again (a signal, a refresh) leaves an open one open
            if new_items != getattr(combo, "kite_items", None):
                combo.kite_items = new_items
                combo.remove_all()
                for item_id, label in new_items:
                    combo.append(item_id, label)
            if new_active is not None and str(new_active) != combo.get_active_id():
                if not combo.set_active_id(str(new_active)):
                    combo.set_active(-1)
        set_quietly(combo, work)
        tip()

    def tip():
        """The whole name as a tooltip when it does not fit."""
        text = combo.get_active_text() or ""
        combo.set_tooltip_text(text if len(text) > DROP_CHARS else None)

    def changed(_combo):
        tip()
        if not combo.kite_quiet and on_change and combo.get_active_id() is not None:
            on_change(combo.get_active_id())

    fill(items, active)
    combo.connect("changed", changed)
    combo.set_items = fill
    combo.set_quietly = lambda item_id: set_quietly(combo, lambda: combo.set_active_id(str(item_id)))
    return combo


class _Slider(Gtk.Scale):
    """A slider WIDTH px wide that a narrow window may shrink to
    SLIDER_SMALLEST (its knob still easy to drag)."""
    kite_width = 220

    def do_get_preferred_width(self):
        return min(self.kite_width, SLIDER_SMALLEST), self.kite_width


def slider(low, high, step, value, on_change=None, settle_ms=0, width=220, marks=None, on_move=None):
    """A slider. With SETTLE_MS the callback waits until the knob has been
    still that long (for changes that are costly to apply); without it, it
    is called for every change. ON_MOVE(value) is called at once for each
    move, from code too (the value shown beside it). `set_quietly(value)`
    moves the knob only."""
    scale = _Slider(orientation=Gtk.Orientation.HORIZONTAL,
                    adjustment=Gtk.Adjustment(lower=low, upper=high, step_increment=step,
                                              page_increment=step * 10))
    scale.set_digits(max(0, -int(math.floor(math.log10(step)))) if 0 < step < 1 else 0)
    scale.set_draw_value(False)
    scale.kite_width = width
    scale.set_valign(Gtk.Align.CENTER)
    scale.kite_quiet = False
    scale.kite_timer = 0
    for mark in marks or ():
        scale.add_mark(mark, Gtk.PositionType.BOTTOM, None)
    scale.set_value(value)

    def fire():
        scale.kite_timer = 0
        if on_change:
            on_change(scale.get_value())
        return False

    def changed(_scale):
        if scale.kite_quiet:
            return
        if scale.kite_timer:
            GLib.source_remove(scale.kite_timer)
            scale.kite_timer = 0
        if settle_ms:
            scale.kite_timer = GLib.timeout_add(settle_ms, fire)
        else:
            fire()

    def stop(*_):
        if scale.kite_timer:
            GLib.source_remove(scale.kite_timer)
            scale.kite_timer = 0

    if on_move is not None:
        scale.connect("value-changed", lambda s: on_move(s.get_value()))
    scale.connect("value-changed", changed)
    scale.connect("destroy", stop)
    scale.set_quietly = lambda v: set_quietly(scale, lambda: scale.set_value(v))
    scale.is_settling = lambda: bool(scale.kite_timer)
    return scale


def value_label(text=""):
    """A value shown at the right of a row (read-only, can be copied)."""
    label = kiteui.label(text, "kite-muted", selectable=True, xalign=1.0)
    label.set_halign(Gtk.Align.END)
    kiteui.wrap_words(label)
    label.set_max_width_chars(36)
    label.set_justify(Gtk.Justification.RIGHT)
    return label


def info_row(title, value, subtitle=None):
    return kiteui.Row(title, subtitle, control=value_label(value))


def buttons(*children):
    box = Gtk.Box(spacing=8)
    box.set_valign(Gtk.Align.CENTER)
    for child in children:
        box.pack_start(child, False, False, 0)
    return box


def spinner():
    """A spinner that takes room only while it turns (start() and stop())."""
    spin = Gtk.Spinner()
    spin.set_no_show_all(True)
    spin.connect("notify::active", lambda *_: spin.set_visible(spin.get_property("active")))
    return spin


def spinner_label(text):
    box = Gtk.Box(spacing=10)
    box.set_halign(Gtk.Align.CENTER)
    box.set_margin_top(24)
    box.set_margin_bottom(24)
    spin = Gtk.Spinner()
    spin.start()
    box.pack_start(spin, False, False, 0)
    box.pack_start(kiteui.label(text, "kite-muted"), False, False, 0)
    return box


# ----------------------------------------------------------------- dialogs --
CHOICES_AT_ONCE = 60       # rows a chooser makes at a time


def choices_first(items, current, at_once=CHOICES_AT_ONCE):
    """ITEMS with the one in use where it can be seen without making
    thousands of rows before it: in its place when that is near the top,
    else first."""
    place = next((i for i, (item_id, _label) in enumerate(items) if item_id == current), None)
    if place is None or place < at_once * 3:
        return list(items)
    return [items[place]] + items[:place] + items[place + 1:]


_NO_ACCENT = str.maketrans("ıłøđħŧŋßæœþð", "ilodhtnsaotd")


def plain(text):
    """TEXT as a search compares it: small letters without accents, every mark
    between words a space ("Español (México), es_MX" -> "espanol mexico es mx")."""
    text = unicodedata.normalize("NFKD", (text or "").casefold().translate(_NO_ACCENT))
    return " ".join("".join(c if c.isalnum() else "" if unicodedata.combining(c) else " " for c in text).split())


def found(items, typed):
    """Those of ITEMS ([(id, plain words, ...)]) that have every word of TYPED:
    whole words first, then words that begin so, then the rest; in each a name
    that begins with what was typed ("Hindi" before "Fiji Hindi"), then their order."""
    words, whole = plain(typed).split(), plain(typed)
    if not words:
        return list(items)
    out = []
    for item in items:
        has, worst = item[1].split(), 0
        for word in words:
            rank = 0 if word in has else 1 if any(h.startswith(word) for h in has) else 2 if word in item[1] else 3
            worst = max(worst, rank)
        if worst < 3:
            names = re.split(r"[(),;·–-]", item[2]) if len(item) > 2 and isinstance(item[2], str) else ()
            out.append(((worst, not any(plain(name).startswith(whole) for name in names)), item))
    return [item for _rank, item in sorted(out, key=lambda pair: pair[0])]


def choose_from_list(parent, title, items, current=None, placeholder="Search", width=420):
    """Pick one of many (a keyboard layout, a time zone): a list with a
    search field. ITEMS is [(id, label)], or [(id, label, more words to find it
    by, group)]: a new group's name stands over its first row while nothing is
    searched for. Returns the id, or None. Rows are made as they are scrolled
    to: 3,970 headphones took three seconds."""
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True, use_header_bar=True)
    room = kiteui.fit_to_screen(round(width * max(1.0, kiteui.text_scale())), 520, parent)
    dialog.set_default_size(*room)
    kiteui.add_class(dialog, "kite-window")
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    ok = dialog.add_button("Choose", Gtk.ResponseType.OK)
    kiteui.add_class(ok, "suggested-action")
    box = dialog.get_content_area()
    box.set_spacing(10)
    box.set_border_width(14)
    entry = kiteui.search_entry(placeholder)
    box.pack_start(entry, False, False, 0)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
    kiteui.add_class(scroller, "kite-card", "kite-list-frame")
    listbox = Gtk.ListBox()
    kiteui.add_class(listbox, "kite-choices")
    listbox.set_activate_on_single_click(False)
    listbox.set_placeholder(nothing_found())
    scroller.add(listbox)
    kiteui.let_go(scroller)
    box.pack_start(scroller, True, True, 0)
    known = [(item[0], plain("%s %s %s" % (item[1], item[0], item[2] if len(item) > 2 else "")), item[1],
              item[3] if len(item) > 3 else "") for item in (items if any(len(i) > 3 for i in items)
                                                             else choices_first(items, current))]
    waiting = []                    # matches whose rows are not made yet

    def add_more(count=CHOICES_AT_ONCE):
        for item_id, _words, label, group in waiting[:count]:
            row = Gtk.ListBoxRow()
            row.item_id, row.group = item_id, group
            text = kiteui.label(label, ellipsize=True)
            text.set_margin_top(8)
            text.set_margin_bottom(8)
            text.set_margin_start(12)
            text.set_margin_end(12)
            row.add(text)
            row.show_all()
            listbox.add(row)
        del waiting[:count]

    def show_matches(*_):
        for row in listbox.get_children():
            listbox.remove(row)
        waiting[:] = found(known, entry.get_text())
        place = next((i for i, item in enumerate(waiting) if item[0] == current), 0)
        add_more(max(CHOICES_AT_ONCE, place + 10))
        adjustment.set_value(0)
        chosen = next((row for row in listbox.get_children() if row.item_id == current), None)
        if chosen is not None:                      # the one in use is marked again when it is there again
            listbox.select_row(chosen)

    def heading(row, before):
        """The group's name over its first row; none over the results of a search."""
        name = row.group if not entry.get_text().strip() and (before is None or before.group != row.group) else ""
        row.set_header(group_label(name) if name else None)
    listbox.set_header_func(heading)

    def scrolled(adj):
        if waiting and adj.get_value() + 2 * adj.get_page_size() > adj.get_upper():
            add_more()

    adjustment = scroller.get_vadjustment()
    adjustment.connect("value-changed", scrolled)
    entry.connect("search-changed", show_matches)
    listbox.connect("row-activated", kitetouch.unless_touch(lambda *_: dialog.response(Gtk.ResponseType.OK)))
    # touch (kitetouch): a tap picks a row, a tap on the picked row chooses
    # it (a double tap still does)
    kitetouch.attach(listbox, lambda _x, y: listbox.get_row_at_y(int(y)), lambda row: row.is_selected(),
                     lambda _row: dialog.response(Gtk.ResponseType.OK))
    listbox.connect("row-selected", lambda _l, row: ok.set_sensitive(row is not None))
    ok.set_sensitive(False)

    def first_visible(*_):
        show_matches()              # "search-changed" waits a moment; Enter does not
        rows = listbox.get_children()
        if rows:
            listbox.select_row(rows[0])
            dialog.response(Gtk.ResponseType.OK)

    entry.connect("activate", first_visible)
    show_matches()
    dialog.show_all()
    chosen_row = next((row for row in listbox.get_children() if row.item_id == current), None)
    if chosen_row is not None:
        listbox.select_row(chosen_row)
        GLib.idle_add(lambda: (chosen_row.grab_focus(), entry.grab_focus(), False)[2])
    answer = dialog.run()
    row = listbox.get_selected_row()
    result = row.item_id if answer == Gtk.ResponseType.OK and row is not None else None
    dialog.destroy()
    return result


def group_label(text):
    words = kiteui.label(text, "kite-muted", "kite-small")
    words.set_margin_top(10)
    words.set_margin_bottom(4)
    words.set_margin_start(12)
    words.show()
    return words


def nothing_found():
    """What a list shows when a search matches nothing (it was blank)."""
    words = kiteui.label("Nothing found", "kite-muted", xalign=0.5)
    words.set_margin_top(24)
    words.show()
    return words


def choose_picture(parent, title):
    """Ask for a picture file (JPEG or PNG); its path, or None."""
    dialog = Gtk.FileChooserNative(title=title, transient_for=parent, action=Gtk.FileChooserAction.OPEN,
                                   accept_label="Choose")
    pictures = Gtk.FileFilter()
    pictures.set_name("Pictures (JPEG, PNG)")
    for mime in ("image/jpeg", "image/png"):
        pictures.add_mime_type(mime)
    dialog.add_filter(pictures)
    folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES)
    if folder and os.path.isdir(folder):
        dialog.set_current_folder(folder)
    path = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
    dialog.destroy()
    return path


def keep_or_revert(parent, title, text, seconds=15, keep="Keep", revert="Go back"):
    """Ask whether to keep a change that might have made the screen
    unusable. True only when the person says keep; when nothing is chosen
    within SECONDS the answer is no. TEXT may hold "%d" for the seconds left."""
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                               text=title)
    dialog.add_button(revert, Gtk.ResponseType.CANCEL)
    kiteui.add_class(dialog.add_button(keep, Gtk.ResponseType.OK), "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.CANCEL)
    kiteui.dialog_look(dialog)
    left = {"seconds": seconds, "timer": 0}

    def say():
        dialog.format_secondary_text(text % left["seconds"] if "%d" in text else text)

    def tick():
        left["seconds"] -= 1
        if left["seconds"] <= 0:
            left["timer"] = 0
            dialog.response(Gtk.ResponseType.CANCEL)
            return False
        say()
        return True

    say()
    left["timer"] = GLib.timeout_add_seconds(1, tick)
    answer = dialog.run()
    if left["timer"]:
        GLib.source_remove(left["timer"])
    dialog.destroy()
    return answer == Gtk.ResponseType.OK


# ---------------------------------------------------------------- pictures --
def square(pixbuf, size):
    """The middle square of PIXBUF, scaled to SIZE."""
    w, h = pixbuf.get_width(), pixbuf.get_height()
    s = min(w, h)
    sub = pixbuf.new_subpixbuf((w - s) // 2, (h - s) // 2, s, s)
    return sub.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)


def cover(pixbuf, w, h):
    """PIXBUF scaled to fill W x H, cropped in the middle."""
    pw, ph = pixbuf.get_width(), pixbuf.get_height()
    scale = max(w / pw, h / ph)
    big = pixbuf.scale_simple(max(w, round(pw * scale)), max(h, round(ph * scale)),
                              GdkPixbuf.InterpType.BILINEAR)
    return big.new_subpixbuf((big.get_width() - w) // 2, (big.get_height() - h) // 2, w, h)


def load_cover(path, w, h):
    """A picture file as a W x H cover thumbnail (read at a small size, so a
    large photograph is not decoded in full), twice as large as W x H, which
    Picture shows sharp on a scaled screen. Safe to call off the main loop."""
    w, h = w * 2, h * 2
    pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, w * 2, h * 2, True)
    if pixbuf.get_width() < w or pixbuf.get_height() < h:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
    return cover(pixbuf, w, h)


class Picture(Gtk.DrawingArea):
    """A picture with rounded corners; RADIUS None draws a circle."""

    def __init__(self, width, height=None, radius=None, initial=None):
        super().__init__()
        self.w, self.h = width, height or width
        self.radius = radius
        self.pixbuf = None
        self.initial = (initial or "").strip()[:1].upper()   # shown on an empty picture (A4-36)
        self.set_size_request(self.w, self.h)
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.connect("draw", self.on_draw)

    def set_pixbuf(self, pixbuf):
        if pixbuf is not None:
            # as many pixels as the screen can show of those the picture has
            k = max(1, min(self.get_scale_factor(), pixbuf.get_width() // self.w, pixbuf.get_height() // self.h))
            if (pixbuf.get_width(), pixbuf.get_height()) != (self.w * k, self.h * k):
                pixbuf = cover(pixbuf, self.w * k, self.h * k)
        self.pixbuf = pixbuf
        self.queue_draw()

    def on_draw(self, _widget, cr):
        w, h = self.w, self.h
        if self.radius is None:
            cr.arc(w / 2, h / 2, min(w, h) / 2, 0, 2 * math.pi)
        else:
            r = self.radius
            cr.new_sub_path()
            cr.arc(w - r, r, r, -math.pi / 2, 0)
            cr.arc(w - r, h - r, r, 0, math.pi / 2)
            cr.arc(r, h - r, r, math.pi / 2, math.pi)
            cr.arc(r, r, r, math.pi, 3 * math.pi / 2)
            cr.close_path()
        cr.clip()
        if self.pixbuf is not None:
            k = w / float(self.pixbuf.get_width())
            cr.scale(k, k)
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, 0, 0)
            cr.paint()
        elif self.initial:
            # As Windows 11: the first letter on a disc tinted with the accent.
            ctx = self.get_style_context()
            found, accent = ctx.lookup_color("theme_selected_bg_color")
            if not found:
                accent = ctx.get_color(self.get_state_flags())
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 0.16)
            cr.paint()
            layout = self.create_pango_layout(self.initial)
            desc = Pango.FontDescription.from_string("Inter Semi-Bold")
            desc.set_absolute_size(h * 0.42 * Pango.SCALE)
            layout.set_font_description(desc)
            tw, th = layout.get_pixel_size()
            cr.set_source_rgba(accent.red, accent.green, accent.blue, 1.0)
            cr.move_to((w - tw) / 2, (h - th) / 2)
            PangoCairo.show_layout(cr, layout)
        else:
            colour = self.get_style_context().get_color(self.get_state_flags())
            cr.set_source_rgba(colour.red, colour.green, colour.blue, 0.10)
            cr.paint()
        return False


def show(widget, visible=True):
    """Show WIDGET and everything in it, or hide it so that a later
    show_all() of the page leaves it hidden."""
    widget.set_no_show_all(False)
    if visible:
        widget.show_all()
    else:
        widget.hide()
        widget.set_no_show_all(True)
