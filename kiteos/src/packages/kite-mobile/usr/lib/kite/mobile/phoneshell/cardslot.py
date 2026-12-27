"""Memory cards and sticks open by themselves, as on a laptop (kiteshell.drives): after a start, too, or backups, music
and photos on the card would wait until somebody opens Files. Not here: the phone's own storage, and anything put in
while the phone is locked, which waits for the unlock."""
import time

from kiteshell import drives

import ownstorage


READ = 60                       # s that a phone with much to do may take to read what is on a new card; GVfs gives up after five


class CardSlot(drives.Drives):
    waiting = ()                # put in while the phone was locked
    came = {}                   # drive -> when

    def __init__(self, app):
        self.came = {}
        super().__init__(app)
        self.monitor.connect("drive-connected", lambda _m, drive: self.came.update({drive: time.monotonic()}))
        self.monitor.connect("drive-disconnected", lambda _m, drive: self.came.pop(drive, None))
        # opened, and let go of again: by somebody who takes it out
        self.monitor.connect("mount-removed", lambda _m, mount: self.came.pop(mount.get_drive(), None))

    def just_come(self, volume):
        if super().just_come(volume):
            return True
        when = self.came.get(volume.get_drive())
        return when is not None and time.monotonic() - when < READ

    def consider(self, volume, quiet=False):
        if ownstorage.built_in(volume):
            return
        if self.app.locked:
            self.waiting = [*self.waiting, volume]
        else:
            super().consider(volume, quiet)

    def phone_unlocked(self):               # (`unlocked` is Drives' own, called by the bus)
        """Only those: a card that was ejected and is still in the slot stays closed."""
        waiting, self.waiting = self.waiting, ()
        there = self.monitor.get_volumes()
        for volume in waiting:
            if volume in there:
                self.consider(volume)


def start(app):
    return CardSlot(app)
