"""What is said to a person about web apps, in one place."""
from . import fetch, rules, store

BACKGROUND = ((store.OFF, "Off"), (store.TIMES, "Now and then"), (store.ALWAYS, "Stay connected"))

EXPLAINED = {
    store.OFF: "Closed is closed: messages come only while its window is open.",
    store.TIMES: "KiteOS opens the site for a moment without a window, so that it can tell you what is new. Messages come a "
                 "little later.",
    store.ALWAYS: "Messages come at once. The site stays open without a window while you are signed in, which takes about "
                  "300 MB of memory and a little power all the time.",
}

OFTEN = "KiteOS opens the site for a moment without a window, so that it can tell you what is new."
# (measured: WhatsApp 6.8 s of processor a check, connected 2 to 4 s in five minutes; Telegram 2.7, connected 4 to 9)
CONNECT_INSTEAD = ("%s takes %s for each check. To stay connected takes about as much power as looking so often, and its messages "
                   "come at once. It keeps about 400 to 600 MB of memory for that.")
CHATTY = 40                     # s: what takes so long has a chat's open connection


def about(seconds):
    """"about 6 minutes", "about 40 seconds"."""
    return "about %d seconds" % (round(seconds / 10) * 10 or 10) if seconds < 90 else "about " + minutes(round(seconds / 60))


def explained(app, usual, takes, mains, battery):
    """What the page says of a way to look: USUAL seconds a check of APP takes (0: not known); TAKES: a round of all apps;
    MAINS and BATTERY: how long it really is between two looks at APP."""
    if app["background"] != store.TIMES:
        return EXPLAINED[app["background"]]
    step, usual = rules.interval(app), usual or rules.USUAL
    part = usual / max(step, battery)
    text = [OFTEN, "That takes little power, and messages come a little later." if part <= .05 else
            "One check takes %s, so a browser runs %s of the time for it." % (about(usual), "about a %s" % (
                "tenth" if part < .15 else "sixth" if part < .22 else "quarter"))]
    if battery > step * 1.2:
        real = "every %d minutes on battery" % round(battery / 60)
        if mains > step * 1.2:
            real += " and every %d on mains" % round(mains / 60)
        text.append("With these apps a check takes %s, so each is looked at about %s." % (about(takes), real))
    return " ".join(text)


def better_connected(app, usual):
    """The hint for an app that is asked so often, and so long each time, that a connection costs less; or None."""
    if app["background"] == store.TIMES and usual >= CHATTY and usual / rules.interval(app) > .1:
        return CONNECT_INSTEAD % (app["name"], about(usual))
    return None


LOOK_UP = {
    fetch.ADDRESS: "This is not a web address. One looks like this: chat.example.org",
    fetch.UNREACHABLE: "This site cannot be reached. Look at the address and your connection.",
    fetch.UNSAFE: "This site has no safe connection that this computer trusts.",
    fetch.REFUSED: "The site does not say what it is called. Give the app a name yourself.",
    fetch.CIRCLES: "The site sends its visitors round in circles. It may still work as an app.",
    fetch.TOO_LARGE: "The site does not say what it is called. Give the app a name yourself.",
    fetch.NOT_A_PAGE: "This address is a file, not a page. It may still work as an app.",
}

REASON = {
    rules.WINDOW: "It is open.", rules.OFFLINE: "You are not connected.",
    rules.SIGN_IN: "The network wants you to sign in first.", rules.METERED: "Paused: this connection is paid by use.",
    rules.KEYRING: "Paused until your passwords are unlocked. Open the app once.",
    rules.SAVER: "Paused in Battery saver.", rules.NO_BROWSER: "Paused: there is no browser for it.",
}


CONNECTED = "It is connected: messages come by themselves."


def asked(app, why, state):
    """(title, text) for somebody who asked for a check in Start or on the taskbar, when no message says it."""
    if why:
        return "%s was not looked at" % app["name"], why
    if state["result"] == rules.UNREACHABLE:
        return "%s cannot be reached" % app["name"], "Look at your connection, or try again later."
    if state["result"] == rules.SIGNED_OUT:
        return "%s asks for your sign-in" % app["name"], "Open it and sign in: then KiteOS can look for messages."
    if state["count"] > 0:
        return "%d unread in %s" % (state["count"], app["name"]), "As before: no new message came."
    if state["proved"] and state["result"] == rules.OK:
        return "Nothing new from %s" % app["name"], ""
    # Never anything heard from it: whether anybody is signed in there, or whether it tells at all, is not known.
    return "%s showed no message" % app["name"], "It was looked at for %s. If you are not signed in there, open it and do so." % seconds(state["took"])


def failing(app, result):
    """(title, text) after three checks in a row that came to nothing."""
    if result == rules.SIGNED_OUT:
        return "%s wants you to sign in again" % app["name"], "Until then it cannot look for messages in the background."
    return "%s cannot be reached" % app["name"], "It did not answer three times in a row. KiteOS keeps trying."


def minutes(n):
    return "%d minute%s" % (n, "" if n == 1 else "s")


def every(n):
    """In "every ...": 15 -> "15 minutes", 60 -> "hour"."""
    return "hour" if n == 60 else minutes(n)


def seconds(took):
    took = max(1, int(round(took)))
    whole, rest = divmod(took, 60)
    return " ".join(([minutes(whole)] if whole else []) + (["%d second%s" % (rest, "" if rest == 1 else "s")] if rest else []))


def size(n):
    return "%.1f MB" % (n / 1e6) if n >= 100_000 else "%d KB" % max(1, round(n / 1000))


def last_check(state, clock):
    """"Last check 14:02, 25 seconds, 1.2 MB": the state's line; CLOCK(unix time) writes the time."""
    if not state["when"]:
        return "Not checked yet"
    if not state["result"]:                     # nothing was checked: its window was closed then
        return "Open until %s" % clock(state["when"])
    line = "Last check %s, %s" % (clock(state["when"]), seconds(state["took"]))
    if state["bytes"]:
        line += ", " + size(state["bytes"])
    if state["messages"]:
        line += ", %d message%s" % (state["messages"], "" if state["messages"] == 1 else "s")
    ends = {rules.UNREACHABLE: "the site could not be reached", rules.SIGNED_OUT: "it asked for your sign-in",
            rules.CUT: "it was cut off", rules.BROKEN: "it did not work", rules.LIMIT: "it took all its time"}
    return line + (". " + ends[state["result"]].capitalize() if state["result"] in ends else "")


def connected(state, clock):
    """The same for an app that stays connected."""
    if state["running"] != "stay":
        return "Not connected now"
    if not state["result"]:
        return "Connecting…"
    if state["result"] == rules.OFFLINE:
        return "Waiting for your connection to come back"
    if state["result"] == rules.UNREACHABLE:
        return "The site does not answer since %s. KiteOS keeps trying." % clock(state["when"])
    if state["result"] == rules.SIGNED_OUT:
        return "Waiting for your sign-in: open the app"
    return "Connected since %s" % clock(state["when"] or state["started"])
