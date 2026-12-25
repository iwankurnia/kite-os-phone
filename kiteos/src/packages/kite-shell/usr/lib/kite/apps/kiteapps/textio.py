"""Text Editor: reading and writing files (no GTK).

read_text() works out the encoding and the line ending, refuses what is not
text, and write_text() saves safely: a temporary file beside the target, then
a rename, keeping the permissions."""
import codecs
import errno
import os
import tempfile

SNIFF = 8192


class NotText(Exception):
    """The file is not text (binary data)."""


def detect(data):
    """Return (encoding, text) for DATA (bytes). Raises NotText."""
    if data.startswith(codecs.BOM_UTF8):
        return "utf-8-sig", data.decode("utf-8-sig")
    if data.startswith(codecs.BOM_UTF16_LE) or data.startswith(codecs.BOM_UTF16_BE):
        try:
            return "utf-16", data.decode("utf-16")
        except UnicodeDecodeError:
            raise NotText("The file looks like UTF-16 text but is damaged.")
    head = data[:SNIFF]
    if b"\x00" in head:
        raise NotText("This file is not text (it contains binary data).")
    controls = sum(1 for b in head if b < 32 and b not in (9, 10, 12, 13, 27))
    if head and controls * 20 > len(head):
        raise NotText("This file is not text (it contains binary data).")
    try:
        return "utf-8", data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    return "iso-8859-1", data.decode("iso-8859-1")


def newline_of(text):
    """'\\r\\n', '\\r' or '\\n' by what the text uses most (default '\\n')."""
    crlf = text.count("\r\n")
    lf = text.count("\n") - crlf
    cr = text.count("\r") - crlf
    best = max((lf, "\n"), (crlf, "\r\n"), (cr, "\r"))
    return best[1] if best[0] else "\n"


def read_text(path):
    """Return (text, encoding, newline); text always uses '\\n'. Raises
    NotText, or OSError for files that cannot be read."""
    with open(path, "rb") as f:
        data = f.read()
    encoding, text = detect(data)
    newline = newline_of(text)
    if newline != "\n":
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text, encoding, newline


def encode(text, encoding, newline):
    if newline != "\n":
        text = text.replace("\n", newline)
    try:
        return text.encode(encoding)
    except UnicodeEncodeError:
        return text.encode("utf-8")


def stamp(path):
    """[time, size] of the file as it is now, or None: has somebody else written it?"""
    try:
        st = os.stat(path)
        return [st.st_mtime_ns, st.st_size]
    except (OSError, TypeError):
        return None


def write_text(path, text, encoding="utf-8", newline="\n"):
    """Save TEXT to PATH safely (temporary file, fsync, rename; permissions
    kept; a symlink is followed so the link survives). A file that is marked
    read-only stays as it is: the rename would not have asked."""
    target = os.path.realpath(path)
    if os.path.exists(target) and not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, "The file is protected (read-only). Save it under another name, or take the "
                              "protection off in Files.", path)
    folder = os.path.dirname(target) or "."
    data = encode(text, encoding, newline)
    fd, tmp = tempfile.mkstemp(prefix=".kite-save-", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            st = os.stat(target)
            os.chmod(tmp, st.st_mode & 0o7777)
            try:
                os.chown(tmp, st.st_uid, st.st_gid)
            except OSError:
                pass
        except FileNotFoundError:
            os.chmod(tmp, 0o666 & ~_umask())
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _umask():
    mask = os.umask(0)
    os.umask(mask)
    return mask


def display_name(path):
    from kitefiles import names
    return names.shown(os.path.basename(path)) if path else "Untitled"


def same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.abspath(a) == os.path.abspath(b)
