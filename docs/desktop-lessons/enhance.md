# Lessons from words, calendar and weather

## 1. Wayfire takes too much away when an input method takes back a word
- **What:** an input method that replaces a word (Chinese, Japanese and Korean ones do it all the time; ibus and fcitx through the first protocol) deletes letters behind the cursor, too: as many as twice the word is long.
- **Evidence:** `text-input-v1-v3.hpp`, `send_delete_surrounding_text`: `-index + length` for what is after the cursor, where `index + length` is meant; the same in 0.9.0, 0.10.0 and today's master. Seen: in Qt 6 a
  replaced word stood twice ("Besok Besol"), at the end of a text; with the patch all three toolkits are right, in the middle of a text, too (`tests/mobile/typing_toolkits.py`).
- **In kite-os today:** `patches/wayfire` has nothing about it. KiteOS's own `kite-osk` never deletes, so nobody met it.
- **Change:** our patch 26 (small), and to Wayfire.
- **How to check:** the test named above, with and without it.

## 2. Weather and Calendar for laptops
- **What:** `kiteplan` and `kiteweather` have their data without GTK; only their screens are the phone's. Start and the lock screen of a laptop could show the same two lines.
- **Evidence:** built and tested for the phone only.
- **In kite-os today:** neither app; the taskbar's calendar shows days without events.
- **Change:** medium: screens for a window; the shared parts into kite-shell. **How to check:** the same tests.
