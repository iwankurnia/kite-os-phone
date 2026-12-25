"""Memory cards and sticks open by themselves, as on a laptop (kiteshell.drives): after a start, too, or backups, music
and photos on the card would wait until somebody opens Files. Not here: the phone's own storage, and anything put in
while the phone is locked, which waits for the unlock."""
from kiteshell import drives

import ownstorage


class CardSlot(drives.Drives):
    def consider(self, volume, quiet=False):
        if not self.app.locked and not ownstorage.built_in(volume):
            super().consider(volume, quiet)

    def unlocked(self):
        for volume in self.monitor.get_volumes():
            self.consider(volume)


def start(app):
    return CardSlot(app)
