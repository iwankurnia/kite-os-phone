# The first day with KiteOS on the phone

For the owner, after [PREPARE-PHONE.md](PREPARE-PHONE.md) up to step 8. One thing after the other; what comes first protects the most. **None of this has run on a phone yet**, so something will
not work: that is what the day is for. Each step says what you should see, and what to do when you do not.

**Two rules for the whole day**
- The phone gets hot to the touch: charger out, switch it off, stop. Do not charge it alone or overnight today.
- Nothing you would miss goes onto this phone for the first two weeks. Keep your old phone with your SIM card within reach: this one may miss a call or an alarm.

"Ask" means: Settings > Troubleshoot > Report a problem, and show that and a photo of the screen to the session that helps you. **Steps with a computer sign (💻) are for that session**: connect the phone by its cable and say the step's name.

## 1. Who the phone is, and the way back
| | Do | You should see | If not |
|---|---|---|---|
| 1 | Before you install anything: the backup of step 6 is in two places, and one of them is not the laptop | `Done` at its end, `OK` on every line of the check | Stop. Nothing else today |
| 2 | Settings > About, tap IMEI. Compare it with the one on the box or the old Android | "The modem does not say it" until calls are switched on (step 16); after that the same 15 digits | Another number, or zeros: switch off and ask. **Do nothing else**, the backup has the right one |
| 3 | Switch it off without a cable. Then hold Volume up and Power | TWRP, the recovery | Try again: hold Volume down and Power for 8 seconds first. No TWRP at all: ask before you go on, it is your way back |
| 4 | In TWRP: Install, Install Image, the folder `/data`. **Only look**, choose nothing, then go back and Reboot > System | folders called `boot`, `usr`, `home`. Later the former kernel lies in `boot` | Write it down: then the way back from a bad kernel needs the laptop |
| 5 | The recovery key from the first start is on paper. Restart, type a wrong PIN, "Forgot your PIN?", type the key, choose a PIN | the phone opens with the new PIN | Ask, before anything of value is on it |
| 6 | 💻 **"let the computer in"** (the image for the first start only; the 💻 steps need it). The session makes a key and puts its public half, `kite.pub`, on a memory card; the card goes into the phone. In Terminal: `sudo kite-dev-key file /media/*/*/kite.pub`, then the cable to the laptop | "added"; on the laptop `ssh root@172.16.42.1` gets in. `sudo kite-dev-key clear` shuts that door again | The session can read the reports you send it instead |

## 2. Heat and charging: stay beside it
| | Do | You should see | If not |
|---|---|---|---|
| 7 | 💻 **"battery temperature"** (DRIVER-REVIEW.md, test 1), before any charger, the laptop's cable out, too: typed in Terminal | about the temperature of the room | More than 5 degrees off: do not charge |
| 8 | Plug a charger in and stay for an hour | per cent goes up, the back is warm at most | Hot: cable out |
| 9 | Switch it off with the cable in | large white figures, then dark; the power button pressed twice starts KiteOS | KiteOS starts by itself: harmless, write it down |

## 3. Screen and touch
| | Do | You should see | If not |
|---|---|---|---|
| 10 | Swipe up from the bottom, up again, down on the left and on the right, in from a side, sideways along the bottom | Home, all apps, notifications, Quick settings, Back, the app before | A swipe that needs three tries: say which, and where your thumb was |
| 11 | The power button: off and on ten times, once after a minute | on at once, every time | The screen stays dark: hold Volume down and Power for 8 seconds, then ask |
| 12 | Type three sentences in Text Editor, in Indonesian and English, one of them with the phone on its side, and a password somewhere | each letter you meant; words over the keys (at their right on its side), a slip put right by the space, the slip back with the next Backspace. No words over a password | Say which keys go wrong, and which right word was changed. Settings > Keyboard switches the words off |
| 13 | Settings > Sensors: test each. Turn the phone (Auto-rotate on), cover the top, hold it to a lamp | the numbers change | The one that does not is the driver's, not a broken phone |
| 14 | Settings > Display > Night light on, Schedule "All the time", then Warmth from one end to the other. Screen off and on. Night light off | white gets warmer and less warm in soft steps; it is warm again at once when the screen comes back; off, it is as before | If anything looks wrong and stays wrong: restart, and leave it off |

