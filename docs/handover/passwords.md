# Hand-over: saved passwords in the browser (branch `wip/passwords`, 26 December 2026)

What it is, the decision, whom it does not protect from and what it does not handle: [BROWSER.md](../BROWSER.md), "Passwords". **Nothing of it has run on the phone.**

## Where things are
| File in `kitebrowser/` | What |
|---|---|
| `vault.py` | the file: encrypted, written aside, read back, renamed, one older copy; which login for which host; the strong password |
| `keys.py` | the key in the login keyring, through libsecret. Never makes the keyring ask by itself |
| `share/signin.js` | beside every page and frame, in the world "kite": which field has the finger, what was sent, filling in |
| `signin.py` | what that says, checked against WebKit's address and certificate; whether a sign-in has worked |
| `keeper.py` | the row in the bar's place, the card that asks, the PIN (polkit), the clipboard |
| `passpages.py`, `csvfile.py` | Settings > Passwords; other browsers' files |
| `engine.py` | `without_typed` (what a tab's history is written down without), `_content` and `family` (a window a page opened shares that page's content manager) |

`usr/share/polkit-1/actions/org.kiteos.browser.policy` is the question for the PIN: the shell's own card, PAM, the waits after wrong ones.

## Found on the way in what was there before
| | What | Now |
|---|---|---|
| **high** | **Passwords on the storage in clear:** WebKit's record of a tab, written into `browser.db` for the next start, held each form that was sent (a sign-in's password with it) and each password that "show the password" had made readable | `engine.without_typed`; a restart also asks for such a page anew instead of sending the form a second time |
| medium | "Show the password" also made it part of our own record of a tab's form text | `page.js` remembers which fields were ever one for a password |
| medium | A sign-in form that sends its content in the address put the password into the history and the open tabs | kept without what follows the "?" |
| medium | In a window a page had opened ("sign in with ...") a long press, the bars and "text not sent" did nothing, or counted for the page behind it: WebKit goes on with that page's content manager | `Tab.family` |
| medium | Both handles for choosing words stood in the page's corner when the page answered before they had a size: seen on a slow test machine, likely on the phone | `choose.py`, `places` |
| low | A load that another one had ended could stand there as "cannot be reached" | `_load_failed` |
| medium, laptops | KiteOS's clipboard history kept what password managers copy: Debian's `wl-paste` never says "sensitive" | `kite-clipboard-hook` in our copy; `desktop-lessons/passwords.md` for kite-os |

## My own audit, two rounds
| | What | Now |
|---|---|---|
| high | A site whose field takes 14 signs stopped the browser for good (the strong password was drawn until it did not end in a hyphen, which at 14 it always did) | drawn otherwise; every length from 12 to 23 in the test |
| medium | A page could tell that something is saved: with the row up, its own scrolling did not make the bar give way, and the page's height stayed | the row gives way too; compared in the test |
| medium | A form that sends its content to another site (somebody can put one into a page that takes other people's HTML) was filled in with one tap like any other | the other site is named and a list opens first; refused without encryption; a button's own `formaction` counts too |
| medium | A shown password could be seen in Task view for four seconds after one had left | hidden the moment another window is in front |
| medium | The right file was called lost when just the key's name in the newer one was damaged | the older one's name is tried |
| low | The clipboard's 45 seconds and the PIN's two minutes stood still while the phone slept | the clock that goes on |
| low | An open question ("Save?") kept all passwords in memory after leaving; a sign-in that led nowhere kept its password until the next | forgotten |
| low | "Never here" beside "Update" | gone |

Several of my first tests were good for the wrong reason (a sheet that was still open kept the next ones from filling in anything): each "nothing happens" now has a neighbour where the same gesture does something.

## Independent audit, by somebody who had not written it (26 December 2026)
Each was seen to fail in a test before it was mended, unless it says otherwise; the tests stayed (`passwords_test.py`: "shapes of real sites", "tricks", "a code after the password", "left behind", "the keyring").
| | What | Now |
|---|---|---|
| **high** | **A strong password took the place of the right one for good.** It is kept the moment it is sent; a site that did not take it (name taken, old password wrong), or a page with a name of its choice in the form, left the owner without the password that works | the last six before it stay with each password and can be put back (the second round: one was not enough, a site can refuse two strong ones in a row) |
| **high** | **A sign-in that sends its content in the address** left the password in WebKit's stored pages and its list of icons, and when the server sent one on, in our open tabs as well; from http sites in the history, too (read, not seen) | noticed from the first step of the load; stored pages and icons go five seconds later |
| medium, older than this feature | "Clear browsing data" for the last hour, and forgetting one site, left all stored pages with their addresses: WebKit does nothing there and does not say so | all stored pages go |
| medium | A form that turned to another site between the question and the tap was filled in; one with a picture as a button, or a thirteenth button, that sends it away was not noticed; `mailto:` and the like counted as harmless (read) | looked at once more after the tap; every button; https alone |
| medium | A page could have words of its own offered for saving ("Update the password ...?") without anybody typing: a wrong one over the right one after one tap, and any text in our card; and it could exchange the password after typing | what nobody has typed on a page and we have not filled in is not offered; the password has to be the one that was typed |
| medium | A page that sends a strong password again and again under other names filled the list, one entry and one write each time | one password, one entry, five times at most |
| medium | A CSV file with one quotation mark missing brought in the rest of the file as a password, and one line with too long a password kept all others out; other character sets were guessed without a word (read) | left out, counted and said |
| medium | A forgotten PIN on a phone without encryption: "Open them" for ever, and nothing could be saved again (read) | "Start with none", nothing thrown away |
| medium | The question "Save?" lay over the field for the code that many sites ask for next (read) | it waits for the keyboard to go |
| low | A field made invisible by a filter, a mask or a shape, or under a lid in the same form, was filled in | not |
| low | A field of the page called `parentElement` hung the page | asked past what the page has named |
| low | Banks' text fields with dots by their style were no password: not offered, and their text went into the tab's record | one |
| low | A field for a one-time code took a name; "Not now" was asked again at once by some pages; the end of a very long host was cut off in the card, which is the part that says whose it is; with 5,000 passwords each tap asked the public suffix list 10,000 times; an error after the new file had taken its place was called "nothing was changed" | mended |
| truth | BROWSER.md said that a taken-over page never gets another site's password (it does when it has opened that site's window), and that the list in Settings needs the PIN (names and sites do not) | said |

