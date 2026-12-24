"""The digits for a PIN or an emergency number, and the rules of a PIN: how
long to wait after wrong tries. The rules have no GTK in them."""
FREE_TRIES = 5
WAITS = (30, 60, 300, 900, 1800, 3600)      # seconds after the 5th, 6th ... wrong try; then the last again (as kite-pin-guard)


def wait_after(wrong):
    """Seconds to wait after WRONG wrong tries in a row."""
    if wrong < FREE_TRIES:
        return 0
    return WAITS[min(wrong - FREE_TRIES, len(WAITS) - 1)]


def wrong_words(wrong, left=0):
    """What is said under "Enter your PIN"."""
    if left > 0:
        return "%d wrong tries. Try again in %s" % (wrong, ("%d min" % ((left + 59) // 60)) if left > 90 else "%d s" % left)
    if wrong <= 0:
        return ""
    tries = "%d wrong %s" % (wrong, "try" if wrong == 1 else "tries")
    if wrong < FREE_TRIES:
        return "%s · after %d, a short wait" % (tries, FREE_TRIES)
    return tries


LETTERS = {"2": "ABC", "3": "DEF", "4": "GHI", "5": "JKL", "6": "MNO", "7": "PQRS", "8": "TUV", "9": "WXYZ"}


def Digits(on_digit, on_delete, size=72, gap=16):       # noqa: N802  (used like a widget)
    """Three columns of round keys; Delete at the lower right (long press: all)."""
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    from kitemobile import pill_text

    from . import look
    grid = Gtk.Grid(column_spacing=24, row_spacing=gap)
    grid.get_accessible().set_name("Number pad")

    def key(digit, column, row):
        button = Gtk.Button()
        button.set_focus_on_click(False)
        button.get_style_context().add_class("ms-key")
        button.set_size_request(size, size)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_valign(Gtk.Align.CENTER)
        number = Gtk.Label(label=digit)
        number.get_style_context().add_class("ms-key-digit")
        pill_text(number, "title")                   # the key keeps its size: words grow to 130 %
        box.pack_start(number, False, False, 0)
        if digit in LETTERS and size >= 72 and look.text_scale() < 1.2:     # two lines of large ones do not fit in the round
            small = Gtk.Label(label=LETTERS[digit])
            small.get_style_context().add_class("ms-key-letters")
            pill_text(small, "hint")
            box.pack_start(small, False, False, 0)
        button.add(box)
        button.get_accessible().set_name(digit)
        # on the press, not the lift: fast typing with two thumbs loses none.
        # A keyboard or a screen reader gives a click without a press.
        pressed = []

        def press(_button):
            pressed.append(True)
            on_digit(digit)

        def click(_button):
            if not pressed:
                on_digit(digit)
            pressed.clear()
        button.connect("pressed", press)
        button.connect("clicked", click)
        grid.attach(button, column, row, 1, 1)
    for i in range(9):
        key(str(i + 1), i % 3, i // 3)
    key("0", 1, 3)
    delete = Gtk.Button()
    delete.set_focus_on_click(False)
    delete.get_style_context().add_class("ms-key")
    delete.get_style_context().add_class("bare")
    delete.set_size_request(size, size)
    image = Gtk.Image.new_from_icon_name("kite-osk-backspace-symbolic", Gtk.IconSize.LARGE_TOOLBAR)
    image.set_pixel_size(24)
    delete.add(image)
    delete.get_accessible().set_name("Delete the last digit")
    delete.connect("clicked", lambda *_a: on_delete())
    grid.attach(delete, 2, 3, 1, 1)
    grid.kite_delete = delete
    return grid
