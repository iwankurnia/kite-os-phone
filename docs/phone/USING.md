# Your phone's apps on KiteOS

KiteOS Phone shows your Android phone's apps as windows on the computer. Each app gets its own window and taskbar
button, and you can open them from Start. You use them with the mouse, keyboard and touch screen, and the
phone's sound plays on the computer. Underneath it is scrcpy over adb (Android's developer connection). Nothing
goes through the internet.

It is not on the ISO. Install it from **App Centre > Home > KiteOS extras > KiteOS Phone > Install** (or
`kite-update --add kite-phone`); **Remove** there takes it away again. It comes from your KiteOS release on GitHub,
checked like every update, and brings scrcpy and adb with it (about 40 MB), so there is nothing more to install;
afterwards `kite-update` keeps it up to date.

You need Android 11 or later. Phone apps on separate windows need Android 13 or later.

## Connecting a phone for the first time

**On the phone:**

1. Settings › About phone › tap **Build number** seven times. This turns on Developer options.
2. Settings › System › Developer options:
   - **Wireless debugging** on (computer and phone on the same Wi-Fi), or
   - **USB debugging** on, if you use a cable.

**On KiteOS**, open **Phone**:

- **Wi-Fi, QR code:** choose **Pair a phone**. On the phone, go to Wireless debugging › **Pair device with QR
  code** and scan the code on the screen.
- **Wi-Fi, pairing code:** if the phone can't scan, choose Wireless debugging › **Pair device with pairing code**
  on the phone. Open **Use a code or an address instead**, type the address and the six digits it shows,
  and click **Pair with code**.
- **Cable:** plug the phone in and tap **Allow** on the phone when it asks about USB debugging. That's all.

Pairing gives this computer full control of the phone. Only pair computers you trust.

From a terminal:

```
phonectl pair                    # shows the QR code to scan
phonectl pair-code ADDR CODE     # "Pair device with pairing code"
phonectl connect ADDR            # an already-paired phone at ip:port
```

## After that

- On Wi-Fi the phone reconnects by itself whenever both are on the same network and Wireless debugging is on.
  Android switches Wireless debugging off after a restart or a Wi-Fi change on some phones. If that happens,
  switch it on again.
- The phone's apps are in Start (search finds them) and in the Phone app only **while the phone is connected**.
  They leave the moment it goes away, and come back when it reconnects.
