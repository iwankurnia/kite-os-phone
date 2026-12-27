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
| 5 | Knox is tripped for good (0x1): Samsung Pay, Secure Folder and Samsung's warranty end, also after going back. Some banking apps may refuse the phone, too |
| 8 | From here the phone starts KiteOS, not Android. Android comes back with "Going back" at the end |

One thing would be truly bad: losing **EFS**. It holds this phone's IMEI and network calibration; nobody can make it
again. Nothing below writes to EFS, and step 6 makes a copy.

## What you need

- The phone with Samsung's **Android 9**. KiteOS takes the firmware for Wi-Fi, Bluetooth and sound from Android's own
  partition, so Samsung's Android must be on the phone. Not LineageOS or another ROM: put Samsung's back first.
- A USB-C cable that carries data, plugged into the laptop directly.
- Photos and files copied off the phone, and **looked at on the laptop**. They will be gone.
- On the laptop (this installs programs: your decision): `sudo apt install adb heimdall-flash zstd`. Plug the phone in only
  after that, or take the cable out and in again: the programs bring the permission to use it.
- The KiteOS image, unpacked, **the newest one**, and of its two kinds **the one for the first start** (development image: `grep VERSION
  kite-image.conf` in its folder ends with `-dev`). It shows what the kernel does, and lets a helper's computer in over the cable once you
  have given it a key (FIRST-DAY.md, step 6). Its folder has `backup.sh`, `flash.sh` and this guide. Check that all of it arrived:
  `sha256sum -c SHA256SUMS` in that folder must say OK to every line. The commands below are typed in that folder.
- An hour in which nobody needs this phone, and the phone charged to 60 % or more before step 5: TWRP uses the battery, too.

## 1. Look first (changes nothing)

1. Settings > About phone > Software information. Write down the build number (it begins with `A530F`), the baseband
   version and the CSC (three letters under "Service provider software version").
2. The fifth character from the end of the build number is the bootloader's generation: `M` in `A530FXXUMCWA1`, `L` in
   `A530FXXULCUK6`. They count 1 to 9, then A, B, C and on. Samsung's loader refuses anything older than what the phone
   has *(one source; how the number is read: not verified)*. **A phone with generation M can only be given M or later:
   the `...ULCUK6` files that most regions and websites offer will not go on it.** Write the letter down.
3. Dial `*#0*#` and tap **Sensor** *(Samsung's own test page; not verified for this model)*: do all values change when the
   phone is moved, covered or held to the light? Write down what does not. Later we know then whose fault it is.
4. Take out the memory card.

## 2. Sign out of your accounts

1. Settings > Lock screen and security: set the screen lock to **None** or **Swipe**.
2. Settings > Cloud and accounts > Accounts: remove **every Google account**, then the **Samsung account**.
   Otherwise the phone asks for them after the wipe and stays locked until you give them (FRP lock).

## 3. OEM unlocking — **point of no return: erases the phone**

1. Insert a SIM card and connect to Wi-Fi.
2. Settings > About phone > Software information: tap **Build number** seven times.
3. Settings > Developer options: switch **OEM unlocking** on. The phone may ask to delete everything; agree.
   *(LineageOS says so for other phones with this processor; on this model not verified. If it erases nothing now, take
   it that step 5 will.)*
   - **No such switch?** The phone is in Samsung's waiting time: leave it on, SIM card in, connected, for 7 days (168
     hours) without a restart, then look again *(two sources)*. Do not try to get round it.
4. After an erase: go through Android's setup, skip every account, connect to Wi-Fi, open Developer options again and
   see that **OEM unlocking is still there and on**. Switch **Auto update system** off, so that no new firmware comes in
   between. The switch for unlocking has gone after the erase? That is the waiting time: the 7 days above.

## 4. Look at Download mode (changes nothing)

1. Switch the phone off, cable out.
2. Hold **Volume down + Volume up + Power** until a blue warning screen appears *(one source; another guide says Volume
   down + Power, so try that if nothing happens)*. Press **Volume up** once to go on.
3. Read the small text at the top left:
   - `FRP LOCK: OFF` and `OEM LOCK: OFF` — good.
   - `RMM STATE: Prenormal` or `KG STATE: Prenormal` — **stop**: the 7 days of step 3.
   - `KG STATE: Locked` — **stop** and ask.
