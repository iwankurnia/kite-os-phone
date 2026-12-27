"""A PDF's form, for Preview: its fields and what is known of them, their values put into a Poppler document, and
what Preview itself adds to a page (words, a signature) as the PDF's own annotations. No GTK here.

Poppler knows the fields, takes the values, draws them, and saves them as an addition at the end of the file: the rest
of it is not touched. What it does not tell (a field's comb, whether it must be filled in, sums made by JavaScript) is
read through qpdf, once, and only when there is a form. Values with letters outside the usual Latin ones Preview draws
itself (Pango): Poppler writes Arabic letter by letter from the left, leaves an emoji out, and puts a whole font of
three megabytes into the file for one Japanese word.

Places are those of the page as it is shown, before the person turns it: points, from its top left.
See docs/PREVIEW.md, "Forms and signatures"."""
import hashlib
import io
import math
import os
import re
import subprocess
import time
import unicodedata

from . import pdffile, preview as pv

READ_ONLY, REQUIRED = 1, 1 << 1
MULTILINE, PASSWORD, NO_SPELL, COMB, RICH = 1 << 12, 1 << 13, 1 << 22, 1 << 24, 1 << 25
KEEP_ONE, RADIO, PUSH, TOGETHER = 1 << 14, 1 << 15, 1 << 16, 1 << 25
COMBO, EDITABLE, SEVERAL = 1 << 17, 1 << 18, 1 << 21
UNSEEN = 1 | 2 | 32                 # an annotation's flags: invisible, hidden, no view
LONG = 10000                        # letters of one value that are laid out here; more would stop the window
PAD = 2.0                           # points between a field's edge and its words


class Field:
    """One place on a page where something is filled in. Several can show the same value: they have one `group`."""

    def __init__(self, src, page, ident, kind, name, area):
        self.src, self.page, self.id, self.kind, self.name, self.area = src, page, ident, kind, name, area
        self.group = str(ident)
        self.place = (0, 0, 0, 0)           # as the file has it, less the corner of what is seen of the page: see match()
        self.unsure = False                 # what Poppler and qpdf say about it does not agree: nothing is filled in there
        self.value = None                   # as in the file
        self.label = ""                     # the words the form has for it (its tooltip)
        self.readonly = self.required = self.multiline = self.password = self.comb = self.rich = False
        self.keep_one = self.together = self.editable = self.several = False
        self.maxlen, self.align, self.size, self.colour, self.family = 0, 0, 12.0, (0, 0, 0), "sans-serif"
        self.options, self.exports = [], []
        self.on = None                      # a check box's or radio button's own state's name
        self.turn = 0                       # how its words stand to the page as shown, degrees clockwise
        self.fill = self.line = None        # its own background and frame, and the frame's width
        self.width = 1.0
        self.hint = ""                      # "dd/mm/yyyy"
        self.signed = False                 # digitally
        self.simple = False                 # its form is one of which only Poppler knows (Form.simple)
        self.apart = False                  # its value is another object's, of which this is one place on a page
        self.twice = False                  # two of its options are kept under the same word
        self.worked_out = False             # other programs work it out by a script: whoever fills it in here has to
        self.covered = False                # a picture of a signature lies in it already

    def words(self):
        """What it is called, for a tooltip and a screen reader."""
        name = self.label or re.sub(r"\[\d+\]", "", self.name.split(".")[-1]).replace("_", " ").strip() or "Field"
        name = name[:300] + "…" if len(name) > 300 else name
        return name + (" (%s)" % self.hint if self.hint and self.hint.lower() not in name.lower() else "")


class Form:
    def __init__(self, src=0):
        self.src = src
        self.pages = {}                     # page index -> its fields, in the order Tab goes through them
        self.groups = {}                    # group -> fields
        self.calculates = False             # it relies on JavaScript for sums
        self.xfa = None                     # "only": nothing but Adobe's XFA; "too": beside an ordinary form
        self.signed = False                 # it bears a digital signature
        self.simple = False                 # only what Poppler knows of it is known
        self.partly = False                 # that, or some of its fields are unsure

    def fields(self):
        return [f for n in sorted(self.pages) for f in self.pages[n]]

    def is_on(self, field, value):
        """Whether a check box or radio button is on while its group has VALUE: the number of the one that was
        chosen. Another of the same name in the file is on with it, where the form wants that."""
        if not value or value == field.id:
            return bool(value)
        other = next((f for f in self.groups[field.group] if f.id == value), None)
        return other is not None and field.together and field.on is not None and other.on == field.on


# ------------------------------------------------------------- reading it --
def words_of(value):
    """The text of a string in qpdf's JSON."""
    if not isinstance(value, str):
        return ""
    if value.startswith("u:"):
        return value[2:]
    if value.startswith("b:"):
        try:
            raw = bytes.fromhex(value[2:])
        except ValueError:
            return ""
        return raw.decode("utf-16", "replace") if raw[:2] in (b"\xfe\xff", b"\xff\xfe") else raw.decode("latin-1")
    return ""


def _dict(objects, value):
    value = pv.resolve(objects, value)
    return value if isinstance(value, dict) else {}


def _list(objects, value):
    value = pv.resolve(objects, value)
    return value if isinstance(value, list) else []


def _climb(objects, ref):
    """(reference, dictionary) of REF and of what it hangs under, to the top."""
    seen = set()
    while isinstance(ref, str) and ref not in seen and len(seen) < 60:
        seen.add(ref)
        d = pv.resolve(objects, ref)
        if not isinstance(d, dict):
            return
        yield ref, d
        ref = d.get("/Parent")


def _inherits(objects, ref, key):
    for _ref, d in _climb(objects, ref):
        if key in d:
            return pv.resolve(objects, d[key])
    return None


