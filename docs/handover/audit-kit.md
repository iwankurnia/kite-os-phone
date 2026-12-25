# Hand-over: audit of the compositor's plug-ins and the kit (`wip/audit-kit`), 25 December 2026

Independent, from main e6917971. Scope: `kite-mobile-motion`, `kite-rest`, `kitemobile`, the keyboard. State of this page: first round written, waiting for runs.

## Round 1, changed
- `kite-sandbox.hpp`: Flatpaks are not shown the layer shell, screen copies, data control, virtual input, input method, session lock.
- `kite-motion-phone.hpp`: X11 menus are hidden instead of closed (closing ended the program); dialogs that do not close come back; dialogs without a window are adopted;
  touches under a sheet, pop-ups of apps that are away, windows while somebody types; the lock under a finger; a lost or stuck touch; gestures without shaders.
- `kite-motion-picture.hpp`, `-protocol.hpp`: limits. Pages of apps that are away are let go.
- Kit: `metrics.misuse`, passwords without guesses, right to left, the chooser and odd file names.
- Tests: scenes `sandboxed strangers menu_and_shade under stays orphans taken_back huge named_as_a_file rests x_menu plain`; `hostile` has pop-ups, subsurfaces, parents that
  change, the clipboard, inhibitors and the lock; `tools/wrong.py`; `mobile.yml` with `only=soak`.

## Interfaces changed (for wip/mobile-shell, wip/mobile-browser)
- `phone_t` takes a `sandbox_t&`. Merging `question()` of the shell branch: `may_pop_up()` has its own `asks_something()`, one of the two can go.
- `kitemobile` raises on wrong use in the tests.

## Open
See the end of `docs/AUDITS.md` when this is finished.
