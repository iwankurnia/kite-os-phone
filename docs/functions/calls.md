# What Phone, Messages, Contacts, Clock and the screens of a call offer

Audit of function, 26 December 2026 ([AUDITS.md](../AUDITS.md), "The last two"), made from the code and the pictures. **Nothing here has run on the phone.**

How it was tried: **does** = tapped in the running app by `tests/mobile/does.py` (cases in `does_calls.py`), then the modem's stand-in was asked what it had heard and the files
were read as the next start reads them. **service**, **clock**, **parts** = `kiteos/src/tests/calls/test_*.py`, the real service or ring between two buses. **read** = the code that does it, followed to
its end. **pictures** = `tests/mobile/screens`. The numbers of a finding (H1, M2 ...) are explained at the end.

## Phone
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Recents | a favourite's picture calls (asks which number, if there are several) | does "a favourite's picture calls"; read contactsui.call_person | modem: dial | ok |
| Recents | long press on it: their page | does "holding a favourite's picture leads to the page" | page | ok |
| Recents, a row | tap: the person's or the number's page | pictures phone-person, phone-stranger | page | ok |
| Recents, a row | receiver: call back | does "the receiver in a row calls back" | modem: dial | ok |
| Recents, a row's menu | Call, Send a text, Add to contacts | read phoneapp.call_row, ui.call, ui.write_to | dial; kite-messages --to | ok |
| Recents, a row's menu | Block, Unblock, with Undo | does, both ways | phone.db blocked; a call from there is refused: service test_blocked | ok |
| Recents, a row's menu | Delete from the list, with Undo | does | phone.db, wiped after an hour: parts test_deleted_words | ok |
| Recents | several calls of one person on a day are one row | read RecentsPage.build | picture | ok |
| Recents | older calls come while scrolling | read near_end | 80 more | ok |
| Recents | looking at it makes missed calls seen (badge, notifications) | read RecentsPage.look, service do_SeeCalls | Unseen; service test_missed | ok |
| Recents | times | pictures phone-recents-12 | "2:10 pm" | mended (M1) |
| Recents, search | people by name or number, calls by number, "Call 0812 ..." for a new one | does "the search finds a person and calls"; read PhoneApp.found | dial | ok |
| Recents, menu | Missed calls only, All calls | read RecentsPage.more | list | ok |
| Recents, menu | Blocked numbers, Emergency call, Settings | does, by way of each | page | ok |
| Recents, menu | Delete the whole list, with Undo | does, both | phone.db | ok |
| Line card | says what stands in the way: no SIM card, PIN, PUK, aeroplane mode, no network, 4G only, refused, starting | service test_what_stands_in_the_way (each) | Line | ok |
| Line card | tap: PIN page, or aeroplane mode off | does "aeroplane mode off from Phone" | NetworkManager WwanEnabled | ok |
| Contacts tab | as Contacts, below | | | |
| Voicemail | enter and change its number; a tap calls it | does, three cases | calls.json, dial | mended (L1: letters were taken for "no number", without a word) |
| Keypad | digits, *, #, + by holding 0, delete one, hold: all | does "digits and the green button call"; read pad | dial | ok |
| Keypad | holding 1 calls voicemail | does | dial | ok |
| Keypad | who it is while typing; "3 more" to the search; the country of a number | pictures phone-keypad-match | | ok |
| Keypad | Add to contacts | read contactsui.add_number | page | ok |
| Keypad | long press on the number: paste; empty and green: the last number again | read pad.paste, pad.call | | ok |
| Keypad | codes such as *123#, answer back, close = cancel | does "a code goes to the network"; service test_codes | Ussd Initiate, Respond, Cancel | mended (L2: in aeroplane mode "The network did not accept this code") |
| Keypad | *#06# | read; Settings, About has the IMEI | | ok |
| Person's page | Call, Text, each number's row and button, long press: copy, text | read PersonPage; does "holding a number copies it"; "the receiver ..." for the same ui.call | dial, kite-messages | ok |
| Person's page | star | does "a favourite no more" | contacts.db | ok |
| A number's page | star | read | | mended (M2: it was there for a number without a name and did nothing) |
| A number's page | Add to contacts, Add to a contact | does, both | contacts.db | ok |
| Person's page | an email address | does "mail without an app for it" | | mended (M3: no app for mail on the phone, the tap did nothing: the address is copied, and it says so) |
| Person's page | menu: Edit, Save as a .vcf file, Copy the number, Block all numbers, Delete with Undo | does (file, delete, undo); read | Documents, contacts.db, blocked | ok |
| Person's page | the calls between us, birthday, address, groups, note | picture | | ok |
| Blocked numbers | Refuse hidden numbers | does; service test_hidden_numbers_are_refused_and_no_other | calls.json; modem: hang up | mended (H2: it refused everybody) |
| Blocked numbers | + a number, - lets through, Undo | does, both | blocked | mended (L1) |
| Settings | Ring, Vibrate, Silent | does; service test_ring_modes | shell.ini, sound and motor | ok |
| Settings | Ringtone, Text sound: KiteOS's, one's own, a song from Music, each with a button to listen | does (four, one in Settings); service test_a_ringtone_of_their_own; parts test_a_song_becomes_a_ringtone | calls.json, sound | new |
| Person's page | Ringtone for them | does "a ringtone for one person"; the same service test | calls.json, sound | new |
| Settings | Loudness, heard; Start softly; Vibrate; Turn over to silence; Sound for texts | does "each switch"; service test_ring_modes, test_silence_keys_and_turning_over, test_loudness_comes_from_the_volume_panel | calls.json, sound-levels.json, sound | ok |
| Settings | Ask for delivery reports | read kite-modemd at.rs (CNMI: no reports) and service.text_came | | mended (M4: it cost money with some operators and never showed anything: taken out) |
| Settings | Answers for calls you decline: add, change, delete, Undo; at most eight | does | calls.json | mended (M5: only the first five were offered in a call, a ninth was lost without a word, and with none there was still "Message") |
| Settings | Country: each of 68, or the SIM card's | does; parts test_canonical, test_emergency_abroad | calls.json, numbers written anew | mended (M6) |
| Settings | Blocked numbers, Voicemail number, SIM card | read | pages | ok |
| Links tel: | the number on the keypad, never dialled; one with * or # is not taken | read PhoneApp.open_part, parts test_dialable | | ok |