def _number(value, other=0):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else other


def the_form(objects):
    """(the catalogue's reference, the AcroForm's or None, the AcroForm)"""
    root = _dict(objects, (objects.get("trailer") or {}).get("value")).get("/Root")
    form = _dict(objects, root).get("/AcroForm")
    return root, form if isinstance(form, str) else None, _dict(objects, form)


def widgets(info):
    """{page index: [reference]}: the places on each page that hang in the form's tree."""
    objects = info["qpdf"][1]
    known, todo = set(), list(_list(objects, the_form(objects)[2].get("/Fields")))
    while todo:
        ref = todo.pop()
        if isinstance(ref, str) and ref not in known:
            known.add(ref)
            todo += _list(objects, _dict(objects, ref).get("/Kids"))
    out = {}
    for n, page in enumerate(info["pages"]):
        refs = [r for r in _list(objects, _dict(objects, page["object"]).get("/Annots")) if isinstance(r, str) and r in known]
        if refs:
            out[n] = list(dict.fromkeys(refs))
    return out


def full_name(objects, ref):
    return ".".join(reversed([words_of(pv.resolve(objects, d["/T"])) for _ref, d in _climb(objects, ref) if "/T" in d]))


def _alike(a, b):
    """Two readings of one name: signs that programs write in different ways do not count."""
    return a == b or re.sub(r"[^A-Za-z0-9.]", "", a) == re.sub(r"[^A-Za-z0-9.]", "", b)


_KINDS = {"text": "/Tx", "check": "/Btn", "radio": "/Btn", "push": "/Btn", "combo": "/Ch", "list": "/Ch", "sign": "/Sig"}


def match(info, fields):
    """{a field's number: its reference in the file}. Poppler and qpdf look at the same file and do not agree about all of it:
    Poppler leaves out what has no kind it knows, and a file can be made so. So nothing is counted. A field is the one
    of its page with the same place, the same full name and the same kind; when there is none, or more than one that are
    not places of one field, it is left out."""
    objects, out, taken = info["qpdf"][1], {}, set()
    there = widgets(info)
    places = {}
    for n, refs in there.items():
        ox, oy = pv.page_box_origin(objects, info["pages"][n]["object"])
        for ref in refs:
            rect = [_number(v, None) for v in _list(objects, _dict(objects, ref).get("/Rect"))]
            if len(rect) == 4 and None not in rect:
                places.setdefault(n, []).append((ref, (min(rect[0::2]) - ox, min(rect[1::2]) - oy, max(rect[0::2]) - ox, max(rect[1::2]) - oy),
                                                 _inherits(objects, ref, "/FT"), full_name(objects, ref)))
    for f in fields:
        same = [ref for ref, rect, kind, name in places.get(f.page, ())
                if kind == _KINDS[f.kind] and all(abs(a - b) < 0.1 for a, b in zip(rect, f.place)) and _alike(name, f.name)]
        if len({terminal(objects, ref) for ref in same}) == 1:
            ref = next((r for r in same if (f.page, r) not in taken), None)
            if ref is not None:
                taken.add((f.page, ref))
                out[f.id] = ref
    return out


def terminal(objects, ref):
    """The field a widget belongs to: the nearest with a name of its own, which has the value."""
    for up, d in _climb(objects, ref):
        if "/T" in d:
            return up
    return ref


_DA_FONT = re.compile(r"/(\S+)\s+(-?[\d.]+)\s+Tf")
_DA_COLOUR = re.compile(r"((?:-?[\d.]+\s+){1,4})(g|rg|k)\b")


def appearance(da):
    """(size, 0 when the field chooses; colour; family) of a field's /DA."""
    size, colour, family = 0.0, (0, 0, 0), "sans-serif"
    m = _DA_FONT.search(da)
    if m:
        try:
            size = abs(float(m.group(2)))
        except ValueError:
            pass
        name = m.group(1).lower()
        family = "monospace" if name.startswith("cour") else "serif" if name.startswith("ti") else family
    for m in _DA_COLOUR.finditer(da):
        try:
            colour = _colour([float(v) for v in m.group(1).split()]) or colour
        except ValueError:
            pass
    return size, colour, family


def _colour(v):
    v = [max(0.0, min(1.0, n)) for n in v if isinstance(n, (int, float))] if isinstance(v, list) else []
    if len(v) == 1:
        return (v[0],) * 3
    if len(v) == 3:
        return tuple(v)
    if len(v) == 4:
        return tuple((1 - c) * (1 - v[3]) for c in v[:3])
    return None


def _script(objects, action):
    return words_of(pv.resolve(objects, _dict(objects, action).get("/JS")))


