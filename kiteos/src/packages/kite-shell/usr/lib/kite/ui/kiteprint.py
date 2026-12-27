"""Printing, the same in every KiteOS app: GTK's print dialog, pages at their real size, each one drawn off the
main loop, and an error said in words.

    pages(window, name, sizes, draw, ...)       a document whose pages have sizes of their own (PDF, notebook, picture)
    run(window, name, make, ...)                MAKE() gives a Gtk.PrintOperation that lays out its pages itself
    place(...)                                  where a page goes on the paper; no GTK in it

Pages are drawn one after the other as they are sent, so 500 of them need no more memory than one, and the window
can be used meanwhile. Nothing runs before or after a print. The dialog's Preview button shows the pages in
KiteOS's Preview (GTK would look for evince).
"""
import glob
import os
import queue
import shutil
import tempfile
import threading
import time

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

SIZES = (("shrink", "Real size, smaller where it does not fit"), ("fit", "As large as the paper"), ("real", "Real size"))
SLACK = 3.0                     # points a page may be larger than the paper and still be the same size (A4 is 595.28)

_kept = {}                      # the printer and the paper chosen last, while the program runs
_running = set()                # operations at work: nobody else holds them


def place(w, h, paper, margins, how="shrink"):
    """(scale, x, y) of a page of W x H on PAPER (width, height) with MARGINS (top, right, bottom, left) where a
    printer cannot print; all in points. A page that is as large as the paper is printed as it is: its own
    margins are in it."""
    pw, ph = paper
    top, right, bottom, left = margins
    if how == "real" or (how == "shrink" and w <= pw + SLACK and h <= ph + SLACK):
        return 1.0, (pw - w) / 2.0, (ph - h) / 2.0
    room_w, room_h = max(1.0, pw - left - right), max(1.0, ph - top - bottom)
    scale = min(room_w / w, room_h / h)
    return scale, left + (room_w - w * scale) / 2.0, top + (room_h - h * scale) / 2.0


def lies_across(w, h, paper):
    """Does a page of W x H suit the PAPER (as it is fed) better when that is turned?"""
    return w != h and paper[0] != paper[1] and (w > h) != (paper[0] > paper[1])


def words(error):
    """What went wrong, for the person."""
    if isinstance(error, MemoryError):
        return "There is not enough memory for this page."
    return getattr(error, "message", None) or str(error) or "The printer gave no reason."


def _sent(op):                    # (Print to File: which file, as its place is easily missed in the dialog)
    """What is said when all pages are away."""
    settings = op.get_print_settings()
    if settings is not None and settings.get_printer() == GLib.dgettext("gtk30", "Print to File"):
        try:
            path = GLib.filename_from_uri(settings.get("output-uri") or "")[0]
        except GLib.Error:
            return "Printed to a file"
        return "“%s” is in %s" % (os.path.basename(path), os.path.basename(os.path.dirname(path)) or "/")
    return "Sent to the printer"


def stop(op, error=None):
    """End OP before its last page; ERROR is said when it was not the person who wanted it."""
    op.kite_stopped = True
    op.kite_error = getattr(op, "kite_error", None) or error
    op.cancel()


class _Progress:
    """After two seconds: a notification that it is being printed, with Cancel. A window of its own took the
    keyboard from whoever was typing on, and a space pressed its Cancel."""

    def __init__(self, op, app, title):
        self.op, self.app, self.title = op, app, title
        self.timer, self.name = 0, "print-%d" % id(op)
        self.up = False
        if app is not None:
            op.connect("status-changed", self.begin)        # (from the press on Print: a long text is laid out first)
            op.connect("done", self.done)

    def begin(self, op):
        if not self.timer and not self.up and op.get_status() not in (Gtk.PrintStatus.INITIAL, Gtk.PrintStatus.FINISHED,
                                                                     Gtk.PrintStatus.FINISHED_ABORTED):
            self.timer = GLib.timeout_add(2000, self.show)

    def show(self):
        self.timer = 0
        if self.app.lookup_action("print-cancel") is None:
            action = Gio.SimpleAction.new("print-cancel", GLib.VariantType.new("s"))
            action.connect("activate", lambda _a, name: _cancel(name.get_string()))
            self.app.add_action(action)
        note = Gio.Notification.new("Printing “%s”" % self.title)
        pages = self.op.get_n_pages_to_print()
        note.set_body("%d pages are on their way." % pages if pages > 1 else "Its pages are on their way.")
        note.set_icon(Gio.ThemedIcon.new("printer-symbolic"))
        note.add_button_with_target("Cancel", "app.print-cancel", GLib.Variant("s", self.name))
        self.app.send_notification(self.name, note)
        self.up = True
        return False

    def done(self, *_):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.up:
            self.app.withdraw_notification(self.name)
            self.up = False


def _cancel(name):
    for op in list(_running):
        if "print-%d" % id(op) == name:
            stop(op)


def _tell(app, title, text):
    """An app without a place of its own for it: a notification."""
    if app is not None:
        note = Gio.Notification.new("“%s”" % title)
        note.set_body(GLib.markup_escape_text(text))      # (a body is markup, a file's name is not)
        note.set_icon(Gio.ThemedIcon.new("printer-symbolic"))
        app.send_notification("printed", note)


