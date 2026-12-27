"""Find anything in Machines (Ctrl+K, Docker Desktop's quick search): containers, projects, images, volumes,
networks, virtual machines, pages and settings. What there is is read once, when it opens."""
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers  # noqa: E402

SHOWN = 40
SETTINGS = (("Container engine", "engine podman docker"), ("Start containers at sign-in", "autostart restart login"),
            ("Memory and processors of new containers", "limits cpu ram"), ("Sign in to a registry", "login password docker hub ghcr"),
            ("A mirror for Docker Hub", "proxy registry"), ("Battery saver", "pause stop power"), ("Container storage", "disk space folder"),
            ("The docker command", "context cli compose vs code"))


def matches(entries, text):
    """The ENTRIES (title, kind, more words, go) with every word of TEXT; those whose title begins with it first."""
    words = text.lower().split()
    found = [e for e in entries if all(w in " ".join((e[0], e[1], e[2])).lower() for w in words)]
    return sorted(found, key=lambda e: (not e[0].lower().startswith(text.lower().strip()), text.lower().strip() not in e[0].lower()))


def read(ctx, go):
    """Everything there is, in a thread: [(title, kind, more words, callback, icon)]."""
    out = []
    try:
        client = ctx.containers()
        rows = [containers.container_row(c) for c in client.containers()]
        for r in rows:
            out.append((r["name"], "Container · " + r["state_words"].lower(), "%s %s" % (r["image"], r["short_id"]),
                        lambda i=r["id"]: go("containers", container=i), "kite-machines-container-symbolic"))
        for project in sorted({r["project"] for r in rows if r["project"]}):
            out.append((project, "Compose project", "", lambda p=project: go("containers", project=p), "kite-machines-container-symbolic"))
        for r in containers.image_rows(client.images()):
            if not r["dangling"]:
                out.append((r["title"], "Image", r["short_id"], lambda i=r["ref"]: go("images", image=i), "kite-machines-image-symbolic"))
        for r in containers.volume_rows(client.volumes()):
            out.append((r["title"], "Volume", r["name"], lambda n=r["name"]: go("volumes", volume=n), "kite-machines-volume-symbolic"))
        for r in containers.network_rows(client.networks()):
            out.append((r["name"], "Network", r["subnet"], lambda n=r["name"]: go("networks", network=n), "kite-machines-network-symbolic"))
    except Exception as e:                      # noqa: BLE001 (no engine: the rest is still found)
        print("kite-machines: search: %s" % e)
    try:
        for vm in ctx.vms().list():
            out.append((vm["name"], "Virtual machine", vm.get("os") or "", lambda n=vm["name"]: go("vms", vm=n), "kite-machines-vm-symbolic"))
    except Exception as e:                      # noqa: BLE001
        print("kite-machines: search: %s" % e)
    return out


def find_dialog(ctx, pages):
    dialog = Gtk.Dialog(transient_for=ctx.window, modal=True, destroy_with_parent=True)
    dialog.set_default_size(*kiteui.fit_to_screen(560, 460, ctx.window))
    area = dialog.get_content_area()
    area.set_border_width(0)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    for side in ("top", "bottom", "start", "end"):
        getattr(box, "set_margin_" + side)(16)
    entry = kiteui.search_entry("Find a container, image, volume, machine or setting")
    box.pack_start(entry, False, False, 0)
    card = kiteui.Card()
    note = kiteui.label("Reading what there is…", "kite-muted", wrap=True)
    box.pack_start(note, False, False, 0)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    kiteui.let_go(scroller).add(card)
    box.pack_start(scroller, True, True, 0)
    area.pack_start(box, True, True, 0)
    kiteui.dialog_look(dialog)
    dialog.get_action_area().set_no_show_all(True)      # no buttons: Escape closes, Enter goes
    dialog.get_action_area().hide()
    alive = {"on": True}

    def go(page, **kw):
        dialog.destroy()
        ctx.show_page(page, **kw)
    entries = [(title, "Page", "", lambda p=page: go(p), icon) for page, title, icon in pages]
    entries += [(title, "Setting", more, lambda: go("settings"), "preferences-system-symbolic") for title, more in SETTINGS]

    def show():
        text = entry.get_text()
        found = matches(entries, text)
        for child in card.get_children():
            child.destroy()
        for title, kind, _more, callback, icon in found[:SHOWN]:
            card.add_row(kiteui.Row(title, kind, icon=icon, icon_size=16, on_activate=callback))
        note.set_text("" if found else "Nothing has “%s” in its name." % text.strip())
        note.set_visible(not found)
        card.set_visible(bool(found))
        card.show_all()

    def key(_entry, event):
        rows = card.get_children()
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and rows:
            rows[0].on_activate()
            return True
        if event.keyval == Gdk.KEY_Down and rows:
            rows[0].grab_focus()
            return True
        return False

    def got(more):
        if alive["on"]:
            entries[:0] = more
            show()
    entry.connect("search-changed", lambda _e: show())
    entry.connect("key-press-event", key)
    dialog.connect("destroy", lambda _d: alive.update(on=False))
    dialog.connect("response", lambda d, _r: d.destroy())
    dialog.show_all()
    show()
    entry.grab_focus()
    ctx.run(lambda: read(ctx, go), got)
    return dialog
