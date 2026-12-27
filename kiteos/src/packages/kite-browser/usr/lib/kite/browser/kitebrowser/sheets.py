"""What comes up from the foot: the menu, Shields, and a page's questions.

A question always names the site that asks, in our own words, and "no" is as
easy as "yes": closing a sheet in any way is a no.
"""
import shutil
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from kitemobile import metrics  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # noqa: E402

from . import DESKTOP, FOR_PAGES, address, engine, filters, signin, vault, webapps  # noqa: E402

add_class = kiteui.add_class
TOO_SOON = 0.6


def _host(tab):
    """Who is speaking: the page that is there, not the one that was asked for."""
    url = tab.there or tab.url
    host, place = address.host_of(url), address.place_of(url)
    return address.shown_host(host) + place[len(host):] if host else "This page"


def other_program():
    """How another program is started from here: it may come to the front, lives in a scope of its own (in ours it would be
    paused and ended with the browser), and gets nothing of what is meant for pages."""
    try:
        import kitemedia  # noqa: F401          (says where the shell's modules are)
        from kiteshell import appscope
        context = appscope.launch_context()
    except ImportError:
        context = Gdk.Display.get_default().get_app_launch_context()
    for name in FOR_PAGES:
        context.unsetenv(name)
    context.setenv("XDG_CURRENT_DESKTOP", DESKTOP)
    return context


def open_file(window, path):
    """With the app for it; an archive in Files, which unpacks it; and where there is none, the way to App Centre: as Files does."""
    from kitemedia import launch
    from kitefiles import archive
    launch._context = lambda _window: other_program()
    kind = launch.type_of(path)
    if Gio.AppInfo.get_default_for_type(kind, False) is None and archive.is_archive(path, kind):
        files = Gio.DesktopAppInfo.new("kite-files.desktop")
        if files is not None:
            return launch.start(files, [path], window)
    return launch.open_files([path], window, kind)


def _ask(window, title, text, yes, no, answer, extra=None, danger=False):
    """Yes or no; ANSWER(bool, extra's state) exactly once."""
    over, opened = [], time.monotonic()

    def end(value):
        if not over:
            over.append(True)
            answer(value)
    sheet = km.Sheet(window, title, text=text, close_button=False, on_closed=lambda _why: end(False))
    if extra is not None:
        sheet.add(extra)
    row = Gtk.Box(spacing=metrics.GAP, homogeneous=True)

    def press(value):
        # A page can ask at the very moment one is about to tap: a yes needs time to have been read.
        if value and time.monotonic() - opened < TOO_SOON:
            return
        end(value)
        sheet.close()
    row.pack_start(km.BigButton(no, lambda: press(False), kind="plain"), True, True, 0)
    row.pack_start(km.BigButton(yes, lambda: press(True), kind="danger" if danger else "main"), True, True, 0)
    sheet.set_foot(row)
    return sheet.open()


