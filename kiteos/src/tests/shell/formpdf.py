"""PDFs with forms, written by hand for the tests of Preview's forms (no reportlab): objects as text, a true cross
reference table. python3 tests/shell/formpdf.py FOLDER writes them all, to look at."""
import os
import sys
import zlib


def text(s):
    """A PDF string: plain where it can be, else UTF-16 as programs write names and values."""
    if all(32 <= ord(c) < 127 and c not in "()\\" for c in s):
        return "(%s)" % s
    return "<%s>" % (b"\xfe\xff" + s.encode("utf-16-be")).hex()


class Pdf:
    def __init__(self):
        self.objects = []                   # bytes, number 1 first

    def add(self, body):
        self.objects.append(body if isinstance(body, bytes) else body.encode("latin-1"))
        return len(self.objects)

    def put(self, number, body):
        self.objects[number - 1] = body if isinstance(body, bytes) else body.encode("latin-1")

    def stream(self, data, entries="", pack=False):
        data = data if isinstance(data, bytes) else data.encode("latin-1")
        if pack:
            data, entries = zlib.compress(data), entries + " /Filter /FlateDecode"
        return self.add(b"<< /Length %d %s >>\nstream\n" % (len(data), entries.encode("latin-1")) + data + b"\nendstream")

    def data(self, root, extra=""):
        out, at = [b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n"], []
        size = len(out[0])
        for n, body in enumerate(self.objects, 1):
            at.append(size)
            out.append(b"%d 0 obj\n" % n + body + b"\nendobj\n")
            size += len(out[-1])
        out.append(b"xref\n0 %d\n0000000000 65535 f \n" % (len(at) + 1) + b"".join(b"%010d 00000 n \n" % a for a in at) +
                   b"trailer\n<< /Size %d /Root %d 0 R %s >>\nstartxref\n%d\n%%%%EOF\n" % (len(at) + 1, root, extra.encode("latin-1"), size))
        return b"".join(out)


class Form(Pdf):
    """Pages with a form. field() takes the PDF's own keys as text, so that a test can write what it likes."""

    def __init__(self, pages=1, size=(595, 842), rotate=0, box=None, words="A form", form="", catalog="", tabs=""):
        super().__init__()
        self.catalog = self.add("")
        self.tree = self.add("")
        self.font = self.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        self.signs = self.add("<< /Type /Font /Subtype /Type1 /BaseFont /ZapfDingbats >>")
        self.more, self.root_more = form, catalog
        self.fields, self.annots, self.pages = [], [[] for _ in range(pages)], []
        x0, y0 = (box or (0, 0))[:2]
        for n in range(pages):
            shown = self.stream("BT /Helv 14 Tf %d %d Td (%s, page %d) Tj ET" % (x0 + 40, y0 + size[1] - 40, words, n + 1))
            self.pages.append(self.add(""))
            self.put(self.pages[-1], "<< /Type /Page /Parent %d 0 R /MediaBox [%g %g %g %g] /Rotate %d /Contents %d 0 R "
                     "/Resources << /Font << /Helv %d 0 R >> >> /Annots @%d@ %s >>" % (
                         self.tree, x0, y0, x0 + size[0], y0 + size[1], rotate, shown, self.font, n, tabs))

    def field(self, rect, entries, page=0, top=True, looks=""):
        """A field that is its own widget. Its number."""
        n = self.add("<< /Type /Annot /Subtype /Widget /Rect [%g %g %g %g] /P %d 0 R /F 4 %s %s >>" % (
            *rect, self.pages[page], entries, looks))
        self.annots[page].append(n)
        if top:
            self.fields.append(n)
        return n

    def parent(self, entries, kids, top=True):
        n = self.add("<< %s /Kids [%s] >>" % (entries, " ".join("%d 0 R" % k for k in kids)))
        for k in kids:
            self.objects[k - 1] = self.objects[k - 1][:-2] + b"/Parent %d 0 R >>" % n
        if top:
            self.fields.append(n)
        return n

    def text(self, rect, name, value=None, entries="", da="/Helv 12 Tf 0 g", page=0, top=True):
        return self.field(rect, "/FT /Tx /T %s %s %s %s" % (
            text(name), "/V " + text(value) if value is not None else "", "/DA (%s)" % da if da else "", entries), page, top,
            "/MK << /BC [0.6 0.6 0.6] >>")

    def _looks(self, on, w, h, sign="4"):
        yes = self.stream("q 0 0 1 rg BT /ZaDb %g Tf 2 3 Td (%s) Tj ET Q" % (h, sign), "/Type /XObject /Subtype /Form /BBox [0 0 %g %g] "
                          "/Resources << /Font << /ZaDb %d 0 R >> >>" % (w, h, self.signs))
        no = self.stream("0.5 G 0.5 0.5 %g %g re S" % (w - 1, h - 1), "/Type /XObject /Subtype /Form /BBox [0 0 %g %g]" % (w, h))
        return "/AP << /N << /%s %d 0 R /Off %d 0 R >> >> /MK << /CA (%s) /BC [0 0 0] >> /DA (/ZaDb 0 Tf 0 g)" % (on, yes, no, sign)

    def check(self, rect, name, on="Yes", checked=False, entries="", page=0, top=True):
        state = on if checked else "Off"
        return self.field(rect, "/FT /Btn %s /V /%s /AS /%s %s" % ("/T " + text(name) if name else "", state, state, entries), page, top,
                          self._looks(on, rect[2] - rect[0], rect[3] - rect[1]))

    def radio(self, name, places, chosen=None, flags=(1 << 15) | (1 << 14), page=0):
        """PLACES: (rect, state)."""
        kids = [self.field(r, "/AS /%s" % (on if on == chosen else "Off"), page, False,
                           self._looks(on, r[2] - r[0], r[3] - r[1], "l")) for r, on in places]
        return self.parent("/FT /Btn /Ff %d /T %s /V /%s" % (flags, text(name), chosen or "Off"), kids)

    def choice(self, rect, name, options, value=None, flags=1 << 17, entries="", page=0):
        """OPTIONS: words, or (what the file keeps, what is shown)."""
        opt = " ".join("[%s %s]" % (text(o[0]), text(o[1])) if isinstance(o, tuple) else text(o) for o in options)
        return self.field(rect, "/FT /Ch /T %s /Ff %d /Opt [%s] %s /DA (/Helv 12 Tf 0 g) %s" % (
            text(name), flags, opt, "/V " + text(value) if value is not None else "", entries), page, True, "/MK << /BC [0.6 0.6 0.6] >>")

    def done(self, extra=""):
        for n, page in enumerate(self.pages):
            self.objects[page - 1] = self.objects[page - 1].replace(b"@%d@" % n, b"[%s]" % b" ".join(b"%d 0 R" % a for a in self.annots[n]))
        self.put(self.tree, "<< /Type /Pages /Count %d /Kids [%s] >>" % (len(self.pages), " ".join("%d 0 R" % p for p in self.pages)))
        self.put(self.catalog, "<< /Type /Catalog /Pages %d 0 R /AcroForm << /Fields [%s] /DA (/Helv 0 Tf 0 g) "
                 "/DR << /Font << /Helv %d 0 R /ZaDb %d 0 R >> >> %s >> %s >>" % (
                     self.tree, " ".join("%d 0 R" % f for f in self.fields), self.font, self.signs, self.more, self.root_more))
        return self.data(self.catalog, extra)


def ordinary(**more):
    """Every kind of field on one page."""
    f = Form(words="An application", **more)
    y = 740
    f.text((160, y, 400, y + 20), "name", entries="/TU (Your full name) /Ff 2")
    f.text((160, y - 30, 400, y - 10), "email", "a@example.org", entries="/Q 1")
    f.text((160, y - 60, 340, y - 40), "code", entries="/Ff %d /MaxLen 8" % (1 << 24))
    f.text((160, y - 130, 460, y - 70), "remarks", entries="/Ff %d" % (1 << 12))
    f.text((160, y - 160, 300, y - 140), "secret", entries="/Ff %d" % (1 << 13))
    f.text((160, y - 190, 300, y - 170), "number", "A-1001", entries="/Ff 1")
    f.text((320, y - 190, 460, y - 170), "auto", da="/Helv 0 Tf 0 0 1 rg", entries="/Q 2")
    f.check((160, y - 220, 176, y - 204), "news", on="On#20it#20is")
    f.check((200, y - 220, 216, y - 204), "terms", checked=True, entries="/TU (I agree)")
    f.radio("colour", [((160 + 40 * n, y - 250, 176 + 40 * n, y - 234), on) for n, on in enumerate(("red", "green", "1"))])
    f.choice((160, y - 280, 300, y - 260), "country", [("DE", "Germany"), ("FR", "France"), ("ID", "Indonesia")], "FR")
    f.choice((320, y - 280, 460, y - 260), "city", ["Berlin", "Paris", "Jakarta"], flags=(1 << 17) | (1 << 18))
    f.choice((160, y - 350, 300, y - 290), "languages", ["Dutch", "English", "French", "German", "Greek", "Malay"], flags=1 << 21)
    f.field((320, y - 350, 460, y - 300), "/FT /Sig /T (signature)")
    f.field((160, y - 390, 260, y - 366), "/FT /Btn /Ff %d /T (send) /MK << /CA (Send) /BG [0.9 0.9 0.9] >> /DA (/Helv 12 Tf 0 g) "
            "/A << /S /SubmitForm /F (http://example.org/) >>" % (1 << 16))
    return f


def nested():
    """Names and kinds from the parents; one field shown twice."""
    f = Form(pages=2, words="Nested")
    a = f.text((100, 700, 300, 720), "first", top=False)
    b = f.text((100, 660, 300, 680), "last", top=False)
    person = f.parent("/T (person) /TU (About you)", [a, b], top=False)
    f.parent("/T (form1)", [person])
    one = f.field((100, 620, 300, 640), "", 0, False)
    two = f.field((100, 620, 300, 640), "", 1, False)
    f.parent("/FT /Tx /T (both) /V (twice) /DA (/Helv 11 Tf 1 0 0 rg) /MaxLen 12 /Q 1", [one, two])
    return f


def many(count=300):
    f = Form(words="Many")
    for n in range(count):
        x, y = 30 + 90 * (n % 6), 780 - 15 * (n // 6)
        f.text((x, y, x + 84, y + 13), "field %d" % n, da="/Helv 9 Tf 0 g")
    return f


def odd():
    """What real files get wrong, and what is allowed but rare."""
    f = Form(words="Odd")
    f.text((100, 700, 300, 720), "noda", da=None)
    f.text((100, 670, 300, 690), "badfont", da="/Nope 12 Tf 0 g")
    f.text((100, 640, 300, 660), "weird", "old", da="garbage")
    f.field((100, 610, 300, 630), "/FT /Tx /DA (/Helv 12 Tf 0 g)")                     # without a name
    f.text((100, 580, 300, 600), "same")
    f.text((320, 580, 500, 600), "same")
    f.field((100, 550, 116, 566), "/FT /Btn /T (nolooks) /V /Off")
    twin = [f.field(r, "/AS /Off", 0, False, f._looks("Yes", 16, 16)) for r in ((100, 520, 116, 536), (130, 520, 146, 536))]
    f.parent("/FT /Btn /T (twin)", twin)
    one = [f.field(r, "/AS /Off", 0, False, f._looks(on, 16, 16)) for r, on in (((200, 520, 216, 536), "a"), ((230, 520, 246, 536), "b"))]
    f.parent("/FT /Btn /T (either)", one)
    f.radio("unison", [((100 + 30 * n, 490, 116 + 30 * n, 506), on) for n, on in enumerate("xxy")], flags=(1 << 15) | (1 << 25))
    f.text((100, 460, 300, 480), "rich", "old", entries="/Ff %d /RV (<body>old</body>)" % (1 << 25))
    f.text((100, 430, 300, 450), "Größe 日本", "x")
    f.field((100, 400, 300, 420), "/FT /Tx /T (side) /DA (/Helv 12 Tf 0 g) /MK << /R 90 >>")
    n = f.text((100, 370, 300, 390), "hidden")
    f.objects[n - 1] = f.objects[n - 1].replace(b"/F 4", b"/F 2")
    f.fields += [9999, f.font]                          # what is not there, and what is no field
    return f


DAMAGED = {                                             # /AcroForm, whatever comes
    "null": "null", "number": "7", "empty": "<< >>", "fields": "<< /Fields 12 >>", "nothing": "<< /Fields [99 0 R null 5] >>",
    "itself": "<< /Fields [@ 0 R] >>", "words": "<< /Fields [(a) /b << >>] /DA 5 /DR [] /XFA 3 /CO 1 >>"}


def damaged(kind):
    f = ordinary()
    f.done()
    old = f.objects[f.catalog - 1]
    loop = f.add("<< /T (loop) /Kids [%d 0 R] /Parent %d 0 R >>" % (len(f.objects) + 1, len(f.objects) + 1))
    f.objects[f.catalog - 1] = old[:old.index(b"/AcroForm")] + b"/AcroForm " + DAMAGED[kind].replace("@", str(loop)).encode() + b" >>"
    return f.data(f.catalog)


def signer(name):
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(65537, 2048)
    who, now = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]), datetime.datetime(2026, 1, 1)
    return key, x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key()).serial_number(5) \
        .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=3650)).sign(key, hashes.SHA256())


