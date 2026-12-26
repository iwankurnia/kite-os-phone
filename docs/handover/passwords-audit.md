# Hand-over: saved passwords, the background's leftovers and the rescue mode, by somebody who had written none of it (`wip/passwords-audit`, 27 December 2026)

Two rounds, the second over my own changes. **Nothing of it has run on the phone.** What the saved passwords are and where: [passwords.md](passwords.md) and [../BROWSER.md](../BROWSER.md), "Passwords".
Every fault below was seen in a test on the code of before (main 8a0f9b06) and is not there any more in the same test; the tests stayed.

## 1. Saved passwords
| | Fault, and how one gets there | What it meant | Now | Test |
|---|---|---|---|---|
| **high** | **A file that could not be opened for a moment counted as an empty one** (`vault._read`: too many open files, no memory; brought about in the test, not seen in use). The older copy only helps once | fifty passwords, two sign-ins saved: two left, in the older copy too, for good. Done with the old code | "cannot be read just now", nothing is offered or saved; a broken place on the storage (EIO) counts as damage and the copy is used, which it was not said to be | `test_passwords.py`: three |
| **high** | **A page could ask in another site's name.** A window a page has opened (`noopener`) has its own process, but WebKit goes on with the opener's content manager, so both speak to us through one door and the browser took every word for the front page's. Needs a taken-over process, and one tap by somebody who sees the true site and the true name | the password went to the process behind: the wall between sites did not count here. BROWSER.md said that only a shared process gets it | the page in front is asked whether the question is its own before anything is handed over (`SignIn.give`, `kiteSignin.asks`): some ms after the tap | "another process" |
| medium | A strong password that could not be kept (full phone, keyring that does not answer): "Not saved. Nothing was changed" | the site had it, nobody else did: locked out | says so, and "Save the password?" stays over the page until it is saved | "a new password that cannot be kept" |
| medium | What was typed on a page that was let go went into whatever page came when it was opened again: field by field, by name and place | the first site sends one on to another (or its name leads elsewhere by now), and that one reads a half-written letter, a name, a card's address. Never a password | the same server only, and never without encryption where there was some (`address.goes_on`) | "words for another site", `test_address.py` |
| low | The PIN counted for two minutes, but a page of a password that stayed open showed, copied and changed without end | BROWSER.md said two minutes | asked again | "settings" |
| low | "PIN before filling in": the page had the focus back before the PIN's answer had come, and its new question put the old one away | right PIN, "The page has changed" (a race; brought about in the test) | the question that waits stands | "filling in" |
| low | A page with forms called `createTreeWalker`, `querySelector`, `activeElement`: our part of the page stopped (the page's names stand before the document's own, also in our script world) | nothing filled in; and a password one could read there was not noticed, so a picture of it was kept for the list of tabs | asked past what the page has named | "names of the page's own" |

**Second round, over these changes:** the message about the unsaved password held up WebKit's own call while it stood there: it comes a moment later now. Nothing else.
In the tests: "engine" left its proxy behind, so that "passwords" after it in the same container got no page (`engine_test.py` tidies up now).