def _more(field, objects, ref, form):
    """What Poppler does not tell about FIELD, whose widget is REF."""
    d = _dict(objects, ref)
    flags = int(_number(_inherits(objects, ref, "/Ff")))
    field.group = terminal(objects, ref)
    field.apart = field.group != ref
    field.readonly = bool(flags & READ_ONLY) or field.readonly
    field.required = bool(flags & REQUIRED)
    field.comb = field.kind == "text" and bool(flags & COMB) and field.maxlen > 0 and not flags & (MULTILINE | PASSWORD)
    field.rich = field.kind == "text" and bool(flags & RICH)
    field.keep_one, field.together = bool(flags & KEEP_ONE), field.kind == "check" or bool(flags & TOGETHER)
    field.align = int(_number(_inherits(objects, ref, "/Q"), _number(form.get("/Q")))) % 3
    da = words_of(_inherits(objects, ref, "/DA")) or words_of(pv.resolve(objects, form.get("/DA")))
    field.size, field.colour, field.family = appearance(da)
    if not field.label:
        for _ref, up in _climb(objects, ref):
            field.label = words_of(pv.resolve(objects, up.get("/TU"))).strip()
            if field.label or "/T" in up:           # its own; a parent's would be the same for all of a group
                break
    mk = _dict(objects, d.get("/MK"))
    field.fill, field.line = _colour(pv.resolve(objects, mk.get("/BG"))), _colour(pv.resolve(objects, mk.get("/BC")))
    field.width = float(_number(_dict(objects, d.get("/BS")).get("/W"), 1))
    field.turn = int(_number(pv.resolve(objects, mk.get("/R")))) // 90 * 90 % 360
    if field.kind in ("check", "radio"):
        field.on = next((k for k in _dict(objects, _dict(objects, d.get("/AP")).get("/N")) if k != "/Off"), None)
    if field.kind in ("combo", "list"):
        for o in _list(objects, _inherits(objects, ref, "/Opt")):
            o = pv.resolve(objects, o)
            field.exports.append(words_of(pv.resolve(objects, o[0]) if isinstance(o, list) and o else o))
        field.twice = len(set(field.exports)) < len(field.exports)
        chosen = _list(objects, _inherits(objects, ref, "/I"))
        if field.twice and field.kind == "combo" and len(chosen) == 1 and isinstance(chosen[0], int) and isinstance(field.value, int) and \
                0 <= chosen[0] < len(field.exports) == len(field.options) and field.exports[chosen[0]] == field.exports[field.value]:
            field.value = chosen[0]
    actions = _inherits(objects, ref, "/AA")
    if isinstance(actions, dict):
        made = _script(objects, actions.get("/F")) + _script(objects, actions.get("/K"))
        m = re.search(r"AFDate_(?:Format|Keystroke)Ex\(\s*[\"']([^\"']{2,30})[\"']", made)
        field.hint = m.group(1) if m else ""
        return "/C" in actions
    return False


def _worked_out(field):
    """A total is read-only in the file, as a script fills it in. None runs here: the person has to be able to."""
    field.worked_out, field.readonly = True, False


def _drawn_on(objects, page_ref):
    """The middles of the stamps and drawings on a page, in the file's coordinates."""
    out = []
    for ref in _list(objects, _dict(objects, page_ref).get("/Annots")):
        d = _dict(objects, ref)
        if d.get("/Subtype") in ("/Stamp", "/Ink"):
            rect = [_number(v) for v in _list(objects, d.get("/Rect"))]
            out += [(sum(rect[0::2]) / 2, sum(rect[1::2]) / 2)] if len(rect) == 4 else []
    return out


def _covered(places, box):
    """Whether one of _drawn_on()'s PLACES is in the BOX of a field to sign in."""
    box = [_number(v) for v in box]
    return len(box) == 4 and any(min(box[0::2]) <= x <= max(box[0::2]) and min(box[1::2]) <= y <= max(box[1::2]) for x, y in places)


def signature_values(objects):
    """What digital signatures there are in the file, wherever they hang: many are on no page, or have no size. Each is
    (its /ByteRange, its /Contents, its /SubFilter: which kind it is)."""
    out, todo = {}, [o.get("value") for o in objects.values()]
    while todo:
        d = todo.pop()
        if isinstance(d, dict):
            if "/Contents" in d and ("/ByteRange" in d or d.get("/Type") == "/Sig" or "/SubFilter" in d):
                span = tuple(v if isinstance(v, int) else -1 for v in (pv.resolve(objects, v) for v in _list(objects, d.get("/ByteRange"))))
                value = pv.resolve(objects, d["/Contents"])
                kind = pv.resolve(objects, d.get("/SubFilter"))
                out[span, value if isinstance(value, str) else "", kind if isinstance(kind, str) else ""] = None
            else:
                todo += d.values()
        elif isinstance(d, list):
            todo += d
    return list(out)


def has_form(doc):
    """Whether it is worth asking further. (1,000 pages without a form: 2 ms.)"""
    count = doc.get_n_pages()
    if doc.get_n_signatures() or any(doc.get_page(n).get_form_field_mapping() for n in range(count)):
        return True
    # a form of Adobe's own kind only: one page that says, in some language, to use Adobe Reader
    words = doc.get_page(0).get_text() or "" if count == 1 else ""
    return len(words) < 3000 and "Adobe" in words


