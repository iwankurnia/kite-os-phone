# Hand-over: encryption (branch `wip/encryption`)

Design, decision and what it is worth: [../ENCRYPTION.md](../ENCRYPTION.md). `wip/mobile-shell` and main are merged in here (25 December 2026).

## Where it is
| | |
|---|---|
| `crypt/src` | `kite-crypt` (root's tool) and `pam_kite_crypt.so`, C, OpenSSL's libcrypto. `ops.c` has every operation from beginning to end |
| `crypt/files` | the package: units, PAM profile, `kite-waiting` (alarms before the sign-in; Python) |
| `kite-mobile/.../kitecrypt` | the screens: step of the first start, page in Settings, recovery key at the sign-in |
| Hooks elsewhere | `kite-setup-apply` (`crypt()`, `encryption`), `phonesetup/{app,words}.py`, `phonelock/screen.py` (`forgot`, `can_recover`, `show_recover`), `phonesettings/pages/security.py`, `kitecalls/{conf,service}.py` (`shut`), `clockdata.py` (no names in the log), `modem/.../sms.rs` (overwrites before it deletes) |
| Image and kernel | `CONFIG_FS_ENCRYPTION`, ciphers built in; `mke2fs -O encrypt`; `image.yml` builds the package |

## Tests
| Where | What |
|---|---|
| `encryption.yml`: `crypt/test/power.py` | real ext4: power cut at every step and every flush (dm-log-writes), damage, full disk, search of the storage; the address sanitiser is in |
| `crypt/test/login.sh`, `login.py` | real account and PAM: sign-in, sudo, passwd, socket, guessing, keyring |
| `tools/local unit crypt/test/test_waiting.py` | what lies in the clear, the waiting home, what is taken over |
| `tests/vm/encryption.py` in the Image workflow | first start, an alarm before the sign-in, the PIN, the storage searched after switch-off |
| `kernel-boot.yml` | the phone's kernel configuration encrypts, with the processor's instructions |
| screens `set-encryption-*`, `shell-setup-recovery`, `shell-login-forgot`, `shell-login-recover` | `tools/local screens OUT encryption recover` |

## Going on from here
The third round is done (below), and a look over its own changes found nothing more. Ready to be merged. On d62a8569, 26 December 2026:

| Run | Result |
|---|---|
| Image 51820422848 | green, 114 checks: the whole way with an encrypted home, two alarms before the sign-in, a forgotten PIN, the storage searched |
| Encryption 51820369153, Updates 51820369344 | green |
| `tools/local round` | green but for one check of `does`: "a task is ended" in Task Manager (its list had moved on), which this branch does not touch |

After the merge on main: the Kernel workflow (the configuration has `CONFIG_FS_ENCRYPTION`; the image test runs on Debian's kernel), then Release, which now builds `kite-crypt`: that has not run yet.

## Audit of my own work (as somebody new, 25 December 2026)
Found by running it and by reading it again, all mended; the independent one below found more:

| | Fault | What it did |
|---|---|---|
| High | With a guard that could not answer, the socket went on without one | any program of the owner could guess the PIN without waiting |
| High | Counting and trying were two steps | eight tries at once counted as one |
| High | The login keyring hung on the PIN | after a forgotten PIN the browser's saved passwords were shut for good |
| High | `create --fresh` threw an encrypted home away at any time | now only while the first start is not over; `create` refuses while the person runs programs |
| Medium | `passwd` failed for somebody whose home is not encrypted | |
| Medium | An alarm's name stood in systemd's log, a text's words in free blocks | read from the storage without any PIN |
| Medium | Do not disturb was not known before the sign-in | calls at night after a restart |
| Medium | Calls missed before the sign-in were in the log, but nobody was told | |
| Medium | A full phone could not keep a new PIN after a forgotten one | 64 kB are kept free for it |
| Low | "Damaged" was said when only the second copy could not be mended; questions to the socket held up the sign-in's drawing; large words pushed keys off the screen | |

## Audit by somebody else (the same day, by reading; everything mended in the commit "the ten findings of an independent audit")
| | Fault | What it did |
|---|---|---|
| High | Wrong PINs were counted by whoever asked. `passwd` did not, polkit's helper into a file of the owner's | a program of the owner's guesses a six-digit PIN in a night, and has root and the recovery key. Now `kite-crypt` counts itself (`tries.c`) |
| High | A failed sync after the exchange of the homes was taken for "nothing happened" | both homes and the key deleted |
| Medium | A PIN that could not be checked counted as a wrong one; eight silent connections kept the lock screen out | |
| Medium | Key files were looked for by the account's name and number | a renamed account: "damaged" |
| Medium | The first start promised more than six digits hold | it says so now |
| Low | A hash left in `/etc/shadow-` after a failed first try; key files not overwritten when an account goes; a new key file taken for not written when only its sync failed; an alarm switched on again by an older copy | |

**Second round, same day:** two of the fixes did not hold. A caller's limits (`RLIMIT_FSIZE` 0) switched the count off; another account's guesses shut the owner out.
Also: "could not be checked" looked like a wrong PIN on the pad; `create` could take a renamed account's key files. Mended in "second round of the independent audit".

**Third round, 25 December 2026, evening, by somebody who had written none of it.** No finding was critical; the two that were high did not lie in `crypt/` itself.

| | Fault | What it did | Now, and its test |
|---|---|---|---|
| High | "Slide to stop" let go of its own finger from the second time in a program on (`callscreens.Slide`; GTK's press of it was taken back by the kit) | a second alarm before the sign-in could not be stopped and lay over the PIN until it snoozed itself after five minutes. Found by the Image test, once its own alarm rang | taken in the capture phase (3a2372ec, on main ahead of this branch); a volume key snoozes there too, and an arrow leads to the PIN while it rings; `behave.py` "drags", `lock/try.py signin` |
| High | A release (`release.yml`) did not hold `kite-crypt`, and its version did not rise with the others | no fix of the encryption would ever have reached a phone | built and asked for there; `+phoneN` in its version |
| Medium | The waits ran by the time of day, which comes from any network, unsigned | somebody with the phone in hand and a Wi-Fi network it knows ends each wait by putting the clock forward | seconds since the start, in memory (`tries.c`); `power.py`, "the waits and the clock" |
| Medium | `kite-crypt` ran in its caller's control group, which belongs to the owner's programs, while it held the person's lock | a program starts `su`, freezes the group: no unlocking until a restart | it leaves the group (`apart()`), and nobody waits for the lock longer than 90 s; `login.py`, `frozen()` |
| Medium | On a kernel without fscrypt an encrypted home looked like a plain one | the start tidied `.next` key files away; right after the first start's exchange those are the only ones. The sign-in said "wrong PIN" | `HOME_ODD`: nothing is touched and it is said; `power.py`, "a kernel that knows nothing" |
| Medium | The first start's second try: `create` fails while the home is encrypted already, then a password was put into `/etc/shadow` | a phone that takes neither the new PIN nor says why | refused in words, unless it is the PIN of before; `test_apply.py` |
| Medium | Both key files damaged while the phone is open: only the journal knew. Changing the PIN then said "the current password is not right", also with a full storage | the last moment to copy the files went by | Settings says it, `passwd` and Settings say what is true; `test_crypt.py`, `login.py`, screen `set-encryption-damaged` |
| Medium | `kite-call-screen` without a display, before the first sign-in, was started again without end after an alarm or a call | the processor busy all night | `ExecCondition`; `test_crypt.py` |
| Medium | A PIN changed with `passwd` in the terminal: the lock screen went on showing keys for the old number of digits | eight digits cannot be typed on a pad that ends at six ("Use a password" was the way out) | the file written last counts; `test_shell_rules.py` |
| Low | A change of the PIN that ended half way left the old one valid on the lock screen until the restart | | the quick check goes first; `power.py`, "killed at N of a change" |
| Low | `passwd` that takes longer than 30 s: "not changed", though it may be | | "try both" |
| Low | No way to the files when KiteOS does not start any more, though the storage is sound | | `open-home` in the rescue mode; `login.py` |
| Low | Three things in the clear, or not counted, that ENCRYPTION.md did not name | | named there: faces and fingers, what other apps write into the log, the PIN's hash on a phone that is not encrypted |

Looked at without a finding: limits, signals, environment, terminal, other accounts, namespaces and setcred as ways round the count; `seteuid` in the shell's PAM profiles (the script's paths lie in a
folder of root's; the person's own copy only shows); what KiteOS's programs write into the journal (no numbers, no texts); command lines; core files (systemd switches them off, and the image may not
have systemd-coredump); swap (memory only); power cuts, a full disk, damaged files (every step and every flush).

## Not proven
- **The phone itself:** how long the PIN takes (made for 1.5 s; `journalctl -t kite-crypt` says it at each first sign-in), speed and battery with an encrypted home, whether memory survives a forced restart.
- What the flash controller keeps of overwritten blocks: cannot be seen from Linux.
- Real calls and texts before the sign-in (no modem in QEMU); the card in the first start (tested without a real one).

## On the phone
1. After the first start: `kite-crypt status NAME` (as root): `encrypted=yes`, `keyfiles=2`. `dmesg | grep fscrypt`, `grep -A3 'xts(aes)' /proc/crypto`: `xts-aes-ce`.
2. Restart, sign in: `journalctl -b -t kite-crypt`. Speed: `cryptsetup benchmark -c aes-xts -s 512`.
3. An alarm in five minutes, restart, leave it at the sign-in. Then a call and a text from another phone there.
4. **Before anything of value is on it:** a wrong PIN, "Forgot your PIN?", the recovery key.
5. `kite-crypt lock` is for the switch-off only: on a running phone it shuts the home under your apps.

## Open, with the reason
- Decided by the owner, so not open: Wi-Fi passwords stay in the clear, one PIN for both (ENCRYPTION.md, at the top).
- **A phone that is not encrypted** (its storage cannot, or it was set up before): the PIN's hash is in `/etc/shadow` and `unix_chkpwd` checks it for the owner's programs without a count.
  Only a PIN that is not kept there helps, which is what encryption does.
- A program of the owner's that guesses wrong PINs makes the owner wait, too. Seen from the phone the two are the same.
- After a restart the rest of a wait is taken from the clock: a clock put forward and a restart end it. One restart for each try, that is years for six digits.
- A phone that is set up already is not encrypted later (room for two homes, and the old data stays on the flash until overwritten): set it up anew.
