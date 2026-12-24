#!/usr/bin/python3
"""Mock-ups of the KiteOS installer and first-start setup, drawn with the
real kiteui widgets off-screen (Gtk.OffscreenWindow: nothing appears on the
desktop) and saved as PNGs. Front end only, no back end.

  mock.py OUTDIR [--dark]
"""
import os
import sys

sys.path[:0] = ["/usr/lib/kite/ui", "/usr/lib/kite/shell"]
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango  # noqa: E402
import kiteui as ui  # noqa: E402
from kitelock import wallpaper, loginconf  # noqa: E402

W, H = 1366, 768
OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)

CSS = b"""
.kx-screen { background: transparent; }
.kx-card { background-color: alpha(@kite_surface, 0.97); border-radius: 12px;
           box-shadow: 0 16px 48px alpha(black, 0.28); border: 1px solid alpha(@theme_fg_color, 0.08); }
.kx-side { background-color: alpha(@kite_accent, 0.07); border-radius: 12px 0 0 12px; }
.kx-big-icon { color: @kite_accent; }
.kx-title { font-size: 26px; font-weight: 600; }
.kx-text { font-size: 14px; color: @kite_muted; }
.kx-step { font-size: 12px; color: @kite_muted; font-weight: 600; letter-spacing: 0.04em; }
.kx-dot { min-width: 8px; min-height: 8px; border-radius: 4px; background-color: alpha(@theme_fg_color, 0.18); }
.kx-dot.on { background-color: @kite_accent; min-width: 22px; }
.kx-bar { border-top: 1px solid @kite_line; }
.kx-big-btn { min-width: 120px; min-height: 36px; }
.kx-choice { padding: 14px 16px; border-radius: 8px; border: 1px solid @kite_line; background-color: @kite_surface; }
.kx-choice.on { border: 2px solid @kite_accent; background-color: @kite_accent_soft; padding: 13px 15px; }
.kx-choice-title { font-weight: 600; font-size: 14px; }
.kx-corner { color: white; font-size: 13px; }
.kx-corner-btn { color: white; background: alpha(black, 0.18); border-radius: 6px; padding: 6px 10px; border: none; box-shadow: none; }
.kx-disk-bar { border-radius: 6px; min-height: 34px; }
.kx-seg-win { background-color: #3a7bd5; color: white; border-radius: 6px 0 0 6px; }
.kx-seg-kite { background-color: @kite_accent; color: @kite_on_accent; border-radius: 0 6px 6px 0; }
.kx-seg-text { font-size: 12px; font-weight: 600; color: white; }
.kx-handle { background-color: white; min-width: 6px; border-radius: 3px; box-shadow: 0 0 0 1px alpha(black, 0.3); }
.kx-progress progress, .kx-progress trough { min-height: 6px; border-radius: 3px; }
.kx-steplist { font-size: 13px; }
.kx-done { color: @kite_accent; }
.kx-boot { background-color: #101418; }
.kx-boot-title { color: white; font-size: 22px; font-weight: 600; }
.kx-boot-item { color: #c9d1d9; font-size: 16px; padding: 10px 18px; border-radius: 6px; }
.kx-boot-item.on { background-color: @kite_accent; color: white; }
.kx-boot-hint { color: #8b949e; font-size: 13px; }
.kx-avatar { border-radius: 48px; background-color: @kite_accent_soft; min-width: 96px; min-height: 96px; }
.kx-pic { border-radius: 24px; min-width: 48px; min-height: 48px; }
.kx-pic.on { box-shadow: 0 0 0 3px @kite_accent; }
"""

