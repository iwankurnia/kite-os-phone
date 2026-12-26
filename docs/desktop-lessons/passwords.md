# From saved passwords in the phone's browser

## 1. Clipboard history keeps passwords (do this one)
- **What:** with clipboard history on (Super+V), a password copied from KeePassXC, KDE's wallet or any other program that marks it as one stands in the list like any other copy.
- **Evidence:** measured in the test container: Debian 13's `wl-paste --watch` (wl-clipboard 2.2.1) sets `CLIPBOARD_STATE=data` for a copy that offers `x-kde-passwordManagerHint`;
  `kite-clipboard-hook` waits for `sensitive`, which this version never says.
- **In kite-os today:** the same hook, the same wl-clipboard (`kite-shell/usr/lib/kite/shell/kite-clipboard-hook`).
- **Change:** one line, taken from here: the hook looks for the mark among the types it asks for anyway. A test is beside it (`tests/shell/test_cliphist.py`).
- **How to check:** clipboard history on, copy a password in KeePassXC, Super+V.

## 2. A WebKitGTK program that writes its session down writes passwords down
- **What:** `webkit_web_view_session_state_serialize` has the text of every field, a password too once "show the password" has made it readable, and all that a form has sent.
- **Evidence:** measured, WebKitGTK 2.54 (`tests/browser/passwords_test.py`, "what is left behind").
- **In kite-os today:** no program of KiteOS saves such a state. Worth knowing for one that will.

## 3. "Cannot be read just now" is not "there is nothing"
- **What:** a program that reads its file, takes every `OSError` for "none yet", and writes the whole file anew at the next change. With too many files open (1,024 for a program, unless it asks for more) the read fails for a moment, and what was
  there is gone for good at the next change.
- **Evidence:** done with the browser's passwords: of fifty two were left (`docs/handover/passwords-audit.md`).
- **In kite-os today:** the same pattern in about thirty places (`return {}` beside `json.load`): settings, the order of icons. What one can set again in a minute is no reason to touch them all; anything somebody has written or collected is
  (`kiteapps/clockdata.py` with the alarms does it right already).
- **Change:** `FileNotFoundError` is "none yet"; every other error is said, and nothing is written until it is over.