def _seal(data, name, room=16000, gap=0, kind=None):
    """DATA with its hole for a signature filled in by NAME. GAP: so many bytes more than its own value are left out."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs7
    a = data.rindex(b"/Contents <" + b"0" * 20) + len(b"/Contents ")
    b = a + room + 2
    data = data.replace(b"[0 0000000001 0000000002 0000000003]", b"[0 %010d %010d %010d]" % (a - gap, b, len(data) - b))
    key, cert = signer(name)
    if kind == "/adbe.pkcs7.sha1":
        import hashlib
        der = pkcs7.PKCS7SignatureBuilder().set_data(hashlib.sha1(data[:a - gap] + data[b:]).digest()).add_signer(
            cert, key, hashes.SHA256()).sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.Binary])
        return data[:a + 1] + der.hex().encode().ljust(room, b"0") + data[b - 1:]
    der = pkcs7.PKCS7SignatureBuilder().set_data(data[:a - gap] + data[b:]).add_signer(cert, key, hashes.SHA256()).sign(
        serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary])
    return data[:a + 1] + der.hex().encode().ljust(room, b"0") + data[b - 1:]


SEAL = "<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached /M (D:20260301120000Z) " \
       "/ByteRange [0 0000000001 0000000002 0000000003] /Contents <%s> >>" % ("0" * 16000)


def signed(name="Ann Example", how=None, gap=0, kind=None):
    """An ordinary form that bears a digital signature (of a certificate nobody knows). HOW: "small", in a field without
    a size and nothing else to fill in, or "nowhere", in a field that is on no page."""
    if how:
        f = Form(words="A contract")
        v = f.add(SEAL)
        if how == "small":
            f.field((0, 0, 0, 0), "/FT /Sig /T (s) /V %d 0 R" % v)
        else:
            f.fields.append(f.add("<< /FT /Sig /T (s) /V %d 0 R >>" % v))
        return _seal(f.done(), name)
    f = ordinary()
    v = f.add(SEAL.replace("/adbe.pkcs7.detached", kind or "/adbe.pkcs7.detached"))
    n = next(i for i, o in enumerate(f.objects) if b"/FT /Sig" in o)
    f.objects[n] = f.objects[n].replace(b"/FT /Sig", b"/FT /Sig /V %d 0 R" % v)
    return _seal(f.done(), name, gap=gap, kind=kind)


def signed_twice(first, words, second):
    """Signed by FIRST, then the page got another content (WORDS), then SECOND signed it all."""
    f = ordinary()
    v = f.add(SEAL)
    empty = f.field((60, 60, 160, 90), "/FT /Sig /T (again)")
    n = next(i for i, o in enumerate(f.objects) if b"/FT /Sig" in o and i != empty - 1)
    f.objects[n] = f.objects[n].replace(b"/FT /Sig", b"/FT /Sig /V %d 0 R" % v)
    data = _seal(f.done(), first)
    shown = next(i for i, o in enumerate(f.objects, 1) if b"/Helv 14 Tf" in o)
    text = b"BT /Helv 14 Tf 40 700 Td (%s) Tj ET" % words.encode()
    count = len(f.objects)
    new = {shown: b"<< /Length %d >>\nstream\n" % len(text) + text + b"\nendstream", count + 1: SEAL.encode(),
           empty: f.objects[empty - 1].replace(b"/FT /Sig", b"/FT /Sig /V %d 0 R" % (count + 1))}
    before, table = data.rindex(b"xref\n0"), b"xref\n"
    for n in sorted(new):
        table += b"%d 1\n%010d 00000 n \n" % (n, len(data))
        data += b"%d 0 obj\n" % n + new[n] + b"\nendobj\n"
    start = len(data)
    data += table + b"trailer\n<< /Size %d /Root %d 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n" % (count + 2, f.catalog, before, start)
    return _seal(data, second)


FORGED = ("no kind", "odd kind", "inherited", "no kids", "same name", "nowhere", "twice", "replaced", "inside", "its range", "no range")


def forged(how):
    """Signed by "Your Bank"; then somebody gave the page another content, and signed the whole with a certificate of
    their own, in a field that is made to be taken for the bank's."""
    f = ordinary()
    v = f.add(SEAL)
    bank = next(i for i, o in enumerate(f.objects, 1) if b"/FT /Sig" in o)
    f.objects[bank - 1] = f.objects[bank - 1].replace(b"/FT /Sig", b"/FT /Sig /V %d 0 R" % v)
    data = _seal(f.done(), "Your Bank")
    count = len(f.objects)
    seal, mine, more = count + 1, count + 2, count + 3
    shown = next(i for i, o in enumerate(f.objects, 1) if b"/Helv 14 Tf" in o)
    text = b"BT /Helv 14 Tf 40 700 Td (YOU OWE ME) Tj ET"
    place = b"<< /Type /Annot /Subtype /Widget /Rect [320 390 460 440] /F 4 /P %d 0 R " % f.pages[0]
    kind = {"no kind": b"/T (signature) ", "odd kind": b"/FT /Zz /T (signature) ", "no kids": b"/FT /Sig /T (signature) /Kids [] ",
            "inherited": b"/Parent %d 0 R " % more}.get(how, b"/FT /Sig /T (signature) " if how == "same name" else b"/FT /Sig /T (other) ")
    own = b"/V %d 0 R" % seal if how != "inside" else b"/V " + SEAL.encode()
    new = {shown: b"<< /Length %d >>\nstream\n" % len(text) + text + b"\nendstream", seal: SEAL.encode() if how != "inside" else b"null",
           mine: place + kind + own + b" >>", more: b"<< /T (signature) /FT /Sig /Kids [%d 0 R] >>" % mine}
    first = b"%d 0 R " % mine
    page, cat = f.objects[f.pages[0] - 1], f.objects[f.catalog - 1]
    if how != "nowhere":
        page = page.replace(b"/Annots [", b"/Annots [" + first * (2 if how == "twice" else 1))
    new[f.pages[0]] = page
    new[f.catalog] = cat.replace(b"/Fields [", b"/Fields [" + (b"%d 0 R " % more if how == "inherited" else first))
    if how == "replaced":                                       # the bank's own field leads to the new signature
        new[bank] = f.objects[bank - 1].replace(b"/V %d 0 R" % v, b"/V %d 0 R" % seal)
    old = data[data.index(b"/Contents <"):]
    old = old[:old.index(b">") + 1]
    if how in ("its range", "no range"):                        # the bank's value beside a range that covers all
        new[v] = b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached %s " % (
            b"/ByteRange [0 0000000004 0000000005 0000000006]" if how == "its range" else b"") + old + b" >>"
    before, table = data.rindex(b"xref\n0"), b"xref\n"
    for n in sorted(new):
        table += b"%d 1\n%010d 00000 n \n" % (n, len(data))
        data += b"%d 0 obj\n" % n + new[n] + b"\nendobj\n"
    start = len(data)
    data += table + b"trailer\n<< /Size %d /Root %d 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n" % (count + 4, f.catalog, before, start)
    if how == "its range":
        a = data.rindex(old) + len(b"/Contents ")
        data = data.replace(b"[0 0000000004 0000000005 0000000006]", b"[0 %010d %010d %010d]" % (a, a + len(old) - 10, len(data) - a - len(old) + 10))
    return _seal(data, "Whoever")