ui.init("kite-installer-mock")
prov = Gtk.CssProvider()
prov.load_from_data(CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                         Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
BG = wallpaper.acrylic(loginconf.background() or "/usr/share/backgrounds/kite/aurora.jpg", W, H)

ICONS = Gtk.IconTheme.get_default()


def icon(names, size):
    for n in names:
        if ICONS.has_icon(n):
            return ui.icon_image(n, size)
    return ui.icon_image("image-missing", size)


def L(text, *cls, wrap=False, xalign=0.0):
    w = ui.label(text, *cls, wrap=wrap, xalign=xalign)
    if wrap:
        w.set_max_width_chars(48)
    return w


def choice(title, text, on=False, ic=None, extra=None):
    box = ui.add_class(Gtk.Box(spacing=14), "kx-choice", "on" if on else None)
    radio = Gtk.RadioButton.new_from_widget(Gtk.RadioButton())
    radio.set_active(on)
    radio.set_valign(Gtk.Align.START)
    box.pack_start(radio, False, False, 0)
    if ic:
        box.pack_start(icon(ic, 28), False, False, 0)
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
    col.pack_start(L(title, "kx-choice-title"), False, False, 0)
    if text:
        col.pack_start(L(text, "kx-text", wrap=True), False, False, 0)
    if extra is not None:
        extra.set_margin_top(8)
        col.pack_start(extra, False, False, 0)
    box.pack_start(col, True, True, 0)
    return box


def entry(text="", placeholder="", password=False, width=None):
    e = Gtk.Entry(text=text, placeholder_text=placeholder)
    e.set_hexpand(True)
    if password:
        e.set_visibility(False)
    if width:
        e.set_width_chars(width)
    return e


def field(caption, widget):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    box.pack_start(L(caption, "kite-row-title"), False, False, 0)
    box.pack_start(widget, False, False, 0)
    return box


def combo(items, active=0):
    c = Gtk.ComboBoxText()
    for i in items:
        c.append_text(i)
    c.set_active(active)
    return c


def card_rows(rows):
    card = ui.Card()
    for r in rows:
        card.add_row(r)
    return card


def screen(name, kind, step, steps, ic, title, text, body, primary="Next",
           back=True, skip=None, extra_left=None, corner=True):
    win = Gtk.OffscreenWindow()
    win.set_default_size(W, H)
    win.set_size_request(W, H)
    over = Gtk.Overlay()
    area = Gtk.DrawingArea()

    def draw(_w, cr):
        if BG is not None:
            cr.set_source_surface(BG, 0, 0)
            cr.paint()
        cr.set_source_rgba(0, 0, 0, 0.12)
        cr.paint()
    area.connect("draw", draw)
    over.add(area)

    card = ui.add_class(Gtk.Box(), "kx-card")
    card.set_size_request(1040, 600)
    card.set_halign(Gtk.Align.CENTER)
    card.set_valign(Gtk.Align.CENTER)

    side = ui.add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14), "kx-side")
    side.set_size_request(360, -1)
    side.set_hexpand(False)
    right_holder = None
    for m in ("top", "bottom", "start", "end"):
        getattr(side, "set_margin_" + m)(0)
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    inner.set_margin_start(36)
    inner.set_margin_end(32)
    inner.set_margin_top(36)
    inner.set_margin_bottom(32)
    inner.pack_start(L(kind.upper(), "kx-step"), False, False, 0)
    big = ui.add_class(icon(ic, 96), "kx-big-icon")
    big.set_halign(Gtk.Align.START)
    big.set_margin_top(48)
    inner.pack_start(big, False, False, 0)
    t = L(title, "kx-title", wrap=True)
    t.set_max_width_chars(15)
    inner.pack_start(t, False, False, 0)
    if text:
        tx = L(text, "kx-text", wrap=True)
        tx.set_max_width_chars(30)
        inner.pack_start(tx, False, False, 0)
    if steps:
        dots = Gtk.Box(spacing=6)
        for i in range(steps):
            dots.pack_start(ui.add_class(Gtk.Box(), "kx-dot", "on" if i == step else None), False, False, 0)
        dots.set_valign(Gtk.Align.END)
        inner.pack_end(dots, False, False, 0)
    side.pack_start(inner, True, True, 0)
    card.pack_start(side, False, False, 0)

    right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    right.set_hexpand(True)
    body.set_margin_start(36)
    body.set_margin_end(36)
    body.set_margin_top(36)
    body.set_margin_bottom(20)
    right.pack_start(body, True, True, 0)
    bar = ui.add_class(Gtk.Box(spacing=10), "kx-bar")
    bar.set_margin_start(24)
    bar.set_margin_end(24)
    bar.set_border_width(0)
    barin = Gtk.Box(spacing=10)
    barin.set_margin_top(16)
    barin.set_margin_bottom(18)
    if extra_left is not None:
        barin.pack_start(extra_left, False, False, 0)
    if primary:
        barin.pack_end(ui.add_class(ui.pill_button(primary, suggested=True), "kx-big-btn"), False, False, 0)
    if skip:
        barin.pack_end(ui.add_class(ui.pill_button(skip), "kx-big-btn"), False, False, 0)
    if back:
        barin.pack_end(ui.add_class(ui.pill_button("Back", flat=True), "kx-big-btn"), False, False, 0)
    bar.pack_start(barin, True, True, 0)
    if primary or back or skip or extra_left is not None:
        right.pack_end(bar, False, False, 0)
    card.pack_start(right, True, True, 0)
    over.add_overlay(card)

    if corner:
        lc = Gtk.Box(spacing=8)
        lc.set_halign(Gtk.Align.START)
        lc.set_valign(Gtk.Align.END)
        lc.set_margin_start(20)
        lc.set_margin_bottom(16)
        for ic2, tip in ((["preferences-desktop-accessibility-symbolic"], "Accessibility"),
                         (["input-keyboard-symbolic"], "Keyboard")):
            b = ui.add_class(Gtk.Button(), "kx-corner-btn")
            bx = Gtk.Box(spacing=6)
            bx.pack_start(ui.add_class(icon(ic2, 16), "kx-corner"), False, False, 0)
            bx.pack_start(L(tip, "kx-corner"), False, False, 0)
            b.add(bx)
            lc.pack_start(b, False, False, 0)
        over.add_overlay(lc)
        rc = Gtk.Box(spacing=8)
        rc.set_halign(Gtk.Align.END)
        rc.set_valign(Gtk.Align.END)
        rc.set_margin_end(20)
        rc.set_margin_bottom(16)
        for ic2, tip in ((["network-wireless-signal-excellent-symbolic"], None),
                         (["battery-level-80-symbolic", "battery-good-symbolic"], "82 %"),
                         (["system-shutdown-symbolic"], None)):
            b = ui.add_class(Gtk.Button(), "kx-corner-btn")
            bx = Gtk.Box(spacing=6)
            bx.pack_start(ui.add_class(icon(ic2, 16), "kx-corner"), False, False, 0)
            if tip:
                bx.pack_start(L(tip, "kx-corner"), False, False, 0)
            b.add(bx)
            rc.pack_start(b, False, False, 0)
        over.add_overlay(rc)

    win.add(over)
    win.show_all()
    shoot(win, name)


