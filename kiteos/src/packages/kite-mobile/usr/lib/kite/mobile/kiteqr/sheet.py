"""What a code is, and what can be done with it: a sheet over the camera or a photo. Every way on is a button with its name."""
import os
import tempfile

from gi.repository import Gdk, Gtk

import kitemobile as km

from . import words as w

ICONS = {"link": "globe-symbolic", "wifi": "network-wireless-signal-excellent-symbolic", "person": "contact-new-symbolic", "call": "call-start-symbolic",
         "text": "chat-message-new-symbolic", "mail": "mail-send-symbolic", "pay": "qr-code-symbolic", "key": "dialog-password-symbolic",
         "words": "edit-copy-symbolic"}
NOT_THERE = {"old": "This phone does not join networks with WEP: anybody can break into them.",
             "company": "This network asks for a user name. Join it in Settings, Network."}


def start(command):
    from kitecalls import ui
    ui.start(command)


def show(window, raw, told=None):
    """TOLD(words): a line at the foot of the window, for what happens after the sheet has gone. -> the sheet"""
    code, told = w.parse(raw), told or getattr(window, "snack", None) or (lambda _words: None)
    sheet = km.Sheet(window, "Words in a code" if code.kind == "words" else code.title, text=code.second or None)

    def copy(what, words):
        def do():
            board = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
            board.set_text(what, -1)
            board.store()
            sheet.close()
            told(words)
        return do

    value = code.raw if code.kind == "words" else ""
    if value:
        sheet.add(km.Label(w.seen(value, 2000), use="body", lines=14))
    if code.rows:
        card = km.Card()
        for what, said in code.rows:
            card.add_row(km.Row(said, what, lines=6))
        if code.kind == "wifi" and code.password:
            card.add_row(km.Row("Copy the password", on_activate=lambda: copy(code.password, "Password copied")(), chevron=False))
        sheet.add(card)
    note = {"pay": "KiteOS pays nobody. Scan it with your bank's app, and look there who gets the money.",
            "link": "Not protected on the way: others in the same network can read along." if code.kind == "link" and code.plain else ""}.get(code.kind) or \
        (NOT_THERE.get(code.security) if code.kind == "wifi" else "")
    if note:
        sheet.add(km.Label(note, use="second", lines=4))

    def then(work):
        return lambda: (sheet.close(), work())
    main = {
        "link": ("Open", then(lambda: start(["xdg-open", code.address]))) if code.kind == "link" else None,
        "wifi": ("Join", then(lambda: join(window, code, told))) if code.kind == "wifi" and code.security not in NOT_THERE else None,
        "person": ("Add to contacts", then(lambda: add(code, told))) if code.kind == "person" else None,
        "call": ("Open in Phone", then(lambda: start(["kite-calls", "tel:" + code.number]))) if code.kind == "call" else None,
        "text": ("Open in Messages", then(lambda: start(["kite-messages", "--to", code.number, "--text", code.words]))) if code.kind == "text" else None,
    }.get(code.kind)
    copied = {"link": ("Copy", lambda: code.address, "Address copied"), "call": ("Copy", lambda: code.number, "Number copied"), "mail": ("Copy", lambda: code.address, "Address copied"),
              "words": ("Copy", lambda: code.raw, "Copied"), "key": ("Copy", lambda: code.raw, "Copied"),
              "text": ("Copy", lambda: code.words, "Words copied")}.get(code.kind)
    buttons = []
    if copied and copied[1]():
        buttons.append(km.BigButton(copied[0], copy(copied[1](), copied[2]), kind="plain" if main else "main"))
    if main:
        buttons.append(km.BigButton(*main))
    if buttons:
        from kitemobile.sheet import _buttons
        sheet.set_foot(_buttons(*buttons) if len(buttons) == 2 else buttons[0])
    sheet.open()
    return sheet


def join(window, code, told):
    from . import wifi

    def said(words, over):
        if over is False:
            km.message(window, "Not connected", words)
        else:
            told(words)
    wifi.join(code, said)


def add(code, told):
    """Contacts shows who it is before it adds anybody."""
    folder = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir(), "kite")
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        path = os.path.join(folder, "from-a-code.vcf")
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8", newline="") as f:
            f.write(code.card)
    except OSError:
        told("Not saved: the phone's storage may be full")
        return
    start(["kite-contacts", path])
