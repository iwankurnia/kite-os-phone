# From taking 2026.12.24 over (27 December 2026)

Read in kite-os at v2026.12.24; found with the laptops' own `tests/film` (`crowd`), run on our compositor under the address sanitiser.

## A menu that ends before it has drawn can end the session
- **What:** `kite-place` keeps each new pop-up until its first commit. When one ends before that while another waits behind it, its own listener takes it out of the list with one `erase(remove_if(...))`: `remove_if` moves the next entry
  over it, which frees it in the middle of the search, together with what the search compares with (the listener's own captured pointer). What follows reads freed memory.
- **Evidence:** Motion run 52117536319, job `laptops-ends`, scene `crowd`: "heap-use-after-free ... kite-place.cpp:1001", freed at line 1000 of the same call. The lines are the same in the released 0.5.45 (kite-place.cpp:998 to 1002).
- **In kite-os today:** not mended. Their own sanitiser run has the crowd, too; it needs the right hands at the right moment (12 seeds here).
- **Change:** plug-ins, small: `drop_popup()` finds the entry, takes it out of the list and lets go of it last (done in our copy; the phone does not load `kite-place`). With it the same crowd, the same seeds, goes through (52118601022).

## The rest
- `kiteui` keeps KiteOS's windows left to right in every language. A test that sets the direction before has to hold it (`tests/mobile/probe.py`).