**Second round, over these changes:** the one before was not enough (above, high); events a page has made up put the row away; coming back to a page on which a password can be read, a picture of it was kept (read; WebKit loaded it anew
in the test); "Start with none" put our file aside even when the keyring's could not be; our script was read from the disk for each tab, so that an update under a running browser would have mixed two versions. **Third:** nothing.

Tried, and it failed as it should: see "hostile pages" and "tricks" in the test: other sites, look-alikes, `xn--`, a dot at the end, frames (foreign, shut off, `data:`), windows a script has written, made-up events, a focus set by a script, leaving for another site
before the tap, lies about the origin, nonsense, http, wrong certificates; reading the page's own world for traces of ours; heights of the page with and without a saved password, also at 160 %.

**One more, on 27 December 2026, by a third person:** [passwords-audit.md](passwords-audit.md): 2 high, 2 medium, 3 low, all mended.

## Only the phone can tell
- (Seen since 27 December in the test machine, [services.md](services.md): it was **not** there on the first day, which is mended; open after the PIN was changed in Settings.) That the keyring is open after the sign-in with the PIN (greetd, `pam_gnome_keyring`), and still after the PIN was changed in Settings; with the encrypted home (`ENCRYPTION.md`), that its password
  comes from the recovery key and outlives a forgotten PIN. In the tests the keyring is a real one, opened by hand.
- The question for the PIN: the shell's card over the browser, its number pad, "Browser wants to show your saved passwords", and that the browser does not count as left meanwhile. Tested here: polkitd, our
  policy, PAM and the count of wrong ones, with polkit's agent for terminals and a rule in place of logind.
- Copy a password, go to another app, paste within 45 s and again after a minute (the browser is paused by then; `kite-rest` lets it go on).
- The row over KiteOS's keyboard under a real thumb, and real sites: ten one uses, sign in, save, sign out, fill in. What is not offered goes on the list "What it does not handle".
- How long the first tap into a field takes until the row is there (15 ms on a laptop).

## Left, and why
- **The list of sites and names in Settings needs no PIN**, as in Chrome: whoever has the unlocked phone in hand sees where its owner has accounts. Decided by the owner (HANDOFF.md).
- **A page can still put words of its own into the question "Save?"** once somebody has typed anything on it (WebKit marks what a script has typed for a page like what a person has). Only for its own site, only after a tap, and the six before stay.
- What is deleted may stay readable in the flash memory itself: with the home encrypted that is nobody's; without, see BROWSER.md.
- **Any program of the owner's can read the passwords**, as with every browser on Linux that uses the keyring. A wall would need programs in sandboxes, or a PIN for each filling in.
- (HTTP sign-in boxes offer what is saved, and the last six passwords stay with each: done since, [browser-rest.md](browser-rest.md).)
- An update of WebKitGTK that changes the form of its record of a tab: tabs then come back without their history, never with passwords; `engine_test.py` ("history survives a restart") fails at once.
- Pictures with the menu on a screen that lies on its side end on the laptop for want of memory, `browser-menu-across` of before too; the new ones open their page directly.

## Tests and runs
`tools/local browser OUT passwords` (or `passwords=hostile,left`, by the names of its parts), `pin`, `screens=pw-`, `tools/local unit tests/browser/test_passwords.py`.
- **GitHub, arm64, all green on 9a6c85e5, with main of 26 December, 05:15, in it: Browser 51856867286** (engine, saved passwords, PIN, every picture, dragging, the whole program, fields, the package). Before the audit: 51836655256.
- Laptop, the same commit: `lint`, `unit` (202) good; `passwords` with one red line, "a certificate that was passed all the same": the page with the wrong certificate had not opened after eight seconds, so nothing was tested there
  (the laptop was full; the same part alone was good afterwards, and on GitHub). `engine`, `pin`, `fields` and the pictures `pw-` were good shortly before the merge.