def read(doc, path, password=None, src=0):
    """The Form of the PDF at PATH, open as the Poppler document DOC; None when it has none."""
    from gi.repository import Poppler
    if not has_form(doc):
        return None
    info = None                                     # qpdf cannot read it, or it is too much: what Poppler says has to do
    for look in (pdffile.objects, lambda *a: pdffile.part(*a, form=True)):
        try:
            info = look(path, password)
            break
        except pdffile.TooMuch:
            pass                                    # (only what belongs to the form, then)
        except (RuntimeError, OSError, ValueError, KeyError):
            break
    form, objects, refs, acro = Form(src), {}, {}, {}
    form.simple = form.partly = info is None
    # what cannot be looked at is taken for signed: a question too many, not a signature broken without a word
    form.signed = bool(signature_values(info["qpdf"][1])) if info else doc.get_n_signatures() > 0
    if info:
        objects = info["qpdf"][1]
        acro = the_form(objects)[2]
    T, B, C = Poppler.FormFieldType, Poppler.FormButtonType, Poppler.FormChoiceType
    for n in range(doc.get_n_pages()):
        page = doc.get_page(n)
        size, found, seen = page.get_size(), [], []
        page_ref = info["pages"][n]["object"] if info and n < len(info["pages"]) else None
        turn = pv.page_turn(objects, page_ref) if page_ref else 0
        places = None
        w, h = pv.rotated_size(size[0], size[1], turn)              # Poppler's places are of the page before its turn
        for m in sorted(page.get_form_field_mapping(), key=lambda m: m.field.get_id()):
            f, a, kind = m.field, m.area, m.field.get_field_type()
            corners = [pv.rotate_point(x, h - y, turn, w, h) for x, y in ((a.x1, a.y1), (a.x2, a.y2))]
            (x1, y1), (x2, y2) = corners
            area = (min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))
            if kind == T.TEXT:
                what = "text"
            elif kind == T.BUTTON:
                what = {B.CHECK: "check", B.RADIO: "radio"}.get(f.button_get_button_type(), "push")
            elif kind == T.CHOICE:
                what = "combo" if f.choice_get_choice_type() == C.COMBO else "list"
            elif kind == T.SIGNATURE:
                what = "sign"
            else:
                continue
            field = Field(src, n, f.get_id(), what, f.get_name() or f.get_partial_name() or "", area)
            field.place = (min(a.x1, a.x2), min(a.y1, a.y2), max(a.x1, a.x2), max(a.y1, a.y2))
            again = doc.get_form_field(f.get_id())          # (by its number it is filled in: that has to lead to the same)
            field.unsure = again is None or again.get_field_type() != kind or again.get_name() != f.get_name()
            seen.append((field, f, what))
        refs = match(info, [field for field, _f, _what in seen]) if info and seen else {}
        for field, f, what in seen:
            area = field.area
            field.readonly = f.is_read_only()
            field.label = (f.get_alternate_ui_name() or "").strip()
            if what == "text":
                field.maxlen = max(0, f.text_get_max_len())
                field.multiline = f.text_get_text_type() == Poppler.FormTextType.MULTILINE
                field.password = f.text_is_password()
                field.value = f.text_get_text() or ""
            elif what in ("combo", "list"):
                field.options = [f.choice_get_item(k) or "" for k in range(f.choice_get_n_items())]
                field.editable = what == "combo" and f.choice_is_editable()
                field.several = f.choice_can_select_multiple()
                chosen = tuple(k for k in range(len(field.options)) if f.choice_is_item_selected(k))
                field.value = chosen if what == "list" else f.choice_get_text() if field.editable and f.choice_get_text() \
                    else chosen[0] if chosen else None
            elif what in ("check", "radio"):
                field.value = bool(f.button_get_state())
            d = {}
            if refs.get(field.id):
                d = _dict(objects, refs[field.id])
                if _more(field, objects, refs[field.id], acro) or terminal(objects, refs[field.id]) in _list(objects, acro.get("/CO")):
                    form.calculates = True
                    _worked_out(field)
                if what == "sign":
                    places = _drawn_on(objects, page_ref) if places is None else places
                    field.covered = _covered(places, _list(objects, d.get("/Rect")))
                    field.signed = "/Contents" in _dict(objects, _inherits(objects, refs[field.id], "/V"))
            elif info:
                field.unsure = True
            elif field.name and what in ("check", "radio"):
                field.group = what + ":" + field.name       # (Poppler tells of a group's buttons only their name)
            if field.unsure and what not in ("push", "sign"):
                form.partly = field.readonly = True
            field.simple = form.simple
            field.turn = (turn - field.turn) % 360
            if what == "text" and field.name or what in ("combo", "list") and field.name:
                field.group = what + ":" + field.name       # the same name twice is one field, whatever the file says
            if int(_number(d.get("/F"))) & UNSEEN or area[2] < 1 or area[3] < 1:
                continue
            found.append(field)
        if found:
            found.sort(key=lambda f: f.id)                  # as the file lists them
            order = pv.page_inherits(objects, page_ref, "/Tabs") if page_ref else None
            form.pages[n] = in_order(found, order)
    for field in form.fields():
        form.groups.setdefault(field.group, []).append(field)
    for fields in form.groups.values():                     # a button's value: the number of the one that is on, or 0
        if fields[0].kind in ("check", "radio"):
            on = next((f.id for f in fields if f.value), 0)
            for f in fields:
                f.value = on
    form.calculates |= bool(_list(objects, acro.get("/CO")))
    if "/XFA" in acro:
        form.xfa = "too" if form.groups else "only"
    return form if form.groups or form.xfa or form.signed else None


def permissions(doc):
    """{"fill": , "mark": } what whoever made the PDF allows (all of it to somebody who gave the owner's password)."""
    from gi.repository import Poppler
    may, P = doc.get_permissions(), Poppler.Permissions
    mark = bool(may & P.OK_TO_ADD_NOTES)                    # (it allows filling in as well, says the PDF format)
    return {"fill": mark or bool(may & P.OK_TO_FILL_FORM), "mark": mark}


# ----------------------------------------------------- digital signatures --
MOST_SIGNATURES, MOST_SECONDS = 20, 5   # a file can have thousands, made to keep the computer busy
TIME_STAMP = "/ETSI.RFC3161"            # an office says when the file was there; nobody signs with it


