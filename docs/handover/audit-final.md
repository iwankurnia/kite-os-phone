# Hand-over: the last, small round (`wip/audit-final`), 27 and 28 December 2026

By somebody who wrote none of it. What it looked at: the mends of [audit-last.md](audit-last.md), `services`, `web-apps`, the phone's own part of `laptops-24`; and the way from the image for the first start to the usual one, which was written nowhere. Rules: [../AUDITS.md](../AUDITS.md).
**Nothing of it has run on the phone.**

## Found, and mended
| | Where | What, and how to bring it about | Now | Test |
|---|---|---|---|---|
| **high** | Calls for help from the lock and the sign-in, `Caller` | **When ModemManager could not dial, the second way (the modem's daemon itself) was not tried any more**, since the last round's mend: ModemManager says "terminated" *before* its answer that it could not dial (`mm-base-call.c`, `handle_start_ready`, 1.24), and that ended the call for the page | "terminated" counts once it has been dialled; before that its answer decides | `test_a_call_for_help_that_modemmanager_cannot_dial` |
| medium | The compositor, `kite-motion-phone.hpp` | **an app that is slow for a moment as the keyboard goes stayed as short as the keyboard had made it, Home under it, for good.** Seen in the image's test of main (52137664378, Settings; `services` had mended half of it). Wayfire waits 0.1 s for the new size, takes a later picture of the old size for the program's wish and tells it so; the plug-in's three reminders come too late in the same way | asked once more when it has come to rest: after 0.4 s, ever longer, five times at most; and looked at 1.5 s after each keyboard that goes | `tools/local run OUT --short`: 424 of 680 for good before, whole after |
| medium | Calls while somebody looks for networks (`+COPS=?`, new in `services`) | the search holds ModemManager's one line to the modem for up to 170 s: a call that came could not be answered, and one for help was not dialled for so long | a call that comes ends the search; whoever dials says so to the daemon first (`calling`) | `a_call_goes_before_the_search` (conversation test) |
| medium | A hotel's Wi-Fi with mobile data on, `kite-network-page` | mobile data waits for the page, and came back only when its window was **closed**. People leave a window: KiteOS paused it, and the phone had no internet until it was out of the hotel. And closed, the program was gone before NetworkManager could look who had asked | it goes on 5 s after the page has been left, waits again when one comes back, and the program ends when NetworkManager has heard | `a_hotel` in `services:mobile` |
| medium | Web apps, a hostile site | a page of **another** site in an app's window (the app's site leads there, or a window it opened) could send messages under the app's name and icon: `app.js` asked the page's own `Notification.permission`, which any script can set | the browser asks its own list, for the address our own world knows | "another site in an app's window cannot speak in the app's name" |
| medium | Notes, what a cut left behind | a git of somebody's that stands open ("git log" in a terminal): Notes gave up waiting, went on, and wrote over what it knew of the cut: locks and a half merge stayed for good after all | it says that it waits, and still knows afterwards | `test_a_git_that_somebody_runs_does_not_lose_what_was_cut` |
| medium | The same | a merge with a conflict that was cut off, and a page written before it was noticed: git's `--abort` refuses then, and nothing was synced any more | it is left without `--abort`; what was written since stays | `test_a_cut_merge_with_a_conflict_and_somebody_who_writes_on` |
| medium | `kitelife/webapps.py` | the rest after a round could end a little after a quarter hour: the phone woke **at** that quarter hour and asked every second for up to 225 s whether it was over (15 minutes between looks, a round of 80 s or more) | the first quarter hour after it | `test_no_waking_up_into_its_own_rest` |
| medium | Web apps, removal | what WebKit writes after its page has gone (seen on main, 52137245801: 10 s later something was still there) stayed on the phone, signed in or not | looked at three times, and once more at the browser's next start; the folders of those that were removed only | `test_what_comes_after_a_removal_goes_too`, `webapps_test.py` |
| low | The browser, `behind.py` | a look that never ends by a fault of ours would have held up all others, and the browser, for ever; kitelife's own limit only ends its waiting | it is given up half a minute after its limit | read |
| low | Preview | a photo thrown away in the second in which it is still saved came back: the save put it there again | it waits for the save, as on the laptops | read |
| low | Notes | a file of somebody's own called like one of ours (`pages/list.json` with a list in it), changed and not committed, was taken for half written after a cut | whatever can be read is whole | `test_storm.py` |
| low | Calendar | a day of a row of whole days, changed and named by a time in a far zone: leaving it out left out the day beside it | the zone it is written in counts | none of its own |
| low | Task Manager | a start-up switch that could not be saved ended in an exception and stayed turned (`_switches` wraps the handler) | by its number | read |
| - | The repository | 36 files of a test run lay in it (`52061558318/`) | gone | |

