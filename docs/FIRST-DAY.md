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
| 2 | Settings > About, tap IMEI. Compare it with the one on the box or the old Android | "The modem does not say it" until calls are switched on (step 14); after that the same 15 digits | Another number, or zeros: switch off and ask. **Do nothing else**, the backup has the right one |
| 3 | Switch it off without a cable. Then hold Volume up and Power | TWRP, the recovery | Try again: hold Volume down and Power for 8 seconds first. No TWRP at all: ask before you go on, it is your way back |
| 4 | In TWRP: Install, Install Image, the folder `/data`. **Only look**, choose nothing, then go back and Reboot > System | folders called `boot`, `usr`, `home`. Later the former kernel lies in `boot` | Write it down: then the way back from a bad kernel needs the laptop |
| 5 | The recovery key from the first start is on paper. Restart, type a wrong PIN, "Forgot your PIN?", type the key, choose a PIN | the phone opens with the new PIN | Ask, before anything of value is on it |

## 2. Heat and charging: stay beside it
| | Do | You should see | If not |
|---|---|---|---|
| 6 | 💻 **"battery temperature"**, before any charger | about the temperature of the room | More than 5 degrees off: do not charge |
| 7 | Plug a charger in and stay for an hour | per cent goes up, the back is warm at most | Hot: cable out |
| 8 | Switch it off with the cable in | large white figures, then dark; the power button pressed twice starts KiteOS | KiteOS starts by itself: harmless, write it down |

## 3. Screen and touch
| | Do | You should see | If not |
|---|---|---|---|
| 9 | Swipe up from the bottom, up again, down on the left and on the right, in from a side, sideways along the bottom | Home, all apps, notifications, Quick settings, Back, the app before | A swipe that needs three tries: say which, and where your thumb was |
| 10 | The power button: off and on ten times, once after a minute | on at once, every time | The screen stays dark: hold Volume down and Power for 8 seconds, then ask |
| 11 | Type a sentence in Text Editor, and a password somewhere | each letter you meant | Say which keys go wrong |
| 12 | Settings > Sensors: test each. Turn the phone (Auto-rotate on), cover the top, hold it to a lamp | the numbers change | The one that does not is the driver's, not a broken phone |

## 4. Wi-Fi, SIM card, calls
Take the PIN off the SIM card in your old phone first. **Never dial an emergency number to try it.**

| | Do | You should see | If not |
|---|---|---|---|
| 13 | Join your Wi-Fi, open a page, switch the screen off for ten minutes, open another | both pages | Settings > Network: off and on. Again: ask |
| 14 | 💻 **"the modem, steps 1 to 6"**: calls are switched off until this is done | in the end your provider's name in Settings > Mobile network | It stops at the first thing that differs. Phone and Messages say in words that there is no network until then |
| 15 | A text to your old phone, and one back; then five quickly | all of them, with a sound | Ask |
| 16 | Your old phone calls this one: open, locked, and dark for ten minutes | it rings within seconds, the page has Answer and Decline | Count how often of ten. Until it is ten of ten the SIM card stays in the old phone |
| 17 | Talk: at the ear, speaker, headphones; "Mute" | you hear each other; dark at the ear, light when you take it away | No sound: say which way, and who heard nothing |
| 18 | While it rings: swipe Home | a card at the top leads back to the call | Ask |
| 19 | Somebody else calls while you talk: "Hold, answer", then "Change" | the first call waits and comes back | "The network cannot hold" is an answer too: write it down |
| 20 | Mobile data off in Quick settings, then a call from the old phone | it still rings | **Important**: ask at once |
| 21 | Wi-Fi off, mobile data on: open a page. Aeroplane mode on and off | the page; after aeroplane mode calls and data come back | Ask |
| 22 | Bluetooth headphones: music, then a call | music; in a call choose them by hand. Nobody has heard a call on them yet | Use the phone's own; say so |

## 5. Alarms and sleep
| | Do | You should see | If not |
|---|---|---|---|
| 23 | An alarm in three minutes; lock the phone and put it down. Then one on silent | it rings and lights up | Use another alarm clock, also when it works, until ten have rung |
| 24 | An alarm in five minutes, then restart and leave it at "Enter your PIN" | it rings there, with Snooze and a slide to stop | Ask |
| 25 | 💻 **"sleep, steps 1 to 5"**. Until then the phone does not really sleep and the battery is empty after a day | screen off, asleep after 5 seconds, awake by the button, a call, a text, an alarm | It must ring twenty times of twenty before the phone may sleep |
| 26 | A night with sleep: per cent in the evening and in the morning | Settings > Battery says what woke it | Send that page |

## 6. Sound, camera, storage
| | Do | You should see | If not |
|---|---|---|---|
| 27 | Music through the speaker, quiet at first; pull headphones out while it plays | it stops when you pull them | A crackle: volume down, and say so |
| 28 | Camera: front first, then back; a photo, a video, the light | pictures in Preview. The back camera is the least sure thing on this phone | "The camera does not answer" is known; ask |
| 29 | A film, then the same on its side | it runs and turns | Say how it looks: stands still, wrong colours, green |
| 30 | A memory card you can do without: put it in, copy photos to it, "Take out safely", restart with it in | Files shows it, once and only it. **Nothing called EFS, MODEM or SYSTEM may ever be offered** | If it is: touch nothing there, switch off, ask |
| 31 | Record the screen for a minute | a video in Preview | Say so |

## 7. The rest, when there is time
| Do | You should see |
|---|---|
| Restart, and count the seconds to the PIN and from the PIN to Home | about a minute and a few seconds; more is worth saying |
| Leave six apps open, wait, come back to each | each where it was; one may say "Closed to save memory" |
| App Centre: "Fetch it", install a small app, leave App Centre meanwhile | a notification when it is done |
| Files > Shares: a folder of a computer at home. Print a photo (your Wi-Fi must be "Private" in Firewall) | both |
| Hotspot, with another phone in it. Whether this Wi-Fi chip can do it nobody knows | it says so when it cannot |
| Settings > Display > Night light on, Schedule "All the time", then Warmth from one end to the other. Screen off and on. Night light off | white gets warmer and less warm in soft steps; it is warm again at once when the screen comes back; off, it is as before. If anything looks wrong that stays wrong: restart, and leave it off |
| Lock the phone, let the screen go dark, have a text sent | a small light in the upper edge blinks blue every five seconds until the screen is lit (Settings > Notifications) |
| Largest text, dark mode, high contrast | everything readable, nothing cut off |
| 💻 **"frames"**: how many pictures came late, while you scroll through Settings | |
| Contacts from the old phone as a `.vcf` file (Contacts > Manage) | names when somebody calls |

What is not there, so that you do not look for it: calls without 2G (this phone has no calls over 4G here), picture messages, the fingerprint reader, printing from the browser, films from
Netflix and the like, Google's services.