# What belongs to one document, not to the printer: 20 copies of the last one are not wanted of the next.
ONCE = ("n-copies", "print-pages", "page-ranges", "page-set", "reverse")


def run(window, name, make, export=None, said=None, ended=None, again=None):
    """Ask for the printer and print what MAKE() lays out; returns at once.

    EXPORT       write a PDF there instead, without a dialog (the tests)
    SAID(words)  told when all pages were sent
    ENDED(error) called once whatever happened; None when it went well or was cancelled
    AGAIN        (settings, page setup) of the dialog that its Preview button closed: it comes back as it was

    A page that cannot be drawn: stop(op, error)."""
    title = name or "Untitled"
    parent = window if isinstance(window, Gtk.Window) else None
    app = parent.get_application() if parent is not None else None
    op = make()
    op.set_job_name(title)
    op.set_allow_async(True)
    if export:
        op.set_export_filename(export)
    else:
        _Progress(op, app, title)
        op.set_embed_page_setup(True)
        settings, setup = again or (_kept.get("settings") or Gtk.PrintSettings(), _kept.get("setup"))
        for key in () if again else ONCE:
            settings.unset(key)
        # "Print to File" is offered beside the document: never under the name of the PDF that is being printed
        settings.set("output-basename", "%s (printed)" % (os.path.splitext(title)[0].replace("/", "-") or "Pages"))
        settings.unset("output-uri")
        op.set_print_settings(settings)
        if setup:
            op.set_default_page_setup(setup)
        op.connect("preview", _preview, title, make, lambda: back())
    _running.add(op)
    if app is not None:
        app.hold()                      # a window that is closed meanwhile does not take the pages with it

    def done(_op, result):
        if op not in _running:
            return
        _running.discard(op)
        error = getattr(op, "kite_error", None)
        if error is None and result == Gtk.PrintOperationResult.ERROR:
            error = RuntimeError("")
            try:
                op.get_error()
            except GLib.Error as e:
                error = e
        if error is None and result == Gtk.PrintOperationResult.APPLY and not export:
            _kept["settings"], _kept["setup"] = op.get_print_settings(), op.get_default_page_setup()
            if not getattr(op, "kite_shown", False):
                said(_sent(op)) if said is not None else _tell(app, title, _sent(op))
        if error is None and getattr(op, "kite_shown", False):
            return                              # the dialog comes back: back()
        GLib.idle_add(after, error)

    def back():
        """The pages are shown: the dialog is there again, behind them, with all that was chosen."""
        if getattr(op, "kite_error", None) is not None:
            return
        if parent is not None and not parent.get_visible():
            after(None)
            return
        run(window, name, make, said=said, ended=ended, again=(op.get_print_settings(), op.get_default_page_setup()))
        if app is not None:
            app.release()

    def after(error):
        if error is not None and not export:
            import kiteui
            kiteui.message(parent if parent is not None and parent.get_visible() else None,
                           "Could not print “%s”" % title, words(error), error=True)
        if ended is not None:
            ended(error)
        if app is not None:
            app.release()
        return False

    op.connect("done", done)
    try:
        op.run(Gtk.PrintOperationAction.EXPORT if export else Gtk.PrintOperationAction.PRINT_DIALOG, parent)
        name_columns()
    except GLib.Error as e:
        op.kite_error = e
        done(op, Gtk.PrintOperationResult.ERROR)


def name_columns():
    """The dialog's list of printers has a narrow first column with a picture, whose heading has no words for a screen
    reader."""
    inside = [w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.Dialog) and w.get_visible()]
    while inside:
        widget = inside.pop()
        if isinstance(widget, Gtk.TreeView) and widget.get_n_columns() > 1 and not widget.get_column(0).get_title():
            widget.get_column(0).get_button().get_accessible().set_name("Printer’s picture")
        if isinstance(widget, Gtk.Container):
            widget.forall(inside.append)
    return False


# ------------------------------------------------------- the Preview button --
def preview_name(title):
    """The file's name is what its window is called: never the same as the document's own window. At most 255 bytes."""
    name = (os.path.splitext(title)[0].replace("/", "-").strip(". ") or "Pages")[:58]
    return name + " (print preview).pdf"


def _preview(op, showing, context, _parent, title, make, back):
    """The same pages as a PDF, shown by KiteOS's Preview (GTK would start evince); it prints them too. They lie
    in the session's own folder, in memory, and go with the sign-out, or an hour later at the next preview."""
    op.kite_shown = True
    context.set_cairo_context(cairo.Context(cairo.PDFSurface(None, 72, 72)), 72, 72)      # GTK ends the program without one
    top = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    for old in glob.glob(os.path.join(top, "kite-print-*")):
        try:
            if time.time() - os.path.getmtime(old) > 3600:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass
    again = make()
    again.set_print_settings(op.get_print_settings())
    again.set_default_page_setup(op.get_default_page_setup())

    def go():
        try:
            path = os.path.join(tempfile.mkdtemp(prefix="kite-print-", dir=top), preview_name(title))
        except OSError as e:
            shown(e, None)
            return False
        run(None, title, lambda: again, export=path, ended=lambda error: shown(error, path))
        return False

    def shown(error, path):
        import kiteui
        back()                                  # first: the pages come over it
        if error is None:
            try:
                viewer = Gio.DesktopAppInfo.new("kite-preview.desktop")
                if viewer is None:
                    raise OSError("KiteOS Preview is not installed.")
                viewer.launch([Gio.File.new_for_path(path)], kiteui.launch_context())
                return
            except (GLib.Error, OSError) as e:
                error = e
        kiteui.message(None, "Could not show “%s”" % title, words(error), error=True)

    GLib.idle_add(go)
    GLib.idle_add(lambda: (showing.end_preview(), False)[-1])
    return True


