"""What the phone says about its encryption. No GTK. The numbers are those of
docs/ENCRYPTION.md, "What it is worth": change both or neither."""

ON = "On. After a restart your files open only with your PIN or recovery key"
OFF = "Off. Somebody with this phone in hand and the right tools could read what is on it: do not keep on it what nobody may see"
DAMAGED = "The key on this phone is damaged. After the next restart your PIN will not open it, only your recovery key. If you do not have that, " \
          "copy your files to a card or a computer now."
AGAIN = "A phone is encrypted when it is set up. This one was set up before, or its storage could not do it: set it up again to encrypt it. Back up first."
KEEP = "Write it down and keep it away from the phone. It opens the phone when you forget your PIN. Without either, your files are gone for good."
CLEAR = "KiteOS itself and which apps you have, your name and wallpaper, Wi-Fi passwords, the times of your alarms, " \
        "texts that come between a restart and your PIN, and memory cards."
BEFORE = "After a restart alarms and calls ring before you enter your PIN. Callers show as numbers, and texts wait until you have."


def worth(digits):
    """What the PIN (its number of digits; 0: a password) is worth against somebody
    who has copied the storage."""
    if 0 < digits < 8:
        return "Your PIN has %s digits. That stops a finder, a thief and a repair shop. An expert with your phone and a fast computer " \
               "can try them all within hours: a password of ten or more random letters and digits stops them too." % \
               {6: "six", 7: "seven"}.get(digits, digits)
    if digits:
        return "Your PIN has %d digits. An expert with your phone and a fast computer needs %s to try them all. A password of ten or " \
               "more random letters and digits holds for good." % (digits, "days" if digits == 8 else "weeks" if digits == 9 else "months or more")
    return "A password of ten or more random letters and digits, or four random words, holds against experts too. A shorter one, or one from " \
           "a list, does not."


def short_worth(digits):
    """The same for the first start, where there is still time to choose another"""
    if digits:
        return "%s digits stop a thief, not an expert: for that go back and choose a long password." % \
               {6: "Six", 7: "Seven", 8: "Eight"}.get(digits, str(digits))
    return "A long one that nobody can guess stops even experts."


def answer(what):
    """Why there is no recovery key, or the phone does not open with it"""
    return {
        "wrong": "That is not the right one. Try again.",
        "wait": "Too many wrong tries. Wait a while, then try again.",
        "damaged": "The key on this phone is damaged. Only your recovery key opens it now.",
        "plain": "This phone is not encrypted.",
    }.get(what, "That did not work. Try again.")


def new_problem(new, again=None):
    """What is wrong with a new PIN or password, as Settings asks for it"""
    if new.isdigit() and len(new) < 6:
        return "A PIN has at least six digits."
    if not new.isdigit() and len(new) < 8:
        return "A password has at least eight characters."
    if len(new) > 500 or "\n" in new:
        return "That is too long."
    if again is not None and new != again:
        return "The two are not the same."
    return ""


def looks_whole(key):
    """32 signs, whatever stands between them: worth asking kite-crypt"""
    return len([c for c in key if c.isalnum()]) == 32


def spelled(key):
    """For a screen reader: sign by sign"""
    return ", ".join(" ".join(group) for group in key.split("-"))