def shoot(win, name):
    for _ in range(40):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
    pb = win.get_pixbuf()
    pb.savev(os.path.join(OUT, name + ".png"), "png", [], [])
    win.destroy()
    print(name)


def vbox(*children, spacing=14):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    for c in children:
        b.pack_start(c, False, False, 0)
    return b


# ------------------------------------------------------------- boot menu --
def boot_menu():
    win = Gtk.OffscreenWindow()
    win.set_size_request(W, H)
    box = ui.add_class(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), "kx-boot")
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    col.set_halign(Gtk.Align.CENTER)
    col.set_valign(Gtk.Align.CENTER)
    col.set_size_request(560, -1)
    logo = icon(["kite-logo", "kiteos", "start-here-symbolic"], 64)
    logo.set_margin_bottom(8)
    col.pack_start(logo, False, False, 0)
    col.pack_start(L("KiteOS 2.8.0", "kx-boot-title", xalign=0.5), False, False, 12)
    for i, t in enumerate(("Try KiteOS", "Install KiteOS", "Try KiteOS (safe graphics)", "Utilities…")):
        it = ui.add_class(L(t, "kx-boot-item"), "on" if i == 0 else None)
        it.set_halign(Gtk.Align.FILL)
        col.pack_start(it, False, False, 0)
    col.pack_start(L("Starts “Try KiteOS” in 5 s.  ↑ ↓ to choose, Enter to start, E to edit.",
                     "kx-boot-hint", xalign=0.5), False, False, 18)
    box.pack_start(col, True, True, 0)
    win.add(box)
    win.show_all()
    shoot(win, "00-boot-menu")


boot_menu()

# ------------------------------------------------------------- installer --
INST = "Install KiteOS"
N = 6

screen("01-installer-welcome", INST, 0, N,
       ["kite-logo", "start-here-symbolic"], "Welcome to KiteOS",
       "This puts KiteOS on this computer. You set up your account, network and "
       "the rest when it starts for the first time.",
       vbox(field("Language for the installer", combo(["English (United Kingdom)"])),
            field("Keyboard layout", combo(["English (UK)"])),
            ui.banner("Want to look around first? Try KiteOS runs from the USB stick and "
                      "changes nothing on this computer.", button=ui.pill_button("Try KiteOS")),
            spacing=20),
       primary="Next", back=False)

