"""How two screens are used, for Settings > Display and for Super+P
(kiteshell/project.py). No GTK here; everything that asks the compositor
takes a moment, so it is called off the main loop.

    pair(outputs)               (first, second): the built-in screen and the
                                one beside it, or None with one screen
    plan(first, second, where, settings)
                                (changes, follow) for apply(); WHERE is one of
                                randr's choices: right, left, above, below,
                                mirror, first-only, second-only
    apply(changes, follow)      writes them; returns what was there before
    side(second)                where "Extend" puts this second screen: where
                                it was last; for one not seen yet the side
                                chosen last ("right" to begin with)
    together(first, second, settings)
                                a FOLLOW that puts the two beside each other
                                again after one of them changed its size

A change is written with `kite-shell-config set output:NAME ...` (Wayfire's
[output:NAME] section, applied at once).
"""
import time

from . import randr, util

SETTLE = 0.7                    # seconds the compositor gets to apply a change
SIDE = ("kite-shell", "screen_side")        # shell.ini: one of randr.SIDES, the last one chosen
PLACES = "screen-places.json"   # as KEPT: util.read_places()'s contents, the side of every screen seen
KEPT = "display-off.json"       # beside the settings' sections: util.read_display_off()'s contents
LID = "lid-output.json"         # as KEPT: kiteshell/lid.py's note of what the closed lid changed
CHOSEN = "chosen"               # beside them too: this is about how the screens are used (not a scale, say)


class Follow:
    """What to ask for once a change is in force: the two screens NAMES put
    beside each other at the side WHERE, from the sizes they have then. KEEP:
    not if they touch there already (somebody lined them up by hand)."""

    def __init__(self, first, second, where, keep=False):
        self.names, self.where, self.keep = (first["name"], second["name"]), where, keep

    def __call__(self):
        return placed_again(self.names[0], self.names[1], self.where, self.keep)


def pair(outputs, skip=()):
    """The two screens that are arranged; SKIP: names left out (a cast's)."""
    outputs = [o for o in outputs if o["name"] not in skip and not o.get("cast")]
    found = randr.in_order(randr.mark_known(outputs, util.read_places()))
    return tuple(found[:2]) if len(found) > 1 else None


def modes_of(outputs):
    """{name: its `mode` setting in force}."""
    return {out["name"]: util.wf_get("output:%s" % out["name"], "mode") for out in outputs}


def side(second=None):
    known = util.read_places().get(randr.screen_id(second)) if second else None
    last = util.wf_get(*SIDE)
    return known or (last if last in randr.SIDES else "right")


def plan(first, second, where, settings):
    """The settings for WHERE, and what to ask for once they are in force.
    With them the side, and what a screen that is switched off had."""
    note = lid_note()
    if where == "second-only" and note and note["name"] == first["name"]:
        # The closed lid has switched it off already; now it stays off.
        had = None if lid_dark(note.get("had")) else note.get("had")
        return {CHOSEN: {}, KEPT: dict(util.read_display_off(), **{first["name"]: had}), LID: None}, None
    now = randr.arrangement_choice(first, second, settings)
    keep = where if where in randr.SIDES else now
    old = util.read_display_off()
    found, kept = randr.arrange_with_off(first, second, where, settings, old)
    changes = {"output:%s" % name: dict(keys) for name, keys in found.items()}
    changes[CHOSEN] = {}
    if keep in randr.SIDES:
        known, ident = util.read_places(), randr.screen_id(second)
        if known.get(ident) != keep:
            known.pop(ident, None)
            if not randr.is_internal(first["name"]):
                known.pop(randr.screen_id(first), None)         # of these two the second one has the side
            changes[PLACES] = dict(known, **{ident: keep})
        if keep != util.wf_get(*SIDE):
            changes[SIDE[0]] = {SIDE[1]: keep}
    if kept != old:
        changes[KEPT] = kept
    follow = None
    if where in randr.SIDES and now not in randr.SIDES:
        follow = Follow(first, second, where)
    return changes, follow


