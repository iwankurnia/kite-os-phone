# The fluidity audit (branch `wip/audit-fluid`)

One of the two last audits (docs/AUDITS.md): every movement filmed on the laptop's graphics chip, frame by frame, and mended.

## How to film
`tools/local plugins`, then `tools/local run OUT --fluid [GROUP...] [dark 1.3 1.6 saver reduced across]` (groups: home, app, kit, settings, media, tools,
talk, ring, cards, turn; `script` runs OUT/script.py). For each movement a contact sheet (`OUT/GROUP/NAME.png`; red: a late frame) and in `films.json`:
the first change after the touch, when it stands, late frames, frames that stood, flashes, pops at rest, the compositor's work, what was repainted and
copied to the chip, the processor time of each program. `tests/mobile/fluid/film.py` says what each means.

## What was mended
See the table in docs/AUDITS.md and the messages of the commits.

## Left
Being worked on; the list is written at the end.
