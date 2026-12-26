"""Printing that cannot fail. The shell's and the lock screen's messages go
to files in the home folder; on a full disk every print() there raises, in
the middle of whatever was being done (the lock screen locked and could not
say so), and what stays in Python's buffer turns a good exit status into 120
(the lock screen's watcher then takes an unlock for a crash and locks again).

    quietlog.install()      stdout and stderr: a line that cannot be written is lost
"""
import io
import os
import sys


class Quiet(io.TextIOBase):
    encoding, errors = "utf-8", "replace"

    def __init__(self, fd):
        super().__init__()
        self.fd, self.part = fd, ""

    def writable(self):
        return True

    def fileno(self):
        return self.fd

    def write(self, text):
        self.part += text
        if "\n" in text:
            self.flush()
        return len(text)

    def flush(self):
        data, self.part = self.part.encode("utf-8", "replace"), ""
        try:
            while data:
                data = data[os.write(self.fd, data):]
        except OSError:
            pass


def install():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (OSError, ValueError, AttributeError):
            pass
    sys.stdout, sys.stderr = Quiet(1), Quiet(2)
