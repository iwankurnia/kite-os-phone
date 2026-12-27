# Hand-over: web apps as on the laptops (branch `wip/web-apps`, 27 December 2026)

Design, reasons, numbers: [WEBAPPS.md](../WEBAPPS.md). **Nothing of it has run on the phone, and no real account was signed in to.**

## What was wanted, one by one
| | Now |
|---|---|
| Adding | Web Apps in Start, App Centre, Settings > Apps, and "Install as an app" in the browser's menu: an address or one of twelve services; name and icon looked up, or one's own |
| A sign-in of its own | the default, with the site's cookies from the browser's page it is made from; together with the browser is a choice |
| In the background | Off, Now and then (an hour), Stay connected, for each; one round for all at a shared check-in; the page says what it comes to |
| Messages | under the app's name and icon; a tap reaches the page that sent it, or opens its address |
| Sharing, badge, removal, those of before | `share_target` (GET); "3 unread" from title or badge; all data goes; the first version's become apps "together with the browser", Home's icons follow (`moved.names`) |
| The traps | hidden and without focus, first animation frames, half emoji, CLOCK_BOOTTIME, a network that is not there yet, sites that reload themselves: each has its test, but the last two only with a played clock and network |

## Found on the way, mended
- A page behind another window counts as seen in WebKitGTK and says nothing: it leaves its window while it is looked at.
- A view without a window is 0 wide. A page's own service worker's messages were shown by WebKit as the browser's.
- An app's page never had the focus until it was touched, so a chat in front told what one was reading.
- outlook.live.com takes 1.7 GB and more, seen or not: unseen it is ended at 600 MB. **In a window nothing stops it**, in the browser neither: memory.py lets tabs go, not the one in front.
- Teams turns phones away; WhatsApp is too wide.

## Changes in others' areas
- `kitewebapps` (laptops' library): `share.py`; `store.HOST`, `STARTS`, `RESTS`, `shared`, `wide`; `rules.REST_*` from it. Without `host.json` it does what it did.
- **Audited browser code:** `engine.py`: `Own`, `Tab.store`/`context`/`own`, `_context(data, own)`, `bring_cookies`, `is_strict(..., own)`, a sign-in box without a window is refused, notifications of a page that works unseen are allowed when its app may. `signin.py`, `vault.py`, `keys.py`, `keeper.py`, `shut.py`: untouched.
- `kitelife`: `webapps.py`; `sleeper.next_checkin`/`check_in`, `service.facts`, `SetPolicy`, `CheckWebApp`; `policy.Facts.connected`. `phoneshell`: `noteserver.invoke` (an address counts), `arrange.renamed`, `share.web_takers`.

## Left, with the reason
- A message a **service worker sends by itself** comes under the browser's name: WebKitGTK tells no one (`NotificationService`). Without push nothing wakes a worker.
- **Signing in to WhatsApp or Telegram once more** when the app is made from a page one is signed in to: WebKitGTK hands out cookies, not a site's other storage.
- A site that leads to another name at once (bbc.co.uk) has the bar: the rule that a window says where one is stands above it.
- The bytes a look has loaded are not told: WebKit counts what came from its own cache as well.
- `wip/laptops-24` is merged up to 394efa99a: merge that branch first.
- KiteOS's shell tests in `tools/local`: some of Preview's are red, because the laptop's test image has no `qpdf` yet (`tools/local setup` makes it anew). On GitHub all are green.

## Runs
| | |
|---|---|
| GitHub, arm64: engine, what a page is kept from, printing and downloads, passwords, PIN, 79 pictures, fields, the package | [52123252593](https://github.com/iwankurnia/kite-os-phone/actions/runs/52123252593): green but for two. The second try of a site that does not answer: mended, web apps green in [52128963030](https://github.com/iwankurnia/kite-os-phone/actions/runs/52128963030). `browser-held` at 160 %: the test's compositor went away once; the same picture was good on the laptop afterwards |
| GitHub: kitelife in the machine | [52123259560](https://github.com/iwankurnia/kite-os-phone/actions/runs/52123259560): the chat green, "pasting from a paused app" red once; green by itself in 52129025075, and in the full run before (52114956236). **Not explained** |
| GitHub: KiteOS's own tests | [52123256155](https://github.com/iwankurnia/kite-os-phone/actions/runs/52123256155), green |
| Laptop, `tools/local round` | the round itself ended red; each red step was repeated by itself and is green, but for the last, `kiteos`: 55 tests of Preview's PDF forms and signatures (no `qpdf` in the image, above). Green when repeated: `typing`, `turns`, `deaf` (they ran with main's compositor plug-ins, which are older than this branch: build one's own first, `tools/local plugins`), `touch` ("after a long press only the menu opens", once), `first` (one movement 12.6 ms late, on a busy laptop); `unit` and `screens1` (four findings right to left) came with the laptops' merge and are gone with its newer commits |

## Read closely
`engine.Own` and `Tab.store`; `share/app.js` (runs among an app's own scripts); `behind.Page.finish` and `Behind._rest` (when the browser may end); `kitelife/webapps.py`, `_next` and `no_network` (that it never asks in a circle).