def shifted(first):
    """A form whose first place on the page is one that Poppler leaves out, or not: FIRST, its own keys."""
    f = Form(words="Shifted")
    f.field((100, 740, 300, 760), first + " /T (none)")
    f.text((100, 700, 300, 720), "first", entries="/Ff 2")
    f.text((100, 660, 300, 680), "second", "old", entries="/Ff %d /MaxLen 8" % (1 << 24))
    return f


def many_objects(pages, links, form=False):
    """Many small objects in few bytes: a handbook."""
    f = Form(pages=pages, words="Handbook")
    for n in range(pages):
        for k in range(links):
            f.annots[n].append(f.add("<< /Type /Annot /Subtype /Link /Rect [%d %d 9 9] /Border [0 0 0] /A << /S /URI /URI (http://example.org/%d) >> >>" % (k, k, k)))
    if form:
        f.text((100, 700, 300, 720), "name", entries="/Ff 2 /TU (Your name)")
        f.text((100, 660, 300, 680), "code", entries="/Ff %d /MaxLen 8" % (1 << 24))
    return f


def long():
    """Texts and lists nobody has at home, a field that is too narrow, a sum."""
    f = Form(words="Long")
    f.text((60, 740, 300, 760), "text", "word " * 400000, entries="/Ff 4096")
    f.choice((60, 700, 200, 720), "combo", ["option %d" % n for n in range(30000)], flags=1 << 17)
    f.choice((60, 600, 200, 690), "list", ["line %d" % n for n in range(30000)], flags=0)
    f.choice((60, 500, 200, 590), "few", ["Dutch", "English", "French", "German"], flags=1 << 21)
    f.text((60, 460, 120, 480), "short")
    f.text((60, 420, 120, 440), "sum", "10", entries="/Ff 1 /AA << /C << /S /JavaScript /JS (x) >> >>")
    return f


FILES = {"ordinary": ordinary, "nested": nested, "many": many, "odd": odd,
         "turned": lambda: ordinary(rotate=90), "offset": lambda: ordinary(box=(50, 100))}

if __name__ == "__main__":
    os.makedirs(sys.argv[1], exist_ok=True)
    for name, make in FILES.items():
        with open(os.path.join(sys.argv[1], name + ".pdf"), "wb") as out:
            out.write(make().done())