## From the image for the first start to the usual one: `sudo kite-usual`
What it is and how it works: [../IMAGE.md](../IMAGE.md), "The development image"; for the owner: [../FIRST-DAY.md](../FIRST-DAY.md), section 8. Decided: not `flash.sh kernel` with a second image (a computer, TWRP, and a second download that has to be of the same commit), but the usual
start-up image in the first image itself, in its `kite-boot` package, written by `kite-kernel` with its checks, copy and trial. What only the first start needed goes when the new one has started, not before.
`kite-kernel` does not offer that package as "a new kernel" as long as the phone has the image for the first start (`kite-dev-key` is there). New at rest: nothing.

**Proven in the machine** (52148570044): offered to nobody before; without a "yes" nothing happens; one command writes BOOT and restarts; after it no package, no port, no key, no door in the firewall; records, account and home as before; nothing half installed; EFS, RECOVERY and SYSTEM byte for byte the same.
In the machine Debian's kernel runs, so the package is made up there; the real one is compared when the image is built: it is that of `boot.conf` and not the one that talks (`check-rootfs.sh`). **Not proven:** that the usual image starts on the phone (nor has the other yet).
The first try (52139623026) was cut off by systemd after 90 s, in the middle of taking a package away, and nobody was left to go on: so the second half lives in the phone's own package, has no time limit, and goes on at the next start.

## Tried or read, and nothing found
- `kite-keyring-first`: runs after the password was right, only for the sign-in; a home that is still shut takes no file (no keyring under a wrong key), an existing one is never touched (a changed or forgotten PIN), and it holds the sign-in up for some 19 s at the very worst, once.
- `_switches`, `_roomy`: every `state-set`, `handler_block_by_func` and dialog of the phone's programs was looked for; Task Manager's was the only one that did not fit.
- SIM lock codes: no code is sent twice, none that is no PIN is sent at all, and a modem that does not answer is not asked again.
- Receiving by Bluetooth: nobody without the open page (obexd refuses without an agent); paired devices without a question, others with one; left, the page is paused and takes nothing.
- Web apps: a jar for each; what `app.js` leaves in a page has no way to its event's name but through a window the page has opened and prepared, and with it a page can say of itself what it may say anyway (after the mend above). Nights with rounds of 20 to 400 s, a clock that is set, no network: never oftener than said.
- Doors in the firewall: what is not of the form is left out, and a door is on its own interface only.
- Wayfire's patches 26, 30, 31, 39, 40 read together: they touch each other nowhere.

## The film `turns`: it was the measure
It took the line between the two coloured bands for the angle. In mid-turn the screen cuts their ends off, on one side more than on the other, and the fading picture's fall out of the count at once. Of pictures drawn by `kite-turn.hpp`'s own formulas it said up to 28° too little. The measure goes by the
direction of the edges now: right within 2° on those pictures, and it notices a new picture that is 10° wrong.

## main's runs of 27 December, 23:30
| | |
|---|---|
| green | Kernel, Modem daemon, Sensor hub, Updates, Phone apps, KiteOS tests, Encryption, Shell and motion, Calls and texts, Mobile data by app, Motion, Background apps; Image, only `services:mobile` 52137664397 |
| Phone screens 52137246113 | a test's false alarm: it looked for the word "kitedate" in an error about `kiteapps`. No screen was drawn in that run. Mended |
| Shell screens 52137246040 | the share sheet was photographed on its way up. It waits longer now |
| Modem link 52137245764 | udev renames the made-up adapter at the moment the test does. The adapter has its name from the beginning now |
| Browser 52137245801 | "removed: ... are gone": above |
| Image, `services:wifi` 52137664378 | the hotel's flow is **seen with the real access point**: the phone says so by itself, the page comes in its own window, let through everything is as before, the card is gone. Red: Settings stayed short, above |
| **Image, whole test 52137245690** | **Not green, as this page said at first: the compositor died in it**, in `every_app` of `otherwise.py`, as Calculator was opened a second after App Centre had been left for Home. The session was gone, and with it the 23 apps after it and aeroplane mode. The run itself was then cancelled at 17:46 UTC, not by this track (it has cancelled nothing; by whom GitHub does not say). How it came to be called green: the list this track watched its runs with left out what was cancelled, and what was no longer on it was taken for good, without a look at the run. Each run called green here has been asked for its result since |
| Image, `services:stress` twice, 52137250675 and 52137254967 | green; the compositor lived through 14 more sign-ins |

