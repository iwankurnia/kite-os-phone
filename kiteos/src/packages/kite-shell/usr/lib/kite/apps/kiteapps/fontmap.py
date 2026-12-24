"""Drawing a font file that is not installed, and only that file.

Pango draws with fontconfig's fonts. A font map of our own with a fontconfig
configuration of our own that holds nothing but the file (FcConfigCreate +
FcConfigAppFontAddFile, set on the map with pango_fc_font_map_set_config)
draws that file and never anything else: a character the font lacks shows
as a box, not as another font's letter, which is what a font viewer should
show. The process's own fonts are untouched (Pango 1.56's
pango_font_map_add_font_file would add the file to every app in the shared
app host). Measured on this laptop: a few milliseconds per file.

    fonts = FileFonts(path)          # None-safe: fonts.map is None when it fails
    ctx = fonts.context(widget)      # a Pango context for drawing in WIDGET
"""
import ctypes
import ctypes.util

import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

_libs = None


def _load():
    global _libs
    if _libs is None:
        fc = ctypes.CDLL(ctypes.util.find_library("fontconfig") or "libfontconfig.so.1")
        fc.FcConfigCreate.restype = ctypes.c_void_p
        fc.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        fc.FcConfigAppFontAddFile.restype = ctypes.c_int
        fc.FcConfigDestroy.argtypes = [ctypes.c_void_p]
        ft2 = ctypes.CDLL("libpangoft2-1.0.so.0")
        ft2.pango_fc_font_map_set_config.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        ft2.pango_fc_font_map_set_config.restype = None
        pointer = ctypes.pythonapi.PyCapsule_GetPointer
        pointer.restype = ctypes.c_void_p
        pointer.argtypes = [ctypes.py_object, ctypes.c_char_p]
        _libs = (fc, ft2, pointer)
    return _libs


class FileFonts:
    def __init__(self, path):
        self.path = path
        self.map = None
        self.error = None
        try:
            fc, ft2, pointer = _load()
            font_map = PangoCairo.FontMap.new()
            if "Fc" not in font_map.__gtype__.name:        # PangoCairoFcFontMap
                raise RuntimeError("Pango does not use fontconfig here")
            config = fc.FcConfigCreate()
            if not config or not fc.FcConfigAppFontAddFile(config, path.encode()):
                if config:
                    fc.FcConfigDestroy(config)
                raise RuntimeError("fontconfig could not read the file")
            ft2.pango_fc_font_map_set_config(pointer(font_map.__gpointer__, None), config)
            fc.FcConfigDestroy(config)          # the map keeps its own reference
            self.map = font_map
        except (OSError, AttributeError, RuntimeError, ValueError) as e:
            self.error = str(e)

    def families(self):
        return sorted(f.get_name() for f in self.map.list_families()) if self.map else []

    def context(self, widget):
        """A context of this map that draws like WIDGET's text (its
        resolution, so the text size setting counts, and its font options)."""
        own = widget.get_pango_context()
        if self.map is None:
            return own
        ctx = self.map.create_context()
        options = PangoCairo.context_get_font_options(own)
        if options is not None:
            PangoCairo.context_set_font_options(ctx, options)
        PangoCairo.context_set_resolution(ctx, PangoCairo.context_get_resolution(own))
        return ctx


def description(family, style, size_pt=None):
    """A Pango font description for FAMILY in fontconfig's STYLE words
    ("Bold Italic", "SemiBold Condensed")."""
    desc = Pango.FontDescription()
    desc.set_family(family)
    if style:
        words = Pango.FontDescription.from_string("Sans " + style)
        desc.set_weight(words.get_weight())
        desc.set_style(words.get_style())
        desc.set_stretch(words.get_stretch())
    if size_pt:
        desc.set_size(int(size_pt * Pango.SCALE))
    return desc
