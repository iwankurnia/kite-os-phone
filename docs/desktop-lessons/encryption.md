# Lessons from encrypting the phone

## An encrypted home without a second password, on a laptop that is installed already
- **What:** KiteOS's installer can encrypt the whole disk, and only then. A home encrypted by the file system (fscrypt, `docs/ENCRYPTION.md`) needs no
  reinstallation, no partitioning and no second password at the start: the sign-in opens it. A stolen laptop shows the system, not the files.
- **Evidence:** `crypt/` works on a real ext4 with Debian's PAM (workflow Encryption: power cuts, damage, full disk). Not tried on a laptop.
- **In kite-os today:** LUKS in the installer (`kiteinstall/planner.py`); nothing for a computer that was installed without it.
- **Change:** a kite-* package from `crypt/` and a page in Settings; large. ext4's `encrypt` feature has to be switched on (`tune2fs -O encrypt`; GRUB reads
  such a file system only if it knows the feature: check before anything else), the home copied (room for it twice), and what lay in the clear stays on the disk
  until it is written over. A laptop that hibernates writes the key to its swap: only with encrypted swap.
- **How to check:** in a VM first; then `kite-crypt status`, a restart, a search of the disk for a known text.

## The login keyring should not depend on a password that can be forgotten
- **What:** whoever resets a forgotten password on a laptop (another administrator) finds the browser's saved passwords shut for good: the keyring still wants the
  old one. On an encrypted home the keyring can have a password of its own that the sign-in hands over (`keyring_from()`, `pam_kite_crypt.c`).
- **Change:** only together with the lesson above; small then.
