"""KiteOS Settings on a phone: a list of pages, one page over it at a time.

    kite-settings [PAGE[/PART]]      battery, battery/sleep, apps/brave-browser ...

The laptop's Settings (kitesettings) stays what it is; its app.py hands over to
app.py here on a phone (kitemobile.active()). What a page knows and does is
kitesettings' own code wherever a laptop has the page too: desktop.py takes such
a page and gives it the phone's rows, words and forms. New here are the pages a
laptop has no use for (SIM card, pausing apps, sensors).

    app.py      the window: the list, the search, opening pages
    index.py    which pages there are, with names, symbols and search words
    host.py     what a page is, and the page of the kit it is shown in
    desktop.py  a page of the laptop's Settings on a phone
    forms.py    forms, long lists and questions with a time limit, as pages
    bus.py      D-Bus without waiting
    pages/      the pages, each imported when it is opened

docs/MOBILE-SYSTEM.md says more. Nothing runs while Settings is closed, and a
page listens to the phone only while it is the one on the screen."""
