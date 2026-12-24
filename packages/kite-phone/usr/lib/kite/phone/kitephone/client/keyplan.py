"""Mapped keys at play time: KeyPlanner turns a key event into timed touches
(pure, tested), TouchPlayer sends them on their time as scrcpy
INJECT_TOUCH_EVENTs, with the points mapped to the frame's pixel size at
send time, and KeyMapper joins the two for the window.

Follows kite-phone-mac's KeyMapper.swift (KeyPlanner, TouchPlayer,
Geometry.position(fraction:)). No GTK or GLib here: the window hands
TouchPlayer its send and its timer.

Every binding touches with a finger of its own (pointer id 0x1000 + its
place in the keymap), apart from the mouse's (control.POINTER_ID_MOUSE)
and from each other, so a joystick, a hold and a tap can be down together.
Timing: a tap is down, up 40 ms later; a double tap two of them with 80 ms
between; a swipe moves every ~16 ms along its line over its duration (180 ms
by default), then up; a macro plays its recorded touches.

Which keys are taken: a mapped key, while the app's keys are on, unless
Ctrl, Alt (AltGr too) or Super is held: Ctrl+Up/Down belong to KiteOS's
compositor and the other combinations stay the app's. Shift is ignored, so
Shift+W still moves a joystick. A held key's auto-repeat plays nothing.

Battery: nothing runs unless a mapped key is pressed; timers only while a
tap, swipe, joystick or macro plays.
"""
import math
from typing import NamedTuple

from . import control
from .android import MotionAction

POINTER_BASE = 0x1000
TAP_MS = 40
DOUBLE_TAP_GAP_MS = 80
MOVE_EVERY_MS = 16

# GDK 3 modifier bits (Gdk.ModifierType), so the window can pass ev.state as it is
SHIFT = 1 << 0
CONTROL = 1 << 2
ALT = 1 << 3            # MOD1
MOD4 = 1 << 6           # Super on most layouts
MOD5 = 1 << 7           # AltGr (ISO_Level3_Shift)
SUPER = 1 << 26
HYPER = 1 << 27
META = 1 << 28
# held with a mapped key: the key is not taken
NOT_TAKEN = CONTROL | ALT | MOD4 | MOD5 | SUPER | HYPER | META


class TouchStep(NamedTuple):
    """One touch to send DELAY_MS after the plan starts; X and Y are
    fractions of the picture."""
    delay_ms: int
    action: str         # "down", "move" or "up"
    pointer_id: int
    x: float
    y: float


def pointer_for(index):
    """The finger of the binding at INDEX in the keymap."""
    return POINTER_BASE + index


def frame_position(x, y, frame_w, frame_h):
    """A fraction of the frame as control.Position (pixels of the frame's
    current size), or None before the frame size is known."""
    if not (0 < frame_w <= 0xFFFF and 0 < frame_h <= 0xFFFF):
        return None
    cx = min(max(x if math.isfinite(x) else 0.5, 0.0), 1.0)    # as KeyPoint.clamped
    cy = min(max(y if math.isfinite(y) else 0.5, 0.0), 1.0)
    px = min(int(cx * frame_w), frame_w - 1)
    py = min(int(cy * frame_h), frame_h - 1)
    return control.Position(px, py, int(frame_w), int(frame_h))


def stick_point(cx, cy, radius, held, aspect):
    """Where a joystick's finger is for the directions held (0 up, 1 left,
    2 down, 3 right): on its circle (diagonals too), or the centre when
    opposite keys cancel out. RADIUS is a fraction of the picture's shorter
    side and ASPECT its width / height, so the circle stays round."""
    vx = vy = 0.0
    if 0 in held:
        vy -= 1
    if 2 in held:
        vy += 1
    if 1 in held:
        vx -= 1
    if 3 in held:
        vx += 1
    length = (vx * vx + vy * vy) ** 0.5
    if length == 0:
        return cx, cy
    vx /= length
    vy /= length
    a = aspect if math.isfinite(aspect) and aspect > 0 else 1.0
    rx = radius if a < 1 else radius / a
    ry = radius * a if a < 1 else radius
    return min(max(cx + vx * rx, 0.0), 1.0), min(max(cy + vy * ry, 0.0), 1.0)


def _tap(p, x, y, start):
    return [TouchStep(start, "down", p, x, y), TouchStep(start + TAP_MS, "up", p, x, y)]