# ---------------------------------------------- pages with sizes of their own --
class _Worker:
    """One thread for one print: what a page needs (an open PDF, a font) stays ready for the next."""

    def __init__(self):
        self.jobs = queue.Queue()
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        while True:
            job = self.jobs.get()
            if job is None:
                return
            draw, then = job
            error = None
            try:
                draw()
            except Exception as e:              # noqa: BLE001 - said by run()
                error = e
            GLib.idle_add(then, error, priority=GLib.PRIORITY_DEFAULT)


def pages(window, name, sizes, draw, current=0, how="shrink", options=(), ready=None, export=None, said=None,
          ended=None, tab="Pages"):
    """Print pages of SIZES [(width, height) in points], turned to suit the paper.

    DRAW(cr, n, chosen)   page N, from (0, 0), in points; on a thread of its own
    READY(n)              before it, on the main loop: take a copy of what may change meanwhile
    CURRENT               the page in view, for "Current Page"
    HOW                   the size chosen at first (SIZES)
    OPTIONS               [(key, words, on)]: tick boxes of the dialog's own tab; DRAW finds them in CHOSEN"""
    chosen = {"size": how, "turn": True}
    chosen.update((key, on) for key, _words, on in options)

    def make():
        op = Gtk.PrintOperation()
        op.set_unit(Gtk.Unit.POINTS)
        op.set_use_full_page(True)
        op.set_n_pages(max(1, len(sizes)))
        if 0 <= current < len(sizes):
            op.set_current_page(current)
        worker = _Worker()

        def turn(_op, _context, n, setup):
            if not chosen["turn"]:
                return
            size = setup.get_paper_size()
            across = lies_across(*sizes[n], (size.get_width(Gtk.Unit.POINTS), size.get_height(Gtk.Unit.POINTS)))
            setup.set_orientation(Gtk.PageOrientation.LANDSCAPE if across else Gtk.PageOrientation.PORTRAIT)

        def page(_op, context, n):
            if getattr(op, "kite_stopped", False):
                return                          # GTK asks for one more page and then takes the paper away
            cr, setup, (w, h) = context.get_cairo_context(), context.get_page_setup(), sizes[n]
            margins = [getattr(setup, "get_%s_margin" % side)(Gtk.Unit.POINTS) for side in ("top", "right", "bottom", "left")]
            scale, x, y = place(w, h, (context.get_width(), context.get_height()), margins, chosen["size"])

            def go():
                cr.save()
                cr.translate(x, y)
                cr.scale(scale, scale)
                cr.rectangle(0, 0, w, h)
                cr.clip()
                draw(cr, n, chosen)
                cr.restore()

            def drawn(error):
                if error is not None:
                    stop(op, error)
                op.draw_page_finish()                   # stopped or not: GTK waits for it
                return False
            try:
                if ready is not None:
                    ready(n)
            except Exception as e:              # noqa: BLE001 - said by run()
                stop(op, e)
                return
            op.set_defer_drawing()
            worker.jobs.put((go, drawn))

        op.connect("request-page-setup", turn)
        op.connect("draw-page", page)
        op.connect("done", lambda *_: worker.jobs.put(None))
        op.set_custom_tab_label(tab)
        op.connect("create-custom-widget", lambda _op: choices(
            chosen, [("turn", "Turn pages to suit the paper", True)] + list(options), sizes=True))
        return op

    run(window, name, make, export=export, said=said, ended=ended)


def choices(chosen, options, sizes=False):
    """The dialog's own tab (create-custom-widget): OPTIONS [(key, words, _)] as tick boxes and, with SIZES, how
    large a page is printed; CHOSEN has what is ticked at any moment."""
    import kiteui
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.set_border_width(12)
    if sizes:
        box.pack_start(kiteui.section_label("Size"), False, False, 0)
        first = None
        for key, text in SIZES:
            button = Gtk.RadioButton.new_with_label_from_widget(first, text)
            first = first or button
            button.set_active(chosen["size"] == key)
            button.connect("toggled", lambda b, key=key: b.get_active() and chosen.update(size=key))
            box.pack_start(button, False, False, 0)
    for key, text, _on in options:
        button = Gtk.CheckButton(label=text)
        button.set_active(chosen[key])
        button.connect("toggled", lambda b, key=key: chosen.update({key: b.get_active()}))
        box.pack_start(button, False, False, 0)
    box.show_all()
    return box