# --- the menu -----------------------------------------------------------------------------
def menu(browse):
    tab, app, window = browse.tab, browse.app, browse.window_
    page = tab.view is not None and not tab.trouble
    sheet = km.Sheet(window, tab.title or "Browser")
    quick, across = Gtk.Grid(column_homogeneous=True), 4 if metrics.text_scale() <= metrics.CUT_SCALE else 2
    marked = app.store.is_bookmarked(tab.url) if tab.url else False

    def button(icon, words, act, on=True):
        b = add_class(Gtk.Button(), "kb-quick")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.HAIR)
        box.pack_start(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR), False, False, 0)
        box.pack_start(km.Label(words, "km-t-hint", xalign=0.5), False, False, 0)
        b.add(box)
        b.set_sensitive(on)
        km.set_name(b, words)

        def press(*_):
            sheet.close()
            GLib.idle_add(lambda: act() and False)
        b.connect("clicked", press)
        b.set_hexpand(True)
        n = len(quick.get_children())
        quick.attach(b, n % across, n // across, 1, 1)

    def mark():
        if marked:
            app.store.unbookmark(tab.url)
            window.snack("Bookmark removed", undo=lambda: app.store.bookmark(tab.url, tab.title))
        else:
            app.store.bookmark(tab.url, tab.title)
            window.snack("Bookmarked", action="Show", on_action=app.show_bookmarks)
    button("go-next-symbolic", "Forward", tab.forward, bool(page and tab.view.can_go_forward()))
    button("starred-symbolic" if marked else "non-starred-symbolic", "Bookmarked" if marked else "Bookmark", mark,
           bool(tab.url) and not tab.private or marked)
    button("emblem-shared-symbolic", "Share", lambda: share(browse, tab.url, tab.title), bool(tab.url))
    button("document-save-symbolic", "Downloads", app.show_downloads)
    sheet.add(quick)

    def row(icon, words, act, on=True, second=None, value=None):
        def go():
            sheet.close()
            GLib.idle_add(lambda: act() and False)
        r = km.Row(words, second, icon=icon, on_activate=go, chevron=False, value=value)
        r.set_sensitive(on)
        return r
    sheet.add(km.Card(row("tab-new-symbolic", "New tab", lambda: app.new_tab("")),
                      row("private-browsing-symbolic", "New private tab", lambda: app.new_tab("", private=True))))
    if page:
        desktop = km.Switch(tab.desktop)
        desktop.connect("notify::active", lambda s, _p: (sheet.close(), tab.set_desktop(s.get_active())))
        zoom = round(100 * (tab.kept("zoom", 1.0) or 1))
        sheet.add(km.Card(
            row("edit-find-symbolic", "Find in page", browse.start_find),
            row("kite-text-symbolic", "Reader view", browse.read),
            row("kite-text-size-symbolic", "Zoom", lambda: zoom_sheet(browse), value="%d %%" % zoom),
            km.Row("Desktop site", icon="computer-symbolic", control=desktop),
            row("document-print-symbolic", "Print", browse.print),
            row("system-software-install-symbolic", "Install as an app", lambda: app.add_web_app(browse, tab), not tab.private and not tab.app)))
    sheet.add(km.Card(row("user-bookmarks-symbolic", "Bookmarks", app.show_bookmarks),
                      row("document-open-recent-symbolic", "History", app.show_history),
                      row("preferences-system-symbolic", "Settings", app.show_settings)))
    sheet.open()


def zoom_sheet(browse):
    tab = browse.tab
    sheet = km.Sheet(browse.window_, "Zoom on %s" % _host(tab))
    now = round(100 * (tab.kept("zoom", 1.0) or 1))
    row = Gtk.Box(spacing=metrics.GAP, halign=Gtk.Align.CENTER)
    words = km.Label("%d %%" % now, "km-t-head", xalign=0.5)
    words.set_size_request(2 * metrics.VAST, -1)
    state = [now]
    steps = [50, 67, 75, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300]

    def change(direction):
        near = [s for s in steps if (s > state[0] if direction > 0 else s < state[0])]
        if near:
            state[0] = near[0] if direction > 0 else near[-1]
            words.set_text("%d %%" % state[0])
            tab.set_zoom(state[0] / 100)
    row.pack_start(km.IconButton("zoom-out-symbolic", "Smaller", lambda: change(-1), size=metrics.ICON), False, False, 0)
    row.pack_start(words, False, False, 0)
    row.pack_start(km.IconButton("zoom-in-symbolic", "Larger", lambda: change(1), size=metrics.ICON), False, False, 0)
    sheet.add(row)
    sheet.open()


# --- Shields ----------------------------------------------------------------------------------
def shields(browse):
    tab, app = browse.tab, browse.app
    host, site = _host(tab), tab.site
    if tab.shields:
        text = "%d ads, trackers and other things blocked on this page" % tab.blocked_count if tab.blocked_count else "Nothing to block on this page so far"
        if not app.filters.main:
            text = "The lists of ads and trackers are not ready: they are let through for now"
    else:
        text = "Ads and trackers are let through on this site"
    sheet = km.Sheet(browse.window_, address.shown_host(site) or host, text=text)
    up = km.Switch(tab.shields)

    def switched(control, _spec):
        sheet.close()
        if tab.site == site:                    # the page can go elsewhere under the open sheet: this was said of SITE
            tab.set_shields(control.get_active())
    up.connect("notify::active", switched)
    place = address.place_of(tab.there or tab.url)
    connection = {True: ("channel-secure-symbolic", "The connection is secure", "Nobody in between can read or change what you see"),
                  False: ("channel-insecure-symbolic", "The connection is not secure", "Others on this network could read or change this page"),
                  None: ("network-wired-symbolic", "On your own network", None)}[tab.secure]
    card = km.Card(km.Row("Shields", "Block ads, trackers and what follows you", icon="security-high-symbolic", control=up),
                   km.Row(connection[1], connection[2], icon=connection[0]))
    if tab.blocked:
        card.add_row(km.Row("What was blocked", icon="view-list-symbolic", value=str(tab.blocked_count),
                            on_activate=lambda: (sheet.close(), GLib.idle_add(lambda: blocked(browse) and False))))
    sheet.add(card)
    if not tab.private:
        forget = km.Switch(bool(tab.store.site(site, "forget", False)))
        forget.connect("notify::active", lambda s, _p: tab.store.set_site(site, "forget", True if s.get_active() else None))
        rows = [] if tab.app else [km.Row("Forget this site when I close it", _what_goes(site), icon="edit-clear-symbolic", control=forget, lines=4)]
        for what, words, icon in (("camera", "Camera", "camera-photo-symbolic"), ("microphone", "Microphone", "audio-input-microphone-symbolic"),
                                  ("place", "Location", "mark-location-symbolic"), ("notifications", "Notifications", "preferences-system-notifications-symbolic")):
            known = tab.store.site(place, what)
            if known is not None:
                allowed = km.Switch(known)
                allowed.connect("notify::active", lambda s, _p, w=what: tab.store.set_site(place, w, s.get_active()))
                rows.append(km.Row(words, "Allowed" if known else "Not allowed", icon=icon, control=allowed))
        if rows:
            sheet.add(km.Card(*rows))
    sheet.open()


def _what_goes(site):
    apps = webapps.with_the_browser(site, engine.site_of)
    return "Cookies, sign-in and everything it has stored" + (". Signs out the web app, too: %s" % ", ".join(apps) if apps else "")


def blocked(browse):
    counts = {}
    for url in browse.tab.blocked:
        name = filters.describe(url)
        counts[name] = counts.get(name, 0) + 1
    sheet = km.Sheet(browse.window_, "Blocked on this page")
    sheet.add(km.Card(*(km.Row(name, value=str(n)) for name, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:60])))
    sheet.open()