disk_rows = card_rows([
    ui.Row("Samsung SSD 980 · 512 GB", "Windows 11 (412 GB, 196 GB free) · EFI · Recovery",
           icon="drive-harddisk-solidstate-symbolic"),
])
screen("02-installer-where", INST, 1, N,
       ["drive-harddisk-symbolic"], "Where should KiteOS go?",
       "Choose how to use the disk. Nothing is written until you press Install.",
       vbox(disk_rows,
            choice("Install alongside Windows 11", "Keep Windows. Choose which one starts each time "
                   "the computer turns on.", on=True, ic=["computer-symbolic"]),
            choice("Erase the disk and install KiteOS", "Removes Windows 11 and every file on this disk.",
                   ic=["edit-clear-all-symbolic", "user-trash-symbolic"]),
            choice("Choose a partition", "For people who know partitions: pick one to format for KiteOS.",
                   ic=["drive-multidisk-symbolic", "view-grid-symbolic"]),
            spacing=10))

# alongside: the slider
seg = Gtk.Box()
seg.set_size_request(-1, 44)
a = ui.add_class(Gtk.Box(), "kx-disk-bar", "kx-seg-win")
a.pack_start(L("  Windows 11 · 292 GB", "kx-seg-text"), False, False, 0)
b = ui.add_class(Gtk.Box(), "kx-disk-bar", "kx-seg-kite")
b.pack_start(L("  KiteOS · 120 GB", "kx-seg-text"), False, False, 0)
seg.pack_start(a, True, True, 0)
seg.pack_start(ui.add_class(Gtk.Box(), "kx-handle"), False, False, 0)
seg.pack_start(b, False, False, 0)
b.set_size_request(300, -1)
scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 20, 176, 1)
scale.set_value(120)
scale.set_draw_value(False)
screen("03-installer-alongside", INST, 1, N,
       ["drive-harddisk-symbolic"], "Share the disk",
       "Drag to choose how much room KiteOS gets. Windows keeps its files.",
       vbox(seg, scale,
            card_rows([ui.Row("KiteOS", "120 GB · at least 20 GB", icon="computer-symbolic"),
                       ui.Row("Windows 11", "292 GB · 216 GB in use", icon="computer-symbolic")]),
            ui.banner("Before you go on: back up anything important. Shrinking Windows is safe "
                      "on a healthy disk, but nothing is ever risk-free."),
            spacing=14))

screen("03b-installer-alongside-refused", INST, 1, N,
       ["drive-harddisk-symbolic"], "Windows can’t be shrunk yet",
       None,
       vbox(ui.banner("BitLocker is on for Windows 11. Turn it off in Windows (Settings > Privacy "
                      "& security > Device encryption), restart into Windows once, then start "
                      "the installer again.", kind="warning"),
            L("Other things that stop a shrink, each with its own message: Windows was put to "
              "sleep or hibernated instead of shut down, Fast startup left the disk in use, or "
              "the disk is too full.", "kx-text", wrap=True),
            choice("Erase the disk and install KiteOS", "Removes Windows 11 and every file on this disk.",
                   ic=["edit-clear-all-symbolic"]),
            spacing=16),
       primary=None)

pw = vbox(entry(placeholder="Passphrase", password=True, text="xxxxxxxxxxxx"),
          entry(placeholder="Passphrase again", password=True, text="xxxxxxxxxxxx"),
          L("Strong · keyboard: English (UK)", "kx-text"), spacing=8)
screen("04-installer-encrypt", INST, 2, N,
       ["channel-secure-symbolic", "security-high-symbolic"], "Encrypt KiteOS?",
       "With encryption, nobody can read your files without the passphrase, even with the "
       "disk taken out.",
       vbox(card_rows([ui.Row("Encrypt the system", "You type the passphrase every time the "
                              "computer starts.", icon="channel-secure-symbolic",
                              control=Gtk.Switch(active=True))]),
            pw,
            ui.banner("If you forget the passphrase, nothing on the disk can be recovered.",
                      kind="warning"),
            spacing=16))

screen("05-installer-ready", INST, 3, N,
       ["emblem-ok-symbolic", "object-select-symbolic"], "Ready to install",
       "Check this once more. After Install, the disk is changed.",
       vbox(card_rows([
           ui.Row("Samsung SSD 980 · 512 GB", "Windows 11 shrunk to 292 GB, KiteOS gets 120 GB",
                  icon="drive-harddisk-solidstate-symbolic"),
           ui.Row("Encrypted", "Passphrase at every start", icon="channel-secure-symbolic"),
           ui.Row("Start-up menu", "Choose KiteOS or Windows 11 when the computer starts",
                  icon="view-list-symbolic"),
           ui.Row("Then", "Your account, network and the rest at the first start",
                  icon="avatar-default-symbolic")]),
            spacing=14),
       primary="Install")