- **On the phone** (companion setup, opened after pairing): the KiteOS accessibility service, no battery
  restrictions, auto-start and the **KiteOS** Quick Settings tile. Then the phone **locks and goes dark** as
  soon as the computer connects, and from then on sleeps as usual, but its apps keep working here (see
  [When the phone is locked](#when-the-phone-is-locked)). With the tile on, the phone switches Wireless
  debugging on whenever it joins Wi-Fi, so the computer finds it again by itself.
- Open an app from Start or from the Phone app. Opening it again brings its window forward.
  A window with the app's icon opens at once and gives way to the app when the phone has started it.
  Closing the window closes the app on the phone too (it leaves the phone's recent apps), unless the phone's
  own screen is showing it.
- **An app's window** has Android's **Back** at the left of its title bar. Every key reaches the app as you
  type it; **Ctrl+Up and Ctrl+Down** scroll one step in any app's window. While a phone window is open, the
  phone's media volume is at full and your computer's volume sets how loud the app is; it goes back to what
  it was when the last phone window closes. The **slider under the phone's status** in the Phone app sets the
  phone's media volume and shows it as it is, full while phone windows are open; `phonectl volume LEVEL` too.
  **Two fingers on the touchpad** scroll the app as they scroll anything else. The switch left of minimise sets how the app fits its window:
  **following the window** (the default: it lays out again when you resize it) or **the phone's own size**
  (for apps such as TikTok that come out too big when they follow it). The app reopens the new way, and KiteOS
  remembers the choice for that app (`~/.config/kite/phone-fit`, or `phonectl fit APP-ID`). The button beside
  it shows the app on the **whole screen**; **F11** brings the window back.
- **Picture quality:** the gauge button (left of the keyboard button) opens a menu of steps, 100 % to 50 %. The
  phone then draws that share of your screen's pixels and the window scales it up: the layout stays the same,
  the picture gets softer and the phone and Wi-Fi carry less. The app reopens at the step you chose (about a
  second). It is for that window only: every app opens at **80 %** again next time (100 % on a screen at 1x,
  where 80 % would be under one pixel a point). `phonectl quality APP-ID` opens the same menu. Only in KiteOS
  Phone's own window, not where the phone's apps show through scrcpy.
  The step is the most the phone draws, not a promise: when a window (a maximised one, say) would need a larger
  picture than the phone's video encoder can make at the frame rate in use, KiteOS asks for the largest one that
  fits, in the window's shape, and shows it a little softer. Make the window smaller and it goes back up to your
  step. KiteOS reads what the encoder can do from the phone once; when a phone does not say, the longer side is
  at most 1920 pixels. If the encoder still fails at a size, the window opens again with a smaller picture.
- **The phone's own screen:** click the phone in the Phone app (it shows your wallpaper) or choose **Phone screen**
  in Start: its whole screen in a window. A locked phone shows its lock screen there, and you can unlock it
  in the window while the phone itself stays dark; closing the window locks it again.
- **What the phone plays** shows under the phone in the Phone app and in Quick settings, with previous, play/pause
  and next. The phone's sound plays here for the whole connection (**Play the phone's sound here**).
- **Protected videos** (DRM) are black here and Android refuses input to them; the app then moves to the phone's
  own screen so you can unlock the phone and scroll there, and comes back here when the next video can be shown.
- **The taskbar** shows the phone beside Wi-Fi while it is connected, with how quickly it answers ("19 ms";
  "USB" on a cable).
- **The phone's status** is beside its name in the Phone app and at the top of Quick settings (only while it is
  connected): Wi-Fi, mobile network and battery as in Android's status bar, and how quickly the phone answers.
  It is read from the phone only while one of the two is open.
- **Notifications:** the phone's notifications come up here while it is connected, with the app's icon and the
  sender's picture. A click opens the app here; buttons that need no typing (such as *Mark as read*) work from
  here; closing one here closes it on the phone too, and one gone on the phone goes here too. Each phone app is
  in **Settings > Notifications** like any other app. Ongoing ones (music, downloads, calls) and silent ones
  are left on the phone.
- **Clipboard:** text copied on the phone can be pasted here, and text copied here can be pasted on the phone.
  A password manager's copies stay on this computer. Text only.
- **Ring, Vibrate, Mute** under the phone in the Phone app sets the phone's ringer (Mute is Android's own mute, not Do Not Disturb). While it is connected a
  ringing phone vibrates instead (**Vibrate while connected**) and rings again when it goes; a mode you choose
  in between is left as it is.
- **Photos** (the tab at the top of the Phone app): the phone's photos and videos, newest first. Double-click
  opens one here; drag one, or a selection, into Files to copy it there; **Save to Pictures** puts the
  selection in Pictures > Phone. Drop files on the page (or **Send to phone**) to put them in the phone's
  Download folder.
- **Files** (the next tab): the phone's storage, folder by folder (**Hidden files** shows the rest). Click a
  folder to open it and a file to open it here; drag one into Files to copy it there; drop files or folders on
  the page (or **Send here**) to put them in the folder shown. Each one's menu saves it to Downloads, renames or
  deletes it; deleting is for good, the phone has no bin for it.
- **Manage** (the next tab): every app on the phone with its version and size, **User** (the apps you
  installed), **System** (the phone's own) or **All**, by name or size. Open, Stop, Save APK and Uninstall are on each app's menu (right-click
  or the ... button); drag an app into Files to save its APK there. Drop an APK on the page, or choose
  **Install**, to install it on the phone.
- **Several phones, one at a time:** pair as many phones as you like (**Add a phone** under the phone's name, or
  in Phone settings > Phones); one is connected at a time. Choose it with **Switch phone** under its name, in
  Phone settings > Phones, or with the > of **Phone** in Quick settings. Switching closes the first phone's
  windows and lets go of it, then connects the chosen one. A phone plugged in that already allows this
  computer is remembered, not taken into use.
- **Phone in Quick settings** switches the link: off closes the phone's windows, drops the connection (cable
  too) and stops looking for the phone, so nothing runs for it; on looks for it at once. Its > opens Phone.
