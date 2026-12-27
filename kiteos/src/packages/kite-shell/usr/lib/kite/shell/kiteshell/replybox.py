"""The field that answers a message from its notification: on the card
(kiteshell.notify) and in the list (kiteshell.clock). Part of kite-shell.

    box = replybox.make(note["reply"], "Anna", draft, on_send, on_cancel)
    box.entry.grab_focus()

Enter and the button send what is typed (ON_SEND(text)), Escape goes back
(ON_CANCEL()); an empty field sends nothing.
"""

LONGEST = 40                    # letters of the name in the field's hint


def hint_words(reply, title):
    """What the empty field says: the app's own words, else who is answered."""
    words = " ".join(((reply or {}).get("hint") or "").split())
    if words:
        return words
    title = " ".join((title or "").split())
    if len(title) > LONGEST:
        title = title[:LONGEST - 1].rstrip() + "…"
    return "Reply to %s" % title if title else "Reply"


def make(reply, title, text, on_send, on_cancel):
    from gi.repository import Gdk, Gtk

    box = Gtk.Box(spacing=6)
    box.get_style_context().add_class("kite-reply")
    entry = box.entry = Gtk.Entry(text=text or "", placeholder_text=hint_words(reply, title), width_chars=8)
    entry.get_accessible().set_name(hint_words(reply, title))
    send = Gtk.Button(can_focus=False, valign=Gtk.Align.CENTER, sensitive=bool((text or "").strip()))
    send.add(Gtk.Image.new_from_icon_name("document-send-symbolic", Gtk.IconSize.MENU))
    words = (reply or {}).get("send") or "Send"
    send.set_tooltip_text(words)
    send.get_accessible().set_name(words)
    send.get_style_context().add_class("send")

    def go(*_a):
        typed = entry.get_text().strip()
        if typed:
            on_send(typed)

    def key(_entry, event):
        if event.keyval == Gdk.KEY_Escape:
            on_cancel()
            return True
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            go()
            return True
        return False
    entry.connect("key-press-event", key)
    entry.connect("activate", go)               # an input method's Enter
    entry.connect("changed", lambda e: send.set_sensitive(bool(e.get_text().strip())))
    send.connect("clicked", go)
    box.pack_start(entry, True, True, 0)
    box.pack_start(send, False, False, 0)
    entry.set_position(-1)
    return box