def _swipe(p, a, b, ms):
    steps = [TouchStep(0, "down", p, a.x, a.y)]
    n = max(1, ms // MOVE_EVERY_MS)
    for k in range(1, n + 1):
        f = k / n
        steps.append(TouchStep(ms * k // n, "move", p, a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f))
    steps.append(TouchStep(ms, "up", p, b.x, b.y))
    return steps


class KeyPlanner:
    """Key events -> touch steps. Pure: no clock, no sending.

      planner = KeyPlanner(keymap)
      taken, steps = planner.key_down(evdev, mods, repeat=False, aspect=w / h)
      taken, steps = planner.key_up(evdev, aspect=w / h)
      ups = planner.release_all()

    TAKEN false: the key goes on to the phone as typed. ASPECT is the
    picture's width / height (a joystick keeps its circle round)."""

    def __init__(self, keymap=None):
        from .keymap import Keymap
        self.keymap = keymap if keymap is not None else Keymap()
        self.down = set()           # mapped keys pressed and taken (their key-ups are ours too)
        self.playing = set()        # macros playing (a new press of one is ignored)
        self._stick_held = {}       # joystick index -> directions held
        self._stick_touching = set()
        self._holding = set()       # hold bindings with their finger down

    @property
    def active(self):
        """Mapping applies: switched on and something mapped."""
        return bool(self.keymap.enabled and self.keymap.bindings)

    def set_keymap(self, keymap):
        """A new keymap (opened, edited, switched on or off): whatever was
        held is forgotten. Returns the ups for the fingers it held."""
        ups = self.release_all()
        self.keymap = keymap
        return ups

    def release_all(self):
        """Forgets every key held (focus lost, mapping off, stream restarted).
        Returns the ups for the fingers the planner itself keeps down (holds,
        joysticks); a tap, swipe or macro still playing is the player's to
        let go (TouchPlayer.release_all)."""
        ups = []
        for i in sorted(self._holding | self._stick_touching):
            if i < len(self.keymap.bindings):
                at = self.keymap.bindings[i].at
                ups.append(TouchStep(0, "up", pointer_for(i), at.x, at.y))
        self.down.clear()
        self.playing.clear()
        self._stick_held.clear()
        self._stick_touching.clear()
        self._holding.clear()
        return ups

    def macro_finished(self, index):
        self.playing.discard(index)

    def macro_index(self, key):
        """The place of KEY's binding when it is a macro (the player reports
        its end with it), else None."""
        i = self.keymap.index_of(key)
        return i if i is not None and self.keymap.bindings[i].kind == "macro" else None

    def key_down(self, key, mods=0, repeat=False, aspect=1.0):
        if key in self.down:
            return True, []                                     # the key's own repeats
        if not self.active or mods & NOT_TAKEN:
            return False, []
        i = self.keymap.index_of(key)
        if i is None:
            return False, []
        if repeat:
            return True, []                                     # held from before mapping came on
        self.down.add(key)
        b = self.keymap.bindings[i]
        p = pointer_for(i)
        if b.kind == "tap":
            steps = _tap(p, b.at.x, b.at.y, 0)
            if b.tap_count == 2:
                steps += _tap(p, b.at.x, b.at.y, TAP_MS + DOUBLE_TAP_GAP_MS)
            return True, steps
        if b.kind == "swipe":
            return True, _swipe(p, b.at, b.to if b.to is not None else b.at, b.swipe_ms)
        if b.kind == "hold":
            self._holding.add(i)
            return True, [TouchStep(0, "down", p, b.at.x, b.at.y)]
        if b.kind == "joystick":
            self._stick_held.setdefault(i, set()).add(b.keys.index(key))
            return True, self._stick(i, b, aspect)
        if b.kind == "macro":
            if i in self.playing or not b.steps:
                return True, []
            self.playing.add(i)
            return True, [TouchStep(s.t, s.phase, p, s.x, s.y) for s in b.steps]
        return True, []

    def key_up(self, key, aspect=1.0):
        if key not in self.down:
            return False, []
        self.down.discard(key)
        i = self.keymap.index_of(key)
        if i is None:
            return True, []
        b = self.keymap.bindings[i]
        if b.kind == "hold":
            self._holding.discard(i)
            return True, [TouchStep(0, "up", pointer_for(i), b.at.x, b.at.y)]
        if b.kind == "joystick":
            self._stick_held.get(i, set()).discard(b.keys.index(key))
            return True, self._stick(i, b, aspect)
        return True, []

    def _stick(self, i, b, aspect):
        p = pointer_for(i)
        held = self._stick_held.get(i, set())
        c = b.at
        if not held:
            if i not in self._stick_touching:
                return []
            self._stick_touching.discard(i)
            return [TouchStep(0, "move", p, c.x, c.y), TouchStep(MOVE_EVERY_MS, "up", p, c.x, c.y)]
        x, y = stick_point(c.x, c.y, b.radius if b.radius is not None else 0.1, held, aspect)
        if i not in self._stick_touching:
            self._stick_touching.add(i)
            return [TouchStep(0, "down", p, c.x, c.y), TouchStep(MOVE_EVERY_MS, "move", p, x, y)]
        return [TouchStep(0, "move", p, x, y)]


class TouchPlayer:
    """Plays planned touches on their time. A plan starting with a down on a
    finger that is still down lets it go first (a tap pressed again during
    its double tap); a newer plan for a finger cancels the older one's rest.

      SEND(message)        a control message's bytes (Session.send)
      FRAME_SIZE()         the frame's (width, height) now, (0, 0) before the first
      SCHEDULE(ms, work)   runs WORK once, MS from now, on the window's thread
                           (GLib.timeout_add with a callback that returns False)
    """

    def __init__(self, send, frame_size, schedule):
        self._send = send
        self._frame_size = frame_size
        self._schedule = schedule
        self.on_macro_finished = None       # called with the macro's index after its last touch
        self._generation = {}
        self.fingers = {}                   # fingers down: pointer id -> (x, y)

    def run(self, steps, macro=None):
        if not steps:
            return
        gens = {}
        for s in steps:
            p = s.pointer_id
            if p in gens:
                continue
            g = self._generation.get(p, 0) + 1
            self._generation[p] = g
            gens[p] = g
            if s.action == "down" and p in self.fingers:   # S is this finger's first step
                self._touch("up", p, *self.fingers[p])
        # steps of the same time go together, in their order
        groups = []
        for s in sorted(steps, key=lambda s: s.delay_ms):
            if groups and groups[-1][0] == s.delay_ms:
                groups[-1][1].append(s)
            else:
                groups.append((s.delay_ms, [s]))
        last_time = groups[-1][0]
        for time, group in groups:
            def work(time=time, group=group):
                live = False
                for s in group:
                    if self._generation.get(s.pointer_id) == gens[s.pointer_id]:
                        live = True
                        self._touch(s.action, s.pointer_id, s.x, s.y)
                if time == last_time and macro is not None and live and self.on_macro_finished:
                    self.on_macro_finished(macro)
            if time <= 0:
                work()
            else:
                self._schedule(time, work)

    def release_all(self):
        """Lets go of every finger and drops what is still to come (focus
        lost, mapping off, stream restarted). Returns the ups sent."""
        for p in list(self._generation):
            self._generation[p] += 1
        ups = [TouchStep(0, "up", p, x, y) for p, (x, y) in self.fingers.items()]
        for s in ups:
            self._touch("up", s.pointer_id, s.x, s.y)
        self.fingers.clear()
        return ups

    def _touch(self, action, p, x, y):
        if action == "up":
            self.fingers.pop(p, None)
        else:
            self.fingers[p] = (x, y)
        w, h = self._frame_size()
        pos = frame_position(x, y, w, h)
        if pos is None:
            return
        a = MotionAction.DOWN if action == "down" else MotionAction.UP if action == "up" else MotionAction.MOVE
        self._send(control.inject_touch(a, p, pos, 0.0 if action == "up" else 1.0))


class KeyMapper:
    """The planner and the player together, for the window:

      keys = KeyMapper(session.send, lambda: self.frame, schedule)
      keys.set_keymap(keymap.load(package))
      if keys.key_down(evdev, ev.state, repeat): return True   # taken
      if keys.key_up(evdev): return True
      keys.release_all()      # focus lost, switched off, stream restarted
    """

    def __init__(self, send, frame_size, schedule, keymap=None):
        self.planner = KeyPlanner(keymap)
        self.player = TouchPlayer(send, frame_size, schedule)
        self.player.on_macro_finished = self.planner.macro_finished
        self._frame_size = frame_size

    @property
    def keymap(self):
        return self.planner.keymap

    @property
    def active(self):
        return self.planner.active

    def set_keymap(self, keymap):
        self.player.release_all()
        self.planner.set_keymap(keymap)

    def release_all(self):
        self.player.release_all()
        self.planner.release_all()

    def _aspect(self):
        w, h = self._frame_size()
        return w / h if w > 0 and h > 0 else 1.0

    def key_down(self, key, mods=0, repeat=False):
        """True when the key is taken (it goes no further)."""
        taken, steps = self.planner.key_down(key, mods, repeat, self._aspect())
        if steps:
            self.player.run(steps, self.planner.macro_index(key))
        return taken

    def key_up(self, key):
        taken, steps = self.planner.key_up(key, self._aspect())
        if steps:
            self.player.run(steps)
        return taken
