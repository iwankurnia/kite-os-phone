# The phone kit: building a screen, and proving it

`kitemobile` (package `kite-mobile`, `/usr/lib/kite/mobile`) is what the phone's shell, its apps and every KiteOS app
are built with. Rules for how things look and behave: [PHONE-UX.md](PHONE-UX.md). Who moves what:
[MOTION-CONTRACT.md](MOTION-CONTRACT.md). Every widget with every state: `kite-mobile-gallery`, and its pictures in the
artifact of the workflow "Phone screens".

## A screen in twenty lines
```python
#!/usr/bin/python3
import sys
sys.path.insert(0, "/usr/lib/kite/mobile")
import kitemobile as km

class Timers(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Timers")
        self.set_tabs([("timers", "Timers"), ("done", "Done")],
                      {"timers": self.timers, "done": lambda: km.Page("Done").set_state("empty", "Nothing done yet")})
        self.set_fab("list-add-symbolic", "Add a timer", self.add_timer)

    def timers(self):
        page = km.Page("Timers", actions=[km.IconButton("view-more-symbolic", "More", self.more)])
        page.add(km.Section("Kitchen"),
                 km.Card(km.Row("Tea", "4 minutes", on_activate=self.tea), km.SwitchRow("Ring aloud", active=True)))
        return page

    def tea(self):
        page = km.Page("Tea", foot=km.BigButton("Start", self.start))
        page.add(km.Card(km.SliderRow("Minutes", 4, 1, 60)))
        self.push(page)                                  # Back pops it; the compositor moves it

    def start(self):
        self.pop()
        self.snack("Tea in 4 minutes", undo=self.stop)

    def more(self):
        km.ActionSheet(self, "Timers", [("edit-clear-all-symbolic", "Delete all", self.clear, "danger")]).open()
    ...

sys.exit(km.Application("org.kiteos.Timers", Timers, name="kite-timers").run(sys.argv))
```
Import it as `import kitemobile as km` or `from kitemobile import Page`, never from its files. `kiteui`'s helpers
(`run_async`, `format_size`, icons, the theme) stay available. Its GTK widgets are ordinary ones: mix in your own.

## What there is
| | |
|---|---|
| Window | `PhoneWindow`: `push`, `pop`, `set_tabs`, `set_fab`, `snack`, `back`, `back_changed`, `leave`, `get_insets` |
| Page | `Page(title, actions, top, foot, on_refresh, scroll, subtitle)`: `add`, `fill` (with `scroll=False`), `clear`, `set_state`, `refreshed`, `to_top`; hooks `on_shown`, `on_left`, `on_back`, `quiet_back` |
| Sheets | `Sheet`, `ActionSheet`, `choose`, `confirm`, `message`, `ask_text`, `menu_sheet` (a `Gtk.Menu`) |
| Rows | `Card`, `Row` (value, control, menu), `SwitchRow`, `SliderRow`, `SwipeRow`, `Section`, `Avatar`, `Meter` |
| Controls | `BigButton`, `TextButton`, `IconButton`, `Fab`, `Segmented`, `Chips`, `TabPill`, `Switch`, `Slider`, `SearchField`, `Field` |
| Touch | `Scroller`, `Kinetic` (for a `Gtk.ScrolledWindow` of your own), `on_long_press`, `haptic` |
| Words | `Label` (wraps to `lines`, then "…"), `set_name` (what the screen reader says) |

- **States:** `page.set_state("loading")`, `"empty"`, `"offline"`, `"failed"` with a title, a text and one button; then `"ready"`.
- **Heavy work** goes into `page.on_shown` (after the page has arrived) and off the main thread (`kiteui.run_async`).
- **Back** closes sheets and pages by itself. A selection mode or a half-filled form sets `page.quiet_back = True`, calls
  `window.back_changed()`, and returns True from `page.on_back()` when it used the Back up.
- **Undo, not a question:** do it, `window.snack("Deleted", undo=..., on_final=...)`. `confirm` only where there is no way back.
- **Your own CSS** goes to `Application(css=...)`; use KiteOS's colour names (`@kite_surface`, `@km_accent_words` for words in the
  accent), sizes of words in `pt` (12 pt is 16 px) so that they grow with the text size.
- **A larger target than what is drawn:** a transparent border with `background-clip: padding-box`, see `button.km-chip`.
- Do not redraw while something moves; no `Gtk.Stack` or `Gtk.Revealer` transition larger than a third of the screen.

`km.active()` says whether this is a phone: `CHASSIS=handset` in `/etc/machine-info`, or the word `handset` in
`/usr/share/kite/device/chassis`, which the device package ships. `KITE_MOBILE=1` or `0` overrides it.

## Prove it: a picture in CI
```bash
tests/mobile/add-screen clock-alarms kite-clock      # one command; then push
```
It writes `tests/mobile/screens/clock-alarms.screen`, which may say more:
```ini
run = kite-clock --tab alarms
variants = light dark text160 keyboard      # keyboard: for screens with a field
setup = sh /repo/tests/mobile/data/clock.sh # made-up data; runs with the test's own empty HOME
settle = 300                                # ms more, if the screen fills in late
step = tap Add an alarm                     # by accessible name or words; also: long NAME, key KEY_BACK, type TEXT,
step = wait 200                             #   drag X0 Y0 X1 Y1, wait MS
size = 360x640                              # another screen than 360x740
allow = 'World clock' takes 40 x 48         # a finding that is right as it is: say why in a comment
```
The workflow **Phone screens** (a minute and a half, on every push that touches the packages) opens each in a headless Wayfire at
1080 x 2220, scale 3, and fails when something reaches past the screen, a target is under 48 x 48 (56 for rows and main
buttons, 64 in a corner), words are cut off or lie over others, contrast is under 4.5:1 (measured in the picture), a button has
no name for the screen reader, or a field hides behind the keyboard. Shortened words ("…") are listed as notes: read them.

**Look at the pictures**: artifact `screens`, `out/strip-NAME.webp` has the variants side by side, `out/index.html` all of
them, `out/report.txt` the findings. The checks see mistakes, not ugliness.
```bash
gh run download -n screens -D /tmp/screens "$(gh run list -b BRANCH -w mobile.yml -L 1 --json databaseId -q '.[0].databaseId')"
```
Only screens written in Python with GTK 3 can be looked into (`probe.py`); nothing of the test is in the shipped code.
