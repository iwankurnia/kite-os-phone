"""What does.py taps in the media and tool apps, and where the effect is looked for: files, the clipboard, the
music's own answer on the bus, and which program was started with what (stand-ins that write into fake/asked.log).

(name, screen whose data and program it has, steps, what must be there in this order[, a shell command that shows it])"""
import os
import shutil

FILES = "find . -path ./fake -prune -o -path ./.cache -prune -o -type f -printf '%P %s\\n' | sort"
STAND_INS = ("kite-share", "kite-text", "kite-music", "kite-video", "kite-terminal", "kite-app-centre", "kite-settings", "kite-fonts", "lp", "xdg-open", "kite-contacts")
MUSIC = ("gdbus call --session --dest org.mpris.MediaPlayer2.kitemusic --object-path /org/mpris/MediaPlayer2 --method "
         "org.freedesktop.DBus.Properties.Get org.mpris.MediaPlayer2.Player %s")
KIND = "file='Pictures/Kite festival.%s'; python3 -c \"import sys; from PIL import Image; i = Image.open(sys.argv[1]); print(i.format, i.size)\" \"$file\""
CLIP = "python3 /repo/tests/mobile/data/clip.py"

CALENDAR = "cat .local/share/kite/calendar/mine.ics"

CASES = (
    # -- Files
    ("a file is copied by carrying it", "files-folder",
     ["tap More for Flight booking.pdf", "wait 300", "tap Copy", "wait 300", "tap Back", "wait 300", "tap Downloads", "wait 500",
      "tap Put them here"], [r"Documents/Flight booking.pdf 240000", r"Downloads/Flight booking.pdf 240000"], FILES),
    ("a file is moved", "files-folder",
     ["tap More for Flight booking.pdf", "wait 300", "tap Move", "wait 300", "tap Back", "wait 300", "tap Downloads", "wait 500",
      "tap Put them here", "wait 1200"], [r"\A(?!.*Documents/Flight booking.pdf).*Downloads/Flight booking.pdf 240000"], FILES),
    ("a deleted file is in the trash", "files-folder",
     ["tap More for Flight booking.pdf", "wait 300", "tap Move to the trash"],
     [r"Trash/files/Flight booking.pdf 240000", r"Trash/info/Flight booking.pdf.trashinfo"], FILES),
    ("and Undo brings it back", "files-folder",
     ["tap More for Flight booking.pdf", "wait 300", "tap Move to the trash", "wait 900", "tap Undo", "wait 900"],
     [r"\A(?!.*Trash/files/Flight).*Documents/Flight booking.pdf 240000"], FILES),
    ("the trash gives back what it had", "files-trash", ["tap Blurred.jpg", "wait 400", "tap Put back", "wait 900"],
     [r"\A(?!.*Trash/files/Blurred).*Blurred.jpg"], FILES),
    ("a file gets another name", "files-folder",
     ["tap More for Weekend plans.md", "wait 300", "tap Rename", "wait 400", "over Trip", "key KEY_ENTER"], [r"Documents/Trip\.md 39"], FILES),
    ("a new folder", "files-folder", ["tap More", "wait 400", "tap New folder", "wait 400", "type Kites", "tap Create"],
     [r"Documents/Kites"], "ls -d Documents/*"),
    ("an archive is made", "files-folder",
     ["tap More for Weekend plans.md", "wait 300", "tap Make an archive", "wait 400", "tap Make"], [r"Weekend plans.zip [1-9]"], FILES),
    ("Share gives the file to the share sheet", "files-folder", ["tap More for Weekend plans.md", "wait 300", "tap Share"],
     [r"kite-share \S*/Documents/Weekend plans.md"]),
    ("a text opens in the editor", "files-folder", ["tap Weekend plans.md"], [r"kite-text \S*/Documents/Weekend plans.md"]),
    ("a text without an ending, too", "files-folder", ["tap Read me", "wait 300"], [r"kite-text \S*/Documents/Read me"]),
    ("what nobody opens leads to App Centre", "files-folder", ["tap Budget 2027.ods", "wait 500", "tap Look in App Centre"],
     [r"kite-app-centre"]),
    ("a folder is kept on Home", "files-folder", ["tap More for Work", "wait 300", "tap Keep on Home"], [r"file://\S*/Documents/Work"],
     "cat .config/gtk-3.0/bookmarks"),
    ("a folder opens in Terminal", "files-folder", ["tap More", "wait 400", "tap Open in Terminal"],
     [r"kite-terminal --working-directory \S*/Documents"]),
    # -- Preview, a day with a picture
    ("a photo that was turned is saved turned", "preview-edit", ["tap Turn", "wait 700", "tap Save"], [r"JPEG \(1512, 2016\)"], KIND % "jpg"),
    ("a photo is saved as another kind", "preview-more",
     ["tap Save as another kind", "wait 500", "tap PNG", "wait 900", "tap Save"], [r"PNG \(2016, 1512\)"], KIND % "png"),
    ("a photo becomes the wallpaper", "preview-more", ["tap Use as wallpaper"], [r'"wallpaper": "\S*/Pictures/Kite festival.jpg"'],
     "cat .config/kite/desktop.json"),
    ("a deleted photo is in the trash", "preview-view", ["tap Delete"], [r"Trash/files/Kite festival.jpg"], FILES),
    ("a photo is shared", "preview-view", ["tap Share"], [r"kite-share \S*/Pictures/Kite festival.jpg"]),
    # -- Camera
    ("a photo is taken", "camera-taken", [], [r"Pictures/Camera/Photo [^\n]+\.jpg [1-9]"], FILES),
    # a code before the lens: nothing by itself, then what one taps
    ("a code opens nothing by itself", "camera-code-link", ["see kite.example", "wait 1500"], [r"\A(?!.*xdg-open)"]),
    ("a code's address opens", "camera-code-link", ["tap QR code", "wait 900", "see https://kite.example/festival?from=poster", "tap Open"],
     [r"xdg-open https://kite.example/festival\?from=poster"]),
    ("a code's contact goes to Contacts, which asks", "camera-code-person", ["tap Add to contacts"], [r"kite-contacts \S*/from-a-code.vcf"]),
    ("a code's network is joined", "camera-code-join", ["tap Join", "wait 900"], [r"AddAndActivateConnection2? .*maple-harbour"]),
    ("a payment is words", "camera-code-pay", ["see WARUNG AYU", "see KiteOS pays nobody", "wait 300"], [r"\A(?!.*(?:xdg-open|kite-contacts))"]),
    ("a code in a photo", "preview-code", ["tap Read a QR code", "wait 1500", "see The café by the pier"], [""]),
    ("a video is recorded", "camera-video", ["tap Stop recording", "wait 1500"], [r"Videos/Camera/Video [^\n]+\.mp4 [1-9]\d{3}"], FILES),
    ("the volume key takes a photo", "camera", ["ask gapplication action org.kiteos.Camera shutter"], [r"Pictures/Camera/Photo [^\n]+\.jpg [1-9]"], FILES),
    # -- Music, Video
    ("music stops at the end of the song, with another app in front", "music-songs",
     ["tap More", "wait 300", "tap Stop playing", "wait 400", "tap At the end of this song", "wait 400", "tap A Longer String", "wait 300",
      "front", "wait 6500"], [r"Paused", r"Dear Bandung"], MUSIC % "PlaybackStatus" + "; " + MUSIC % "Metadata"),
    ("without that it goes on", "music-songs", ["tap A Longer String", "wait 300", "front", "wait 5500"], [r"Playing"], MUSIC % "PlaybackStatus"),
    ("a song is shared", "music-menu", ["tap Share"], [r"kite-share \S*/Music/.*"]),
    ("a song goes to the trash", "music-menu", ["tap Move to the trash"], [r"Trash/files/"], FILES),
    # -- the tools
    ("a sound is recorded", "recorder-record", ["tap Stop and save", "wait 1500"], [r"Recordings/\S+.*\.(mp3|opus|ogg) [1-9]\d{2}"], FILES),
    ("a recording gets another name", "recorder-play", ["tap Rename", "wait 400", "over Rehearsal", "key KEY_ENTER"], [r"Recordings/Rehearsal\.wav"], FILES),
    ("a screenshot is there at once", "shot-taken", [], [r"Pictures/Screenshots/\S+.*\.png [1-9]"], FILES),
    ("and goes to the trash", "shot-taken", ["tap Delete"], [r"Trash/files/.*\.png"], FILES),
    ("a text is saved", "text-new", ["type Ask about the string", "tap Save", "wait 700", "tap Save"], [r"Ask about the string"],
     "cat Documents/Untitled.txt"),
    ("a text that nobody saved is kept", "text-new", ["type Ask about the string", "wait 2600"], [r"Ask about the string"],
     "cat .local/state/kite/text-drafts/*"),
    ("a sum is remembered", "calc-empty", ["tap 7", "tap Multiply", "tap 8", "tap Equals", "wait 1200"], [r'"7.u00d78",\s+"56"'],
     "cat .local/state/kite/phone/calc.json"),
    ("an answer is copied", "calc-empty", ["tap 7", "tap Multiply", "tap 8", "tap Equals", "tap Copy the answer"], [r"words: 56"], CLIP),
    # -- Notes
    ("a notebook is made", "notes-new", ["tap Name", "type Kite log", "tap Create", "wait 900"], [r'"title": ?"Kite log"'],
     "cat Documents/Notes/*/notebook.json"),
    ("typed words are on the disk while one types on", "notes-text", ["type Hold the line", "wait 1700"], [r'"text": ?"[^"]*Hold the line'],
     "cat Documents/Notes/*/pages/*.json"),
    ("a line that is written is on the disk", "notes-write", ["wait 1700"], [r"\b8 \S+/pages/"],
     "grep -o '\"type\":\"stroke\"' Documents/Notes/*/pages/*.json | sort | uniq -c"),
    ("a notebook is shared as a PDF", "notes-more", ["tap Share as a PDF"], [r"kite-share \S*/share/\S.*\.pdf"]),
    ("a notebook is encrypted", "notes-more",
     ["tap Encrypt with a password", "wait 500", "tap Password (at least 8 characters)", "type maple harbour", "tap The same password again", "type maple harbour", "tap Encrypt", "wait 2500"],
     [r'"encryption"'], "cat Documents/Notes/*/notebook.json"),
    ("Notes' settings open before anything is written, too", "notes-empty",
     ["tap More", "wait 400", "tap Settings", "wait 900", "see Set up sync"], [r"With a private git repository"], "screen"),
    ("Notes asks for what sync needs, and says what is wrong", "notes-library",
     ["tap More", "wait 400", "tap Settings", "wait 700", "tap Set up sync", "wait 500", "tap Address of the repository",
      "type git@example.org:sam/notes.git", "tap User name", "type sam", "tap Access token", "type token", "tap Connect", "wait 300",
      "see Address of the repository"], [r"begins with https://"], "screen"),
    # -- Calendar, Weather
    ("an event is written down", "cal-month", ["tap Add an event", "wait 600", "type Kite repair", "tap Save", "wait 900"],
     [r"SUMMARY:Kite repair", r"TRIGGER:-PT15M"], CALENDAR),
    ("its reminder has a timer", "cal-none", ["tap Add an event", "wait 600", "type Kite repair", "tap Save", "wait 1500"],
     [r"OnCalendar=20\d\d-", r"WakeSystem=true"], "cat .config/systemd/user/kite-clock-calendar.timer"),
    ("and Home its line", "cal-month", ["wait 900"], [r"Team sync at 1"], "cat .cache/kite/glance/event.json"),
    ("a deleted event is gone, only this day", "cal-month", ["tap Team sync", "wait 500", "tap Delete", "wait 500", "tap Only this day", "wait 900"],
     [r"SUMMARY:Team sync(?:(?!BEGIN:VEVENT).)*EXDATE"], CALENDAR),
    ("Undo brings an event back", "cal-month", ["tap Dinner with Rina", "wait 500", "tap Delete", "wait 700", "tap Undo", "wait 900"],
     [r"SUMMARY:Dinner with Rina"], CALENDAR),
    ("an event is changed", "cal-edit", ["tap Name", "type  and Ayu", "tap All day", "wait 500", "tap Save", "wait 900"],
     [r"DTSTART;VALUE=DATE:\d{8}\s+SUMMARY:[^\n]*and Ayu[^\n]*\n(?:(?!BEGIN:VEVENT).)*DTEND;VALUE=DATE:\d{8}"], CALENDAR),
    ("an event goes to another day", "cal-edit", ["tap Day", "wait 700", "drag 33 479 33 480", "wait 700", "tap Save", "wait 900"],
     [r"\A(?!.*Dinner with Rina).*Team sync"], "screen"),
    ("an invitation is taken", "cal-take", ["tap Add to my calendar", "wait 900"], [r"SUMMARY:Planning for the new year", r"ORGANIZER"], CALENDAR),
    ("an event is shared as a file", "cal-month", ["tap Dinner with Rina", "wait 500", "tap Share", "wait 500"], [r"kite-share \S*Dinner with Rina.ics"]),
    ("a holiday calendar is switched off", "cal-settings", ["tap Joint leave", "wait 500"], [r'"leave": false'], "cat .config/kite/calendar.json"),
    ("a place is removed and its weather forgotten", "weather-places", ["tap More for Yogyakarta", "wait 400", "tap Remove", "wait 700"],
     [r"\A(?!.*110).*106.8"], "cat .config/kite/weather.json; ls .cache/kite/weather"),
    ("who made the forecast is one tap away", "weather-now", ["see Weather data by Open-Meteo.com", "tap Weather data by Open-Meteo.com", "wait 900"],
     [r"browser https://open-meteo.com/"], "cat fake/asked.log"),
    ("another place on Home", "weather-places", ["tap More for Yogyakarta", "wait 400", "tap Show on Home", "wait 700"], [r"Yogyakarta.*Bogor"], "cat .config/kite/weather.json"),
    # -- the share sheet
    ("Copy puts a photo on the clipboard", "shell-share", ["tap Copy"], [r"image/png"], CLIP),
    ("Copy hands over other files as files", "shell-share-text", ["tap Copy"], [r"x-special/gnome-copied-files", r"uris: file://\S*Weekend%20plans.md"], CLIP),
    ("Show in Files", "shell-share", ["tap Show in Files"], [r"kite-files \S*/Kite festival.jpg"]),
    ("Bluetooth goes to Settings with the file", "shell-share", ["tap Bluetooth"], [r"kite-settings send-files \S*/Kite festival.jpg"]),
    ("Print asks which printer", "shell-share", ["tap Print", "wait 900", "tap Hall printer"], [r"lp -d Hall_printer -- \S*/Kite festival.jpg"]),
    # -- App Centre
    ("a package from a file is asked about, and only this very file is installed", "store-deb", ["tap Install"],
     [r"pkexec /usr/sbin/kite-storage install .*--expect-sha256 [0-9a-f]{64} .*lantern.deb"]),
)