steps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
for st, done in (("Sharing the disk", True), ("Copying KiteOS", True),
                 ("Setting up encryption", True), ("Drivers for this computer", None),
                 ("Start-up menu", False), ("Finishing", False)):
    row = Gtk.Box(spacing=10)
    if done is True:
        row.pack_start(ui.add_class(icon(["emblem-ok-symbolic", "object-select-symbolic"], 16), "kx-done"),
                       False, False, 0)
    elif done is None:
        sp = Gtk.Spinner()
        sp.start()
        row.pack_start(sp, False, False, 0)
    else:
        row.pack_start(ui.add_class(icon(["radio-symbolic", "media-record-symbolic"], 16), "dim-label"),
                       False, False, 0)
    row.pack_start(L(st, "kx-steplist", "dim-label" if done is False else None), False, False, 0)
    steps.pack_start(row, False, False, 0)
pr = ui.add_class(Gtk.ProgressBar(), "kx-progress")
pr.set_fraction(0.64)
screen("06-installer-installing", INST, 4, N,
       ["folder-download-symbolic", "document-save-symbolic"], "Installing KiteOS",
       "About 6 minutes left. You can leave it: it restarts by itself only if you ask it to.",
       vbox(pr, L("Drivers for this computer: keeping what it uses", "kx-text"), steps,
            Gtk.CheckButton(label="Restart when it’s done"), spacing=14),
       primary=None, back=False)

screen("07-installer-done", INST, 5, N,
       ["emblem-ok-symbolic"], "KiteOS is installed",
       "Remove the USB stick when the screen goes dark. At the next start KiteOS asks "
       "for your language, network and account.",
       vbox(ui.empty_state("media-removable-symbolic", "Restart to continue",
                           "The log of this install is kept in /var/log/kite-installer.log."),
            spacing=14),
       primary="Restart", back=False, extra_left=ui.pill_button("Try KiteOS", flat=True))

# ----------------------------------------------------------------- setup --
SET = "Set up KiteOS"
S = 8

zones = card_rows([ui.Row("Indonesia", None, icon="mark-location-symbolic",
                          control=ui.icon_image("object-select-symbolic", 16)),
                   ui.Row("Singapore"), ui.Row("United Kingdom"), ui.Row("United States")])
screen("10-setup-region", SET, 0, S,
       ["preferences-desktop-locale-symbolic", "globe-symbolic", "emblem-web-symbolic"],
       "Is this the right country or region?",
       "It sets the time zone and how dates and numbers look.",
       vbox(ui.search_entry("Search countries"), zones,
            Gtk.Box(spacing=12),
            spacing=12))

screen("10b-setup-language", SET, 0, S,
       ["preferences-desktop-locale-symbolic"], "Language and formats",
       None,
       vbox(field("Language", combo(["English (United Kingdom)"])),
            field("Formats (dates, numbers, money)", combo(["Indonesia · 21/12/2026 · 1.234,56 · Rp"])),
            field("Time zone", combo(["Jakarta (GMT+7)"])),
            L("Change any of these later in Settings > Time & language.", "kx-text"),
            spacing=18))

kb = card_rows([ui.Row("English (UK)", None, icon="input-keyboard-symbolic",
                       control=ui.icon_image("object-select-symbolic", 16)),
                ui.Row("English (US)"), ui.Row("Indonesian")])
screen("11-setup-keyboard", SET, 1, S,
       ["input-keyboard-symbolic"], "Is this the right keyboard layout?",
       "Try a few keys in the box. You can add a second layout below.",
       vbox(kb, entry(placeholder="Type here to test the layout"),
            ui.pill_button("Add a second layout", icon="list-add-symbolic", flat=True),
            spacing=12))

wifi = card_rows([
    ui.Row("Rumah-5G", "Secured", icon="network-wireless-signal-excellent-symbolic",
           control=ui.pill_button("Connect", suggested=True)),
    ui.Row("Rumah", "Secured", icon="network-wireless-signal-good-symbolic"),
    ui.Row("Kopi Kenangan", "Open", icon="network-wireless-signal-ok-symbolic"),
    ui.Row("Hidden network", None, icon="network-wireless-hidden-symbolic", on_activate=lambda: 0)])
screen("12-setup-network", SET, 2, S,
       ["network-wireless-symbolic"], "Let’s connect you to a network",
       "With a network KiteOS gets the latest updates and the extras you choose.",
       vbox(wifi, spacing=12), skip="I don’t have internet")

