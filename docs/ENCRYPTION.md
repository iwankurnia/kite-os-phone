# Encrypting a person's data

Design of 25 December 2026, and what was built from it (`crypt/`). What is proven and what is not: [handover/encryption.md](handover/encryption.md).
**Nothing here has run on the phone.**

**Decided by the owner on 25 December 2026:**
- **Wi-Fi passwords stay outside the encrypted home.** The phone is online before the first PIN after a restart (updates, the right time). The price: whoever copies the
  storage of the switched-off phone reads the names and passwords of its networks, without any PIN. Whoever lost the phone changes the password at home.
- **One PIN for both**, the first sign-in after a restart and the lock screen; no separate long password. The price is the table under "What it is worth": six digits do not hold against
  an expert who has the phone. Whoever wants that chooses a password instead of a PIN, and types it each time.

## Decision
**The file system encrypts the owner's home folder (ext4, fscrypt v2), unlocked by the first sign-in after a restart.** Not the whole partition.

| | Whole partition (LUKS), unlocked in the start-up image | systemd-homed | Files, fscrypt v2 |
|---|---|---|---|
| Rings, wakes, takes emergency calls before the sign-in | **No**: nothing runs until the PIN is typed | No: the home is not there, and neither are its services | **Yes**: the system runs, only the home is shut |
| Typing the PIN | a second keypad, touch driver and font in a start-up image that is one shell script | sign-in screen | sign-in screen |
| What is hidden | everything but the start-up image | contents and names | contents and names; not sizes, dates, how many files, nor the system |
| Fits | a new way to start | takes over accounts; its fscrypt part uses the old v1 policies and PBKDF2 with 65,535 rounds [1] | ordinary accounts and PAM |
| Speed | the same processor instructions do the work | same | same |

The first row decides. Android went the same way for the same reason ("Direct Boot") and allows whole-disk encryption no longer [2].

**Why not Debian's `fscrypt` and `libpam-fscrypt`:** they are sound, but the PIN's hash stays in `/etc/shadow`, where it is far cheaper to guess
than their own argon2id (their README says so [3]); for a PIN that decides everything. They keep one copy of the key's file, and would need as much around
them as we wrote. The encryption itself is the kernel's in both cases. Ours is a tool of about a thousand lines over three ioctls and OpenSSL.

## Keys
```
recovery key: 30 random characters (150 bits) + 2 to check typing     on paper or card; it alone opens the phone
   |  HKDF-SHA512                                                      `-- wrapped with AES-256-GCM under argon2id(PIN, salt)
