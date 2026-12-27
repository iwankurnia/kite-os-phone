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
| Rows | `Card`, `Row` (value, control, menu), `SwitchRow`, `SliderRow`, `SwipeRow`, `Section`, `Panel`, `Column`, `Tiles`, `Tile`, `Avatar`, `Meter` |
| Wheels | `Wheel`, `wheels`: a time of day, a duration |
| Controls | `BigButton`, `TextButton`, `IconButton`, `Fab`, `Segmented`, `Chips`, `TabPill`, `Switch`, `Slider`, `SearchField`, `Field` |
| Touch | `Scroller`, `Kinetic` (for a `Gtk.ScrolledWindow` of your own), `on_long_press`, `haptic` |
| Words | `Label` (wraps to `lines`, then "…"), `Number`, `set_name` (what the screen reader says) |

- **States:** `page.set_state("loading")`, `"empty"`, `"offline"`, `"failed"` with a title, a text and one button; then `"ready"`.
- **Heavy work** goes into `page.on_shown` (after the page has arrived) and off the main thread (`kiteui.run_async`).
- **Back** closes sheets and pages by itself. A selection mode or a half-filled form sets `page.quiet_back = True`, calls
  `window.back_changed()`, and returns True from `page.on_back()` when it used the Back up.
- **Undo, not a question:** do it, `window.snack("Deleted", undo=..., on_final=...)`. `confirm` only where there is no way back.
- **Your own CSS** goes to `Application(css=...)`; use KiteOS's colour names (`@kite_surface`, `@km_accent_words` for words in the
  accent), sizes of words in `pt` (12 pt is 16 px) so that they grow with the text size.
- **A larger target than what is drawn:** a transparent border with `background-clip: padding-box`, see `button.km-chip`.
- Do not redraw while something moves; no `Gtk.Stack` or `Gtk.Revealer` transition larger than a third of the screen.

**Used wrongly** (a page pushed twice, a sheet opened again, a button without a name, GTK from a thread) the kit raises an exception in the tests
(`KITE_KIT_STRICT=1`) and for people does the nearest thing that works, with one line in the log (`metrics.misuse`). The picture variant `rtl` shows a
screen as with a language written from right to left; what an app places by numbers itself has to be mirrored by it (`widgets.rtl`, `mirrored`).

`km.active()` says whether this is a phone: `CHASSIS=handset` in `/etc/machine-info`, or the word `handset` in
`/usr/share/kite/device/chassis`, which the device package ships. `KITE_MOBILE=1` or `0` overrides it.

## Text fields and the keyboard
The phone's keyboard comes when a finger taps a field, in every app, and goes by itself; an app does nothing for it but say what a
field is for:
- `km.Field(name, purpose="email")`: `name`, `number`, `digits`, `phone`, `email`, `url`, `password`, `pin`. In your own `Gtk.Entry`:
  `set_input_purpose`, and `set_input_hints(Gtk.InputHints.UPPERCASE_SENTENCES)` for sentences.
- What Enter says: `Field(on_done=...)` "Done", else "Next" and it goes on; `enter="Send"` for another word.
- A page whose one purpose is typing sets `page.typing = True`: the keyboard comes with it. No other page may bring it up.
- The window gets shorter; the page scrolls its field into sight and `Page(foot=...)` stays above the keys.
- **On a screen that lies on its side** (360 high) the keyboard is 192 high instead of 280, its four tools in a column at the right. What is
  left is for the field: the title row, a page's foot and a question's buttons go while the keyboard is up, unless the words are written there.
  So Enter has to do what the main button does (`Field(on_done=...)`).
- Something of your own that a tap anywhere means writing in (a terminal, a page of Notes) calls `kiteui.tap_types(widget)` once.
- Where there is no input method (lock screen, first start): `board = km.EntryKeyboard(entry)`, an overlay child with the calls of
  `kitelock.keyboard.Panel` (`set_reveal_child`, `keys_height`), and `board.type_into(other_entry)`.