pr2 = ui.add_class(Gtk.ProgressBar(), "kx-progress")
pr2.set_fraction(0.42)
screen("13-setup-updates", SET, 3, S,
       ["software-update-available-symbolic", "system-software-update-symbolic"],
       "Checking for updates",
       "KiteOS installs important fixes before you start. This may take a few minutes.",
       vbox(pr2, L("kite-shell 2.1.72 · kite-system 1.5.14 · 3 more", "kx-text"),
            card_rows([ui.Row("Restart needed?", "No: the desktop opens straight after setup.",
                              icon="emblem-ok-symbolic")]),
            spacing=14),
       primary=None, skip="Skip for now")

import glob
pics = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=8, min_children_per_line=8)
ui.add_class(pics, "kite-round-picker")
for i, f in enumerate([None] + sorted(glob.glob("/usr/share/kite/avatars/*.svg"))[:6]):
    child = ui.round_choice(ui.Avatar(52, f), 52)
    if i == 0:
        ui.add_class(child, "kite-chosen")
    pics.add(child)
cam = ui.round_button("camera-photo-symbolic", "Take a picture", flat=False)
pics.add(cam)
acct = Gtk.Grid(row_spacing=14, column_spacing=16, column_homogeneous=True)
acct.attach(field("Your name", entry("Sam Taylor")), 0, 0, 1, 1)
acct.attach(field("User name", entry("sam")), 1, 0, 1, 1)
acct.attach(field("Password", entry("xxxxxxxx", password=True)), 0, 1, 1, 1)
acct.attach(field("Password again", entry("xxxxxxxx", password=True)), 1, 1, 1, 1)
acct.attach(field("Computer name", entry("sam-laptop")), 0, 2, 1, 1)
acct.attach(field("Password hint (optional)", entry(placeholder="Shown after two wrong tries")), 1, 2, 1, 1)
screen("14-setup-account", SET, 4, S,
       ["avatar-default-symbolic", "system-users-symbolic"], "Who’s going to use this computer?",
       "This account can change settings and install apps. Add more people later in Settings.",
       vbox(pics, acct, spacing=18))

screen("15-setup-signin", SET, 5, S,
       ["camera-web-symbolic", "auth-face-symbolic"], "Sign in with your face?",
       "This computer has a face-recognition camera. Your password always works too.",
       vbox(card_rows([ui.Row("Face", "Look at the camera for a few seconds", icon="camera-web-symbolic",
                              control=ui.pill_button("Set up", suggested=True)),
                       ui.Row("Fingerprint", "No fingerprint reader found", icon="auth-fingerprint-symbolic")]),
            L("Use it for", "kite-section"),
            card_rows([ui.Row("Signing in", None, control=Gtk.Switch(active=True)),
                       ui.Row("Unlocking the screen", None, control=Gtk.Switch(active=True)),
                       ui.Row("Admin passwords", "Installing apps, changing system settings",
                              control=Gtk.Switch(active=False))]),
            spacing=12),
       skip="Later")

def extra(title, text, ic, on):
    return ui.Row(title, text, icon=ic, icon_size=28, control=Gtk.Switch(active=on))
screen("16-setup-extras", SET, 6, S,
       ["application-x-addon-symbolic", "system-software-install-symbolic"], "Add KiteOS extras?",
       "Ticked ones suit this computer. All of them can be added or removed later in App Centre.",
       vbox(card_rows([
           extra("Phone", "Your Android phone’s apps and notifications on KiteOS", "phone-symbolic", True),
           extra("Firewall", "Block incoming connections, per network", "security-high-symbolic", True),
           extra("Notes", "Notebooks for typing, touch and pen (pen found)", "accessories-text-editor-symbolic", True),
           extra("Wi-Fi channels", "All 5 GHz channels on this Intel Wi-Fi card", "network-wireless-symbolic", False)]),
            L("About 48 MB to download.", "kx-text"),
            spacing=12),
       skip="Skip")

ready = vbox(ui.add_class(Gtk.Spinner(active=True), "kx-big-spin"),
             L("Making your account", "kx-text", xalign=0.5),
             L("Installing Phone, Firewall and Notes", "kx-text", xalign=0.5), spacing=12)
ready.set_valign(Gtk.Align.CENTER)
ready.get_children()[0].set_size_request(48, 48)
screen("17-setup-ready", SET, 7, S,
       ["emblem-ok-symbolic"], "Getting things ready",
       "This takes a minute. Your desktop opens by itself.",
       ready, primary=None, back=False)
