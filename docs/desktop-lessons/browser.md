# From the phone's browser

## Settings do not make a browser smaller, letting tabs go does
- **What:** nine ways of making WebKit or Chromium smaller by a switch (cache model, no pages kept for "back", fewer collector and compiler
  threads, no FTL compiler, memory limits per process) changed 0 to 2 %, or made it larger (cache model "document viewer": +11 %). Pausing and unloading
  tabs out of sight took ten tabs from 1290 to 520 MB, and their processor time from about 400 to 15 ms a minute. A laptop's user would notice free memory and a quieter fan.
- **Evidence:** measured in CI, `docs/BROWSER.md` and `tools/browser-bench`; Brave is in the same table, also with its tabs discarded.
- **In kite-os today:** nothing sets Brave's Memory Saver. Not checked further than a search for its policy names.
- **Change:** a managed policy for Brave (`HighEfficiencyModeEnabled`, `MemorySaverModeSavings`) in kite-system. Small. It changes a setting in somebody's own
  browser, so it should be a recommended policy, not a forced one.
- **How to check:** `brave://policy` lists it; `brave://discards` shows tabs being discarded after a day of use.

## A test compositor and pages of one's own, in GitHub's free arm64 and x86 machines
- **What:** a whole graphical program is opened, touched, photographed and measured for each push, without the laptop.
- **Evidence:** `tests/browser`, `tests/mobile`: about ten minutes a run.
- **In kite-os today:** `tests/vm` does this for the whole system, with a virtual machine and more time.
- **Change:** tests only, medium. Good for kite-shell's and the apps' own windows.