def check_signatures(path, password=None, stop=lambda: False):
    """[(name, state)] of the digital signatures in a PDF, the last one last. What is proved, and nothing else:
    "same"      it fits, and it covers the file to its end
    "changed"   it is a true signature, of something else than what it should cover
    "added"     it fits, and something came after it: anything, also another look for a page that was signed
    "unknown"   all else
    "stamp"     no signature at all, only a time stamp, which is not checked
    "more"      not looked at: the last ones are, as long as it takes some seconds; the name is their number then
    STOP() ends it, when nobody waits for the answer any more.
    Name, range and state come from one place, the signature's own object: what it covers is taken out of the file by
    its own range, and what it left out has to be its own value. Which field bears it does not matter, so nobody can be
    led to another's. openssl does the sums; nobody on the internet is asked, and whose certificate it is, is not looked
    at: the name is what that says."""
    try:
        try:
            info = pdffile.objects(path, password)
        except pdffile.TooMuch:
            info = pdffile.part(path, password, form=True)
        found = signature_values(info["qpdf"][1])
    except (RuntimeError, OSError, ValueError, KeyError):
        return [("", "unknown")]
    signs = sorted((s for s in found if s[2] != TIME_STAMP), key=lambda s: -sum(s[0][2:]))
    if found and not signs:
        return [("", "stamp")]
    out, began = [], time.monotonic()
    with open(path, "rb") as f:
        size = f.seek(0, os.SEEK_END)
        f.seek(max(0, size - 64))
        tail = f.read()
        size -= len(tail) - len(tail.rstrip())              # an empty line after the end says nothing
        for span, value, kind in signs[:MOST_SIGNATURES]:
            if stop() or out and time.monotonic() - began > MOST_SECONDS:
                break
            name, state, end = _one_signature(f, span, value, kind)
            out.append((name, "added" if state == "same" and end < size else state, end))
    out.sort(key=lambda s: s[2])
    left = len(signs) - len(out)
    return [(name, state) for name, state, _end in out] + ([(str(left), "more")] if left else [])


_DIGEST = bytes.fromhex("06092a864886f70d010904")       # a signature that names the digest of what it covers can be proved not to fit


def _one_signature(f, span, value, kind):
    """(name, "same" when it fits what it covers, "changed" or "unknown", where that ends) of one signature in the file F."""
    nothing = "", "unknown", 0
    size = f.seek(0, os.SEEK_END)
    if len(span) != 4 or span[0] != 0 or min(span) < 0 or not span[1] < span[2] <= size or span[2] + span[3] > size or \
            span[2] - span[1] > 8 << 20 or not value.startswith("b:"):
        return nothing
    f.seek(span[1])
    gap = re.fullmatch(rb"<([0-9A-Fa-f\s]*)>", f.read(span[2] - span[1]))
    if gap is None or re.sub(rb"\s", b"", gap.group(1)).lower() != value[2:].encode().lower():
        return nothing                                      # it left out something else than its own value
    seal, who = pdffile.Nameless(private=True), pdffile.Nameless(private=True)
    seal_bytes = bytes.fromhex(value[2:])
    os.write(seal.fd, seal_bytes)
    end = span[2] + span[3]
    if kind == "/adbe.pkcs7.sha1":                          # it signs the range's SHA-1, which is inside it
        inside, digest = pdffile.Nameless(private=True), hashlib.sha1()
        run = subprocess.run(["prlimit", "--as=%d" % (512 << 20), "--core=0", "--cpu=60", "--", "openssl", "cms", "-verify", "-noverify",
                              "-binary", "-inform", "DER", "-in", seal.path, "-signer", who.path, "-out", inside.path],
                             stdin=subprocess.DEVNULL, capture_output=True)
        if run.returncode:
            return nothing
        for piece in _covered_by(f, span):
            digest.update(piece)
        return _signer(who), "same" if os.pread(inside.fd, 64, 0) == digest.digest() else "changed", end

    def fits(*more):
        os.ftruncate(who.fd, 0)
        run = subprocess.Popen(["prlimit", "--as=%d" % (512 << 20), "--core=0", "--cpu=60", "--", "openssl", "cms", "-verify", "-noverify",
                                "-binary", "-inform", "DER", "-in", seal.path, "-content", "/dev/stdin", "-signer", who.path,
                                "-out", "/dev/null", *more], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for piece in _covered_by(f, span) if not more else ():
                run.stdin.write(piece)
            run.stdin.close()
        except BrokenPipeError:
            pass
        return run.wait() == 0
    if kind not in ("/adbe.pkcs7.detached", "/ETSI.CAdES.detached"):
        return nothing
    state = "same" if fits() else "changed" if _DIGEST in seal_bytes and fits("-no_content_verify") else "unknown"
    return (_signer(who), state, end) if state != "unknown" else nothing


def _covered_by(f, span):
    for at, many in ((0, span[1]), (span[2], span[3])):
        f.seek(at)
        while many:
            piece = f.read(min(many, 1 << 20))
            if not piece:
                return
            many -= len(piece)
            yield piece


def _signer(who):
    """The name in the certificate that openssl wrote: of one, as it is not known who of several is meant."""
    text = os.pread(who.fd, 1 << 20, 0)
    if text.count(b"BEGIN CERTIFICATE") != 1:
        return ""
    said = subprocess.run(["openssl", "x509", "-in", who.path, "-noout", "-subject", "-nameopt", "multiline,utf8,-esc_msb,esc_ctrl"],
                          capture_output=True, timeout=30).stdout.decode("utf-8", "replace")
    names = {k: v for k, v in re.findall(r"^\s+(\w+)\s*= (.*)$", said, re.M)[::-1]}
    name = names.get("commonName") or names.get("organizationName") or ""
    return clean_name(name)


def clean_name(name):
    """A name out of a certificate, which anybody can write into one: no signs that nobody sees or that turn the
    direction of writing, no quotation marks (it stands in ours), and not long enough to say much."""
    name = "".join(" " if unicodedata.category(c)[0] in "CZ" else "" if c in "“”„‟«»\"" else c for c in name)
    name = re.sub(r"\s+", " ", name).strip()
    return name[:59].rstrip() + "…" if len(name) > 60 else name


def _names(names):
    names = ["“%s”" % clean_name(n) if n else "somebody" for n in names]
    names = names[:5] + ["%d more" % (len(names) - 5)] if len(names) > 6 else names
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]


