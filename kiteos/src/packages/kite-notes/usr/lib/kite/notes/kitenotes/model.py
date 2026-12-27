"""KiteOS Notes: notebooks on disk, and the three-way merge git uses.

The notes folder (chosen by the person, ~/Documents/Notes by default) holds
one folder per notebook, named by the notebook's id:

    <folder>/<notebook id>/notebook.json      title, paper, page order
    <folder>/<notebook id>/pages/<page id>.json one file per page
    <folder>/<notebook id>/assets/<sha256>.<ext> pictures and imported PDFs

Everything is plain UTF-8 JSON, written the same way every time (sorted
keys, one page item per line), so git shows a change as the lines of the
strokes that changed and merges pages edited on two computers item by item
(merge_page, merge_notebook; the git merge driver is kite-notes-merge).

Units on disk are whole numbers: lengths in hundredths of a millimetre
(UNIT), pressure 0 to 255. A page item is one of

    {"id", "type": "stroke", "tool": "pen" | "highlighter", "colour": "#rrggbb",
     "width": <unit>, "points": [x, y, p, x, y, p, ...], "t": <ms>}
    {"id", "type": "text", "x", "y", "w": <unit>, "text": str, "size": <pt x 10>,
     "bold": bool, "colour": "#rrggbb", "t": <ms>}
    {"id", "type": "image", "asset": "assets/<sha>.<ext>", "x", "y", "w", "h", "t": <ms>}

"t" is when the item last changed (milliseconds since 1970): when both
computers changed the same item, the newer change wins.
"""
import contextlib
import copy
import json
import os
import secrets
import tempfile
import time

FORMAT = 1
KIND = "kite-notes"
UNIT = 100                              # hundredths of a millimetre per millimetre
PRESSURE_MAX = 255

# Paper sizes (portrait, millimetres).
PAPER_SIZES = {
    "A4": (210, 297),
    "A5": (148, 210),
    "B5": (176, 250),
    "Letter": (215.9, 279.4),
    "Legal": (215.9, 355.6),
}
PAPER_NAMES = ("A4", "A5", "B5", "Letter", "Legal", "custom")
PATTERNS = ("blank", "lined", "grid", "dotted")
PAPER_COLOURS = {"white": "#ffffff", "cream": "#fbf6e9", "grey": "#eef0f2", "dark": "#202124"}
COVERS = ("#2f6fde", "#e8890c", "#2e9e5b", "#9b3fc4", "#d6336c", "#0f9aa8", "#6b7280")
CUSTOM_MIN_MM, CUSTOM_MAX_MM = 50, 1000


class DamagedPage(ValueError):
    """A page's file is there but cannot be read as a page. It is never
    written over (Notebook.damaged)."""


class Changed(OSError):
    """Somebody else (a pull) has written the file since it was looked at: it is read, and merged, before it is written."""

    def __init__(self, path):
        super().__init__(0, "It was changed meanwhile", path)


ANYTHING = object()                     # write_text(): whatever stands there now


def now_ms():
    return int(time.time() * 1000)


def new_id():
    return secrets.token_hex(6)


# ------------------------------------------------------------- writing --
def dumps_page(page):
    """A page as text: the page's own fields on the first lines, then one
    item per line, so a change in git is the lines of the items it touched."""
    head = {k: v for k, v in page.items() if k != "items"}
    lines = ["{"]
    for key in sorted(head):
        lines.append("  %s: %s," % (json.dumps(key), json.dumps(head[key], sort_keys=True, ensure_ascii=False)))
    items = page.get("items") or []
    if items:
        lines.append('  "items": [')
        for i, item in enumerate(items):
            text = json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            lines.append("    " + text + ("," if i < len(items) - 1 else ""))
        lines.append("  ]")
    else:
        lines.append('  "items": []')
    lines.append("}")
    return "\n".join(lines) + "\n"


