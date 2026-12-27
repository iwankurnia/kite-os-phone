# What would make KiteOS on the phone better

27 December 2026. The owner: "if you found something that we can enhance please do that also before we move to phone". Not faults (those are in [OPEN.md](OPEN.md)): what is missing or
weak for somebody who comes from Android or iOS and carries this phone every day, in Indonesia, in Indonesian and English. The phone has 4 GB, eight slow cores and must stay
quiet at rest, so nothing here is made for its own sake. **Nothing here has run on the phone.**

## What people say
| Who | What they miss or what annoys them |
|---|---|
| Six weeks to months with a FuriPhone FLX1s (Debian, Phosh) [1] | the keyboard "forgets word completion", does not turn "dont" into "don't", does not part words run together, and does not always come in Qt apps; no fingerprint; hotspot, car audio; a notification that does not lead to its app |
| Another FLX1 owner, daily [2] | the calendar and what comes next, seen without opening an app; reliable GPS; which apps to take |
| Moving from Android to Sailfish, Ubuntu Touch [3] | "keyboards lack the autocorrect and prediction polish"; camera; GPS; VoLTE; banking and payment apps |
| postmarketOS asked its users for wishes [4] | "a better keyboard experience": completion, swiping, correction, guessing the key that was meant |
| Phosh's users [5][6] | the keyboard is "the weak point"; its completion has to be switched on in three places, with a dictionary one installs by hand; dictionaries kept on the phone, not on a server |
| Ubuntu Touch, open for years [7] | bringing over contacts, texts, call list and calendar from Android |
| Sailfish, first weeks [8] | learning the gestures; quick settings (KiteOS has them) |
| Every report | calls that can be relied on, first of all: that is the port's work, not here |

Two things only this country adds: public holidays and "cuti bersama", which a ministers' decree fixes each year [9], and disaster warnings: cell broadcast is part of
the 2026 spectrum licences, and the operators are still building it [10].

## The table
Worth: how many people meet it, how often. Work in steps of S (hours), M (a day or two), L (a week or more) for a person.

| # | What | Who misses it | Work | Memory, battery | Without the phone? | State |
|---|---|---|---|---|---|---|
| 1 | **Keyboard: suggestions and correction**, Indonesian and English at once, undo with one Backspace, learned words that stay on the phone | [1][3][4][5] nearly everybody who writes about it | M | 5 MB (word list read in place); nothing when closed | yes, but for a real thumb | see "Built" |
| 2 | **Calendar**: month, day, events with reminders, `.ics` files and invitations, Indonesia's holidays; the next event on Home and the lock screen | [2][7]; Home has a line for it that nobody writes | M | an app like the others (about 70 MB while open); one systemd timer for the next reminder | yes, but for the waking | see "Built" |
| 3 | **Weather**: now, hours, a week; rain is what counts here; a line on Home | what every phone has; Home's empty line | M | 2 kB fetched when looked at or at a shared check-in; no timer of its own | yes | see "Built" |
| 4 | **Emoji** on the keyboard | KiteOS's keyboard has none; half of all chats use them | S | the font is there already | yes | see "Built" |
| 5 | **Moving over from Android**: texts (the XML of "SMS Backup & Restore"), call list; contacts and photos have a way already | [7] | M | none | yes | see "Built" |
| 6 | **Emergency information** on the lock screen: blood group, allergies, whom to call | iOS and Android both have it; a helper cannot ask an unconscious person | S | none | yes | see "Built" |
| 7 | **Disaster warnings** (cell broadcast) | [10]; law elsewhere, coming here | M in ModemManager's plug-in for this modem, S in the shell | the modem listens anyway | no: only with the modem | after the phone's first calls |
| 8 | **QR codes in Camera** (Wi-Fi, links, a contact) | everyday thing here; payments by QRIS need a bank's app all the same | S to M | decoder only while Camera is open; each picture costs | yes, but for the lens | see "Built" |
| 9 | **A page of tips** for the gestures | [8] | S | none | yes | there: first start's page and Settings > Gestures |
| 10 | **Swipe typing** | [4] | L: a decoder that is good enough is most of the work | as 1 | hardly: it needs many real fingers | after 1 has been used for some weeks |
| 11 | Clipboard with several entries | habit from Gboard | S | must not keep passwords | yes | the strip has Paste; low |
| 12 | KiteOS in Indonesian | the owner's language; the system speaks English only | L: no text is prepared for it, some 4,000 sentences | none | yes | a decision for the owner; most of it on the laptop's side |
| 13 | Focus mode | | S | none | yes | Do not disturb, Clock's Bedtime and per-app switches do it |
| 14 | Torch by holding a key | | S | none | no | on the lock screen, in the shade, and as an action; a held key in a pocket is a torch in a pocket |
| 15 | Finding things in Settings; accents by holding a key; the caret along the space bar | | | | | **there already** |
| 16 | Maps, two-factor codes, a password safe | [2][3] | | | | Flatpaks do it (Organic Maps, Authenticator): App Centre could name them first |
| 17 | Banking apps, Android apps | [3] | | | | not by us: they ask for Google's device check |

