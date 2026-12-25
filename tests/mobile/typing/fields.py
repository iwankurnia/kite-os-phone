#!/usr/bin/python3
"""Two fields and a button in one toolkit, for typing_toolkits.py: fields.py gtk3 | gtk4 | qt6
The window fills the screen: the first field in the middle of y 100, the second at y 600 (where the keyboard comes), the
button at y 200. What is in the fields goes to $FIELDS_OUT after every change."""
import json
import os
import sys

OUT = os.environ["FIELDS_OUT"]
state = {"first": "", "second": "", "height": 0}


def say(**what):
    state.update(what)
    with open(OUT + ".new", "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(OUT + ".new", OUT)


def gtk3():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    window = Gtk.Window(title="Fields")
    window.set_decorated(False)
    window.maximize()
    fixed = Gtk.Fixed()
    scroller = Gtk.ScrolledWindow()
    scroller.add(fixed)
    window.add(scroller)
    fields = {}
    for name, y in (("first", 80), ("second", 580)):
        entry = fields[name] = Gtk.Entry()
        entry.set_size_request(300, 40)
        entry.connect("changed", lambda e, n=name: say(**{n: e.get_text()}))
        fixed.put(entry, 30, y)
    button = Gtk.Button(label="Elsewhere")
    button.set_size_request(300, 40)
    fixed.put(button, 30, 180)
    window.connect("size-allocate", lambda _w, a: say(height=a.height))
    window.show_all()
    button.grab_focus()
    Gtk.main()


def gtk4():
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk
    app = Gtk.Application(application_id="org.kiteos.Fields4")

    def activate(_app):
        window = Gtk.ApplicationWindow(application=app, title="Fields", decorated=False)
        window.maximize()
        fixed = Gtk.Fixed()
        window.set_child(Gtk.ScrolledWindow(child=fixed))       # else it cannot get lower than its lowest field
        for name, y in (("first", 80), ("second", 580)):
            entry = Gtk.Entry()
            entry.set_size_request(300, 40)
            entry.connect("changed", lambda e, n=name: say(**{n: e.get_text()}))
            fixed.put(entry, 30, y)
        button = Gtk.Button(label="Elsewhere")
        button.set_size_request(300, 40)
        fixed.put(button, 30, 180)
        window.present()
        button.grab_focus()
        GLib.timeout_add(200, lambda: say(height=window.get_height()) or True)
    app.connect("activate", activate)
    app.run([])


def qt6():
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication, QLineEdit, QPushButton, QWidget
    app = QApplication(sys.argv[:1])
    window = QWidget()
    window.setWindowTitle("Fields")
    for name, y in (("first", 80), ("second", 580)):
        entry = QLineEdit(window)
        entry.setGeometry(30, y, 300, 40)
        entry.textChanged.connect(lambda t, n=name: say(**{n: t}))
    button = QPushButton("Elsewhere", window)
    button.setGeometry(30, 180, 300, 40)
    window.showMaximized()
    button.setFocus()
    timer = QTimer(window)
    timer.timeout.connect(lambda: say(height=window.height()))
    timer.start(200)
    app.exec()


{"gtk3": gtk3, "gtk4": gtk4, "qt6": qt6}[sys.argv[1]]()