4. Connect the cable and type on the laptop:

   ```bash
   heimdall print-pit --no-reboot > ~/a8-pit.txt
   ```

   "Failed to detect" or "access denied": take the cable out, put it in again, and try once more. This only reads the list
   of partitions. Look for `RECOVERY` in it: its size in blocks of 512 bytes should be 77824
   (38 MiB) *(from an Android device tree, not from a phone)*. **If it is smaller than 75213, stop**: the recovery of
   step 5 would not fit.
5. To leave: take the cable out and hold **Volume down + Power** for about 8 seconds. Android starts as before.

## 5. TWRP into RECOVERY — **point of no return: trips Knox**

**First have the way back ready.** Do "All of Samsung's firmware" under [Going back](#going-back), points 1 and 2, and
keep the files. It is several gigabytes, and you want them before you need them.

*Does TWRP 3.6.2 start on a phone with generation M? Not known: no report for this model with that generation was found,
neither good nor bad. It is official TWRP for exactly this model, and people have used TWRP with generation L (a repair
shop's listing, not a test). If it does not start, see the end of this step.*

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

   `RECOVERY`, nothing else. It must say `RECOVERY upload successful`. If it stops before that, or says that the phone
   refused it ("Only official released binaries are allowed", red letters on the phone), nothing useful was written: go
   on as in point 6.
5. **Do not let Android start now**: it would put Samsung's recovery back, and may begin the 7 days anew.
   Take the cable out. Hold **Volume down + Power**; the moment the screen goes black, let go and at once hold
   **Volume up + Power** until TWRP shows *(one source)*.
   - Android started after all? Switch it off, then repeat this step from point 3.
6. **If TWRP does not start** (the Samsung logo stays, the phone restarts again and again, or a line says that the
   recovery is not allowed): only RECOVERY has changed, and Android does not need it.
   - Hold **Volume down + Power** for 8 seconds and let the phone start without holding anything. Android should come up
     and usually puts Samsung's recovery back by itself *(not verified)*. Nothing is lost; stop here and report what
     the screen said.
   - If Android does not start either, go to Download mode (step 4) and put all of Samsung's firmware on again
     ("Going back", from point 3).
   - Do not try other recoveries or older firmware.
7. TWRP asks about the system partition: choose **Keep Read Only**. Do not "swipe to allow modifications", do not
   install anything offered in guides on the web (RMM bypass, no-verity, Magisk): KiteOS needs none of it. When it offers
   its own **TWRP app** before a restart, choose **Do Not Install**: that would change Android's partition.
8. From now until step 8 is done, **do not start Android**: it would throw TWRP out again. If you have to stop here for
   today, leave the phone in TWRP on a charger, or switch it off from TWRP (Reboot > Power Off) and start it with
   **Volume up + Power**.

## 6. Back up — nothing else happens before this is done

<!-- docs/MODEM.md refers to this step by its number -->

1. In TWRP connect the cable. On the laptop, in the folder of the KiteOS image:

   ```bash
   adb devices                              # one line that ends with "recovery"
   bash backup.sh ~/a8-backup-1
   ```

   It copies every partition except the large Android ones, among them EFS, CPEFS, RADIO, PARAM, BOOT and RECOVERY
   (and SEC_EFS, if this phone has one), and compares checksums on the phone and on the laptop. It only reads.
   `partitions.txt` says where each one is.
2. It ends with `Done`. If it stops with an error, **do not go on**: run it again with a new folder (`a8-backup-2`), and ask
   if it stops again. `flash.sh` refuses a backup that did not end with `Done`.
3. Copy the folder to a second place that is not this laptop, such as a USB stick. Take the stick out, put it in again and
   check it there: `sha256sum -c SHA256SUMS` in its folder.
4. The folder is this phone's identity. Never put it on GitHub, in a chat or unencrypted in a cloud. **Keep it for as long
   as you have the phone.** Never replace it with a later one: `BOOT.img` in it is Samsung's, and after step 8 a new
   backup would only hold KiteOS's. (`RECOVERY.img` is TWRP: Samsung's own comes back with its firmware.)

## 7. Erase Android's data

In TWRP: **Wipe > Format Data**, type `yes`. Then **Reboot > Recovery** (not System). Without this the partition stays
open as an encrypted disk and the next step refuses to write to it.

## 8. Write KiteOS — **point of no return for Android's data; the phone now starts KiteOS**

1. In the folder of the KiteOS image; the phone in TWRP, with 40 % or more in its battery. Do not let the laptop fall asleep.
2. Only look: `bash flash.sh check . ~/a8-backup-1`. It must name the Galaxy A8 and the partitions BOOT and USERDATA, and end
   with "nothing was changed".
3. Write: `bash flash.sh install . ~/a8-backup-1`. It says what it will do and waits for the word `ERASE`. It takes some
   minutes, reads everything back and ends with `Done`.
   - **If it stops** (cable, laptop, anything): leave the phone on in TWRP and run the same command again. BOOT is
     written last, so until then nothing has changed about how the phone starts.
   - The phone went off or restarted meanwhile? Hold **Volume down + Power** for 8 seconds, then at once **Volume up +
     Power** for TWRP, and run the command again.
4. In TWRP: **Reboot > System** (**Do Not Install** its app). The first start takes a minute or two longer. Then KiteOS asks for
   about five minutes' worth: language, Wi-Fi, your name, a PIN of six digits. **Have paper and a pen: it shows a recovery key once**, and that
   key is the only way to your files when the PIN is forgotten.

**What you may see, and what to do:**

| On the screen | Do |
|---|---|
| A line in red or yellow at the top, such as "not SEANDROID enforcing" | Nothing: Samsung's loader says that this is not Samsung's software. TWRP may show it, too *(not verified on this model)* |
| Samsung's logo, or nothing at all, for more than 5 minutes | Hold Volume down + Power for 8 seconds, then at once Volume up + Power: TWRP. Write down what you saw. Then "To Samsung's kernel only" below, or ask |
| A kite, "KiteOS" and a turning ring | Nothing: it starts. When it takes long, words under the name say so |
| "Getting KiteOS ready" in yellow, or white text, for a minute or two | Nothing, once only: KiteOS takes the whole storage. Leave the phone on |
| The kite, but the ring does not turn or is not there, for more than a minute | Linux has not come up. Hold Volume down + Power for 8 seconds to start again; the second time as in the line above |
| White text running over the screen | Nothing: the development image shows what the kernel does. If it stops, **take a photo of the last lines** before anything else |
| "KiteOS did not start 3 times in a row" | Volume up: rescue mode, a way for somebody who helps you. Volume down: try again |
| "The phone's storage has damaged files" | Volume up repairs it. On the very first start run point 3 again instead |
| A number with "%" and "Charging" on black, or a dark screen with the cable in | The phone takes itself for switched off and charging. Press the power button, and once more: KiteOS starts. When it does this although you asked for a restart, write that down |
| KiteOS, slow, and a notice that this start leaves things out | Two starts before it failed. Good news: sign in, Settings > Troubleshoot > Report a problem, and send that. The kernel's last words of up to five failed starts are in `/var/lib/kite/boot/logs` (root only) |
| A dark screen, though it does not start anew | Start the phone again and press Volume up again and again from the kite on (on the development image: from the large yellow letters, "uniLoader"): rescue mode |
| KiteOS, and a notice that parts of the phone do not work | The phone is not broken. Send the notice |

This has never been started on a real phone. **The likeliest result of the first try is a phone that does not get to
KiteOS**, and that is no damage: TWRP and Download mode do not depend on what was written.

## 9. The first hour

Stay with the phone. **Take the charger out at once if the phone gets hot to the touch**, and do not leave it charging alone
or overnight until the tests of [DRIVER-REVIEW.md](DRIVER-REVIEW.md#tests-on-the-phone-in-this-order) have been done; the
first of them needs no charger. If it is too hot to hold: cable out, then switch it off (hold Power). When it does not react,
hold Volume down + Power for 8 seconds, then at once Volume up + Power for TWRP, and there Reboot > Power Off: Volume down +
Power alone only restarts it.

What does not work yet and is known: sleep, the video codec, and calls until [MODEM.md](MODEM.md) has been done. The driver
for the sensors (turning the picture with the phone) is new and has never met the real ones. **Your files are encrypted** once the first start is
over, with your PIN ([ENCRYPTION.md](ENCRYPTION.md) says what that is worth and what stays readable, Wi-Fi passwords for one). This, too, has never run on a phone: write down the
recovery key the first start shows, and try it once ("Forgot your PIN?" on the sign-in screen after a restart) before anything that matters is on the phone.

**Switching it off.** Take the cable out first, the computer's too, then switch off: the phone goes dark and stays dark. With a
cable in it cannot really switch off, Samsung's own system neither: it starts again and shows how full the battery is, in large
white figures, then a dark screen that is still "on" behind it. Press the power button twice to start KiteOS from there; pull the
cable and it switches off after a few seconds, up to fifteen. *(Not seen on a phone yet. If KiteOS starts again by itself instead,
S-Boot does not say what we expect: harmless, write it down, and pull the cable before you switch off.)*

**Later.** KiteOS's updates come in App Centre once there is a release. A new kernel can then be written from the phone itself;
this is how to come back from one that does not start, the easiest first; all of it, step by step, is in [UPDATES.md](UPDATES.md). *(None of it has been done on a phone.)*

| What you see | Do |
|---|---|
| It starts again and again, or asks something | Wait: after three starts the former kernel is put back by itself |
| Nothing, or it stands still | Hold Volume down + Power for ten seconds; when it goes dark, let go of Power only, until "former kernel" is on the screen (from the second release on) |
| That does not help | TWRP (hold Volume down + Power for 8 seconds, then at once Volume up + Power): Install > Install Image, folder `/data/boot`, `kiteos-former.img`, tick **Boot and nothing else**, swipe; then Reboot > System |
| TWRP cannot open that folder | At the laptop, as in step 8: `bash flash.sh kernel . ~/a8-backup-1` in the folder of the KiteOS image that this phone was made from, or of the release it had last. Your files stay. (Another image's kernel starts, too, but finds none of its drivers on the phone: no Wi-Fi, no sound) |

**Keep TWRP on the phone for that**: KiteOS writes no kernel without it.

## Going back

**To Samsung's kernel only** (TWRP, step 6's backup): `bash flash.sh restore-boot ~/a8-backup-1`.
Android itself (SYSTEM) was never touched. In TWRP: Wipe > Format Data, then Reboot > System *(not verified: Samsung's
Android may refuse to start while TWRP is in RECOVERY; then do the next part)*.

**All of Samsung's firmware:**

1. Samsung gives it to its own update programs. `samloader` (<https://github.com/topjohnwu/samloader-rs/releases>, for
   Linux too; LineageOS's instructions use it) downloads from there. See what your region (CSC, step 1) has:

   ```bash
   samloader check-update -m SM-A530F -r <CSC>
   ```

   On 24 December 2026, of 72 regions asked, 71 had a generation L or older as their newest. Only **NEE** (Nordic
   countries) had generation M: `A530FXXUMCZC1` of March 2026, Android 9 *(checked: Samsung's own version list)*.
   **`A530FXXUMCWA1` was in none of the lists**, so do not count on getting exactly that one; people report that Samsung
   only hands out the newest. NEE's is of the multi-country kind (OXM), like most of Europe's and Asia's.
2. For a phone with generation M:

   ```bash
   samloader download -m SM-A530F -r NEE -d ~/a8-samsung     # it must say ...UMCZC1 or a later M
   ```

   *(tried on 25 December 2026: five files, 4.2 GB, all checksums right)*. Then `samloader verify-md5` with the four files: each must be right.
   Files from other websites are at your own risk.
3. In Download mode, cable in:

   ```bash
   samloader flash --BL BL_*.tar.md5 --AP AP_*.tar.md5 --CP CP_*.tar.md5 --CSC CSC_*.tar.md5
   ```

   `CSC`, not `HOME_CSC`. It erases the phone. **Never** use `--pit` or `--erase`, nor in Odin "Re-Partition" or "Nand
   Erase": they can destroy EFS. *(Not tried. Odin on Windows with the same four files is the well-known way.)*
4. With NEE's files the phone may show another region's settings and logos *(not verified)*.
5. Knox stays tripped. Leave OEM unlocking on until Android runs well; switching it off with anything not Samsung's on
   the phone locks it.

**If the phone shows no IMEI or no network afterwards:** do nothing more and ask. The backup's `EFS.img` is what is
needed then, and writing it back is a step of its own, not in these scripts on purpose.

## Where this comes from

- TWRP's page and files for this phone: <https://twrp.me/samsung/samsunggalaxya82018.html>, <https://dl.twrp.me/jackpotlte/>
- Buttons, and starting TWRP at once: <https://www.thecustomdroid.com/root-samsung-galaxy-a8-a8-plus-2018-guide/>
- The 7 days: <https://www.thecustomdroid.com/prenormal-rmm-state-on-samsung-galaxy-guide/>
- OEM unlocking erases, on phones with the related Exynos 7904: LineageOS's wiki, `before_recovery_install_samsung_universal7904.md`
- Newest firmware per region: Samsung's `version.xml` on its update server, asked for 72 regions
- Partition names: TWRP's and Samsung's own `recovery.fstab` for this phone; sizes: `exynos7885-dev/device_samsung_jackpotlte`
