"""Settings' pages as Start finds them: page, title, symbol, what else people
call it. No GTK. (Settings has its own, finer search inside.)"""

SETTINGS = (
    ("network", "Network", "preferences-system-network-symbolic", "wi-fi wifi wlan internet mobile data sim hotspot flight"),
    ("bluetooth", "Bluetooth", "preferences-system-bluetooth-symbolic", "headphones earbuds pair speaker"),
    ("vpn", "VPN", "network-vpn-symbolic", "wireguard private"),
    ("display", "Display", "preferences-desktop-display-symbolic", "screen brightness night light rotation resolution"),
    ("sound", "Sound", "preferences-desktop-sound-symbolic", "volume ringtone ring vibrate microphone speaker"),
    ("notifications", "Notifications", "preferences-system-notifications-symbolic", "do not disturb alerts lock screen"),
    ("appearance", "Appearance", "preferences-desktop-wallpaper-symbolic", "wallpaper dark mode light theme accent colour background"),
    ("accessibility", "Accessibility", "preferences-desktop-accessibility-symbolic",
     "text size large contrast screen reader reduce motion"),
    ("battery", "Battery", "preferences-system-power-symbolic", "power saver sleep charge background"),
    ("storage", "Storage", "media-floppy-symbolic", "space memory disk clean"),
    ("keyboard", "Keyboard", "preferences-desktop-keyboard-symbolic", "typing language layout"),
    ("datetime", "Date and time", "preferences-system-time-symbolic", "clock time zone 24 hour"),
    ("region", "Region and language", "preferences-desktop-locale-symbolic", "country format translation"),
    ("users", "Accounts", "preferences-system-users-symbolic", "name picture person user"),
    ("signin", "Sign-in", "dialog-password-symbolic", "pin password face fingerprint lock"),
    ("apps", "Apps", "preferences-desktop-apps-symbolic", "default permissions uninstall startup"),
    ("backup", "Backup", "emblem-synchronizing-symbolic", "restore copy"),
    ("firmware", "Updates", "system-software-update-symbolic", "upgrade version new security"),
    ("troubleshoot", "Troubleshoot", "system-help-symbolic", "problem report log help"),
    ("about", "About this phone", "preferences-system-details-symbolic", "version name model imei"),
)


def settings_found(words):
    """[(page, title, symbol)] for WORDS: titles that start so first."""
    parts = words.casefold().split()
    if not parts:
        return []
    found = []
    for place, (page, title, icon, also) in enumerate(SETTINGS):
        name = title.casefold()
        known = name.replace("-", "").split() + name.split() + also.replace("-", "").split() + also.split()
        if all(any(w.startswith(p) for w in known) for p in parts):
            found.append((0 if name.startswith(parts[0]) else 1, place, (page, title, icon)))
    return [row for _rank, _place, row in sorted(found, key=lambda f: f[:2])]
