# Getting the Galaxy A8 (2018) ready for KiteOS

For the SM-A530F ("jackpotlte") and a laptop with Linux (Debian or KiteOS). Follow the steps in order: backing up needs
a recovery, a recovery needs the unlock, and the unlock wipes the phone.

**Nobody has done these steps for KiteOS yet.** Words in *(brackets like these)* say where a step comes from:
*(checked)* = read in the file or program itself, *(two sources)*, *(one source)*, or *(not verified)* = from general
knowledge of Samsung phones of that time. When the phone shows something else than written here, stop and ask.

## The points of no return

| Step | What cannot be undone |
|---|---|
| 3 | Everything on the phone is erased |
| 5 | Knox is tripped for good (0x1): Samsung Pay, Secure Folder and Samsung's warranty end, also after going back |
| 8 | From here the phone starts KiteOS, not Android. Android comes back with "Going back" at the end |

One thing would be truly bad: losing **EFS**. It holds this phone's IMEI and network calibration; nobody can make it
again. Nothing below writes to EFS, and step 6 makes a copy.

## What you need

- The phone with Samsung's **Android 9**. KiteOS takes the firmware for Wi-Fi, Bluetooth and sound from Android's own
  partition, so Samsung's Android must be on the phone. Not LineageOS or another ROM: put Samsung's back first.
- A USB-C cable that carries data, plugged into the laptop directly.
- Photos and files copied off the phone. They will be gone.
- On the laptop (this installs programs: your decision): `sudo apt install adb heimdall-flash zstd`

## 1. Look first (changes nothing)

1. Settings > About phone > Software information. Write down the build number (it begins with `A530F`), the baseband
   version and the CSC. The last firmware was `A530FXXULCUK6`, Android 9 *(checked: a copy of that firmware)*.
2. The fifth character from the end of the build number is the bootloader's generation (`L` in `A530FXXULCUK6`).
   Generations count 1 to 9, then A, B, C and on. Samsung's loader never goes back to an older one: whatever firmware you
   put back later must have the same or a later one *(one source; how the build number is read: not verified)*.
3. Take out the memory card.

## 2. Sign out of your accounts

1. Settings > Lock screen and security: set the screen lock to **None** or **Swipe**.
2. Settings > Cloud and accounts > Accounts: remove **every Google account**, then the **Samsung account**.
   Otherwise the phone asks for them after the wipe and stays locked until you give them (FRP lock).

## 3. OEM unlocking — **point of no return: erases the phone**

1. Insert a SIM card and connect to Wi-Fi.
2. Settings > About phone > Software information: tap **Build number** seven times.
3. Settings > Developer options: is there **OEM unlocking**?
   - **Yes:** switch it on. The phone may ask to delete everything; agree. *(LineageOS says so for other phones with
     this processor; on this model not verified. If it erases nothing now, take it that step 5 will.)*
   - **No:** the phone is in Samsung's waiting time ("Prenormal"). Leave it switched on, with the SIM card in and
     connected, for **7 days (168 hours) without a restart**. Settings > About phone > Status shows how long it has
     been on. Then look again *(two sources; some people report waiting longer)*. Do not try to get round it.
4. After an erase: go through Android's setup, skip every account, connect to Wi-Fi, open Developer options again and
   see that **OEM unlocking is still there and on**. Switch on **USB debugging** too.

## 4. Look at Download mode (changes nothing)

1. Switch the phone off, cable out.
2. Hold **Volume down + Volume up + Power** until a blue warning screen appears *(one source; another guide says Volume
   down + Power, so try that if nothing happens)*. Press **Volume up** once to go on.
3. Read the small text at the top left:
   - `FRP LOCK: OFF` and `OEM LOCK: OFF` — good.
   - `RMM STATE: Prenormal` or `KG STATE: Prenormal` — **stop**: back to step 3, the 7 days.
   - `KG STATE: Locked` — **stop** and ask.
4. Connect the cable and type on the laptop:

   ```bash
   heimdall print-pit --no-reboot > ~/a8-pit.txt
   ```

   This only reads the list of partitions. Look for `RECOVERY` in it: its size in blocks of 512 bytes should be 77824
   (38 MiB) *(from an Android device tree, not from a phone)*. **If it is smaller than 75213, stop**: the recovery of
   step 5 would not fit.
5. To leave: hold **Volume down + Power** for about 8 seconds.

## 5. TWRP into RECOVERY — **point of no return: trips Knox**

1. Download `twrp-3.6.2_9-0-jackpotlte.img` from TWRP's own page, <https://dl.twrp.me/jackpotlte/>.

   Take **3.6.2, not 3.7.0**. The 3.7.0 file has 40 390 672 bytes, more than the 39 845 888 of the partition; 3.6.2 has
   38 508 560 *(file sizes checked)*. TWRP's kernel also holds two firmware files KiteOS needs *(checked)*.
