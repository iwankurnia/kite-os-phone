"""Settings > Gestures: what the edges of the screen do, and how much moves. The
compositor owns the edges (docs/PHONE-UX.md); they cannot be switched off, so
there are no switches for them here."""
import kitemobile as km
import kiteui

from .. import desktop, host

util = desktop.module("util")
WAYS = (("go-home-symbolic", "Home", "Swipe up from the bottom. Again on Home: all apps"),
        ("view-paged-symbolic", "Open apps", "Swipe up from the bottom and slow down on the way"),
        ("media-playlist-consecutive-symbolic", "The app before or after", "Swipe sideways along the bottom"),
        ("go-previous-symbolic", "Back", "Swipe in from the left or the right edge. It shows where it leads before you let go"),
        ("notifications-symbolic", "Notifications", "Swipe down from the top, left half"),
        ("emblem-system-symbolic", "Quick settings", "Swipe down from the top, right half"),
        ("view-app-grid-symbolic", "Change Home", "Hold a finger on an empty place there"))


class Page(host.PhonePage):
    rows = (("ways", "What the edges do", "home back open apps notifications quick settings swipe"),
            ("motion", "Reduce motion", "animation movement fade"))

    def build(self):
        ways = km.Card(*(km.Row(title, text, icon=icon, lines=3) for icon, title, text in WAYS))
        self.quiet = False
        self.motion = self.keep("motion", km.SwitchRow("Reduce motion", "Everything fades where it moves otherwise",
                                                       on_change=self.on_motion))
        self.anchor("ways", ways)
        return host.body(ways, km.Card(self.motion),
                         host.note("A finger that leaves the edge slowly can go back: nothing happens until you let go."))

    def shown(self):
        settings = host.gsettings("org.gnome.desktop.interface")
        self.quiet = True
        self.motion.switch.set_active(settings is not None and not settings.get_boolean("enable-animations"))
        self.quiet = False

    def on_motion(self, on):
        """As on the Accessibility page."""
        if self.quiet:
            return
        settings = host.gsettings("org.gnome.desktop.interface")
        if settings is not None:
            settings.set_boolean("enable-animations", not on)
        kiteui.run_async(lambda: util.wf_set("kite-shell", "reduce_motion", "true" if on else "false"))
