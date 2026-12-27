# Lessons from "windows that did not come" (27 December 2026)

## An open window that is asked for while the compositor is busy
- **What:** `kite-settings PAGE` from a notification, or a second start of Settings, brings the open window forward by asking the compositor once, for two
  seconds. If Wayfire has no time just then (a slow disk, memory short), the request is dropped and nothing is seen.
- **Evidence:** measured on the phone's side (`handover/slow.md`, 1 (a)): 6 of 6 lost with a compositor stopped for five seconds. On a laptop: expected, rare.
- **In kite-os today:** `kiteui.Window._come_forward` in `packages/kite-shell/usr/lib/kite/ui/kiteui.py`: one `wf.views()`, errors ignored.
- **Change:** kite-shell, small: on `wf.Busy` ask again for some seconds, as `kitemobile/window.py` does now.
- **How to check it:** Settings open behind another window; `kite-settings sound & sleep .2; pkill -STOP -x wayfire; sleep 5; pkill -CONT -x wayfire` in a test
  compositor, not in the session one works in.