## 4. Wi-Fi, SIM card, calls
Take the PIN off the SIM card in your old phone first. **Never dial an emergency number to try it.**

| | Do | You should see | If not |
|---|---|---|---|
| 15 | Join your Wi-Fi, open a page, switch the screen off for ten minutes, open another | both pages | Settings > Network: off and on. Again: ask |
| 16 | 💻 **"the modem, steps 1 to 6"** (MODEM.md): calls are switched off until this is done. When all six were right, **step 11, too**, or there is no network after the next restart | in the end your provider's name in Settings > Mobile network, also after a restart. Now step 2 once more: the IMEI | It stops at the first thing that differs. Phone and Messages say in words that there is no network until then |
| 17 | A text to your old phone, and one back; then five quickly | all of them, with a sound | Ask |
| 18 | Your old phone calls this one: open, locked, and dark for ten minutes | it rings within seconds, the page has Answer and Decline | Count how often of ten. Until it is ten of ten the SIM card stays in the old phone |
| 19 | Talk: at the ear, speaker, headphones; "Mute" | you hear each other; dark at the ear, light when you take it away | No sound: say which way, and who heard nothing |
| 20 | While it rings: swipe Home | a card at the top leads back to the call | Ask |
| 21 | Somebody else calls while you talk: "Hold, answer", then "Change" | the first call waits and comes back | "This network cannot hold a call" is an answer too: write it down |
| 22 | Mobile data off in Quick settings, then a call from the old phone | it still rings | **Important**: ask at once |
| 23 | Wi-Fi off, mobile data on: open a page. Aeroplane mode on and off | the page; after aeroplane mode calls and data come back | Ask |
| 24 | Bluetooth headphones: music, then a call | music; in a call choose them by hand. Nobody has heard a call on them yet | Use the phone's own; say so |
| 25 | Contacts > Manage > Copy from the SIM card. The rest from the old phone: Settings > Backup > Move from an Android phone (contacts, texts, the list of calls) | names when somebody calls; what is in a file is counted before anything of it is added, and Undo takes it out again | Write down what the page says. The card and the file stay as they are |
| 26 | Settings > Sound > Ringtone: listen to one, choose a song of your own. Then the old phone calls | your song, from its beginning, loud enough in a pocket | Take one of KiteOS's; say how it sounded |
| 27 | Settings > Security > Emergency information: fill it in, with somebody who knows about it under the people to call. Look at it on the lock screen: Emergency call. **Restart, and at "Enter your PIN"**: Emergency call, Emergency information, call that person | what you wrote, before any PIN; the call, with sound both ways; "End call" ends it; after the sign-in it is in Phone's list | No sound or no end: ask. This is the page for the day you cannot type a PIN |

## 5. Alarms, reminders and sleep
| | Do | You should see | If not |
|---|---|---|---|
| 28 | An alarm in three minutes; lock the phone and put it down. Then one on silent | it rings and lights up | Use another alarm clock, also when it works, until ten have rung |
| 29 | An alarm in five minutes, then restart and leave it at "Enter your PIN" | it rings there, with Snooze and a slide to stop | Ask |
| 30 | Calendar: an event in twenty minutes, its reminder 15 minutes before; lock the phone. Another one, then restart and sign in before its time | a card and the sound of a text, on the minute, both times. Before the PIN is typed no reminder comes: the calendar is encrypted | Say which of the two did not come |
| 31 | Lock the phone, let the screen go dark, have a text sent | a small light in the upper edge blinks blue every five seconds until the screen is lit (Settings > Notifications > Blinking light) | Say whether it was dark, or too bright at night |
| 32 | 💻 **"sleep, steps 1 to 5"** (POWER.md), and then sleep switched on as that page says. Until then the phone does not really sleep and the battery is empty after a day | screen off, asleep after 5 seconds, awake by the button, a call, a text, an alarm | It must ring twenty times of twenty before the phone may sleep |
| 33 | Wi-Fi off, mobile data on; screen off for ten minutes. Then with Wi-Fi: ten times off and on, once with the button pressed again at once | a page opens within seconds each time; Wi-Fi is back by itself. A network you have left yourself stays left | Aeroplane mode on and off brings it back; say after how long it was gone |
| 34 | Steps 18, 28 and 30 once more, now asleep | the same | **Sleep off again** (POWER.md says how), and ask |
| 35 | A night with sleep: per cent in the evening and in the morning | Settings > Battery says what woke it | Send that page |