## SIM card
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| PIN page | the PIN, tries left, wrong: shakes and says so | does; service test_pin_and_puk; pictures sim-* | Sim.SendPin | ok |
| PUK page | the PUK, a new PIN twice, "not the same" | does | Sim.SendPuk | ok, order of the fields: only the phone |
| A card locked after a restart | a notification that leads to the PIN | service test_a_locked_card_says_so | notification | mended (M13: nothing said so; nobody could call until somebody opened Phone) |
| both | the card is taken out or opened elsewhere meanwhile | read SimPage.heard | the page changes | ok |

## The screen of a call
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Incoming | its page comes | does, all cases on this page | | mended (K1) |
| Incoming | Answer, Decline | does | Accept, Hangup, log | ok |
| Incoming | Message: a ready answer | does "an answer by text" | Hangup, send | mended (M5) |
| Incoming | Remind me: 10, 30 minutes, 1, 3 hours | does; service test_reminder | reminders; notification, wakes the phone (WakeFor) | ok |
| Incoming | Back and Home do not end it, a card leads back | service test_the_way_back_to_what_rings; tests/mobile/together/rings.py | notification | mended (H3) |
| Incoming | Volume keys silence it; so does the power key | service test_silence_keys..., test_the_power_key_silences; together/power.py | Sounding; screen stays lit | mended (H1: the power key locked and darkened the phone, which rang on) |
| Incoming | turn it over; where the answer will go (headset) | service; picture | | ok; the sensor only on the phone |
| Waiting | Ignore; Hold, answer; End, answer | does; service (6 tests) | HoldAndAccept, HangupAndAccept | ok, the network's part only on the phone |
| Talking | Mute, Speaker, the ways for the sound | service test_sound_of_a_call, test_a_bluetooth_headset | card's profile, kite-modemd | ok |
| Talking | Keypad: tones | does "a tone" | SendDtmf | ok |
| Talking | Hold, Add call, Change | does; read (opens the keypad) | HoldAndAccept | ok |
| Talking | Note | read: kite-notes, in the image since today | | ok |
| Talking | dark at the ear, light by the power key, the clock | service test_the_screen_at_the_ear and the two after it | screen-off, screen-on | ok |
| Talking | Home and other apps; a quiet notification with End call | service, rings.py | | ok |
| Ended | why, in words; Call again, Text, Close | does "Call again"; service test_dial_fails_in_words | dial | ok |
| On the lock | the same, without contacts, notes, a second call | read (locked=True); tests/mobile/lock | | ok |
| On the sign-in screen | Answer, Decline, End call | pictures shell-login-ringing; tests of phonelock | ModemManager | ok; left (L6: no key silences there) |
| Volume keys while talking | the call's loudness | service test_loudness... | kite-modemd, sound-levels.json | ok |

