# kite-qt-style: KiteOS's look for Qt apps

Packaged as `kite-qt-style` by `scripts/build-qt-style.sh [OUT_DIR]` (run as
root on Debian 13, as build.sh's container does). One source, built for Qt 6
and for Qt 5; only Qt's public API is used, so a plug-in goes on working with
later updates of the same major version. The package depends on no Qt: a
plug-in is only ever read by a Qt that an app brought.

| Part | File | What it does |
|---|---|---|
| style | `src/kitestyle.cpp`, `src/kitelook.cpp` | draws every control to kite-ui.css's measures, on top of Qt's Fusion style (what is not drawn here is Fusion's, in KiteOS's colours) |
| icon engine | `src/kiteicon.cpp` | draws SVG icons with librsvg, as GTK does: KiteOS's filters and clips, one-colour icons in the text's colour |
| icon names | `icons.py` | the theme `KiteOS-Qt`: links from the names Qt apps ask for (`document-save`) to the one-colour icons KiteOS has (`document-save-symbolic`), which GTK finds by itself and Qt does not |

## How an app gets it

`kite-session` sets `QT_STYLE_OVERRIDE=kite`. An app that picks a style of its
own (Telegram, KeePassXC's own themes) keeps it. Title bars are the
compositor's (`kite-decor` 0.5.35), file dialogs GTK's (the platform theme
`gtk3`, from `qt6-gtk-platformtheme`, which `kite-storage` adds with a Qt app).

## Colours

`kite-accent` writes `~/.config/kite/qt-colours.conf` (page, surface, raised,
text, accent, on_accent, contrast, fonts at the chosen text size, icon theme)
whenever the accent or the mode changes, and the shell has it written again
(`kite-accent --qt`) for the text size, a font or high contrast. The style makes the app's palette from it and watches the file, so
running apps follow. Everything is drawn from the palette a widget has: an app
with colours of its own stays readable.

Qt 6's GTK platform theme gives kinds of widgets (text fields, lists ...)
palettes of its own, with the window's grey for fields; they are recognised by
the colours of the palette it starts the app with, and taken away
(`KiteStyle::kinds`). A palette an app sets is never touched.

## Battery

Nothing runs while idle: one inotify watch per app. A busy progress bar draws
30 pictures a second while it can be seen (8 in Battery saver), none when it
cannot. No hover or press animations.

## Things to know

- Of two plug-ins for the same files Qt takes the one its folder lists first,
  which is chance. The icon engine therefore lies in `/usr/lib/kite/qt6`
  (`qt5`), which the style puts before Qt's own folders.
- Pop-ups have an opaque line round them: a see-through one at a window's edge
  picks up what is behind while kite-animate fades it in.
- `PM_DefaultFrameWidth` is 2 so a list's square corners stay inside its
  frame's round ones.
- Look at a change with `tests/toolkits` (a window of every control, for Qt 5,
  Qt 6, GTK 3, GTK 4 and KiteOS's own look).