## The compositor's deaths, and main d09274401
Cause and mend: [sanitise.md](sanitise.md) (wlroots closes a file twice when Xwayland ends). What this track gave to it: the test machine keeps a record of each crash (`tests/vm/crashes.py`, patch 33: place, memory, registers, words at x0, open files, what epoll waits for), proven by `crash_is_kept`
(52163623782, 52173922130, 52182094360), and the one record there is: **52173737487** (`otherwise_done #3` on 437644812, "failure"), a read through freed memory at libwayland's `event-loop.c:1105`, 22:43:26, with "Restarting Xwayland (lazy)" at 22:43:24.7 and "Starting Xwayland" at 25.4 in the session's log.
The other nine of those ten: "success". Of the two deaths before (52092111093, 52137245690) nothing that was kept mentions Xwayland: the same cause is likely, not shown.

**main d09274401, before the mend**, each "success" as GitHub states it (`gh run view ID --json conclusion`):
| | |
|---|---|
| all 17 workflows | Image, whole 52180794848; Kernel 52180794799; Modem daemon 52180794710; Modem link 52180794722; Sensor hub 52180794877; Encryption 52180794964; Updates 52180794756; Mobile data by app 52180794691; Calls and texts 52180794790; Shell screens 52180794902; Phone screens 52180794771; Phone apps 52180794726; Background apps 52180794970; Browser 52180794823; Motion 52180794800; Shell and motion 52180794922; KiteOS tests 52180794683 |
| `otherwise_done` #11 to #22 | 52180798737, 52180798704, 52180798619, 52180798653, 52180798632, 52180798874, 52180798718, 52180799627, 52180798734, 52180798584, 52180798602, 52180798729: 25 of 25 apps and no check failed in each |

**They prove nothing about the crash**: that main still had the fault, and a run without a death did not say whether Xwayland ended in it. Since 25dd3c0b9 each `otherwise_done` says how often it started and ended. With the mend it may not start at all, and then such a run says nothing about the double close either: that is proven by `--late-x busy`.
The provocations of this track (`dies`, 65 rounds in all) stopped early on a busy machine and at first said PASS all the same: next to no evidence.

## This branch's runs
| | |
|---|---|
| green | Phone screens 52140440220, Shell screens 52140443448, Phone apps 52140454740, Calls and texts 52140446729, Background apps 52140451137, KiteOS tests 52140458390, Modem daemon 52142766792, Modem link 52142774702, Updates 52142766805; with the compositor's change: Motion with the sanitiser 52144655973, Shell and motion 52144659382; on the last state Phone screens 52151366911, Browser, whole 52151370303, `services:mobile` with the hotel 52151356759, `services:wifi` 52151360099; the image for the first start, `only=usual` 52148570044, and `kernel_update` on it 52154974477; the whole image 52151363424 (a66ea023c), 25 of 25 apps |
| laptop, `round` | every step green but `screens2`: a rule in `keys-words-wide.screen` named a time of day and failed after midnight; mended, green by itself. `--short` and `--turns` (with `wrong`: red, as it has to be) by themselves. The browser's pictures do not fit into the laptop's memory beside the rest: GitHub |
| red, and why | `services:mobile` 52139626600 and 52146401080: only the new steps for the hotel, which this test asked for in ways the image does not have (`gtk-launch`; a button of a program without the test's probe): what they are about was green. `services:wifi` 52144663303: the password was typed before its card was there; all after it needs that Wi-Fi. Both green since. `kernel_update` alone on the image for the first start, 52151432656: a file of the test's that another part makes; the kernel was never given up in that run |
| KiteOS's own suite on the laptop | `shell` red: `qpdf` is not in the laptop's test image (`tools/local setup` makes it anew); green on GitHub |

## Read closely
`Caller.call_mm` in `phoneshell/emergency.py`; `sync.py`, `_leave_merge`; `kite-usual`; `ask_laggards` in `kite-motion-phone.hpp`; `behind.py`, `heard_of` and `too_late`.

## Only the phone can tell
1. `kite-usual`, with the phone's own BOOT; how long it takes (the page says two minutes).
2. Whether its modem lets itself be called while it looks for networks. The daemon no longer stands in the way.
3. A hotel: that mobile data comes back as quickly as the modem in software does.