## Emergency calls
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Phone; lock; power menu | the numbers of the country and of the card; each asks once more, dead for 0.7 s; Not now | does "an emergency number is asked for first" (000999, a test number) | dial | mended (M6: 32 of the 68 countries Settings offers had only 112: 911 in Mexico, 110 in Germany could not be typed) |
| the same | Another number: only emergency numbers | read EmergencyView.show_pad; parts test_emergency_abroad | | ok |
| the same | without a SIM card, in aeroplane mode, in another call | service test_help_* | kite-modemd, NetworkManager | ok; whether a network takes it: **do not try** |
| the same | says before that it may not work | pictures phone-emergency-nosim, -none | | ok |
| Sign-in, first start | a pad of its own, Call, End call | picture shell-login-emergency; read phoneshell/emergency.py | ModemManager CreateCall | mended (M6: it took nine numbers whatever the country; the card's own were never found) ; left (L7) |
| Lock, power menu, Phone | **Emergency information** (27 December): what the owner wrote for a helper; a tap calls one of the people named there | does "a helper calls one of them"; pictures shell-lock-help, phone-emergency-info; `test_help.py` | dial | new |
| Sign-in | the same with the home shut; its call goes to ModemManager as an ordinary one, never as an emergency call; End call | pictures shell-login-help, -way, -calling; `test_help.py` | CreateCall, HangupAll; the image's test reads the copy as `_greetd` | new |
| Contacts, Manage; Settings, Security | write it: name, birth, blood group, allergies, medicines, illnesses, five people; Show it when locked; See what a helper sees; Call first; Take off, Undo | does (three); pictures contacts-help, -ask | emergency-info.json, `/var/lib/kite/help/UID/info.json` | new |

## Messages
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| List | open; swipe: Delete, Read; long press: Call, Add, Read, Unread, Block, Delete, Undo | does (six, two of them swipes); read ThreadsPage.row | phone.db | mended (H7: the menu; L3: "Mark as unread" where nobody had written did nothing) |
| List, menu | Mark all as read; From blocked numbers; Settings | does | phone.db | mended (M7: blocked ones older than the 40 newest conversations were "Nothing from blocked numbers") |
| List | draft, not sent, time, badge | pictures | | mended (M1) |
| New | by name, number, recent ones; which number, if several | does (two) | send | ok |
| Conversation | Send; parts counted; waits for a network; tried again; Send again | does; service test_sending* (4) | modem | ok |
| Conversation | a text begun is kept | does "what was begun is kept" | phone.db draft | mended (M8: only by Back; put away from Task view it was gone) |
| Conversation | Call; Contact, Add to contacts, Block, Delete | does "a stranger is blocked"; read | | ok |
| A text | Copy, Copy the code, Open a link (asks, says where), Send to somebody else, Delete, Undo, how many texts | does (delete, pass on); picture messages-link; parts test_the_place_a_browser_would_go_to | clipboard, xdg-open, send, phone.db | mended (L4: a waiting text brought back by Undo waited until the network changed) |
| Search | words, people; the found text is shown | read, picture | | ok |
| Settings for calls and texts | Phone's page | read | | ok |
| Notification | Reply, also from the shade; Copy code; Mark as read; tap | service test_reply_from_the_notification, test_a_text_comes, test_an_answer_that_cannot_be_kept... | send, wl-copy, phone.db | mended (M9: with a full storage the answer was gone without a word) |
| Notification | the same after a restart of the phone, of the shell or of the service | service test_notifications_from_before_a_restart | send | mended (H6: every button and a tap did nothing, a written answer was gone) |
| Notification, locked | "Unlock to read"; after the PIN the conversation | read phoneshell/lockfeed.py | | ok: nothing is answered over the lock, and nothing offers it |
| Not sent | Try again | service test_sending_fails... | send | ok |
| Links sms:, smsto: | number and words in the field, never sent | read MessagesApp.arrive | | mended (L5: the forms "sms:N&body=" and "SMSTO:N:words" made a conversation nobody could answer) |

## Contacts
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| List | favourites, letters, search by name, number, mail, group; 2,000 people | does; parts test_people; read Lazy | | ok |
| New, Edit | each field, kind of number, photo, Save; Back: "Go on editing" | does (two) | contacts.db; the caller's name: service test_people | mended (M10) |
| Groups | list and members | read | | mended (L8: an open group did not follow a change) |
| Manage | Bring contacts over; a file from another app is shown first | does "a file somebody sent is taken in"; parts test_import_* | contacts.db | ok |
| Manage | Save a copy; Duplicates, Merge, Undo | does (two); parts test_duplicates_and_merge | Documents | ok |
| Manage | SIM card: bring its contacts over | does "contacts come from the SIM card" | contacts.db | new; the card itself only on the phone |
| Manage; Messages, menu; Settings, Backup | **Move from an Android phone** (27 December): the steps; opens the files of SMS Backup & Restore, says what is in them and what stays behind; Add, Stop, Undo; twice makes nothing double | does (two); `test_oldphone.py` (24); pictures contacts-old-phone, -ask | phone.db | new; a real file of the app has not been tried: written after its maker's description |
| A person, menu | Show as a QR code: name, numbers, mail | picture phone-person-code; `tests/media/test_qr.py` reads it back | | new |
| anywhere | a file of contacts that is damaged | service test_a_file_of_contacts_that_is_none | put aside, new one | mended (H4: whoever was added was gone with the next start, for ever) |

## Clock
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Alarms | switch, new, change, delete, Undo | does (five) | clock.json; systemd: clock test_systemd_wakes_the_phone | ok |
| Alarm | hour and minute | picture clock-alarm-edit-12 | | mended (M1: no AM and PM with a 12-hour clock) |
| Alarm | Repeat, Sound (3, heard), Snooze (6), Vibrate, Ring on silent, Name | does (two); clock test_silent_mode | clock.json, ring | mended (L9: the sound went on after the page) |
| Alarms | a snoozed one | does "a snoozed alarm rings no more" | clock.json, systemd | mended (M11: one that rings once could not be told to stop: its switch was off already) |
| Alarms | Next alarm in ...; Loudness, heard | read | sound-levels.json | mended (M12) |
| Bedtime | time, days, Do not disturb until the alarm | clock test_bedtime, test_the_phone_restarts_in_a_quiet_night | notifications.json | mended (H5: after a restart at night Do not disturb stayed on for ever; and it switched off what somebody had switched on) |
| Ringing | Snooze, slide to stop, Start again (timer); volume key; 5 minutes, three times, "Missed alarm" | clock (12 tests), service test_alarm, rings.py | process, clock.json | ok |
| Ringing | on the sign-in screen | clock test_the_sign_in_screen_stops_it; pictures shell-login-alarm, -timer | door | ok |
| World clock | cities, add, to the top, delete, Undo | does "a city"; read | clock.json | mended (M12: another time zone or 12 hours only after Clock was started anew) |
| Timer | new, start, pause, back, change, delete, Undo | does (three); clock test_timer | clock.json, systemd | mended (L10: one that systemd refused stood still without a word) |
| Stopwatch | Start, Stop, Resume, Lap, Reset, Undo | does (two); read | clock.json | ok |
| all | a full storage | clock test_settings_without_room | memory until the restart | mended (L11: it said "Restart the phone", which would lose it) |

## Findings
K critical, H high, M medium, L low; the tables have the details.

| | What a person met | Cause | Now |
|---|---|---|---|
| K1 | a call or an alarm on the unlocked phone had no page, after 3 s a card | `CallScreen` used `self.watch` before it had one; `CallOverlay` tells at once that it rings. Since 3864ccd6 | set first |
| H1 | the power key locked and darkened the phone, which rang on | the shell never asked the calls service, and the service listened only at the ear | both |
| H2 | "Refuse hidden numbers" refused everybody | the modem says RING first, the number a moment later | waits 0.7 s for it |
| H3 | after one ring that was left, each later call had a card over its own page; after locking and opening the phone an alarm that was left had none | one flag for all programs that show it, never taken back | counted for each, gone with the ring |
| H4 | contacts added after the file was damaged were gone with the next start, for ever | the file stayed, the app worked in memory | put aside, a new one, and it says so |
| H5 | Do not disturb stayed on after a night with a restart: no call rang until somebody saw it. It also switched off in the morning what somebody had switched on | the note about it was in memory | on the disk, looked at with each start |
| H6 | notifications from before a restart of the phone, the shell or the service: every button and the tap did nothing, a written answer was gone | the service forgot which number was whose | kept in a file |
| H7 | the menu of a conversation (Call, Add, Unread, Block, Delete) did not open; in every list a long press or a swipe that began on somebody's picture did nothing | long press on a widget without a window; the kit's Avatar had a window of its own | on what lies in it; none |
| M1 | 24-hour times in Phone, Messages, missed calls, bedtime, and the wheels of an alarm, whatever Settings says | | 12 hours where wanted |
| M2, M3, M4 | a star for a number without a name; an email address; delivery reports: nothing happened | | gone; copied; taken out |
| M5 | answers by text: five of eight offered, a ninth lost, a button for none | | all; the + rests at eight |
| M6 | emergency numbers of 32 countries were missing; the sign-in's pad knew nine numbers for the whole world, and never the SIM card's | | listed; by the network's country and the card |
| M7, M8 | old blocked conversations not found; a text begun was gone when the app was put away | | |
| M9, M10 | full storage: an answer from a notification, Save in Contacts, star, delete, block: nothing happened and nothing was said | exceptions nobody showed | said in one place for all |
| M11 | a snoozed alarm that rings once could not be stopped | its switch is off already | "Do not ring again" |
| M12 | Clock showed the old time zone until it was started anew | read once | looked at each time it comes to the front |
| M13 | a locked SIM card after a restart: nobody could call, nothing said so | | a notification |
| L1 to L11 | in the tables | | |

**Left.** L6: on the sign-in screen no key silences a call (that screen may not speak to the owner's service; Decline and Answer work). Mended since ([calls-rest.md](../handover/calls-rest.md)): L7, the pad there asks the modem's daemon itself when there is no SIM card; the stopwatch does not jump when the clock is set; ringtones, texts and alarms with a sound of one's own; contacts from the SIM card.
