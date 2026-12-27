"""Settings > Passwords: the list, one of them after the PIN, the way in from another browser and the way out."""
import os
import stat
import time

import gi

gi.require_version("Gtk", "3.0")
import kitedate  # noqa: E402
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from kitemobile import metrics  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

from . import address, csvfile, downloads, engine, keeper, pages, sheets, vault  # noqa: E402

add_class = kiteui.add_class
AT_ONCE = 60                    # rows made at a time: a page of 200 takes half a second on a laptop
HIDDEN = "\u2022" * 10
BEFORE_IMPORT = ("Chrome, Brave, Edge, Firefox, Bitwarden and Safari can write their passwords to a CSV file: look for “Export passwords” in "
                 "their settings. Bring that file to this phone and choose it here.")


def _when(at):
    day = pages._day(at)
    return day.lower() if day in ("Today", "Yesterday") else day


def _site(login):
    return engine.site_of(login["host"].partition(":")[0])


class Passwords(pages.Rows):
    def __init__(self, browse):
        self.keeper = browse.app.keeper
        self.found, self.card = [], None
        super().__init__("Passwords", browse, "Search passwords", (km.IconButton("view-more-symbolic", "More", self._more, side="end"),))
        self.scroller.get_vadjustment().connect("value-changed", self._further)

    # --- the list --------------------------------------------------------------------------
    def fill_rows(self):
        """Read anew each time: the passwords are forgotten whenever the browser is left."""
        self.keeper.vault.open(self._opened)

    def _opened(self, state):
        if self.column is None or self.in_destruction():
            return
        self.clear()
        self.found, self.card = [], None
        if state == vault.LOCKED:
            return self.set_state("empty", "The passwords are shut", "They are shut with the PIN or password this phone had when they were last open.",
                                  icon="system-lock-screen-symbolic", button=("Open them", lambda: self.keeper.unlock(self.browse.window_, self.fill_rows)))
        if state != vault.OPEN:
            again = state in (vault.LOST, vault.DAMAGED)
            return self.set_state("failed", "The passwords cannot be opened", keeper.WHY.get(state, ""),
                                  button=("Start with none", self._anew) if again else ("Try again", self._again))
        words = self.query.casefold().split()
        logins = [e for e in self.keeper.vault.logins()
                  if all(w in (e["host"] + " " + keeper.shown_place(e["host"]) + " " + e["name"]).casefold() for w in words)]
        site = {e["host"]: _site(e) for e in logins}
        self.found = sorted(logins, key=lambda e: (site[e["host"]], e["host"], e["name"].casefold()))
        if not words:
            offer, first = km.Switch(self.keeper.offers), km.Switch(self.keeper.pin_first)
            offer.connect("notify::active", lambda s, _p: self.app.store.set("offer passwords", s.get_active()))
            first.connect("notify::active", self._pin_first)
            never = self.keeper.vault.never()
            card = km.Card(km.Row("Offer to save passwords", control=offer), km.Row("PIN before filling in", control=first))
            if never:
                card.add_row(km.Row("Never asked about", value=str(len(never)), on_activate=lambda: self.browse.window_.push(Never(self))))
            self.add(card)
        if self.found:
            self.set_state("ready")
            self.card = km.Card()
            self.add(km.Section("%d password%s" % (len(self.found), "" if len(self.found) == 1 else "s")), self.card)
            if not words:
                self.add(km.Label("They are on this phone only. “Save all to a file”, under the three dots, makes a copy.", "km-t-second", lines=3))
            self._more_rows()
        elif words:
            self.set_state("empty", "Nothing found", "", icon="dialog-password-symbolic")
        else:
            self.set_state("ready")
            self.add(km.Section("Saved"), km.Card(km.Row("No passwords yet", "After you have signed in on a site, the browser offers to save it.",
                                                        icon="dialog-password-symbolic"),
                                                 km.Row("Bring in from another browser", icon="document-import-symbolic", on_activate=self.bring_in)))
        for child in self.column.get_children():
            child.show_all()

    def _more_rows(self):
        made = len(self.card.get_children()) if self.card is not None else 0
        for login in self.found[made:made + AT_ONCE]:
            self.card.add_row(km.Row(keeper.shown_place(login["host"]), address.safe_text(login["name"]) or "No name", icon=km.Avatar(_site(login)), lines=1,
                                     on_activate=lambda i=login["id"]: self.open(i)))
        if self.card is not None:
            self.card.show_all()

    def _further(self, adj):
        if self.card is not None and len(self.card.get_children()) < len(self.found) and adj.get_value() > adj.get_upper() - 3 * adj.get_page_size():
            self._more_rows()

    def _again(self):
        self.keeper.vault.forget()
        self.fill_rows()

    def _anew(self):
        if km.confirm(self.browse.window_, "Start with no passwords?", "The files that cannot be opened stay on the phone, for somebody who can.",
                      ok="Start", danger=True):
            try:
                self.keeper.vault.start_anew()
            except OSError as why:
                self.browse.window_.snack("That did not work: %s" % why.strerror)
            self.fill_rows()

    def _pin_first(self, control, _spec):
        """On at once; off only with the PIN, or it would protect from nobody."""
        store = self.app.store
        if control.get_active():
            store.set("pin before filling", True)
        elif self.keeper.pin_first:
            self.keeper.gate.ask(self.browse.window_, lambda: store.set("pin before filling", False), fresh=True, otherwise=lambda: control.set_active(True))

    # --- one -------------------------------------------------------------------------------------
    def open(self, ident):
        window = self.browse.window_
        self.keeper.gate.ask(window, lambda: self.keeper.ready(window, lambda: self.keeper.vault.get(ident) and window.push(One(self, ident))))

    def _more(self):
        window = self.browse.window_
        some = None if self.keeper.vault.logins() else "off"
        km.ActionSheet(window, "Passwords", [
            ("list-add-symbolic", "Add a password", lambda: self.keeper.ready(window, lambda: window.push(Edit(self, None)))),
            ("document-import-symbolic", "Bring in from a file", self.bring_in),
            ("document-export-symbolic", "Save all to a file", self.take_out, some)]).open()

    # --- in --------------------------------------------------------------------------------------------
    def bring_in(self):
        window = self.browse.window_
        sheet = km.Sheet(window, "Bring in passwords", text=BEFORE_IMPORT)
        sheet.set_foot(km.BigButton("Choose the file", lambda: (sheet.close(), GLib.idle_add(lambda: self._pick() and False))))
        sheet.open()

    def _pick(self):
        sheets.pick_file(self.browse.window_, "Passwords file", lambda paths: paths and self.keeper.ready(self.browse.window_, lambda: self.read(paths[0])),
                         accept="Bring in")

    def read(self, path):
        window = self.browse.window_

        def work():
            with open(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as f:
                about = os.fstat(f.fileno())
                if not stat.S_ISREG(about.st_mode):
                    raise csvfile.NotThis("This is not a file.")
                return csvfile.read(f.read(csvfile.LARGEST + 1)), (about.st_dev, about.st_ino)

        def failed(why):
            km.message(window, "Nothing was brought in", str(why) if isinstance(why, csvfile.NotThis) else "The file cannot be read.")

        def done(result):
            (rows, left), which = result
            self.keeper.ready(window, lambda: self._take(path, which, rows, left))
        kiteui.run_async(work, done, failed)

    def _take(self, path, which, rows, left):
        window, keep = self.browse.window_, self.keeper.vault
        try:
            new, same, differ = keep.bring_in(rows)
            if differ and km.confirm(window, "%d are here with another password" % len(differ),
                                     "The same site and name, but the file has another password for it. Which ones count?", ok="The file’s", cancel="Those here"):
                keep.bring_in(differ, take_theirs=True)
                same, differ = same + len(differ), []
        except vault.Problem as why:
            return km.message(window, "Nothing was brought in", str(why))
        self.fill_rows()
        words = ["%d of them were here already." % same if same else "", "%d stay as they were here." % len(differ) if differ else "",
                 "%d belong to apps or have no web address, and were left out." % (left["app"] + left["address"]) if left["app"] + left["address"] else "",
                 "%d have no password." % left["empty"] if left["empty"] else "", "Cards and notes were left out." if left["other"] else "",
                 "%d could not be read: a line of the file is damaged, or the password is longer than 4,000 signs." % left["broken"] if left["broken"] else "",
                 "The file has a damaged end or a quotation mark in the wrong place: look whether all are here." if left["torn"] else "",
                 "Letters such as é or ñ may be wrong, the file does not say which ones it means: try such a password before you delete the file." if left["letters"] else "",
                 "%d had one-time codes, which are not kept here." % left["codes"] if left["codes"] else "",
                 "The file can be read by anybody who gets hold of it. Delete it %s, and wherever else it is."
                 % ("as soon as nothing is missing" if left["broken"] or left["torn"] or left["letters"] else "now")]
        sheet = km.Sheet(window, "%d password%s brought in" % (new, "" if new == 1 else "s"), text=" ".join(w for w in words if w), close_button=False)

        def delete():
            sheet.close()
            try:
                about = os.lstat(path)
                if (about.st_dev, about.st_ino) != which:
                    raise OSError(2, "another file has its name")
                os.unlink(path)                 # (not to the bin, where it would lie for weeks)
                window.snack("The file is deleted")
            except OSError as why:
                km.message(window, "The file is still there", "%s. Delete it in Files." % (why.strerror or "It cannot be deleted").capitalize())
        row = Gtk.Box(spacing=metrics.GAP, homogeneous=True)
        row.pack_start(km.BigButton("Keep it", sheet.close, kind="plain"), True, True, 0)
        row.pack_start(km.BigButton("Delete it", delete), True, True, 0)
        sheet.set_foot(row)
        return sheet.open()

    # --- out ------------------------------------------------------------------------------------------------
    def take_out(self):
        window = self.browse.window_
        if km.confirm(window, "Save all passwords to a file?", "Everybody who gets hold of the file can read every one of them, and so can other apps. "
                      "It can be brought in again here or in another browser, and is the way to a copy that is not on this phone. "
                      "Delete it as soon as it has done its work.", ok="Save", danger=True):
            self.keeper.gate.ask(window, lambda: self.keeper.ready(window, self._write), fresh=True)

    def _write(self):
        window = self.browse.window_
        path = downloads.free_path(downloads.folder(), "Passwords.csv")

        def delete():
            try:
                os.unlink(path)
                window.snack("The file is deleted")
            except OSError:
                window.snack("It is not there any more")
        try:
            csvfile.write(path, self.keeper.vault.logins())
            window.snack("%s is in Downloads" % os.path.basename(path), action="Delete it", on_action=delete)
        except OSError as why:
            window.snack("It could not be saved: %s" % why.strerror)


class Shown(km.Page):
    """A page with a password on it: gone when the browser is left, so that Task view and whoever finds the phone do not
    see it, and nothing is there without the PIN a second time."""

    def __init__(self, parent, title, **how):
        super().__init__(title, **how)
        self.list, self.keeper, self.window_ = parent, parent.keeper, parent.browse.window_
        self.keeper.pages.append(self)
        self.on_left = self._gone
        self.link = self.window_.connect("notify::is-active", lambda w, _p: None if w.is_active() else self.cover())

    def cover(self):
        """Another window is in front, or Task view, which shows this one small: at once, not after the seconds that
        count as leaving."""

    def _gone(self):
        if self.link:
            self.window_.disconnect(self.link)
            self.link = 0
        if self in self.keeper.pages:
            self.keeper.pages.remove(self)

    def leave(self):
        stack = self.window_.kite_phone.stack
        if self in stack.pages:
            self.window_.pop(self.list)
        self._gone()


class One(Shown):
    def __init__(self, parent, ident):
        login = parent.keeper.vault.get(ident)
        self.ident, self.seen = ident, False
        super().__init__(parent, keeper.shown_place(login["host"]), actions=(km.IconButton("document-edit-symbolic", "Edit", self._edit, side="end"),))
        self.fill_card()

    def login(self):
        return self.keeper.vault.get(self.ident)

    def fill_card(self):
        self.clear()
        login, window = self.login(), self.window_
        if login is None:
            return
        self.seen = False
        card = km.Card()
        if login["name"]:
            card.add_row(km.Row("Name", address.safe_text(login["name"]), chevron=False, lines=4,
                                control=km.IconButton("edit-copy-symbolic", "Copy the name", lambda: sheets.copy(window, login["name"]))))
        self.row = km.Row("Password", HIDDEN, chevron=False, lines=12,
                          control=km.IconButton("edit-copy-symbolic", "Copy the password", lambda: self._with_pin(lambda: self.keeper.copy(window, login["secret"]))))
        self.row.subtitle.get_accessible().set_name("Hidden")
        card.add_row(self.row)
        self.eye = km.Row("Show the password", icon="view-reveal-symbolic", on_activate=self._show, chevron=False)
        self.add(card, km.Card(self.eye, km.Row("Open the site", icon="globe-symbolic", chevron=False,
                                                on_activate=lambda: self.list.go("https://%s/" % login["host"]))))
        if login["note"]:
            self.add(km.Section("Note"), km.Card(km.Row(address.safe_text(login["note"]), chevron=False, lines=40)))
        if login.get("was"):
            self.add(km.Card(km.Row("The password before", "Kept in case the site did not take the new one", icon="edit-undo-symbolic", lines=2, chevron=False,
                                    on_activate=self._before)))
        self.add(km.Card(km.Row("Delete", icon="edit-delete-symbolic", destructive=True, chevron=False, on_activate=self._delete)),
                 km.Label("Saved: %s. Changed: %s." % (_when(login["made"]), _when(login["changed"])), "km-t-second", lines=2))

    def cover(self):
        if self.seen:
            self._turn()

    def _before(self):
        was = self.login()["was"]
        if len(was) == 1:
            return self._go_back(0)
        return km.choose(self.window_, "Which one before?", [(n, "In use until %s" % (kitedate.date(w["until"], year=False) + time.strftime(", %H:%M", time.localtime(w["until"]))))
                                                              for n, w in enumerate(was)], None, self._go_back)

    def _with_pin(self, act):
        """The PIN that opened this page counts for two minutes, however long it stays open."""
        self.keeper.gate.ask(self.window_, lambda: self.login() and self.keeper.ready(self.window_, act))

    def _go_back(self, which):
        def go():
            if self.keeper.kept(self.window_, lambda: self.keeper.vault.go_back(self.ident, which), "The one before is in use again"):
                self.fill_card()
        if km.confirm(self.window_, "Use the password before again?", "The two change places: the one now is kept as the one before.", ok="Use it"):
            self._with_pin(go)

    def _show(self):
        if self.seen:
            self._turn()
        else:
            self._with_pin(self._turn)

    def _turn(self):
        self.seen = not self.seen
        self.row.set_subtitle(self.login()["secret"] if self.seen else HIDDEN)
        self.row.subtitle.get_accessible().set_name(self.login()["secret"] if self.seen else "Hidden")
        style = self.row.subtitle.get_style_context()       # letters one can tell apart: l, 1, I; O, 0
        (style.add_class if self.seen else style.remove_class)("kb-secret")
        words, icon = ("Hide the password", "view-conceal-symbolic") if self.seen else ("Show the password", "view-reveal-symbolic")
        self.eye.title.set_text(words)
        km.set_name(self.eye, words)
        for image in self.eye.lead.get_children():
            image.set_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR)

    def _edit(self):
        self._with_pin(lambda: self.window_.push(Edit(self.list, self.ident, self.fill_card)))

    def _delete(self):
        window, keep, page = self.window_, self.keeper, self.list
        gone = []
        if not keep.kept(window, lambda: gone.append(keep.vault.remove(self.ident))):
            return

        def back():
            keep.ready(window, lambda: (keep.kept(window, lambda: keep.vault.put_back(gone[0])), page.fill_rows()))

        def final():
            """Undo is over: out of the older copy of the file, too."""
            def forget():
                try:
                    keep.vault.truly_gone()
                except vault.Problem:
                    pass
                if not any(w.is_active() for w in Gtk.Window.list_toplevels()):     # (the browser was left meanwhile)
                    keep.vault.forget()
            keep.ready(window, forget)
        window.pop(page)
        page.fill_rows()
        window.snack("Password for %s deleted" % keeper.shown_place(gone[0]["host"]), undo=back, on_final=final)


