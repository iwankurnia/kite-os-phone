"""One call at the start of each minute, and at once when the clock was set,
the time zone's network time arrived or the phone woke from sleep: a timer of
the kernel's on the wall clock (timerfd, cancelled when the clock is set).
Between calls nothing runs; stop() while nobody can see a clock."""
import os
import time

from gi.repository import GLib


class Minutes:
    def __init__(self, callback):
        self.callback, self.fd, self.source = callback, None, 0

    def start(self):
        if self.fd is not None:
            return
        self.fd = os.timerfd_create(time.CLOCK_REALTIME, flags=os.TFD_NONBLOCK | os.TFD_CLOEXEC)
        self.source = GLib.io_add_watch(self.fd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_ERR, self._due)
        self._arm()

    def stop(self):
        if self.fd is not None:
            GLib.source_remove(self.source)
            os.close(self.fd)
            self.fd, self.source = None, 0

    def _arm(self):
        after = (int(time.time()) // 60 + 1) * 60
        os.timerfd_settime(self.fd, flags=os.TFD_TIMER_ABSTIME | os.TFD_TIMER_CANCEL_ON_SET, initial=after)

    def _due(self, fd, _condition):
        try:
            os.read(fd, 8)
        except BlockingIOError:
            return True
        except OSError:             # ECANCELED: the clock was set
            pass
        self._arm()
        self.callback()
        return True
