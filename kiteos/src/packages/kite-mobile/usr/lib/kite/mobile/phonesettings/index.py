"""The pages of Settings on a phone, in the order of the list. No GTK here, and
no page is imported to show the list or its search."""
import collections

Entry = collections.namedtuple("Entry", "id title icon words module")


def _e(page, title, icon, words="", module=None):
    return Entry(page, title, icon, words, module or page)


# One card on the list for each group.
GROUPS = (
    ("Connections", (
        _e("network", "Network", "network-wireless-symbolic",
           "wifi wi-fi wireless internet flight aeroplane airplane mode ip address dns proxy password"),
        _e("mobile", "SIM and mobile network", "auth-sim-symbolic",
           "sim card pin puk cellular mobile data roaming apn 4g lte 3g 2g operator provider signal network type"),
        _e("hotspot", "Mobile hotspot", "network-wireless-hotspot-symbolic",
           "tethering share internet access point wi-fi password"),
        _e("bluetooth", "Bluetooth", "bluetooth-symbolic", "headphones pair device earbuds speaker watch files"),
        _e("vpn", "VPN", "network-vpn-symbolic", "wireguard openvpn tunnel private"),
        _e("printers", "Printers", "printer-symbolic", "print cups"))),
    ("Screen and sound", (
        _e("display", "Display", "smartphone-symbolic",
           "screen brightness text size font scale timeout screen off dim"),
        _e("sound", "Sound and vibration", "audio-speakers-symbolic",
           "volume ring ringtone vibrate silent mute microphone headphones output input"),
        _e("notifications", "Notifications", "notifications-symbolic", "do not disturb banners badges quiet"))),
    ("Look", (
        _e("appearance", "Appearance", "applications-graphics-symbolic",
           "dark light mode theme wallpaper background accent colour color icons font"),
        _e("accessibility", "Accessibility", "preferences-desktop-accessibility-symbolic",
           "contrast reduce motion screen reader orca large text vision sticky keys"))),
    ("Battery and touch", (
        _e("battery", "Battery", "battery-symbolic",
           "power battery saver balanced performance charge limit sleep screen off health use usage lock"),
        _e("keyboard", "Keyboard", "input-keyboard-symbolic",
           "typing on-screen layout connected words suggestions correction spelling emoji"),
        _e("gestures", "Gestures", "input-touchpad-symbolic", "swipe back home edge navigation"),
        _e("sensors", "Rotation and sensors", "rotation-allowed-symbolic",
           "rotate turn landscape light nearby proximity compass motion auto brightness"))),
    ("Apps and files", (
        _e("apps", "Apps", "view-app-grid-symbolic",
           "background paused permissions default apps start-up uninstall app info"),
        _e("storage", "Storage", "drive-harddisk-symbolic", "space free memory card sd clean up temporary files"),
        _e("search", "Search", "edit-find-symbolic", "index find files"),
        _e("backup", "Backup", "document-open-recent-symbolic", "restore copy save"))),
    ("Security and time", (
        _e("security", "Security", "system-lock-screen-symbolic",
           "screen lock pin password fingerprint face sign in sign-in lock after sim lock encryption"),
        _e("datetime", "Date and time", "preferences-system-time-symbolic", "clock time zone 24-hour"),
        _e("region", "Region and language", "preferences-desktop-locale-symbolic", "language formats currency"))),
    ("System", (
        _e("updates", "Updates", "system-software-update-symbolic", "upgrade new version release security"),
        _e("drivers", "Drivers", "application-x-firmware-symbolic", "firmware hardware modem wi-fi"),
        _e("troubleshoot", "Troubleshoot", "dialog-question-symbolic", "repair problem report log restart fix"),
        _e("developer", "Developer", "utilities-terminal-symbolic", "usb ssh debug terminal network"),
        _e("about", "About", "help-about-symbolic", "version model kernel processor memory phone information"))),
)
# A page's name in the list where its own is too long beside a value.
SHORT = {"mobile": "Mobile network"}
# Reached from the card with the person's name and picture, not a row of a group.
ACCOUNT = _e("account", "Your account", "avatar-default-symbolic", "name picture photo password avatar user")

PAGES = {e.id: e for _name, entries in GROUPS for e in entries}
PAGES[ACCOUNT.id] = ACCOUNT

# The laptop's page names, which other parts of KiteOS ask for, and the pages a
# phone leaves out: the nearest page answers.
ALSO = {"users": "account", "signin": "security", "touchpad": "gestures", "graphics": "about", "firmware": "drivers",
        "sim": "mobile", "wifi": "network", "power": "battery", "rotation": "sensors", "update": "updates"}


def route(text):
    """"apps/brave-browser" -> ("apps", "brave-browser"); (None, None) when
    there is no such page."""
    page, _, part = (text or "").strip("/").partition("/")
    page = ALSO.get(page, page)
    return (page, part or None) if page in PAGES else (None, None)


def page_ids():
    return [e.id for _name, entries in GROUPS for e in entries] + [ACCOUNT.id]
