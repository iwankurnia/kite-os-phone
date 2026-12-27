"""Memory cards and sticks open by themselves, as on a laptop (kiteshell.drives): after a start, too, or backups, music
and photos on the card would wait until somebody opens Files. Not here: the phone's own storage, and anything put in
while the phone is locked, which waits for the unlock."""
from kiteshell import drives

import ownstorage


class CardSlot(drives.Drives):
    waiting = ()                # put in while the phone was locked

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