def signed_words(found):
    """What is said about check_signatures()' answer."""
    if not found:
        return None
    if found == [("", "stamp")]:
        return "This PDF has a time stamp, not a signature. Preview does not check it."
    by = {state: [n for n, s in found if s == state] for state in ("changed", "unknown", "added", "same", "more")}
    found = [f for f in found if f[1] != "more"]
    out = []
    if by["changed"]:
        out.append("Signed by %s, but changed since: it is no longer what was signed." % _names(by["changed"]))
    if by["unknown"]:
        out.append("Signed by %s. Preview cannot tell whether it was changed afterwards." % _names(by["unknown"]))
    if by["same"]:
        out.append("Signed by %s, and not changed since." % _names(by["same"]))
    if by["added"]:
        out.append("Signed by %s. Something was changed or added afterwards: what you see may not be what was signed." % _names(by["added"]))
    if by["more"]:
        out.append("%s not checked." % ("1 more signature was" if by["more"][0] == "1" else by["more"][0] + " more signatures were"))
    if any(n for n, _s in found):
        out.append("Preview does not check whether the name is true." if len(found) == 1 else "Preview does not check whether the names are true.")
    return " ".join(out)


def in_order(fields, tabs):
    """FIELDS as Tab goes through them: as the file lists them, or by rows or columns when the page says so."""
    if tabs not in ("/R", "/C"):
        return fields
    a, b = (1, 0) if tabs == "/R" else (0, 1)               # which side comes first
    left, out = sorted(fields, key=lambda f: f.area[a]), []
    while left:
        line, end = [left.pop(0)], None
        end = line[0].area[a] + line[0].area[a + 2] / 2.0
        while left and left[0].area[a] < end:
            line.append(left.pop(0))
        out += sorted(line, key=lambda f: f.area[b])
    return out


# ---------------------------------------------------------- putting it in --
def shown(field, value):
    """The words a field shows for VALUE."""
    if field.kind == "combo":
        return value if isinstance(value, str) else field.options[value] if isinstance(value, int) and value < len(field.options) else ""
    return value if isinstance(value, str) else ""


def plain(text):
    """Letters Poppler writes well with the form's own fonts."""
    try:
        text.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


def ours(field, value):
    """Whether Preview draws this value itself."""
    return field.kind in ("text", "combo") and not field.simple and not plain(shown(field, value))


def put(doc, form, values):
    """VALUES ({group: value}) into the Poppler document DOC. Those Preview draws itself are left empty there."""
    for group, value in values.items():
        fields = form.groups.get(group)
        if not fields:
            continue
        kind, done = fields[0].kind, set()
        if kind in ("check", "radio"):
            on = doc.get_form_field(value) if value else None
            if on is not None:
                on.button_set_state(True)
            else:
                for f in fields:
                    field = doc.get_form_field(f.id)
                    if field is not None and field.button_get_state():
                        field.button_set_state(False)
            continue
        for f in fields:
            field = doc.get_form_field(f.id)
            if field is None or f.id in done:
                continue
            done.add(f.id)
            blank = ours(f, value)
            if kind == "text":
                field.text_set_text("" if blank else value)
            elif kind == "combo" and isinstance(value, str) and not blank:
                field.choice_set_text(value)
            else:
                field.choice_unselect_all()
                for n in () if blank or value is None else (value,) if isinstance(value, int) else value:
                    field.choice_select_item(n)


# ---------------------------------------------------------------- drawing --
def _layout(cr, text, size, family, width=None, align=0):
    import cairo
    import gi
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    layout = PangoCairo.create_layout(cr)
    exact = cairo.FontOptions()                 # as wide on the screen as on paper: a line ends at the same word
    exact.set_hint_metrics(cairo.HINT_METRICS_OFF)
    exact.set_hint_style(cairo.HINT_STYLE_NONE)
    PangoCairo.context_set_font_options(layout.get_context(), exact)
    layout.context_changed()
    font = Pango.FontDescription()
    font.set_family(family)
    font.set_absolute_size(size * Pango.SCALE)
    layout.set_font_description(font)
    if width is not None:
        layout.set_width(int(width * Pango.SCALE))
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_alignment((Pango.Alignment.LEFT, Pango.Alignment.CENTER, Pango.Alignment.RIGHT)[align])
    layout.set_text(text, -1)
    return layout


def _extent(layout):
    from gi.repository import Pango
    rect = layout.get_extents()[1]
    return rect.width / Pango.SCALE, rect.height / Pango.SCALE


def show_layout(cr, layout, x, y):
    from gi.repository import PangoCairo
    cr.move_to(x, y)
    PangoCairo.show_layout(cr, layout)


def upright(cr, rect, turn):
    """CR for drawing in RECT, turned TURN degrees clockwise; the (width, height) there is."""
    x, y, w, h = rect
    cr.translate(x + w / 2.0, y + h / 2.0)
    cr.rotate(math.radians(turn))
    w, h = (h, w) if turn % 180 else (w, h)
    cr.translate(-w / 2.0, -h / 2.0)
    return w, h


