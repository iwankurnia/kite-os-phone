"""Find QR codes in a picture: ZXing, through its C interface. The library is on every KiteOS (GStreamer's plug-ins need it);
it is loaded with the first picture that is looked at, and works while Python does other things."""
import ctypes

LIBRARY = "libZXing.so.3"
GREY, RGB = 0x01000000, 0x03000102      # ZXing_ImageFormat, ZXingC.h of 2.3
RGBA = 0x04000102
QR = 1 << 13                            # ZXing_BarcodeFormat_QRCode
PLAIN = 0                               # ZXing_TextMode_Plain: the words as they are, no signs for what cannot be seen
MOST = 4                                # codes in one picture
LONGEST = 8000                          # letters; the largest code holds 7,089 figures
_library = []


def library():
    """The library, or None where it is missing."""
    if not _library:
        try:
            _library.append(_prepared(ctypes.CDLL(LIBRARY)))
        except (OSError, AttributeError):
            _library.append(None)
    return _library[0]


def _prepared(z):
    pointer, number, yes = ctypes.c_void_p, ctypes.c_int, ctypes.c_bool
    for name, gives, *takes in (
            ("ImageView_new_checked", pointer, pointer, number, number, number, number, number, number), ("ImageView_delete", None, pointer),
            ("ReaderOptions_new", pointer), ("ReaderOptions_delete", None, pointer), ("ReaderOptions_setFormats", None, pointer, number),
            ("ReaderOptions_setTextMode", None, pointer, number), ("ReaderOptions_setMaxNumberOfSymbols", None, pointer, number),
            ("ReaderOptions_setTryHarder", None, pointer, yes), ("ReaderOptions_setTryDownscale", None, pointer, yes),
            ("ReadBarcodes", pointer, pointer, pointer), ("Barcodes_delete", None, pointer), ("Barcodes_size", number, pointer),
            ("Barcodes_at", pointer, pointer, number), ("Barcode_isValid", yes, pointer), ("Barcode_text", pointer, pointer), ("free", None, pointer)):
        call = getattr(z, "ZXing_" + name)
        call.restype, call.argtypes = gives, takes
    return z


def find(data, width, height, stride=0, kind=GREY, apart=0, hard=False):
    """The words of each code in the picture. DATA: bytes; APART: from one point to the next, 0 as KIND says. HARD: take
    more time over it, for a photo. [] when there is none, or it cannot be read."""
    z = library()
    if z is None or width < 21 or height < 21:
        return []
    out = []
    view = z.ZXing_ImageView_new_checked(data, len(data), width, height, kind, stride, apart)
    if not view:
        return out
    options = z.ZXing_ReaderOptions_new()
    z.ZXing_ReaderOptions_setFormats(options, QR)
    z.ZXing_ReaderOptions_setTextMode(options, PLAIN)
    z.ZXing_ReaderOptions_setMaxNumberOfSymbols(options, MOST)
    z.ZXing_ReaderOptions_setTryHarder(options, hard)
    z.ZXing_ReaderOptions_setTryDownscale(options, hard)
    found = z.ZXing_ReadBarcodes(view, options)
    if found:
        for i in range(z.ZXing_Barcodes_size(found)):
            code = z.ZXing_Barcodes_at(found, i)
            if code and z.ZXing_Barcode_isValid(code):
                words = z.ZXing_Barcode_text(code)
                if words:
                    text = ctypes.string_at(words).decode("utf-8", "replace")[:LONGEST]
                    z.ZXing_free(words)
                    if text.strip() and text not in out:
                        out.append(text)
        z.ZXing_Barcodes_delete(found)
    z.ZXing_ReaderOptions_delete(options)
    z.ZXing_ImageView_delete(view)
    return out


def in_pixbuf(pixbuf):
    """The codes in a photo, wherever and however large."""
    data, stride, height = pixbuf.read_pixel_bytes().get_data(), pixbuf.get_rowstride(), pixbuf.get_height()
    data += bytes(max(0, stride * height - len(data)))      # the last row has no filling at its end; ZXing counts it
    return find(data, pixbuf.get_width(), height, stride,
                RGBA if pixbuf.get_n_channels() == 4 else RGB, hard=True)