# --- a page's questions --------------------------------------------------------------------------
QUESTIONS = {
    "place": ("know where you are", "mark-location-symbolic"), "notifications": ("send you notifications", "preferences-system-notifications-symbolic"),
    "camera": ("use the camera", "camera-photo-symbolic"), "microphone": ("use the microphone", "audio-input-microphone-symbolic"),
    "camera and microphone": ("use the camera and the microphone", "camera-video-symbolic"), "screen": ("see your screen", "screen-shared-symbolic"),
    "clipboard": ("read what you have copied", "edit-copy-symbolic"),
    "other site's data": ("know you by what it has stored", "security-low-symbolic")}


def permission(window, tab, what, answer, asker=None):
    """ASKER: when it is not the page itself but a frame of another site in it."""
    words, _icon = QUESTIONS[what]
    always = None
    row = None
    if not tab.private and what not in ("screen", "clipboard", "other site's data"):
        always = km.Switch(what == "notifications")
        row = km.Card(km.Row("Remember for this site", control=always))
    _ask(window, "%s wants to %s" % (asker or _host(tab), words), "It is a part of the page %s." % _host(tab) if asker else None, "Allow", "Don't allow",
         lambda yes: answer(yes, always is not None and always.get_active()), extra=row)


def dialog(window, tab, request):
    """alert(), confirm(), prompt() of a page. Its words stand under a line that says whose they are."""
    kind, text = request.get_dialog_type(), address.safe_text(request.get_message() or "")[:2000]
    title = "%s says" % _host(tab)
    kinds = WebKit2.ScriptDialogType

    if kind == kinds.ALERT:
        sheet = km.Sheet(window, title, text=text, close_button=False, on_closed=lambda _w: request.close())
        sheet.set_foot(km.BigButton("OK", sheet.close))
        sheet.open()
    elif kind == kinds.PROMPT:
        field = km.Field("Answer", address.safe_text(request.prompt_get_default_text() or ""))

        def answered(yes):
            request.prompt_set_text(field.get_text() if yes else None)
            request.close()
        _ask(window, title, text, "OK", "Cancel", answered, extra=field)
    else:
        leaving = kind == kinds.BEFORE_UNLOAD_CONFIRM

        def chosen(yes):
            request.confirm_set_confirmed(yes)
            request.close()
        _ask(window, "Leave this page?" if leaving else title, "What you have entered may be lost." if leaving else text,
             "Leave" if leaving else "OK", "Stay" if leaving else "Cancel", chosen)


