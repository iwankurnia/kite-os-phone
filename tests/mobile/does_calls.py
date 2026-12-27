"""The cases of does.py for Phone, Messages, Contacts, Clock and the screen of a call: kiteos/src/tests/calls/scene.py has the
people, the calls and the texts, standin.py plays the modem and writes down what it is asked. What an app keeps is
read from its files (kept()), the way the next start of the phone would find it."""
import glob
import json
import os
import sqlite3

SETTINGS = ("emergency-info.json", "calls.json", "clock.json", "sound-levels.json", "notifications.json")


def kept(home):
    """One line for each setting's file, call, conversation, text, blocked number, reminder and person that is not deleted."""
    lines = []
    for name in SETTINGS:
        try:
            with open(os.path.join(home, ".config", "kite", name), encoding="utf-8") as f:
                lines.append("%s %s" % (name, json.dumps(json.load(f), ensure_ascii=False)))
        except (OSError, ValueError):
            pass
    for file, name, sql in (
            ("phone.db", "calls", "SELECT count(*) FROM calls WHERE deleted IS NULL"),
            ("phone.db", "call", "SELECT number, result FROM calls WHERE deleted IS NULL"),
            ("phone.db", "conversation", "SELECT number, unread, draft FROM threads WHERE last > 0"),
            ("phone.db", "text", "SELECT text, state FROM texts WHERE deleted IS NULL"),
            ("phone.db", "blocks", "SELECT count(*) FROM blocked"), ("phone.db", "blocked", "SELECT number FROM blocked"),
            ("phone.db", "reminder", "SELECT number FROM reminders"),
            ("phone.db", "texts", "SELECT count(*) FROM texts WHERE deleted IS NULL"),
            ("contacts.db", "people", "SELECT count(*) FROM people WHERE deleted IS NULL"),
            ("contacts.db", "person", "SELECT name, favourite, card FROM people WHERE deleted IS NULL")):
        path = os.path.join(home, ".local/share/kite/calls", file)
        if not os.path.exists(path):
            continue
        db = sqlite3.connect(path, timeout=2)
        try:
            lines += ["%s %s" % (name, " | ".join(str(v).replace("\r\n", " ") for v in row)) for row in db.execute(sql)]
        except sqlite3.Error as e:
            lines.append("%s: %s" % (name, e))
        finally:
            db.close()
    lines += ["file %s" % path for path in glob.glob(home + "/Documents/*") + glob.glob(home + "/*.vcf")]
    return "\n" + "\n".join(lines) + "\n"


ENV = {"an emergency number is asked for first, then called": {"KITE_EMERGENCY_TEST": "000999"}}
BLOCKED = ["tap More", "wait 400", "tap Blocked numbers", "wait 500"]
RINA = r"\+?(?:62|0)81200004417"