if shutil.which("wf-recorder"):                 # (a test image of before 27 December 2026 has none)
    CASES += (("a screen recording that is killed can be played", "video-play-bare", ["ask python3 /repo/tests/mobile/data/cut_recording.py"],
               [r"Screen recording [^\n]+\.mp4", r"plays ([4-9]|1\d) s"], "cat fake/cut.txt"),)


def stand_ins(home, screen):
    """Programs that only write down that they were asked for. The one under test is not among them: it runs by its path."""
    folder = os.path.join(home, "fake", "bin")
    os.makedirs(folder, exist_ok=True)
    names = STAND_INS + (("kite-files",) if screen.startswith("shell-") else ())
    for name in names:
        path = os.path.join(folder, name)
        if os.path.exists(path):
            continue
        with open(path, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\necho "%s $*" >> "%s/fake/asked.log"\n' % (name, home))
        os.chmod(path, 0o755)
    with open(os.path.join(folder, "lpstat"), "w", encoding="utf-8") as f:
        f.write('#!/bin/sh\ncase "$*" in *-e*) echo Hall_printer ;; *) echo "no system default destination" ;; esac\n')
    os.chmod(os.path.join(folder, "lpstat"), 0o755)
    services = os.path.join(home, ".local/share/dbus-1/services")         # Bluetooth's file service is installed
    os.makedirs(services, exist_ok=True)
    with open(os.path.join(services, "org.bluez.obex.service"), "w", encoding="utf-8") as f:
        f.write("[D-BUS Service]\nName=org.bluez.obex\nExec=/bin/false\n")
    more = os.path.join(home, "Documents", "Read me")
    if os.path.isdir(os.path.dirname(more)):
        with open(more, "w", encoding="utf-8") as f:
            f.write("The string is in the shed.\n")