Looked at without a finding, by reading and by the tests that were there: the file (nonces, the key's name inside what is authenticated, cut short, a power cut and a full disk at any step); `xn--`, dots at the end, ports, `blob:`,
`about:blank`, `data:`, frames in frames; http by a redirect; leaving between question and tap, during the list and during the PIN; private tabs; web apps (always a row); the clipboard's mark and its 45 seconds over a sleep; tracebacks (they
print code, no values); core files (off here and for the pages' processes); the PIN's question from another program (its answer is for that program); a CSV that is a link, a pipe, or exchanged before "Delete it". Somebody who may write
into the home folder can put an older file back, unnoticed: that is a program of the owner's, which can read them all anyway.

**Left, with the reason**
- A taken-over page whose window shares its process still gets what is filled in there, and one behind a page whose *frame* has the finger can still ask as that frame. The first is how the web's "sign in with ..." works; the second needs a frame
  of the same site in the page in front. WebKitGTK does not say which page a message is from.
- Such a page can also have "Update the password for ...?" offered in the front page's name. It takes a tap, and the six before stay.
- "Bring in from a file" and "Update" change a password without the PIN; the ones before stay. The document says it now.
- An unsaved strong password (above) is in memory only: if KiteOS ends the browser before "Save", it is gone.

## 2. What the background's second audit had changed
Read against Wayfire 0.9 and wlroots 0.18.2: `kite-rest.cpp`, `kite-thaw.hpp`, `cgroups.py`, `service.py`.
| | Fault | What it meant | Now | Test |
|---|---|---|---|---|
| medium | `Life.listen_to`: heard again after having been cut off, kitelife began to pause at once, with the windows of before. A compositor that cuts one off is a busy one, and may not answer how things stand for a while | **the app that had come in front meanwhile was stopped** until the answer came, a second or more | nothing is paused until Home and the windows have been told (`HOME`, `WINDOWS` in `Life.lost`), at the start too | `test_heard_again_but_not_looked_yet` |
| (mine) | first mend: when a window came before the answer about Home, nothing was looked at any more until something happened | apps ran on | the second half of that test |

`kite-rest.cpp`: nothing found. Checked in the sources: who else listens to an inhibitor's end when `take_over` has Wayfire drop its own; what is freed in which order when one ends, the plug-in goes or the program dies; that wlroots looks at `accept`,
not at the whole table, before it trusts a source whose `send` is ours; the second `keep()` of the same source; process numbers of Flatpaks. `cgroups.same_app`: nothing. A process number that comes round again could join two apps; with systemd's limit of four
million (read, not looked at on our kernel) that does not come up in the life of a phone.

## 3. The rescue mode
**It stays as it is.** What somebody with the phone in hand gets from it, next to TWRP and Download mode, what they can plant, and what the owner does after the phone was in other hands: [../ENCRYPTION.md](../ENCRYPTION.md), "What it is worth".
In short: yes, they can plant something that takes the PIN at the next sign-in, in minutes; TWRP gives the same and more with no computer, and Download mode cannot be shut. A lock on our door alone would keep out the owner with a damaged
phone and nobody else. Read, not tried: `init`, `rescue-shell`, `open-home`, `tries.c`. In `open-home` the count in memory begins anew with each call, the one on the storage and its wait by the clock hold; root can take that away, and could
copy the key file to a faster computer just as well.

## Only the phone can tell
- How long the extra question before filling in takes: ask it by feel, tap to letters. On the laptop it cannot be told from before.
- "PIN before filling in" with the shell's real card (the race above).
- kitelife cut off by the real compositor: `journalctl --user -t kite-powerd | grep "asking again"`, and that the app in front goes on.

## Runs
- **GitHub, on 3dd3fa03 (after it only documents):** Browser 52005991025 (engine, saved passwords, PIN, 63 screens without a finding), Background apps 52005994998 (rules, the machine, the phone, five kinds of sleep), KiteOS tests 52005999091: green.
  Shell and motion 52007232355: green. Phone screens 52007228128: all four parts green; the job that puts them together was still waiting for a machine.
- **Laptop:** `lint`, `unit` (277), `browser ... passwords` in two calls, `engine`, `run --does`, the pictures `pw-unsaved` in light, dark and 160 % (looked at). **Not a whole `round`:** eight test containers stood beside mine and a picture took a minute; its pictures
  and touch went to GitHub.
- `tools/local browser OUT passwords="another process,names of the page,words for another,cannot be kept"` are the new parts.

## For another track
`wip/browser-rest` puts saved passwords into the box of HTTP (`sheets._place_of_box`, 34e68ec1): it compares the host only. A page at `https://example.org/` that loads something from `https://example.org:8443/` gets the
box of the second server with the passwords of the first in it. `request.get_port()` has to be the page's, as everywhere else here ("another port is another server"). Read, not tried.