CALLS = (
    # -- Phone
    ("a favourite's picture calls", "phone-recents", ["tap Call Ayu"], [r"dial 0?\+?\d*81300001111"]),
    ("the receiver in a row calls back", "phone-recents", ["tap Call back 021 5550 19"], [r"dial \+6221555019"]),
    ("a row's menu blocks", "phone-row-menu", ["tap Block"], [r"\nblocked " + RINA]),
    ("and Undo lets them through", "phone-row-menu", ["tap Block", "wait 700", "tap Undo"], [r"\nblocks 1\n"]),
    ("a call goes from the list", "phone-row-menu", ["tap Delete from the list"], [r"\ncalls 8\n"]),
    ("the whole list goes, and comes back", "phone-recents", ["tap More", "wait 400", "tap Delete the whole list", "wait 700", "tap Undo"],
     [r"\ncalls 9\n"]),
    ("the whole list goes", "phone-recents", ["tap More", "wait 400", "tap Delete the whole list"], [r"\ncalls 0\n"]),
    ("hidden numbers are refused", "phone-recents", BLOCKED + ["tap Refuse hidden"], [r'calls.json .*"block_hidden": true']),
    ("a number is blocked by hand", "phone-recents", BLOCKED + ["tap Block a number", "wait 500", "type 0819 777 7777", "tap Block"],
     [r"\nblocked 08197777777\n"]),
    ("a number is let through again", "phone-recents", BLOCKED + ["tap Unblock 0819 0000 9999"], [r"\nblocks 0\n"]),
    ("the voicemail's number is kept", "phone-voicemail", ["tap Enter the number", "wait 500", "type 888", "tap Save"],
     [r'calls.json .*"voicemail": "888"']),
    ("and called", "phone-voicemail", ["tap Enter the number", "wait 500", "type 888", "tap Save", "wait 700", "tap Call voicemail"], [r"dial 888"]),
    ("holding 1 calls it, too", "phone-voicemail", ["tap Enter the number", "wait 500", "type 888", "tap Save", "wait 700", "tap Keypad", "wait 600",
                                                    "long 1"], [r"dial 888"]),
    ("digits and the green button call", "phone-recents", ["tap Keypad", "wait 600"] + ["tap %s" % k for k in (
        "0, hold", "8, TUV", "2, ABC", "1", "5, JKL", "5, JKL", "5, JKL", "7, PQRS")] + ["tap Call"], [r"dial 08215557\n"]),
    ("a code goes to the network and is answered back", "phone-recents", ["tap Keypad", "wait 600", "tap Star", "tap 1", "tap 0, hold", "tap 0, hold",
                                                                        "tap Hash", "tap Call", "wait 900", "tap Your answer", "type 1", "tap Send"],
     [r"code \*100#", r"answer 1"]),
    ("the search finds a person and calls", "phone-search", ["tap Call Ayu"], [r"dial 0?\+?\d*81300001111"]),
    ("an emergency number is asked for first, then called", "phone-emergency", ["tap 000999", "wait 1000", "tap Call 000999 now"], [r"dial 000999"]),
    ("vibrate", "phone-settings", ["tap Vibrate"], [r"ring_mode *= *vibrate"]),
    ("a ringtone", "phone-settings", ["tap Ringtone", "wait 500", "tap Dawn"], [r'calls.json .*"ringtone": "dawn"']),
    ("a song becomes the ringtone", "phone-tones-songs", ["tap Kettle Song", "wait 2500", "see Kettle Song"],
     [r'calls.json .*"ringtone": "/[^"]*/kite/sounds/ring/Kettle Song.wav"']),
    ("a sound for texts", "phone-settings", ["tap Text sound", "wait 700", "tap Drop"], [r'calls.json .*"text_tone": "drop"']),
    ("a ringtone for one person", "phone-person", ["tap Ringtone", "wait 700", "tap Marimba"], [r'calls.json .*"tones": \{"[^"]+": "marimba"\}']),
    ("each switch for ringing and texts", "phone-settings", ["tap Start softly", "tap Vibrate while", "tap Turn over", "tap Sound for texts"],
     [r"(?=.*\"rising\": false)(?=.*\"vibrate\": false)(?=.*\"flip_silences\": false)(?=.*\"text_sound\": false)"]),
    ("the country of numbers", "phone-settings", ["tap Country", "wait 500", "tap Brunei"], [r'calls.json .*"region": "BN"']),
    ("an answer for calls one declines", "phone-settings", ["tap Answers for", "wait 500", "tap Add an answer", "wait 500", "type Later!", "tap Save"],
     [r'calls.json .*"replies": .*"Later!"']),
    ("a number becomes somebody", "phone-stranger", ["tap Add to contacts", "wait 700", "tap Name", "type Mei Tan", "tap Save"],
     [r"\npeople 28\n", r"person Mei Tan .*\+6591234567"]),
    ("or one more of somebody", "phone-stranger", ["tap Add to a contact", "wait 700", "tap Ayu", "wait 700", "tap Save"],
     [r"\npeople 27\n", r"person Ayu .*\+6591234567"]),
    ("a favourite no more", "phone-person", ["tap No favourite"], [r"person Rina \| 0"]),
    ("holding a favourite's picture leads to the page", "phone-recents", ["long Call Ayu", "wait 700", "tap No favourite"], [r"person Ayu \| 0"]),
    ("holding a number copies it", "phone-person", ["long 0812 0000 4417", "wait 500", "tap Copy", "wait 500", "see Number copied"], [""]),
    ("holding an answer deletes it", "phone-settings", ["tap Answers for", "wait 600", "long On my way.", "wait 500", "tap Delete"],
     [r'calls.json .*"replies": \["I\'ll call you back.", "In a meeting. What\'s up\?", "Can\'t']),
    ("aeroplane mode off from Phone", "phone-recents-flight", ["tap Aeroplane mode is on"], [r"flight_mode *= *false"]),
    ("the PIN opens the card", "sim-pin", ["tap 1", "tap 2", "tap 3", "tap 4", "tap OK"], [r"pin 1234"]),
    ("the PUK and a new PIN", "sim-puk", ["tap %d" % d for d in range(1, 9)] + ["tap OK", "wait 500"] + ["tap 5", "tap 6", "tap 7", "tap 8", "tap OK", "wait 500"] * 2,
     [r"puk 12345678 5678"]),
    # -- the screen of a call
    ("Answer", "call-incoming", ["wait 600", "tap Answer"], [r"accept"]),
    ("Decline", "call-incoming", ["wait 600", "tap Decline"], [r"hang up", r"call " + RINA + r" \| declined"]),
    ("an answer by text", "call-answers", ["wait 600", "tap On my way."], [r"send " + RINA + " On my way", r"call " + RINA + r" \| declined"]),
    ("a reminder", "call-incoming", ["wait 600", "tap Remind me", "wait 300", "tap In an hour"], [r"hang up", r"reminder " + RINA]),
    ("Hold", "call-talking", ["wait 600", "tap Hold"], [r"hold and accept"]),
    ("a tone", "call-talking", ["wait 600", "tap Keypad", "wait 300", "tap 5, JKL"], [r"tone 5"]),
    ("End call", "call-talking", ["wait 600", "tap End call"], [r"hang up", r"call " + RINA + r" \| answered"]),
    ("Change between two", "call-two", ["wait 600", "tap Change"], [r"hold and accept"]),
    ("Hold and answer", "call-waiting", ["wait 600", "tap Hold the first"], [r"hold and accept"]),
    ("End and answer", "call-waiting", ["wait 600", "tap End the first"], [r"hang up and accept"]),
    ("Call again", "call-failed", ["wait 600", "tap Call again"], [r"dial " + RINA]),
    # -- Messages
    ("a text to a number", "messages-new", ["key KEY_BACKSPACE", "type 0819 777 7777", "wait 400", "tap Text to", "wait 900", "tap Message to", "type Hello there", "tap Send"],
     [r"send 08197777777 Hello there", r"text Hello there \| sent"]),
    ("a text to a person", "messages-new", ["tap Ayu", "wait 600", "tap Message to", "type Tomorrow!", "tap Send"], [r"send \+?\d*81300001111 .*Tomorrow!"]),
    ("one that failed is sent again", "messages-failed", ["tap Not sent. Send again"], [r"send " + RINA + " I am on my way"]),
    ("a text goes", "messages-text-menu", ["tap Delete"], [r"\A(?!.*\ntext There's a kite)"]),
    ("a text is passed on", "messages-text-menu", ["tap Send to somebody else", "wait 700", "type dad", "wait 400", "tap Dad", "wait 900", "tap Send"],
     [r"send \+?\d*81100002222 There's a kite"]),
    ("what was begun is kept", "messages-stranger", ["tap Message to", "type Still for sale", "tap Back"], [r"conversation \+6281900005050 \| 0 \| Still for sale"]),
    ("a stranger is blocked", "messages-stranger", ["tap Block"], [r"blocked \+?\d*81900005050"]),
    ("a conversation goes, and comes back", "messages-list", ["long Dad", "wait 400", "tap Delete the conversation", "wait 700", "tap Undo"],
     [r"conversation \+?\d*81100002222"]),
    ("a swipe deletes a conversation", "messages-list", ["drag 300 281 60 281"], [r"\A(?!.*\nconversation \+?\d*81100002222)"]),
    ("a swipe the other way: read", "messages-list", ["drag 60 156 300 156"], [r"conversation KITEBANK \| 0"]),
    # "Dad" is the picture before the row: a finger on it is a finger on the row
    ("unread again", "messages-list", ["long Dad", "wait 400", "tap Mark as unread"], [r"conversation \+?\d*81100002222 \| 1"]),
    ("all read", "messages-list", ["tap More", "wait 400", "tap Mark all as read"], [r"conversation KITEBANK \| 0"]),
    # -- Contacts
    ("somebody new", "contacts-new", ["type Mei Tan", "tap Phone", "type 0819 777 7777", "tap Save"], [r"\npeople 28\n", r"person Mei Tan"]),
    ("a changed name", "contacts-edit", ["tap Name", "type  Sari", "tap Save"], [r"person .*Sari"]),
    ("somebody goes, and comes back", "phone-person", ["tap More", "wait 400", "tap Delete", "wait 700", "tap Undo"], [r"\npeople 27\n"]),
    ("somebody goes", "phone-person", ["tap More", "wait 400", "tap Delete"], [r"\npeople 26\n"]),
    ("somebody as a file", "phone-person", ["tap More", "wait 400", "tap Save as"], [r"file \S*Rina.vcf"]),
    ("two become one", "contacts-doubles", ["tap Merge into one"], [r"\npeople 26\n"]),
    ("everybody as a file", "contacts-manage", ["tap Save a copy"], [r"file \S*Contacts \S*.vcf"]),
    ("a file somebody sent is taken in", "contacts-add-file", ["tap Add"], [r"\npeople 30\n", r"person Laras"]),
    ("contacts come from the SIM card", "contacts-sim", ["tap Add"], [r"\npeople 30\n", r"person Uncle Budi .*TEL[^|]*081900000421"]),
    ("contacts come from the SIM card", "contacts-sim", ["tap Add"], [r"\npeople 30\n", r"person Uncle Budi .*TEL[^|]*081900000421"]),
    ("mail without an app for it", "phone-person", ["tap rina@", "wait 600", "see No app for mail"], [""]),
    ("texts from an old phone", "contacts-old-phone-ask", ["tap Add", "wait 2500"], [r"text Text 7 from the old phone \| sent", r"\ntexts 12\d\d\n"]),
    ("and Undo takes them away", "contacts-old-phone-ask", ["tap Add", "wait 2500", "see 1,204 texts added", "tap Undo", "wait 1500"], [r"\ntexts \d\d\n"]),
    # -- emergency information
    ("what a helper should know", "contacts-help-ask", ["type Latex", "tap Save"], [r'emergency-info.json .*"allergies": "Latex"']),
    ("whom to call", "contacts-help-ask", ["tap Cancel", "wait 600", "tap Add a person", "wait 900", "tap Dad", "wait 900"],
     [r'emergency-info.json .*"name": "Dad", "number": "\+6281100002222"']),
    ("somebody is taken off, and comes back", "contacts-help", ["tap Rina", "wait 500", "tap Take off", "wait 700", "tap Undo"],
     [r'emergency-info.json .*"name": "Rina", "number": "\+6281200004417"\}, ']),
    ("a helper calls one of them", "phone-emergency-info", ["tap Emergency information", "wait 700", "tap Dad"], [r"dial \+6281100002222"]),
    # -- Clock
    ("an alarm off", "clock-alarms", ["tap Alarm 06:30"], [r'"id": "a1"[^}]*"on": false']),
    ("a new alarm", "clock-alarms-empty", ["tap Add an alarm", "wait 700", "tap Ring on silent", "tap Save"], [r'"on": true, "silent": false']),
    ("an alarm goes, and comes back", "clock-alarm-edit", ["tap Delete", "wait 700", "tap Undo"], [r'"id": "a3"']),
    ("days and a sound", "clock-alarm-edit", ["tap Repeat", "wait 500", "tap Monday", "tap Done", "wait 500", "tap Sound", "wait 700", "tap Chimes",
                                              "wait 500", "tap Back", "wait 700", "tap Save"], [r'"days": \[0\], "hour": 11, "id": "a3"[^}]*"sound": "chimes"']),
    ("a snoozed alarm rings no more", "clock-alarms-snoozed", ["tap Do not ring again"], [r'"snoozed": \{\}']),
    ("a timer stands still", "clock-timers", ["tap Pause Tea"], [r'"deadline": null, "id": "b1", "left": 1\d\d']),
    ("and back at its start", "clock-timers", ["tap Back to the start"], [r'"left": 2700.0']),
    ("a new timer", "clock-timer-new", ["tap Name", "type Noodles", "tap Start"], [r'"name": "Noodles"']),
    ("a city", "clock-city", ["tap Bahrain"], [r'"zone": "Asia/Bahrain"|"name": "Bahrain"']),
    ("the stopwatch goes on", "clock-stopwatch", ["tap Resume"], [r'"stopwatch": \{.*"started": \d']),
    ("and back to nothing", "clock-stopwatch", ["tap Reset"], [r'"stopwatch": \{"elapsed": 0(\.0)?, ']),
)