### Left out, and why
- **Widgets** on Home beyond the three lines: each is a program that wakes. The lines are files, read when they change.
- **A calendar in the cloud** (CalDAV, Google): worth having, but it needs sign-ins, conflicts and check-ins of its own. The calendar keeps plain `.ics` files in one folder, one for each calendar, so a
  sync can come later without changing the app.
- **BMKG as the weather's source.** It is Indonesia's own and open, but its public files answer for a village's code (`adm4`), three days, one attribution; there is no place by coordinates, and nothing outside the country [11]. Its terms ask
  who builds on it by program to arrange that first [12]. Open-Meteo has any place, hours and days, no key. For **warnings** BMKG is the one source: a good next step, with their consent.

## Built
All on 27 December, on `wip/enhance` and `wip/enhance-2`; the hand-overs have runs and what is open ([handover/enhance.md](handover/enhance.md), [handover/enhance-2.md](handover/enhance-2.md)).

| | What | Where |
|---|---|---|
| 1 | Words over the keys, slips put right, both languages at once, learned words, private tabs, a switch for each | [MOBILE-KIT.md](MOBILE-KIT.md), "Words" |
| 4 | Emoji on the keyboard | the same |
| 2 | Calendar with reminders, files, invitations, Indonesia's holidays, birthdays | [CALENDAR.md](CALENDAR.md) |
| 3 | Weather, from Open-Meteo, for a place one names | [WEATHER.md](WEATHER.md) |
| 6 | Emergency information on the lock screen and at the sign-in, and whom to call from there | [MOBILE-CALLS.md](MOBILE-CALLS.md), "Emergency information" |
| 5 | Texts and the list of calls from "SMS Backup & Restore", and a page with the steps for everything else | the same, "From an old Android phone" |
| 8 | QR codes read by Camera and in a photo; shown for one's Wi-Fi and a contact | [MOBILE-APPS.md](MOBILE-APPS.md), "QR codes" |

**Then:** disaster warnings (7) as soon as the modem has made its first call. Nothing else in the table is worth as much and can be proven without the phone: swipe typing (10) needs many real
fingers, Indonesian for all of KiteOS (12) is the owner's decision, and the rest is there or low.

## Sources
Read on 27 December 2026; [5], [7], [10] and [12] from the search engine's summary only.
1. <https://etbe.coker.com.au/2026/04/14/furilabs-flx1s-finally-working/>
2. <https://itsfoss.community/t/furios-review-daily-driving-mobile-linux-now/15362>
3. <https://daily.dev/posts/i-m-switching-my-phone-from-android-to-linux--7sjxcrb4s>
4. <https://nura.eco/blog/2025/04/01/in-search-for-a-better-keyboard/>
5. <https://forums.puri.sm/t/horrible-keyboard-on-the-librem-5/13456>
6. <https://puri.sm/posts/opportunistic-word-completion>
7. <https://gitlab.com/ubports/ubuntu-touch/-/issues/1930>
8. <https://www.androidauthority.com/jolla-phone-2026-hands-on-3646591/>
9. <https://setneg.go.id/baca/index/inilah_skb_3_menteri_libur_nasional_dan_cuti_bersama_2027>, <https://setkab.go.id/en/govt-annnounces-2027-national-holidays-and-collective-leave-days/>
10. ITU workshop, Komdigi's slides: <https://www.itu.int/en/ITU-D/Regional-Presence/AsiaPacific/Documents/Projects/AI%20Powered%20Early%20Warning%20System/Presentations/Session%206.pdf>
11. <https://github.com/infoBMKG/data-cuaca>
12. <https://www.bmkg.go.id/ketentuan-penggunaan>
14. The files of SMS Backup & Restore, by its maker: <https://www.synctech.com.au/sms-backup-restore/fields-in-xml-backup-files/>
13. Open-Meteo's terms and licence: <https://open-meteo.com/en/terms>, <https://open-meteo.com/en/licence>