## 6. Sound, camera, storage
| | Do | You should see | If not |
|---|---|---|---|
| 36 | Music through the speaker, quiet at first; pull headphones out while it plays | it stops when you pull them | A crackle: volume down, and say so |
| 37 | Camera: front first, then back; a photo, a video, the light | pictures in Preview. The back camera is the least sure thing on this phone | That it does not answer is known; ask |
| 38 | The camera on a QR code, on paper and on a screen; Settings > Network, your Wi-Fi, "Let somebody join", read by the old phone | what the code says over the modes, and nothing is opened before you tap; the old phone joins | Say how near it had to be |
| 39 | A film, then the same on its side | it runs and turns | Say how it looks: stands still, wrong colours, green |
| 40 | A memory card you can do without: put it in, copy photos to it, "Take out safely", restart with it in | Files shows it, once and only it. **Nothing called EFS, MODEM or SYSTEM may ever be offered** | If it is: touch nothing there, switch off, ask |
| 41 | Record the screen for a minute | a video in Preview | Say so |
| 42 | Settings > Backup onto that card, before anything of value is on the phone | it says when it has ended, and what is in it | Ask |

## 7. The rest, when there is time
| Do | You should see |
|---|---|
| Restart, and count the seconds to the PIN and from the PIN to Home | about a minute and a few seconds; more is worth saying |
| Leave six apps open, wait, come back to each | each where it was; one may say "Closed to save memory" |
| App Centre: "Fetch it", install a small app, leave App Centre meanwhile | a notification when it is done |
| Print a photo and a page of the browser. The printer is on your Wi-Fi, and that Wi-Fi is "Private" in Firewall | the printer is in the list by itself, and paper comes out |
| Files > Shares: a folder of a computer at home (Wi-Fi "Private", too) | the folder |
| Hotspot, with another phone in it. Whether this Wi-Fi chip can do it nobody knows | that phone gets the internet over mobile data, and this one is back in your Wi-Fi afterwards; or it says that it cannot |
| Weather: name your place. Look at Home again the next morning | today's weather, not yesterday's |
| Notes: write a page, scroll, write at once | the first line does not come late |
| Largest text, dark mode, high contrast | everything readable, nothing cut off |
| 💻 **"frames"** (MOTION.md): how many pictures came late, while you scroll through Settings | |

## 8. The usual KiteOS: when the 💻 steps are done
Until now the phone has the image for the first start: it shows what the kernel does in place of the start screen, opens a rescue shell by itself when a start fails, and lets a computer with your key in over the cable. Useful while something may still not start; not on a phone one carries. **Do this
when it has started ten times without help, and calls and sleep are done** (steps 16 to 35). Nothing is erased. You can do it alone:

| | Do | You should see | If not |
|---|---|---|---|
| 43 | 40 % in the battery. In Terminal: `sudo kite-usual`, your PIN, then the word `yes`. Do not switch it off for two minutes. (💻 or the session does it: `ssh root@172.16.42.1 kite-usual --yes`) | "The new kernel … is written", then it restarts by itself | It says why, and nothing was changed: battery, heat, or TWRP is not there |
| 44 | Sign in and wait a minute, then restart once more | the kite from the first second on, no running text. In Terminal `sudo kite-usual` says "This is the usual KiteOS already": then the cable's door, its keys and the rescue shell that opened by itself are gone, too | The old text is back: the usual one did not start and KiteOS has put the former back by itself. Everything is as before; ask |

Volume up during a start still opens the rescue mode: the way back stays, but only for a hand on the button. The other ways back are in UPDATES.md. The kernel of before is kept for one more change
("Go back to the former kernel" in Settings > Updates > Kernel, or TWRP): that is the talking one.

What is not there, so that you do not look for it: calls without 2G (this phone has no calls over 4G here), picture messages, the fingerprint reader, films from
Netflix and the like, Google's services.