def lid_note():
    from kiteshell import lid
    return lid.read_state()


def lid_dark(mode):
    from kiteshell import lid
    return lid.dark(mode)


def write_lid_note(data):
    from kiteshell import lid
    lid.write_state(data)


def behind_the_lid(pair, settings, note):
    """(first, second, settings) as they are with the lid open: NOTE is what
    the closed lid changed (kiteshell/lid.py), not a choice."""
    first, second = pair
    if not note or note["name"] != first["name"]:
        return first, second, settings
    settings = dict(settings, **{first["name"]: note.get("had")})
    if second["name"] in (note.get("copies") or []):
        settings[second["name"]] = "mirror %s" % first["name"]
    return dict(first, enabled=True), second, settings


def together(first, second, settings):
    """After another resolution, scale or rotation: the same side, touching,
    and lined up if they are now. None when the two are not extended."""
    now = randr.arrangement_choice(first, second, settings)
    if now not in randr.SIDES:
        return None
    return Follow(first, second, now, keep=not randr.lined_up(first, second, now))


def rank(key, value):
    """What is written first: screens that get their own picture, then the
    copies, then those that go off, so that one is always on."""
    if key != "mode" or not value:
        return 0
    return 2 if value.strip() == "off" else 1 if value.startswith("mirror") else 0


def apply(changes, follow=None):
    """Write {section: {key: value or None}}; returns what was there before
    in the same shape, for going back. FOLLOW, when given, is asked once
    the compositor has applied them for more changes made the same way (a
    screen switched back on: only now is its size known, so where the
    other one sits can be worked out)."""
    before = {}
    if CHOSEN in changes:
        before[CHOSEN] = {}
        forget_only()

    def write(found):
        found = {section: keys for section, keys in found.items() if section != CHOSEN}
        files = [(name, found.pop(name), get, put) for name, get, put in
                 ((KEPT, util.read_display_off, util.write_display_off), (PLACES, util.read_places, util.write_places),
                  (LID, lid_note, write_lid_note))
                 if name in found]
        rows = [(section, key, value) for section, keys in found.items() for key, value in keys.items()]
        for section, key, _value in rows:
            if key not in before.get(section, {}):
                before.setdefault(section, {})[key] = util.wf_get(section, key)
        for name, data, get, put in files:       # first: kiteshell/lid.py may look at any moment
            before.setdefault(name, get())
            try:
                put(data)
            except OSError:
                pass
        for section, key, value in sorted(rows, key=lambda row: rank(row[1], row[2])):
            if value is None:
                util.wf_unset(section, key)
            else:
                util.wf_set(section, key, value)
        time.sleep(SETTLE)

    # noted before anything changes: kiteshell/lid.py may put them right first
    for name in follow.names if follow is not None else ():
        section = "output:%s" % name
        before.setdefault(section, {})["position"] = util.wf_get(section, "position")
    write(changes)
    more = follow() if follow is not None else None
    if more:
        write(more)
    return before


def forget_only():
    """Something is chosen now: what kiteshell/lid.py keeps to put back when
    a screen returns no longer counts."""
    try:
        from kiteshell import lid
        lid.write_state(None, lid.ONLY)
    except (ImportError, ValueError, OSError):
        pass


def placed_again(first_name, second_name, where, keep=False):
    """After a screen came back on: the positions for WHERE, from the sizes
    the compositor reports now ({} if a screen is missing)."""
    outputs = {out["name"]: out for out in randr.read_outputs()}
    first, second = outputs.get(first_name), outputs.get(second_name)
    if first is None or second is None or not (first["enabled"] and second["enabled"]):
        return {}
    if keep and randr.side_of(randr.box(first), randr.box(second)) == where:
        return {}
    return {"output:%s" % name: dict(keys) for name, keys in randr.arrange(first, second, where).items()}