class Edit(Shown):
    """A password by hand: a new one, or IDENT's."""

    def __init__(self, parent, ident, done=None):
        login = parent.keeper.vault.get(ident) if ident else None
        self.ident, self.done = ident, done
        self.save = km.BigButton("Save", self._save)
        super().__init__(parent, keeper.shown_place(login["host"]) if login else "Add a password", foot=self.save)
        self.site = None if login else km.Field("Site", placeholder="example.org", purpose="url")
        self.name = km.Field("Name or mail address", login["name"] if login else "", purpose="email")
        self.secret = km.Field("Password", login["secret"] if login else "", purpose="password")
        self.note = km.Field("Note", login["note"].replace("\n", " ") if login else "", on_done=lambda _t: self._save())
        self.fields = [f for f in (self.site, self.name, self.secret, self.note) if f is not None]
        self.before = [f.get_text() for f in self.fields]
        strong = km.TextButton("Make a strong one", self._strong, kind="main")
        strong.set_halign(Gtk.Align.START)
        self.add(*[f for f in (self.site, self.name, self.secret) if f is not None], strong, self.note)
        for field in self.fields:
            field.entry.connect("changed", lambda *_: self._changed())
        self.on_back = self._back
        self.on_shown = lambda: [f.entry.select_region(0, 0) for f in self.fields]     # (GTK marks all of the first one)

    def cover(self):
        if self.secret.entry.get_visibility():
            self.secret.entry.emit("icon-press", Gtk.EntryIconPosition.SECONDARY, None)

    def _changed(self):
        quiet = [f.get_text() for f in self.fields] != self.before
        if quiet != self.quiet_back:
            self.quiet_back = quiet
            self.window_.back_changed()

    def _back(self):
        if self.quiet_back and not km.confirm(self.window_, "Leave without saving?", ok="Leave", danger=True):
            return True
        self.quiet_back = False
        return False

    def _strong(self):
        self.secret.entry.set_text(vault.strong())
        if not self.secret.entry.get_visibility():
            self.secret.entry.emit("icon-press", Gtk.EntryIconPosition.SECONDARY, None)      # (with its eye)

    def _save(self):
        name, secret, note = self.name.get_text().strip(), self.secret.get_text(), self.note.get_text()
        place = csvfile.place_from(self.site.get_text())[0] if self.site is not None else None
        if self.site is not None:
            self.site.set_problem("" if place else "An address such as example.org")
        self.secret.set_problem("" if secret else "What is the password?")
        if not secret or self.site is not None and not place:
            return
        keep = self.keeper.vault

        def act():
            if self.ident:
                old = keep.get(self.ident)
                what = {"name": name, "secret": secret}
                if old and note != old["note"].replace("\n", " "):          # (a note of several lines stays one until it is touched)
                    what["note"] = note
                keep.change(self.ident, **what)
            else:
                keep.add(place, name, secret, note)

        def go():
            if self.keeper.kept(self.window_, act, "Saved"):
                self.quiet_back = False
                self.window_.pop()
                self.list.fill_rows()
                if self.done:
                    self.done()
        self.keeper.ready(self.window_, go)


class Never(km.Page):
    """Sites that are not asked about."""

    def __init__(self, parent):
        super().__init__("Never asked about")
        self.list, self.keeper, self.window_ = parent, parent.keeper, parent.browse.window_
        self.fill_list()

    def fill_list(self):
        self.keeper.ready(self.window_, self._fill)

    def _fill(self):
        self.clear()
        never = self.keeper.vault.never()
        if not never:
            return self.set_state("empty", "No sites", "“Never here” in the question after a sign-in puts one on this list.", icon="dialog-password-symbolic")
        self.set_state("ready")
        return self.add(km.Card(*(km.Row(keeper.shown_place(place), chevron=False,
                                         control=km.IconButton("edit-delete-symbolic", "Ask about %s again" % keeper.shown_place(place), lambda p=place: self._remove(p)))
                                  for place in never)))

    def _remove(self, place):
        def put(on):
            self.keeper.ready(self.window_, lambda: (self.keeper.kept(self.window_, lambda: self.keeper.vault.set_never(place, on)), self._fill(), self.list.fill_rows()))
        put(False)
        self.window_.snack("%s is asked about again" % keeper.shown_place(place), undo=lambda: put(True))
