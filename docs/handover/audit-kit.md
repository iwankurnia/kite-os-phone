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

## State, 25 December 2026, evening
- **86bfb70 is the last state that is green everywhere:** Motion 51783346748, Shell and motion 51783350048, KiteOS tests 51783353460, Phone screens 51783357414 (201 pictures, touch,
  typing, soak), Phone screens `only=touch` 51783360518. Background apps 51776986723 is from an earlier state (70315ede).
- **Open, low:** a page that GTK moves (`KITE_STRIPS=0`, and every scroller that is no kit `Page`, such as a conversation) shows the row under the finger grey as long as it is
  held. Test: `behave.py KITE_STRIPS=0 pictures*2`, 4 of 14 checks red (51784165232, 51785447241); all else without strips is good (88 of 92). Whether it was so before this
  branch has not been tried. Known: neither the row's state nor its style says "pressed", its background is worked out as clear, and it is painted grey all the same.
  Tried without effect: `queue_draw`, `invalidate_rect` of the list, a class without colour and fade (`km-passed`, still in the code after 86bfb70, to be taken out if it
  does not help). Next: does a redraw of the whole window while the finger is down change it? If yes, GTK's picture of the page is stale; if not, look for who else paints there.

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