def draw_value(cr, field, value, rect=None, turn=None):
    """The field with VALUE in it as Preview draws it: its background, its frame and the words."""
    text = shown(field, value)[:LONG]
    cr.save()
    w, h = upright(cr, rect or field.area, field.turn if turn is None else turn)
    if field.fill:
        cr.set_source_rgb(*field.fill)
        cr.rectangle(0, 0, w, h)
        cr.fill()
    edge = field.width if field.line and field.width > 0 else 0
    if edge:
        cr.set_source_rgb(*field.line)
        cr.set_line_width(edge)
        cr.rectangle(edge / 2, edge / 2, w - edge, h - edge)
        cr.stroke()
    cr.rectangle(edge, edge, w - 2 * edge, h - 2 * edge)
    cr.clip()
    cr.set_source_rgb(*field.colour)
    pad = PAD + edge
    if field.password:
        text = "*" * len(text)
    if field.multiline:
        size = field.size or 12.0
        while True:
            layout = _layout(cr, text, size, field.family, max(1, w - 2 * pad), field.align)
            if field.size or size <= 4 or _extent(layout)[1] <= h - 2 * pad:
                break
            size -= 0.5
        show_layout(cr, layout, pad, pad)
    elif field.comb:
        size, cell = field.size or min(h * 0.7, 12.0), w / field.maxlen
        for n, letter in enumerate(text[:field.maxlen]):
            layout = _layout(cr, letter, size, field.family)
            lw, lh = _extent(layout)
            show_layout(cr, layout, n * cell + (cell - lw) / 2, (h - lh) / 2)
    else:
        text = " ".join(text.split("\n"))
        layout = _layout(cr, text, field.size or max(4.0, h * 0.7), field.family)
        lw, lh = _extent(layout)
        if not field.size and lw > w - 2 * pad:
            layout = _layout(cr, text, max(4.0, h * 0.7 * (w - 2 * pad) / lw), field.family)
            lw, lh = _extent(layout)
        show_layout(cr, layout, (pad, (w - lw) / 2, w - pad - lw)[field.align], (h - lh) / 2)
    cr.restore()


def draw_values(cr, form, values, page):
    """The values of PAGE that Preview draws itself, over what Poppler drew."""
    for field in form.pages.get(page, ()) if values else ():
        if field.group in values and ours(field, values[field.group]):
            draw_value(cr, field, values[field.group])


TEXT_FONT = "Inter, sans-serif"


def text_size(text, size, room=None):
    """(width, height) in points of words put on a page; ROOM: they go on in the next line there."""
    import cairo
    cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
    w, h = _extent(_layout(cr, text, size, TEXT_FONT))
    if room and w > room:
        w, h = room, _extent(_layout(cr, text, size, TEXT_FONT, room))[1]
    return w, h


def draw_mark(cr, mark):
    """One of the two kinds of mark that are placed on a page: words ("text") or a signature ("sign").
    A mark: (kind, colour, (rectangle,), words, (points or the signature, degrees clockwise it is turned))."""
    from . import signatures
    kind, colour, (rect,), text, (what, turn) = mark
    cr.save()
    w, h = upright(cr, rect, turn)
    if kind == "text":
        cr.set_source_rgb(*pv.hex_to_rgb(colour))
        show_layout(cr, _layout(cr, text, what, TEXT_FONT, w + 1), 0, 0)
    else:
        signatures.draw(cr, what, colour, w, h)
    cr.restore()


# ----------------------------------------------------------------- saving --
_REF = re.compile(r"\d+ \d+ R")


def _refs(value, out):
    if isinstance(value, str):
        if _REF.fullmatch(value):
            out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            _refs(v, out)
    elif isinstance(value, list):
        for v in value:
            _refs(v, out)
    return out