2. Check it. The line must be exactly this one *(the maker's own number, compared with the file)*:

   ```bash
   sha256sum twrp-3.6.2_9-0-jackpotlte.img
   # 7e6a5643f79e6e441a12cae9a97521dd58389048fec0f0dc375029d40a07f9fa
   ```
3. Start Download mode again (step 4, points 1 and 2) and connect the cable.
4. Read the next point first; you will have to be quick. Then:

   ```bash
   heimdall flash --RECOVERY twrp-3.6.2_9-0-jackpotlte.img --no-reboot
   ```

   `RECOVERY`, nothing else.
5. **Do not let Android start now**: it would put Samsung's recovery back, and may begin the 7 days anew.
   Take the cable out. Hold **Volume down + Power**; the moment the screen goes black, let go and at once hold
   **Volume up + Power** until TWRP shows *(one source)*.
   - Android started after all? Switch it off, then repeat this step from point 3.
6. TWRP asks about the system partition: choose **Keep Read Only**. Do not "swipe to allow modifications", do not
   install anything offered in guides on the web (RMM bypass, no-verity, Magisk): KiteOS needs none of it.

## 6. Back up — nothing else happens before this is done

<!-- docs/MODEM.md refers to this step by its number -->

1. In TWRP connect the cable. On the laptop, in the folder of this repository or of the KiteOS image:

   ```bash
   adb devices                              # one line that ends with "recovery"
   tools/flash/backup.sh ~/a8-backup-1      # next to the image: ./backup.sh ~/a8-backup-1
   ```

   It copies every partition except the large Android ones, among them EFS, CPEFS, RADIO, PARAM, BOOT and RECOVERY
   (and SEC_EFS, if this phone has one), and compares checksums on the phone and on the laptop. It only reads.
2. It ends with `Done`. If it stops with an error, **do not go on**.
3. Copy the folder to a second place, such as a USB stick, and check it there: `sha256sum -c SHA256SUMS`.
4. The folder is this phone's identity. Never put it on GitHub, in a chat or unencrypted in a cloud.

## 7. Erase Android's data

In TWRP: **Wipe > Format Data**, type `yes`. Then **Reboot > Recovery** (not System). Without this the partition stays
open as an encrypted disk and the next step refuses to write to it.

## 8. Write KiteOS — **point of no return for Android's data; the phone now starts KiteOS**

1. Unpack the KiteOS image and go into its folder. Charge the phone to 40 % or more.
2. Only look: `./flash.sh check . ~/a8-backup-1`. It must name the Galaxy A8 and the partitions BOOT and USERDATA.
3. Write: `./flash.sh install . ~/a8-backup-1`. It says what it will do and waits for the word `ERASE`. It takes some
   minutes, reads everything back and ends with `Done`. **If it stops, leave the phone on in TWRP** and run it again.
4. In TWRP: **Reboot > System**. The first start takes a minute or two longer. KiteOS asks for the country, the network
   and an account.

If it does not start: after three failed starts the phone offers a rescue mode by itself (Volume up). To get out of
anything, hold **Volume down + Power** for 8 seconds, then at once **Volume up + Power** for TWRP.

## Going back

**To Samsung's kernel only** (TWRP, step 6's backup): `./flash.sh restore-boot ~/a8-backup-1`.
Android itself (SYSTEM) was never touched. In TWRP: Wipe > Format Data, then Reboot > System *(not verified: Samsung's
Android may refuse to start while TWRP is in RECOVERY; then do the next part)*.

**All of Samsung's firmware:**

1. Get the full firmware for the SM-A530F and **your own CSC** (step 1). Samsung offers no download; programs such as
   `samloader` take it from Samsung's update servers *(not verified for this model)*. Files from other sites are at
   your own risk. The bootloader's generation must be the same or later than the one you wrote down.
2. Samsung's tool, Odin, needs Windows. Put the files in `BL`, `AP`, `CP` and **`CSC`** (not `HOME_CSC`) and leave
   every option as it is. **Never tick "Nand Erase" or "Re-Partition"**: they can destroy EFS.
3. Knox stays tripped. Leave OEM unlocking on until Android runs well; switching it off with anything not Samsung's on
   the phone locks it.

**If the phone shows no IMEI or no network afterwards:** do nothing more and ask. The backup's `EFS.img` is what is
needed then, and writing it back is a step of its own, not in these scripts on purpose.

## Where this comes from

- TWRP's page and files for this phone: <https://twrp.me/samsung/samsunggalaxya82018.html>, <https://dl.twrp.me/jackpotlte/>
- Buttons, and starting TWRP at once: <https://www.thecustomdroid.com/root-samsung-galaxy-a8-a8-plus-2018-guide/>
- The 7 days: <https://www.thecustomdroid.com/prenormal-rmm-state-on-samsung-galaxy-guide/>
- OEM unlocking erases, on phones with the related Exynos 7904: LineageOS's wiki, `before_recovery_install_samsung_universal7904.md`
- Partition names: TWRP's and Samsung's own `recovery.fstab` for this phone; sizes: `exynos7885-dev/device_samsung_jackpotlte`
