"""Text Editor: reading and writing files (no GTK).

read_text() works out the encoding and the line ending, refuses what is not
text, and write_text() saves safely: a temporary file beside the target, then
a rename, keeping the permissions."""
import codecs
import errno
import os
import tempfile

from . import common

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
    """(bytes, the encoding they are in): UTF-8 when ENCODING has not every
    character of TEXT."""
    if newline != "\n":
        text = text.replace("\n", newline)
    try:
        return text.encode(encoding), encoding
    except (UnicodeEncodeError, LookupError):
        return text.encode("utf-8", "surrogatepass"), "utf-8"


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
    read-only stays as it is: the rename would not have asked. Returns the
    encoding it was written in."""
    target = os.path.realpath(path)
    if os.path.exists(target) and not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, "The file is protected (read-only). Save it under another name, or take the "
                              "protection off in Files." if common.on_phone() else "The file is read-only. Save it under "
                              "another name, or change that in its Properties in Files.", path)
    folder = os.path.dirname(target) or "."
    data, encoding = encode(text, encoding, newline)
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
    return encoding


def _umask():
    mask = os.umask(0)
    os.umask(mask)
    return mask


def display_name(path):
    from kitefiles import names
    return names.base(path) if path else "Untitled"


def same_file(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.abspath(a) == os.path.abspath(b)


PRINT_LINE = 2000               # characters: a longer line (packed JSON) is laid out in pieces of that size


def for_paper(text):
    """TEXT as it is printed: no empty lines after the last words, and no line so long that it holds the
    computer up (it is wrapped on paper anyway; broken at a space where there is one). GtkSourceView prints only
    the first page of a line of some hundred pages."""
    text = text.rstrip("\n")
    if len(text) <= PRINT_LINE:
        return text
    lines = []
    for line in text.split("\n"):
        while len(line) > PRINT_LINE:
            cut = line.rfind(" ", PRINT_LINE - 200, PRINT_LINE) + 1 or PRINT_LINE
            lines.append(line[:cut])
            line = line[cut:]
        lines.append(line)
    return "\n".join(lines)


def paper_title(name, most=70):
    """The name over each page, short enough for the page number beside it, with GtkSourceView's % signs doubled."""
    if len(name) > most:
        name = name[:most // 2] + "…" + name[-(most // 2 - 1):]
    return name.replace("%", "%%")