def _renumbered(value, names):
    if isinstance(value, str):
        return names.get(value, value)
    if isinstance(value, dict):
        return {k: _renumbered(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_renumbered(v, names) for v in value]
    return value


# how a drawing stands on a page that is turned N degrees in the file: turned back by as much
_MATRIX = {0: [1, 0, 0, 1, 0, 0], 90: [0, 1, -1, 0, 0, 0], 180: [-1, 0, 0, -1, 0, 0], 270: [0, -1, 1, 0, 0, 0]}


def drawings(draws, next_id):
    """({key: object}, [reference], the last number used): each of DRAWS (width, height, draw(cr), the page's turn) as
    a drawing (a form XObject) for a PDF whose last object is NEXT_ID. cairo makes a page of each, with the letters it
    needs and nothing else, and qpdf takes that page apart."""
    import cairo
    buffer = io.BytesIO()
    surface = cairo.PDFSurface(buffer, 10, 10)
    surface.restrict_to_version(cairo.PDFVersion.VERSION_1_5)
    cr = cairo.Context(surface)
    for w, h, draw, _turn in draws:
        surface.set_size(max(0.1, w), max(0.1, h))
        cr.save()
        draw(cr)
        cr.restore()
        cr.show_page()
    surface.finish()
    made = pdffile.Nameless(private=True)
    with open(made.path, "wb") as f:
        f.write(buffer.getvalue())
    info = pdffile.objects(made.path, more=("--json-stream-data=inline", "--decode-level=none"))
    objects, names, todo = info["qpdf"][1], {}, []
    pages = [objects["obj:" + p["object"]]["value"] for p in info["pages"]]
    for page in pages:
        todo += [page["/Contents"]] + _refs(page.get("/Resources"), [])
    while todo:
        ref = todo.pop()
        if ref in names or "obj:" + ref not in objects:
            continue
        next_id += 1
        names[ref] = "%d 0 R" % next_id
        item = objects["obj:" + ref]
        _refs(item.get("value", item.get("stream", {}).get("dict")), todo)
    out = {"obj:" + new: _renumbered(objects["obj:" + old], names) for old, new in names.items()}
    refs = []
    for page, (w, h, _draw, turn) in zip(pages, draws):
        ref = names[page["/Contents"]]
        stream = out["obj:" + ref]["stream"]
        stream["dict"] = dict(stream["dict"], **{
            "/Type": "/XObject", "/Subtype": "/Form", "/BBox": [0, 0, round(w, 3), round(h, 3)], "/Matrix": _MATRIX[turn % 360],
            "/Resources": _renumbered(page.get("/Resources", {}), names)})
        if page.get("/Group"):
            stream["dict"]["/Group"] = _renumbered(page["/Group"], names)
        refs.append(ref)
    return out, refs, next_id


PLACED = ("text", "sign")                   # the kinds of mark drawn by draw_mark


def changes(info, marks, sizes, date, form=None, values=None):
    """qpdf's update for a PDF (INFO: pdf_objects) with MARKS on its pages (see preview.annot_update), and with those of
    VALUES that Poppler could not write: Preview's own drawing of them."""
    update = pv.annot_update(info, [m for m in marks if m[1][0] not in PLACED], sizes, date)
    head, changed = update["qpdf"]
    objects, draws, users = info["qpdf"][1], [], []

    def now(ref):
        return changed.get("obj:" + ref, objects.get("obj:" + ref, {})).get("value")

    def change(ref, **new):
        d = {k: v for k, v in dict(now(ref), **{"/" + k: v for k, v in new.items()}).items() if v is not None}
        changed["obj:" + ref] = {"value": d}

    refs = match(info, [f for group in values for f in form.groups.get(group, ())]) if values else {}
    for group, value in (values or {}).items():
        fields = form.groups.get(group, ())
        if any(f.id not in refs for f in fields):
            raise RuntimeError("a field is not where it was: " + str(group))        # (nothing is written into another one)
        for f in fields:
            top = terminal(objects, refs[f.id])
            if f.rich:                                      # its old words, written a second way, would be shown
                change(top, RV=None, Ff=int(_number(_inherits(objects, top, "/Ff"))) & ~RICH)
            if f.kind not in ("text", "combo", "list") or not (ours(f, value) or f.apart or f.twice):
                continue
            # the value belongs to the field: Poppler puts it into the place on the page only, and whoever reads the form
            # from the top would get the old one
            change(top, **_kept(f, value))
            if refs[f.id] != top:
                change(refs[f.id], V=None, I=None)
            if not ours(f, value):
                continue
            w, h = f.area[2:] if f.turn % 180 == 0 else (f.area[3], f.area[2])
            own = int(_number(_dict(objects, _dict(objects, now(refs[f.id])).get("/MK")).get("/R"))) // 90 * 90 % 360
            draws.append((w, h, lambda cr, f=f, v=value, w=w, h=h: draw_value(cr, f, v, (0, 0, w, h), 0), own))
            users.append(lambda ref, widget=refs[f.id]: change(widget, AP={"/N": ref}))
    if values and "/XFA" in the_form(objects)[2]:           # Adobe's second copy of the form, with the old values
        root, ref, acro = the_form(objects)
        acro = {k: v for k, v in acro.items() if k != "/XFA"}
        if ref:
            changed["obj:" + ref] = {"value": acro}
        else:
            change(root, AcroForm=acro)
    last = int(head["maxobjectid"])
    for idx, mark in marks:
        kind, colour, (rect,), text, (what, _turn) = mark if mark[0] in PLACED else (None, None, (None,), None, (None, None))
        if kind is None:
            continue
        last += 1
        page, own = info["pages"][idx]["object"], "%d 0 R" % last
        turn = pv.page_turn(objects, page)
        d = {"/Type": "/Annot", "/P": page, "/F": pv.ANNOT_PRINT, "/M": "u:" + date, "/NM": "u:kite-%s-%d" % (date[2:-1], last),
             "/Rect": pv.file_rect(rect, sizes[idx], turn, pv.page_box_origin(objects, page))}
        if kind == "text":
            d.update({"/Subtype": "/FreeText", "/Contents": "u:" + text, "/BS": {"/W": 0},
                      "/DA": "u:/Helv %g Tf %g %g %g rg" % ((what,) + pv.hex_to_rgb(colour))})
        else:
            d.update({"/Subtype": "/Stamp", "/Name": "/Signature", "/Contents": "u:" + (text or "Signature")})
        changed["obj:" + own] = {"value": d}
        pv.add_to_page(objects, changed, page, own)
        here = (mark[0], colour, ((0, 0, rect[2], rect[3]),), text, mark[4])
        draws.append((rect[2], rect[3], lambda cr, m=here: draw_mark(cr, m), turn))
        users.append(lambda ref, own=own: change(own, AP={"/N": ref}))
    if draws:
        more, names, last = drawings(draws, last)
        changed.update(more)
        for use, ref in zip(users, names):
            use(ref)
    return {"qpdf": [dict(head, maxobjectid=last), changed]}


def _kept(field, value):
    """/V and /I for a value; None: the key goes."""
    if field.kind == "text" or isinstance(value, str):
        return {"V": "u:" + value, "I": None}
    chosen = [] if value is None else [value] if isinstance(value, int) else list(value)
    words = ["u:" + (field.exports[n] if n < len(field.exports) else field.options[n]) for n in chosen]
    return {"V": None if not words else words[0] if len(words) == 1 else words, "I": chosen or None}


def fits(field, value):
    """Whether all of a value is seen in its field, and so on paper. (What is typed scrolls: nobody would notice.)"""
    import cairo
    text = shown(field, value)
    if field.kind not in ("text", "combo") or field.comb or not text or len(text) > LONG:
        return field.comb or len(text) <= LONG
    cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 1, 1))
    family = field.family if ours(field, value) else {"serif": "Times", "monospace": "Courier"}.get(field.family, "Helvetica")
    w, h = field.area[2:] if field.turn % 180 == 0 else (field.area[3], field.area[2])
    pad = 2 * (PAD + (field.width if field.line else 0))
    lw, lh = _extent(_layout(cr, "*" * len(text) if field.password else text, field.size or 4.0, family,
                             max(1, w - pad) if field.multiline else None))
    return lh <= h * 1.04 if field.multiline else lw <= (w - pad) * 1.02


def needs_changes(form, values):
    """Whether VALUES ask for more than Poppler's own saving."""
    return bool(values) and (form.xfa is not None or any(
        f.rich or ours(f, value) or f.kind in ("text", "combo", "list") and (f.apart or f.twice) for group, value in values.items() for f in form.groups.get(group, ())))