def password(browse, tab, request):
    window = browse.window_
    host = address.shown_host(request.get_host() or "")
    whole = "%s:%d" % (host, request.get_port()) if request.get_port() not in (0, 80, 443) else host
    if request.get_scheme() in (WebKit2.AuthenticationScheme.CLIENT_CERTIFICATE_REQUESTED, WebKit2.AuthenticationScheme.CLIENT_CERTIFICATE_PIN_REQUESTED,
                                WebKit2.AuthenticationScheme.SERVER_TRUST_EVALUATION_REQUESTED):
        request.cancel()
        window.snack("%s asks for a certificate, which this browser has none of" % whole)
        return
    name, secret = km.Field("Name"), km.Field("Password", purpose="password")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=metrics.GAP)
    box.pack_start(name, False, False, 0)
    box.pack_start(secret, False, False, 0)
    if (request.get_host() or "").lower() not in (address.host_of(tab.there), address.host_of(tab.view.get_uri() if tab.view else "")):
        request.cancel()                        # a picture or frame of another site asking: nobody could tell whom they answer
        return
    text = "The name or password was not right. " if request.is_retry() else ""
    if (tab.view.get_uri() or "").startswith("http:"):
        text += "The connection is not secure: others could read the password."

    keeper = browse.app.keeper
    place = _place_of_box(tab, request)         # where passwords may be used, else None

    def answered(yes):
        if yes:
            given = name.get_text(), secret.get_text()
            if place and given[1] and not tab.private:
                # (WebKit says so once the server has taken it: the same question as after a form)
                request.connect("authenticated", lambda *_: keeper.signed_in(browse, signin.Attempt(place, "login", *given, None)))
            request.authenticate(WebKit2.Credential.new(*given, WebKit2.CredentialPersistence.FOR_SESSION))
        else:
            request.cancel()
    sheet = _ask(window, "Sign in to %s" % whole, text or None, "Sign in", "Cancel", answered, extra=box)
    # the page goes on by itself: whom would this still answer? (not in the signal: our own Cancel sends it, too)
    request.connect("cancelled", lambda *_: GLib.idle_add(lambda: None if sheet.closed else sheet.close()))
    if place and keeper.vault.exists():
        keeper.vault.open(lambda state: state == vault.OPEN and not sheet.closed and _saved_for_box(browse, place, box, sheet, name, secret))


def _place_of_box(tab, request):
    """Whose box this is, as saved passwords know it: host and port, over https with a good certificate. A page can have a part
    from another port of its host, which is another server: that one gets nothing."""
    uri, host = tab.view.get_uri() or "", (request.get_host() or "").lower()
    asks = address.place_of("https://%s:%d/" % ("[%s]" % host.strip("[]") if ":" in host else host, request.get_port() or 443))
    if not uri.startswith("https:") or request.is_for_proxy() or request.get_scheme() not in (WebKit2.AuthenticationScheme.HTTP_BASIC, WebKit2.AuthenticationScheme.HTTP_DIGEST) \
            or address.host_of(uri) in tab.engine.passed or not asks or asks != address.place_of(uri):
        return None
    return asks


