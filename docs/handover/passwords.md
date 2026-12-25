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

## Only the phone can tell
- That the keyring is open after the sign-in with the PIN (greetd, `pam_gnome_keyring`), and still after the PIN was changed in Settings; with the encrypted home (`ENCRYPTION.md`), that its password
  comes from the recovery key and outlives a forgotten PIN. In the tests the keyring is a real one, opened by hand.
- The question for the PIN: the shell's card over the browser, its number pad, "Browser wants to show your saved passwords", and that the browser does not count as left meanwhile. Tested here: polkitd, our
  policy, PAM and the count of wrong ones, with polkit's agent for terminals and a rule in place of logind.
- Copy a password, go to another app, paste within 45 s and again after a minute (the browser is paused by then; `kite-rest` lets it go on).
- The row over KiteOS's keyboard under a real thumb, and real sites: ten one uses, sign in, save, sign out, fill in. What is not offered goes on the list "What it does not handle".
- How long the first tap into a field takes until the row is there (15 ms on a laptop).

## Left, and why
- **Any program of the owner's can read the passwords**, as with every browser on Linux that uses the keyring. A wall would need programs in sandboxes, or a PIN for each filling in.
- HTTP sign-in boxes, and a "previous password" beside a changed one: not asked for, small.
- An update of WebKitGTK that changes the form of its record of a tab: tabs then come back without their history, never with passwords; `engine_test.py` ("history survives a restart") fails at once.
- Pictures with the menu on a screen that lies on its side end on the laptop for want of memory, `browser-menu-across` of before too; the new ones open their page directly.

## Tests and runs
`tools/local browser OUT passwords` (or `passwords=hostile,left`, by the names of its parts), `pin`, `screens=pw-`, `tools/local unit tests/browser/test_passwords.py`.
- **GitHub, arm64, all green on 9469910: Browser 51836655256** (engine, saved passwords, PIN, 61 screens, dragging, the whole program, fields, the package). Before it 51831692600 and 51833979908, red for one picture each time
  (the test's keyring; the handles in the corner, mended).
- Laptop, on the same commit: `passwords`, `pin`, `engine`, `fields`, `unit`, `lint`, all good; `kiteos shell` (3941) before the last two merges with main.
