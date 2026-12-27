"""Properties > Details: what is inside a picture, a song, a video or a PDF
(Windows' Details tab), read off the main loop; and the music tags that can
be changed there (title, artists, album, year, track, genre), written with
mutagen when it is installed.

read(path, content_type) returns [(section, [(label, text)])]. Nothing here
touches GTK, so it runs in a worker thread."""
import os

import gi

from kiteapps.common import kitetime

TAG_FIELDS = (("title", "Title"), ("artist", "Contributing artists"), ("albumartist", "Album artist"),
              ("album", "Album"), ("date", "Year"), ("tracknumber", "#"), ("genre", "Genre"))


def kind(content_type):
    ct = content_type or ""
    if ct.startswith("image/"):
        return "picture"
    if ct.startswith("audio/"):
        return "music"
    if ct.startswith("video/"):
        return "video"
    if ct == "application/pdf":
        return "pdf"
    return None


def read(path, content_type):
    k = kind(content_type)
    try:
        if k == "picture":
            return _picture(path)
        if k in ("music", "video"):
            return _media(path)
        if k == "pdf":
            return _pdf(path)
    except Exception:           # noqa: BLE001 - a damaged file shows no details, never an error
        return []
    return []


# -------------------------------------------------------------- pictures --

def _picture(path):
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    rows = []
    fmt, w, h = GdkPixbuf.Pixbuf.get_file_info(path)
    if w > 0 and h > 0:
        rows += [("Dimensions", "%d × %d" % (w, h)), ("Width", "%d pixels" % w), ("Height", "%d pixels" % h)]
    if fmt is not None:
        rows.append(("Format", fmt.get_description() or fmt.get_name()))
    out = [("Image", rows)] if rows else []
    try:
        from kiteapps import preview as pv
        camera = pv.describe_exif(pv.read_exif(path))
    except Exception:           # noqa: BLE001
        camera = []
    if camera:
        out.append(("Camera", camera))
    return out


# ---------------------------------------------------------- music, video --

def duration_words(seconds):
    seconds = int(round(seconds or 0))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def _media(path):
    gi.require_version("Gst", "1.0")
    gi.require_version("GstPbutils", "1.0")
    from gi.repository import GLib, Gst, GstPbutils
    from kiteapps import common
    if common.is_a_list(path):          # it would go to the internet for being looked at
        return []
    if not Gst.is_initialized():
        Gst.init(None)
    try:
        info = GstPbutils.Discoverer.new(5 * Gst.SECOND).discover_uri(GLib.filename_to_uri(path, None))
    except GLib.Error:
        return []
    media = []
    tags = info.get_tags()

    def text(name):
        if tags is None:
            return None
        ok, value = tags.get_string(name)
        return value if ok and value else None

    def number(name):
        if tags is None:
            return None
        ok, value = tags.get_uint(name)
        return value if ok and value else None

    for name, words in (("title", "Title"), ("artist", "Contributing artists"),
                        ("album-artist", "Album artist"), ("album", "Album")):
        if text(name):
            media.append((words, text(name)))
    year = None
    if tags is not None:
        ok, dt = tags.get_date_time("datetime")
        if ok and dt is not None and dt.has_year():
            year = dt.get_year()
        else:
            ok, date = tags.get_date("date")
            if ok and date is not None:
                year = date.get_year()
    if year:
        media.append(("Year", "%d" % year))
    if number("track-number"):
        media.append(("#", "%d" % number("track-number")))
    if text("genre"):
        media.append(("Genre", text("genre")))
    if text("comment"):
        media.append(("Comments", text("comment")))
    length = (info.get_duration() or 0) / Gst.SECOND
    if length:
        media.append(("Length", duration_words(length)))
    out = [("Media", media)] if media else []

    video = []
    for v in info.get_video_streams():
        w, h = v.get_width(), v.get_height()
        if w and h:
            video += [("Frame width", "%d" % w), ("Frame height", "%d" % h)]
        num, den = v.get_framerate_num(), v.get_framerate_denom()
        if num and den:
            video.append(("Frame rate", "%.2f frames/second" % (num / den)))
        if v.get_bitrate():
            video.append(("Data rate", "%d kbps" % (v.get_bitrate() // 1000)))
        break
    if video:
        out.append(("Video", video))
    audio = []
    for a in info.get_audio_streams():
        rate = a.get_bitrate() or a.get_max_bitrate()
        if not rate and length and not video:
            try:
                rate = int(os.path.getsize(path) * 8 / length)
            except OSError:
                rate = 0
        if rate:
            audio.append(("Bit rate", "%d kbps" % (rate // 1000)))
        if a.get_channels():
            audio.append(("Channels", {1: "Mono", 2: "Stereo"}.get(a.get_channels(), "%d" % a.get_channels())))
        if a.get_sample_rate():
            audio.append(("Sample rate", "%.1f kHz" % (a.get_sample_rate() / 1000.0)))
        break
    if audio:
        out.append(("Audio", audio))
    return out


# ------------------------------------------------------------------- PDF --

def _pdf(path):
    gi.require_version("Poppler", "0.18")
    from gi.repository import GLib, Poppler
    doc = Poppler.Document.new_from_file(GLib.filename_to_uri(path, None), None)
    rows = []
    for words, value in (("Title", doc.get_title()), ("Subject", doc.get_subject()),
                         ("Authors", doc.get_author()), ("Tags", doc.get_keywords())):
        if value:
            rows.append((words, value))
    rows.append(("Pages", "%d" % doc.get_n_pages()))
    made = doc.get_creation_date()
    if made and made > 0:
        rows.append(("Content created", kitetime.at("%-d %b %Y, ", made)))
    for words, value in (("Program name", doc.get_creator()), ("PDF producer", doc.get_producer()),
                         ("PDF version", doc.get_pdf_version_string())):
        if value:
            rows.append((words, value))
    return [("Document", rows)]


# ------------------------------------------------------- editable tags ---

def tag_editor_available():
    try:
        import mutagen  # noqa: F401
    except ImportError:
        return False
    return True


def read_tags(path):
    """{field: text} for TAG_FIELDS, or None when the tags cannot be
    changed here (no mutagen, not a kind it knows, unreadable)."""
    try:
        import mutagen
    except ImportError:
        return None
    try:
        f = mutagen.File(path, easy=True)
    except Exception:           # noqa: BLE001 - mutagen raises its own error kinds
        return None
    if f is None:
        return None
    out = {}
    for key, _words in TAG_FIELDS:
        try:
            values = (f.tags or {}).get(key) or []
        except (KeyError, ValueError):
            values = []
        out[key] = "; ".join(str(v) for v in values)
    return out


def write_tags(path, values):
    """Write {field: text} (only the fields given); an empty text removes
    the tag. Raises OSError (or mutagen's own error) when it cannot."""
    import mutagen
    f = mutagen.File(path, easy=True)
    if f is None:
        raise OSError("This kind of file has no tags that can be changed.")
    if f.tags is None:
        f.add_tags()
    for key, text in values.items():
        text = (text or "").strip()
        if text:
            parts = [p.strip() for p in text.split(";") if p.strip()] if key in ("artist", "genre") else [text]
            f[key] = parts
        elif key in f:
            del f[key]
    f.save()
