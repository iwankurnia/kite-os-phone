# KiteOS phone image in QEMU

Emulated without KVM.

- PASS a phone for the services starts
- PASS with somebody's account: Time zone Asia/Jakarta
Keyboard gb
Account robin is ready
Setup is finished.
- PASS somebody signs in, and the test can ask the shell what it shows: ['12:32', 'All apps', 'Search', 'Robin', '12:32', 'Sunday 27 December', 'December 2026', '27', '26', '25', '24', '23', '22', '21', 'Sun', 'Sat', 'Fri', 'Thu', 'Wed', 'Tue', 'Mon', 'Notifications', 'Clear all', 'No Wi-Fi', 'Bluetooth', 'Not available', 'Do not disturb', 'Torch', 'Auto-rotate', 'Hotsp
- PASS a router, its networks and somebody else's device are around it: lo               UNKNOWN        00:00:00:00:00:00 <LOOPBACK,UP,LOWER_UP> 
cable            UP             52:54:00:12:34:56 <BROADCAST,MULTICAST,UP,LOWER_UP> 
home             UP             02:00:00:00:10:00 <BROADCAST,MULTICAST,UP,LOWER_UP> 
wlan1            UP             02:00:00:00:10:00 <BROADCAST,MULTICAST,UP,LOWER_UP> 
cellar           UP             02:00:00:00:10:01 <BROADCAST,MULTICAST,UP,LOWER_UP> 
attic            UP             02:00:00:00:10:02 <BROADCAST,MULTICAST,UP,LOWER_UP> 
square           UP             02:00:00:00:10:03 <BROADCAST,MULTICAST,UP,LOWER_UP> 
office           UP             02:00:00:00:10:04 <BROADCAST,MULTICAST,UP,LOWER_UP> 
     Active: active (running) since Sun 2026-12-27 12:32:47 WIB; 3s ago
 Invocation: b30460cae569400988f13eee3d4dc191
   Main PID: 2790 (hostapd)
      Tasks: 1 (limit: 3482)
     Memory: 3.8M (peak: 4.3M)
        CPU: 985ms
     CGroup: /system.slice/kite-test-hostapd.service
             └─2790 /usr/sbin/hostapd /run/kite-test/hostapd.conf

Dec 27 12:32:47 kiteos systemd[1]: Started kite-test-hostapd.service - [systemd-run] /usr/sbin/hostapd /run/kite-test/hostapd.conf.
Dec 27 12:32:48 kiteos hostapd[2790]: wlan1: interface state UNINITIALIZED->ENABLED
Dec 27 12:32:48 kiteos hostapd[2790]: wlan1: AP-ENABLED
ID TYPE DEVICE      SOFT      HARD
 0 wlan phy0   unblocked unblocked
 1 phy0 phy0   unblocked unblocked
 2 phy0 phy0   unblocked unblocked
- PASS a computer at home with shared folders, a repository and a printer: 33:51 kiteos avahi-daemon[4101]: Network interface enumeration completed.
Dec 27 12:33:51 kiteos avahi-daemon[4101]: Registering new address record for fd77::1 on home.*.
Dec 27 12:33:51 kiteos avahi-daemon[4101]: Registering new address record for 192.168.77.1 on home.IPv4.
Dec 27 12:33:51 kiteos avahi-daemon[4101]: Server startup complete. Host name is router.local. Local service cookie is 925427958.
Dec 27 12:33:52 kiteos avahi-daemon[4101]: Service "Hall printer" (/etc/avahi/services/printer.service) successfully established.
Dec 27 12:33:53 kiteos sshd[4125]: Connection closed by 192.168.77.62 port 35734
Dec 27 12:33:53 kiteos ippeveprinter[4097]: 192.168.77.62 Client closed connection.
- PASS a shared folder of a computer asks for name and password: 192.168.77.1 | Sign in to open it. | Name | robin | Password | Remember the password | As a guest | Open
- PASS a wrong password: it asks again, or says that it was wrong: 192.168.77.1 | Sign in to open it. | Name | robin | Password | Remember the password | As a guest | Open
- **FAIL** with the right one the folder opens: 192.168.77.1 | Sign in to open it. | Name | robin | Password | Remember the password | As a guest | Open
- **FAIL** by smb: Lost: nothing on the screen is called 'Tides.txt'; there is: Close, Name, Password, Remember the password, Remember the password [on], As a guest, Open
- **FAIL** server gone: Lost: nothing on the screen is called 'harbour'; there is: Add a network folder, Add a folder, Home [off], Browse [off], Shares [on]
- **FAIL** then for the password: Address | sftp://keeper@192.168.77.1/run/kite-test/harbour | Could not connect: Connection refused by server | Shared by a Windows computer or a NAS:
\\computer\folder

On a server with SSH:
sftp://computer/folder

It must be in the same network as this phone. | Add a network folder | Connect
- **FAIL** by ssh: Lost: RuntimeError: type: RuntimeError: no field has the focus
- **FAIL** the connected folder is on the list: ['Add a network folder', 'Add a folder', 'Home [off]', 'Browse [off]', 'Shares [on]']
- **FAIL** disconnected: Lost: nothing on the screen is called 'Disconnect'; there is: Phone storage, 2.3 GB of 10 GB used, QEMU HARDDISK, Can't read this partition, More for QEMU HARDDISK, Videos, Pictures, Music, Downloads, Documents, Trash, Empty, Search, Home [on], Browse [off], Shares [off]
- PASS on a public network the page says why there is no printer: “Harbour” is public | On a public network the firewall keeps the phone and its printers from finding each other. If the network is yours, make it private in Firewall | No printers found | Switch the printer on and connect it to the same Wi-Fi | Printers on the same Wi-Fi that print without a driver (nearly all since 2015) appear here by themselves. Others cannot be added on the phone. | Printers
- **FAIL** on a private one the printer is there by itself: No printers found | Switch the printer on and connect it to the same Wi-Fi | Printers on the same Wi-Fi that print without a driver (nearly all since 2015) appear here by themselves. Others cannot be added on the phone. | PrintersFailed to create client object: Daemon not running
- **FAIL** printers: Lost: nothing on the screen is called 'Hall printer'; there is: Back, Look again
- PASS a wrong token is said to be refused: Address of the repository | https://router.house:8443/notes.git | The server did not let the phone in, or has no such repository. Check the address, the name and the token. | User name | keeper | Access token | a-wrong-one | GitHub, GitLab and others want an access token here, not your password: you make one on their website, with the right to read and write this repository. It stays on this phone.

Make the repository private: who can open it can read your notes. | Set up sync | Connect
- PASS with the right one Notes syncs: port a PDFDec 27 12:59:05 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 12:59:05] "GET /notes.git/info/refs?service=git-upload-pack HTTP/1.1" 200 -
Dec 27 12:59:06 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 12:59:06] "POST /notes.git/git-upload-pack HTTP/1.1" 200 -
Dec 27 12:59:09 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 12:59:09] "GET /notes.git/info/refs?service=git-upload-pack HTTP/1.1" 401 -
Dec 27 12:59:10 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 12:59:10] "GET /notes.git/info/refs?service=git-upload-pack HTTP/1.1" 200 -
Dec 27 12:59:10 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 12:59:10] "POST /notes.git/git-upload-pack HTTP/1.1" 200 -
- PASS what is drawn is on the server half a minute later: ons(+)
Dec 27 12:59:59 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 12:59:59] "GET /notes.git/info/refs?service=git-upload-pack HTTP/1.1" 200 -
Dec 27 13:00:00 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 13:00:00] "POST /notes.git/git-upload-pack HTTP/1.1" 200 -
Dec 27 13:00:43 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 13:00:43] "GET /notes.git/info/refs?service=git-receive-pack HTTP/1.1" 401 -
Dec 27 13:00:43 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 13:00:43] "GET /notes.git/info/refs?service=git-receive-pack HTTP/1.1" 200 -
Dec 27 13:00:44 kiteos python3[4091]: 192.168.77.62 - - [27/Dec/2026 13:00:44] "POST /notes.git/git-receive-pack HTTP/1.1" 200 -
- PASS the token is kept for nobody else to read: 600 robin /home/robin/.config/kite/notes-git
- PASS shares: the shell still runs, and nothing has failed
- PASS no program had an exception: 0

