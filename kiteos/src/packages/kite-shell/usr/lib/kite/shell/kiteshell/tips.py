"""Tooltips for the shell.

As in Windows 11, a tooltip only where it is needed (owner, 2026-12-02):
(a) a control with an icon and no words (the taskbar's apps, the tray, Start,
Task view, the footer of quick settings, the chevrons, Show desktop), with a
short name, never a sentence; (b) text the shell had to cut ("…") and only
while it is cut: Start's tiles and user name, quick settings' tiles, the rows
of its choosers and the media title, the notification list and pop-ups, Task
view's desktop names, the desktop's icons, the people on the sign-in screen
(A2-6, A5-20). A label that shows its whole text has no tooltip:

    tips.when_cut(widget, label)          the label's full text as WIDGET's
                                          tooltip, only while it is cut
    tips.when_cut(widget, label, text)    TEXT in place of the label's own

Width (A2-23): a GTK 3 tooltip has no max-width in CSS and grows with its
longest line, so the shell wraps the text itself, at about 400 px of 9 pt
Inter (WRAP characters), breaking long words such as paths and addresses:

    tips.wrap(text)                       TEXT with line breaks put in
    tips.set_text(widget, text)           widget.set_tooltip_text(wrap(text))

The check is made when GTK asks for a tooltip (the pointer rests on the
widget), never before: nothing is measured or kept while nothing is pointed
at.
"""

WRAP = 56           # characters a line: about 400 px of 9 pt Inter


def wrap(text, width=WRAP):
    """TEXT broken into lines of at most WIDTH characters, at spaces where
    it can, inside a word (after a / - _ . or anywhere) where it must. The
    line breaks already in it stay. None and "" come back as they are."""
    if not text:
        return text
    out = []
    for paragraph in str(text).split("\n"):
        line = ""
        for word in paragraph.split(" "):
            while len(word) > width:
                room = width - len(line) - (1 if line else 0)
                if room < 8:                       # too little left: start a line
                    if line:
                        out.append(line)
                    line, room = "", width
                cut = _cut_at(word, room)
                piece, word = word[:cut], word[cut:]
                line = (line + " " + piece) if line else piece
                out.append(line)
                line = ""
            if not word:
                continue
            if not line:
                line = word
            elif len(line) + 1 + len(word) <= width:
                line += " " + word
            else:
                out.append(line)
                line = word
        out.append(line)
    return "\n".join(out)


def _cut_at(word, room):
    """Where to break a word that does not fit in ROOM characters: after the
    last / - _ . within it, else at ROOM."""
    room = max(1, room)
    for i in range(room, max(0, room - 16), -1):
        if word[i - 1] in "/-_.\\":
            return i
    return room


def long_words(label):
    """LABEL breaks a word that is longer than its line, without a hyphen: it
    would look like part of a file's or a network's name. LABEL again."""
    from gi.repository import Pango
    label.set_line_wrap(True)
    label.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    attributes = label.get_attributes() or Pango.AttrList()
    attributes.insert(Pango.attr_insert_hyphens_new(False))
    label.set_attributes(attributes)
    return label


def set_text(widget, text):
    widget.set_tooltip_text(wrap(text) if text else None)


def when_cut(widget, label, text=None):
    """Show TEXT (or LABEL's text) as WIDGET's tooltip whenever LABEL is
    ellipsised or wraps to fewer lines than its text needs."""
    widget.set_has_tooltip(True)
    widget.kite_tip_label = label
    widget.kite_tip_text = text
    if not getattr(widget, "kite_tip_handler", 0):
        widget.kite_tip_handler = widget.connect("query-tooltip", _on_query)


def _on_query(widget, _x, _y, _keyboard, tooltip):
    label = getattr(widget, "kite_tip_label", None)
    if label is None:
        return False
    text = widget.kite_tip_text or label.get_text()
    if not text or not is_cut(label):
        return False
    tooltip.set_text(wrap(text))
    return True


def is_cut(label):
    """Whether LABEL shows less than its whole text."""
    try:
        layout = label.get_layout()
    except (AttributeError, TypeError):
        return False
    return layout is not None and bool(layout.is_ellipsized())
