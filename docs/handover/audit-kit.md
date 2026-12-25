# Hand-over: audit of the compositor's plug-ins and the kit (`wip/audit-kit`), 25 December 2026

Independent, from main e6917971; two rounds, the second over the changes of the first. Scope: `kite-mobile-motion`, `kite-rest`, `kitemobile`, the keyboard.

## Found and mended
| | What it did | Where |
|---|---|---|
| high | Home, or another app, while a menu or tool tip of an X11 program was open ended the program with all it had unsaved (seen: run 51773190185) | `tuck_away()`; scene `x_menu` |
| high | A graphics driver that refuses a shader: no gesture did anything, no way out of an app | gestures without pictures, `KITE_MOTION_PLAIN=1`; scene `plain` |
| high | A Flatpak could use the layer shell, copy the screen, read the clipboard from behind, type for others, be the input method, lock the phone | `kite-sandbox.hpp`; `sandboxed`, unit test |
| high | A dialog that was put away and does not close lay there unseen and took the touches of the app | `stay_sheet()`; `stays` |
| high | A sheet with a hole in its input region over a question: the question under it was answered, unseen | `reaches()`; `under` |
| medium | Pop-ups of apps that are away, or from under the lock, lay over everything; also over a shade or a question | `may_pop_up()`; `strangers`, `menu_and_shade` |
| medium | A window of another app took the letters from who was typing | `interrupts()`; `strangers` |
| medium | A dialog that outlives its window, or came from a screen that went, belonged to nobody and could not be left | `adopt_strays()`; `orphans` |
| medium | Sizes without a limit (least width, far subsurfaces, pages, closed windows one after the other): memory of the whole session | `tuning`, `pixels_for()`, `thin_out()`; `huge`, `crowded` |
| medium | Pages of apps that are away were kept for ever: up to 14 MB an app | `forget_far_pages()` |
| medium | An app named like a path: the compositor opened that file, and stands still for ever at a pipe | `icon_name()`; `named_as_a_file` |
| medium | A finger or a card in the hand while the phone locks; a touch taken back by the system counted as let go; a hand on the edge kept all other fingers out | `let_go()`, `touch_lost()`, `STUCK_MS`; `taken_back` |
| medium | The keyboard guessed letters from the one before in passwords too | `keymodel.secret` |
| medium | One file whose name is no text emptied the file chooser | `chooser.shown` |
| low | Right to left: titles on the edge, tabs, values, sliders and arrows the wrong way; roles for the screen reader; wrong use of the kit went unnoticed | variant `rtl`, `checks.roles`, `metrics.misuse` |

`soak.py`: no leak. Caches fill in the first 16 openings; the test began to count after 4 (runs 51769705602, 51771465611). It now goes on while a page seems to grow,
and proves itself on a made-up leak.

The lock's picture that stayed once in forty films: the film's camera did not see a frame that Wayfire painted by itself. With one that sees all, 160 of 160 (51774223622).

## Graphics memory (the browser's 1.2 GB)
Two things, both measured on the laptop's Intel chip with `tests/mobile/chip.py` (`tools/local run OUT --chip [all]`), a window that repaints ten times a second:
1. **The driver collects copies until a frame is submitted.** A headless screen takes every opaque window that fills it (direct scan-out), Wayfire draws no frame, and nothing is ever submitted. Wayfire
   without our plug-ins: 28 to 2524 MB in 13 s, and it did not survive the next screenshot; 68 MB, steady, with scan-out off. With the phone's plug-ins only the lock screen did it: 1110 MB after 8 s,
   of which 1062 were free as soon as a screenshot made the driver submit. `kite-damage` now flushes every eighth commit.
2. **A texture is used again only when nobody else holds it.** Wayfire does; `kite-damage` mends that for windows (a caret costs 0.33 ms of processor time instead of 1.0). The lock screen is no view
   and was not watched: every frame of it was copied whole, 9.6 MB. Mended.

