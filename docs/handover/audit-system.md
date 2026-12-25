# Hand-over: independent audit of the system's apps (branch `wip/audit-system`)

State of 25 December 2026, after the second round. Area: Settings, App Centre, Task Manager, Firewall, Drivers on the phone, what they changed in kite-settings,
kite-tasks, kite-app-centre, kite-firewall, kite-storage, and the memory of `kitemobile`. **Nothing was tried on a phone.** Findings: `docs/MOBILE-SYSTEM.md`, "Audits";
lessons for laptops: `docs/desktop-lessons/system.md`, 8 to 16.

## The leak, closed
GTK 3 destroys what a container holds, except the content of a `ScrolledWindow` that made its own viewport: `gtk_scrolled_window_remove` empties the viewport first, so the content is only unparented. An attribute or callback that
leads back to the page then keeps all of it: Python's collector does not see references that GTK holds. Mended in `scroll.py` (`_destroy_content`), `widgets.py` (Card's header function was a method of the card) and
`sheet.py` (a handler on the window kept each answered sheet), commit 37239869. In Settings the parts of a laptop's page that the phone leaves out were in no window: `host.clear_away`.
- **Rule for whoever writes a page:** what lies in a scroller is destroyed with it; take out with `remove()` what is to be used again, and `destroy()` a row that nobody shows any more.
- `tests/mobile/tools/leak.py` tries every part of the kit (in `soak.py`, or alone: `REPO=... leak.py -v` in any Wayland session); `soak.py` opens every page of Settings, some of App Centre and the Firewall.

## Tests that are new
| | |
|---|---|
| `does.py` | 30 controls of the four apps: what reaches the services or would run as root; the firewall's helper really runs. "services stop", "services start" crash and restart what is behind a page |
| `install.sh` | `kite-storage` with a real dpkg: exchanged file, power cut and repair, full disk (workflow "Mobile data by app") |
| `soak.py` | the kit's parts; growth in both halves of the rounds; without the harness's own pulse |

## Runs on the merged state (b6b1037d, main of 25 December with the second audit of the background)
Green: "Phone screens" 51742841761 (pictures, touch, typing, 30 controls, memory and rest), "KiteOS tests" 51742841755 (all 15 suites, for the first time), "Mobile data by app" 51738235633 with the
installation test. "Image" 51742851904: packages, image and 47 of 49 checks in QEMU pass, Settings and
the desktop among them; red by two checks of the charging screen, a part of the start-up image that this branch does not touch (main has 4dfa1d73 for it since).

## Open
- "Index files for search", "Back up automatically" and "Show battery percentage" are followed by the shell of `wip/mobile-shell`, not before it is on main. Nobody has seen switch and status bar together.
- While Wi-Fi is connected without internet, a VPN may move to mobile data and an app that waits for Wi-Fi with it.
- Owner's choice: `kite-power` takes Battery saver whenever the phone is unplugged, so check-ins are hourly unless Balanced is chosen. TLP switches Bluetooth off at unplugging when nothing is connected.
- A card set up before has no `nosuid,nodev`. A six-digit PIN needs `kite-phone-pam` of `wip/mobile-shell`.
- Kit: a sheet at 160 % does not count wrapped lines, little room for a field on its side: mended on `wip/mobile-kit` (85a9fc10), not merged here.
- Screen-reader names are checked by the harness only as far as they exist.