def _saved_for_box(browse, place, box, sheet, name, secret):
    """What is saved for this very host, over the fields: a tap puts it into them, and nothing is sent before "Sign in"."""
    keeper = browse.app.keeper
    found = [login for login, exact in keeper.vault.for_place(place, engine.site_of) if exact][:5]
    if not found:
        return

    def put(login):
        def go():
            name.entry.set_text(login["name"])
            secret.entry.set_text(login["secret"])
        keeper.gate.ask(browse.window_, go) if keeper.pin_first else go()
    card = km.Card(*(km.Row(address.safe_text(login["name"]) or "No name", "Saved for this site", icon="dialog-password-symbolic", chevron=False, lines=1,
                            on_activate=lambda e=login: put(e)) for login in found))
    box.pack_start(card, False, False, 0)
    box.reorder_child(card, 0)
    card.show_all()
    sheet.fit()


def options(window, menu):
    """A <select> of the page as a list."""
    sheet = km.Sheet(window, "Choose")
    picked = []
    card, cards = None, []
    for n in range(min(menu.get_n_items(), 1000)):
        item = menu.get_item(n)
        words = address.safe_text(item.get_label() or "")
        if item.is_group_label():
            sheet.add(km.Section(words))
            card = None
            continue
        if card is None:
            card = km.Card()
            cards.append(card)
            sheet.add(card)

        def pick(index=n):
            picked.append(index)
            menu.activate_item(index)
            sheet.close()
        row = km.Row(words, on_activate=pick, chevron=False)
        if item.is_selected():
            add_class(row, "km-chosen")
        row.set_sensitive(item.is_enabled())
        card.add_row(row)
    sheet.on_closed = lambda _why: None if picked else menu.close()
    sheet.open()
    return True


COLOURS = ("#000000", "#5c6880", "#ffffff", "#c42b1c", "#dc5733", "#ee9127", "#fbc448", "#45bf74", "#128577", "#27b9a4", "#3f97e6", "#2c5cd0",
           "#5340d2", "#8c49ce", "#e36fa9", "#7a4b2a")