**For the shell:** it starts `/usr/lib/kite/mobile/kite-mobile-keyboard` with the session (not on the lock screen) and keeps it running.
`org.kiteos.Keyboard` on the session bus has `Show`, `Hide`, `Toggle`, `Action(words)`, `Private` and the properties `Shown` and `Deaf`. Deaf is
true while an X11 program is in front, which cannot say when a field has the focus: show a keyboard button on the gesture bar
then, which calls `Toggle`. The compositor needs the plug-ins `input-method-v1` and `kite-keyboard`.

**Words** (`typist.py`, `wordlist.py`; Settings > Keyboard > Words). In ordinary text fields three words stand over the keys, and a slip is put right with the space after it; the next Backspace
brings back what was typed, and the word is known from then on. In a search field words are offered and nothing is changed. Indonesian and English at once: 47,600 words in one file of 1 MB that is read where it lies (`scripts/make-words.py`, licence beside
it), weighed by how common they are, by where the finger was beside the keys, and by the language of the last words. A word it knows is never changed, nor one with a capital set by hand or a digit in it.
- **An app has to say what stands before the cursor** (GTK and Qt do by themselves). Then the word is taken back with `delete_surrounding_text`, never with key presses. In a field of your own that is nobody's
  business use the purpose `password` or `pin`; for text nobody should learn from, `oskclient.ask("Private")` as the field gets the focus (the browser's private tabs do).
- **Account names in the browser:** the part of it that knows sign-ins says when the focus is in one (`signin.js`, `ime.name_field`); the keyboard then has `@` and `.`, offers nothing and puts nothing right.
- **What is kept:** `~/.local/share/kite/keyboard/words.json`, words it did not know that were typed twice, and which word followed which; 1,500 and 3,000 at most, for the owner only. Names from Contacts are known.
  What was typed once is known to the running keyboard only. Neither changed nor learned: a piece of something else (`x7kqzt9`, `name@place`, `a/path`), a hidden field that forgot its purpose, a field nobody has said the purpose of
  yet (a busy compositor), and on a web page whatever comes after its password field (with "Show" that is one for words).
- **Needs kite-wayfire +kite8**: Wayfire's own bridge took as many letters away behind the cursor as before it, and twice (patch 40).
- **Cost:** after a letter is out about 2 ms of one laptop core for the next words, five to eight times that on the phone's small cores; nothing between letters, 5 MB more memory (measured on the laptop). `test_words.py` types 157 words with a thumb
  that scatters by 10 px: 119 arrive right without the words, 148 with them.
- On a screen that lies on its side the words stand one under the other in the column at the keys' right, which is wider (170) for the whole of such a field; a field without words has the narrow one.

**Emoji** are a page of the keyboard (`words/emoji.txt`, 560 of them, the commoner first); not where there is no room for them: addresses, numbers, the lock screen, the first start.

The compositor's half says the same as Deaf in `kite-mobile/state` (`keyboard_button`).

`tests/mobile/typing_toolkits.py` taps and types in GTK 3, GTK 4, Qt 6, X11, Terminal and the kit's own fields. What each toolkit tells:

| | Says a field has the focus | Its purpose | |
|---|---|---|---|
| GTK 3, GTK 4 | text-input-v3 | yes | GTK 3 tells the text before the cursor as it was before the tap: no capital is guessed then |
| Qt 6 | text-input-v3, with no setting | yes | PyQt6 of Debian 13; `QT_WAYLAND_TEXT_INPUT_PROTOCOL` changes nothing. It does not say that a button took the focus: Back or the arrow on the strip puts the keyboard away |
| X11 | no | no | the button on the gesture bar; keys arrive as key presses |
| Terminal (VTE) | text-input-v3 | no | its cursor is not where the finger is: `kiteui.tap_types` |

## One grid, few sizes
[PHONE-UX.md](PHONE-UX.md) ("Spacing", "Balance") has the reasons; `kitemobile/metrics.py` has the values, and a screen uses the
names, **never a number of its own**:

| | |
|---|---|
| Distances | `km.HAIR` 4, `SMALL` 8, `GAP` 12, `MARGIN` 16, `WIDE` 24, `FAR` 32, `VAST` 48 |
| Heights | `TARGET` 48, `OFTEN` 56, `TWO_LINES` 64, `WITH_PICTURE` 72; `EDGE` 64 is what a finger gets in a corner |
| Symbols | `MINOR` 20, `ICON` 24, `APP` 32, `PICTURE` 40, `TILE` 48 |
| Round | `ROUND_INNER` 8, `ROUND` 12, `ROUND_TILE` 16, `ROUND_SHEET` 24, else half the height |
| Words | `km.Label(text, use=...)`: `title`, `number`, `head`, `body`, `value`, `tab`, `second`, `section`, `hint`; in CSS `.km-t-NAME` |

- `page.add(...)` and `km.Column` put the right room between things by themselves (8 under a section's name, 24 over one, 12
  between cards) and 16 at both sides. Rows, tiles (`km.Tiles`) and panels (`km.Panel`) do the same inside.
- An icon button at the side of a page or card gets `side="start"` or `"end"`: what is drawn of the symbol then ends on the margin.
- App icons in a row, a dock or a grid: `km.AppIcon(name, size)`. It scales each to the same area for the eye and puts its weight
  in the middle (`km.visual(name, size)` gives the numbers). A bar that holds things gets the CSS class `km-bar`; the harness then
  measures the same room, 12 at least, on all four sides, and no less between things than at the ends.
- Debian's Inter has fixed weights, so the 650 of the table is 600 (SemiBold), the nearest.
- `set_tabs(..., ahead=True)` makes the pages beside the one in front while the app is in front and nobody does anything (1.2 s after the last tab, then one each 0.4 s): the first visit to a tab took a
  tenth of a second. Only for pages that begin nothing by being made. A paused or hidden app makes none; Clock, Music and Phone use it.
- The tab pill (`set_tabs`) has 12 beside the words of the chosen tab, 4 from it to the edge all round and equal gaps, always. Names that
  need more: first it takes the page's whole width, then the gaps close, then the words go down the sizes 14, 13, 12. With large text they grow to
  130 %, but only as far as every name stays whole ("World clock" in 13 says more than "World …" in 18, and the page's title has the
  chosen name large). Below 12 names shorten; use fewer or shorter ones. The harness measures it.
- One filled button in the accent on a page. Without tabs the main action is a wide button (`Page(foot=...)`), not a round one.

## What it costs
Measured by `tests/mobile/perf.py` in every run (artifact, `perf/perf.json`) on GitHub's arm64 machine, one core drawing in software. The
phone's cores are three to five times slower: good for comparing, no promise for the phone.

| 25 December 2026, run 51738454794 | |
|---|---|
| `import` until the widgets are there | 149 ms; GTK alone 117, kiteui on a laptop 129, `kitemobile.active()` nothing measurable |
| Gallery: start to first frame, memory | 159 ms; 76 MB counted fairly (PSS), 38 MB of it its own |
| A page with 200 rows | 552 ms, 84 MB: build long lists in pieces (`chooser.py` shows how) |
| A page change, a sheet | one frame, 14 and 15 ms; then the compositor's |
| The keyboard | up 94 to 148 ms after the lift; 54 to 64 MB; its board drawn in 12 ms, the very first time in 58 |

A flick through that list, 360 x 740 at scale 3, about 1,200 px in 1.7 s:

| | moved by the compositor (`kitemobile/strips.py`) | moved by GTK (`KITE_STRIPS=0`, any other scroller) |
|---|---|---|
| Part of the window GTK paints in a frame | 2.5 % | 100 % |
| Pixels sent to the compositor in a frame | 0.22 of the screen, new rows included | the whole screen, 9.6 MB |
| The app's processor time, a frame | 1.0 ms, 3.1 with a new strip in it | 3.7 to 4.0 ms |
| ... for the whole flick | 115 ms | 460 to 500 ms |

**How a page glides.** Its content is painted once, in strips of 96 px. While the page moves they are subsurfaces under the window, which is
clear there, and a step is a message with a few numbers. At rest the page is in the window again, painted from the same strips. It works for
the content of a `Page` that scrolls; a list with a scroller of its own is moved by GTK. Nothing has to be done for it, but:
- What an app asks for while the page moves (`translate_coordinates` of something in it) is where it was when the finger took hold.
- `adj.connect("value-changed")` hears every step as always. Loading more rows there is fine.

What the graphics chip has to do for it, three layers instead of one, no test here can tell: GitHub's machines paint in software, 75 ms of
processor time for such a frame. On the phone: `kite-mobile/frames`, and `KITE_STRIPS=0` to compare.

**Limits.** `perf.py` fails when a gliding list costs more than `LIMITS`: parts painted and sent, new layouts, wake-ups after it, and
processor time in copies of the screen, so that a slower machine does not count. `gh workflow run mobile.yml --ref BRANCH -f only=why` shows
where the time goes, with a profile that knows GTK's, Cairo's and Pixman's functions.

What made it dear so far, each found with that profile:
- **Ask a style context for a colour, font or padding only in the state it is in:** `context.get_color(context.get_state())`, never
  `Gtk.StateFlags.NORMAL`. For another state GTK changes the widget's state and back, and works out the look of everything in it anew: 73 ms a
  frame for a list of 200 rows, from one call in a `draw`.
- **GTK's own scroll bars** lay the window out again for each step, and keep a timer of half a second while they are seen, for ever when the window is
  hidden meanwhile. The kit draws its own (`scroll.Bar`) in every scroller.
- **A widget that is new, a label's new words, a `font-size` that changes little by little** lay out and paint the whole window again, once for each frame in
  which one comes. A title gets smaller by being drawn smaller (`widgets.Title`); a list that makes rows while it scrolls has them made beforehand
  (`kitemedia/longlist.py`, `_prepare`).
- The tests: a walk through all widgets at each layout was 12 of the 16 to 18 ms that stood here before.

**What a page shows with its first frame** is what somebody sees sliding in. A folder that can be read in 40 ms is read before its page comes (`kitemedia/files`);
what is not known yet is left out, not shown as "off", and comes with `motion.page("replace")`, softly.

- Do not draw a large area for each frame; `Glass` and `Mica` are pictures that are kept, one for each size and place.
- Heavy imports (`gi.repository` modules beside GTK, `json` of large files) belong into `on_shown`.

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
step = wait 200                             #   drag X0 Y0 X1 Y1, wait MS, until KEY VALUE (kite-mobile/state: until base tasks)
size = 360x640                              # another screen than 360x740
allow = 'World clock' takes 40 x 48         # a finding that is right as it is: say why in a comment
says = Jakarta (Asia)       # has to stand on it: a page can be whole, and not say what is chosen
draft = the reason                          # findings are listed as "todo" and do not fail the run
group = files | media | tools            # left out of "Phone screens"; photographed by its own job in media.yml
```
The workflow **Phone screens** (two to three minutes for a few, about ten for all on four machines, on every push that touches the packages) opens each in a headless Wayfire at
1080 x 2220, scale 3, with the phone's own plug-ins (`phone.ini`, so sheets and dialogs stand where they do on the phone), and fails when something reaches past the screen, a target is under 48 x 48 (56 for rows and main
buttons, 64 in a corner), words are cut off or lie over others, contrast is under 4.5:1 (measured in the picture), a button has
no name for the screen reader, a field hides behind the keyboard, an edge is off the grid, two sides differ, rows of a card do not
start on one line, something is not in the middle, or a size, weight, radius or height is not of the families. Shortened words ("…") are listed as notes: read them.

**Look at the pictures**: artifact `screens`, `out/strip-NAME.webp` has the variants side by side, `out/index-1.html` all of
them, `out/report.txt` the findings, `out/grid-NAME.webp` the margins (blue 16, green 32) and the middle drawn over the picture,
what is off in red, and a small blurred copy: with the words gone, title, groups and the one action must still show. The checks see mistakes, not ugliness.
```bash
gh run download -n screens -D /tmp/screens "$(gh run list -b BRANCH -w mobile.yml -L 1 --json databaseId -q '.[0].databaseId')"
```
Only screens written in Python with GTK 3 can be looked into (`probe.py`); nothing of the test is in the shipped code.