- **Reconnect:** a phone that is away is looked for by itself (soon, then every 15 s; every minute in Battery
  saver), by its Wi-Fi announcement and at its last address. The Phone app's **Reconnect** button, or
  `phonectl reconnect`, tries at once and says so when the phone cannot be reached.

## Phone settings

Open **Phone** and click the gear button.

- **Connection:** the phone's name and how it is connected. **Disconnect** drops a Wi-Fi connection and closes
  its windows. **Connect by address** connects to a phone that is already paired, at the ip:port shown in
  Wireless debugging.
- **Turn off the phone's screen:** the phone's own screen goes dark while its apps are open here. The apps keep
  running and the windows keep working. This saves the phone's battery. From a terminal:
  `phonectl set screen-off on`. With the companion 1.0.42 or newer the phone is dark anyway (see
  [When the phone is locked](#when-the-phone-is-locked)), and this matters only before its setup is finished.
- **Play the phone's sound here:** the first window carries the phone's sound. Turn it off to keep the sound
  on the phone; it applies to apps opened after the change. From a terminal: `phonectl set sound off`.
- **Shared with this computer:** **Phone notifications**, **Share the clipboard** and **Vibrate while
  connected** (all on at first). Phone notifications needs the companion's notification access on the phone,
  which KiteOS gives it over adb (and takes back when you switch this off).
- **Read the app list again** and **Forget this phone**.

## When the phone is locked

While the computer is connected, the phone looks and behaves as usual: it goes dark after its own screen
timeout, the power button switches it off and on, and it is locked with your PIN, pattern or fingerprint. But it
never really sleeps: KiteOS switches its screen off and keeps it awake underneath, because a sleeping phone
switches every display off and its apps' windows here would go black. This needs the companion 1.0.42 or newer
(KiteOS installs it on the phone by itself) and its accessibility service on.

- **Double tap** the dark screen to show the lock screen, as the power button does (companion 1.0.43 or newer).
  A single tap, a long press or a swipe does nothing.
- **When the computer connects** the phone locks and goes dark at once.
- **The power button** on the dark phone shows the lock screen, as always; pressed again, or left alone until
  the screen timeout, it goes dark and locked again. Each time it goes dark the windows here pause for about half
  a second.
- **Its apps' windows here never time out**, even left idle: on some phones each app shown here has a sleep
  timer of its own, and the companion keeps those awake. The phone itself keeps its own screen timeout. (Before
  the companion's setup on the phone is finished, KiteOS holds the phone's screen timeout at its longest while
  a window is open instead, and puts it back when the last one closes.)
- **The phone's own screen** in a window here shows the lock screen and works while the phone stays dark.
- **A protected video** moved to the phone lights its screen; it goes dark again when the video comes back here.
- **When the computer goes away** (you disconnect, switch Phone off or sign out) the phone goes to sleep for
  real, locked. If the connection just drops (lid closed, Wi-Fi lost), it goes to sleep by itself soon after.

**After the phone restarts, unlock it once.** Until the first unlock Android runs no ordinary app, so a window
would stay empty. KiteOS tells you when that is the case.

## Battery

- **Computer:** while a phone is paired, a small agent and adb wait for it (no polling: adb reports changes).
  With **Phone** off in Quick settings nothing waits: the agent ends after a few idle minutes. While the phone
  is connected four idle processes wait for its notifications, the two clipboards and its sleep (no polling:
  each is told when something changes).
  Each open window costs about as much as a video playing. In Battery saver the windows run at a lower frame
  rate and quality, and no picture is over 1920 pixels long. A large window costs more than a small one, on both sides; a lower **Picture quality** is
  what saves most.
- **Phone:** each open window encodes video. While the computer is connected the phone stays awake with its
  screen off when it would otherwise sleep (see [When the phone is locked](#when-the-phone-is-locked)), so it
  uses more battery than a sleeping phone; it sleeps for real when the computer lets it go. The notification
  listener, the clipboard bridge and the sleep bridge only wait.

## Known limits

- One phone connected at a time (several can be paired).
- Android Studio's own adb takes a USB phone away from KiteOS while it runs.
- Without the companion 1.0.42 or its accessibility service, the phone's power button puts it to sleep, and the
  windows go black until you wake it.