def colour(window, request):
    sheet = km.Sheet(window, "Choose a colour", on_closed=lambda _why: request.finish())
    grid = Gtk.Grid(column_spacing=metrics.GAP, row_spacing=metrics.GAP, halign=Gtk.Align.CENTER)
    for n, name in enumerate(COLOURS):
        button = add_class(Gtk.Button(), "kb-colour")
        css = Gtk.CssProvider()
        css.load_from_data(("* { background: %s; }" % name).encode())
        button.get_style_context().add_provider(css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 20)
        km.set_name(button, name)

        def pick(_button, value=name):
            rgba = Gdk.RGBA()
            rgba.parse(value)
            request.set_rgba(rgba)
            sheet.close()
        button.connect("clicked", pick)
        grid.attach(button, n % 4, n // 4, 1, 1)
    sheet.add(grid)
    sheet.open()
    return True


def pick_file(window, title, answer, accept="Choose", multiple=False, only=None):
    """The kit's own chooser. ANSWER(list of paths), empty when it was put away."""
    chooser = km.FileChooser(title=title, transient_for=window, action=Gtk.FileChooserAction.OPEN, accept_label=accept, cancel_label="Cancel")
    chooser.set_select_multiple(multiple)
    if only is not None:
        chooser.add_filter(only)
        chooser.set_filter(only)

    def answered(c, response):
        paths = list(c.get_filenames() or []) if response in (Gtk.ResponseType.ACCEPT, Gtk.ResponseType.OK) else []
        c.hide()
        answer(paths)
        GLib.idle_add(lambda: c.destroy() and False)
    chooser.connect("response", answered)
    chooser.show()


def media():
    """KiteOS's own Camera and photos (kitemedia), or None."""
    try:
        from kitemedia import pick
        return pick
    except ImportError:
        return None


def files(browse, request, capture=False):
    """A page wants files: the person picks them, the page gets those and learns no path. Where a picture or a film will
    do, one can be taken now, or be chosen by looking at it. CAPTURE: the page wants it from the camera (the web's
    `capture`): that comes first, and is still a question."""
    window, app = browse.window_, browse.app
    many, kinds = request.get_select_multiple(), [k.lower() for k in request.get_mime_types() or []]
    done = []

    def hand_over(paths):
        if not done:
            done.append(True)
            app.on_errand(False)
            request.select_files(paths) if paths else request.cancel()

    def answer(paths):
        """A page is told no more than another app: of a photo that says where it was taken, only what the person wants."""
        try:
            from kitemedia import share
        except ImportError:
            return hand_over(paths)
        return share.ask_place(window, paths, hand_over, lambda: hand_over([])) if paths else hand_over([])

    def from_files():
        pick_file(window, "Choose files" if many else "Choose a file", answer, multiple=many,
                  only=request.get_mime_types_filter() if kinds else None)
    still, film = (any(k.startswith(kind) for k in kinds) for kind in ("image/", "video/"))
    pick = media() if still or film else None
    app.on_errand(True)                         # (the page waits for this: Camera in front is not leaving the browser)
    if pick is None:
        return from_files()

    def camera():
        context = other_program()
        env = {**dict.fromkeys(FOR_PAGES), "XDG_CURRENT_DESKTOP": DESKTOP}
        info = Gio.DesktopAppInfo.new("kite-camera.desktop") if shutil.which(pick.CAMERA) else None
        if info is not None:
            env["XDG_ACTIVATION_TOKEN"] = context.get_startup_notify_id(info, [])
        if not pick.camera(answer, video=film, still=still, env=env):
            answer([])
            window.snack("Camera did not start")
    chosen = []

    def go(act):
        def tapped():
            chosen.append(True)
            act()
        return tapped
    take = ("camera-photo-symbolic", "Take a photo" if not film else "Record a video" if not still else "Take a photo or video", go(camera))
    look = ("image-x-generic-symbolic", "Choose from photos", go(lambda: pick.photos(window, answer, many))) if still else None
    rest = ("folder-symbolic", "Choose from files", go(from_files))
    sheet = km.ActionSheet(window, "Add a photo" if still and not film else "Add a video" if not still else "Add a photo or video",
                           [a for a in (take, look, rest) if a], text="%s asks for the camera." % _host(browse.tab) if capture else None)
    before = sheet.on_closed

    def closed(why):
        if before:
            before(why)
        GLib.timeout_add(400, lambda: not chosen and answer([]) and False)      # (what was tapped comes a moment later)
    sheet.on_closed = closed
    return sheet.open()


def hangs(window, tab, over):
    def answered(yes):
        over()
        if yes and tab.view is not None:
            tab.view.terminate_web_process()
            _stopped(tab)
    return _ask(window, "This page does not answer", "%s has been busy for a while. You can wait, or stop it." % _host(tab), "Stop it", "Wait", answered, danger=True)


def _stopped(tab):
    tab.trouble = ("stopped", {"uri": tab.url, "why": "stopped by hand"})
    tab.on("changed")


def sure_certificate(window, tab, host):
    asked = address.host_of(tab.trouble[1]["uri"])
    _ask(window, "Open %s all the same?" % host, "Only do this for a device or site of your own. It counts until the browser is closed.",
         "Open", "Cancel", lambda yes: yes and tab.accept_insecure(asked), danger=True)


def sure_fraud(window, tab, host):
    asked = address.host_of(tab.trouble[1]["uri"])
    _ask(window, "Open %s all the same?" % host, "Do not enter a password, a code or a card number there. It counts until the browser is closed.",
         "Open", "Cancel", lambda yes: yes and tab.accept_fraud(asked), danger=True)


def other_app(window, tab, scheme, uri):
    app = Gio.AppInfo.get_default_for_uri_scheme(scheme)
    if app is None:
        window.snack("No app on this phone opens %s: links" % address.safe_text(scheme)[:20])
        return
    _ask(window, "Open %s?" % app.get_name(), "%s wants to open: %s" % (_host(tab), address.safe_text(uri)[:200]), "Open", "Cancel",
         lambda yes: yes and app.launch_uris([uri], other_program()))


def field_held(browse, tab):
    """A finger that stays on a text field: WebKit's own small menu, at a size one can hit."""
    def edit(command):
        def go():
            if tab.view is not None:
                if command == "Paste" and tab.ime is not None:
                    tab.ime.written()
                tab.view.execute_editing_command(command)
        return go
    can_paste = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_is_text_available()
    km.ActionSheet(browse.window_, "Text", [
        ("edit-paste-symbolic", "Paste", edit("Paste"), None if can_paste else "off"),
        ("edit-select-all-symbolic", "Select all", edit("SelectAll")),
        ("edit-copy-symbolic", "Copy", edit("Copy")), ("edit-cut-symbolic", "Cut", edit("Cut"))]).open()


# --- a link or picture held -------------------------------------------------------------------------
def held(browse, tab, facts):
    app, window = browse.app, browse.window_
    if facts["word"]:
        word, block = address.safe_text(facts["word"]), facts["block"] or facts["word"]
        km.ActionSheet(window, word, [
            ("edit-copy-symbolic", "Copy this word", lambda: copy(window, facts["word"])),
            ("format-text-plaintext-symbolic", "Copy the whole paragraph", lambda: copy(window, block)),
            ("edit-find-symbolic", "Search for it", lambda: app.new_tab(app.search_address().replace("%s", address.up.quote_plus(facts["word"])),
                                                                        tab.private, opener=tab))], text=address.safe_text(block)[:140]).open()
        return
    link = address.cleaned(facts["link"]) if facts["link"] else None
    picture = facts["image"] or facts["media"]
    actions = []
    web = link and link.startswith(("http://", "https://"))
    if web:
        actions += [("tab-new-symbolic", "Open in a new tab", lambda: app.new_tab(link, tab.private, opener=tab, front=False)),
                    ("private-browsing-symbolic", "Open in a private tab", lambda: app.new_tab(link, True)),
                    ("edit-copy-symbolic", "Copy the link", lambda: copy(window, link)),
                    ("emblem-shared-symbolic", "Share the link", lambda: share(browse, link, facts["words"] or "")),
                    ("folder-download-symbolic", "Save what it leads to", lambda: tab.save(link))]
    if picture and picture.startswith(("http://", "https://", "data:", "blob:")):
        if actions:
            actions.append(None)
        words = "picture" if facts["image"] else "film or sound"
        actions += [("image-x-generic-symbolic", "Open the %s in a new tab" % words, lambda: app.new_tab(picture, tab.private, opener=tab))
                    if picture.startswith("http") else None,
                    ("document-save-symbolic", "Save the %s" % words, lambda: tab.save(picture))]
    actions = [a for n, a in enumerate(actions) if a or (n and n < len(actions) - 1 and actions[n - 1])]
    if actions:
        title = address.safe_text(facts["words"] or "").strip()[:80] if web else ""
        _before, site, after = address.shown(link, engine.site_of(link)) if web else ("", "", "")
        km.ActionSheet(window, title or site or "Picture", actions, text=(_before + site + after)[:160] if web else None).open()


def copy(window, text, words="Copied"):
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    clipboard.set_text(text, -1)
    clipboard.store()
    window.snack(words)


def share_words(browse, words):
    """Words chosen on a page, or a link: to KiteOS's share sheet, as every app of KiteOS shares."""
    from kitemedia import share as sharing
    sharing.text(browse.window_, words.strip()[:20000])


def share(browse, url, title):
    url, title = address.cleaned(url), address.safe_text(title or "").strip()[:300]
    share_words(browse, "%s\n%s" % (title, url) if title and title != url else url)
