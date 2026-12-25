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

## Going on from here (25 December 2026, 20:00)
1. Encryption run 51786856476 (second round's fixes): read it; `login.py` has new checks ("takes its files away", "another account"). The last green one is 51783208226, before that round.
2. **Then start Image on this branch's head** (`gh workflow run image.yml --ref wip/encryption`, 45 minutes). Run 51786443654 is one round of fixes older. Run 51772914971 showed the whole way:
   encrypted by the first start, an alarm before the sign-in, the PIN, the storage searched after switch-off. 51780078696 showed the real alarm stopped on the sign-in screen.
   Never seen green yet: "a forgotten PIN" in the virtual phone (`forgotten()`: it tapped too early, mended), and touch after ten minutes at Home (the screen went off; `prepare.sh` mended).
3. Pictures of `shell-setup-recovery` with its new words, `shell-login-forgot`; `tools/local round`; then tell the main session that it can be merged.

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
Not looked at: that the system's journal holds no numbers or texts. A short third round over `tries.c` and `Card.say` is still due.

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
- Wi-Fi passwords in the clear: they could move into the home, but then there is no Wi-Fi between a restart and the PIN. The owner's decision.
- A phone that is set up already is not encrypted later (room for two homes, and the old data stays on the flash until overwritten): set it up anew.
- A separate, longer password for the first sign-in after a restart with a short PIN for the lock screen would be the best gain against experts; not built.