## Errors in the journal

```
[   24.276878] kiteos systemd-ssh-generator[298]: Failed to query local AF_VSOCK CID: Cannot assign requested address
[   24.277444] kiteos (sd-exec-[285]: /usr/lib/systemd/system-generators/systemd-ssh-generator failed with exit status 1.
[   26.841953] kiteos systemd-udevd[406]: /usr/lib/udev/rules.d/90-alsa-restore.rules:18 GOTO="alsa_restore_std" has no matching label, ignoring.
[   26.842673] kiteos systemd-udevd[406]: /usr/lib/udev/rules.d/90-alsa-restore.rules:22 GOTO="alsa_restore_std" has no matching label, ignoring.
[   63.373529] kiteos (sd-pam)[1116]: pam_systemd(systemd-user:session): Failed to release session: No session '2' known
[   98.164800] kiteos systemd-ssh-generator[1779]: Failed to query local AF_VSOCK CID: Cannot assign requested address
[   98.726048] kiteos (sd-exec-[1765]: /usr/lib/systemd/system-generators/systemd-ssh-generator failed with exit status 1.
[  110.197047] kiteos (sd-pam)[1843]: pam_systemd(systemd-user:session): Failed to release session: No session '5' known
[  395.962623] kiteos greetd[1934]: gkr-pam: unable to locate daemon control file
[  401.535927] kiteos (sd-pam)[2090]: pam_systemd(systemd-user:session): Failed to release session: No session '8' known
[  540.583633] kiteos wpa_supplicant[858]: Could not read interface wlan1 flags: No such device
[  540.792971] kiteos wpa_supplicant[858]: Could not read interface wlan1 flags: No such device
[  541.006163] kiteos wpa_supplicant[858]: Could not read interface wlan1 flags: No such device
[  541.006510] kiteos wpa_supplicant[858]: WEXT: Could not set interface 'wlan1' UP
[  541.007355] kiteos wpa_supplicant[858]: wlan1: Failed to initialize driver interface
[  541.309518] kiteos wpa_supplicant[858]: Could not read interface p2p-dev-wlan2 flags: No such device
```