def dumps_notebook(nb):
    return json.dumps(nb, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def write_text(path, text, seen=ANYTHING, guard=contextlib.nullcontext()):
    """Atomically: a reader (git, the other window) sees the old file or the
    new one, never half of it; nor does a power cut leave an empty one (the
    words are on the disk before the name is). SEEN: the mark() of what may be
    written over; anything else there is Changed (waiting for the disk takes long
    enough for a pull to come in between). GUARD is held for the look and the new
    name (sync.Files: git writes its merge at no such moment)."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kite-notes-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        with guard:
            if seen is not ANYTHING and mark(path) != seen:
                raise Changed(path)
            os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def mark(path):
    """Tells one state of a file from another without reading it (write_text() makes a new file each time)."""
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_ino, found.st_size, found.st_mtime_ns


def read_head(path):
    """The fields of a page's file before its items ({} when there is none), or
    None where that needs the whole file: written by something else, cut short."""
    try:
        with open(path, "rb") as f:
            lines = []
            for line in f:
                if line.startswith(b'  "items": ['):
                    break
                lines.append(line)
                if len(lines) > 40:
                    return None
            else:
                return None
            f.seek(-2, os.SEEK_END)
            if f.read() != b"}\n":
                return None
        head = json.loads(b"".join(lines).decode("utf-8").rstrip().rstrip(",") + "}")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return head if isinstance(head, dict) else None


def in_conflict(path):
    """A merge by hand left its marks in a page's file."""
    try:
        with open(path, "rb") as f:
            return b"\n<<<<<<< " in b"\n" + f.read()
    except OSError:
        return False


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------- paper --
def paper_size_mm(paper):
    """(width, height) in millimetres of a notebook's paper, turned for its
    orientation."""
    name = paper.get("size", "A4")
    if name == "custom":
        w, h = paper.get("w", 21000) / UNIT, paper.get("h", 29700) / UNIT
    else:
        w, h = PAPER_SIZES.get(name, PAPER_SIZES["A4"])
    if paper.get("orientation") == "landscape":
        return (max(w, h), min(w, h))
    return (min(w, h), max(w, h)) if name != "custom" else (w, h)


def page_size_mm(nb, page):
    """A page's size: an imported PDF page keeps its own; others follow the
    notebook's paper (the whole notebook has one size)."""
    bg = page.get("background") or {}
    if bg.get("w") and bg.get("h"):
        return (bg["w"] / UNIT, bg["h"] / UNIT)
    return paper_size_mm(nb.get("paper") or {})


def page_pattern(nb, page):
    """A page's pattern: its own when set, the notebook's otherwise."""
    return page.get("pattern") or (nb.get("paper") or {}).get("pattern", "lined")


def default_paper():
    return {"size": "A4", "orientation": "portrait", "pattern": "lined", "colour": PAPER_COLOURS["white"]}


def check_paper(paper):
    """A paper dict cleaned up: unknown values fall back, custom sizes are
    kept within CUSTOM_MIN_MM..CUSTOM_MAX_MM."""
    out = default_paper()
    if paper.get("size") in PAPER_NAMES:
        out["size"] = paper["size"]
    if paper.get("orientation") in ("portrait", "landscape"):
        out["orientation"] = paper["orientation"]
    if paper.get("pattern") in PATTERNS:
        out["pattern"] = paper["pattern"]
    colour = paper.get("colour")
    if isinstance(colour, str) and len(colour) == 7 and colour.startswith("#"):
        out["colour"] = colour
    if out["size"] == "custom":
        for key, default in (("w", 21000), ("h", 29700)):
            value = paper.get(key, default)
            try:
                value = int(value)
            except (TypeError, ValueError):
                value = default
            out[key] = min(max(value, CUSTOM_MIN_MM * UNIT), CUSTOM_MAX_MM * UNIT)
    return out


# ------------------------------------------------------------- notebooks --
class Notebook:
    """A notebook folder: its notebook.json (self.data) and its pages, read
    when first asked for (self.page)."""

    def __init__(self, path, data):
        self.path = path
        self.data = data
        self.own_mark = mark(self.own_path)     # of notebook.json as it was read or written last
        self.forget_pages()
        self.guard = contextlib.nullcontext()       # held while a file gets its name (write_text)
        self.codec = None           # crypt.ItemCodec while an encrypted notebook is unlocked
        self.moved = {}             # former name -> name of the files a password gave a new one

    def forget_pages(self):
        """Nothing is read yet, or not any more."""
        self.pages = {}             # id -> page dict (read ones)
        self.saved = {}             # id -> its items as they were read or written last: what a merge starts from
        self.marks = {}             # id -> mark() of its file at that moment
        self.heads = {}             # id -> what a page says of itself but its items, for those not read
        self.damaged = {}           # id -> why its file cannot be read: shown empty, never written

    @property
    def own_path(self):
        return os.path.join(self.path, "notebook.json")

    def let_go(self, page_id):
        """A page that was read is not needed for now; page() reads it again.
        Never one with changes that are not on the disk."""
        page = self.pages.pop(page_id, None)
        self.saved.pop(page_id, None)
        self.marks.pop(page_id, None)
        if page is not None and page_id not in self.damaged:
            self.heads[page_id] = {k: v for k, v in page.items() if k != "items"}

    def head(self, page_id):
        """A page without its items, from the first lines of its file: the
        sizes of a long notebook's pages are known without reading it all.
        A file of another form, or cut short, is read whole (page() says what is wrong)."""
        if page_id in self.pages:
            return self.pages[page_id]
        if page_id not in self.heads:
            found = read_head(self.page_path(page_id))
            if found is None:
                return self.page(page_id)
            self.heads[page_id] = clean_page(found, page_id)
        return self.heads[page_id]

    # -- encryption (kitenotes.crypt) --
    @property
    def encrypted(self):
        return bool(self.data.get("encryption"))

    @property
    def locked(self):
        return self.encrypted and self.codec is None

    def unlock(self, password):
        """Open an encrypted notebook with its password (crypt.WrongPassword
        otherwise); returns the key, which the window keeps until Notes closes."""
        from . import crypt
        key = crypt.unlock(password, self.data["encryption"], self.id)
        self.use_key(key)
        return key

    def key_fits(self, key):
        from . import crypt
        return self.encrypted and crypt.fits(key, self.data["encryption"], self.id)

    def use_key(self, key, keep_pages=False):
        """Use KEY for this notebook (crypt.WrongPassword when it is not this
        notebook's key: a password changed on another computer). An old key
        sealed in "previous" (a password change not finished) opens what was
        not rewritten yet."""
        from . import crypt
        params = self.data.get("encryption") or {}
        if not crypt.fits(key, params, self.id):
            raise crypt.WrongPassword("That is not the key of this notebook")
        self.codec = crypt.ItemCodec(key, self.id, older=crypt.former_keys(key, self.id, params))
        self.moved = crypt.open_names(key, self.id, params.get("files"))
        if not keep_pages:
            self.forget_pages()

    def lock(self):
        self.codec = None
        self.moved = {}
        self.forget_pages()

    def _sealed_text(self, text, extra):
        from . import crypt
        for key in [self.codec.key] + self.codec.older:
            try:
                return crypt.decrypt_bytes(key, self.id, text, extra)
            except ValueError:
                continue
        raise ValueError("cannot decrypt")

    def encrypt(self, password):
        """Put a password on this notebook. Crash-safe order: the pictures
        and PDFs are sealed under new names first, then notebook.json gets
        the settings (from then on the password opens it, plain items
        included), then the pages, then the plain files go."""
        from . import crypt
        if self.encrypted:
            raise ValueError("already encrypted")
        pages = self._whole()
        title = self.title
        files = self._open_files()
        params, key = crypt.new_params(password, self.id)
        self.data["encryption"] = params
        self.use_key(key)
        renamed = self._store_files(files)
        self._rename_in(pages, renamed)
        self._keep_names({}, renamed)
        self.set_title(title)
        self.save_notebook()
        self._write_pages(pages)
        self._drop(renamed)
        return key

    def change_password(self, password):
        """A new password. notebook.json first gets the new settings and the
        old keys sealed under the new one, so a crash half-way leaves a
        notebook the new password opens completely. They stay there: another
        computer may have written pages with the old password meanwhile, which
        come in with a later pull and could never be opened without them."""
        from . import crypt
        pages = self._whole()
        title = self.title
        files = self._open_files()
        former, moved = [self.codec.key] + self.codec.older, self.moved
        params, key = crypt.new_params(password, self.id)
        params.update(crypt.seal_former(key, former, self.id))
        self.data["encryption"] = params
        self.use_key(key)
        self.set_title(title)
        renamed = self._store_files(files)
        self._rename_in(pages, renamed)
        self._keep_names(moved, renamed)
        self.save_notebook()
        self._write_pages(pages)
        self._drop(renamed)
        return key

    def decrypt(self):
        """Take the password off (the notebook must be unlocked). The pages
        are written plain first (an encrypted notebook opens plain items),
        then notebook.json loses the settings, then the sealed files go."""
        pages = self._whole()
        for page in pages.values():
            if any("enc" in i for i in page["items"]):
                raise ValueError("Something on page %d was written with a password that this notebook does not know "
                                 "any more. Without a password it could never be opened again."
                                 % (self.page_ids.index(page["id"]) + 1))
        title = self.title
        files = self._open_files()
        self.codec = None               # from here everything is written plain
        self._plain_on_purpose = True
        try:
            renamed = self._store_files(files)
            self._rename_in(pages, renamed)
            self._write_pages(pages)
        finally:
            self._plain_on_purpose = False
        self.data.pop("encryption", None)
        self.data.pop("enc_title", None)
        self.set_title(title)
        self.save_notebook()
        self._drop(renamed)

    def _whole(self):
        """Every page, or DamagedPage: what rewrites the whole notebook must
        not leave one behind."""
        pages = {pid: self.page(pid) for pid in self.page_ids}
        for pid in self.page_ids:
            if pid in self.damaged:
                raise DamagedPage("Page %d of this notebook cannot be read, so it would be left out. Put its file "
                                  "back from a backup, or delete the page, and try again."
                                  % (self.page_ids.index(pid) + 1))
        return pages

    def _open_files(self):
        out = {}
        for name in self.used_assets():
            data = self.asset_bytes(name)
            if data is not None:
                out[name] = data
        return out

    def _store_files(self, files):
        """FILES stored the way the notebook stores them now; {old: new name}."""
        renamed = {}
        for name, data in files.items():
            ext = name.rsplit(".", 2)[-2] if name.endswith(".enc") else name.rsplit(".", 1)[-1]
            new = self.add_asset(data, ext)
            if new != name:
                renamed[name] = new
        return renamed

    def _keep_names(self, moved, renamed):
        """Remember, sealed, which file became which: a picture moved on a
        computer that did not know the new password yet still names the file
        by its former name (read_page puts it right)."""
        from . import crypt
        self.moved = {old: renamed.get(new, new) for old, new in moved.items()}
        self.moved.update(renamed)
        if self.moved:
            self.data["encryption"]["files"] = crypt.seal_names(self.codec.key, self.id, self.moved)

    def _rename_in(self, pages, renamed):
        for page in pages.values():
            bg = page.get("background") or {}
            if bg.get("pdf") in renamed:
                bg["pdf"] = renamed[bg["pdf"]]
            for item in page.get("items", []):
                if item.get("type") == "image" and item.get("asset") in renamed:
                    item["asset"] = renamed[item["asset"]]
        if self.data.get("pdf") in renamed:
            self.data["pdf"] = renamed[self.data["pdf"]]

    def _write_pages(self, pages):
        for pid, page in pages.items():
            self.pages[pid] = page
            if pid in self.page_ids:
                self.save_page(pid)

    def _drop(self, renamed):
        for old in renamed:
            try:
                os.unlink(self.asset_path(old))
            except OSError:
                pass

    def asset_bytes(self, asset):
        """A picture's or PDF's bytes (decrypted), or None."""
        try:
            with open(self.asset_path(asset), "rb") as f:
                data = f.read()
        except OSError:
            return None
        if asset.endswith(".enc"):
            if self.codec is None:
                return None
            try:
                return self.codec.open_file(data)
            except ValueError:
                return None
        return data

    # -- reading --
    @property
    def id(self):
        return self.data["id"]

    @property
    def title(self):
        if self.encrypted:
            if self.codec is None or not self.data.get("enc_title"):
                return "Locked notebook" if self.codec is None else "Untitled"
            try:
                return self._sealed_text(self.data["enc_title"], b"title").decode("utf-8")
            except (ValueError, UnicodeDecodeError):
                return "Untitled"
        return self.data.get("title") or "Untitled"

    def set_title(self, title):
        title = (title or "").strip() or "Untitled"
        if self.encrypted and self.codec is not None:
            from . import crypt
            self.data["enc_title"] = crypt.encrypt_bytes(self.codec.key, self.id, title.encode("utf-8"), b"title")
            self.data["title"] = ""
        else:
            self.data["title"] = title

    @property
    def page_ids(self):
        return self.data.setdefault("pages", [])

    def page_path(self, page_id):
        return os.path.join(self.path, "pages", page_id + ".json")

    def page(self, page_id):
        """The page, read when first asked for. One whose file cannot be read
        is an empty page here and stands in self.damaged: save_page refuses it."""
        if page_id not in self.pages:
            seen = mark(self.page_path(page_id))
            try:
                self.pages[page_id] = self.read_page(page_id)
                self.damaged.pop(page_id, None)
            except (OSError, ValueError) as e:
                self.pages[page_id] = blank_page(page_id)
                self.damaged[page_id] = getattr(e, "strerror", None) or str(e)
            self.saved[page_id] = list(self.pages[page_id]["items"])
            self.marks[page_id] = seen
        return self.pages[page_id]

    def take(self, page_id, page, seen):
        """PAGE was read by another thread (read_page), its file being SEEN (mark()) before that."""
        if page_id not in self.pages:
            self.pages[page_id], self.saved[page_id], self.marks[page_id] = page, list(page["items"]), seen
            self.damaged.pop(page_id, None)

    def read_page(self, page_id):
        """A page as it is on disk now, decrypted when the notebook is
        unlocked; a blank one when it has no file. An item that does not open
        stays as it is stored, so writing the page back never loses it.
        DamagedPage when the file is no page (cut short, a merge's conflict
        marks), OSError when the disk does not give it."""
        try:
            page = read_json(self.page_path(page_id))
        except FileNotFoundError:
            return blank_page(page_id)
        except ValueError as e:
            raise DamagedPage("Its file is damaged") from e
        if not isinstance(page, dict) or not isinstance(page.get("items", []), list):
            raise DamagedPage("Its file is not a page")
        page = clean_page(page, page_id)
        if self.codec is not None:
            page["items"] = [self.codec.decrypt(i) or i for i in page["items"]]
            for item in page["items"]:
                self._name_now(item, "asset")
            if isinstance(page.get("background"), dict):
                self._name_now(page["background"], "pdf")
        return page

    def _name_now(self, where, key):
        """A file's name of before a password change, put right."""
        name = where.get(key)
        if isinstance(name, str) and name in self.moved and not os.path.exists(self.asset_path(name)):
            where[key] = self.moved[name]

    def set_aside(self, page_id):
        """Give the damaged file of a page that is whole in memory a name of
        its own beside it, so that the page can be written; returns that name."""
        path = self.page_path(page_id)
        stem = "%s.damaged-%s" % (path[:-len(".json")], time.strftime("%Y%m%d-%H%M%S"))
        aside, n = stem + ".json", 1
        while os.path.lexists(aside):
            n += 1
            aside = "%s-%d.json" % (stem, n)
        os.rename(path, aside)
        self.damaged.pop(page_id, None)
        return os.path.basename(aside)

    def reload(self):
        """Read notebook.json again and forget the pages read so far (after a
        merge brought changes in)."""
        seen = mark(self.own_path)
        self.data = clean_notebook(read_json(self.own_path))
        self.own_mark = seen
        self.forget_pages()

    def asset_path(self, asset):
        """A notebook may come from anybody (git, a card): a name that leads out
        of its own folder is no file of it."""
        folder, _slash, name = str(asset).partition("/")
        if folder != "assets" or not name or "/" in name or name.startswith("."):
            return os.path.join(self.path, "assets", ".no-such-file")
        return os.path.join(self.path, asset)

    def size_mm(self, page_id):
        return page_size_mm(self.data, self.head(page_id))

    def pattern(self, page_id):
        return page_pattern(self.data, self.head(page_id))

    # -- writing --
    def save_notebook(self, seen=ANYTHING):
        self.data["modified"] = now_ms()
        write_text(self.own_path, dumps_notebook(self.data), seen, self.guard)
        self.own_mark = mark(self.own_path)

    def save_page(self, page_id, seen=ANYTHING):
        write_text(self.page_path(page_id), self.page_text(page_id), seen, self.guard)
        self.saved[page_id] = list(self.page(page_id)["items"])
        self.marks[page_id] = mark(self.page_path(page_id))

    def page_text(self, page_id):
        """What save_page() writes."""
        if self.locked and not getattr(self, "_plain_on_purpose", False):   # never plain items into an encrypted one
            raise ValueError("This notebook is locked")
        page = self.page(page_id)
        if page_id in self.damaged:
            raise DamagedPage("This page cannot be read (%s), so nothing is written over it." % self.damaged[page_id])
        if self.codec is not None and self.encrypted:
            page = dict(page, items=[i if "enc" in i else self.codec.encrypt(i) for i in page.get("items", [])])
        return dumps_page(page)

    def add_page(self, after=None, pattern=None, background=None):
        page_id = new_id()
        page = blank_page(page_id)
        if pattern:
            page["pattern"] = pattern
        if background:
            page["background"] = background
        self.pages[page_id] = page
        ids = self.page_ids
        ids.insert(ids.index(after) + 1 if after in ids else len(ids), page_id)
        self.save_page(page_id)
        self.save_notebook()
        return page_id

    def duplicate_page(self, page_id):
        src = self.page(page_id)
        if page_id in self.damaged:
            raise DamagedPage("This page cannot be read, so it cannot be copied.")
        new = self.add_page(after=page_id, pattern=src.get("pattern"), background=copy.deepcopy(src.get("background")))
        stamp = now_ms()
        self.pages[new]["items"] = [dict(copy.deepcopy(item), id=new_id(), t=stamp) for item in src.get("items", [])]
        self.save_page(new)
        return new

    def delete_page(self, page_id):
        if page_id in self.page_ids:
            self.page_ids.remove(page_id)
        self.pages.pop(page_id, None)
        self.damaged.pop(page_id, None)
        try:
            os.unlink(self.page_path(page_id))
        except OSError:
            pass
        self.save_notebook()

    def move_page(self, page_id, index):
        ids = self.page_ids
        if page_id not in ids:
            return
        ids.remove(page_id)
        ids.insert(max(0, min(index, len(ids))), page_id)
        self.save_notebook()

    def add_asset(self, data, ext):
        """Store a picture or PDF once, named by its contents (the same file
        added twice, or on two computers, is one file)."""
        import hashlib
        ext = ext.lower().lstrip(".")
        if self.codec is not None and self.encrypted:   # encrypted: keyed name, sealed contents
            from . import crypt
            data, stem = crypt.seal_file(self.codec.key, self.id, data)
            name = "assets/%s.%s.enc" % (stem, ext)
        else:
            name = "assets/%s.%s" % (hashlib.sha256(data).hexdigest()[:32], ext)
        path = self.asset_path(name)
        if not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".part"
            try:
                with open(tmp, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, path)
            except OSError:             # a full disk: half a film's worth of nothing would keep it full
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        return name

    def used_assets(self):
        used = set()
        if self.data.get("pdf"):
            used.add(self.data["pdf"])
        for page_id in self.page_ids:
            page = self.page(page_id)
            bg = page.get("background") or {}
            if bg.get("pdf"):
                used.add(bg["pdf"])
            for item in page.get("items", []):
                if item.get("type") == "image" and item.get("asset"):
                    used.add(item["asset"])
        return used

    def text_of(self, page_id):
        return "\n".join(item.get("text", "") for item in self.page(page_id).get("items", [])
                         if item.get("type") == "text")


def blank_page(page_id):
    return {"format": FORMAT, "id": page_id, "items": []}


def clean_page(page, page_id=None):
    if not isinstance(page, dict):
        page = {}
    page.setdefault("format", FORMAT)
    if page_id:
        page["id"] = page_id
    items = page.get("items")
    page["items"] = [i for i in items if isinstance(i, dict) and i.get("id")] if isinstance(items, list) else []
    return page


def clean_notebook(nb):
    if not isinstance(nb, dict):
        raise ValueError("not a notebook")
    nb.setdefault("kind", KIND)
    nb.setdefault("format", FORMAT)
    nb["paper"] = check_paper(nb.get("paper") or {})
    pages = nb.get("pages")
    # (a page's name is a file's: nothing that leads out of the notebook's folder)
    nb["pages"] = [p for p in pages if isinstance(p, str) and p and "/" not in p and not p.startswith(".")] \
        if isinstance(pages, list) else []
    return nb


def create(folder, title, paper=None, cover=None, password=None):
    """A new notebook folder with one blank page (encrypted with PASSWORD
    when one is given)."""
    nb_id = new_id()
    path = os.path.join(folder, nb_id)
    stamp = now_ms()
    data = {"kind": KIND, "format": FORMAT, "id": nb_id, "title": title.strip() or "Untitled",
            "created": stamp, "modified": stamp, "paper": check_paper(paper or {}),
            "cover": cover or COVERS[int(nb_id, 16) % len(COVERS)], "pages": []}
    os.makedirs(os.path.join(path, "pages"), exist_ok=True)
    nb = Notebook(path, data)
    if password:
        from . import crypt
        params, key = crypt.new_params(password, nb_id)
        nb.data["encryption"] = params
        nb.use_key(key)
        nb.set_title(title)
    nb.add_page()
    return nb


def open_notebook(path):
    return Notebook(path, clean_notebook(read_json(os.path.join(path, "notebook.json"))))


def list_notebooks(folder):
    """Every notebook in the notes folder (a folder holding a notebook.json
    of ours); anything else in the folder is left alone."""
    found = []
    try:
        names = os.listdir(folder)
    except OSError:
        return found
    for name in names:
        path = os.path.join(folder, name)
        meta = os.path.join(path, "notebook.json")
        if name.startswith(".") or not os.path.isfile(meta):
            continue
        try:
            data = read_json(meta)
            if data.get("kind") != KIND:
                continue
            found.append(Notebook(path, clean_notebook(data)))
        except (OSError, ValueError):
            continue
    found.sort(key=lambda nb: -(nb.data.get("modified") or 0))
    return found


# ------------------------------------------------------------- merging --
def _key(item):
    return json.dumps(item, sort_keys=True)


def _resealed(a, b):
    """The same version of an item under another password, or with one and
    without: every change gives an item a new "t"."""
    return ("enc" in a or "enc" in b) and a.get("t") is not None and a.get("t") == b.get("t") and \
        a.get("type") == b.get("type")


def _after(order, prev, ours_new):
    """Where something new from the other computer goes: after the entry it
    follows there, and after anything new on this computer that follows that
    entry here (two people adding at the same place: ours first, then
    theirs, never interleaved)."""
    pos = order.index(prev) + 1 if prev in order else 0 if prev is None else len(order)
    if prev is None:
        pos = 0
    while pos < len(order) and order[pos] in ours_new:
        pos += 1
    return pos


def _merge_items(base, ours, theirs):
    """Three-way merge of page items by id. An item changed on one side only
    takes that change; changed on both, the newer ("t") wins, and for text
    the older text is kept beside it as a copy (nothing typed is lost). An
    item deleted on one side is deleted unless the other side changed it.
    Order: ours, with items new in theirs after the item they follow there."""
    b = {i["id"]: i for i in base}
    o = {i["id"]: i for i in ours}
    t = {i["id"]: i for i in theirs}
    result = {}
    extra = []                                  # copies of text both sides changed
    for item_id in set(o) | set(t):
        bi, oi, ti = b.get(item_id), o.get(item_id), t.get(item_id)
        if oi is not None and ti is not None:
            if _key(oi) == _key(ti) or bi is not None and _key(ti) == _key(bi):
                result[item_id] = oi
            elif bi is not None and _key(oi) == _key(bi):
                result[item_id] = ti
            elif bi is not None and _resealed(ti, bi) and not _resealed(oi, bi) and ("enc" not in oi or "enc" in ti):
                result[item_id] = oi            # theirs only has another password
            elif bi is not None and _resealed(oi, bi) and not _resealed(ti, bi) and ("enc" not in ti or "enc" in oi):
                result[item_id] = ti
            else:                               # both changed (or both added the same id)
                newer, older = (oi, ti) if oi.get("t", 0) >= ti.get("t", 0) else (ti, oi)
                result[item_id] = newer
                if newer.get("type") == "text" and (older.get("text") != newer.get("text") or
                                                    older.get("enc") != newer.get("enc")):
                    copy_item = dict(older, id=new_id())
                    if "enc" not in older:      # an encrypted one cannot be moved without its password
                        copy_item["y"] = older.get("y", 0) + max(600, older.get("size", 120) * 6)
                    extra.append((item_id, copy_item))
        elif oi is not None:                     # not in theirs
            if bi is None or _key(oi) != _key(bi) and not _resealed(oi, bi):
                result[item_id] = oi             # new in ours, or deleted there but changed here
        elif ti is not None:                     # not in ours
            if bi is None or _key(ti) != _key(bi) and not _resealed(ti, bi):
                result[item_id] = ti
    order = [i["id"] for i in ours if i["id"] in result]
    ours_new = set(o) - set(b)
    placed = set(order)
    prev = None
    for item in theirs:
        item_id = item["id"]
        if item_id in result and item_id not in placed:
            order.insert(_after(order, prev, ours_new), item_id)
            placed.add(item_id)
        if item_id in placed:
            prev = item_id
    merged = [result[i] for i in order]
    for after, copy_item in extra:
        merged.insert(order.index(after) + 1 if after in order else len(merged), copy_item)
        order.insert(order.index(after) + 1 if after in order else len(order), copy_item["id"])
    return merged


def _merge_value(base, ours, theirs, newer_is_ours=True):
    if ours == theirs or theirs == base:
        return ours
    if ours == base:
        return theirs
    return ours if newer_is_ours else theirs


def _merge_list(base, ours, theirs):
    """Page order: removals on either side are kept, additions from theirs go
    after the page they follow there; ours' order wins otherwise."""
    base, ours, theirs = list(base or []), list(ours or []), list(theirs or [])
    removed = (set(base) - set(ours)) | (set(base) - set(theirs))
    order = [p for p in ours if p not in removed]
    ours_new = set(ours) - set(base)
    prev = None
    for p in theirs:
        if p in removed:
            continue
        if p not in order:
            order.insert(_after(order, prev, ours_new), p)
        prev = p
    seen = set()
    return [p for p in order if not (p in seen or seen.add(p))]


def merge_page(base, ours, theirs):
    base, ours, theirs = (clean_page(copy.deepcopy(x)) for x in (base or {}, ours, theirs))
    out = {}
    for key in set(ours) | set(theirs):
        if key == "items":
            continue
        value = _merge_value(base.get(key), ours.get(key), theirs.get(key))
        if value is not None:
            out[key] = value
    out["items"] = _merge_items(base.get("items", []), ours.get("items", []), theirs.get("items", []))
    return out


def merge_notebook(base, ours, theirs):
    base = base or {}
    newer_is_ours = (ours.get("modified") or 0) >= (theirs.get("modified") or 0)
    out = {}
    for key in set(ours) | set(theirs):
        if key == "pages":
            continue
        if key == "paper":
            bp, op, tp = base.get("paper") or {}, ours.get("paper") or {}, theirs.get("paper") or {}
            out["paper"] = {k: _merge_value(bp.get(k), op.get(k), tp.get(k), newer_is_ours)
                            for k in set(op) | set(tp)}
            out["paper"] = {k: v for k, v in out["paper"].items() if v is not None}
            continue
        if key == "modified":
            out[key] = max(ours.get(key) or 0, theirs.get(key) or 0)
            continue
        value = _merge_value(base.get(key), ours.get(key), theirs.get(key), newer_is_ours)
        if value is not None:
            out[key] = value
    out["pages"] = _merge_list(base.get("pages"), ours.get("pages"), theirs.get("pages"))
    return out


def merge_texts(base_text, ours_text, theirs_text):
    """Merge three versions of one of our files (page or notebook.json); the
    result as text. Raises ValueError for a file that is not ours."""
    ours = json.loads(ours_text)
    theirs = json.loads(theirs_text)
    if not isinstance(ours, dict) or not isinstance(theirs, dict):
        raise ValueError("not a KiteOS Notes file")
    try:
        base = json.loads(base_text) if base_text and base_text.strip() else {}
    except ValueError:
        base = {}
    if ours.get("kind") == KIND or theirs.get("kind") == KIND:
        return dumps_notebook(merge_notebook(base, ours, theirs))
    if "items" in ours or "items" in theirs:
        return dumps_page(merge_page(base, ours, theirs))
    raise ValueError("not a KiteOS Notes file")