master key (64 bytes) -> kernel: AES-256-XTS contents, AES-256-CTS names      in /var/lib/kite/crypt/NAME.key and a second copy
```
- **The recovery key is the root of everything**, not a second lock: with both key files gone it still opens the phone, and the kernel's own identifier in
  the folder says whether it was typed right. The price: it cannot be exchanged for another without encrypting everything anew.
- **The PIN is checked by opening the key file. Its hash is on the storage nowhere:** `/etc/shadow` has `*`. After the first sign-in the lock screen, sudo and
  the system's questions are answered from a quick check that exists in memory only (`/run`), so unlocking the screen does not take a second.
- The login keyring (on it hang the browser's saved passwords) gets a password derived from the recovery key, not the PIN: it stays open when a forgotten PIN is replaced.
- **Wrong PINs** are counted by `kite-crypt` itself, whoever asks (lock screen, sudo, su, passwd, polkit): five are free, then 30 s, 1, 5, 15, 30 minutes and an hour for each further
  one. A try counts before it is made. The waits run by the time since the start, not by the clock, which any network can put forward; after a restart what was left of the wait goes on by the
  clock, never longer than the wait itself. Another account's tries count for themselves. A program of the owner's that guesses shuts its owner out, too, for as long as the wait;
  after a restart the recovery key opens at once.
- argon2id: at most 256 MiB, at least 64 MiB and three passes, measured on the phone when the key is made so that one try takes it a second and a half.

## What it is worth, plainly
Somebody who takes the phone **switched off** can copy the storage (Download mode, TWRP) and guess the PIN on computers of their own; the waits after wrong PINs count only on
the phone. An estimate at argon2id's lowest cost, from memory bandwidth and a measurement (160 ms on one core of a laptop's i5): some 25 guesses a second on a PC, about 1,000 on a large graphics card.

| Secret | PC | One graphics card |
|---|---|---|
| 6 digits | hours | **under an hour** |
| 8 digits | a month or two | a day |
| 10 digits | ten years | months |
| 8 random letters and digits | thousands of years | a century |
| four random words | for ever | for ever |

So a PIN of six digits keeps out a finder, a thief, a repair shop and a curious person with TWRP: **not** a laboratory, the police or anybody who knows this page. A password of
ten or more random characters does. Settings says it in those words.
- **Switched on and locked** (after the first sign-in) the key is in memory, as on other phones: the lock screen and the kernel protect the data, the encryption
  does not. A forced restart may leave memory readable to whoever starts a kernel of their own at once; the boot loader is open (our configuration has neither `/dev/mem` nor `/proc/kcore`, but its root may load a module). Switch it off before a border.
- **Somebody who had the phone in hand and gave it back** may have changed the system, so that it writes down the PIN. Nothing here notices: no verified start.
  It takes a few minutes and a cable, and there are three doors, all open to whoever holds the phone:

  | | What it takes | What it gives |
  |---|---|---|
  | TWRP (RECOVERY) | two buttons; its own files and terminal on the screen, no computer | root over everything, the EFS and the radio's partitions too |
  | Download mode | two buttons, a computer | any kernel, any TWRP |
  | KiteOS's rescue mode | Volume up during the start, a computer | root; all partitions but KiteOS's are locked at first, which root can undo |

  **Decided (audit of 27 December 2026): the rescue mode stays as it is.** It gives less than TWRP and asks for more. A PIN before it would shut out the owner whose files are damaged, which is what it is
  for, and nobody else. The same for a mark "the rescue mode was opened" on the sign-in screen: root removes it, TWRP leaves none, and writing one means mounting a storage that may be damaged. What would
  help is a start that checks what it starts, and S-Boot has none for a system of one's own.
  **So, after the phone was in hands one does not trust: do not type the PIN.** Copy nothing from it by its own programs; write TWRP, BOOT and the system anew from the laptop
  (PREPARE-PHONE.md, from step 4 on). The home is gone with that: a backup is what one goes back to. Whoever did type it has given it away.
- A program that runs as the owner sees everything, as before, and can read a PIN that is typed.

**Nothing of the chip is bound in.** What Linux can read (chip number, eMMC serial number) anybody with the phone can read too. The hardware that could help is
Samsung's: the eMMC controller's FMP block has a bit for a key in fuses, but its registers belong to the secure world (`SMC_CMD_FMP_*` in Samsung's `include/linux/smc.h`), its
commands are undocumented, the TrustZone system of these phones has been broken repeatedly [4], and a mistake would lose the data. Not a six-digit PIN's rescue.

## Speed and battery
Contents go through the processor's AES instructions (`CRYPTO_AES_ARM64_CE_BLK`): expected to be faster than the eMMC, which reads some 250 MB/s; not measured. Only the
owner's files pay.
**Mainline drives no inline encryption here**: `dw_mmc-exynos.c` sets the block to pass through (`dw_mci_exynos_config_smu`) and has no crypto part, so the kernel does it
in software (`blk-crypto-fallback`); a driver that learned it one day would be used without a change of the files. To be measured on the
phone: `cryptsetup benchmark -c aes-xts -s 512`, and one hour of video with and without. Nothing runs at rest.

## Before the first sign-in
The home is shut, so a **waiting home** lies over it: a small folder in memory (tmpfs) at the same place, mounted at the start and gone with the sign-in.
- **What it needs lies in the clear** in `/var/lib/kite/waiting/UID`, copied there whenever it changes: times, days and sound of the alarms and running timers (no names), ring mode, loudness,
  ringtone, Do not disturb; and a copy of the half minute of a song that somebody made their ringtone, text or alarm sound, under a name of figures: whoever has the storage can listen to it. Nothing else.
- **Calls** ring with their number (names are in the home); the sign-in screen answers. They are in the log after the sign-in. **Texts** sound, stay with the modem's
  daemon and are read after the sign-in. **Alarms** ring. **Emergency calls** need nothing of the home. Blocked callers ring, too; with Do not disturb on, favourites do not,
  as nobody knows them yet, but who calls twice does. "Remind me" waits for the sign-in.
- **An app that writes then** writes into memory. What calls and the clock wrote is taken over; anything else is lost at the sign-in, by design: it can neither
  damage the real files nor put anything on the storage. No app is started before the sign-in. A battery that dies while waiting loses the list of calls missed since the restart.
- **The phone sleeps** there by the rules of a session and wakes for all of this (BACKGROUND.md, "Before the first sign-in").
- Face and finger do not sign in after a restart: only the PIN has the key.

## What stays in the clear
The system and which apps are installed; the name, picture and wallpaper of the sign-in screen; how many digits the PIN has; **Wi-Fi passwords** (`/etc/NetworkManager`), VPN and paired
Bluetooth devices; a face or finger that was added; **emergency information, if somebody writes it and shows it** (`/var/lib/kite/help/UID`, for its owner and the sign-in's account: whoever has the phone reads
it on the screen anyway; the page where it is written says so); the system's log (KiteOS's programs write nobody's number and no text into it, but times, networks and app names; what other
apps write is up to them; there are no memory dumps of programs that crash); the SIM's IMSI in the modem's data, Wi-Fi addresses; queued print jobs; **texts between a
restart and the sign-in** (`/var/lib/kite-modem/sms`; later ones pass through it within a second and are overwritten); the alarm times above; memory cards and sticks. In the home: sizes, dates and number of files.
Swap is compressed memory only and never reaches the storage.

## PIN, power and mistakes
- **Changing the PIN** wraps the same key anew: a second, whatever the phone holds. The new key file is written beside the old, synced, renamed, read back and opened, then the
  second copy. A power cut leaves the old PIN or the new one, never neither. Old copies are overwritten, but flash memory may keep them: after a PIN that somebody knows, that somebody may still try it.
- **Forgotten:** the recovery key on the sign-in screen, and a new PIN. Without either the data is gone; the phone can be set up again.
- **A full phone:** 64 kB are kept free for a new PIN. Should they be gone too, the old PIN stays and the screen says so; with the recovery key the phone opens and says that the new PIN holds until
  the restart.
- **Damaged:** both copies carry a checksum, are compared at each start and mended from each other. "Damaged" is said as such and never as "wrong PIN". When both are damaged while the phone is open, Settings says it: the last moment to find the
  recovery key or to copy the files.
- **A kernel that cannot encrypt** (an older one, a mistake in a build): nothing is touched, the sign-in says that the PIN could not be checked, and the right kernel opens the home again.
- **KiteOS does not start any more:** the rescue mode (`IMAGE.md`), then `mount /dev/disk/kite /sysroot` and `open-home`: it takes the PIN or the recovery key, and the files can be copied.
- **An update** replaces the program and the PAM module, each in one step. The package refuses to be removed while a home needs it.
- **First start:** the folder is made beside the home, filled, locked, opened again with the PIN from both files, and only then exchanged with it in one step. Before it nothing is lost, after it
  everything is done. If it fails (no room, no support) the account is made without encryption and the screen says so.
- **Switching off** takes the keys out of the kernel after the last program of the owner has ended.
- A phone set up before this, or whose storage cannot encrypt, stays as it is; Settings says "not encrypted" and that it takes a new set-up. **There the PIN's hash is in `/etc/shadow`, and a
  program of the owner's can try PINs without any wait** (`unix_chkpwd`, `passwd`): PAM's own check, which nobody counts.

## Sources
[1] systemd, `src/home/homework-fscrypt.c`. [2] source.android.com, "File-based encryption". [3] github.com/google/fscrypt, README, "the security of login protectors".
[4] Black Hat USA 2019, Peterlin and others, "Breaking Samsung's ARM TrustZone"; blog.quarkslab.com, "A deep dive into Samsung's TrustZone". Kernel: `Documentation/filesystems/fscrypt.rst`
(threat model), `drivers/mmc/host/dw_mmc-exynos.{c,h}` (`MPSCTRL_USE_FUSE_KEY`, of older Exynos chips); Samsung's 4.4: `include/linux/smc.h`, `drivers/crypto/fmp`, `exynos7885.dtsi` (`fmp_0`).
