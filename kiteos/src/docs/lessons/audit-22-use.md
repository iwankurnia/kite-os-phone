# Audit of use of 2026.12.22 (27 December 2026, branch claude/audit-22-use)

A fresh auditor, on sandbox desks, at 28dac174. Nothing mended here. Weight: MUST / SHOULD / SMALL.
Pictures: `/tmp/claude-1000/s/562743745713/scratchpad/use22/pic/`.

## Settings > Region and language
- **SHOULD R1. The search does not find what people type** (`widgets.choose_from_list`, `locales.known`). Nothing at all for: `bahasa` (Indonesian's own name is "Bahasa Indonesia"; the list says "Indonesia (Indonesia)"), `traditional`, `simplified` (Chinese), `espanol`, `francais`, `turkce`, `cestina` (without their accents, which this keyboard does not have), `farsi`, `flemish`, `cantonese`, `turkey`, `holland`, `america`, `england`, `en-gb`, `de-CH`. `uk` shows Inuktitut first and not the United Kingdom; `usa` shows Hausa; `zh` shows Breton first ("Brezhoneg"): the start of a word should win. Accents should not count, "-" be as good as "_", and a few everyday words be known. Picture s.png.
- **SHOULD R2. A language being made ready is lost sight of when Settings is closed and opened again.** Steps: choose one, Add, close the window, open Settings > Region: the page shows the old language and nothing of the work; another can be chosen (which then ends in "Another language is being made ready"). When the work ends the new language is written but the open page goes on showing the old one, and "Use mine" then gives the whole computer the OLD language and says so. Picture f.png (page says Hindi, locale.conf says Lingala).
- **SHOULD R3. No way to stop it.** "Making the language ready" has no Cancel, also not while megabytes are fetched over a slow line (`kite-language` can be stopped, and puts everything back). The buttons are grey until it ends.
- **SMALL R4.** In the English names: "Tatar (, iqtelif)"; "Serbian (Serbia, latin)", "Uzbek (Uzbekistan, cyrillic)", "Catalan (Spain, valencia)": no capital, a word of the file, not of a person ("Latin letters"); "Chinese (China)", "Chinese (Hong Kong SAR China)" do not say Simplified or Traditional; "Burmese (Myanmar (Burma))"; "Unami (United States)" beside "Lenape".
- **SMALL R5.** The list begins with the languages that are ready, then the alphabet begins again (Arabic, English, German, Indonesian, Japanese, Afar ...) and nothing says why: a line or a word such as "Ready on this computer" is missing. Picture a2.png.
- **SMALL R6.** After words typed in the search are deleted again the present language is neither marked nor picked any more (last list in s.png).
- **SMALL R7.** "Use mine" for a language that is ready says "Making the language ready" while it works. "KiteOS itself is in English only", yet "The login screen ... now use Hindi": what it changes there (dates) is not said.
- **SMALL R8.** "Sign out now? All your apps are closed." reads as if they were closed already: "will be closed".
- **SMALL R9.** The row with the turning circle: circle and words stand 2 and 4 px further left than those of the rows above (pictures b4, c4). "The disk is full" ends without a full stop after a sentence that has one.
- **SMALL R11.** Text at 125 %: the list of languages stays 420 px wide and cuts the English names, the ones that are looked for: "German (Germa…", "Lingála (Repibiki demokratiki ya Kongó) · …". Picture Ob.png.
- **SMALL R10.** Between Choose and "Add this language?" a second or more passes with nothing to see (`kite-language missing`), and the button can be pressed again meanwhile.

## Hotel Wi-Fi
- **MUST W1. "“Home” wants you to sign in ... Until then there is no internet", with its button, stays in the notifications for ever**, also when signed in, on another network, or with none: `netsignin.Card` closes or replaces the card, but the list under the clock is a history that keeps what had gone into it (`notify.py`: CloseNotification and a transient replacement leave the record; `notify.dismiss` is what takes it out). Steps on a desk: Connectivity 2, ten seconds, Connectivity 4, ten seconds, press the clock. The red number counts it too. Pictures l.png, m.png.
- **SMALL W2.** The lock and login pages' small network sign stays a plain fan on a network that wants a sign-in or has no internet (picture n2).
- **SMALL W3.** In Quick settings > Wi-Fi the way to sign in is hidden: the row says "Sign-in needed" and the button comes only when the row is pressed (picture i1). Settings has it in the row.

## Settings > Battery > What may wake the computer
- **SHOULD B1. After a choice that could not be saved the switch stays in the wrong place, grey, for as long as Settings is open** (also after another page and back): the receiver is pulled out, its switch pressed, "The device is no longer connected.", Close: Network cable shows on and cannot be pressed, though it is off. `battery.show_wake` / `widgets.sync_rows`: the row's key (name, on) did not change, so the row is not made again, and `failed` does not set it. Pictures p2-p4.png.
- **SMALL B2.** Nothing on the page says that the lid and the power button always wake it (somebody who switches everything off may wonder), nor that a password is asked for. "A call from another computer" for Wake-on-LAN reads like a telephone.

## Quick settings > Bluetooth, the pairing question
- **SHOULD Q1. "That is not a number. Type the digits the device shows." is a dead end:** the wrong code has been answered with "Rejected" already (`quick.Bluetooth.answer` takes the question away before it looks at the text), so the digits typed next go nowhere: the question closes without a word and nothing is paired. A wrong code should leave the question open.
- **SMALL Q2.** The question has the same pale grey for its title, its words and the code: the code to compare, the one thing to look at, does not stand out (picture r.png). Nothing in it has the keyboard when a code is only compared, so Enter does nothing.
- **SMALL Q3.** Long names of devices end in "…" without a tooltip.

## App Centre
- **SMALL A1.** "Uninstall in App Centre…" opens the app's menu with "Move to the external disk" picked, above "Uninstall": somebody who asked for Uninstall and presses Enter moves the app. Uninstall should have the keyboard (picture v.png).
- **SMALL A2.** `--page` and `--app`: the page is right, but the keyboard's frame is drawn round "Home" in the side bar.
- **SMALL A3.** "Kept twice": the row is a path ("/home/kite/Videos.kept-20261227031500"), cut at its end, where the only part is that tells the two apart; a long name shows neither. "Show both" (and the notification's button) opens two windows almost on top of each other on 1366 x 768, so one sees one folder: side by side would show both. Picture u.png.
- **SMALL A4.** "Calculator is not in this list. It did not come from Debian or Flathub ...": "Debian" is no word for a person at home, and Brave, Claude and VS Code are in the list without having come from it. Its button is "OK" where the other questions say "Close".

## Settings > Backup
- **SHOULD K1. What a backup left out is one run-on paragraph** beside the button: up to a dozen sentences, one after another, all in the same pale grey, with "“Videos” is missing from the external disk and is not in this backup" (a loss) looking like "“Projects” leads to a place outside" (a detail). A line each, what is lost first and marked. Picture w.png, the middle one.
- **SMALL K2.** "“folder 0”, “folder 1” and 38 more lead to places outside your home folder": which 38 can be seen nowhere.
- **SMALL K3.** "is a file system of its own and is not in this backup" is no sentence for a person at home.

## Machines
- **MUST M1. A click on the job in the side bar is a trap:** the page of the job has no way back but Cancel. "Virtual machines" (picked already), Escape, Alt+Left, going to Images and back: always the job's page, until it ends. So for as long as a download runs no other machine can be started, stopped or seen, and the second of two jobs cannot be looked at. (`ui_foot.Work` → `show_page("vms", action="task")` → `show_task`; `view_stack` is only emptied by `back`.) Picture y.png.
- **SMALL M2.** With two jobs the side bar says "Copying “Windows 11 Enterpris…": "and 1 more" stands after the name and is what is cut.

(Firewall: nothing found. Cast page: opens, words fine; a real display is not there on a desk.)

## KiteOS in another language (desks under ar_EG, ja_JP, de_DE)
- **SHOULD L1. The login screen does not use the computer's language at all,** though Settings says "The login screen and new accounts use it" and "The login screen ... now use Hindi": its words and its date ("Sunday 27 December") are English under every language, and the lock screen's date too, while the calendar one press away says "الأحد 27 ديسمبر 2026", "Sonntag". `kitelock/clock.py` has the English names built in. Either the date follows the formats, as the calendar does, or the sentence goes. Pictures ar.png, ar4.
- **SHOULD L2. Files' side bar mixes two languages:** Home, Desktop, المستندات, Downloads, الموسيقى, الصور, الفيديو, Recent, Trash (Dokumente, Musik, Bilder in German), while the path beside it and the tab say "Documents" for the same folder, and the open dialog's list is the other language as well. KiteOS is English: the English name everywhere, or the folder's real name. Pictures ar_EG-a, ja_JP-a, de_DE-b.
- **SHOULD L3. Calculator, German formats: "1.000*2" is 2.** "1.234,56" and "1.234.567" are understood, a single "1.000", the way every bill there writes a thousand, silently is 1. Ask or say it, at least ("1.000 read as 1"). Picture ca.png. "3,14.15" is answered with "Unexpected '0.15'", which nobody typed.
- **SMALL L4.** The calendar's date is put together from English pieces: "27 12月 2026" and "12月 2026" (year first: "2026 12月 27") for 2026年12月27日 and 2026年12月; "27 Dezember 2026" without its full stop after 27; "2026 Dezember 27" with the year first. Each region has its own form for it (GLib's or ICU's).
- Fine: nothing turned round, nothing cut; Start, Quick settings, desktop, Settings, dialogs, lock and login pages, letters of ar, ja, de.

## Files, the new view
- **MUST F1. Ctrl+drag of chosen files leaves out the one held:** choose file 1, 2 and 3, hold Ctrl, drag file 2 into a folder: 1 and 3 are copied, 2 is not, nothing says so. With one chosen file nothing at all happens, though its picture hangs on the pointer. The press takes the held file out of the choice at once (`grid.py`); it should do so when the button is let go without a drag, as a plain click on one of several does now. Also with the drag begun first it works.
- **SHOULD F2. The pointer shows "+" (a copy) while files are moved:** dragging without a key into a folder of the same disk shows the plus and then says "Moved 2 items". Pictures G4, J.png.
- **SMALL F3.** Dragging several shows the picture and name of one of them and no number.
- **SMALL F4.** Menus name the key "Return" ("Open  Return", "Ctrl+Return"); every sentence of KiteOS says Enter.
- **SHOULD F5. Changing to Details throws away the choice of files:** three chosen in Icons, still three in Tiles; Ctrl+Shift+6: one; back in Icons: one. (Sorting, F5, a new file and another tab keep it.)
- **SHOULD F6. High contrast: chosen files can hardly be seen,** a pale blue behind the name (in Tiles without any line round it), where every other list of KiteOS has a dark outline. Pictures Oa.png, Ob.png.
- **SMALL F7.** An empty text file, as New > Text makes it, has the page with the cogwheel of a program ("Empty document"), whatever its name ends in. Picture M.png.
- Fluid: 5,000 files on this busy laptop: everything under 135 ms, sorting by size 128 and 220 ms.
- Good: rubber band, also with Ctrl; Shift, Ctrl, Home, End, Page Down, typed names, Ctrl+Space; renaming, undo and redo; dragging into folders, to the side bar, the Trash, the desktop; right click on one, several, none; tap, long press.

## Preview, Paint, printing, Video
- **SMALL P1.** Paint: Select all and Copy of a picture of 24 megapixels holds the window up for 390 ms (saving it 55 ms, a stroke 5 ms).
- **SMALL P2.** Paint, closed while it saves and something was drawn meanwhile: it says "the window closes when it is done", then stays open, with small words at the foot. The usual question (Save / Don't save) at that point would be plainer. Nothing is lost.
- **SMALL P3.** The print window: its first table heading, the narrow one with the picture of the printer, has no name for a screen reader (GTK's own). After Preview the print window is gone: Ctrl+P and all choices again.
- Good: Ctrl+S twice in Preview, closing right after it, both photos whole; subtitles stand above the bar while paused, also at 360 x 400 and after a jump; the preview's title.
- Not seen: the wheel over sliders and boxes (a desk has no wheel; only its test), Screenshot with a large screen, a finger that drags a file.

Looked at besides, nothing to mend: Region, Network and Battery at 360 x 400, also dark with text at 125 %; Quick settings' Wi-Fi with "Sign in", dark at 125 %; the notification with a VPN on; nothing opens over a locked screen; "No internet" after five seconds and gone at once; changes of network seven in a row; an app of KiteOS has no "Uninstall" in Start.

# Second look (27 December 2026, from 05:30, at 13f17cef; the compositor is the installed one)
Pictures 2*.png in the same folder.

- **Region: R1 to R11 hold.** Every word of R1 finds its language, `uk` the United Kingdom first; the list says "Ready on this computer" and "More languages"; Cancel before the password and in the middle of the letters both end with "Nothing was changed."; closed and opened again the work is there with Cancel; with nobody looking a notification says it is ready.
  - **SMALL N1 (new).** `hindi` has "Fiji Hindi" before "Hindi (India)" (the alphabet, both being whole words), and Enter takes the first. A name that begins with the word should come before one that has it inside.
- **L1, L4 hold.** Looked at on the login page under en_US ("5:35 am · Sunday, December 27"), ja, de and none ("Sunday 27 December": the day first); worked out for 19 regions and for no region at all: never a month first without one.
  - **SMALL N2 (new).** en_CA says "2026 December 7" (its figures' order used for words); CLDR has "December 7, 2026" there. fa_IR likewise.
- **W1 to W3, B1, B2, Q1 to Q3 hold** (the card gone from the list after signing in, after seven quick changes and after leaving the network; the switch back in its place and to be pressed again; a wrong code asked again, 1234 then answered, Enter pairs, the code large; the lock page's sign).
- **A1 to A4, K1, K3 hold;** `kite-files --select` also with hidden, missing, far-down files, two folders (two tabs) and a slash at the end.
  - **SMALL K2 holds in part:** "Show all" opens a box two lines high, whatever is in it: of 40 names two are seen, and the box must be scrolled inside the page (`backup.all_names`: the ScrolledWindow asks for no height, its label's 600 px do not reach `max_content_height`). Also only the arrow and its words open it, though the whole line looks like it. Picture 2mx.png.
- **Start's Recent holds:** Calculator, Text Editor, Paint, Music, Brave, Notes, opened by a command, the taskbar or a file, each came to the front at once, also past four; pinned apps and hidden ones (Font Viewer) are not in it, as before.
- **M1, M2 hold:** two jobs lead to the list with both; one job's page is left with Back, Escape, Alt+Left or "Virtual machines"; "2 jobs:" stands in front. Closing the window with two that do not answer: closed after ten seconds.
- **Settings at a row holds:** network firewall, battery wake, region week-start, about encryption, from Start's search too, open or closed before; "Open" beside Firewall opens it. Disk encryption says On and Off (put in by hand; a desk has no disk, so there the row is hidden and the page simply opens).
- **F1 to F7 hold:** Ctrl+drag of three, of one chosen, of one not chosen; Ctrl+click still takes one out; the hand for a move, the plus for a copy, the number; the same in Details, rows with their picture; the choice through Icons, Details, Tiles and back; dark outlines in high contrast in all four views; an empty text file looks like one.
- **L2, L3 hold** (German: 1.000*2 = 2000, 1.125 = 1125, 1.5+1 = 2,5, 0.500*2 = 1, "Not a number: 3,14.15"; the side bar English).
- **The password window, seen for the first time** (the shell's own card, with a made-up answer from polkit): "Settings wants to change the languages of this computer", wrong password, right one, two questions one after the other, a program with a long command and its details, a press beside it, Escape, keyboard alone; under German, dark, text at 125 %. Nothing to mend.
- **P1 to P3 hold:** Select all and Copy of 24 megapixels 140 and 123 ms (was 387) on the same busy laptop; Paint asks "Do you want to save changes" once the running save is over; the print window comes back behind its Preview with all in it, and its column has a name.
- **The wheel:** scroll events put into Settings' Display and Battery pages (a desk has no wheel): every drop-down kept its value and the page moved, with the keyboard in it too.
- **Screenshot** of 3840 x 2160: Copy and Save, and "Take another" right after Save: 5 ms at most, the file and the clipboard right.
- **Not looked at:** the new compositor (its packages are an artifact on GitHub and were not on this laptop; fetching files needs the owner's own yes), so "after closing a dialog the keyboard is with its own app" is not confirmed here. As before: real Wi-Fi, polkit's own answer, real printers, a finger that drags.

**Open after the second look, all SMALL: K2 (the box of names two lines high), N1 (Fiji Hindi first), N2 (en_CA). Nothing here holds the release.**
