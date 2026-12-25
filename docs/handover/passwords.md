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
