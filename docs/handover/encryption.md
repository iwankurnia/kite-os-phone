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