**The real lock screen** (`tools/local run OUT --locks`, shared memory of the container, which has the chip's buffers in it), one checkout, only the plug-ins changed:

| | came up | PIN page | after a wrong PIN | most | opens with the right PIN |
|---|---|---|---|---|---|
| before, 3 times | 39 to 59 MB | 159 to 179 | 839 to 1418 | 1487, the container full | 2 of 3 |
| after, 5 times | 41 to 59 | 109 at most | 58 | 109 | 5 of 5 |

Limits: `locks.py` (200 MB more than at the beginning), `chip.py` (150 MB), both with direct scan-out on. They need the laptop: GitHub's machines have no chip.

On the phone: a real screen refuses windows drawn in memory, so 1 needs a full-screen film with another program drawing behind it. Panfrost copies with the processor and has no such collection, and
gives freed memory back after one to two seconds, or at once when the kernel asks (read in Mesa 25.0.7, not measured). 2 is real there.
`SOFT=1` of `tools/local` is gone: it never drew in software. Numbers "in software" in our documents are GitHub's and right.

## Since main c55ad7b9
- **A pull on a sheet or the keyboard** counted from where the finger was when the app's request came; what it had moved while the app was busy was lost. Now from where it landed, less 8. A flick that was
  over before the app heard of it: the kit decides itself. Without the plug-ins, a pull that began on the sheet's content got stuck.
- **X11 windows that draw before they are announced** are shown (`patches/wayfire/16`, kite-wayfire +kite3): a race in wlroots 0.18, laptops have it too.

- **The log of touches** (`kite-mobile/touches`, from the shell) and `kite-keyboard/taps` say nothing of the lock screen and the keyboard, and the log is off unless root asks for it: any program of the
  person's could have read the PIN out of them. The shell's line of orders (`wf.Line`) and the long press by the compositor's word were read: nothing found.

## State
- With `wip/mobile-shell` merged in, all green. Laptop: touch 102, typing 52, together, slow, locks, chip, lint. GitHub: Motion 51809213920 (films, sanitiser, KiteOS's Wayfire, plain), KiteOS tests
  51809210327, Shell and motion 51809365848, Phone screens 51809206911 (part 1 on its second run) and 51813094681 (`only=touch`: 225 checks, and 99 with `KITE_STRIPS=0`, which had never been all good).
- Part 1's first run: "a row of tiles goes sideways", without the plug-ins, once; not seen again in 12 repetitions of that part on the laptop and two runs on GitHub. The cause is not known.
- `tools/local unit kiteos/src/tests/shell` shows five failures that are the small image's (paths, process 1); `tools/local kiteos` and GitHub have the right one.
- The row that stayed grey under a held finger on pages that GTK moves (`KITE_STRIPS=0`, conversations) is mended: GTK takes the resting finger for a pointer that came in when the page slides
  under it, and the theme shows hover as a shadow over the whole row, which `mobile.css` had not cleared. The pressed look had the same shadow on top of ours and was three times as dark as meant.

## Changed for others
- `phone_t` takes a `sandbox_t&`. The film's camera stays on between steps (`between`).
- The tests set `KITE_KIT_STRICT=1`: wrong use of `kitemobile` is an exception there.
- `mobile.yml`: `only=soak`, `only=touch`; `behave.py`: `NAME=VALUE` and `sheets*20`; `scenes.py`: `locked*40`.

## Not done, with the reason
- Programs from packages can use every protocol and write to the shell's files; X11 programs see each other. Only a sandbox is a wall.
- An app may still come to the front when nobody has typed for a second: links and files that open another app need that.
- The keyboard is one picture to a screen reader. Telephone numbers in rows turn round in right-to-left languages; KiteOS has none yet.
- Wayfire's IPC sends without waiting: a listener that does not read loses words, or half of one (Wayfire's own; ours are never paused).

## Only the phone can tell
- Whether Panfrost takes the shaders, and frame times: `kite-mobile/frames`, with and without `KITE_STRIPS=0`.
- What three layers cost the Mali-G71 while a page glides: `perf.py` measures the app's side only.
- Whether a hand on the edge starts Back too often, and whether 1.5 s is the right time to give it up.
